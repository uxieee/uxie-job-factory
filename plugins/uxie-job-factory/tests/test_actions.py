from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG))

from ujf import actions, db  # noqa: E402

T0 = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)
MIN = timedelta(minutes=1)


class ActionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def add(self, label="item", tool="confirm_preview", action="create", now=T0, **kw):
        return actions.add_awaiting(self.conn, tool, action, label, now=now, **kw)

    def status(self, aid):
        return self.conn.execute("SELECT status FROM actions WHERE id=?", (aid,)).fetchone()[0]

    # --- content_hash
    def test_hash_ignores_confirm_flag(self):
        a = actions.content_hash("send_message", {"room": "r1", "text": "hi"})
        b = actions.content_hash("send_message", {"text": "hi", "room": "r1", "confirm": True,
                                                  "preview_id": "p9"})
        self.assertEqual(a, b)
        self.assertRegex(a, r"^[0-9a-f]{64}$")

    def test_hash_changes_with_content_or_tool(self):
        base = actions.content_hash("send_message", {"text": "hi"})
        self.assertNotEqual(base, actions.content_hash("send_message", {"text": "hi!"}))
        self.assertNotEqual(base, actions.content_hash("submit_milestones", {"text": "hi"}))
        self.assertNotEqual(base, actions.content_hash("send_message", {"text": "hi", "x": {"confirm": 1}}))

    def test_hash_uses_base_tool_name(self):
        self.assertEqual(actions.content_hash("mcp__upwork__upwork__send_message", {"text": "a"}),
                         actions.content_hash("send_message", {"text": "a"}))

    # --- awaiting and numbering (D1: the number is the row's permanent id)
    def row_id(self, label):
        return self.conn.execute("SELECT id FROM actions WHERE label=?", (label,)).fetchone()[0]

    def test_item_number_is_the_row_id(self):
        got = [self.add("a"), self.add("b"), self.add("c")]
        self.assertEqual(got, [self.row_id(x) for x in "abc"])
        rows = actions.awaiting(self.conn, now=T0)
        self.assertEqual([r["label"] for r in rows], ["a", "b", "c"])
        self.assertEqual([r["id"] for r in rows], got)
        self.assertTrue(all(r["status"] == "awaiting" for r in rows))

    def test_numbers_do_not_close_up_after_approval(self):
        a, b, c = [self.add(x) for x in "abc"]
        actions.approve_numbers(self.conn, [a], now=T0)
        self.assertEqual([r["id"] for r in actions.awaiting(self.conn, now=T0)], [b, c])
        self.assertNotIn(self.add("d"), (a, b, c))

    def test_number_is_stable_after_earlier_item_expires(self):
        self.add("first")
        second = self.add("second", now=T0 + 10 * MIN)
        self.add("third", now=T0 + 10 * MIN)
        got = actions.approve_numbers(self.conn, [second], now=T0 + 16 * MIN)
        self.assertEqual([r["label"] for r in got], ["second"])
        self.assertEqual(self.conn.execute(
            "SELECT status FROM actions WHERE label='third'").fetchone()[0], "awaiting")

    def test_stale_number_approves_nothing(self):
        expired = self.add("expired", now=T0 - 20 * MIN)
        done = self.add("approved")
        used = self.add("used")
        actions.approve_numbers(self.conn, [done, used], now=T0)
        actions.mark_used(self.conn, used)
        live = self.add("live")
        other = self.add("other")
        before = self.conn.execute("SELECT id, approved_at FROM actions ORDER BY id").fetchall()
        for stale in (expired, done, used, 0, -1, other + 100):
            self.assertEqual(actions.approve_numbers(self.conn, [stale], now=T0 + MIN), [], stale)
        self.assertEqual(
            [tuple(r) for r in self.conn.execute("SELECT id, approved_at FROM actions ORDER BY id")],
            [tuple(r) for r in before])
        got = actions.approve_numbers(self.conn, [expired, used, live, other + 100], now=T0 + MIN)
        self.assertEqual([r["label"] for r in got], ["live"])
        self.assertEqual([self.status(i) for i in (expired, done, used, live, other)],
                         ["expired", "approved", "used", "approved", "awaiting"])

    def test_ids_are_never_reused(self):
        sql = self.conn.execute("SELECT sql FROM sqlite_master WHERE name='actions'").fetchone()[0]
        self.assertIn("id INTEGER PRIMARY KEY AUTOINCREMENT", sql)
        last = self.add("a")
        with self.conn:
            self.conn.execute("DELETE FROM actions")  # only the test does this
        self.assertGreater(self.add("b"), last)

    def test_nothing_deletes_from_actions(self):
        for f in list((PKG / "ujf").rglob("*.py")) + list((PKG / "hooks").rglob("*.py")):
            self.assertNotRegex(f.read_text(), r"(?i)(delete\s+from|drop\s+table|replace\s+into)\s+actions\b", f.name)

    def test_awaiting_expires_after_15_minutes(self):
        self.add("old")
        self.assertEqual(len(actions.awaiting(self.conn, now=T0 + 15 * MIN)), 1)
        self.assertEqual(actions.awaiting(self.conn, now=T0 + 15 * MIN + timedelta(seconds=1)), [])
        self.assertEqual(self.conn.execute("SELECT status FROM actions").fetchone()[0], "expired")

    # --- approve_numbers
    def test_approve_numbers_approves_only_named_existing(self):
        a, b, c = [self.add(n) for n in "abc"]
        got = actions.approve_numbers(self.conn, [c, a, a, 0, -2, c + 50], now=T0 + MIN)
        self.assertEqual([r["label"] for r in got], ["a", "c"])
        self.assertEqual([r["status"] for r in got], ["approved", "approved"])
        self.assertTrue(all(r["approved_at"] for r in got))
        self.assertEqual(self.status(b), "awaiting")

    def test_approve_numbers_cannot_approve_expired(self):
        a = self.add("a")
        self.assertEqual(actions.approve_numbers(self.conn, [a], now=T0 + 16 * MIN), [])
        self.assertEqual(self.status(a), "expired")

    def test_approve_numbers_empty_list(self):
        self.add("a")
        self.assertEqual(actions.approve_numbers(self.conn, [], now=T0), [])

    # --- find_approved
    def approved(self, tool="confirm_preview", action="create", **kw):
        number = self.add(tool=tool, action=action, **kw)
        return actions.approve_numbers(self.conn, [number], now=T0)[0]

    def test_find_approved_by_preview_id(self):
        row = self.approved(preview_id="p1")
        got = actions.find_approved(self.conn, "confirm_preview", "create", preview_id="p1", now=T0 + MIN)
        self.assertEqual(got["id"], row["id"])

    def test_approval_expires_after_15_minutes(self):
        self.approved(preview_id="p1")
        find = lambda t: actions.find_approved(  # noqa: E731
            self.conn, "confirm_preview", "create", preview_id="p1", now=t)
        self.assertIsNotNone(find(T0 + 15 * MIN))
        self.assertIsNone(find(T0 + 15 * MIN + timedelta(seconds=1)))

    def test_used_row_not_found_again(self):
        row = self.approved(content_hash="h1", tool="send_message", action=None)
        got = actions.find_approved(self.conn, "send_message", None, content_hash="h1", now=T0)
        self.assertEqual(got["id"], row["id"])
        actions.mark_used(self.conn, row["id"])
        self.assertEqual(self.status(row["id"]), "used")
        self.assertIsNone(actions.find_approved(self.conn, "send_message", None, content_hash="h1", now=T0))

    def test_wrong_hash_not_found(self):
        self.approved(content_hash="h1", tool="send_message", action=None)
        self.assertIsNone(actions.find_approved(self.conn, "send_message", None, content_hash="h2", now=T0))

    def test_wrong_preview_tool_or_action_not_found(self):
        self.approved(preview_id="p1")
        for kw in (dict(tool="send_message", action="create", preview_id="p1"),
                   dict(tool="confirm_preview", action="edit", preview_id="p1"),
                   dict(tool="confirm_preview", action="create", preview_id="p2")):
            self.assertIsNone(actions.find_approved(
                self.conn, kw["tool"], kw["action"], preview_id=kw["preview_id"], now=T0))

    def test_awaiting_row_is_not_found(self):
        self.add(preview_id="p1")
        self.assertIsNone(actions.find_approved(self.conn, "confirm_preview", "create", preview_id="p1", now=T0))

    def test_find_by_tool_and_action_only(self):
        self.approved(tool="manage_proposals", action="acknowledge_policy")
        self.assertIsNotNone(actions.find_approved(self.conn, "manage_proposals", "acknowledge_policy", now=T0))
        self.assertIsNone(actions.find_approved(self.conn, "manage_proposals", "create", now=T0))

    def test_hash_given_and_preview_given_must_both_match(self):
        self.approved(preview_id="p1", content_hash="h1")
        self.assertIsNone(actions.find_approved(
            self.conn, "confirm_preview", "create", preview_id="p1", content_hash="hX", now=T0))
        self.assertIsNotNone(actions.find_approved(
            self.conn, "confirm_preview", "create", preview_id="p1", content_hash="h1", now=T0))

    # --- mark_used / record_result
    def test_mark_used_twice_raises(self):
        row = self.approved(preview_id="p1")
        actions.mark_used(self.conn, row["id"])
        used_at = self.conn.execute("SELECT used_at FROM actions WHERE id=?", (row["id"],)).fetchone()[0]
        self.assertTrue(used_at)
        with self.assertRaises(ValueError):
            actions.mark_used(self.conn, row["id"])

    def test_mark_used_on_unapproved_raises(self):
        self.add(preview_id="p1")
        aid = self.conn.execute("SELECT id FROM actions").fetchone()[0]
        with self.assertRaises(ValueError):
            actions.mark_used(self.conn, aid)
        self.assertEqual(self.status(aid), "awaiting")

    def test_record_result(self):
        row = self.approved(preview_id="p1")
        actions.mark_used(self.conn, row["id"])
        actions.record_result(self.conn, row["id"], True, "sent ok")
        r = self.conn.execute("SELECT result_ok, result_text, status FROM actions").fetchone()
        self.assertEqual((r["result_ok"], r["result_text"], r["status"]), (1, "sent ok", "used"))
        actions.record_result(self.conn, row["id"], False, "boom")
        self.assertEqual(self.conn.execute("SELECT result_ok FROM actions").fetchone()[0], 0)
        with self.assertRaises(ValueError):
            actions.record_result(self.conn, 999, True, "x")

    def test_add_awaiting_stores_fields(self):
        self.add("L", preview_id="p", content_hash="h", application_id=4)
        r = self.conn.execute("SELECT * FROM actions").fetchone()
        self.assertEqual((r["tool"], r["action"], r["label"], r["preview_id"], r["content_hash"],
                          r["application_id"], r["status"], r["created_at"]),
                         ("confirm_preview", "create", "L", "p", "h", 4, "awaiting", "2026-11-26T12:00:00Z"))

    # --- nothing else approves
    def test_only_approve_numbers_writes_approved(self):
        hits = {}
        for f in list((PKG / "ujf").rglob("*.py")) + list((PKG / "hooks").rglob("*.py")):
            n = len(re.findall(r"SET\s+status\s*=\s*'approved'", f.read_text(), re.I))
            if n:
                hits[f.name] = n
        self.assertEqual(hits, {"actions.py": 1})

    def test_no_public_approve_helpers(self):
        public = [n for n in dir(actions) if not n.startswith("_") and callable(getattr(actions, n))]
        self.assertEqual(sorted(n for n in public if "approv" in n.lower()), ["approve_numbers", "find_approved"])


class FindApprovedNeedsAnIdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def approved(self, tool, action, **kw):
        n = actions.add_awaiting(self.conn, tool, action, "L", **kw)
        actions.approve_numbers(self.conn, [n])
        return n

    def test_find_approved_without_id_or_hash_returns_none(self):
        self.approved("confirm_preview", "create", preview_id="p")
        self.approved("send_message", None, content_hash="h")
        for tool, action in (("confirm_preview", "create"), ("confirm_preview", actions.ANY),
                             ("send_message", None), ("send_message", actions.ANY)):
            self.assertIsNone(actions.find_approved(self.conn, tool, action), (tool, action))

    def test_acknowledge_policy_is_matched_by_tool_and_action(self):
        n = self.approved("manage_proposals", "acknowledge_policy")
        got = actions.find_approved(self.conn, "manage_proposals", "acknowledge_policy")
        self.assertEqual(got["id"], n)

    def test_any_action_still_needs_the_matching_id(self):
        n = self.approved("confirm_preview", "withdraw", preview_id="p")
        got = actions.find_approved(self.conn, "confirm_preview", actions.ANY, preview_id="p")
        self.assertEqual(got["id"], n)
        self.assertIsNone(actions.find_approved(
            self.conn, "confirm_preview", actions.ANY, preview_id="q"))


if __name__ == "__main__":
    unittest.main()
