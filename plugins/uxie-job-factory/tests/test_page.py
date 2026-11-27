from __future__ import annotations

import re
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))

PAGE = ROOT / "ujf" / "server" / "static" / "command-center.html"


class PageTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(PAGE.exists(), "the page is not built yet")
        self.html = PAGE.read_text(encoding="utf-8")

    def test_page_has_no_seed_data(self):
        for gone in ("SEED=", "makeRows", "history()", "rng(", "Reset sample data",
                     "Sample data", "samplepill\">", "sample text", "Hi Sarah", "Make.com scenario repair"):
            self.assertNotIn(gone, self.html)

    def test_settings_has_first_strong_review_date(self):
        self.assertIn('<label for="s-phase">First 4.5+ review (date)<small>', self.html)
        self.assertIn('<input id="s-phase" type="date">', self.html)
        self.assertIn("phase_two_since:$('#s-phase').value||null", self.html)
        self.assertIn("$('#s-phase').value=s.phase_two_since||''", self.html)

    def test_page_fetches_state_with_token(self):
        self.assertIn("'/api/state?t='+encodeURIComponent(window.UJF_TOKEN)", self.html)
        self.assertIn("path+'?t='+encodeURIComponent(window.UJF_TOKEN)", self.html)
        self.assertIn("'X-UJF-Token':window.UJF_TOKEN", self.html)
        for route in ("'/api/edit'", "'/api/settings'"):
            self.assertIn(route, self.html)

    def test_page_has_use_for_wording_option(self):
        select = re.search(r'<select id="call".*?</select>', self.html, re.S).group(0)
        self.assertIn(">Use for wording</option>", select)

    def test_page_font_is_geist_only(self):
        for font in ("Courier", "Schibsted", "Bricolage"):
            self.assertNotIn(font, self.html)
        families = re.findall(r"family=([A-Za-z+]+)", self.html)
        self.assertEqual(families, ["Geist"])

    def test_page_has_no_external_scripts(self):
        self.assertEqual(re.findall(r"<script[^>]+src=", self.html), [])
        hosts = set(re.findall(r"https?://([a-z0-9.-]+)", self.html))
        self.assertLessEqual(hosts, {"fonts.googleapis.com", "fonts.gstatic.com", "www.w3.org"})

    def test_page_says_running_locally_and_shows_snapshot_time(self):
        self.assertIn(">Running locally</span>", self.html)
        self.assertIn('id="updated"', self.html)
        self.assertIn("snapshot_taken_at", self.html)

    def test_page_has_no_em_dash_copy(self):
        self.assertNotIn("—", self.html)


class SeedTest(unittest.TestCase):
    """The demo data must give the approved prototype's numbers (T16 check 2)."""

    def setUp(self):
        import seed_demo
        from ujf import db
        from ujf.server import api
        tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        conn = db.connect(Path(tmp) / "t.sqlite")
        self.addCleanup(conn.close)
        today = date(2027, 3, 3)  # any day: the demo is dated relative to today
        seed_demo.seed(conn, today)
        self.state = api.state(conn, today)

    def test_passbook_numbers(self):
        s = self.state
        g = s["goal"]
        self.assertEqual((g["earned"], g["pace"], g["needed"], g["should_by_today"], g["short"],
                          g["behind_weeks"]), (1240, 310, 606, 3800, 2560, 30))
        self.assertEqual([s["funnel_week"][k] for k in ("sent", "viewed", "replied", "interview", "hired")],
                         [7, 5, 2, 1, 1])
        self.assertEqual((s["weakest"], s["fix"]["rate_week"]), ("replied", 40))
        m = s["meters"]
        self.assertEqual((m["connects_used"], m["connects_budget"], m["ap_balance"], m["phase"], m["rate"]),
                         (126, 150, 18, 1, 20))
        statuses = [r["status"] for r in s["rows"]]
        self.assertEqual(len(statuses), 55)
        self.assertEqual([statuses.count(x) for x in ("Sent", "Viewed", "Replied", "Interview", "Hired", "Dead")],
                         [2, 3, 1, 0, 2, 42])
        self.assertEqual(sorted(r["earned"] for r in s["rows"] if r["earned"]), [400, 840])

    def test_insight_numbers(self):
        i = self.state["insights"]
        f = i["figures"]
        self.assertEqual((f["reply_rate"], f["replied"], f["sent"]), (34, 17, 50))
        self.assertEqual((f["connects_per_reply"], f["connects_per_hire"], f["earned_per_connect"]),
                         (32, 207, 3.0))
        self.assertEqual((i["week"]["title"], i["week"]["first_rate"], i["week"]["last_rate"]),
                         ("Replies are climbing", 30, 38))
        self.assertEqual([w["rate"] for w in i["week"]["rows"][:5]], [33, 43, 14, 33, 29])
        self.assertEqual([b["rate"] for b in i["score_bands"]["rows"]], [8, 29, 56, 55])
        self.assertEqual(i["score_bands"]["title"], "Higher scores get more replies")
        self.assertEqual([b["rate"] for b in i["speed_bands"]["rows"]], [46, 42, 23, 25])
        self.assertEqual(i["speed_bands"]["title"], "Apply within an hour")
        sites = {r["step"]: (r["upwork"]["rate"], r["ojp"]["rate"]) for r in i["sites"]["rows"]}
        self.assertEqual(sites, {"Viewed": (59, None), "Replied": (35, 31), "Interviewed": (8, 0)})
        self.assertEqual(i["sites"]["title"], "Both sites reply about the same")


if __name__ == "__main__":
    unittest.main()
