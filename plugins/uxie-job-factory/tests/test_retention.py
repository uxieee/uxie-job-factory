from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, retention  # noqa: E402

NOW = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)


READING = {"client": "direct owner", "sees_first": "cover letter",
           "entry": "we lost two weeks to this", "why": "they are tired of it",
           "crowd": "years of experience", "fact": "none", "register": "blunt"}


def ago(days, seconds=0):
    return (NOW - timedelta(days=days, seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


class RetentionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def insert(self, table, **row):
        with self.conn:
            return self.conn.execute("INSERT INTO %s (%s) VALUES (%s)" % (
                table, ",".join(row), ",".join("?" * len(row))), list(row.values())).lastrowid

    def job(self, job_id, saved):
        return self.insert("jobs", site="upwork", job_id=job_id, link="L", label="our label",
                           call="park", reasons="our reasons", score=70, minutes_after_post=5,
                           upwork_title="Raw title", upwork_posted_at="2026-10-01T00:00:00Z",
                           raw_saved_at=saved)

    def row(self, table, pk):
        return dict(self.conn.execute("SELECT * FROM %s WHERE id=?" % table, (pk,)).fetchone())

    def test_prune_removes_old_raw_keeps_label_and_text(self):
        old, edge, fresh = self.job("o", ago(30, 1)), self.job("e", ago(30)), self.job("f", ago(1))
        app = self.insert("applications", job_pk=old, state="sent", text_sent="our letter",
                          notes="my note", earned=50)
        kw_old = self.insert("keywords", phrase="p", count=4, source="s", note="my note",
                             excerpt="raw excerpt", excerpt_saved_at=ago(31))
        kw_new = self.insert("keywords", phrase="q", count=1, excerpt="new", excerpt_saved_at=ago(2))
        action = self.insert("actions", tool="send_message", status="used", label="L",
                             created_at=ago(90))
        before = (self.row("jobs", old), self.row("applications", app), self.row("keywords", kw_old),
                  self.row("actions", action))
        counts = retention.prune(self.conn, now=NOW)
        self.assertEqual(counts, {"snapshots": 0, "jobs": 1, "keywords": 1, "readings": 0})
        self.assertEqual(self.row("jobs", old),
                         dict(before[0], upwork_title=None, upwork_posted_at=None))
        self.assertEqual(self.row("applications", app), before[1])
        self.assertEqual(self.row("keywords", kw_old), dict(before[2], excerpt=None))
        self.assertEqual(self.row("actions", action), before[3])
        for pk in (edge, fresh):
            self.assertEqual(self.row("jobs", pk)["upwork_title"], "Raw title")
        self.assertEqual(self.row("keywords", kw_new)["excerpt"], "new")
        self.assertEqual(retention.prune(self.conn, now=NOW),
                         {"snapshots": 0, "jobs": 0, "keywords": 0, "readings": 0})

    def test_raw_value_with_no_readable_date_is_removed(self):
        a, b = self.job("a", None), self.job("b", "garbage")
        kw = self.insert("keywords", phrase="p", excerpt="raw", excerpt_saved_at=None)
        self.assertEqual(retention.prune(self.conn, now=NOW),
                         {"snapshots": 0, "jobs": 2, "keywords": 1, "readings": 0})
        self.assertIsNone(self.row("jobs", a)["upwork_title"])
        self.assertIsNone(self.row("jobs", b)["upwork_posted_at"])
        self.assertIsNone(self.row("keywords", kw)["excerpt"])

    def reading(self, job_id, saved, value=None):
        value = json.dumps(READING) if value is None else value
        return self.insert("jobs", site="ojp", job_id=job_id, label="ours", call="park",
                           reasons="our reasons", reading=value, reading_saved_at=saved)

    def test_prune_removes_only_the_entry_quote_from_an_old_reading(self):
        old, edge, fresh = (self.reading("o", ago(30, 1)), self.reading("e", ago(30)),
                            self.reading("f", ago(1)))
        undated = self.reading("u", None)
        before = self.row("jobs", old)
        self.assertEqual(retention.prune(self.conn, now=NOW)["readings"], 2)
        for pk in (old, undated):
            self.assertEqual(json.loads(self.row("jobs", pk)["reading"]),
                             dict(READING, entry=None))
        self.assertEqual(dict(self.row("jobs", old), reading=None), dict(before, reading=None))
        for pk in (edge, fresh):
            self.assertEqual(json.loads(self.row("jobs", pk)["reading"]), READING)
        self.assertEqual(retention.prune(self.conn, now=NOW)["readings"], 0)

    def test_an_old_reading_that_cannot_be_read_is_removed_whole(self):
        bad = [self.reading(str(i), ago(40), value) for i, value in
               enumerate(("not json", "[1]", '"a quote"'))]
        self.assertEqual(retention.prune(self.conn, now=NOW)["readings"], 3)
        for pk in bad:
            self.assertIsNone(self.row("jobs", pk)["reading"])

    def test_offset_timestamps_are_compared_as_times(self):
        pk = self.job("a", "2026-10-27T19:00:00+08:00")  # 11:00Z, one hour past 30 days
        retention.prune(self.conn, now=NOW)
        self.assertIsNone(self.row("jobs", pk)["upwork_title"])

    def test_prune_keeps_latest_snapshot(self):
        for days in (90, 30, 60):  # the latest is exactly 30 days old: still kept
            self.insert("snapshots", taken_at=ago(days), payload="{}")
        self.assertEqual(retention.prune(self.conn, now=NOW)["snapshots"], 2)
        self.assertEqual([r[0] for r in self.conn.execute("SELECT taken_at FROM snapshots")], [ago(30)])

    def test_prune_deletes_latest_older_than_30_days(self):
        for stamp in (ago(90), ago(30, 1)):
            self.insert("snapshots", taken_at=stamp, payload="{}")
        self.assertEqual(retention.prune(self.conn, now=NOW)["snapshots"], 2)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 0)

    def test_prune_keeps_recent_snapshots(self):
        for days in (31, 29, 1):
            self.insert("snapshots", taken_at=ago(days), payload="{}")
        self.assertEqual(retention.prune(self.conn, now=NOW)["snapshots"], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
