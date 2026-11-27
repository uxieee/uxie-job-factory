from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, ledger  # noqa: E402


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)
        self.n = 0

    def job(self, site="upwork"):
        self.n += 1
        with self.conn:
            return self.conn.execute(
                "INSERT INTO jobs (site, job_id) VALUES (?, ?)", (site, "j%d" % self.n)).lastrowid

    def approved(self, site="upwork"):
        aid = ledger.create_draft(self.conn, self.job(site), "Subject", "Letter")
        ledger.mark_approved(self.conn, aid)
        return aid

    def row(self, aid):
        return self.conn.execute("SELECT * FROM applications WHERE id=?", (aid,)).fetchone()

    def events(self, aid):
        return [(r["stage"], r["source"]) for r in self.conn.execute(
            "SELECT stage, source FROM events WHERE application_id=? ORDER BY id", (aid,))]

    def test_allowed_table_matches_plan(self):
        self.assertEqual(ledger.ALLOWED, {
            "drafted": {"approved"}, "approved": {"sent", "unknown"},
            "unknown": {"sent", "unknown", "failed"}, "failed": {"drafted"}})

    def test_create_draft_and_approve(self):
        jid = self.job()
        aid = ledger.create_draft(self.conn, jid, "S", "T")
        r = self.row(aid)
        self.assertEqual((r["state"], r["subject"], r["text_sent"], r["job_pk"]), ("drafted", "S", "T", jid))
        ledger.mark_approved(self.conn, aid)
        self.assertEqual(self.row(aid)["state"], "approved")
        self.assertTrue(self.row(aid)["approved_at"])

    def test_success_goes_sent_and_adds_sent_event(self):
        for site in ("upwork", "ojp"):
            aid = self.approved(site)
            self.assertEqual(ledger.on_send_result(self.conn, aid, True), "sent")
            self.assertEqual(self.row(aid)["state"], "sent")
            self.assertTrue(self.row(aid)["sent_at"])
            self.assertEqual(self.events(aid), [("sent", site)])

    def test_timeout_goes_unknown(self):
        aid = self.approved()
        self.assertEqual(ledger.on_send_result(self.conn, aid, False), "unknown")
        self.assertEqual(self.row(aid)["state"], "unknown")
        self.assertIsNone(self.row(aid)["sent_at"])
        self.assertEqual(self.events(aid), [])

    def test_ojp_partial_send_maps_unknown(self):
        aid = self.approved("ojp")
        self.assertEqual(ledger.on_send_result(self.conn, aid, None), "unknown")
        self.assertEqual(self.events(aid), [])

    def test_only_a_real_true_counts_as_sent(self):
        aid = self.approved()
        self.assertEqual(ledger.on_send_result(self.conn, aid, "error: timeout"), "unknown")

    def test_readback_found_resolves_sent(self):
        aid = self.approved()
        ledger.on_send_result(self.conn, aid, None)
        self.assertEqual(ledger.on_readback(self.conn, aid, True), "sent")
        self.assertEqual(self.events(aid), [("sent", "upwork")])

    def test_readback_found_after_one_empty_resolves_sent(self):
        aid = self.approved()
        ledger.on_send_result(self.conn, aid, None)
        ledger.on_readback(self.conn, aid, False)
        self.assertEqual(ledger.on_readback(self.conn, aid, True), "sent")

    def test_two_empty_readbacks_resolve_failed(self):
        aid = self.approved()
        ledger.on_send_result(self.conn, aid, None)
        self.assertEqual(ledger.on_readback(self.conn, aid, False), "unknown")
        self.assertEqual((self.row(aid)["state"], self.row(aid)["checks"]), ("unknown", 1))
        self.assertEqual(ledger.on_readback(self.conn, aid, False), "failed")
        self.assertEqual((self.row(aid)["state"], self.row(aid)["checks"]), ("failed", 2))
        self.assertEqual(self.events(aid), [])

    def test_stuck_approved_row_needs_two_empty_readbacks(self):
        aid = self.approved()
        self.assertEqual(ledger.on_readback(self.conn, aid, False), "unknown")
        self.assertEqual(ledger.on_readback(self.conn, aid, False), "failed")

    def test_stuck_lists_approved_and_unknown(self):
        drafted = ledger.create_draft(self.conn, self.job(), "S", "T")
        approved = self.approved()
        unknown = self.approved()
        ledger.on_send_result(self.conn, unknown, None)
        sent = self.approved()
        ledger.on_send_result(self.conn, sent, True)
        failed = self.approved()
        ledger.on_readback(self.conn, failed, False)
        ledger.on_readback(self.conn, failed, False)
        got = [r["id"] for r in ledger.stuck(self.conn)]
        self.assertEqual(got, [approved, unknown])
        self.assertNotIn(drafted, got)

    def test_illegal_transition_raises(self):
        aid = self.approved()
        ledger.on_send_result(self.conn, aid, True)
        for call in (lambda: ledger.mark_approved(self.conn, aid),
                     lambda: ledger.on_send_result(self.conn, aid, None),
                     lambda: ledger.on_send_result(self.conn, aid, True),
                     lambda: ledger.on_readback(self.conn, aid, False),
                     lambda: ledger.on_readback(self.conn, aid, True)):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual((self.row(aid)["state"], self.row(aid)["checks"]), ("sent", 0))

    def test_unapproved_draft_cannot_be_sent(self):
        aid = ledger.create_draft(self.conn, self.job(), "S", "T")
        for call in (lambda: ledger.on_send_result(self.conn, aid, True),
                     lambda: ledger.on_readback(self.conn, aid, True),
                     lambda: ledger.on_readback(self.conn, aid, False)):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual((self.row(aid)["state"], self.row(aid)["checks"]), ("drafted", 0))

    def test_missing_application_raises(self):
        with self.assertRaises(ValueError):
            ledger.mark_approved(self.conn, 999)

    def test_redraft_after_failed_reuses_row_and_needs_new_yes(self):
        jid = self.job()
        aid = ledger.create_draft(self.conn, jid, "S", "T")
        ledger.mark_approved(self.conn, aid)
        ledger.on_readback(self.conn, aid, False)
        ledger.on_readback(self.conn, aid, False)
        again = ledger.create_draft(self.conn, jid, "S2", "T2")
        self.assertEqual(again, aid)
        r = self.row(aid)
        self.assertEqual((r["state"], r["subject"], r["text_sent"], r["checks"], r["approved_at"]),
                         ("drafted", "S2", "T2", 0, None))

    def test_add_event_ignores_duplicates(self):
        aid = self.approved()
        ledger.add_event(self.conn, aid, "viewed", "upwork", at="2026-01-01T00:00:00Z")
        ledger.add_event(self.conn, aid, "viewed", "user", at="2026-02-02T00:00:00Z")
        rows = self.conn.execute("SELECT source, at FROM events WHERE application_id=?", (aid,)).fetchall()
        self.assertEqual([tuple(r) for r in rows], [("upwork", "2026-01-01T00:00:00Z")])

    def test_add_event_still_rejects_bad_values(self):
        aid = self.approved()
        with self.assertRaises(sqlite3.IntegrityError):
            ledger.add_event(self.conn, aid, "ghosted", "user")
        with self.assertRaises(sqlite3.IntegrityError):
            ledger.add_event(self.conn, aid, "viewed", "email")

    def test_writes_are_committed(self):
        aid = self.approved()
        ledger.on_send_result(self.conn, aid, True)
        other = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(other.close)
        self.assertEqual(other.execute("SELECT state FROM applications WHERE id=?", (aid,)).fetchone()[0], "sent")
        self.assertEqual(other.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
