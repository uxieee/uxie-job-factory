from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import http.client
from unittest import mock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, ledger, settings, snapshot  # noqa: E402
from ujf.server import api, app  # noqa: E402

TODAY = date(2026, 11, 26)


def utc(day: date) -> str:
    """Local noon of `day`, stored as UTC like the plugin does."""
    local = datetime(day.year, day.month, day.day, 12).astimezone()
    return local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)
        self._n = 0

    def add(self, site="upwork", stages=("sent",), state="sent", days_ago=1, score=70,
            call="submit_now", cost=12, minutes=30, link=None, **application):
        self._n += 1
        day = TODAY - timedelta(days=days_ago)
        with self.conn:
            job = self.conn.execute(
                "INSERT INTO jobs (site, job_id, link, label, call, reasons, score, cost, cost_unit, "
                "minutes_after_post, judged_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (site, "job%d" % self._n, link or "https://example.test/%d" % self._n,
                 "Made-up job %d" % self._n, call, "Made-up reason.", score, cost,
                 "connects" if site == "upwork" else "ap", minutes, utc(day))).lastrowid
            values = dict(job_pk=job, state=state, text_sent="Made-up text",
                          sent_at=utc(day) if state == "sent" else None)
            values.update(application)
            app_id = self.conn.execute(
                "INSERT INTO applications (%s) VALUES (%s)" % (
                    ",".join(values), ",".join("?" * len(values))), list(values.values())).lastrowid
        for stage in (stages if state == "sent" else ()):
            ledger.add_event(self.conn, app_id, stage, site, utc(day))
        return app_id

    def snap(self, **over):
        data = {"taken_at": utc(TODAY), "earnings_total_gross": 1240, "earnings_total_net": 1100,
                "earnings_by_week": [{"week_start": "2026-11-16", "gross": 840, "net": 750}],
                "earnings_last_28d_gross": 1240, "earnings_last_28d_net": 1100,
                "connects_balance": 80, "connects_spent_week": 126, "review_ratings": [],
                "jss": None, "ap_balance": 18, "contracts": []}
        data.update(over)
        snapshot.write(self.conn, data)

    def row(self, app_id):
        return next(r for r in api.state(self.conn, TODAY)["rows"] if r["id"] == app_id)

    def events(self, app_id):
        return {r["stage"]: r["source"] for r in self.conn.execute(
            "SELECT stage, source FROM events WHERE application_id = ?", (app_id,))}

    def edit_rows(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM edits ORDER BY id")]

    def edit(self, app_id, field, value):
        return api.edit(self.conn, {"id": app_id, "field": field, "value": value})


class StateTest(_Base):
    def test_state_has_basis_and_early_flags(self):
        settings.set(self.conn, "goal_start_date", "2026-10-06")
        settings.set(self.conn, "goal_target_date", "2027-06-30")
        for _ in range(3):
            self.add(stages=("sent", "viewed"))
        self.snap()
        s = api.state(self.conn, TODAY)
        for key in ("settings", "snapshot_taken_at", "goal", "funnel_week", "weakest",
                    "usual_rate", "fix", "meters", "rows", "earnings_by_week", "insights"):
            self.assertIn(key, s)
        self.assertEqual(s["goal"]["basis"], "gross")
        self.assertEqual(s["goal"]["earned"], 1240)
        self.assertEqual(s["goal"]["needed"], 606)
        self.assertEqual(s["goal"]["short"], 2560)
        self.assertEqual(s["goal"]["behind_weeks"], 30)
        self.assertTrue(s["goal"]["projected"].startswith("2028-01"))
        self.assertEqual(s["funnel_week"]["sent"], 3)
        self.assertEqual(s["weakest"], "replied")
        self.assertEqual(s["usual_rate"], 0)
        self.assertEqual(sorted(s["fix"]), ["advice", "command", "headline", "rate_week", "usual"])
        self.assertEqual(s["fix"]["headline"], "Clients view you, then go quiet.")
        self.assertEqual(s["fix"]["command"], "/audit-profile")
        self.assertEqual(s["fix"]["rate_week"], 0)
        self.assertEqual(
            sorted(s["meters"]),
            ["ap_balance", "ap_max", "connects_budget", "connects_used", "phase", "rate", "rate_ladder"])
        self.assertEqual((s["meters"]["connects_used"], s["meters"]["connects_budget"],
                          s["meters"]["ap_balance"], s["meters"]["ap_max"], s["meters"]["phase"]),
                         (126, 150, 18, 60, 1))
        self.assertEqual(s["earnings_by_week"][0]["earned"], 840)
        self.assertEqual(sorted(s["insights"]),
                         ["early", "figures", "score_bands", "sites", "speed_bands", "week"])
        for key in ("week", "score_bands", "speed_bands", "sites"):
            self.assertIs(s["insights"]["early"][key], True, key)
            self.assertTrue(s["insights"][key]["title"], key)
        self.assertIs(s["plan"]["labeled_guess"], True)
        json.dumps(s)

    def test_meter_phase_comes_from_current_phase(self):
        self.snap()
        with mock.patch.object(api.goal, "current_phase", return_value=2, create=True) as current:
            self.assertEqual(api.state(self.conn, TODAY)["meters"]["phase"], 2)
        current.assert_called_once_with(self.conn)

    def test_meter_phase_two_from_the_setting_without_a_snapshot(self):
        settings.set(self.conn, "phase_two_since", "2026-11-20")
        self.assertEqual(api.state(self.conn, TODAY)["meters"]["phase"], 2)

    def test_net_basis(self):
        settings.set(self.conn, "goal_basis", "net")
        app_id = self.add(contract_id="c1")
        self.snap(contracts=[{"contract_id": "c1", "job_id": "job1",
                              "earned_gross": 400, "earned_net": 360}])
        s = api.state(self.conn, TODAY)
        self.assertEqual((s["goal"]["basis"], s["goal"]["earned"]), ("net", 1100))
        self.assertEqual(self.row(app_id)["earned"], 360)
        self.assertEqual(s["earnings_by_week"][0]["earned"], 750)

    def test_early_false_at_20_per_group(self):
        for _ in range(20):
            self.add(score=85, minutes=5, days_ago=1)
        early = api.state(self.conn, TODAY)["insights"]["early"]
        self.assertIs(early["week"], True)   # seven of the eight weeks are empty
        self.assertIs(early["score_bands"], True)
        self.assertIs(early["sites"], True)  # no OnlineJobs applications yet

    def test_no_snapshot_is_an_empty_state_not_a_crash(self):
        app_id = self.add(contract_id="c1", earned=999)
        ojp = self.add(site="ojp", earned=150)
        s = api.state(self.conn, TODAY)
        self.assertIsNone(s["snapshot_taken_at"])
        for key in ("earned", "pace", "needed", "projected", "short", "behind_weeks"):
            self.assertIsNone(s["goal"][key], key)
        self.assertEqual(s["goal"]["basis"], "gross")
        self.assertEqual((s["earnings_by_week"], s["unlinked_contracts"]), ([], []))
        self.assertIsNone(s["meters"]["connects_used"])
        self.assertIsNone(s["meters"]["phase"])
        self.assertIsNone(self.row(app_id)["earned"])
        self.assertIsNone(self.row(app_id)["running_balance"])
        self.assertEqual(self.row(ojp)["earned"], 150)

    def test_empty_database(self):
        s = api.state(self.conn, TODAY)
        self.assertEqual(s["rows"], [])
        self.assertIsNone(s["weakest"])
        self.assertIsNone(s["usual_rate"])
        self.assertIsNone(s["fix"]["command"])
        json.dumps(s)

    def test_upwork_earned_comes_from_snapshot_contracts(self):
        old = self.add(days_ago=5, earned=111)  # a stale stored amount must not show
        linked = self.add(days_ago=4, contract_id="c1")
        ojp = self.add(site="ojp", days_ago=3, stages=("sent", "hired"), earned=100)
        self.snap(contracts=[
            {"contract_id": "c1", "job_id": "job2", "earned_gross": 400, "earned_net": 360},
            {"contract_id": "c9", "job_id": "nope", "earned_gross": 70, "earned_net": 63}])
        s = api.state(self.conn, TODAY)
        rows = {r["id"]: r for r in s["rows"]}
        self.assertIsNone(rows[old]["earned"])
        self.assertEqual((rows[linked]["earned"], rows[linked]["running_balance"]), (400, 400))
        self.assertEqual((rows[ojp]["earned"], rows[ojp]["running_balance"]), (100, 500))
        self.assertTrue(rows[ojp]["posted_stamp"])
        self.assertEqual(s["unlinked_contracts"], [{"contract_id": "c9", "earned": 70}])

    def test_goal_counts_only_chosen_sites(self):
        self.add(site="ojp", stages=("sent", "hired"), earned=100)
        self.snap()
        self.assertEqual(api.state(self.conn, TODAY)["goal"]["earned"], 1240)
        settings.set(self.conn, "sites_counted", ["upwork", "ojp"])
        self.assertEqual(api.state(self.conn, TODAY)["goal"]["earned"], 1340)
        settings.set(self.conn, "sites_counted", ["ojp"])
        self.assertEqual(api.state(self.conn, TODAY)["goal"]["earned"], 100)

    def test_ojp_earnings_enter_pace_when_typed_in_the_last_28_days(self):
        settings.set(self.conn, "sites_counted", ["ojp"])
        app_id = self.add(site="ojp", stages=("sent", "hired"))
        self.edit(app_id, "earned", 400)
        self.edit(app_id, "earned", 600)
        self.assertEqual(api.state(self.conn, date.today())["goal"]["pace"], 150)

    def test_row_fields_status_and_readonly(self):
        sent = self.add(stages=("sent", "viewed", "replied"))
        dead = self.add(stages=("sent", "viewed", "dead"))
        saved = self.add(state="drafted", call="wait")
        skipped = self.add(state="drafted", call="use_for_wording")
        unsure = self.add(state="unknown")
        failed = self.add(state="failed")
        ojp = self.add(site="ojp")
        rows = {r["id"]: r for r in api.state(self.conn, TODAY)["rows"]}
        for key in ("site", "label", "link", "score", "call", "cost", "cost_unit", "status",
                    "earned", "running_balance", "notes", "follow_up", "posted_stamp",
                    "minutes_after_post", "readonly_fields", "date", "peak", "reasons",
                    "text_sent", "subject", "history"):
            self.assertIn(key, rows[sent])
        self.assertEqual([rows[i]["status"] for i in (sent, dead, saved, skipped, unsure, failed)],
                         ["Replied", "Dead", "Saved", "Not sent", "Unconfirmed", "Not sent"])
        self.assertEqual((rows[dead]["peak"], rows[saved]["peak"]), ("Viewed", None))
        self.assertEqual(rows[sent]["date"], "2026-11-25")
        self.assertIn("status", rows[sent]["readonly_fields"])
        self.assertIn("earned", rows[sent]["readonly_fields"])
        self.assertNotIn("status", rows[ojp]["readonly_fields"])
        self.assertNotIn("earned", rows[ojp]["readonly_fields"])
        self.assertNotIn("notes", rows[sent]["readonly_fields"])
        self.assertEqual([h["stage"] for h in rows[sent]["history"]], ["sent", "viewed", "replied"])

    def test_judged_jobs_without_an_application_are_read_only_rows(self):
        app_id = self.add()
        calls = ["wait", "park", "submit_now", "skip", "scam", "use_for_wording", None]
        with self.conn:
            for n, call in enumerate(calls):
                self.conn.execute(
                    "INSERT INTO jobs (site, job_id, label, call, judged_at) VALUES (?,?,?,?,?)",
                    ("upwork" if n % 2 else "ojp", "only%d" % n, "Judged %s" % call, call, utc(TODAY)))
        rows = api.state(self.conn, TODAY)["rows"]
        only = {r["call"]: r for r in rows if r["id"] != app_id}
        self.assertEqual(len(rows), 7)  # one application, six judged jobs; the unjudged one is left out
        self.assertEqual({c: r["status"] for c, r in only.items()},
                         {"wait": "Saved", "park": "Saved", "submit_now": "Saved", "skip": "Not sent",
                          "scam": "Not sent", "use_for_wording": "Not sent"})
        self.assertEqual(len({r["id"] for r in rows}), 7)
        for row in only.values():
            for field in ("notes", "follow_up", "status", "earned", "interview_mark", "score"):
                self.assertIn(field, row["readonly_fields"] + ["interview_mark"])
                value = True if field == "interview_mark" else "x"
                status, _ = api.edit(self.conn, {"id": row["id"], "field": field, "value": value})
                self.assertEqual(status, 400, field)
        self.assertEqual(self.edit_rows(), [])
        self.assertEqual(api.state(self.conn, TODAY)["insights"]["figures"]["sent"], 1)

    def test_only_web_links_reach_the_page(self):
        bad = self.add(link="javascript:alert(1)")
        self.assertIsNone(self.row(bad)["link"])

    def test_ojp_has_no_viewed_rate(self):
        self.add(site="ojp", stages=("sent", "replied"))
        self.add()
        viewed = api.state(self.conn, TODAY)["insights"]["sites"]["rows"][0]
        self.assertEqual(viewed["step"], "Viewed")
        self.assertIsNone(viewed["ojp"]["rate"])
        self.assertEqual(viewed["upwork"]["rate"], 0)

    def test_insight_figures_bands_and_weeks(self):
        self.add(score=85, minutes=5, cost=16, stages=("sent", "replied"), contract_id="c1")
        self.add(score=55, minutes=400, cost=8, days_ago=10)
        self.snap(contracts=[{"contract_id": "c1", "job_id": "job1",
                              "earned_gross": 360, "earned_net": 300}])
        i = api.state(self.conn, TODAY)["insights"]
        f = i["figures"]
        self.assertEqual((f["sent"], f["replied"], f["reply_rate"]), (2, 1, 50))
        self.assertEqual((f["connects_spent"], f["upwork_replies"], f["upwork_hires"]), (24, 1, 1))
        self.assertEqual((f["connects_per_reply"], f["connects_per_hire"], f["earned_per_connect"]),
                         (24, 24, 15.0))
        self.assertEqual([r["sent"] for r in i["score_bands"]["rows"]], [1, 0, 0, 1])
        self.assertEqual([r["rate"] for r in i["speed_bands"]["rows"]], [100, 0, 0, 0])
        self.assertEqual(len(i["week"]["rows"]), 8)
        self.assertEqual(i["week"]["rows"][-1]["week_start"], "2026-11-20")
        self.assertEqual([r["sent"] for r in i["week"]["rows"][-2:]], [1, 1])


class StylesTest(_Base):
    def test_state_carries_the_per_site_style_counts(self):
        self.add(style="A", stages=("sent", "viewed", "replied"))
        self.add(site="ojp", style="B", stages=("sent",), cost=1)
        styles = api.state(self.conn, TODAY)["styles"]
        self.assertEqual(styles, api.funnel.style_stats(self.conn))
        self.assertEqual([(x["site"], x["style"], x["sent"], x["opened"], x["replied"]) for x in styles],
                         [("upwork", "A", 1, 1, 1), ("upwork", "B", 0, 0, 0),
                          ("ojp", "A", 0, None, 0), ("ojp", "B", 1, None, 0)])


class TitleTest(unittest.TestCase):
    def test_titles_steady_within_three_points(self):
        for first, last in ((20, 20), (20, 22), (20, 18)):
            self.assertEqual(api.week_title(first, last), "Replies are holding steady")

    def test_title_thresholds(self):
        for args, want in (((20, 23), "Replies are climbing"), ((20, 17), "Replies are slipping")):
            self.assertEqual(api.week_title(*args), want)
        for args, want in (
                ((20, 20), "Scores are not predicting replies yet"),
                ((20, 10), "Scores are not predicting replies yet"),
                ((20, 29), "Higher scores get slightly more replies"),
                ((20, 30), "Higher scores get more replies")):
            self.assertEqual(api.score_title(*args), want, args)
        for rates, average, want in (
                ([27, 20, 22, 20], 22, "Speed makes little difference yet"),   # spread 7
                ([28, 20, 20, 20], 22, "Apply within 15 minutes"),             # spread 8
                ([40, 30, 10, 5], 20, "Apply within an hour"),
                ([10, 30, 40, 20], 25, "Faster applications get more replies")):
            self.assertEqual(api.speed_title(rates, average), want, rates)
        for upwork, ojp, want in (
                (20, 27, "Both sites reply about the same"), (27, 20, "Both sites reply about the same"),
                (20, 28, "OnlineJobs replies more often"), (28, 20, "Upwork replies more often")):
            self.assertEqual(api.site_title(upwork, ojp), want, (upwork, ojp))

    def test_percent_rounds_half_up_like_the_prototype(self):
        self.assertEqual(api.percent(1, 8), 13)
        self.assertEqual(api.percent(0, 0), 0)


class EditTest(_Base):
    def assertRejected(self, body):
        before = (self.edit_rows(), [tuple(r) for r in self.conn.execute("SELECT * FROM events")],
                  [tuple(r) for r in self.conn.execute("SELECT * FROM applications")],
                  [tuple(r) for r in self.conn.execute("SELECT * FROM jobs")])
        status, payload = api.edit(self.conn, body)
        self.assertEqual(status, 400, body)
        self.assertIn("error", payload)
        after = (self.edit_rows(), [tuple(r) for r in self.conn.execute("SELECT * FROM events")],
                 [tuple(r) for r in self.conn.execute("SELECT * FROM applications")],
                 [tuple(r) for r in self.conn.execute("SELECT * FROM jobs")])
        self.assertEqual(before, after, body)

    def test_upwork_status_edit_rejected(self):
        app_id = self.add()
        for field, value in (("status", "Hired"), ("status", "Dead"), ("earned", 500),
                             ("interview_mark", False), ("interview_mark", "yes"),
                             ("interview_mark", 1)):
            self.assertRejected({"id": app_id, "field": field, "value": value})

    def test_upwork_interview_mark_adds_event(self):
        app_id = self.add()
        self.assertEqual(self.edit(app_id, "interview_mark", True)[0], 200)
        self.assertEqual(self.events(app_id), {"sent": "upwork", "interview": "user"})
        self.assertEqual(len(self.edit_rows()), 1)
        self.assertEqual(self.row(app_id)["status"], "Interview")

    def test_interview_mark_needs_a_sent_upwork_application(self):
        for app_id in (self.add(state="drafted"), self.add(site="ojp")):
            self.assertRejected({"id": app_id, "field": "interview_mark", "value": True})

    def test_ojp_status_edit_allowed_and_logged(self):
        app_id = self.add(site="ojp")
        self.assertEqual(self.edit(app_id, "status", "Hired")[0], 200)
        self.assertEqual(self.events(app_id), {"sent": "ojp", "hired": "user"})
        self.assertEqual(self.edit(app_id, "earned", 250.5)[0], 200)
        self.assertEqual(self.row(app_id)["earned"], 250.5)
        log = self.edit_rows()
        self.assertEqual([(r["tbl"], r["row_id"], r["field"], r["old"], r["new"]) for r in log],
                         [("applications", app_id, "status", "Sent", "Hired"),
                          ("applications", app_id, "earned", None, "250.5")])
        self.assertTrue(all(r["at"] for r in log))

    def test_ojp_status_can_be_corrected_downward(self):
        app_id = self.add(site="ojp")
        self.edit(app_id, "status", "Hired")
        self.edit(app_id, "status", "Replied")
        self.assertEqual(self.row(app_id)["status"], "Replied")
        self.edit(app_id, "status", "Dead")
        self.assertEqual((self.row(app_id)["status"], self.row(app_id)["peak"]), ("Dead", "Replied"))
        self.edit(app_id, "status", "Sent")
        self.assertEqual(self.events(app_id), {"sent": "ojp"})

    def test_ojp_status_needs_a_sent_application_and_a_real_status(self):
        draft = self.add(site="ojp", state="drafted")
        sent = self.add(site="ojp")
        self.assertRejected({"id": draft, "field": "status", "value": "Hired"})
        for value in ("Saved", "Not sent", "Viewed", "hired", "", None, 3, ["Hired"]):
            self.assertRejected({"id": sent, "field": "status", "value": value})

    def test_score_edit_rejected(self):
        for app_id in (self.add(), self.add(site="ojp")):
            for field in ("score", "call", "link", "label", "cost", "text_sent", "state",
                          "contract_id", "job_pk", "id", "reasons", "notes = '', score"):
                self.assertRejected({"id": app_id, "field": field, "value": 99})
            self.assertRejected({"id": app_id, "field": "notes", "value": "x", "score": 99})

    def test_notes_and_follow_up_on_both_sites(self):
        for app_id in (self.add(), self.add(site="ojp"), self.add(state="drafted")):
            self.assertEqual(self.edit(app_id, "notes", "Asked about pricing")[0], 200)
            self.assertEqual(self.edit(app_id, "follow_up", "2026-12-01")[0], 200)
            row = self.row(app_id)
            self.assertEqual((row["notes"], row["follow_up"]), ("Asked about pricing", "2026-12-01"))
            self.assertEqual(self.edit(app_id, "follow_up", "")[0], 200)
            self.assertIsNone(self.row(app_id)["follow_up"])
        self.assertEqual(len(self.edit_rows()), 9)

    def test_bad_values_and_bodies(self):
        ojp = self.add(site="ojp")
        for body in ({}, {"id": ojp}, {"id": ojp, "field": "notes"},
                     {"id": 999, "field": "notes", "value": "x"},
                     {"id": str(ojp), "field": "notes", "value": "x"},
                     {"id": True, "field": "notes", "value": "x"},
                     {"id": 2 ** 70, "field": "notes", "value": "x"},
                     {"id": ojp, "field": ["notes"], "value": "x"},
                     {"id": ojp, "field": "notes", "value": 5},
                     {"id": ojp, "field": "notes", "value": "x" * 2001},
                     {"id": ojp, "field": "follow_up", "value": "next week"},
                     {"id": ojp, "field": "follow_up", "value": "2026-13-01"},
                     {"id": ojp, "field": "earned", "value": -1},
                     {"id": ojp, "field": "earned", "value": "12"},
                     {"id": ojp, "field": "earned", "value": True},
                     {"id": ojp, "field": "earned", "value": float("inf")},
                     {"id": ojp, "field": "earned", "value": float("nan")},
                     {"id": ojp, "field": "earned", "value": 10 ** 400}):
            self.assertRejected(body)


class SettingTest(_Base):
    def save(self, key, value):
        return api.save_setting(self.conn, {"key": key, "value": value})

    def test_settings_non_editable_key_rejected(self):
        for key in ("weights", "voice_rules", "ojp_mode", "idle_minutes", "first_name",
                    "goal_start_date", "nope", None, ["rate"]):
            status, payload = self.save(key, 1)
            self.assertEqual(status, 400, key)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0], 0)
        self.assertEqual(self.edit_rows(), [])

    def test_every_editable_key_saves_and_is_logged(self):
        good = {"goal_amount": 25000, "goal_target_date": "2027-08-01", "goal_basis": "net",
                "sites_counted": ["upwork", "ojp"], "rate": 22.5, "rate_ladder": [25, 30],
                "hours_per_week": 25, "connects_budget_week": 0, "ap_policy": 3,
                "search_terms": ["n8n automation"], "phase_two_since": "2026-11-20"}
        self.assertEqual(sorted(good), sorted(settings.EDITABLE_FROM_PAGE))
        for key, value in good.items():
            self.assertEqual(self.save(key, value)[0], 200, key)
            self.assertEqual(settings.get(self.conn, key), value)
        self.assertEqual(sorted(r["field"] for r in self.edit_rows()), sorted(good))
        self.assertTrue(all(r["tbl"] == "settings" for r in self.edit_rows()))
        self.assertEqual({k: api.state(self.conn, TODAY)["settings"][k] for k in good}, good)

    def test_connects_budget_can_be_null_for_no_cap(self):
        self.assertEqual(self.save("connects_budget_week", None)[0], 200)
        self.assertIsNone(settings.get(self.conn, "connects_budget_week"))
        state = api.state(self.conn, TODAY)
        self.assertIsNone(state["settings"]["connects_budget_week"])
        self.assertIsNone(state["meters"]["connects_budget"])
        self.assertEqual(len(self.edit_rows()), 1)

    def test_phase_two_since_can_be_cleared(self):
        self.assertEqual(self.save("phase_two_since", "2026-11-20")[0], 200)
        self.assertEqual(self.save("phase_two_since", None)[0], 200)
        self.assertIsNone(settings.get(self.conn, "phase_two_since"))

    def test_invalid_values_rejected(self):
        for key, value in (
                ("goal_amount", 0), ("goal_amount", "20000"), ("goal_amount", None),
                ("goal_amount", float("inf")), ("goal_target_date", "June"),
                ("goal_basis", "after fees"), ("sites_counted", []), ("sites_counted", ["fiverr"]),
                ("sites_counted", "upwork"), ("rate", -5), ("rate", True), ("rate_ladder", 25),
                ("rate_ladder", ["25"]), ("hours_per_week", 200), ("connects_budget_week", -1),
                ("connects_budget_week", 1.5), ("ap_policy", 0), ("search_terms", [""]),
                ("search_terms", [1]), ("search_terms", ["x" * 101]),
                ("phase_two_since", "last week"), ("phase_two_since", ""),
                ("phase_two_since", "2026-13-40"), ("phase_two_since", True)):
            self.assertEqual(self.save(key, value)[0], 400, (key, value))
        self.assertEqual(self.edit_rows(), [])
        self.assertEqual(api.save_setting(self.conn, {"key": "rate"})[0], 400)


class ThroughServerTest(_Base):
    def test_routes_reach_the_api(self):
        app_id = self.add()
        server = app.make_server(lambda: db.connect(Path(self.tmp) / "t.sqlite"), "tok")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]

        def call(method, path, body=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request(method, path + "?t=tok", body=json.dumps(body) if body else None,
                             headers={"X-UJF-Token": "tok", "Origin": "http://127.0.0.1:%d" % port})
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally:
                conn.close()

        status, state = call("GET", "/api/state")
        self.assertEqual((status, state["rows"][0]["id"]), (200, app_id))
        self.assertEqual(call("POST", "/api/edit", {"id": app_id, "field": "notes", "value": "hi"})[0], 200)
        self.assertEqual(call("POST", "/api/edit", {"id": app_id, "field": "score", "value": 1})[0], 400)
        self.assertEqual(call("POST", "/api/settings", {"key": "rate", "value": 25})[0], 200)


if __name__ == "__main__":
    unittest.main()
