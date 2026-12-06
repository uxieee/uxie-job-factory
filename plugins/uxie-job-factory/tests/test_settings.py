from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, settings  # noqa: E402

PLAN_DEFAULTS = {
    "goal_amount": 20000, "goal_currency": "USD", "goal_basis": "gross",
    "goal_start_date": None, "goal_target_date": None, "sites_counted": ["upwork"],
    "rate": None, "rate_floor": None, "rate_ladder": [], "hours_per_week": None,
    "connects_budget_week": 150, "ap_policy": 3, "ojp_mode": "none", "search_terms": [],
    "terms_per_run": 7, "opens_per_run": 12, "voice_rules": [], "boost_policy": "recommend",
    "idle_minutes": 30, "freelancer_plus_reminder_at": None, "first_name": None, "phase_two_since": None,
    "job_filters": [],
}


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def test_get_returns_default(self):
        for key, want in PLAN_DEFAULTS.items():
            self.assertEqual(settings.get(self.conn, key), want, key)
        self.assertEqual(set(settings.DEFAULTS), set(PLAN_DEFAULTS) | {"weights"})

    def test_weights_default_has_the_seven_features(self):
        w = settings.get(self.conn, "weights")
        self.assertEqual(w, {"hire_rate": 15, "spend_per_hire": 15, "avg_rate_paid": 10,
                             "freshness": 20, "competition": 15, "connects_cost": 10,
                             "rate_fit": 15})

    def test_goal_basis_default_is_gross(self):
        self.assertEqual(settings.get(self.conn, "goal_basis"), "gross")

    def test_get_default_is_a_copy(self):
        settings.get(self.conn, "search_terms").append("x")
        self.assertEqual(settings.get(self.conn, "search_terms"), [])

    def test_set_then_get_roundtrips_json(self):
        settings.set(self.conn, "search_terms", ["gohighlevel", "zapier"])
        settings.set(self.conn, "rate", 25.5)
        settings.set(self.conn, "goal_target_date", None)
        self.assertEqual(settings.get(self.conn, "search_terms"), ["gohighlevel", "zapier"])
        self.assertEqual(settings.get(self.conn, "rate"), 25.5)
        self.assertIsNone(settings.get(self.conn, "goal_target_date"))

    def test_set_records_history(self):
        settings.set(self.conn, "goal_amount", 30000)
        settings.set(self.conn, "goal_amount", 40000)
        rows = self.conn.execute(
            "SELECT key, old, new, changed_at FROM settings_history ORDER BY id").fetchall()
        self.assertEqual([(r["key"], json.loads(r["old"]), json.loads(r["new"])) for r in rows],
                         [("goal_amount", 20000, 30000), ("goal_amount", 30000, 40000)])
        self.assertTrue(rows[0]["changed_at"].endswith("Z") or "+00:00" in rows[0]["changed_at"])
        row = self.conn.execute("SELECT value, changed_at FROM settings WHERE key='goal_amount'").fetchone()
        self.assertEqual(json.loads(row["value"]), 40000)
        self.assertTrue(row["changed_at"])

    def test_unknown_key_rejected(self):
        with self.assertRaises(KeyError):
            settings.get(self.conn, "nope")
        with self.assertRaises(KeyError):
            settings.set(self.conn, "nope", 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM settings_history").fetchone()[0], 0)

    def test_set_persists_across_connections(self):
        settings.set(self.conn, "ap_policy", 5)
        c2 = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(c2.close)
        self.assertEqual(settings.get(c2, "ap_policy"), 5)

    def test_phase_two_since_takes_only_a_date_or_null(self):
        for good in ("2026-11-27", None):
            settings.set(self.conn, "phase_two_since", good)
            self.assertEqual(settings.get(self.conn, "phase_two_since"), good)
        for bad in ("", "no", "yes", True, False, 0, 2, "2026-13-01", "20261127",
                    "2026-11-27T00:00:00Z", " 2026-11-27", "2026-11-27\n", ["2026-11-27"]):
            with self.assertRaises(ValueError, msg=bad):
                settings.set(self.conn, "phase_two_since", bad)
        self.assertIsNone(settings.get(self.conn, "phase_two_since"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM settings_history").fetchone()[0], 2)

    def test_job_filters_is_a_list_of_the_users_own_lines(self):
        self.assertEqual(settings.get(self.conn, "job_filters"), [])
        lines = ["Under 10 proposals", "Client has hired before", "Fixed price $200 to $600",
                 "No developer roles"]
        settings.set(self.conn, "job_filters", lines)
        self.assertEqual(settings.get(self.conn, "job_filters"), lines)
        for bad in (None, "Under 10 proposals", {"max_proposals": 10}, [10], ["ok", ""],
                    ["ok", "   "], [["nested"]], 10, True):
            with self.assertRaises(ValueError, msg=bad):
                settings.set(self.conn, "job_filters", bad)
        self.assertEqual(settings.get(self.conn, "job_filters"), lines)
        settings.set(self.conn, "job_filters", [])      # no lines: nothing changes
        self.assertEqual(settings.get(self.conn, "job_filters"), [])
        self.assertNotIn("job_filters", settings.EDITABLE_FROM_PAGE)

    def test_editable_from_page_exact(self):
        self.assertIsInstance(settings.EDITABLE_FROM_PAGE, frozenset)
        self.assertEqual(settings.EDITABLE_FROM_PAGE, frozenset({
            "goal_amount", "goal_target_date", "goal_basis", "sites_counted", "rate",
            "rate_ladder", "hours_per_week", "connects_budget_week", "ap_policy", "search_terms",
            "phase_two_since"}))
        self.assertTrue(settings.EDITABLE_FROM_PAGE <= set(settings.DEFAULTS))


if __name__ == "__main__":
    unittest.main()
