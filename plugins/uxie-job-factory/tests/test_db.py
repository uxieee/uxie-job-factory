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
    "edits", "rate_calls", "hooks",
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

    def test_user_version_is_current(self):
        self.assertEqual(db.SCHEMA_VERSION, 7)
        self.assertEqual(self.conn.execute("PRAGMA user_version").fetchone()[0], 7)

    def test_a_version_1_database_is_upgraded_and_keeps_its_rows(self):
        old = Path(self.tmp) / "old.sqlite"
        raw = sqlite3.connect(str(old))
        for stmt in db._DDL_V1.split(";"):
            raw.execute(stmt)
        raw.execute("INSERT INTO jobs (site, job_id, label) VALUES ('upwork', 'old-1', 'kept')")
        raw.execute("PRAGMA user_version = 1")
        raw.commit()
        raw.close()
        for _ in range(2):  # a second connect changes nothing
            conn = db.connect(old)
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 7)
            row = conn.execute("SELECT label, reading, reading_saved_at FROM jobs").fetchone()
            self.assertEqual(tuple(row), ("kept", None, None))
        columns = lambda c: [r[1] for r in c.execute("PRAGMA table_info(jobs)")]
        self.assertEqual(columns(conn), columns(self.conn))

    def test_a_version_2_database_keeps_settings_and_applications(self):
        old = Path(self.tmp) / "v2.sqlite"
        raw = sqlite3.connect(str(old))
        for stmt in (db._DDL_V1 + db._DDL_V2).split(";"):
            raw.execute(stmt)
        raw.execute("INSERT INTO settings VALUES ('rate', '25', 't1')")
        raw.execute("INSERT INTO settings_history (key, old, new, changed_at) "
                    "VALUES ('rate', '20', '25', 't1')")
        raw.execute("INSERT INTO jobs (id, site, job_id, reading) VALUES (1, 'ojp', 'o', '{}')")
        raw.execute("INSERT INTO applications (job_pk, state, text_sent) VALUES (1, 'sent', 'hi')")
        raw.execute("PRAGMA user_version = 2")
        raw.commit()
        raw.close()
        for _ in range(2):
            conn = db.connect(old)
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 7)
            rows = lambda sql: [tuple(r) for r in conn.execute(sql)]
            self.assertEqual(rows("SELECT * FROM settings"), [("rate", "25", "t1")])
            self.assertEqual(rows("SELECT * FROM settings_history"),
                             [(1, "rate", "20", "25", "t1")])
            self.assertEqual(rows("SELECT state, text_sent, code_word FROM applications"),
                             [("sent", "hi", None)])
            self.assertEqual(rows("SELECT reading FROM jobs"), [("{}",)])
        columns = lambda c: [r[1] for r in c.execute("PRAGMA table_info(applications)")]
        self.assertEqual(columns(conn), columns(self.conn))

    def test_a_version_3_database_gains_hooks_and_keeps_its_rows(self):
        old = Path(self.tmp) / "v3.sqlite"
        raw = sqlite3.connect(str(old))
        for stmt in (db._DDL_V1 + db._DDL_V2 + db._DDL_V3).split(";"):
            raw.execute(stmt)
        raw.execute("INSERT INTO settings VALUES ('rate', '25', 't1')")
        raw.execute("INSERT INTO jobs (id, site, job_id) VALUES (1, 'ojp', 'o')")
        raw.execute("INSERT INTO applications (job_pk, state, code_word) VALUES (1, 'sent', 'kiwi')")
        raw.execute("PRAGMA user_version = 3")
        raw.commit()
        raw.close()
        for _ in range(2):
            conn = db.connect(old)
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 7)
            rows = lambda sql: [tuple(r) for r in conn.execute(sql)]
            self.assertEqual(rows("SELECT * FROM settings"), [("rate", "25", "t1")])
            self.assertEqual(rows("SELECT state, code_word FROM applications"), [("sent", "kiwi")])
            self.assertEqual(rows("SELECT * FROM hooks"), [])
        columns = lambda c: [r[1] for r in c.execute("PRAGMA table_info(hooks)")]
        self.assertEqual(columns(conn), columns(self.conn))

    def test_hooks_checks_and_links(self):
        job = self._job().lastrowid
        add = lambda **kw: self.conn.execute(
            "INSERT INTO hooks (%s) VALUES (%s)" % (",".join(kw), ",".join("?" * len(kw))),
            list(kw.values()))
        add(job_pk=job, verdict="picked", style="A")
        for bad in (dict(job_pk=job, verdict="liked", style="A"),
                    dict(job_pk=job, verdict="picked", style="C"),
                    dict(job_pk=999, verdict="picked", style="A"),
                    dict(job_pk=job, verdict="picked", style="A", application_id=999)):
            with self.assertRaises(sqlite3.IntegrityError, msg=bad):
                add(**bad)

    def test_a_version_4_database_gains_styles_and_keeps_its_rows(self):
        old = Path(self.tmp) / "v4.sqlite"
        raw = sqlite3.connect(str(old))
        for stmt in (db._DDL_V1 + db._DDL_V2 + db._DDL_V3 + db._DDL_V4).split(";"):
            raw.execute(stmt)
        raw.execute("INSERT INTO settings VALUES ('rate', '25', 't1')")
        raw.execute("INSERT INTO jobs (id, site, job_id) VALUES (1, 'ojp', 'o')")
        raw.execute("INSERT INTO applications (job_pk, state) VALUES (1, 'sent')")
        raw.execute("INSERT INTO hooks (job_pk, verdict, style, reason) "
                    "VALUES (1, 'picked', 'B', 'kept')")
        raw.execute("PRAGMA user_version = 4")
        raw.commit()
        raw.close()
        for _ in range(2):
            conn = db.connect(old)
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 7)
            rows = lambda sql: [tuple(r) for r in conn.execute(sql)]
            self.assertEqual(rows("SELECT * FROM settings"), [("rate", "25", "t1")])
            self.assertEqual(rows("SELECT style FROM jobs"), [(None,)])
            self.assertEqual(rows("SELECT state, style FROM applications"), [("sent", None)])
            self.assertEqual(rows("SELECT style, reason FROM hooks"), [("B", "kept")])
        for table in ("jobs", "applications"):
            columns = lambda c: [r[1] for r in c.execute("PRAGMA table_info(%s)" % table)]
            self.assertEqual(columns(conn), columns(self.conn))
        for table in ("jobs", "applications"):
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE %s SET style = 'C'" % table)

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
                    "minutes_after_post saved_state upwork_title upwork_posted_at raw_saved_at judged_at "
                    "reading reading_saved_at style",
            "applications": "id job_pk state subject text_sent notes follow_up earned contract_id "
                            "approved_at sent_at checks code_word style site_ref sent_by made_job",
            "events": "id application_id stage source at",
            "actions": "id tool action preview_id content_hash label application_id status created_at "
                       "approved_at used_at result_ok result_text",
            "snapshots": "id taken_at payload",
            "profile_changes": "id site field at",
            "edits": "id tbl row_id field old new at",
            "hooks": "id job_pk site gist preview stands_on verdict reason final_preview "
                     "application_id style at",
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


    def test_a_version_5_database_gains_site_ref_and_keeps_its_rows(self):
        old = Path(self.tmp) / "v5.sqlite"
        raw = sqlite3.connect(str(old))
        for stmt in (db._DDL_V1 + db._DDL_V2 + db._DDL_V3 + db._DDL_V4 + db._DDL_V5).split(";"):
            raw.execute(stmt)
        raw.execute("INSERT INTO settings VALUES ('rate', '25', 't1')")
        raw.execute("INSERT INTO jobs (id, site, job_id, style) VALUES (1, 'ojp', 'o', 'B')")
        raw.execute("INSERT INTO applications (job_pk, state, style) VALUES (1, 'sent', 'B')")
        raw.execute("PRAGMA user_version = 5")
        raw.commit()
        raw.close()
        for _ in range(2):
            conn = db.connect(old)
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 7)
            rows = lambda sql: [tuple(r) for r in conn.execute(sql)]
            self.assertEqual(rows("SELECT * FROM settings"), [("rate", "25", "t1")])
            self.assertEqual(rows("SELECT state, style, site_ref FROM applications"),
                             [("sent", "B", None)])
        columns = lambda c: [r[1] for r in c.execute("PRAGMA table_info(applications)")]
        self.assertEqual(columns(conn), columns(self.conn))

    def test_a_version_6_database_gains_sent_by_and_keeps_its_rows(self):
        old = Path(self.tmp) / "v6.sqlite"
        raw = sqlite3.connect(str(old))
        for stmt in (db._DDL_V1 + db._DDL_V2 + db._DDL_V3 + db._DDL_V4 + db._DDL_V5
                     + db._DDL_V6).split(";"):
            raw.execute(stmt)
        raw.execute("INSERT INTO settings VALUES ('rate', '25', 't1')")
        raw.execute("INSERT INTO jobs (id, site, job_id, style) VALUES (1, 'upwork', 'u', 'A')")
        raw.execute("INSERT INTO applications (job_pk, state, style, site_ref) "
                    "VALUES (1, 'sent', 'A', 'p-1')")
        raw.execute("PRAGMA user_version = 6")
        raw.commit()
        raw.close()
        for _ in range(2):
            conn = db.connect(old)
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 7)
            rows = lambda sql: [tuple(r) for r in conn.execute(sql)]
            self.assertEqual(rows("SELECT * FROM settings"), [("rate", "25", "t1")])
            # A send the plugin made has no sent_by.
            self.assertEqual(rows("SELECT state, style, site_ref, sent_by, made_job "
                                  "FROM applications"), [("sent", "A", "p-1", None, None)])
        columns = lambda c: [r[1] for r in c.execute("PRAGMA table_info(applications)")]
        self.assertEqual(columns(conn), columns(self.conn))

    def test_a_failed_upgrade_is_rolled_back_whole(self):
        old = Path(self.tmp) / "v6-broken.sqlite"
        raw = sqlite3.connect(str(old))
        for stmt in (db._DDL_V1 + db._DDL_V2 + db._DDL_V3 + db._DDL_V4 + db._DDL_V5
                     + db._DDL_V6).split(";"):
            raw.execute(stmt)
        # The second column of version 7 is already there, so that statement fails.
        raw.execute("ALTER TABLE applications ADD COLUMN made_job INTEGER")
        raw.execute("INSERT INTO jobs (id, site, job_id) VALUES (1, 'upwork', 'u')")
        raw.execute("INSERT INTO applications (job_pk, state) VALUES (1, 'sent')")
        raw.execute("PRAGMA user_version = 6")
        raw.commit()
        raw.close()
        self.assertEqual(len([s for s in db._DDL_V7.split(";") if s.strip()]), 2)
        with self.assertRaises(sqlite3.OperationalError):
            db.connect(old)
        raw = sqlite3.connect(str(old))
        self.addCleanup(raw.close)
        # Nothing of version 7 stayed behind: the first column is gone again.
        self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], 6)
        columns = [r[1] for r in raw.execute("PRAGMA table_info(applications)")]
        self.assertNotIn("sent_by", columns)
        self.assertEqual(raw.execute("SELECT state FROM applications").fetchall(), [("sent",)])


if __name__ == "__main__":
    unittest.main()
