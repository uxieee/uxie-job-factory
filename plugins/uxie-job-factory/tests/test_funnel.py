from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, funnel  # noqa: E402

TODAY = date(2026, 11, 26)


def utc(local_naive: datetime) -> str:
    """A local wall-clock time as the stored UTC string."""
    return local_naive.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def noon(days_back: int) -> str:
    return utc(datetime(2026, 11, 26, 12) - timedelta(days=days_back))


class Base(unittest.TestCase):
    TZ = "Asia/Manila"

    def setUp(self):
        old = os.environ.get("TZ")

        def restore():
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()
        self.addCleanup(restore)
        os.environ["TZ"] = self.TZ
        time.tzset()
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)
        self.n = 0

    def app(self, stages, site="upwork", at=None):
        """stages: list of stage names, or dict stage -> stored time."""
        self.n += 1
        if not isinstance(stages, dict):
            stages = {s: at or noon(1) for s in stages}
        with self.conn:
            job = self.conn.execute("INSERT INTO jobs (site, job_id) VALUES (?, ?)",
                                    (site, "j%d" % self.n)).lastrowid
            aid = self.conn.execute("INSERT INTO applications (job_pk, state) VALUES (?, 'sent')",
                                    (job,)).lastrowid
            for stage, when in stages.items():
                self.conn.execute(
                    "INSERT INTO events (application_id, stage, source, at) VALUES (?, ?, 'user', ?)",
                    (aid, stage, when))
        return aid


class FunnelTest(Base):
    def test_stages(self):
        self.assertEqual(funnel.STAGES, ["sent", "viewed", "replied", "interview", "hired"])

    def test_cumulative_counts(self):
        self.app(["sent"])
        self.app(["sent", "viewed"])
        self.app(["sent", "replied"])          # replied without a viewed event still counts as viewed
        self.app(["sent", "hired"])
        self.app(["sent", "dead"])
        self.assertEqual(funnel.week_counts(self.conn, TODAY),
                         {"sent": 5, "viewed": 3, "replied": 2, "interview": 1, "hired": 1})

    def test_older_application_that_moved_this_week_counts(self):
        self.app({"sent": noon(20), "replied": noon(2)})
        self.assertEqual(funnel.week_counts(self.conn, TODAY),
                         {"sent": 1, "viewed": 1, "replied": 1, "interview": 0, "hired": 0})

    def test_ojp_viewed_is_none(self):
        self.app(["sent", "replied"], site="ojp")
        self.app(["sent", "viewed"], site="upwork")
        ojp = funnel.week_counts(self.conn, TODAY, site="ojp")
        self.assertEqual(ojp, {"sent": 1, "viewed": None, "replied": 1, "interview": 0, "hired": 0})
        self.assertEqual(funnel.week_counts(self.conn, TODAY, site="upwork"),
                         {"sent": 1, "viewed": 1, "replied": 0, "interview": 0, "hired": 0})
        self.assertEqual(funnel.week_counts(self.conn, TODAY)["sent"], 2)

    def test_week_window_uses_local_days(self):
        # 23:30 local on the 8th day back is out; 00:30 local on the 7th day is in.
        self.app(["sent"], at=utc(datetime(2026, 11, 19, 23, 30)))
        self.assertEqual(funnel.week_counts(self.conn, TODAY)["sent"], 0)
        # One boundary at a time, so a UTC-day mistake cannot cancel itself out.
        self.app(["sent"], at=utc(datetime(2026, 11, 20, 0, 30)))   # the 19th in UTC
        self.assertEqual(funnel.week_counts(self.conn, TODAY)["sent"], 1)
        self.app(["sent"], at=utc(datetime(2026, 11, 26, 23, 59)))
        self.assertEqual(funnel.week_counts(self.conn, TODAY)["sent"], 2)
        self.app(["sent"], at=utc(datetime(2026, 11, 27, 0, 10)))   # tomorrow, the 26th in UTC
        self.assertEqual(funnel.week_counts(self.conn, TODAY)["sent"], 2)

    def test_week_window_west_of_utc(self):
        os.environ["TZ"] = "America/Los_Angeles"
        time.tzset()
        self.app(["sent"], at="2026-11-27T05:00:00Z")   # 21:00 on the 26th local
        self.app(["sent"], at="2026-11-20T05:00:00Z")   # 21:00 on the 19th local
        self.assertEqual(funnel.week_counts(self.conn, TODAY)["sent"], 1)

    def test_unreadable_event_time_is_skipped(self):
        self.app({"sent": None})
        self.app({"sent": "not a date"})
        self.assertEqual(funnel.week_counts(self.conn, TODAY)["sent"], 0)

    def test_weakest_skips_zero_base(self):
        self.assertEqual(funnel.weakest(
            {"sent": 10, "viewed": 5, "replied": 0, "interview": 0, "hired": 0}), "replied")
        self.assertEqual(funnel.weakest(
            {"sent": 7, "viewed": 5, "replied": 2, "interview": 1, "hired": 1}), "replied")
        self.assertIsNone(funnel.weakest(
            {"sent": 0, "viewed": 0, "replied": 0, "interview": 0, "hired": 0}))

    def test_weakest_for_ojp_compares_replied_with_sent(self):
        self.assertEqual(funnel.weakest(
            {"sent": 10, "viewed": None, "replied": 1, "interview": 1, "hired": 1}), "replied")

    def test_usual_rate_is_all_time(self):
        old = {"sent": noon(300), "viewed": noon(299)}
        self.app(old)
        self.app({"sent": noon(200), "viewed": noon(199), "replied": noon(198)})
        self.app(["sent", "viewed"])
        self.app(["sent"])
        self.assertEqual(funnel.usual_rate(self.conn, "viewed"), 75)
        self.assertEqual(funnel.usual_rate(self.conn, "replied"), 33)
        self.assertIsNone(funnel.usual_rate(self.conn, "hired"))
        self.assertIsNone(funnel.usual_rate(self.conn, "sent"))

    def test_usual_rate_leaves_ojp_out_of_view_rates(self):
        self.app(["sent", "viewed"])
        self.app(["sent", "replied"], site="ojp")
        self.app(["sent"], site="ojp")
        self.assertEqual(funnel.usual_rate(self.conn, "viewed"), 100)
        self.assertEqual(funnel.usual_rate(self.conn, "replied"), 0)
        self.assertEqual(funnel.usual_rate(self.conn, "replied", site="ojp"), 50)
        self.assertIsNone(funnel.usual_rate(self.conn, "viewed", site="ojp"))

    def test_bottleneck_maps_stage_to_fix(self):
        base = {"sent": 100, "viewed": 100, "replied": 100, "interview": 100, "hired": 100}
        for stage, cmd in [("viewed", "/fix-profile"), ("replied", "/audit-profile"),
                           ("interview", "/check-messages"), ("hired", "/check-messages")]:
            counts = dict(base)
            for later in funnel.STAGES[funnel.STAGES.index(stage):]:
                counts[later] = 10
            got = funnel.bottleneck(counts)
            self.assertEqual(sorted(got), ["fix_command", "line", "stage"])
            self.assertEqual((got["stage"], got["fix_command"]), (stage, cmd))
            self.assertTrue(got["line"])
            self.assertNotIn("—", got["line"])

    def test_bottleneck_with_nothing_sent(self):
        got = funnel.bottleneck({s: 0 for s in funnel.STAGES})
        self.assertEqual((got["stage"], got["fix_command"]), (None, None))
        self.assertTrue(got["line"])

    def test_early_true_under_20(self):
        self.assertTrue(funnel.early([25, 19]))
        self.assertFalse(funnel.early([20, 44]))
        self.assertTrue(funnel.early([]))

    def test_real_rates_only_from_20_applications(self):
        for i in range(19):
            self.app(["sent", "viewed"] if i < 10 else ["sent"])
        self.assertIsNone(funnel.real_rates(self.conn))
        aid = self.app(["sent", "hired"])
        with self.conn:
            self.conn.execute("UPDATE jobs SET cost = 12, cost_unit = 'connects' WHERE id = "
                              "(SELECT job_pk FROM applications WHERE id = ?)", (aid,))
        self.assertEqual(funnel.real_rates(self.conn), {
            "viewed": 11 / 20, "replied": 1 / 20, "interview": 1.0, "hired": 1.0,
            "connects_per_proposal": 12.0})


if __name__ == "__main__":
    unittest.main()
