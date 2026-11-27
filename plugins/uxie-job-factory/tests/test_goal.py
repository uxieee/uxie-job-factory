from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, goal, settings  # noqa: E402

TODAY = date(2026, 11, 26)
SETTINGS = {"goal_amount": 20000, "goal_start_date": "2026-10-06", "goal_target_date": "2027-06-30"}
KEYS = {"pace", "weeks_left", "projected", "weeks_to_target", "needed", "should_by_today",
        "short", "behind_weeks"}


class SummaryTest(unittest.TestCase):
    def test_summary_matches_prototype(self):
        got = goal.summary(1240, 1240, SETTINGS, TODAY)
        self.assertEqual(set(got), KEYS)
        self.assertEqual((got["pace"], got["needed"], got["should_by_today"], got["short"],
                          got["behind_weeks"]), (310, 606, 3800, 2560, 30))
        self.assertEqual((got["weeks_left"], got["weeks_to_target"]), (61, 31))
        self.assertEqual(got["projected"], "2028-01-27")

    def test_zero_pace_has_no_projection(self):
        for recent in (0, -50):
            got = goal.summary(1240, recent, SETTINGS, TODAY)
            self.assertEqual((got["weeks_left"], got["projected"], got["behind_weeks"]),
                             (None, None, None))
            self.assertEqual(got["needed"], 606)

    def test_tiny_pace_does_not_crash(self):
        got = goal.summary(0, 0.0001, SETTINGS, TODAY)
        self.assertEqual((got["projected"], got["behind_weeks"]), (None, None))

    def test_goal_reached(self):
        got = goal.summary(25000, 1000, SETTINGS, TODAY)
        self.assertEqual((got["weeks_left"], got["needed"], got["short"], got["projected"]),
                         (0, 0, 0, "2026-11-26"))

    def test_no_target_date(self):
        got = goal.summary(1240, 1240, dict(SETTINGS, goal_target_date=None), TODAY)
        self.assertEqual((got["weeks_to_target"], got["needed"], got["should_by_today"],
                          got["short"], got["behind_weeks"]), (None,) * 5)
        self.assertEqual(got["weeks_left"], 61)

    def test_no_start_date(self):
        got = goal.summary(1240, 1240, dict(SETTINGS, goal_start_date=None), TODAY)
        self.assertEqual((got["should_by_today"], got["short"], got["needed"]), (None, None, 606))

    def test_target_passed(self):
        got = goal.summary(1240, 1240, dict(SETTINGS, goal_target_date="2026-11-01"), TODAY)
        self.assertEqual((got["weeks_to_target"], got["needed"], got["should_by_today"]),
                         (0, None, 20000))

    def test_should_never_negative_before_start(self):
        got = goal.summary(0, 0, dict(SETTINGS, goal_start_date="2026-12-01"), TODAY)
        self.assertEqual(got["should_by_today"], 0)


class PhaseTest(unittest.TestCase):
    def test_phase_two_at_4_5(self):
        self.assertEqual(goal.phase([4.5]), 2)
        self.assertEqual(goal.phase([3.0, 5.0]), 2)

    def test_phase_one_at_4_4(self):
        self.assertEqual(goal.phase([4.4, 4.49]), 1)
        self.assertEqual(goal.phase([]), 1)
        self.assertEqual(goal.phase([None]), 1)


class CurrentPhaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.conn = db.connect(Path(tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def snap(self, taken_at, ratings):
        with self.conn:
            self.conn.execute("INSERT INTO snapshots (taken_at, payload) VALUES (?, ?)",
                              (taken_at, json.dumps({"review_ratings": ratings})))

    def test_current_phase_uses_setting(self):
        self.assertEqual(goal.current_phase(self.conn), 1)
        self.snap("2026-11-01T00:00:00Z", [4.0])
        self.assertEqual(goal.current_phase(self.conn), 1)
        settings.set(self.conn, "phase_two_since", "2026-11-27")
        self.assertEqual(goal.current_phase(self.conn), 2)
        settings.set(self.conn, "phase_two_since", None)
        self.assertEqual(goal.current_phase(self.conn), 1)
        # Without the setting, live ratings count, from the latest snapshot only.
        self.snap("2026-11-03T00:00:00Z", [5.0])
        self.snap("2026-11-02T00:00:00Z", [])
        self.assertEqual(goal.current_phase(self.conn), 2)
        self.snap("2026-11-04T00:00:00Z", [])
        self.assertEqual(goal.current_phase(self.conn), 1)


class PlanTest(unittest.TestCase):
    def test_plan_hours_for_20k_at_20_flat_is_1000(self):
        self.assertEqual(goal.plan(20000, 20, [], 20, None)["hours_needed"], 1000)

    def test_ladder_steps_every_100_hours(self):
        # 100h at $20, 100h at $25, then $15,500 at $30 = 516.7h
        self.assertEqual(goal.plan(20000, 20, [20, 25, 30], 20, None)["hours_needed"], 717)
        self.assertEqual(goal.plan(20000, 20, [25, 30], 20, None)["hours_needed"], 717)

    def test_goal_reached_inside_a_step(self):
        self.assertEqual(goal.plan(1000, 20, [25], 20, None)["hours_needed"], 50)
        self.assertEqual(goal.plan(3000, 20, [25, 30], 20, None)["hours_needed"], 140)

    def test_plan_uses_guesses_until_rates_given(self):
        guess = goal.plan(20000, 20, [], 20, None)
        self.assertEqual(guess, {"hours_needed": 1000, "weekly_hires_target": 0.2,
                                 "weekly_proposals_target": 9, "weekly_connects_target": 144,
                                 "labeled_guess": True})
        real = goal.plan(20000, 20, [], 20, {"viewed": .5, "replied": .2, "interview": .5,
                                             "hired": .5, "connects_per_proposal": 10})
        self.assertFalse(real["labeled_guess"])
        self.assertEqual((real["weekly_proposals_target"], real["weekly_connects_target"]), (4, 40))

    def test_guesses_match_plan(self):
        self.assertEqual(goal.GUESSES, {"viewed": .6, "replied": .15, "interview": .5,
                                        "hired": .3, "connects_per_proposal": 16})

    def test_a_zero_or_missing_real_rate_falls_back_to_a_labeled_guess(self):
        got = goal.plan(20000, 20, [], 20, {"viewed": .5, "replied": .2, "interview": .5,
                                            "hired": 0, "connects_per_proposal": None})
        self.assertTrue(got["labeled_guess"])
        self.assertGreater(got["weekly_proposals_target"], 0)

    def test_unknown_rate_or_hours(self):
        got = goal.plan(20000, None, [], 20, None)
        self.assertIsNone(got["hours_needed"])
        got = goal.plan(20000, 20, [], None, None)
        self.assertEqual((got["hours_needed"], got["weekly_hires_target"],
                          got["weekly_proposals_target"], got["weekly_connects_target"]),
                         (1000, None, None, None))


if __name__ == "__main__":
    unittest.main()
