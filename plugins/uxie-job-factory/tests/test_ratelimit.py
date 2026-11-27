from __future__ import annotations

import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, ratelimit  # noqa: E402

T0 = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)


def sec(n):
    return T0 + timedelta(seconds=n)


class RateLimitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = Path(self.tmp) / "t.sqlite"
        self.conn = db.connect(self.path)
        self.addCleanup(self.conn.close)

    def go(self, grp, at):
        return ratelimit.check_and_count(self.conn, grp, now=sec(at))

    def test_limits_match_the_plan_table(self):
        self.assertEqual(ratelimit.LIMITS, {
            "proposals": (20, 60, 150), "changes": (4, 15, 40), "search": (15, 150, 750),
            "viewing": (5, 75, 250), "reads": (20, 250, 750)})

    def test_changes_group_fifth_call_in_a_minute_denied_with_wait(self):
        for at in (0, 10, 20, 30):
            self.assertEqual(self.go("changes", at), (True, 0))
        self.assertEqual(self.go("changes", 40), (False, 20))
        self.assertEqual(self.go("changes", 59), (False, 1))
        self.assertEqual(self.go("changes", 60), (True, 0))  # denied calls were not counted
        self.assertEqual(self.go("changes", 61), (False, 9))

    def test_hour_and_day_limits(self):
        for i in range(15):
            self.assertTrue(self.go("changes", i * 100)[0], i)
        self.assertEqual(self.go("changes", 1500), (False, 2100))
        at = 3600
        for i in range(25):
            at += 400
            self.assertTrue(self.go("changes", at)[0], i)
        self.assertEqual(self.go("changes", at + 4000), (False, 86400 - at - 4000))
        self.assertTrue(self.go("changes", 86400)[0])

    def test_every_group_minute_limit(self):
        for grp, (per_minute, _, _) in ratelimit.LIMITS.items():
            results = [self.go(grp, 0)[0] for _ in range(per_minute + 1)]
            self.assertEqual(results, [True] * per_minute + [False], grp)

    def test_parallel_callers_cannot_pass_the_limit(self):
        results = []

        def call():
            conn = db.connect(self.path)
            try:
                results.append(ratelimit.check_and_count(conn, "changes", now=T0)[0])
            finally:
                conn.close()
        threads = [threading.Thread(target=call) for _ in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(results), sum(results)), (12, 4))

    def test_count_waits_for_a_writer_that_is_mid_count(self):
        other = db.connect(self.path)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        for _ in range(4):  # the other caller fills the minute but has not committed yet
            other.execute("INSERT INTO rate_calls (grp, at) VALUES ('changes', ?)",
                          (T0.strftime("%Y-%m-%dT%H:%M:%SZ"),))
        results = []

        def call():
            conn = db.connect(self.path)
            try:
                results.append(ratelimit.check_and_count(conn, "changes", now=T0))
            finally:
                conn.close()
        thread = threading.Thread(target=call)
        thread.start()
        thread.join(0.5)
        other.execute("COMMIT")
        thread.join()
        self.assertEqual(results, [(False, 60)])

    def test_groups(self):
        up = lambda tool, **inp: ratelimit.group("upwork", tool, inp)  # noqa: E731
        for action in ("create", "accept_invitation", "edit", "withdraw"):
            self.assertEqual(ratelimit.group("upwork", "confirm_preview", {}, row_action=action),
                             "proposals", action)
        for action in (None, "decline_invitation", "send_proposal", "update_profile"):
            self.assertEqual(ratelimit.group("upwork", "confirm_preview", {}, row_action=action),
                             "changes", action)
        for tool in ("send_message", "save_job", "submit_milestones", "start_attachment_upload",
                     "confirm_attachment_upload"):
            self.assertEqual(up(tool), "changes", tool)
        self.assertEqual(up("manage_meetings", action="schedule"), "changes")
        self.assertEqual(up("manage_meetings", action="list"), "reads")
        self.assertEqual(up("boost_profile", action="stop"), "changes")
        self.assertEqual(up("boost_profile", action="get_status"), "reads")
        self.assertEqual(up("manage_proposals", action="acknowledge_policy"), "changes")
        self.assertEqual(up("manage_proposals", action="create"), "reads")
        self.assertEqual(up("find_jobs", action="search"), "search")
        self.assertEqual(up("find_jobs", action="smart_search"), "search")
        self.assertEqual(up("find_jobs", action="get"), "reads")
        self.assertEqual(up("find_freelancers"), "viewing")
        self.assertEqual(up("get_profile"), "viewing")
        self.assertEqual(up("list_contracts"), "reads")
        self.assertIsNone(ratelimit.group("ojp", "search_jobs", {}))
        self.assertIsNone(ratelimit.group(None, "find_jobs", {}))


if __name__ == "__main__":
    unittest.main()
