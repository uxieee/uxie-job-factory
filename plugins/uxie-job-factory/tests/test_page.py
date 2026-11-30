from __future__ import annotations

import re
import shutil
import sys
import tempfile
import json
import subprocess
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


class RowGuardTest(unittest.TestCase):
    """Runs the page's own esc, num and toRow in node: score, cost and an unknown site
    reach innerHTML, so they must come out as numbers or escaped text."""

    def run_rows(self, rows):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is needed for this test (CI installs it)")
        html = PAGE.read_text(encoding="utf-8")
        script = html[html.index("<script>", html.index("</head>")) + 8:]
        start = script.index("const STAGES=")
        end = script.index("\nasync function api(")  # toRow is the last thing before it
        code = script[start:end] + "\nprocess.stdout.write(JSON.stringify(%s.map(toRow)))" % json.dumps(rows)
        out = subprocess.run([node, "-e", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def row(self, **over):
        r = {"id": 1, "date": "2026-11-26", "site": "upwork", "label": "Made-up job", "score": 70,
             "call": "submit_now", "cost": 12, "cost_unit": "connects", "status": "Sent",
             "earned": None, "running_balance": None, "notes": "", "follow_up": "",
             "posted_stamp": False, "readonly_fields": [], "link": None, "reasons": "",
             "subject": None, "text_sent": None, "history": []}
        r.update(over)
        return r

    def test_score_and_cost_only_pass_finite_numbers(self):
        hostile = '<img src=x onerror="alert(1)">'
        out = self.run_rows([self.row(score=hostile, cost=hostile), self.row(score="70", cost=True),
                             self.row(score=None, cost=None), self.row(score=84, cost=3, cost_unit="ap")])
        self.assertEqual([(r["score"], r["cost"]) for r in out],
                         [(None, ""), (None, ""), (None, ""), (84, "3 AP")])

    def test_unknown_site_is_escaped(self):
        out = self.run_rows([self.row(site='<img src=x onerror="alert(1)">'), self.row(site="ojp")])
        self.assertEqual(out[0]["site"], "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;")
        self.assertEqual(out[1]["site"], "OnlineJobs")


class ConnectsMeterTest(unittest.TestCase):
    """Runs the page's own meter() and phase() in node with a stand-in page."""

    def meter(self, used, budget):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is needed for this test (CI installs it)")
        html = PAGE.read_text(encoding="utf-8")
        start = html.index("\nfunction meter(")
        code = html[start:html.index("\n/* status: a circle", start)]
        meters = {"connects_used": used, "connects_budget": budget, "ap_balance": None, "ap_max": 60,
                  "phase": None, "rate": None, "rate_ladder": []}
        stub = """const els={},tips={};
const node=()=>({innerHTML:'',textContent:'',kids:{},querySelector(s){return this.kids[s]||(this.kids[s]=node())},querySelectorAll(){return[]}});
const $=s=>els[s]||(els[s]=node()), tip1=(el,t)=>{for(const k in els)if(els[k]===el)tips[k]=t}, money=n=>'$'+n;
const S={meters:%s};""" % json.dumps(meters)
        report = """
phase();const m=$('#m-conn');process.stdout.write(JSON.stringify({value:m.querySelector('.mv').innerHTML,
bar:m.querySelector('.seg').innerHTML,small:m.querySelector('small').textContent,tip:tips['#m-conn']}))"""
        out = subprocess.run([node, "-e", stub + code + report], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_no_cap_shows_spend_and_no_left_figure(self):
        m = self.meter(126, None)
        self.assertEqual(m["value"], "126 <span>spent this week, no cap</span>")
        self.assertEqual((m["bar"], m["small"]), ("", ""))
        for text in m.values():
            for wrong in ("left", "over", "null", "NaN", " of "):
                self.assertNotIn(wrong, text)

    def test_no_cap_without_a_snapshot(self):
        m = self.meter(None, None)
        self.assertEqual(m["value"], "n/a <span>spent this week, no cap</span>")
        self.assertEqual(m["small"], "Run /scoreboard")
        self.assertNotIn("null", "".join(m.values()))

    def test_with_a_cap_the_meter_is_unchanged(self):
        m = self.meter(126, 150)
        self.assertEqual((m["value"], m["small"]), ("126 <span>of 150</span>", "24 left"))
        self.assertEqual(m["bar"].count('class="on"'), 13)
        self.assertEqual(self.meter(160, 150)["small"], "10 over budget")

    def test_budgets_card_does_not_promise_a_warning_without_a_cap(self):
        self.assertIn("<h2>Budgets</h2><p>Set a Connects budget and the plugin warns you before you go over. "
                      "Leave it empty for no cap.</p>", PAGE.read_text(encoding="utf-8"))

    def test_settings_empty_connects_saves_null_and_says_so(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertIn('<label for="s-connects">Connects per week<small>empty = no cap</small></label>', html)
        self.assertIn("$('#s-connects').value=s.connects_budget_week??''", html)
        self.assertIn("connects_budget_week:num('#s-connects')", html)
        self.assertIn("num=id=>$(id).value===''?null:Number($(id).value)", html)


class StyleCardsTest(unittest.TestCase):
    STATS = [{"site": "upwork", "style": "A", "sent": 12, "opened": 7, "replied": 3},
             {"site": "upwork", "style": "B", "sent": 9, "opened": 0, "replied": 0},
             {"site": "ojp", "style": "A", "sent": 4, "opened": None, "replied": 1},
             {"site": "ojp", "style": "B", "sent": 0, "opened": None, "replied": 0}]

    def cards(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is needed for this test (CI installs it)")
        html = PAGE.read_text(encoding="utf-8")
        start = html.index("function styleCards(")
        code = html[start:html.index("/* ---------- settings", start)]
        stub = ("const els={};const $=s=>els[s]=els[s]||{innerHTML:''};"
                "const S={styles:%s};" % json.dumps(self.STATS))
        out = subprocess.run([node, "-e", stub + code + ";styleCards();process.stdout.write($('#styles').innerHTML)"],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        tables = {}
        for card in out.stdout.split("<section")[1:]:
            title = re.search(r"<h2>(.*?)</h2>", card).group(1)
            tables[title] = [re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row)
                             for row in re.findall(r"<tr>(.*?)</tr>", card)]
        return out.stdout, tables

    def test_two_styles_side_by_side_for_each_site(self):
        _, tables = self.cards()
        head = ["All time", 'A "attitude"', 'B "answer-first"']
        self.assertEqual(tables, {
            "Writing styles on Upwork": [head, ["Sent", "12", "9"], ["Opened", "7", "0"], ["Replied", "3", "0"]],
            "Writing styles on OnlineJobs": [head, ["Sent", "4", "0"],
                                             ["Opened", "not reported", "not reported"], ["Replied", "1", "0"]]})

    def test_no_pills_or_badges(self):
        html, _ = self.cards()
        for word in ("pill", "badge", "chip", "tag"):
            self.assertNotIn('class="' + word, html)

    def test_insights_draws_them_even_with_nothing_sent(self):
        html = PAGE.read_text(encoding="utf-8")
        body = html[html.index("function insights(){"):]
        self.assertLess(body.index("styleCards();"), body.index("if(!f.sent)"))
        self.assertIn('<div class="grid2" id="styles"></div>', html)


class VerdictTest(unittest.TestCase):
    """T53: the column is "Verdict", and a verdict on a row that is or may be sent (or dead) is muted."""

    def cell(self, status, call="Submit now"):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node is needed for this test (CI installs it)")
        html = PAGE.read_text(encoding="utf-8")
        start = html.index("const STAGES=")
        code = html[start:html.index("\n", html.index("function verdictCell("))]
        out = subprocess.run([node, "-e", code + ";process.stdout.write(verdictCell(%s))" % json.dumps(
            {"status": status, "call": call})], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def test_not_yet_sent_rows_keep_the_coloured_call(self):
        for status in ("Not sent", "Saved"):
            self.assertEqual(self.cell(status), '<span class="call go">Submit now</span>')

    def test_sent_or_further_or_dead_rows_are_muted(self):
        for status in ("Unconfirmed", "Sent", "Viewed", "Replied", "Interview", "Hired", "Dead"):
            self.assertEqual(self.cell(status), '<span class="call done">Submit now</span>', status)

    def test_no_call_is_empty(self):
        self.assertEqual(self.cell("Sent", ""), "")

    def test_muted_style_has_faint_ink_and_no_bar(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertIn(".call.done{color:var(--faint);font-weight:500}.call.done::before{display:none}", html)

    def test_column_and_filter_say_verdict(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertIn("{key:'call',label:'Verdict',lock:true}", html)
        self.assertIn('<span class="chipsel" id="callchip">Verdict <select id="call" aria-label="Verdict">', html)
        self.assertNotIn("label:'Call'", html)
        self.assertIn("case 'call':v=verdictCell(r);break;", html)
        self.assertIn('${verdictCell(r)}<span class="statusx', html)  # the details panel follows the same rule


if __name__ == "__main__":
    unittest.main()
