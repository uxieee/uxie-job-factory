from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG))

from ujf import actions, db, gate  # noqa: E402

T0 = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)
MIN = timedelta(minutes=1)
USER_UP = "mcp__upwork__upwork__"
PLUGIN_UP = "mcp__plugin_uxie-job-factory_upwork__"
OJP = "mcp__plugin_uxie-job-factory-ojp_ojp__"
OLD_OJP = "mcp__plugin_uxie-ojp-factory_uxie-ojp-mcp__"



def up(action=None, **params):
    """An Upwork input as the live tools take it: action and org_uid on top, the rest in params."""
    inp = {"org_uid": "org-demo"}
    if action is not None:
        inp["action"] = action
    if params:
        inp["params"] = params
    return inp


def confirm(preview_id):
    return up("confirm", type="proposal", preview_id=preview_id)


def message(text, room="r1", **more):
    return up("send", room_id=room, message=text, **more)


# Calls that need an approved row: (server prefix, tool, input).
GUARDED = [
    (USER_UP, "confirm_preview", confirm("p-1")),
    (USER_UP, "send_message", message("Hello there")),
    (USER_UP, "start_attachment_upload", up("upload", context="messages")),
    (USER_UP, "confirm_attachment_upload", up("confirm", task_id="t1", file_ids=["f1"])),
    (OJP, "apply_to_job", {"job_id": 1, "subject": "S", "message": "M", "confirm": True}),
    (OJP, "apply_to_job", {"job_id": 1, "subject": "S", "message": "M", "confirm": "true"}),
    (OJP, "raw_request", {"rail": "api", "method": "POST", "path": "/x", "confirm": True}),
    (OJP, "raw_request", {"rail": "api", "method": "PUT", "path": "/x"}),
    (OJP, "raw_request", {"rail": "api", "method": "PATCH", "path": "/x"}),
    (OJP, "raw_request", {"rail": "api", "method": "DELETE", "path": "/x"}),
    (OJP, "raw_request", {"rail": "api", "method": ["GET"], "path": "/x"}),
]
# Writes that only make a preview, as far as the live schemas say: the pop-up alone covers them.
PROMPT = [
    ("manage_meetings", up("request", room_id="r1", duration=30)),
    ("manage_meetings", up("schedule", room_id="r1", slot="s1")),
    ("manage_meetings", up("reschedule", meeting_id="m1")),
    ("manage_meetings", up("cancel", meeting_id="m1", reason="my words")),
    ("manage_meetings", up()),
    ("manage_meetings", up("GET")),
    ("submit_milestones", up("submit", milestone_id="m1", message="done")),
    ("boost_profile", {"org_uid": "org-demo", "action": "manage_profile_boost",
                       "params": {"action": "stop", "ad_id": "a1"}}),
    ("boost_profile", up("toggle_availability_badge", enabled=False)),
    ("boost_profile", up("create_profile_boost")),
    ("boost_profile", up()),
    ("manage_proposals", up("acknowledge_policy")),
]
MEETING_READS = ("list", "list_recaps", "get_meeting_summary", "get_full_transcript",
                 "free_slots", "get")
DENIED = [
    ("set_tool_permission", {"tool": "send_message", "mode": "always_allow"}),
    ("set_tool_mode", {}), ("submit_feedback", {"text": "x"}),
    ("manage_proposals", {"action": "start_ai_interview"}),
    ("manage_proposals", {"action": " Start_AI_Interview "}),
    ("start_ai_interview", {}),
    ("store_uploaded_files", {"org_uid": "org-demo", "task_id": "t1", "files": []}),
]
OPEN = [
    (USER_UP, "find_jobs", up("search")),
    (USER_UP, "manage_proposals", up("create", job_reference="~1")),
] + [(USER_UP, "manage_meetings", up(name, room_id="r1")) for name in MEETING_READS] + [
    (USER_UP, "boost_profile", up("get_status")),
    (USER_UP, "update_profile", up("update_title", title="x")),
    (USER_UP, "save_job", up("save")),
    (OJP, "apply_to_job", {"job_id": 1, "subject": "S", "message": "M"}),
    (OJP, "apply_to_job", {"job_id": 1, "confirm": False}),
    (OJP, "raw_request", {"rail": "api", "path": "/x"}),
    (OJP, "raw_request", {"rail": "api", "method": "GET", "path": "/x"}),
    (OJP, "bookmark_job", {"job_id": 1}),
    (OJP, "get_job", {"job_id": 1}),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = Path(self.tmp) / "home"
        self.home.mkdir()
        old = os.environ.get("UJF_HOME")
        self.addCleanup(lambda: os.environ.pop("UJF_HOME", None) if old is None
                        else os.environ.__setitem__("UJF_HOME", old))
        os.environ["UJF_HOME"] = str(self.home)
        self.conn = db.connect(self.home / "ujf.sqlite")
        self.addCleanup(self.conn.close)

    def decide(self, name, inp, conn="db", now=T0 + 2 * MIN, **kw):
        return gate.decide(name, inp, self.conn if conn == "db" else conn, now=now, **kw)

    def approve(self, tool, inp, label="the item", action=None):
        if tool == "confirm_preview":
            n = actions.add_awaiting(self.conn, tool, action or "create", label,
                                     preview_id=inp["params"]["preview_id"], now=T0)
        else:
            n = actions.add_awaiting(self.conn, tool, inp.get("action"), label,
                                     content_hash=actions.content_hash(tool, inp), now=T0)
        actions.approve_numbers(self.conn, [n], now=T0 + MIN)
        return n

    def rows(self):
        return [tuple(r) for r in self.conn.execute("SELECT * FROM actions ORDER BY id")]


class GateTest(Base):
    def test_split(self):
        self.assertEqual(gate.split(USER_UP + "find_jobs"), ("upwork__upwork", "find_jobs"))
        self.assertEqual(gate.split(OLD_OJP + "apply_to_job"),
                         ("plugin_uxie-ojp-factory_uxie-ojp-mcp", "apply_to_job"))
        self.assertEqual(gate.split("Bash"), ("", "Bash"))

    def test_table_every_guarded_call_denied_without_approval(self):
        for prefix, tool, inp in GUARDED:
            prefixes = [USER_UP, PLUGIN_UP, "mcp__My-Upwork__"] if prefix == USER_UP else [OJP, OLD_OJP]
            for p in prefixes:
                verdict, reason = self.decide(p + tool, inp)
                self.assertEqual(verdict, "deny", (p, tool, inp))
                self.assertTrue(reason)

    def test_user_scope_and_plugin_names_both_guarded(self):
        for prefix in (USER_UP, PLUGIN_UP):
            self.assertEqual(self.decide(prefix + "send_message", message("hi"))[0], "deny")

    def test_table_matching_approval_asks_and_gate_never_returns_allow(self):
        for prefix, tool, inp in GUARDED:
            with self.conn:
                self.conn.execute("UPDATE actions SET status='expired'")
                self.conn.execute("DELETE FROM rate_calls")
            n = self.approve(tool, inp, label="label %s" % tool)
            before = self.rows()
            for _ in range(2):  # D2: the gate never spends the approval
                verdict, reason = self.decide(prefix + tool, inp)
                self.assertEqual(verdict, "ask", (tool, inp, reason))
                self.assertTrue(reason.startswith("Item %d: label %s" % (n, tool)), reason)
            self.assertEqual(self.rows(), before)

    def test_confirm_without_approval_denied(self):
        verdict, reason = self.decide(USER_UP + "confirm_preview", confirm("p-1"))
        self.assertEqual(verdict, "deny")
        self.assertIn("send", reason)
        actions.add_awaiting(self.conn, "confirm_preview", "create", "L", preview_id="p-1", now=T0)
        self.assertEqual(self.decide(USER_UP + "confirm_preview", confirm("p-1"))[0], "deny")

    def test_confirm_with_matching_preview_asks(self):
        n = self.approve("confirm_preview", confirm("p-1"), "create for job ~1")
        self.assertEqual(self.decide(USER_UP + "confirm_preview", confirm("p-1")),
                         ("ask", "Item %d: create for job ~1 (preview ...p-1)" % n))
        self.assertEqual(self.decide(USER_UP + "confirm_preview", confirm("p-2"))[0], "deny")

    def test_popup_shows_the_last_six_of_the_preview_id_from_the_call(self):
        full = "11111111-2222-4333-8444-555555d446b9"
        n = self.approve("confirm_preview", confirm(full), "y" * 500)
        reason = self.decide(USER_UP + "confirm_preview", confirm(full))[1]
        self.assertEqual(reason, "Item %d: %s (preview ...d446b9)" % (n, "y" * 200))
        self.assertNotIn(full[:-6], reason)

    def test_popup_escapes_the_shown_end_of_the_preview_id(self):
        odd = "x" * 300 + "a\u202e\nbc"
        n = self.approve("confirm_preview", confirm(odd), "L")
        self.assertEqual(self.decide(USER_UP + "confirm_preview", confirm(odd))[1],
                         "Item %d: L (preview ...xa\\u202e bc)" % n)

    def test_gate_never_returns_allow_for_guarded(self):
        for prefix, tool, inp in GUARDED:
            self.assertNotEqual(self.decide(prefix + tool, inp)[0], "allow")

    def test_guarded_call_without_an_id_is_denied_even_with_other_approvals(self):
        self.approve("confirm_preview", confirm("p-1"))
        bad = [up("confirm"), up("confirm", type="proposal"), {}, {"preview_id": "p-1"},
               dict(up("confirm"), preview_id="p-1"),
               dict(up("confirm"), params="p-1"), dict(up("confirm"), params=["p-1"]),
               dict(up("confirm"), params='{"preview_id": "p-1"}')]
        bad += [confirm(value) for value in (None, "", ["p-1"], 1)]
        for inp in bad:
            self.assertEqual(self.decide(USER_UP + "confirm_preview", inp)[0], "deny", inp)

    def test_confirm_preview_nested_id(self):
        n = self.approve("confirm_preview", confirm("pv-1"), "send proposal")
        live = {"action": "confirm", "org_uid": "o",
                "params": {"type": "proposal", "preview_id": "pv-1"}}
        self.assertEqual(self.decide(USER_UP + "confirm_preview", live),
                         ("ask", "Item %d: send proposal (preview ...pv-1)" % n))

    def test_top_level_preview_id_cannot_name_a_different_item(self):
        one = self.approve("confirm_preview", confirm("pv-1"), "approved one")
        executes_two = dict(confirm("pv-2"), preview_id="pv-1")
        self.assertEqual(self.decide(USER_UP + "confirm_preview", executes_two)[0], "deny")
        two = self.approve("confirm_preview", confirm("pv-2"), "approved two")
        self.assertEqual(self.decide(USER_UP + "confirm_preview", executes_two),
                         ("ask", "Item %d: approved two (preview ...pv-2)" % two))
        self.assertEqual(self.decide(USER_UP + "confirm_preview",
                                     dict(confirm("pv-1"), preview_id="pv-2")),
                         ("ask", "Item %d: approved one (preview ...pv-1)" % one))

    def test_table_preview_writes_ask_without_a_row_never_allow_or_deny(self):
        for tool, inp in PROMPT:
            for prefix in (USER_UP, PLUGIN_UP):
                with self.conn:
                    self.conn.execute("DELETE FROM rate_calls")
                verdict, reason = self.decide(prefix + tool, inp)
                self.assertEqual(verdict, "ask", (tool, inp, reason))
                self.assertIn(tool, reason)
                self.assertIn("org_uid: org-demo", reason)
                if "action" in inp:
                    self.assertIn("action: " + inp["action"], reason)
                for key, value in inp.get("params", {}).items():
                    self.assertIn("params.%s: " % key, reason)
        self.assertEqual(self.rows(), [])

    def test_preview_writes_are_paced_as_changes(self):
        inp = up("cancel", meeting_id="m1")
        got = [self.decide(USER_UP + "manage_meetings", inp)[0] for _ in range(5)]
        self.assertEqual(got, ["ask"] * 4 + ["deny"])

    def test_meeting_reads_are_paced_as_reads(self):
        for name in MEETING_READS:
            self.decide(USER_UP + "manage_meetings", up(name))
        self.assertEqual({r[0] for r in self.conn.execute("SELECT grp FROM rate_calls")}, {"reads"})

    def test_send_message_hash_mismatch_denied(self):
        inp = message("Hello there")
        self.approve("send_message", inp)
        for changed in (message("Hello there!"), message("Hello there", room="r2"),
                        message("Hello there", file_attachments=[{"file_id": "f"}]),
                        dict(inp, org_uid="other"), dict(inp, action="edit"), dict(inp, extra=1)):
            self.assertEqual(self.decide(USER_UP + "send_message", changed)[0], "deny", changed)
        self.assertEqual(self.decide(USER_UP + "start_attachment_upload", inp)[0], "deny")

    def test_expired_and_used_approvals_are_denied(self):
        inp = confirm("p-1")
        n = self.approve("confirm_preview", inp)
        self.assertEqual(self.decide(USER_UP + "confirm_preview", inp, now=T0 + 16 * MIN)[0], "ask")
        self.assertEqual(self.decide(USER_UP + "confirm_preview", inp, now=T0 + 17 * MIN)[0], "deny")
        actions.mark_used(self.conn, n)
        self.assertEqual(self.decide(USER_UP + "confirm_preview", inp)[0], "deny")

    def test_ask_shows_the_exact_text_for_direct_tools(self):
        text = "Hi Sam,\nI can start Monday.  Two  spaces, \"quotes\" and café. " + "x" * 3000
        inp = message(text, room="r9",
                      file_attachments=[{"file_id": "f7", "file_name": "cv.pdf"}])
        n = self.approve("send_message", inp, "message to r9")
        reason = self.decide(USER_UP + "send_message", inp)[1]
        self.assertTrue(reason.startswith("Item %d: message to r9\n" % n))
        self.assertIn("params.message: " + text, reason)
        for bit in ("params.room_id: r9", "action: send", "org_uid: org-demo", "f7", "cv.pdf"):
            self.assertIn(bit, reason.replace(text, ""))
        ojp = {"job_id": 77, "subject": "My subject", "message": "My letter", "points": 3,
               "confirm": True}
        self.approve("apply_to_job", ojp, "apply 77")
        reason = self.decide(OJP + "apply_to_job", ojp)[1]
        for bit in ("77", "My subject", "My letter", "points: 3"):
            self.assertIn(bit, reason)

    def test_ask_text_cannot_hide_or_rewrite_what_is_shown(self):
        inp = message("safe\x1b[2K\rfake\u202eevil\x00")
        self.approve("send_message", inp, "L\nItem 99: forged\x1b[1A")
        reason = self.decide(USER_UP + "send_message", inp)[1]
        for char in ("\x1b", "\r", "\u202e", "\x00"):
            self.assertNotIn(char, reason)
        self.assertIn("\\x1b", reason)
        self.assertIn("\\u202e", reason)
        self.assertNotIn("\nItem 99", reason)

    def test_set_tool_permission_always_denied(self):
        self.approve("set_tool_permission", {"tool": "send_message"})
        self.assertEqual(self.decide(USER_UP + "set_tool_permission",
                                     {"tool": "send_message"})[0], "deny")

    def test_table_always_denied_even_with_an_approved_row(self):
        for tool, inp in DENIED:
            self.approve(tool, inp)
            for prefix in (USER_UP, PLUGIN_UP):
                self.assertEqual(self.decide(prefix + tool, inp)[0], "deny", (tool, inp))

    def test_open_calls_are_allowed(self):
        for prefix, tool, inp in OPEN:
            with self.conn:
                self.conn.execute("DELETE FROM rate_calls")
            self.assertEqual(self.decide(prefix + tool, inp), ("allow", ""), (tool, inp))

    def test_raw_request_post_guarded_get_allowed(self):
        self.assertEqual(self.decide(OJP + "raw_request", {"method": "POST", "path": "/x"})[0], "deny")
        self.assertEqual(self.decide(OJP + "raw_request", {"method": "GET", "path": "/x"})[0], "allow")

    def test_unrelated_mcp_server_allowed(self):
        for name in ("mcp__slack__send_message", "mcp__linkedin-mcp__send_message",
                     "mcp__x__confirm_preview", "mcp__x__set_tool_permission", "Read",
                     "send_message"):
            self.assertEqual(self.decide(name, {"preview_id": "p"}), ("allow", ""), name)
            self.assertFalse(gate.needs_db(name, {}), name)

    def test_no_database_denies_guarded_allows_read(self):
        for prefix, tool, inp in GUARDED + [(USER_UP, t, i) for t, i in PROMPT]:
            self.assertEqual(self.decide(prefix + tool, inp, conn=None),
                             ("deny", "Run /job-setup first"), (tool, inp))
        for tool, inp in DENIED:
            self.assertEqual(self.decide(USER_UP + tool, inp, conn=None),
                             ("deny", "Run /job-setup first"), tool)
        for prefix, tool, inp in OPEN:
            self.assertEqual(self.decide(prefix + tool, inp, conn=None), ("allow", ""), tool)

    def test_rate_limit_denies_with_wait_and_keeps_the_approval(self):
        for _ in range(4):
            self.assertEqual(self.decide(USER_UP + "save_job", {})[0], "allow")
        self.assertEqual(self.decide(USER_UP + "save_job", {}),
                         ("deny", "Upwork rate limit: wait 60 seconds."))
        inp = message("hi")
        self.approve("send_message", inp)
        self.assertIn("rate limit", self.decide(USER_UP + "send_message", inp)[1])
        self.assertEqual(self.decide(USER_UP + "send_message", inp, now=T0 + 4 * MIN)[0], "ask")

    def test_confirm_of_a_proposal_counts_in_the_proposals_group(self):
        self.approve("confirm_preview", confirm("p-1"), action="create")
        self.decide(USER_UP + "confirm_preview", confirm("p-1"))
        self.assertEqual([r[0] for r in self.conn.execute("SELECT grp FROM rate_calls")],
                         ["proposals"])

    def test_unapproved_calls_do_not_use_up_the_rate_limit(self):
        for _ in range(9):
            self.decide(USER_UP + "send_message", message("no"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM rate_calls").fetchone()[0], 0)

    def test_bash_touching_db_denied(self):
        for command in ("sqlite3 %s 'update actions'" % (self.home / "ujf.sqlite"),
                        "cd ~/.uxie-job-factory && sqlite3 ujf.sqlite .dump",
                        "cat UJF.SQLite-wal", "rm x/ujf.sqlite-shm"):
            for conn in ("db", None):
                self.assertEqual(self.decide("Bash", {"command": command}, conn=conn)[0], "deny",
                                 command)
        for inp in ({"command": "ls -la"}, {"command": "python3 -m ujf funnel"}, {}):
            self.assertEqual(self.decide("Bash", inp), ("allow", ""))

    def test_write_to_db_wal_denied(self):
        link = Path(self.tmp) / "innocent.txt"
        os.symlink(self.home / "ujf.sqlite", link)
        folder = Path(self.tmp) / "alias"
        os.symlink(self.home, folder)
        targets = [str(self.home / ("ujf.sqlite" + s)) for s in ("", "-wal", "-shm", "-journal")]
        targets += [str(link), str(folder / "ujf.sqlite-wal"),
                    str(self.home / "tmp" / ".." / "ujf.sqlite"), str(self.home / "UJF.SQLITE")]
        for tool in ("Write", "Edit"):
            for target in targets:
                for conn in ("db", None):
                    self.assertEqual(self.decide(tool, {"file_path": target}, conn=conn)[0], "deny",
                                     target)
        self.assertEqual(self.decide("Write", {"file_path": "ujf.sqlite"},
                                     cwd=str(self.home))[0], "deny")
        for target in (str(self.home / "tmp" / "in.json"), str(Path(self.tmp) / "notes.md")):
            self.assertEqual(self.decide("Write", {"file_path": target}), ("allow", ""))


    def test_notebook_edit_of_the_database_denied(self):
        for suffix in ("", "-wal", "-shm"):
            target = str(self.home / ("ujf.sqlite" + suffix))
            for conn in ("db", None):
                self.assertEqual(
                    self.decide("NotebookEdit", {"notebook_path": target}, conn=conn)[0], "deny")
        self.assertEqual(self.decide("NotebookEdit", {"notebook_path": "ujf.sqlite"},
                                     cwd=str(self.home))[0], "deny")
        self.assertEqual(self.decide("NotebookEdit",
                                     {"notebook_path": str(self.home / "a.ipynb")}),
                         ("allow", ""))


class HookScriptTest(unittest.TestCase):
    SCRIPT = PKG / "hooks" / "pre_tool.py"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = Path(self.tmp) / "home"

    def run_hook(self, stdin, script=None):
        env = dict(os.environ, UJF_HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, str(script or self.SCRIPT)], input=stdin, env=env,
                              capture_output=True, text=True, timeout=30, cwd=self.tmp)

    def call(self, name, inp, **kw):
        return self.run_hook(json.dumps(dict(
            {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": inp}, **kw)))

    def decision(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(sorted(out), ["hookEventName", "permissionDecision",
                                       "permissionDecisionReason"])
        self.assertEqual(out["hookEventName"], "PreToolUse")
        return out["permissionDecision"], out["permissionDecisionReason"]

    def make_db(self):
        self.home.mkdir(parents=True, exist_ok=True)
        return db.connect(self.home / "ujf.sqlite")

    def test_deny_and_ask_json(self):
        conn = self.make_db()
        self.addCleanup(conn.close)
        verdict, _ = self.decision(self.call(USER_UP + "send_message", message("hi")))
        self.assertEqual(verdict, "deny")
        n = actions.add_awaiting(conn, "send_message", None, "msg",
                                 content_hash=actions.content_hash("send_message", message("hi")))
        actions.approve_numbers(conn, [n])
        verdict, reason = self.decision(self.call(USER_UP + "send_message", message("hi")))
        self.assertEqual(verdict, "ask")
        self.assertIn("Item %d: msg" % n, reason)

    def test_open_call_prints_nothing_and_creates_nothing(self):
        for name, inp in ((USER_UP + "find_jobs", {"action": "search"}), ("Bash", {"command": "ls"}),
                          ("Write", {"file_path": "/x/y"}), ("mcp__slack__send_message", {})):
            r = self.call(name, inp)
            self.assertEqual((r.returncode, r.stdout), (0, ""), name)
        self.assertFalse(self.home.exists())

    def test_no_database(self):
        got = self.decision(self.call(USER_UP + "confirm_preview", confirm("p")))
        self.assertEqual(got, ("deny", "Run /job-setup first"))
        self.assertFalse((self.home / "ujf.sqlite").exists())

    def test_broken_database_denies_guarded_and_upwork_but_not_other_tools(self):
        self.home.mkdir(parents=True)
        (self.home / "ujf.sqlite").write_bytes(b"this is not a database" * 100)
        for name, inp in ((USER_UP + "confirm_preview", confirm("p")),
                          (OJP + "apply_to_job", {"confirm": True}),
                          (USER_UP + "find_jobs", {"action": "search"})):
            self.assertEqual(self.decision(self.call(name, inp))[0], "deny", name)
        for name in ("Bash", "mcp__slack__send_message", OJP + "get_job"):
            r = self.call(name, {"command": "ls"})
            self.assertEqual((r.returncode, r.stdout), (0, ""), name)

    def test_unreadable_input_blocks_with_exit_2(self):
        for bad in ("not json {", "", "[]", "null", "{}", '{"tool_name": 5, "tool_input": {}}',
                    '{"tool_name": "mcp__upwork__send_message", "tool_input": "x"}',
                    '{"tool_name": "Bash"}'):
            r = self.run_hook(bad)
            self.assertEqual((r.returncode, r.stdout), (2, ""), bad)
            self.assertIn("blocked", r.stderr)

    def test_broken_plugin_code_blocks_with_exit_2(self):
        broken = Path(self.tmp) / "plugin"
        (broken / "hooks").mkdir(parents=True)
        (broken / "ujf").mkdir()
        (broken / "ujf" / "__init__.py").write_text("raise RuntimeError('boom')\n")
        shutil.copy(self.SCRIPT, broken / "hooks" / "pre_tool.py")
        r = self.run_hook(json.dumps({"tool_name": USER_UP + "send_message", "tool_input": {}}),
                          script=broken / "hooks" / "pre_tool.py")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
