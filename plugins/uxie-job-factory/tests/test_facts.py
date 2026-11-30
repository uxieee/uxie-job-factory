from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import db, facts, settings  # noqa: E402

USER = {"rate": 20, "rate_floor": 15, "connects_budget_week": 100, "phase": 1}
FULL = {
    "hire_rate_percent": 80, "open_jobs": 1, "total_spent": 5000, "total_hires": 10,
    "avg_hourly_paid": 10, "posted_minutes_ago": 30, "proposals_tier": "5 to 10",
    "interviewing": 1, "invites_sent": 2, "connects_cost": 10, "budget_min": 10, "budget_max": 30,
}


def feature(name, job, **user):
    return facts.sheet(job, dict(USER, **user))["features"][name]


class FeatureTest(unittest.TestCase):
    def check(self, name, table, **user):
        for job, want in table:
            got = feature(name, job, **user)
            if want is None:
                self.assertIsNone(got, (name, job))
            else:
                self.assertIsNotNone(got, (name, job))
                self.assertAlmostEqual(got, want, places=6, msg=(name, job))

    def test_default_weights(self):
        self.assertEqual(settings.DEFAULTS["weights"], {
            "hire_rate": 15, "spend_per_hire": 15, "avg_rate_paid": 10, "freshness": 20,
            "competition": 15, "connects_cost": 10, "rate_fit": 15})
        self.assertEqual(set(facts.sheet({}, USER)["features"]), set(settings.DEFAULTS["weights"]))

    def test_hire_rate(self):
        self.check("hire_rate", [
            ({"hire_rate_percent": 80}, .8), ({"hire_rate_percent": 80, "open_jobs": 2}, .8),
            ({"hire_rate_percent": 80, "open_jobs": 3}, .64), ({"hire_rate_percent": 0}, 0),
            ({"hire_rate_percent": 140}, 1), ({"open_jobs": 3}, None), ({}, None)])

    def test_spend_per_hire(self):
        self.check("spend_per_hire", [
            ({"total_spent": 5000, "total_hires": 10}, .5),
            ({"total_spent": 90000, "total_hires": 3}, 1),
            ({"total_spent": 0, "total_hires": 0}, .5), ({"total_spent": 0}, .5),
            ({"total_spent": 500}, None), ({"total_spent": 500, "total_hires": 0}, None),
            ({"total_hires": 4}, None), ({}, None)])

    def test_avg_rate_paid(self):
        self.check("avg_rate_paid", [
            ({"avg_hourly_paid": 10}, .5), ({"avg_hourly_paid": 55}, 1),
            ({"avg_hourly_paid": 0}, None), ({}, None)])
        self.check("avg_rate_paid", [({"avg_hourly_paid": 10}, None)], rate=None)

    def test_freshness(self):
        self.check("freshness", [({"posted_minutes_ago": m}, v) for m, v in [
            (0, 1), (59, 1), (60, .8), (359, .8), (360, .5), (1439, .5), (1440, .2),
            (4319, .2), (4320, 0), (99999, 0)]] + [({}, None)])

    def test_competition(self):
        tiers = [("Less than 5", 1), ("5 to 10", .8), ("10 to 15", .6), ("15 to 20", .4),
                 ("20 to 50", .2), ("50+", .05)]
        self.check("competition", [({"proposals_tier": t}, v) for t, v in tiers])
        self.check("competition", [
            ({"proposals_tier": "Less than 5", "interviewing": 2}, .8),
            ({"proposals_tier": "Less than 5", "interviewing": 9}, .7),
            ({"proposals_tier": "50+", "interviewing": 3}, 0),
            ({"interviewing": 2}, None), ({"proposals_tier": "lots"}, None), ({}, None)])

    def test_connects_cost(self):
        self.check("connects_cost", [
            ({"connects_cost": 10}, .9), ({"connects_cost": 0}, 1), ({"connects_cost": 500}, 0),
            ({}, None)])
        self.check("connects_cost", [({"connects_cost": 10}, None)], connects_budget_week=0)

    def test_no_connects_cap_drops_the_feature_from_the_score(self):
        capped = facts.sheet(FULL, USER)
        out = facts.sheet(FULL, dict(USER, connects_budget_week=None))
        self.assertIsNone(out["features"]["connects_cost"])
        self.assertEqual((capped["known"], out["known"]), (7, 6))
        # The other weights renormalize: (15*.8 + 15*.5 + 10*.5 + 20 + 15*.7 + 15) / 90
        self.assertEqual(out["score"], 78)
        # The cost of a job no longer moves the score at all.
        self.assertEqual(facts.sheet(dict(FULL, connects_cost=500),
                                     dict(USER, connects_budget_week=None))["score"], 78)
        self.assertIn("Cost: 10 Connects. Weekly Connects budget: no cap.", out["lines"])
        self.assertIn("Cost: 10 Connects. Weekly Connects budget: 100.", capped["lines"])

    def test_rate_fit(self):
        self.check("rate_fit", [
            ({"budget_max": 15}, 1), ({"budget_max": 40}, 1), ({"budget_max": 14}, .6),
            ({}, None), ({"budget_max": 0}, None)])
        self.check("rate_fit", [({"budget_max": 14}, None)], rate_floor=None)
        self.check("rate_fit", [
            ({"budget_max": 10}, .5), ({"budget_max": 99}, 1), ({}, None)], phase=2)
        self.check("rate_fit", [({"budget_max": 14}, .6)], phase=None)

    def test_missing_tier_is_unknown_not_zero(self):
        job = dict(FULL)
        del job["proposals_tier"]
        out = facts.sheet(job, USER)
        self.assertIsNone(out["features"]["competition"])
        self.assertEqual(out["known"], 6)
        self.assertGreater(out["score"], facts.sheet(dict(job, proposals_tier="50+"), USER)["score"])

    def test_zero_spend_client_not_penalized(self):
        self.assertEqual(feature("spend_per_hire", {"total_spent": 0, "total_hires": 0}), .5)

    def test_bad_values_are_unknown(self):
        junk = {k: v for k, v in zip(FULL, ["n/a", None, True, [], "", float("nan"), 7, {}, "x",
                                            float("inf"), None, -5])}
        out = facts.sheet(junk, USER)
        self.assertEqual((out["known"], out["score"]), (0, None))

    def test_numeric_strings_are_read(self):
        self.assertEqual(feature("hire_rate", {"hire_rate_percent": "80"}), .8)

    def test_money_strings_parse(self):
        good = [("$1,198.34", 1198.34), ("400.00", 400), ("$30K+", 30000), ("$30k", 30000),
                ("1.5K", 1500), ("$0", 0), ("$0.00", 0), ("12,345,678", 12345678),
                ("$ 25", 25), (" $400.00 ", 400), ("500+", 500), ("$.50", .5)]
        for text, want in good:
            self.assertAlmostEqual(facts._num(text), want, places=6, msg=text)
        bad = ["", "$", "K", "+", "$K+", "1,19", "1,1983", ",100", "$$5", "-$5", "$-5",
               "30KK", "$1M+", "5-10", "$10 to $20", "USD 5", "5$", "$1.2.3", "++", "5+K",
               "unknown", "9" * 400, "$" + "9" * 400, "$\u0665", "$nan", "$inf", "$1e3",
               "$1_000"]
        for text in bad:
            self.assertIsNone(facts._num(text), text)
        job = {"total_spent": "$30K+", "total_hires": "20", "avg_hourly_paid": "$10.00",
               "budget_max": "$1,198.34", "connects_cost": "10", "budget_min": "400.00"}
        out = facts.sheet(job, USER)
        self.assertEqual((out["features"]["spend_per_hire"], out["features"]["avg_rate_paid"],
                          out["features"]["rate_fit"], out["known"]), (1, .5, 1, 4))
        text = "\n".join(out["lines"])
        self.assertIn("Client spend: $30,000. Hires: 20. Spend per hire: $1,500.", text)
        self.assertIn("Client budget: $400 to $1,198.34.", text)
        self.assertEqual(facts.sheet(dict.fromkeys(FULL, "about $5"), USER)["known"], 0)
        self.assertEqual(feature("spend_per_hire", {"total_spent": "$0.00"}), .5)


class ScoreTest(unittest.TestCase):
    def test_full_score(self):
        out = facts.sheet(FULL, USER)
        # 15*.8 + 15*.5 + 10*.5 + 20*1 + 15*.7 + 10*.9 + 15*1 = 79 of 100
        self.assertEqual((out["score"], out["known"]), (79, 7))

    def test_weights_renormalize_over_known_features(self):
        out = facts.sheet({"hire_rate_percent": 100, "posted_minutes_ago": 360, "connects_cost": 0},
                          USER)
        # (15*1 + 20*.5 + 10*1) / 45 = 77.8
        self.assertEqual((out["score"], out["known"]), (78, 3))

    def test_score_none_when_fewer_than_three_known(self):
        out = facts.sheet({"hire_rate_percent": 100, "posted_minutes_ago": 10}, USER)
        self.assertEqual((out["score"], out["known"]), (None, 2))

    def test_user_weights_override(self):
        w = dict(settings.DEFAULTS["weights"], freshness=0, hire_rate=100, connects_cost=0)
        out = facts.sheet({"hire_rate_percent": 50, "posted_minutes_ago": 0, "connects_cost": 0},
                          dict(USER, weights=w))
        self.assertEqual(out["score"], 50)
        zero = {k: 0 for k in w}
        self.assertIsNone(facts.sheet(FULL, dict(USER, weights=zero))["score"])


class LinesTest(unittest.TestCase):
    def test_lines_plain_and_no_em_dashes(self):
        for job, user in [(FULL, USER), ({}, USER), (FULL, dict(USER, phase=2)),
                          ({}, {"rate": None, "rate_floor": None, "connects_budget_week": None,
                                "phase": None})]:
            lines = facts.sheet(job, user)["lines"]
            self.assertTrue(lines)
            for line in lines:
                self.assertIsInstance(line, str)
                self.assertNotIn("—", line)
                self.assertNotIn("–", line)
                self.assertNotIn("None", line)

    def test_lines_cover_the_facts(self):
        text = "\n".join(facts.sheet(FULL, USER)["lines"])
        for bit in ("80%", "$500", "$10", "30 minutes", "5 to 10", "Interviewing: 1",
                    "Invites sent: 2", "10 Connects", "$30", "79", "ours"):
            self.assertIn(bit, text)

    def test_missing_inputs_show_unknown(self):
        text = "\n".join(facts.sheet({}, USER)["lines"])
        self.assertGreaterEqual(text.count("unknown"), 6)


READING = {"client": "direct owner", "sees_first": "cover letter",
           "entry": "we lost two weeks to this", "crowd": "years of experience",
           "fact": "none", "register": "blunt"}


class ReadingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.conn = db.connect(Path(tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def record(self, job_id="~demo", call="submit_now", **more):
        return facts.record(self.conn, "upwork", job_id, None, "Demo", call, None, None, None,
                            None, None, None, **more)

    def stored(self, pk):
        return tuple(self.conn.execute(
            "SELECT reading, reading_saved_at, checks FROM jobs LEFT JOIN applications "
            "ON job_pk = jobs.id WHERE jobs.id = ?", (pk,)).fetchone())

    def test_reading_round_trips(self):
        for reading in (READING, dict(READING, why="they are tired of it")):
            pk = self.record(reading=reading)
            self.assertEqual(facts.reading(self.conn, pk), reading)
        self.assertRegex(self.stored(pk)[1], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertIsNone(facts.reading(self.conn, 999))

    def test_records_work_without_a_reading(self):
        for call in ("skip", "scam", "submit_now"):
            pk = self.record(job_id=call, call=call)
            self.assertEqual(self.stored(pk), (None, None, None))
            self.assertIsNone(facts.reading(self.conn, pk))

    def test_judging_again_without_a_reading_keeps_it_and_its_date(self):
        pk = self.record(reading=READING)
        with self.conn:
            self.conn.execute("UPDATE jobs SET reading_saved_at = '2026-01-01T00:00:00Z'")
        self.record(call="park")
        self.assertEqual((facts.reading(self.conn, pk), self.stored(pk)[1]),
                         (READING, "2026-01-01T00:00:00Z"))
        newer = dict(READING, entry="a second quote")
        self.record(reading=newer)
        self.assertEqual(facts.reading(self.conn, pk), newer)
        self.assertGreater(self.stored(pk)[1], "2026-01-02")

    def test_a_bad_reading_is_refused_and_nothing_is_written(self):
        bad = ["text", [], {}, dict(READING, extra="x"), dict(READING, why=""),
               dict(READING, why=None), dict(READING, entry="  "), dict(READING, client=5),
               dict(READING, fact=None)]
        bad += [{k: v for k, v in READING.items() if k != missing} for missing in READING]
        for value in bad:
            with self.assertRaises(ValueError, msg=value):
                self.record(reading=value)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.conn = db.connect(Path(self.tmp) / "t.sqlite")
        self.addCleanup(self.conn.close)

    def record(self, job_id="~01", call="submit_now", sheet=None, site="upwork", **kw):
        args = dict(link="https://example.test/j", label="Demo label", reasons=["a", "b"],
                    bid=25.0, cost=12, cost_unit="connects", minutes_after_post=40)
        args.update(kw)
        return facts.record(self.conn, site, job_id, args.pop("link"), args.pop("label"), call,
                            args.pop("reasons"), sheet or facts.sheet(FULL, USER), args.pop("bid"),
                            args.pop("cost"), args.pop("cost_unit"), args.pop("minutes_after_post"),
                            **args)

    def row(self, pk):
        return self.conn.execute("SELECT * FROM jobs WHERE id=?", (pk,)).fetchone()

    def test_record_upserts_by_site_and_job_id(self):
        first = self.record()
        again = self.record(call="skip", reasons="closed", label="New label")
        self.assertEqual(first, again)
        self.assertNotEqual(first, self.record(site="ojp", cost_unit="ap"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 2)
        r = self.row(first)
        self.assertEqual((r["call"], r["reasons"], r["label"], r["score"], r["score_inputs_known"]),
                         ("skip", "closed", "New label", 79, 7))
        self.assertTrue(r["judged_at"])

    def test_numeric_fields_must_be_numbers(self):
        # These columns reach the command center unescaped, so text is refused at the door.
        bad = "<img src=x onerror=alert(1)>"
        cases = [dict(sheet={"score": bad, "known": 7}), dict(sheet={"score": 50, "known": "7"}),
                 dict(bid=bad), dict(cost=bad), dict(cost=True), dict(minutes_after_post="40"),
                 dict(cost=float("nan"))]
        for kw in cases:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.record(**kw)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
        r = self.row(self.record(sheet={"score": None, "known": 2}, bid=None, cost=None,
                                 minutes_after_post=None))
        self.assertIsNone(r["score"])

    def test_list_reasons_stored_one_per_line(self):
        self.assertEqual(self.row(self.record())["reasons"], "a\nb")

    def test_raw_saved_at_only_with_upwork_raw_fields(self):
        r = self.row(self.record())
        self.assertIsNone(r["raw_saved_at"])
        for job_id, kw in (("t", {"upwork_title": "Raw title"}),
                           ("p", {"upwork_posted_at": "2026-11-26T00:00:00Z"})):
            self.assertTrue(self.row(self.record(job_id=job_id, **kw))["raw_saved_at"], job_id)

    def test_rejudge_without_raw_fields_keeps_their_age(self):
        pk = self.record(upwork_title="Raw", upwork_posted_at="2026-11-01T00:00:00Z")
        with self.conn:
            self.conn.execute("UPDATE jobs SET raw_saved_at='2026-11-01T00:00:00Z', saved_state='park'")
        self.record(bid=None, cost=None, cost_unit=None, minutes_after_post=None, link=None)
        r = self.row(pk)
        self.assertEqual((r["upwork_title"], r["raw_saved_at"]), ("Raw", "2026-11-01T00:00:00Z"))
        self.assertEqual((r["bid"], r["cost"], r["cost_unit"], r["minutes_after_post"], r["link"],
                          r["saved_state"]),
                         (25.0, 12, "connects", 40, "https://example.test/j", "park"))

    def test_new_raw_fields_never_make_an_old_one_look_fresh(self):
        pk = self.record(upwork_title="Old title", upwork_posted_at="2026-10-01T00:00:00Z")
        self.record(upwork_title="New title")
        r = self.row(pk)
        self.assertEqual((r["upwork_title"], r["upwork_posted_at"]), ("New title", None))

    def test_bad_call_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.record(call="maybe")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)


class BudgetTypeTest(unittest.TestCase):
    def test_fixed_price_rate_fit_unknown(self):
        fixed = facts.sheet(dict(FULL, budget_type="fixed"), USER)
        self.assertIsNone(fixed["features"]["rate_fit"])
        without = facts.sheet({k: v for k, v in FULL.items() if k != "budget_max"}, USER)
        self.assertEqual((fixed["score"], fixed["known"]), (without["score"], 6))
        self.assertIsNone(feature("rate_fit", dict(FULL, budget_type="fixed"), phase=2))

    def test_missing_budget_type_keeps_hourly_rule(self):
        for job in (FULL, dict(FULL, budget_type="hourly")):
            self.assertEqual(feature("rate_fit", job), 1.0)
            self.assertEqual(feature("rate_fit", dict(job, budget_max=10)), 0.6)
            self.assertEqual(feature("rate_fit", dict(job, budget_max=10), phase=2), 0.5)

    def test_zero_spend_line_says_new_client(self):
        for job in ({"total_spent": 0}, {"total_spent": 0, "total_hires": 0}):
            line = facts.sheet(job, USER)["lines"][1]
            self.assertIn("Spend per hire: new client, no spend yet.", line)
        self.assertIn("Spend per hire: unknown.", facts.sheet({}, USER)["lines"][1])


if __name__ == "__main__":
    unittest.main()
