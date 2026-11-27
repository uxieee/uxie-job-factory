from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db  # noqa: E402

TABLES = {
    "settings", "settings_history", "worksheet", "proof", "question_bank", "keywords",
    "jobs", "applications", "events", "actions", "snapshots", "profile_changes",
    "edits", "rate_calls",
}


class DbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = Path(self.tmp) / "t.sqlite"
        self.conn = db.connect(self.path)
        self.addCleanup(self.conn.close)

    def _job(self, **kw):
        row = dict(site="upwork", job_id="1", call="skip")
        row.update(kw)
        cols = ",".join(row)
        qs = ",".join("?" * len(row))
        return self.conn.execute(f"INSERT INTO jobs ({cols}) VALUES ({qs})", list(row.values()))

    def _app(self, **kw):
        self._n = getattr(self, "_n", 0) + 1
        jid = self._job(job_id="app%d" % self._n).lastrowid
        row = dict(job_pk=jid, state="drafted")
        row.update(kw)
        cols = ",".join(row)
        qs = ",".join("?" * len(row))
        return self.conn.execute(f"INSERT INTO applications ({cols}) VALUES ({qs})", list(row.values()))

    def test_all_tables_exist(self):
        names = {r[0] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        self.assertEqual(names, TABLES)

    def test_user_version_is_1(self):
        self.assertEqual(db.SCHEMA_VERSION, 1)
        self.assertEqual(self.conn.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_pragmas(self):
        self.assertEqual(self.conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
        self.assertEqual(self.conn.execute("PRAGMA busy_timeout").fetchone()[0], 5000)
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertIsInstance(self.conn.execute("SELECT 1 AS a").fetchone(), sqlite3.Row)

    def test_connect_twice_is_idempotent(self):
        self._job()
        self.conn.commit()
        c2 = db.connect(self.path)
        self.addCleanup(c2.close)
        self.assertEqual(c2.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)

    def test_default_path_uses_paths_db_path(self):
        old = os.environ.get("UJF_HOME")
        self.addCleanup(lambda: os.environ.pop("UJF_HOME", None) if old is None
                        else os.environ.__setitem__("UJF_HOME", old))
        os.environ["UJF_HOME"] = os.path.join(self.tmp, "home")
        c = db.connect()
        c.close()
        self.assertTrue((Path(self.tmp) / "home" / "ujf.sqlite").exists())

    def test_jobs_call_check_rejects_unknown_call(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self._job(call="maybe")
        for ok in ("submit_now", "wait", "park", "skip", "use_for_wording", "scam"):
            self._job(job_id=ok, call=ok)

    def test_jobs_site_and_cost_unit_checks(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self._job(site="fiverr")
        with self.assertRaises(sqlite3.IntegrityError):
            self._job(job_id="9", cost_unit="usd")

    def test_jobs_unique_site_job_id(self):
        self._job(job_id="7")
        with self.assertRaises(sqlite3.IntegrityError):
            self._job(job_id="7")
        self._job(site="ojp", job_id="7")

    def test_application_state_check(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self._app(state="pending")
        for i, s in enumerate(("drafted", "approved", "sent", "unknown", "failed")):
            self._app(state=s, notes=str(i))

    def test_application_job_fk_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO applications (job_pk, state) VALUES (999, 'drafted')")

    def test_events_checks(self):
        aid = self._app().lastrowid
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO events (application_id, stage, source) VALUES (?, 'ghosted', 'user')", (aid,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO events (application_id, stage, source) VALUES (?, 'sent', 'email')", (aid,))

    def test_events_unique_stage_per_application(self):
        aid = self._app().lastrowid
        self.conn.execute("INSERT INTO events (application_id, stage, source) VALUES (?, 'sent', 'user')", (aid,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO events (application_id, stage, source) VALUES (?, 'sent', 'upwork')", (aid,))
        self.conn.execute("INSERT INTO events (application_id, stage, source) VALUES (?, 'viewed', 'upwork')", (aid,))

    def test_actions_status_check(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO actions (tool, status) VALUES ('x', 'done')")
        for s in ("awaiting", "approved", "used", "expired"):
            self.conn.execute("INSERT INTO actions (tool, status) VALUES ('x', ?)", (s,))

    def test_column_names_match_plan(self):
        want = {
            "settings": "key value changed_at",
            "settings_history": "id key old new changed_at",
            "worksheet": "key value updated_at",
            "proof": "id text start_date end_date link evidence_id",
            "question_bank": "id question answer approved_at",
            "keywords": "id phrase count source note excerpt excerpt_saved_at",
            "jobs": "id site job_id link label call reasons score score_inputs_known bid cost cost_unit "
                    "minutes_after_post saved_state upwork_title upwork_posted_at raw_saved_at judged_at",
            "applications": "id job_pk state subject text_sent notes follow_up earned contract_id "
                            "approved_at sent_at checks",
            "events": "id application_id stage source at",
            "actions": "id tool action preview_id content_hash label application_id status created_at "
                       "approved_at used_at result_ok result_text",
            "snapshots": "id taken_at payload",
            "profile_changes": "id site field at",
            "edits": "id tbl row_id field old new at",
            "rate_calls": "id grp at",
        }
        for t, cols in want.items():
            got = [r[1] for r in self.conn.execute(f"PRAGMA table_info({t})")]
            self.assertEqual(got, cols.split(), t)

    def test_two_connections_write_without_lock_error(self):
        c1 = db.connect(self.path)
        c2 = db.connect(self.path)
        self.addCleanup(c1.close)
        self.addCleanup(c2.close)
        errors = []

        def work(conn, tag):
            try:
                for i in range(200):
                    conn.execute("INSERT INTO rate_calls (grp, at) VALUES (?, ?)", (tag, str(i)))
                    conn.commit()
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        ts = [threading.Thread(target=work, args=(c1, "a")), threading.Thread(target=work, args=(c2, "b"))]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM rate_calls").fetchone()[0], 400)


if __name__ == "__main__":
    unittest.main()
