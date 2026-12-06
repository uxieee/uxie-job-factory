from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

PKG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG))

from ujf import actions, cli, db, facts, funnel, gate, ledger, paths, settings  # noqa: E402

COMMANDS = {"init", "settings", "prune", "stuck", "judge", "draft", "measure", "await", "readback",
            "event",
            "snapshot", "summary", "export", "migrate", "profile-change", "scoreboard",
            "paste-sent", "worksheet", "proof", "keywords", "qbank", "hooks", "style", "sent",
            "sent-check", "outside-sent", "outside-undo"}
UP = "mcp__upwork__upwork__"
OJP = "mcp__plugin_uxie-job-factory-ojp_ojp__"
FIXTURES = PKG / "tests" / "fixtures"


READING = {"client": "direct owner", "sees_first": "cover letter", "entry": "the queue never ends",
           "crowd": "years of experience", "fact": "none", "register": "blunt"}


def letter(job_pk, text, **more):
    """A draft file with everything the draft command asks for."""
    return dict({"job_pk": job_pk, "subject": None, "text": text, "style": "A",
                 "grabber": "their own word in capitals, because they said it twice"}, **more)


def snapshot_data(**more):
    data = {"taken_at": date.today().isoformat() + "T00:00:00Z", "review_ratings": [],
            "earnings_total_gross": 1240, "earnings_total_net": 1100,
            "earnings_last_28d_gross": 1240, "earnings_last_28d_net": 1100,
            "connects_balance": 80, "connects_spent_week": 126, "jss": None, "ap_balance": None,
            "earnings_by_week": [], "contracts": []}
    data.update(more)
    return data


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        old = os.environ.get("UJF_HOME")
        self.addCleanup(lambda: os.environ.pop("UJF_HOME", None) if old is None
                        else os.environ.__setitem__("UJF_HOME", old))
        self.home = Path(self.tmp) / "home"
        os.environ["UJF_HOME"] = str(self.home)
        self.count = 0

    def file(self, value):
        self.count += 1
        path = Path(self.tmp) / ("in%d.json" % self.count)
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def run_cli(self, *argv, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            got = cli.main([str(a) for a in argv])
        self.assertEqual(got, code, (argv, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue()) if out.getvalue() else None

    def db(self):
        conn = db.connect()
        self.addCleanup(conn.close)
        return conn

    def job(self, job_id="~demo1", site="upwork", style="A", **more):
        record = dict({"site": site, "job_id": job_id, "label": "Demo job", "call": "submit_now",
                       "reading": READING}, **more)
        job_pk = self.run_cli("judge", "record", "--json-file", self.file(record))["job_pk"]
        if style is not None:
            self.assign(job_pk, style)
        return job_pk

    def assign(self, job_pk, style):
        with self.db() as conn:
            conn.execute("UPDATE jobs SET style = ? WHERE id = ?", (style, job_pk))

    def draft(self, job_pk):
        return self.run_cli("draft", "--json-file", self.file(
            letter(job_pk, "Opening for job %d" % job_pk, subject="S")))["application_id"]


class SetupTest(Base):
    def test_init_creates_db(self):
        out = self.run_cli("init")
        self.assertEqual(out, {"home": str(self.home), "database": str(self.home / "ujf.sqlite")})
        self.assertTrue((self.home / "ujf.sqlite").is_file())
        self.run_cli("init")  # safe to repeat

    def test_other_commands_do_not_create_the_database(self):
        for argv in (["prune"], ["stuck"], ["summary"], ["settings", "get", "rate"],
                     ["export", "--out", Path(self.tmp) / "x.csv"]):
            self.assertEqual(self.run_cli(*argv, code=1), {"error": "Run /job-setup first"}, argv)
        self.assertFalse((self.home / "ujf.sqlite").exists())

    def test_settings_get_and_set(self):
        self.run_cli("init")
        self.assertEqual(self.run_cli("settings", "get", "ap_policy"),
                         {"key": "ap_policy", "value": 3})
        self.assertEqual(self.run_cli("settings", "set", "rate", "--json-file", self.file(20)),
                         {"key": "rate", "value": 20})
        self.assertEqual(self.run_cli("settings", "get", "rate")["value"], 20)
        self.assertIn("error", self.run_cli("settings", "get", "nope", code=1))

    def test_bad_input_prints_a_json_error(self):
        self.run_cli("init")
        broken = Path(self.tmp) / "broken.json"
        broken.write_text("{")
        for argv in (["draft", "--json-file", broken],
                     ["draft", "--json-file", Path(self.tmp) / "missing.json"],
                     ["draft", "--json-file", self.file([1])],
                     ["draft", "--json-file", self.file({"job_pk": 999, "subject": "", "text": ""})],
                     ["draft", "--json-file", self.file({"job_pk": 1})],
                     ["readback", "--app", 999, "--found", "true"],
                     ["event", "--app", 999, "--stage", "replied", "--source", "user"],
                     ["snapshot", "--json-file", self.file({})]):
            out = self.run_cli(*argv, code=1)
            self.assertEqual(list(out), ["error"], argv)

    def test_subcommand_list_and_help_through_python_m(self):
        self.assertEqual(set(cli._REGISTRY), COMMANDS)
        done = subprocess.run([sys.executable, "-m", "ujf", "--help"], cwd=str(PKG),
                              capture_output=True, text=True, timeout=30,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(done.returncode, 0)
        for name in COMMANDS:
            self.assertIn(name, done.stdout)

    def test_no_approve_subcommand(self):
        self.run_cli("init")
        for argv in (["approve", "1"], ["approve-numbers", "1"], ["yes", "1"],
                     ["await", "approve"], ["judge", "approve"]):
            self.run_cli(*argv, code=2)
        source = (PKG / "ujf" / "cli.py").read_text()
        for word in ("approve_numbers", "mark_approved", "approval", "capture", "mark_used"):
            self.assertNotIn(word, source)


class LedgerCommandsTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def test_judge_sheet_uses_settings_and_writes_nothing(self):
        for key, value in (("rate", 22), ("rate_floor", 18),
                           ("weights", dict(settings.DEFAULTS["weights"], freshness=100))):
            self.run_cli("settings", "set", key, "--json-file", self.file(value))
        job = {"hire_rate_percent": 50, "posted_minutes_ago": 30, "proposals_tier": "20 to 50",
               "connects_cost": 12}
        out = self.run_cli("judge", "sheet", "--json-file", self.file({"job": job}))
        text = "\n".join(out["lines"])
        self.assertIn("Your floor: $18. Your rate: $22.", text)
        self.assertNotIn("Phase", text)  # unknown without a snapshot
        want = facts.sheet(job, {"rate": 22, "rate_floor": 18, "connects_budget_week": 150,
                                 "phase": None, "weights": self.run_cli(
                                     "settings", "get", "weights")["value"]})
        self.assertEqual(out["score"], want["score"])
        self.assertEqual(self.db().execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
        self.run_cli("snapshot", "--json-file", self.file(snapshot_data(review_ratings=[5])))
        out = self.run_cli("judge", "sheet", "--json-file", self.file({"job": job}))
        self.assertIn("Phase 2.", "\n".join(out["lines"]))

    def test_draft_reports_length_and_the_client_preview(self):
        # The client sees only the first lines in the proposal list, so every draft is measured.
        pk = self.job(bid=20, cost=12, cost_unit="connects", sheet={"score": 70, "known": 5})
        short = "Hi Dana,\n\nYour returns queue sounds fixable.\n\nSam"
        out = self.run_cli("draft", "--json-file", self.file(letter(pk, short)))
        self.assertEqual(out["chars"], len(short))
        self.assertEqual(out["preview"], "Hi Dana, Your returns queue sounds fixable. Sam")
        self.assertFalse(out["preview_cut"])
        self.assertFalse(out["long"])
        long_text = "Hi Dana,\n\n" + "word " * 80
        out = self.run_cli("draft", "--json-file", self.file(
            letter(pk, long_text, over_reason="they asked for a long one")))
        self.assertEqual(len(out["preview"]), 180)
        self.assertTrue(out["preview_cut"])
        self.assertTrue(out["long"])

    def measure(self, value, code=0):
        return self.run_cli("measure", "--json-file", self.file(value), code=code)

    def test_measure_three_candidates_writes_nothing(self):
        database = self.home / "ujf.sqlite"
        before = database.read_bytes()
        long = "Hi Dana,\n\n" + "tidy " * 60
        out = self.measure({"site": "upwork", "candidates": ["Short one.", long, "  A\n\nB  "]})
        self.assertEqual(out["site"], "upwork")
        self.assertNotIn("subject", out)
        a, b, c = out["candidates"]
        self.assertEqual(a, {"chars": 10, "preview": "Short one.", "cut": False})
        self.assertEqual((b["chars"], len(b["preview"]), b["cut"]), (len(long), 180, True))
        self.assertTrue(b["preview"].startswith("Hi Dana, tidy tidy"))
        self.assertEqual(c, {"chars": 8, "preview": "A B", "cut": False})
        self.assertEqual(database.read_bytes(), before)
        self.assertFalse((self.home / "ujf.sqlite-wal").exists()
                         and (self.home / "ujf.sqlite-wal").stat().st_size)

    def test_measure_ojp_subject(self):
        subject = "Your Shopify returns, sorted in a week " + "x" * 40
        out = self.measure({"site": "ojp", "candidates": ["Body"], "subject": subject})
        self.assertEqual(out["subject"], {"chars": len(subject), "preview": subject[:60],
                                          "cut": True})
        self.assertEqual(self.measure({"site": "ojp", "candidates": ["B"], "subject": "Hi"})[
            "subject"], {"chars": 2, "preview": "Hi", "cut": False})

    def test_measure_cut_starts_one_past_the_limit(self):
        out = self.measure({"site": "upwork", "candidates": ["a" * 180, "a" * 181]})
        self.assertEqual([(len(c["preview"]), c["cut"]) for c in out["candidates"]],
                         [(180, False), (180, True)])
        for length, cut in ((60, False), (61, True)):
            got = self.measure({"site": "ojp", "candidates": ["b"], "subject": "s" * length})
            self.assertEqual((len(got["subject"]["preview"]), got["subject"]["cut"]), (60, cut))

    def test_draft_preview_cut_and_long_start_one_past_the_limit(self):
        pk = self.job()
        for length, cut, long in ((180, False, False), (181, True, False),
                                  (260, True, False), (261, True, True)):
            out = self.run_cli("draft", "--json-file", self.file(
                letter(pk, "a" * length, over_reason="boundary test")))
            self.assertEqual((out["preview_cut"], out["long"]), (cut, long), length)

    def test_measure_needs_no_database_and_rejects_bad_input(self):
        os.environ["UJF_HOME"] = str(Path(self.tmp) / "empty")
        self.assertEqual(len(self.measure({"site": "upwork", "candidates": ["a"]})["candidates"]), 1)
        for bad in ({}, {"site": "upwork"}, {"site": "linkedin", "candidates": ["a"]},
                    {"site": "upwork", "candidates": []}, {"site": "upwork", "candidates": "a"},
                    {"site": "upwork", "candidates": ["a", 5]},
                    {"site": "upwork", "candidates": ["a"], "subject": "s"},
                    {"site": "ojp", "candidates": ["a"], "subject": 5},
                    {"site": "upwork", "candidates": ["a"], "extra": 1}):
            self.assertIn("error", self.measure(bad, code=1), bad)
        self.assertFalse((Path(self.tmp) / "empty").exists())

    def test_judge_record_takes_a_reading(self):
        reading = {"client": "agency", "sees_first": "after the code word",
                   "entry": "please just reply fast", "why": "they were left waiting",
                   "crowd": "a list of tools", "fact": "none", "register": "warm"}
        pk = self.job(reading=reading)
        self.assertEqual(facts.reading(self.db(), pk), reading)
        self.job(job_id="~skipped", call="skip")
        out = self.run_cli("judge", "record", "--json-file", self.file(
            {"site": "upwork", "job_id": "~bad", "label": "L", "call": "park",
             "reading": {"client": "agency"}}), code=1)
        self.assertIn("reading", out["error"])
        # The quote is post text: the export must not carry it.
        target = Path(self.tmp) / "out.csv"
        self.run_cli("export", "--out", target)
        self.assertIn("Demo job", target.read_text(encoding="utf-8"))
        self.assertNotIn("reply fast", target.read_text(encoding="utf-8"))

    def test_judge_record_draft_stuck_readback_event(self):
        pk = self.job(bid=20, cost=12, cost_unit="connects", sheet={"score": 70, "known": 5})
        self.assertEqual(self.db().execute("SELECT score FROM jobs").fetchone()[0], 70)
        self.assertIn("error", self.run_cli("judge", "record", "--json-file", self.file(
            {"site": "upwork", "job_id": "x", "label": "l", "call": "skip", "bidd": 1}), code=1))
        app = self.draft(pk)
        self.assertEqual(self.run_cli("stuck"), {"stuck": []})
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = 'unknown'")
        (row,) = self.run_cli("stuck")["stuck"]
        self.assertEqual((row["id"], row["state"], row["site"], row["job_id"]),
                         (app, "unknown", "upwork", "~demo1"))
        self.assertEqual(self.run_cli("readback", "--app", app, "--found", "false"),
                         {"application_id": app, "state": "unknown"})
        self.assertEqual(self.run_cli("readback", "--app", app, "--found", "true")["state"], "sent")
        self.run_cli("event", "--app", app, "--stage", "replied", "--source", "user")
        self.run_cli("event", "--app", app, "--stage", "bogus", "--source", "user", code=2)
        self.assertEqual(self.db().execute(
            "SELECT COUNT(*) FROM events WHERE stage = 'replied'").fetchone()[0], 1)
        self.run_cli("readback", "--app", app, "--found", "maybe", code=2)

    def test_snapshot_prune_and_profile_change(self):
        self.assertEqual(self.run_cli("snapshot", "--json-file", self.file(
            snapshot_data(taken_at="2020-01-01T00:00:00Z"))), {"snapshot_id": 1})
        self.assertEqual(self.run_cli("prune")["snapshots"], 1)
        self.run_cli("profile-change", "--site", "upwork", "--field", "title")
        row = self.db().execute("SELECT site, field, at FROM profile_changes").fetchone()
        self.assertEqual((row[0], row[1]), ("upwork", "title"))
        self.assertTrue(row[2].endswith("Z"))


class ProfileChangeListTest(Base):
    def test_profile_change_list(self):
        self.run_cli("init")
        self.assertEqual(self.run_cli("profile-change", "list"), {"profile_changes": []})
        with self.db() as conn:
            conn.executemany(
                "INSERT INTO profile_changes (site, field, at) VALUES (?, ?, ?)",
                [("upwork", "title", "2026-11-02T00:00:00Z"), ("ojp", "title", "2026-11-03T00:00:00Z"),
                 ("upwork", "skills", "2026-11-01T00:00:00Z"),
                 ("upwork", "overview", "2026-11-02T00:00:00Z")])
        before = list(self.db().iterdump())
        rows = self.run_cli("profile-change", "list")["profile_changes"]
        self.assertEqual([(r["site"], r["field"]) for r in rows],
                         [("ojp", "title"), ("upwork", "overview"), ("upwork", "title"),
                          ("upwork", "skills")])
        self.assertEqual(rows[0], {"site": "ojp", "field": "title", "at": "2026-11-03T00:00:00Z"})
        only = self.run_cli("profile-change", "list", "--site", "upwork")["profile_changes"]
        self.assertEqual([r["field"] for r in only], ["overview", "title", "skills"])
        self.run_cli("profile-change", "list", "--field", "title", code=1)
        for argv in ((), ("--site", "upwork"), ("--field", "title"),
                     ("--site", "upwork", "--field", " ")):
            self.run_cli("profile-change", *argv, code=1)
        self.run_cli("profile-change", "delete", code=2)
        self.run_cli("profile-change", "list", "--site", "x", code=2)
        self.assertEqual(list(self.db().iterdump()), before)


class PhaseSettingTest(Base):
    def test_judge_sheet_uses_the_phase_setting(self):
        self.run_cli("init")
        self.run_cli("settings", "set", "rate", "--json-file", self.file(40))
        job = self.file({"job": {"budget_max": 30}})

        def sheet():
            out = self.run_cli("judge", "sheet", "--json-file", job)
            return out["features"]["rate_fit"], " Phase 2." in out["lines"][6], \
                "Phase" in out["lines"][6]

        # No snapshot and no answer: the phase is not stated.
        self.assertEqual(sheet(), (None, False, False))
        self.run_cli("settings", "set", "phase_two_since", "--json-file", self.file("2026-11-27"))
        self.assertEqual(sheet(), (.75, True, True))
        self.run_cli("settings", "set", "phase_two_since", "--json-file", self.file("soon"),
                     code=1)


class DraftChecksTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")
        self.n = 0

    def new_job(self, **more):
        self.n += 1
        return self.job("~d%d" % self.n, **more)

    def send(self, pk, text, code=0, **more):
        return self.run_cli("draft", "--json-file", self.file(letter(pk, text, **more)), code=code)

    def refused(self, value):
        before = self.rows()
        out = self.run_cli("draft", "--json-file", self.file(value), code=1)
        self.assertEqual((list(out), self.rows()), (["error"], before), value)
        return out["error"]

    def rows(self):
        return [tuple(r) for r in self.db().execute("SELECT * FROM applications ORDER BY id")]

    def test_a_job_with_no_reading_is_refused(self):
        pk = self.new_job(reading=None)
        self.assertIn("reading", self.refused(letter(pk, "A fine opening line here")))
        self.assertIn("no job", self.refused(letter(999, "A fine opening line here")))
        # A reading whose quote has aged out still counts.
        pk = self.new_job()
        with self.db() as conn:
            conn.execute("UPDATE jobs SET reading_saved_at = '2000-01-01T00:00:00Z'")
        self.run_cli("prune")
        self.send(pk, "A fine opening line here")

    def test_a_grabber_must_be_named_but_its_words_are_not_judged(self):
        pk = self.new_job()
        for bad in (None, "", "   ", 5, ["wink"]):
            self.assertIn("grabber", self.refused(letter(pk, "Some opening", grabber=bad)), bad)
        value = letter(pk, "Some opening")
        del value["grabber"]
        self.assertIn("grabber", self.refused(value))
        self.send(pk, "Some opening", grabber="x")

    def test_style_must_be_a_or_b(self):
        pk = self.new_job()
        for bad in (None, "", "a", "C", "AB", 1):
            self.assertIn("style", self.refused(letter(pk, "Some opening", style=bad)), bad)
        value = letter(pk, "Some opening")
        del value["style"]
        self.assertIn("style", self.refused(value))
        for good in ("A", "B"):
            self.assign(pk, good)
            self.assertEqual(self.send(pk, "Some opening", style=good)["style"], good)

    def test_a_style_out_of_turn_needs_a_reason(self):
        pk = self.new_job()
        with mock.patch.object(ledger, "expected_style", return_value="B") as expected:
            self.assertIn("style_reason", self.refused(letter(pk, "Some opening", style="A")))
            self.assertEqual(expected.call_args[0][1], pk)
            for blank in ("", "  ", 5):
                self.refused(letter(pk, "Some opening", style="A", style_reason=blank))
            self.assertNotIn("style_reason", self.send(pk, "Some opening", style="B"))
            out = self.send(pk, "Some opening", style="A", style_reason="the user asked for it")
            self.assertEqual(out["style_reason"], "the user asked for it")

    def test_a_hook_block_over_240_needs_a_reason(self):
        pk = self.new_job()
        out = self.send(pk, "a" * 240)
        self.assertNotIn("over_reason", out)
        self.assertEqual(self.send(pk, "  " + "a" * 240 + "\n")["chars"], 243)
        self.assertIn("over_reason", self.refused(letter(pk, "a" * 241)))
        for blank in ("", " ", 3, None):
            self.refused(letter(pk, "a" * 241, over_reason=blank))
        out = self.send(pk, "a" * 241, over_reason="three things were asked for")
        self.assertEqual(out["over_reason"], "three things were asked for")

    def test_answers_are_measured_apart_from_the_hook_block(self):
        pk = self.new_job()
        out = self.send(pk, "a" * 240, answers=["Yes, I have.", "b" * 400])
        self.assertEqual(out["chars"], 240)
        self.assertEqual([(a["chars"], a["cut"], len(a["preview"])) for a in out["answers"]],
                         [(12, False, 12), (400, True, 180)])
        self.assertNotIn("answers", self.send(pk, "Another opening"))
        for bad in ("text", [5], [""], [None], {}):
            self.refused(letter(pk, "Some opening", answers=bad))

    def test_the_same_first_six_words_are_refused(self):
        first = "Your returns queue is eating your mornings, and I know that smell."
        self.send(self.new_job(), "Hi Dana,\n\n" + first)
        pk = self.new_job()
        for text in (first, "your RETURNS queue is eating your evenings too",
                     "Hello Sam!\n\nYour returns queue is eating your lunch",
                     "Good morning Dr. Lee, your returns queue is eating your day",
                     "Hey, your returns... queue is eating your week",
                     "Hi there. Your returns queue is eating your week"):
            self.assertIn("first six words", self.refused(letter(pk, text)), text)
        # Five matching words are not six.
        self.send(pk, "Your returns queue is eating my patience")

    def test_the_code_word_is_skipped_on_both_sides(self):
        self.send(self.new_job(), "PINEAPPLE.\n\nOne broken zap cost you a whole weekend",
                  code_word="pineapple")
        pk = self.new_job()
        for text, more in (("One broken zap cost you a Friday", {}),
                           ("Blue Whale! Hi Dana, one broken zap cost you a Friday",
                            {"code_word": "blue whale"}),
                           ("Hi Dana, KIWI one broken zap cost you a Friday",
                            {"code_word": "kiwi"})):
            # The stored letter still opens with its own code word.
            self.assertIn("first six words", self.refused(letter(pk, text, **more)), text)
        self.refused(letter(pk, "Fresh words here", code_word=5))

    def test_a_job_can_be_redrafted_and_short_openings_count(self):
        pk = self.new_job()
        for _ in range(3):
            self.send(pk, "The same opening for the same job, twice over")
        self.send(self.new_job(), "Short and sweet.")
        self.refused(letter(self.new_job(), "Short and sweet!"))
        self.send(self.new_job(), "Short and sweet and different")
        # A letter that is only a greeting has no opening words to compare.
        self.send(self.new_job(), "Hi Dana,")
        self.send(self.new_job(), "Hi Dana,")

    def test_the_code_word_is_saved_even_on_a_reused_failed_draft(self):
        pk = self.new_job()
        first = self.send(pk, "Mango. First try at this", code_word="mango")["application_id"]
        saved = lambda: self.db().execute(
            "SELECT code_word FROM applications WHERE id = ?", (first,)).fetchone()[0]
        self.assertEqual(saved(), "mango")
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = 'failed' WHERE id = ?", (first,))
        again = self.send(pk, "Papaya. Second try at this", code_word="papaya")
        self.assertEqual((again["application_id"], saved()), (first, "papaya"))

    def test_a_redrafted_job_is_compared_by_its_latest_letter(self):
        busy = self.new_job()
        self.send(busy, "The earlier wording that got thrown away entirely")
        self.send(busy, "The later wording that is really on file")
        self.refused(letter(self.new_job(), "The later wording that is really on file"))
        self.send(self.new_job(), "The earlier wording that got thrown away entirely")

    def test_curly_and_straight_apostrophes_are_the_same_word(self):
        self.send(self.new_job(), "Don\u2019t let one stuck zap ruin Friday")
        self.refused(letter(self.new_job(), "Don't let one stuck zap ruin Monday"))

    def test_only_the_last_twenty_openings_count_and_a_job_counts_once(self):
        old = "The very first opening that was ever written"
        self.send(self.new_job(), old)
        busy = self.new_job()
        for i in range(25):
            self.send(busy, "Redraft number %d of one single job" % i)
        for i in range(18):
            self.send(self.new_job(), "Filler %d takes one place in line" % i)
        self.refused(letter(self.new_job(), old))  # 20th newest job
        self.send(self.new_job(), "Filler last takes one place in line")
        self.send(self.new_job(), old)

    def test_a_partly_shared_opening_is_echoed_not_refused(self):
        a = self.send(self.new_job(),
                      "Hi Dana, nobody warns you that refunds pile up while you sleep.")
        self.assertEqual(a["echoes"], [])
        out = self.send(self.new_job(), "Bold claim: refunds pile up while you are at lunch.")
        self.assertEqual(out["echoes"], [{"application_id": a["application_id"],
                                          "shared": "refunds pile up while you"}])
        # Four words in a row is where it starts.
        four = self.send(self.new_job(), "Honestly, nobody warns you that nothing")
        self.assertIn({"application_id": a["application_id"], "shared": "nobody warns you that"},
                      four["echoes"])
        # Three shared words are ordinary English.
        self.assertEqual(self.send(self.new_job(), "My refunds pile up. Fix?")["echoes"], [])
        # One word changed within the first six.
        out = self.send(self.new_job(), "Nobody warns you about refunds pile")
        self.assertEqual([e["application_id"] for e in out["echoes"]], [a["application_id"]])
        # A run far past the preview is not an opening.
        far = "Zebra " * 40 + "refunds pile up while you sleep"
        self.assertEqual(self.send(self.new_job(), far, over_reason="r")["echoes"], [])


def hook(job_pk, **more):
    value = {"job_pk": job_pk, "gist": "the pain is the unread queue",
             "preview": "Your queue is not going to read itself, and you know it",
             "stands_on": "one made-up fact", "verdict": "picked", "reason": "", "style": "A"}
    value.update(more)
    return {k: v for k, v in value.items() if v is not DROP}


DROP = object()


class HooksTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def add(self, value, code=0):
        return self.run_cli("hooks", "add", "--json-file", self.file(value), code=code)

    def listed(self):
        return self.run_cli("hooks", "list")["hooks"]

    def stored(self):
        return self.db().execute("SELECT COUNT(*) FROM hooks").fetchone()[0]

    def test_each_verdict_is_stored_with_the_reason_word_for_word(self):
        pk = self.job("~h1", site="ojp")
        words = '  idk if that "reads" as real\u2019s voice \n\n really  '
        first = self.add(hook(pk, verdict="rejected", reason=words, style="B"))["hook_id"]
        self.add(hook(pk, reason=""))
        self.add(hook(pk, verdict="edited", reason="shorter",
                      final_preview="Your queue will not read itself"))
        rows = self.listed()
        self.assertEqual([r["verdict"] for r in rows], ["edited", "picked", "rejected"])
        oldest = rows[-1]
        self.assertTrue(oldest.pop("at").endswith("Z"))
        self.assertEqual(oldest, {
            "id": first, "job_pk": pk, "site": "ojp", "gist": "the pain is the unread queue",
            "preview": "Your queue is not going to read itself, and you know it",
            "stands_on": "one made-up fact", "verdict": "rejected", "reason": words,
            "final_preview": None, "application_id": None, "style": "B", "events": []})
        self.assertEqual(rows[1]["reason"], "")
        self.assertEqual(rows[0]["final_preview"], "Your queue will not read itself")

    def test_bad_hooks_are_refused_and_nothing_is_saved(self):
        pk, other = self.job("~h1"), self.job("~h2")
        foreign = self.draft(other)
        bad = [hook(999), hook(pk, verdict="liked"), hook(pk, verdict=DROP),
               hook(pk, style="C"), hook(pk, style=DROP), hook(pk, reason=DROP),
               hook(pk, reason=None), hook(pk, reason=4), hook(pk, verdict="edited"),
               hook(pk, verdict="edited", final_preview=" "), hook(pk, final_preview=5),
               hook(pk, application_id=999), hook(pk, application_id=foreign),
               hook(pk, site="upwork"), hook(pk, at="2000-01-01T00:00:00Z")]
        for key in ("gist", "preview", "stands_on"):
            bad += [hook(pk, **{key: v}) for v in (DROP, "", "  ", 7)]
        for value in bad:
            self.assertIn("error", self.add(value, code=1), value)
        self.assertEqual(self.stored(), 0)
        # The refusal says what is wrong, in words rather than a database or Python error.
        for value, says in ((hook(999), "no job 999"),
                            (hook(pk, verdict="liked"), "verdict must be one of"),
                            (hook(pk, style="C"), 'style must be "A" or "B"'),
                            (hook(pk, site="upwork"), "unknown keys: site"),
                            (hook(pk, at="2000-01-01T00:00:00Z"), "unknown keys: at")):
            self.assertIn(says, self.add(value, code=1)["error"], value)

    def test_list_returns_the_latest_12_of_every_verdict(self):
        pk = self.job("~h1")
        ids = [self.add(hook(pk, verdict="rejected" if i % 2 else "picked"))["hook_id"]
               for i in range(14)]
        rows = self.listed()
        self.assertEqual([r["id"] for r in rows], ids[:1:-1])
        self.assertEqual({r["verdict"] for r in rows}, {"picked", "rejected"})

    def test_what_happened_to_the_application_sits_beside_the_pick_only(self):
        pk = self.job("~h1")
        picked = self.add(hook(pk))["hook_id"]
        rejected = self.add(hook(pk, verdict="rejected"))["hook_id"]
        events = lambda: {r["id"]: r["events"] for r in self.listed()}
        self.assertEqual(events(), {picked: [], rejected: []})
        # Picked before there was a draft: the job's sent application is found by itself.
        app = self.draft(pk)
        self.run_cli("event", "--app", str(app), "--stage", "sent", "--source", "upwork")
        self.run_cli("event", "--app", str(app), "--stage", "viewed", "--source", "upwork")
        later = self.draft(pk)  # an unsent redraft takes nothing away
        self.assertNotEqual(app, later)
        self.assertEqual(events(), {picked: ["sent", "viewed"], rejected: []})
        # A hook that names its application shows that one's events.
        named = self.add(hook(pk, verdict="edited", final_preview="x y", application_id=later))
        self.assertEqual(events()[named["hook_id"]], [])
        refused = self.add(hook(pk, verdict="rejected", application_id=app))["hook_id"]
        self.assertEqual(events()[refused], [])
        # A newer application that was never sent stays out, whatever else it has.
        self.run_cli("event", "--app", str(later), "--stage", "dead", "--source", "user")
        self.assertEqual(events()[picked], ["sent", "viewed"])

    def test_a_picked_hook_counts_as_an_opening_for_other_jobs(self):
        source = self.job("~h1")
        self.add(hook(source, preview="Hi Dana, a picked hook nobody ever sent anywhere"))
        self.add(hook(source, verdict="rejected",
                      preview="This rejected line is free to come back"))
        self.add(hook(source, verdict="edited", preview="Before the edit this said other things",
                      final_preview="After the edit it says exactly this instead"))
        pk = self.job("~h2")
        check = lambda text, code=0, job=pk: self.run_cli(
            "draft", "--json-file", self.file(letter(job, text)), code=code)
        for text in ("A picked hook nobody ever sent anywhere else",
                     "After the edit it says exactly something new"):
            self.assertIn("hook", check(text, code=1)["error"], text)
        check("This rejected line is free to come back")
        check("Before the edit this said other things", job=self.job("~h3"))
        # The job the hook was picked for drafts from it.
        check("A picked hook nobody ever sent anywhere", job=source)
        out = check("Odd but a picked hook nobody ever opened", job=self.job("~h4"))
        self.assertEqual([e.get("hook_id") for e in out["echoes"] if "hook_id" in e], [1])

    def test_only_the_last_20_picked_hooks_count_and_code_words_are_skipped(self):
        first = self.job("~h1")
        self.run_cli("draft", "--json-file", self.file(
            letter(first, "Guava. Something else entirely was sent", code_word="guava")))
        self.add(hook(first, preview="Guava! The oldest picked hook of them all"))
        pk = self.job("~hx")
        again = lambda code: self.run_cli("draft", "--json-file", self.file(
            letter(pk, "The oldest picked hook of them all")), code=code)
        for i in range(19):
            self.add(hook(self.job("~n%d" % i), preview="Pick %d is filling up the list" % i))
        self.add(hook(first, verdict="rejected"))  # rejections take no place in line
        again(1)
        self.add(hook(self.job("~last"), preview="One more pick pushes it out now"))
        again(0)


class StyleTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")
        self.n = 0

    def new_job(self, site="upwork", call="submit_now"):
        self.n += 1
        return self.job("~s%d" % self.n, site=site, call=call, style=None)

    def next(self, pk, site="upwork", code=0):
        return self.run_cli("style", "next", "--site", site, "--job", str(pk), code=code)

    def styles(self, jobs, site="upwork"):
        return "".join(self.next(pk, site)["style"] for pk in jobs)

    def write(self, pk, style, code=0, **more):
        text = "Opening number %d for style work" % pk
        return self.run_cli("draft", "--json-file", self.file(
            letter(pk, text, style=style, **more)), code=code)

    def send(self, app, *stages):
        with self.db() as conn:
            ledger.mark_approved(conn, app)
            ledger.on_send_result(conn, app, True)
        for stage in stages:
            self.run_cli("event", "--app", str(app), "--stage", stage, "--source", "upwork")

    def rejudge(self, job_number, call):
        self.run_cli("judge", "record", "--json-file", self.file(
            {"site": "upwork", "job_id": "~s%d" % job_number, "label": "Demo job",
             "call": call}))

    def test_a_batch_drafted_before_any_send_alternates(self):
        jobs = [self.new_job() for _ in range(4)]
        got = []
        for pk in jobs:
            style = self.next(pk)["style"]
            self.write(pk, style)
            got.append(style)
        self.assertEqual(got, list("ABAB"))

    def test_assigned_jobs_count_before_they_are_drafted(self):
        self.assertEqual(self.styles([self.new_job() for _ in range(5)]), "ABABA")

    def test_the_assignment_sticks(self):
        first, second = self.new_job(), self.new_job()
        out = self.next(first)
        self.assertEqual(out, {"job_pk": first, "site": "upwork", "style": "A"})
        self.assertEqual(self.styles([second, first, first, second]), "BAAB")
        self.rejudge(1, "skip")  # even a freed job keeps what it was given
        self.assertEqual(self.next(first)["style"], "A")

    def test_each_site_alternates_on_its_own(self):
        up = [self.new_job() for _ in range(3)]
        ojp = [self.new_job("ojp") for _ in range(2)]
        self.assertEqual(self.styles(up[:1]), "A")
        self.assertEqual(self.styles(ojp, "ojp"), "AB")
        self.assertEqual(self.styles(up[1:]), "BA")

    def test_a_job_not_being_applied_to_frees_its_slot(self):
        for call in ("skip", "park", "scam", "use_for_wording"):
            with self.db() as conn:
                conn.execute("UPDATE jobs SET style = NULL")
            a, b = self.new_job(), self.new_job()
            self.assertEqual(self.styles([a, b]), "AB", call)
            self.rejudge(self.n, call)  # job b
            self.assertEqual(self.styles([self.new_job()]), "B", call)
        # "wait" is still a job being worked on.
        with self.db() as conn:
            conn.execute("UPDATE jobs SET style = NULL")
        a = self.new_job()
        self.next(a)
        self.rejudge(self.n, "wait")
        self.assertEqual(self.styles([self.new_job()]), "B")

    def test_a_discarded_draft_frees_its_slot_until_it_is_written_again(self):
        a, b = self.new_job(), self.new_job()
        self.styles([a, b])
        app = self.write(b, "B")["application_id"]
        self.run_cli("event", "--app", str(app), "--stage", "dead", "--source", "user")
        c = self.new_job()
        self.assertEqual(self.styles([c]), "B")  # b gave its B back
        # A newer draft of b takes the slot again: A has a, B has b and c.
        self.assertNotEqual(self.write(b, "B")["application_id"], app)
        # Two ahead: the first is A either way, because a tie also gives A.
        self.assertEqual(self.styles([self.new_job(), self.new_job()]), "AA")

    def test_a_sent_application_that_later_died_keeps_its_slot(self):
        a, b = self.new_job(), self.new_job()
        self.styles([a, b])
        app = self.write(b, "B")["application_id"]
        self.send(app)
        self.run_cli("event", "--app", str(app), "--stage", "dead", "--source", "user")
        self.assertEqual(self.styles([self.new_job()]), "A")  # one each: a tie

    def test_style_next_refuses_what_it_cannot_assign(self):
        pk = self.new_job()
        self.assertIn("no job", self.next(999, code=1)["error"])
        self.assertIn("upwork", self.next(pk, "ojp", code=1)["error"])
        self.run_cli("style", "next", "--site", "fiverr", "--job", str(pk), code=2)
        self.run_cli("style", "next", "--site", "upwork", code=2)
        self.assertIsNone(self.db().execute("SELECT style FROM jobs").fetchone()[0])

    def test_draft_needs_the_assigned_style_or_a_reason(self):
        pk = self.new_job()
        for more in ({}, {"style_reason": "skipping the turn"}):
            self.assertIn("ujf style next --site upwork --job %d" % pk,
                          self.write(pk, "A", code=1, **more)["error"])
        self.assertEqual(self.next(pk)["style"], "A")
        self.assertIn("style_reason", self.write(pk, "B", code=1)["error"])
        out = self.write(pk, "B", style_reason="the user asked for B")
        saved = self.db().execute("SELECT style FROM applications WHERE id = ?",
                                  (out["application_id"],)).fetchone()[0]
        self.assertEqual((saved, self.next(pk)["style"]), ("B", "A"))

    def test_a_reused_failed_draft_takes_the_new_style(self):
        pk = self.new_job()
        self.next(pk)
        app = self.write(pk, "A")["application_id"]
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = 'failed' WHERE id = ?", (app,))
        self.assertEqual(self.write(pk, "B", style_reason="r")["application_id"], app)
        self.assertEqual(self.db().execute("SELECT style FROM applications").fetchone()[0], "B")

    def test_stats_count_sent_only_by_the_style_that_went_out(self):
        def one(site, style, *stages, sent=True):
            pk = self.new_job(site)
            self.assign(pk, style)
            app = self.write(pk, style)["application_id"]
            if sent:
                self.send(app, *stages)
            else:
                for stage in stages:
                    self.run_cli("event", "--app", str(app), "--stage", stage, "--source", "user")
        one("upwork", "A")
        one("upwork", "A", "viewed")
        one("upwork", "A", "replied")  # a reply means it was opened
        one("upwork", "A", "viewed", "dead", sent=False)
        one("upwork", "B", "viewed", "replied", "interview", "hired")
        one("ojp", "A", "replied")
        one("ojp", "B")
        one("ojp", "B", sent=False)
        pk = self.new_job("ojp")  # marked sent, with no event on file: still sent
        self.assign(pk, "B")
        app = self.write(pk, "B")["application_id"]
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = 'sent' WHERE id = ?", (app,))
        with self.db() as conn:
            got = funnel.style_stats(conn)
        row = lambda site, style, sent, opened, replied: {
            "site": site, "style": style, "sent": sent, "opened": opened, "replied": replied}
        self.assertEqual(got, [row("upwork", "A", 3, 2, 1), row("upwork", "B", 1, 1, 1),
                               row("ojp", "A", 1, None, 1), row("ojp", "B", 2, None, 0)])
        lines = self.run_cli("summary")["text"].split("\n")
        start = lines.index(next(l for l in lines if l.startswith("Styles")))
        self.assertEqual(lines[start:start + 4], [
            "Styles      Upwork A: 3 sent, 2 opened, 1 replied",
            "            Upwork B: 1 sent, 1 opened, 1 replied",
            "            OnlineJobs A: 1 sent, 1 replied",
            "            OnlineJobs B: 2 sent, 0 replied"])

    def test_stats_with_nothing_sent_show_zeros(self):
        with self.db() as conn:
            got = funnel.style_stats(conn)
        self.assertEqual([(r["site"], r["style"], r["sent"], r["opened"], r["replied"])
                          for r in got],
                         [("upwork", "A", 0, 0, 0), ("upwork", "B", 0, 0, 0),
                          ("ojp", "A", 0, None, 0), ("ojp", "B", 0, None, 0)])


class DiscardedOpeningTest(Base):
    OPENING = "A thrown away line that no client read"

    def setUp(self):
        super().setUp()
        self.run_cli("init")
        self.n = 0

    def new_job(self):
        self.n += 1
        return self.job("~x%d" % self.n)

    def write(self, pk, text, code=0):
        return self.run_cli("draft", "--json-file", self.file(letter(pk, text)), code=code)

    def state(self, app, state):
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = ? WHERE id = ?", (state, app))

    def dead(self, app):
        self.run_cli("event", "--app", str(app), "--stage", "dead", "--source", "user")

    def counts(self):
        """Whether another job is still refused the opening. Leaves nothing behind."""
        pk = self.new_job()
        before = {r[0] for r in self.db().execute("SELECT id FROM applications")}
        out = self.run_cli_any("draft", "--json-file", self.file(letter(pk, self.OPENING)))
        with self.db() as conn:
            for row in conn.execute("SELECT id FROM applications").fetchall():
                if row[0] not in before:
                    conn.execute("DELETE FROM applications WHERE id = ?", (row[0],))
        if "error" in out:
            self.assertIn("first six words", out["error"])
        else:
            self.assertEqual(out["echoes"], [])
        return "error" in out

    def run_cli_any(self, *argv):
        try:
            return self.run_cli(*argv)
        except AssertionError:
            return self.run_cli(*argv, code=1)

    def test_a_dead_draft_that_was_never_sent_does_not_count(self):
        for state in ("drafted", "failed"):
            app = self.write(self.new_job(), self.OPENING)["application_id"]
            self.state(app, state)
            self.run_cli("event", "--app", str(app), "--stage", "viewed", "--source", "user")
            self.assertTrue(self.counts(), state)  # live: only "dead" throws it away
            self.dead(app)
            self.assertFalse(self.counts(), state)

    def test_anything_that_may_have_reached_a_client_still_counts(self):
        for state in ("sent", "approved", "unknown"):
            with self.db() as conn:
                conn.execute("DELETE FROM events")
                conn.execute("DELETE FROM applications")
            app = self.write(self.new_job(), self.OPENING)["application_id"]
            self.state(app, state)
            self.dead(app)
            self.assertTrue(self.counts(), state)

    def test_a_sent_letter_counts_even_under_a_newer_draft(self):
        pk = self.new_job()
        self.state(self.write(pk, self.OPENING)["application_id"], "sent")
        later = self.write(pk, "Second thoughts that were never mailed out")["application_id"]
        self.assertTrue(self.counts())  # a live newer draft does not hide what was sent
        self.dead(later)
        self.assertTrue(self.counts())

    def test_throwing_away_the_newest_draft_does_not_bring_an_older_one_back(self):
        pk = self.new_job()
        self.write(pk, self.OPENING)
        self.dead(self.write(pk, "A different second try at the same")["application_id"])
        self.assertFalse(self.counts())
        # Writing again makes the job count again.
        self.write(pk, self.OPENING)
        self.assertTrue(self.counts())

    def test_discarded_drafts_take_no_place_among_the_last_20(self):
        self.write(self.new_job(), self.OPENING)
        for i in range(19):
            self.write(self.new_job(), "Filler %d holds one place in line" % i)
        for i in range(3):
            self.dead(self.write(self.new_job(), "Scrap %d holds no place at all" % i)
                      ["application_id"])
        self.assertTrue(self.counts())

    def pick(self, pk, **more):
        self.run_cli("hooks", "add", "--json-file",
                     self.file(hook(pk, preview=self.OPENING, **more)))

    def test_a_pick_for_a_thrown_away_draft_does_not_count(self):
        for state, more in (("drafted", {}), ("failed", {}),
                            ("drafted", {"verdict": "edited", "final_preview": self.OPENING})):
            with self.db() as conn:
                conn.execute("DELETE FROM hooks")
            pk = self.new_job()
            self.pick(pk, **more)
            app = self.write(pk, self.OPENING)["application_id"]
            self.state(app, state)
            self.assertTrue(self.counts(), state)
            self.dead(app)
            self.assertFalse(self.counts(), state)
            # A new draft brings the job, and its pick, back.
            again = self.write(pk, "Another line altogether for the second go")["application_id"]
            if again != app:
                self.assertTrue(self.counts(), state)
                self.dead(again)

    def test_a_pick_still_counts_unless_its_job_was_thrown_away_unsent(self):
        for state in ("sent", "approved", "unknown"):
            with self.db() as conn:
                for table in ("hooks", "events", "applications"):
                    conn.execute("DELETE FROM %s" % table)
            pk = self.new_job()
            self.pick(pk)
            app = self.write(pk, "The letter itself says something else entirely")["application_id"]
            self.state(app, state)
            self.dead(app)
            self.assertTrue(self.counts(), state)
        # Something was sent, and a later draft was thrown away.
        with self.db() as conn:
            for table in ("hooks", "events", "applications"):
                conn.execute("DELETE FROM %s" % table)
        pk = self.new_job()
        self.pick(pk)
        self.state(self.write(pk, "What actually went to the client that day")["application_id"],
                   "sent")
        self.dead(self.write(pk, "A follow on draft nobody ever saw")["application_id"])
        self.assertTrue(self.counts())

    def test_thrown_away_picks_take_no_place_among_the_last_20(self):
        self.pick(self.new_job())
        for i in range(19):
            self.run_cli("hooks", "add", "--json-file", self.file(
                hook(self.new_job(), preview="Pick %d keeps one place in line" % i)))
        for i in range(3):
            pk = self.new_job()
            self.run_cli("hooks", "add", "--json-file", self.file(
                hook(pk, preview="Scrapped pick %d keeps no place here" % i)))
            self.dead(self.write(pk, "Scrap letter %d is thrown right out" % i)["application_id"])
        self.assertTrue(self.counts())

    def test_a_rejected_hook_does_not_count_and_a_picked_one_does(self):
        pk = self.new_job()
        self.run_cli("hooks", "add", "--json-file",
                     self.file(hook(pk, verdict="rejected", preview=self.OPENING)))
        self.assertFalse(self.counts())
        self.run_cli("hooks", "add", "--json-file",
                     self.file(hook(pk, preview=self.OPENING)))
        self.assertTrue(self.counts())


class AwaitTest(Base):
    DIRECT = [
        ("send_message", UP, {"action": "send", "org_uid": "o",
                              "params": {"room_id": "r1", "message": "Hi café\nthere"}}),
        ("start_attachment_upload", UP, {"action": "upload", "org_uid": "o",
                                         "params": {"context": "messages"}}),
        ("confirm_attachment_upload", UP, {"action": "confirm", "org_uid": "o",
                                           "params": {"task_id": "t", "file_ids": ["f"]}}),
        ("apply_to_job", OJP, {"job_id": 7, "subject": "S", "message": "M", "points": 3}),
        ("raw_request", OJP, {"rail": "api", "method": "POST", "path": "/x", "confirm": True}),
    ]

    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def ask(self, tool, inp, label="the item", code=0, **more):
        return self.run_cli("await", "--json-file", self.file(dict(
            {"tool": tool, "action": inp.get("action"), "input": inp, "label": label}, **more)),
            code=code)

    def test_await_prints_number_and_matches_gate_hash(self):
        conn = self.db()
        for tool, server, inp in self.DIRECT:
            sent = dict(inp, confirm=True) if tool == "apply_to_job" else inp
            self.assertEqual(gate.decide(server + tool, sent, conn)[0], "deny", tool)
            out = self.ask(tool, inp)
            note = ["note"] if tool == "apply_to_job" else []  # no draft here to link
            self.assertEqual(sorted(out), sorted(["label", "number"] + note))
            self.assertEqual(out["label"], "the item")
            self.assertEqual(gate.decide(server + tool, sent, conn)[0], "deny", tool)
            actions.approve_numbers(conn, [out["number"]])
            verdict, reason = gate.decide(server + tool, sent, conn)
            self.assertEqual(verdict, "ask", (tool, reason))
            self.assertTrue(reason.startswith("Item %d: the item" % out["number"]), reason)

    def test_full_tool_name_is_reduced_and_label_is_one_line(self):
        inp = self.DIRECT[0][2]
        out = self.ask(UP + "send_message", inp, label="  to Sam:\n  hello " + "x" * 300)
        self.assertTrue(out["label"].startswith("to Sam: hello x"))
        self.assertEqual(len(out["label"]), 200)
        row = self.db().execute("SELECT tool, action FROM actions").fetchone()
        self.assertEqual(tuple(row), ("send_message", "send"))

    def test_only_direct_guarded_tools_can_be_added(self):
        bad = [("confirm_preview", {"action": "confirm", "params": {"preview_id": "p"}}),
               ("find_jobs", {}), ("set_tool_mode", {}), ("manage_proposals", {"action": "create"}),
               ("submit_milestones", {"action": "submit"}),
               ("raw_request", {"rail": "api", "path": "/x"}),
               ("raw_request", {"rail": "api", "method": "GET", "path": "/x"}),
               ("Bash", {"command": "ls"})]
        for tool, inp in bad:
            self.assertIn("error", self.ask(tool, inp, code=1), tool)
        inp = self.DIRECT[0][2]
        for label in ("", "   ", None, 5):
            self.ask("send_message", inp, label=label, code=1)
        self.run_cli("await", "--json-file", self.file(
            {"tool": "send_message", "input": "x", "label": "L"}), code=1)
        self.ask("send_message", inp, application_id=999, code=1)
        self.ask("send_message", inp, status="approved", code=1)
        self.assertEqual(self.db().execute("SELECT COUNT(*) FROM actions").fetchone()[0], 0)

    def count_rows(self):
        return self.db().execute("SELECT COUNT(*) FROM actions").fetchone()[0]

    def test_await_reuses_identical_live_item(self):
        conn = self.db()
        tool, server, inp = self.DIRECT[0]
        first = self.ask(tool, inp, label="first wording")
        # Same content: key order, a top-level confirm and the label do not matter.
        again = self.ask(UP + tool, dict(reversed(list(inp.items())), confirm=True),
                         label="second wording")
        self.assertEqual(again, {"number": first["number"], "label": "first wording"})
        self.assertEqual(self.count_rows(), 1)
        other = self.ask(tool, dict(inp, params=dict(inp["params"], message="Bye")))
        self.assertNotEqual(other["number"], first["number"])
        # An approved item is not waiting, so the same content makes a new item.
        actions.approve_numbers(conn, [first["number"]])
        fresh = self.ask(tool, inp)
        self.assertNotIn(fresh["number"], (first["number"], other["number"]))
        # Nor is an expired one, whether or not anything has marked it expired yet.
        with conn:
            conn.execute("UPDATE actions SET created_at = '2000-01-01T00:00:00Z' WHERE id = ?",
                         (fresh["number"],))
        self.assertNotEqual(self.ask(tool, inp)["number"], fresh["number"])
        self.assertEqual(self.count_rows(), 4)

    def test_reused_item_does_not_borrow_another_tools_row(self):
        tool, _, inp = self.DIRECT[0]
        first = self.ask(tool, inp)["number"]
        with self.db() as conn:
            conn.execute("UPDATE actions SET tool = 'confirm_preview' WHERE id = ?", (first,))
        self.assertNotEqual(self.ask(tool, inp)["number"], first)

    def test_reused_item_follows_the_latest_draft(self):
        inp = self.DIRECT[3][2]  # job_id 7
        first = self.ask("apply_to_job", inp)
        self.assertIn("note", first)
        pk = self.job("7", site="ojp")
        old = self.draft(pk)
        again = self.ask("apply_to_job", inp)
        self.assertEqual((again, self.linked()),
                         ({"number": first["number"], "label": "the item"}, old))
        newest = self.draft(pk)
        self.ask("apply_to_job", inp)
        self.assertEqual(self.linked(), newest)
        self.ask("apply_to_job", inp, application_id=old)
        self.assertEqual((self.linked(), self.count_rows()), (old, 1))

    def test_reused_item_keeps_its_link_when_the_call_names_none(self):
        tool, _, inp = self.DIRECT[0]
        app = self.draft(self.job("55", site="ojp"))
        self.ask(tool, inp, application_id=app)
        self.ask(tool, inp)
        self.assertEqual((self.linked(), self.count_rows()), (app, 1))
        # An apply_to_job item that is already linked is not reported as unlinked.
        apply = self.DIRECT[3][2]  # job_id 7 has no draft of its own
        self.ask("apply_to_job", apply, application_id=app)
        self.assertEqual(sorted(self.ask("apply_to_job", apply)), ["label", "number"])
        self.assertEqual(self.linked(), app)

    def linked(self):
        return self.db().execute(
            "SELECT application_id FROM actions ORDER BY id DESC LIMIT 1").fetchone()[0]

    def test_ojp_apply_links_the_newest_draft_by_job_id(self):
        inp = self.DIRECT[3][2]  # job_id 7
        self.draft(self.job("7", site="upwork"))
        pk = self.job("7", site="ojp")
        self.draft(pk)
        newest = self.draft(pk)
        out = self.ask("apply_to_job", inp)
        self.assertEqual((sorted(out), self.linked()), (["label", "number"], newest))
        out = self.ask(OJP + "apply_to_job", dict(inp, job_id=8))
        self.assertIsNone(self.linked())
        self.assertIn("No drafted application matches", out["note"])
        self.ask("raw_request", self.DIRECT[4][2])
        self.assertIsNone(self.linked())

    def test_application_is_linked_and_row_is_only_waiting(self):
        app = self.draft(self.job("55", site="ojp"))
        self.ask("apply_to_job", self.DIRECT[3][2], application_id=app)
        row = self.db().execute("SELECT status, approved_at, application_id FROM actions").fetchone()
        self.assertEqual(tuple(row), ("awaiting", None, app))


class SummaryTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def put(self, key, value):
        self.run_cli("settings", "set", key, "--json-file", self.file(value))

    def summary(self):
        return self.run_cli("summary")["text"]

    def test_summary_contains_basis_label(self):
        today = date.today()
        self.put("goal_start_date", (today - timedelta(days=28)).isoformat())
        self.put("goal_target_date", (today + timedelta(days=210)).isoformat())
        self.put("rate", 20)
        self.put("rate_ladder", [20, 25, 30])
        self.put("hours_per_week", 30)
        self.run_cli("snapshot", "--json-file", self.file(snapshot_data()))
        text = self.summary()
        lines = text.split("\n")
        self.assertEqual(lines[0], "GOAL        $20,000 on Upwork (gross)   Earned: $1,240   (6%)")
        self.assertTrue(lines[1].startswith("Pace        $310/week   ->  at this pace: "), text)
        self.assertRegex(lines[2], r"^ {12}Need \$626/week to hit \w{3} \d{4}$")
        self.assertIn("This week   sent 0 · viewed 0 · replied 0 · interview 0 · hired 0", lines)
        self.assertIn("Connects    126 of 150 budget", lines)
        self.assertIn("Phase       1 (first reviews): 0 of 1 done", lines)
        self.assertIn("Rate        $20/hr -> next step $25 after next new client", lines)
        self.assertRegex(text, r"\nTargets     \d+ proposals · \d+ Connects a week \(starting guess\)\n")
        self.assertEqual(sum(l.startswith("BOTTLENECK") for l in lines), 1)
        self.assertEqual(sum(l.startswith("FIX") for l in lines), 0)  # nothing to fix yet
        self.assertNotIn("Freelancer Plus", text)
        self.assertNotIn("—", text)
        self.put("goal_basis", "net")
        self.assertIn("(after fees)   Earned: $1,100", self.summary())

    def test_no_connects_cap(self):
        self.put("connects_budget_week", None)
        self.assertEqual(self.run_cli("settings", "get", "connects_budget_week")["value"], None)
        # Nothing pulled yet: unknown, not zero.
        self.assertIn("Connects    unknown (no cap)", self.summary().split("\n"))
        for spent, shown in ((126, "126"), (0, "0")):
            self.run_cli("snapshot", "--json-file",
                         self.file(snapshot_data(connects_spent_week=spent)))
            text = self.summary()
            self.assertIn("Connects    %s spent this week (no cap)" % shown, text.split("\n"))
            self.assertNotIn("None", text)

    def test_unknown_is_never_shown_as_zero(self):
        text = self.summary()
        self.assertIn("(gross)   Earned: unknown", text)
        self.assertIn("Connects    unknown", text)
        self.assertIn("Phase       unknown", text)
        self.assertIn("Rate        not set", text)
        self.assertNotIn("$0", text)

    def test_bottleneck_and_one_fix(self):
        for i in range(5):
            app = self.draft(self.job("~%d" % i))
            with self.db() as conn:
                conn.execute("UPDATE applications SET state = 'unknown' WHERE id = ?", (app,))
            self.run_cli("readback", "--app", app, "--found", "true")
            self.run_cli("event", "--app", app, "--stage", "viewed", "--source", "upwork")
            if i < 2:
                for stage in ("replied", "interview", "hired"):
                    self.run_cli("event", "--app", app, "--stage", stage, "--source", "upwork")
        lines = self.summary().split("\n")
        bottleneck = [l for l in lines if l.startswith("BOTTLENECK")]
        self.assertEqual(len(bottleneck), 1)
        self.assertTrue(bottleneck[0].endswith("(5 -> 2)"), bottleneck)
        self.assertEqual([l for l in lines if l.startswith("FIX")],
                         ["FIX         Tighten your opener and profile. Run /audit-profile."])

    def test_freelancer_plus_reminder_only_when_due(self):
        self.put("freelancer_plus_reminder_at", 1241)
        self.run_cli("snapshot", "--json-file", self.file(snapshot_data()))
        self.assertNotIn("Freelancer Plus", self.summary())
        self.put("freelancer_plus_reminder_at", 1240)
        self.assertIn("REMINDER    Earned reached $1,240: reconsider Freelancer Plus.",
                      self.summary().split("\n"))


class ExportAndMigrateTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def read(self, path):
        with open(path, newline="", encoding="utf-8") as handle:
            return list(csv.reader(handle))

    def test_export_writes_header(self):
        out = Path(self.tmp) / "out.csv"
        self.assertEqual(self.run_cli("export", "--out", out), {"path": str(out), "rows": 0})
        (header,) = self.read(out)
        self.assertEqual(header[:5], ["site", "job_id", "link", "label", "call"])
        self.assertIn("state", header)
        self.assertNotIn("upwork_title", header)

    def test_export_rows_join_and_neutralize_formulas(self):
        self.draft(self.job(label="=HYPERLINK(1)", upwork_title="RAWTITLE"))
        self.job("~2", label=" @x", bid=-5, call="skip")
        out = Path(self.tmp) / "out.csv"
        self.assertEqual(self.run_cli("export", "--out", out)["rows"], 2)
        header, first, second = self.read(out)
        first, second = dict(zip(header, first)), dict(zip(header, second))
        self.assertEqual((first["label"], first["state"], first["text_sent"]),
                         ("'=HYPERLINK(1)", "drafted", "Opening for job 1"))
        self.assertEqual((second["label"], second["state"], second["bid"]), ("' @x", "", "-5.0"))
        self.assertNotIn("RAWTITLE", out.read_text())

    def test_export_never_writes_over_the_database(self):
        before = (self.home / "ujf.sqlite").stat().st_size
        for suffix in ("", "-wal", "-shm"):
            self.run_cli("export", "--out", self.home / ("ujf.sqlite" + suffix), code=1)
        self.assertEqual((self.home / "ujf.sqlite").stat().st_size, before)

    def test_migrate_plan_shows_unmappable_without_keeping_their_data(self):
        out = self.run_cli("migrate", "plan", "--upwork", FIXTURES / "ledger_sample.jsonl",
                           "--ojp", FIXTURES / "tracker_sample.xlsx")
        self.assertEqual(sorted(out), ["counts", "plan_file", "unmappable"])
        self.assertTrue(out["unmappable"])
        for row in out["unmappable"]:
            self.assertEqual(sorted(row), ["reason", "row", "site"])
        plan_file = Path(out["plan_file"])
        self.assertEqual(plan_file.parent, paths.tmp_dir())
        self.assertEqual(sorted(json.loads(plan_file.read_text())), ["to_import"])
        self.assertEqual(self.db().execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
        done = self.run_cli("migrate", "apply", "--plan-file", plan_file)
        self.assertEqual(done["applications"], out["counts"]["to_import"])
        self.assertFalse(plan_file.exists())

    def test_migrate_needs_a_file_and_keeps_a_plan_outside_tmp(self):
        self.run_cli("migrate", "plan", code=1)
        outside = Path(self.file({"to_import": []}))
        self.run_cli("migrate", "apply", "--plan-file", outside)
        self.assertTrue(outside.exists())
        self.run_cli("migrate", "apply", "--plan-file", self.file({}), code=1)


class PasteSentTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def rows(self, sql):
        return [tuple(r) for r in self.db().execute(sql)]

    def test_paste_sent_ojp_only(self):
        app = self.draft(self.job("55", site="ojp"))
        self.assertEqual(self.run_cli("paste-sent", "--app", app),
                         {"application_id": app, "state": "sent"})
        ((state, approved_at, sent_at),) = self.rows(
            "SELECT state, approved_at, sent_at FROM applications")
        self.assertEqual((state, approved_at), ("sent", None))
        self.assertTrue(sent_at.endswith("Z"))
        self.assertEqual(self.rows("SELECT application_id, stage, source, at FROM events"),
                         [(app, "sent", "user", sent_at)])
        self.assertEqual(self.rows("SELECT * FROM actions"), [])

    def test_paste_sent_leaves_waiting_items_alone(self):
        app = self.draft(self.job("55", site="ojp"))
        self.run_cli("await", "--json-file", self.file(
            {"tool": "apply_to_job", "label": "L",
             "input": {"job_id": 55, "subject": "S", "message": "M"}}))
        before = self.rows("SELECT * FROM actions")
        self.run_cli("paste-sent", "--app", app)
        self.assertEqual(self.rows("SELECT * FROM actions"), before)

    def test_paste_sent_refuses_upwork(self):
        app = self.draft(self.job("~demo1"))
        out = self.run_cli("paste-sent", "--app", app, code=1)
        self.assertIn("OnlineJobs", out["error"])
        self.assertEqual(self.rows("SELECT state, sent_at FROM applications"), [("drafted", None)])
        self.assertEqual(self.rows("SELECT * FROM events"), [])

    def test_paste_sent_refuses_other_states_and_unknown_ids(self):
        app = self.draft(self.job("55", site="ojp"))
        for state in ("approved", "sent", "unknown", "failed"):
            with self.db() as conn:
                conn.execute("UPDATE applications SET state = ?", (state,))
            out = self.run_cli("paste-sent", "--app", app, code=1)
            self.assertIn(state, out["error"])
            self.assertEqual(self.rows("SELECT state FROM applications"), [(state,)])
        self.assertEqual(self.rows("SELECT * FROM events"), [])
        self.assertIn("no application", self.run_cli("paste-sent", "--app", 999, code=1)["error"])


class SentTest(Base):
    """T50: a send proven on the site lands as sent with no plugin hooks."""

    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def rows(self, sql):
        return [tuple(r) for r in self.db().execute(sql)]

    def test_sent_moves_a_drafted_upwork_row_and_stores_the_ref(self):
        app = self.draft(self.job("~demo1"))
        self.assertEqual(self.run_cli("sent", "--app", app, "--site-ref", " 1999 "),
                         {"application_id": app, "state": "sent", "site_ref": "1999"})
        ((state, approved, sent, ref),) = self.rows(
            "SELECT state, approved_at, sent_at, site_ref FROM applications")
        self.assertEqual((state, ref), ("sent", "1999"))
        self.assertTrue(approved.endswith("Z") and sent.endswith("Z"))
        self.assertEqual(self.rows("SELECT application_id, stage, source, at FROM events"),
                         [(app, "sent", "upwork", sent)])
        self.assertEqual(self.rows("SELECT * FROM actions"), [])

    def test_sent_moves_an_approved_ojp_row(self):
        app = self.draft(self.job("55", site="ojp"))
        ledger.mark_approved(self.db(), app)
        approved = self.rows("SELECT approved_at FROM applications")[0][0]
        self.run_cli("sent", "--app", app, "--site-ref", "abc123hash")
        self.assertEqual(self.rows("SELECT state, approved_at, site_ref FROM applications"),
                         [("sent", approved, "abc123hash")])
        self.assertEqual(self.rows("SELECT stage, source FROM events"), [("sent", "ojp")])

    def test_sent_records_a_row_already_marked_sent_by_hand(self):
        # The T40 workaround: a drafted row with a sent event is not dead.
        app = self.draft(self.job("~demo1"))
        self.run_cli("event", "--app", app, "--stage", "sent", "--source", "upwork")
        self.run_cli("sent", "--app", app, "--site-ref", "1999")
        self.assertEqual(self.rows("SELECT state, site_ref FROM applications"), [("sent", "1999")])
        self.assertEqual(self.rows("SELECT stage FROM events"), [("sent",)])

    def test_ledger_strips_the_ref_and_refuses_a_non_string(self):
        app = self.draft(self.job("~demo1"))
        with self.assertRaises(ValueError):
            ledger.record_sent(self.db(), app, 1999)
        self.assertEqual(ledger.record_sent(self.db(), app, " 77 "), "sent")
        self.assertEqual(self.rows("SELECT site_ref FROM applications"), [("77",)])

    def test_sent_refuses_a_blank_ref(self):
        app = self.draft(self.job("~demo1"))
        for ref in ("", "   "):
            out = self.run_cli("sent", "--app", app, "--site-ref", ref, code=1)
            self.assertIn("site ref", out["error"])
        self.assertEqual(self.rows("SELECT state, site_ref FROM applications"), [("drafted", None)])
        self.assertEqual(self.rows("SELECT * FROM events"), [])

    def test_sent_stores_a_missing_ref_on_a_hooked_send(self):
        # T50b: the hook already moved the row to sent; only the ref is missing.
        app = self.draft(self.job("~demo1"))
        conn = self.db()
        ledger.mark_approved(conn, app)
        ledger.on_send_result(conn, app, True)
        before = self.rows("SELECT state, approved_at, sent_at FROM applications")
        events = self.rows("SELECT * FROM events")
        self.assertEqual(self.run_cli("sent", "--app", app, "--site-ref", " 1999 "),
                         {"application_id": app, "state": "sent", "site_ref": "1999"})
        self.assertEqual(self.rows("SELECT state, approved_at, sent_at FROM applications"), before)
        self.assertEqual(self.rows("SELECT site_ref FROM applications"), [("1999",)])
        self.assertEqual(self.rows("SELECT * FROM events"), events)
        # The same ref again changes nothing; a different one is refused.
        self.run_cli("sent", "--app", app, "--site-ref", "1999")
        out = self.run_cli("sent", "--app", app, "--site-ref", "2000", code=1)
        self.assertIn("already holds site ref 1999", out["error"])
        self.assertEqual(self.rows("SELECT state, approved_at, sent_at FROM applications"), before)
        self.assertEqual(self.rows("SELECT site_ref FROM applications"), [("1999",)])
        self.assertEqual(self.rows("SELECT * FROM events"), events)

    def test_sent_refuses_a_dead_sent_row(self):
        app = self.draft(self.job("~demo1"))
        self.run_cli("sent", "--app", app, "--site-ref", "1")
        with self.db() as conn:
            conn.execute("UPDATE applications SET site_ref = NULL")
        self.run_cli("event", "--app", app, "--stage", "dead", "--source", "user")
        self.assertIn("dead", self.run_cli("sent", "--app", app, "--site-ref", "1",
                                           code=1)["error"])
        self.assertEqual(self.rows("SELECT site_ref FROM applications"), [(None,)])

    def test_sent_refuses_failed_unknown_and_missing_rows(self):
        app = self.draft(self.job("~demo1"))
        for state in ("failed", "unknown"):
            with self.db() as conn:
                conn.execute("UPDATE applications SET state = ?", (state,))
            out = self.run_cli("sent", "--app", app, "--site-ref", "1", code=1)
            self.assertIn("needs a drafted, approved or sent application; this one is %s" % state,
                          out["error"])
            self.assertEqual(self.rows("SELECT state, site_ref FROM applications"), [(state, None)])
        self.assertEqual(self.rows("SELECT * FROM events"), [])
        self.assertIn("no application",
                      self.run_cli("sent", "--app", 999, "--site-ref", "1", code=1)["error"])

    def test_sent_refuses_a_dead_row(self):
        app = self.draft(self.job("~demo1"))
        self.run_cli("event", "--app", app, "--stage", "dead", "--source", "user")
        for state in ("drafted", "approved"):
            with self.db() as conn:
                conn.execute("UPDATE applications SET state = ?", (state,))
            out = self.run_cli("sent", "--app", app, "--site-ref", "1", code=1)
            self.assertIn("dead", out["error"])
            self.assertEqual(self.rows("SELECT state, site_ref, sent_at FROM applications"),
                             [(state, None, None)])
        self.assertEqual(self.rows("SELECT stage FROM events"), [("dead",)])

    def test_summary_style_counts_move_after_sent(self):
        app = self.draft(self.job("~demo1"))
        self.assertIn("Upwork A: 0 sent", self.run_cli("summary")["text"])
        self.run_cli("sent", "--app", app, "--site-ref", "1999")
        self.assertIn("Upwork A: 1 sent", self.run_cli("summary")["text"])
        styles = {(r["site"], r["style"]): r["sent"] for r in funnel.style_stats(self.db())}
        self.assertEqual(styles[("upwork", "A")], 1)


class OutsideSentTest(Base):
    """v0.2.3: a send made outside the plugin is found with sent-check and recorded with
    outside-sent. It is a real send for the funnel and holds no writing style."""

    TABLES = ("jobs", "applications", "events", "actions", "hooks", "settings", "worksheet")

    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def rows(self, sql, *args):
        return [tuple(r) for r in self.db().execute(sql, args)]

    def everything(self):
        return {t: self.rows("SELECT * FROM %s ORDER BY 1" % t) for t in self.TABLES}

    def check(self, seen, site="upwork", code=0):
        return self.run_cli("sent-check", "--json-file",
                            self.file({"site": site, "seen": seen}), code=code)

    def outside(self, code=0, **more):
        record = dict({"site": "upwork", "job_id": "9001", "site_ref": "p-1",
                       "label": "CRM cleanup, small shop"}, **more)
        if record["site"] == "upwork" and "link" not in record:
            # Upwork needs the job's own address, which carries the job id.
            record["link"] = "https://www.upwork.com/jobs/~02%s" % str(record["job_id"]).lstrip("~")
        return self.run_cli("outside-sent", "--json-file", self.file(record), code=code)

    def undo(self, app, code=0):
        return self.run_cli("outside-undo", "--app", app, code=code)

    def import_upwork(self, *links):
        log = Path(self.tmp) / "old.jsonl"
        log.write_text("".join(json.dumps({"ts": "2026-10-02T03:15:00Z", "url": link}) + "\n"
                               for link in links), encoding="utf-8")
        plan = self.run_cli("migrate", "plan", "--upwork", log)
        self.run_cli("migrate", "apply", "--plan-file", plan["plan_file"])

    def next_style(self, pk, site="upwork"):
        return self.run_cli("style", "next", "--site", site, "--job", str(pk))["style"]

    # -- sent-check ---------------------------------------------------------
    def test_sent_check_splits_tracked_from_untracked_and_writes_nothing(self):
        by_job = self.draft(self.job("100"))
        self.run_cli("sent", "--app", by_job, "--site-ref", "p-100")
        by_ref = self.draft(self.job("200"))
        self.run_cli("sent", "--app", by_ref, "--site-ref", "p-200")
        self.draft(self.job("300"))                       # only drafted: not a send
        other_site = self.draft(self.job("400", site="ojp"))
        self.run_cli("sent", "--app", other_site, "--site-ref", "hash-400")
        before = self.everything()
        out = self.check([
            {"job_id": "100", "site_ref": "another-ref"},   # a sent application for the job
            {"job_id": "other-id", "site_ref": "p-200"},    # the ref is already held
            {"job_id": "300", "site_ref": "p-300"},         # drafted only
            {"job_id": "400", "site_ref": "hash-400"},      # sent, but on the other site
            {"job_id": 500, "site_ref": " p-500 "},         # never seen; id as a number
        ])
        self.assertEqual(out, {"tracked": 2, "untracked": [
            {"job_id": "300", "site_ref": "p-300"}, {"job_id": "400", "site_ref": "hash-400"},
            {"job_id": "500", "site_ref": "p-500"}]})
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.check([{"job_id": "400", "site_ref": "x"}], site="ojp"),
                         {"tracked": 1, "untracked": []})
        self.assertEqual(self.check([]), {"tracked": 0, "untracked": []})

    def test_sent_check_counts_a_send_recorded_by_hand_or_imported(self):
        pasted = self.draft(self.job("55", site="ojp"))
        self.run_cli("paste-sent", "--app", pasted)       # sent, with no site ref
        marked = self.draft(self.job("66", site="ojp"))   # the old by-hand way: a sent event
        self.run_cli("event", "--app", marked, "--stage", "sent", "--source", "user")
        out = self.check([{"job_id": "55", "site_ref": "h1"}, {"job_id": "66", "site_ref": "h2"}],
                         site="ojp")
        self.assertEqual(out, {"tracked": 2, "untracked": []})

    def test_sent_check_refuses_bad_input(self):
        good = {"job_id": "1", "site_ref": "r"}
        for bad in ({"site": "linkedin", "seen": [good]}, {"site": "upwork", "seen": good},
                    {"site": "upwork", "seen": [{"job_id": "1"}]},
                    {"site": "upwork", "seen": [{"job_id": "", "site_ref": "r"}]},
                    {"site": "upwork", "seen": [{"job_id": "1", "site_ref": "  "}]},
                    {"site": "upwork", "seen": [{"job_id": True, "site_ref": "r"}]},
                    {"site": "upwork", "seen": ["1"]}, {"site": "upwork"},
                    {"site": "upwork", "seen": [good], "extra": 1}):
            out = self.run_cli("sent-check", "--json-file", self.file(bad), code=1)
            self.assertEqual(list(out), ["error"], bad)

    # -- outside-sent -------------------------------------------------------
    def test_outside_sent_creates_the_job_and_a_sent_application(self):
        out = self.outside(link="https://www.upwork.com/jobs/~029001", sent_at="2026-12-05T08:30:00Z",
                           bid=25, cost=12, cost_unit="connects", text="Hi there, the letter.",
                           sent_by="by hand")
        ((job_pk, site, job_id, link, label, call, reasons, bid, cost, unit, style, judged),) = \
            self.rows("SELECT id, site, job_id, link, label, call, reasons, bid, cost, cost_unit, "
                      "style, judged_at FROM jobs")
        self.assertEqual((site, job_id, link, label, bid, cost, unit),
                         ("upwork", "9001", "https://www.upwork.com/jobs/~029001",
                          "CRM cleanup, small shop", 25, 12, "connects"))
        # The plugin never judged this job and gave it no style.
        self.assertEqual((call, reasons, style, judged), (None, None, None, None))
        ((app, state, ref, sent_at, approved_at, text, app_style, sent_by, notes),) = self.rows(
            "SELECT id, state, site_ref, sent_at, approved_at, text_sent, style, sent_by, notes "
            "FROM applications")
        self.assertEqual((state, ref, sent_at, approved_at, text, app_style, sent_by),
                         ("sent", "p-1", "2026-12-05T08:30:00Z", None, "Hi there, the letter.",
                          None, "by hand"))
        self.assertIn("outside the plugin", notes)
        self.assertIn("by hand", notes)
        self.assertEqual(self.rows("SELECT application_id, stage, source, at FROM events"),
                         [(app, "sent", "upwork", "2026-12-05T08:30:00Z")])
        self.assertEqual(self.rows("SELECT * FROM actions"), [])
        self.assertEqual(out, {"application_id": app, "job_pk": job_pk, "state": "sent",
                               "created": True})
        self.assertEqual(self.check([{"job_id": "9001", "site_ref": "p-1"}]),
                         {"tracked": 1, "untracked": []})

    def test_outside_sent_with_only_the_required_keys(self):
        out = self.outside(site="ojp", job_id=1234, site_ref=" hash-1 ")
        self.assertTrue(out["created"])
        ((ref, sent_at, text, sent_by, notes),) = self.rows(
            "SELECT site_ref, sent_at, text_sent, sent_by, notes FROM applications")
        self.assertEqual((ref, text), ("hash-1", None))
        self.assertTrue(sent_by)                      # the marker is never empty
        self.assertTrue(sent_at.endswith("Z"))
        self.assertIn("outside the plugin", notes)
        self.assertIn("time it was recorded", notes)  # no sent time was given
        self.assertEqual(self.rows("SELECT site, job_id, cost, cost_unit FROM jobs"),
                         [("ojp", "1234", None, None)])
        self.outside(site="ojp", job_id="1235", site_ref="hash-2", cost_unit="ap",
                     link="  https://www.onlinejobs.ph/jobseekers/job/1235  ")
        self.assertEqual(self.rows("SELECT link, cost, cost_unit FROM jobs WHERE job_id = '1235'"),
                         [("https://www.onlinejobs.ph/jobseekers/job/1235", None, None)])
        self.assertEqual(self.rows("SELECT stage, source FROM events"), [("sent", "ojp")] * 2)

    def test_sent_at_is_stored_as_utc_and_cost_takes_the_sites_unit(self):
        self.outside(sent_at="2026-12-05T16:30:00+08:00", cost=8)
        self.outside(site="ojp", job_id="77", site_ref="h-77", sent_at="2026-12-05 08:30:00",
                     cost=3)
        self.assertEqual(self.rows("SELECT sent_at FROM applications ORDER BY id"),
                         [("2026-12-05T08:30:00Z",), ("2026-12-05T08:30:00Z",)])
        self.assertEqual(self.rows("SELECT cost, cost_unit FROM jobs ORDER BY id"),
                         [(8, "connects"), (3, "ap")])

    def test_the_same_site_ref_again_is_a_no_op(self):
        first = self.outside(text="The letter.")
        before = self.everything()
        again = self.outside(text="Another letter.", sent_by="another tool")
        self.assertEqual(again, dict(first, created=False))
        self.assertEqual(self.everything(), before)

    def test_a_job_with_a_sent_application_gets_no_second_one(self):
        app = self.draft(self.job("9001"))
        self.run_cli("sent", "--app", app, "--site-ref", "p-plugin")
        before = self.everything()
        out = self.outside(site_ref="p-other")
        self.assertEqual((out["application_id"], out["created"]), (app, False))
        self.assertIn("already has a sent application", out["note"])
        self.assertNotIn("ujf sent", out["note"])     # it already holds a site ref
        self.assertEqual(self.everything(), before)
        pasted = self.draft(self.job("55", site="ojp"))
        self.run_cli("paste-sent", "--app", pasted)   # sent by hand, so no site ref on file
        out = self.outside(site="ojp", job_id="55", site_ref="hash-55")
        self.assertEqual((out["application_id"], out["created"]), (pasted, False))
        self.assertIn("ujf sent --app %d --site-ref hash-55" % pasted, out["note"])
        self.assertEqual(self.rows("SELECT site_ref FROM applications WHERE id = ?", pasted),
                         [(None,)])
        first = self.outside(job_id="9002", site_ref="p-2")
        out = self.outside(job_id="9002", site_ref="p-3")
        self.assertEqual((out["application_id"], out["created"]),
                         (first["application_id"], False))
        self.assertEqual(len(self.rows("SELECT id FROM applications")), 3)

    def test_other_applications_and_waiting_items_are_left_alone(self):
        job_pk = self.job("55", site="ojp", bid=20)
        draft = self.draft(job_pk)
        self.run_cli("await", "--json-file", self.file(
            {"tool": "apply_to_job", "label": "L",
             "input": {"job_id": 55, "subject": "S", "message": "M"}}))
        other = self.draft(self.job("56", site="ojp"))
        ledger.mark_approved(self.db(), other)
        keep = lambda: (self.rows("SELECT * FROM actions"),
                        self.rows("SELECT * FROM applications WHERE id IN (?, ?)", draft, other),
                        self.rows("SELECT * FROM jobs ORDER BY id"))
        before = keep()
        out = self.outside(site="ojp", job_id="55", site_ref="hash-55", bid=30,
                           label="A different label")
        self.assertEqual(keep(), before)
        self.assertEqual(self.rows("SELECT stage FROM events WHERE application_id = ?", draft), [])
        self.assertEqual((out["job_pk"], out["created"], out["draft"]), (job_pk, True, draft))
        self.assertNotEqual(out["application_id"], draft)
        # A job row that already exists keeps what it holds. The bid as sent goes in the note.
        self.assertEqual(self.rows("SELECT bid, label FROM jobs WHERE id = ?", job_pk),
                         [(20, "Demo job")])
        self.assertIn("Bid as sent: 30", self.rows(
            "SELECT notes FROM applications WHERE id = ?", out["application_id"])[0][0])
        self.assertEqual(self.undo(out["application_id"])["job_removed"], False)
        self.assertEqual(keep(), before)
        self.assertEqual(len(self.rows("SELECT id FROM jobs")), 2)

    def test_outside_sent_refuses_while_a_send_for_the_job_is_unconfirmed(self):
        app = self.draft(self.job("9001"))
        ledger.mark_approved(self.db(), app)
        for state in ("approved", "unknown"):
            with self.db() as conn:
                conn.execute("UPDATE applications SET state = ?", (state,))
            before = self.everything()
            out = self.outside(code=1)
            self.assertIn("readback --app %d" % app, out["error"])
            self.assertEqual(self.everything(), before)

    def test_outside_sent_refuses_bad_input_and_writes_nothing(self):
        for bad in ({"site": "linkedin"}, {"job_id": ""}, {"job_id": None}, {"site_ref": "  "},
                    {"site_ref": 7}, {"label": " "}, {"label": 5}, {"bid": "$20"}, {"bid": True},
                    {"cost": "12"}, {"cost_unit": "points"}, {"cost_unit": "ap"},
                    {"sent_at": "last Tuesday"}, {"sent_at": 20261205}, {"text": 5},
                    {"sent_by": 5}, {"link": 5}, {"style": "A"}, {"call": "submit_now"}):
            out = self.outside(code=1, **bad)
            self.assertEqual(list(out), ["error"], bad)
        for missing in ("site", "job_id", "site_ref", "label"):
            record = {"site": "upwork", "job_id": "1", "site_ref": "r", "label": "L"}
            del record[missing]
            out = self.run_cli("outside-sent", "--json-file", self.file(record), code=1)
            self.assertIn(missing, out["error"])
        for table in ("jobs", "applications", "events"):
            self.assertEqual(self.rows("SELECT * FROM %s" % table), [], table)

    def test_outside_sent_refuses_a_failed_application_until_it_is_settled(self):
        app = self.draft(self.job("9001"))
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = 'failed'")
        before = self.everything()
        out = self.outside(code=1)
        # The read-back may have lagged: the send on the site is most likely the plugin's own.
        for needle in ("failed", "ujf draft", "ujf sent --app %d --site-ref p-1" % app,
                       "ujf event --app %d --stage dead --source user" % app):
            self.assertIn(needle, out["error"], needle)
        self.assertEqual(self.everything(), before)
        # The plugin's own path keeps the style: the failed row comes back and is marked sent.
        self.assertEqual(self.draft(self.job("9001")), app)
        self.run_cli("sent", "--app", app, "--site-ref", "p-1")
        self.assertEqual(self.rows("SELECT state, style, sent_by FROM applications"),
                         [("sent", "A", None)])

    def test_a_failed_application_marked_dead_no_longer_blocks(self):
        app = self.draft(self.job("9001"))
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = 'failed'")
        self.run_cli("event", "--app", app, "--stage", "dead", "--source", "user")
        out = self.outside()
        self.assertTrue(out["created"])
        self.assertEqual(self.rows("SELECT state FROM applications WHERE id = ?", app),
                         [("failed",)])

    # -- the same job under its different Upwork spellings ------------------
    def test_imported_tilde_ids_match_the_numeric_job_id(self):
        self.import_upwork("https://www.upwork.com/jobs/~021987654321098765432",
                           "https://www.upwork.com/jobs/Some-title_~011876543210987654321/")
        self.assertEqual(self.rows("SELECT job_id FROM jobs ORDER BY id"),
                         [("~021987654321098765432",), ("~011876543210987654321",)])
        out = self.check([{"job_id": "1987654321098765432", "site_ref": "p-a"},
                          {"job_id": "1876543210987654321", "site_ref": "p-b"},
                          {"job_id": "~021765432109876543210", "site_ref": "p-c"}])
        # The untracked one comes back as the plain number, the form outside-sent stores.
        self.assertEqual(out, {"tracked": 2, "untracked": [
            {"job_id": "1765432109876543210", "site_ref": "p-c"}]})
        before = self.everything()
        out = self.outside(job_id="1987654321098765432", site_ref="p-a")
        self.assertFalse(out["created"])
        self.assertIn("already has a sent application", out["note"])
        self.assertEqual(self.everything(), before)

    def test_a_judged_job_is_found_under_either_spelling(self):
        tilde = self.job("~021987654321098765432")          # judged under the URL form
        plain = self.job("1876543210987654321")             # judged under the number
        self.outside(job_id="1987654321098765432", site_ref="p-a")
        self.outside(job_id="~021876543210987654321", site_ref="p-b",
                     link="https://www.upwork.com/jobs/~021876543210987654321")
        self.assertEqual(self.rows("SELECT job_pk FROM applications ORDER BY id"),
                         [(tilde,), (plain,)])
        self.assertEqual(len(self.rows("SELECT id FROM jobs")), 2)
        # A new job row holds the plain number, like judge record.
        self.outside(job_id="~021765432109876543210", site_ref="p-c",
                     link="https://www.upwork.com/jobs/~021765432109876543210")
        self.assertEqual(self.rows("SELECT job_id FROM jobs ORDER BY id DESC LIMIT 1"),
                         [("1765432109876543210",)])
        self.assertEqual(self.check([{"job_id": "~021765432109876543210", "site_ref": "x"}]),
                         {"tracked": 1, "untracked": []})

    # -- swapped ids --------------------------------------------------------
    def test_swapped_ids_are_refused_and_nothing_is_written(self):
        job, proposal = "1987654321098765432", "1555555555555555555"
        link = "https://www.upwork.com/jobs/~02" + job
        self.outside(job_id=job, site_ref=proposal, link=link)
        before = self.everything()
        # The proposal id passed as the job id, with the job's real link.
        out = self.outside(job_id=proposal, site_ref=job, link=link, code=1)
        self.assertIn("swapped", out["error"])
        self.assertEqual(self.everything(), before)
        # The same mistake on a job the tracker has never seen: the link gives it away.
        other = "1444444444444444444"
        out = self.outside(job_id="1333333333333333333", site_ref=other,
                           link="https://www.upwork.com/jobs/~02" + other, code=1)
        self.assertIn("link", out["error"])
        out = self.check([{"job_id": proposal, "site_ref": job}], code=1)
        self.assertIn("swapped", out["error"])
        self.assertEqual(self.everything(), before)

    def test_upwork_needs_a_link_that_holds_the_job_id(self):
        record = {"site": "upwork", "job_id": "1987654321098765432", "site_ref": "p-1",
                  "label": "L"}
        out = self.run_cli("outside-sent", "--json-file", self.file(record), code=1)
        self.assertIn("link", out["error"])
        for link in ("https://www.upwork.com/jobs/~0219876543210987654329",   # a longer number
                     "https://www.upwork.com/jobs/~02987654321098765432",
                     "https://www.upwork.com/nx/proposals/1987654321098765432x"):
            self.outside(job_id="1987654321098765432", link=link, code=1)
        self.assertEqual(self.rows("SELECT * FROM jobs"), [])
        for n, link in enumerate(("https://www.upwork.com/jobs/~021987654321098765432",
                                  "https://www.upwork.com/jobs/A-title_~021987654321098765432/",
                                  "https://www.upwork.com/jobs/1987654321098765432")):
            out = self.outside(job_id="1987654321098765432", site_ref="p-%d" % n, link=link)
            self.assertEqual(out["created"], n == 0)

    def test_an_onlinejobs_job_id_is_a_number(self):
        for bad in ("a1b2c3hash", "job-55"):
            out = self.outside(site="ojp", job_id=bad, site_ref="55", code=1)
            self.assertIn("number", out["error"])
            self.assertIn("number", self.check([{"job_id": bad, "site_ref": "55"}], site="ojp",
                                               code=1)["error"])
        out = self.outside(site="ojp", job_id="55", site_ref="a1b2c3hash",
                           link="https://www.onlinejobs.ph/jobseekers/job/Some-role-155", code=1)
        self.assertIn("link", out["error"])
        self.outside(site="ojp", job_id="55", site_ref="a1b2c3hash",
                     link="https://www.onlinejobs.ph/jobseekers/job/Some-role-55")
        self.assertEqual(self.rows("SELECT * FROM jobs WHERE site = 'upwork'"), [])

    # -- undo ---------------------------------------------------------------
    def test_undo_removes_a_wrong_outside_record_and_the_job_it_made(self):
        out = self.outside()
        self.assertEqual(self.undo(out["application_id"]),
                         {"removed": out["application_id"], "job_removed": True})
        for table in ("jobs", "applications", "events"):
            self.assertEqual(self.rows("SELECT * FROM %s" % table), [], table)
        self.assertEqual(self.check([{"job_id": "9001", "site_ref": "p-1"}])["tracked"], 0)
        self.assertIn("no application", self.undo(out["application_id"], code=1)["error"])

    def test_undo_keeps_a_job_it_did_not_make_and_gives_the_style_slot_back(self):
        job_pk = self.job("~s1", style=None)
        self.assertEqual(self.next_style(job_pk), "A")
        draft = self.draft(job_pk)
        before = self.everything()
        out = self.outside(job_id="~s1", site_ref="p-s1", bid=45, cost=9)
        self.assertEqual(self.undo(out["application_id"]),
                         {"removed": out["application_id"], "job_removed": False})
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.rows("SELECT id, state FROM applications"), [(draft, "drafted")])
        # The job holds style A again, so the next job is due B.
        self.assertEqual(self.next_style(self.job("~s2", style=None)), "B")

    def test_undo_keeps_a_job_that_was_judged_or_used_since(self):
        out = self.outside()
        self.job("9001", style=None)                         # judged after the outside record
        self.assertEqual(self.undo(out["application_id"])["job_removed"], False)
        self.assertEqual(self.rows("SELECT job_id, call FROM jobs"), [("9001", "submit_now")])
        self.assertEqual(self.rows("SELECT * FROM applications"), [])

    def test_undo_is_only_for_outside_records_with_no_later_stage(self):
        own = self.draft(self.job("100"))
        self.run_cli("sent", "--app", own, "--site-ref", "p-100")
        out = self.outside()
        self.run_cli("event", "--app", out["application_id"], "--stage", "replied",
                     "--source", "upwork")
        before = self.everything()
        self.assertIn("outside-sent", self.undo(own, code=1)["error"])
        self.assertIn("replied", self.undo(out["application_id"], code=1)["error"])
        self.assertIn("no application", self.undo(999, code=1)["error"])
        self.assertEqual(self.everything(), before)

    # -- one sent application per job ---------------------------------------
    def test_sent_refuses_a_leftover_draft_once_the_job_has_a_sent_application(self):
        draft = self.draft(self.job("9001"))
        out = self.outside()
        self.assertEqual(out["draft"], draft)
        before = self.everything()
        refused = self.run_cli("sent", "--app", draft, "--site-ref", "p-other", code=1)
        self.assertIn("already has a sent application (%d)" % out["application_id"],
                      refused["error"])
        self.assertIn("outside-undo --app %d" % out["application_id"], refused["error"])
        self.assertEqual(self.everything(), before)
        # After the wrong record is taken back, the draft can be marked sent.
        self.undo(out["application_id"])
        self.run_cli("sent", "--app", draft, "--site-ref", "p-1")
        self.assertEqual(self.rows("SELECT id, state, style FROM applications"),
                         [(draft, "sent", "A")])

    def test_paste_sent_refuses_a_leftover_draft_once_the_job_has_a_sent_application(self):
        draft = self.draft(self.job("55", site="ojp"))
        out = self.outside(site="ojp", job_id="55", site_ref="hash-55")
        before = self.everything()
        refused = self.run_cli("paste-sent", "--app", draft, code=1)
        self.assertIn("already has a sent application (%d)" % out["application_id"],
                      refused["error"])
        self.assertIn("outside-undo --app %d" % out["application_id"], refused["error"])
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM applications WHERE state = 'sent'"),
                         [(1,)])
        # With the wrong record taken back, the pasted draft is the one send.
        self.undo(out["application_id"])
        self.run_cli("paste-sent", "--app", draft)
        self.assertEqual(self.rows("SELECT id, state, style FROM applications"),
                         [(draft, "sent", "A")])

    def test_undo_refuses_a_record_the_user_edited_on_the_page(self):
        from ujf.server import api
        out = self.outside()
        app = out["application_id"]
        conn = self.db()
        self.assertEqual(api.edit(conn, {"id": app, "field": "notes", "value": "my own note"})[0],
                         200)
        before = self.everything()
        edits = self.rows("SELECT * FROM edits")
        self.assertEqual([(row[1], row[2]) for row in edits], [("applications", app)])
        refused = self.undo(app, code=1)
        for needle in ("edited on the page", "notes",
                       "ujf event --app %d --stage dead --source user" % app):
            self.assertIn(needle, refused["error"], needle)
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.rows("SELECT * FROM edits"), edits)
        # An edit on some other application does not block this one.
        other = self.outside(job_id="9002", site_ref="p-2")
        self.assertEqual(self.undo(other["application_id"])["job_removed"], True)

    def test_an_old_hex_id_is_fixed_once_with_ujf_sent(self):
        self.import_upwork("https://www.upwork.com/jobs/~01a1b2c3d4e5f6a7b8")
        ((imported, job_id),) = self.rows(
            "SELECT a.id, j.job_id FROM applications a JOIN jobs j ON j.id = a.job_pk")
        self.assertEqual(job_id, "~01a1b2c3d4e5f6a7b8")     # letters: no number to match
        seen = [{"job_id": "1987654321098765432", "site_ref": "p-old"}]
        self.assertEqual(self.check(seen)["tracked"], 0)
        self.run_cli("sent", "--app", imported, "--site-ref", "p-old")
        self.assertEqual(self.check(seen), {"tracked": 1, "untracked": []})
        self.assertEqual(self.rows("SELECT state, site_ref, sent_by FROM applications"),
                         [("sent", "p-old", None)])

    # -- sent time ----------------------------------------------------------
    def test_sent_at_reads_the_offsets_and_fractions_sites_send(self):
        for n, given in enumerate(("2026-12-05T16:30:00+0800", "2026-12-05T03:00:00-0530",
                                   "2026-12-05T16:30:00+08", "2026-12-05T08:30:00+0000",
                                   "2026-12-05T08:30:00.1234567Z", "2026-12-05T08:30:00.5+00:00",
                                   "2026-12-05T08:30Z")):
            self.outside(job_id="j%d" % n, site_ref="p-%d" % n, sent_at=given)
        self.assertEqual(self.rows("SELECT DISTINCT sent_at FROM applications"),
                         [("2026-12-05T08:30:00Z",)])
        # What Python 3.9's fromisoformat is handed: a colon in the zone, no fraction.
        for given, want in (("2026-12-05T16:30:00+0800", "2026-12-05T16:30:00+08:00"),
                            ("2026-12-05T03:00:00-0530", "2026-12-05T03:00:00-05:30"),
                            ("2026-12-05T16:30:00+08", "2026-12-05T16:30:00+08:00"),
                            ("2026-12-05T08:30:00.1234567Z", "2026-12-05T08:30:00+00:00"),
                            ("2026-12-05", "2026-12-05"), ("2026-12-05 08:30:00", "2026-12-05 08:30:00")):
            self.assertEqual(ledger._iso_text(given), want, given)

    # -- style: no slot, no place in the comparison -------------------------
    def test_an_outside_send_takes_no_style_slot(self):
        for n in range(3):
            self.outside(job_id="out%d" % n, site_ref="p-out%d" % n)
        self.assertEqual(self.rows("SELECT DISTINCT style FROM jobs"), [(None,)])
        jobs = [self.job("~s%d" % n, style=None) for n in range(4)]
        self.assertEqual("".join(self.next_style(pk) for pk in jobs), "ABAB")

    def test_a_job_that_held_a_style_frees_it_when_the_send_was_outside(self):
        first = self.job("~s1", style=None)
        self.assertEqual(self.next_style(first), "A")
        self.draft(first)
        # The user applied to it by hand: no letter in style A went out.
        self.outside(job_id="~s1", site_ref="p-s1")
        second, third = self.job("~s2", style=None), self.job("~s3", style=None)
        self.assertEqual(self.next_style(second) + self.next_style(third), "AB")
        self.assertEqual(self.next_style(first), "A")     # the job's own record is not rewritten

    def test_outside_sends_stay_out_of_the_style_comparison(self):
        out = self.outside(sent_at=date.today().isoformat() + "T04:00:00Z")
        styled = self.job("~s1", style="A")
        self.draft(styled)
        self.outside(job_id="~s1", site_ref="p-s1")
        self.run_cli("event", "--app", out["application_id"], "--stage", "replied",
                     "--source", "upwork")
        with self.db() as conn:
            got = funnel.style_stats(conn)
        self.assertEqual([(r["sent"], r["replied"]) for r in got], [(0, 0)] * 4)
        text = self.run_cli("summary")["text"]
        self.assertIn("Upwork A: 0 sent", text)
        self.assertIn("Upwork B: 0 sent", text)

    def test_a_picked_hook_is_not_credited_with_an_outside_send(self):
        job_pk = self.job("~s1")
        self.run_cli("hooks", "add", "--json-file", self.file(
            {"job_pk": job_pk, "gist": "g", "preview": "p", "stands_on": "s",
             "verdict": "picked", "reason": "", "style": "A"}))
        self.outside(job_id="~s1", site_ref="p-s1")
        self.assertEqual(self.run_cli("hooks", "list")["hooks"][0]["events"], [])

    # -- funnel: a real send ------------------------------------------------
    def test_an_outside_send_counts_in_the_funnel(self):
        today = date.today()
        self.outside(sent_at=today.isoformat() + "T04:00:00Z", cost=10)
        old = self.outside(job_id="9002", site_ref="p-2",
                           sent_at=(today - timedelta(days=30)).isoformat() + "T04:00:00Z")
        with self.db() as conn:
            self.assertEqual(funnel.week_counts(conn, today)["sent"], 1)   # by its own sent time
        self.assertIn("sent 1 ", self.run_cli("summary")["text"])
        # Later stages are recorded on it like on any other application.
        self.run_cli("event", "--app", old["application_id"], "--stage", "replied",
                     "--source", "upwork")
        with self.db() as conn:
            self.assertEqual(len(funnel._furthest(conn, "upwork")), 2)
            self.assertEqual(funnel.usual_rate(conn, "viewed", "upwork"), 50)
            self.assertEqual(funnel.week_counts(conn, today)["replied"], 1)

    def test_outside_sends_count_toward_the_users_real_rates(self):
        for n in range(20):
            self.outside(job_id="j%d" % n, site_ref="p-%d" % n, cost=10)
        with self.db() as conn:
            rates = funnel.real_rates(conn)
        self.assertEqual((rates["replied"], rates["connects_per_proposal"]), (0.0, 10.0))


class DraftRetiresOlderTest(Base):
    """T50: a second draft for a job retires the older live draft."""

    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def rows(self, sql):
        return [tuple(r) for r in self.db().execute(sql)]

    def test_a_new_draft_retires_the_older_one(self):
        job = self.job("~demo1")
        first = self.draft(job)
        second = self.run_cli("draft", "--json-file", self.file(
            letter(job, "A different opening entirely for this one", subject="S")))["application_id"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.rows("SELECT application_id, stage, source FROM events"),
                         [(first, "dead", "user")])
        self.assertEqual(self.rows("SELECT id, state FROM applications ORDER BY id"),
                         [(first, "drafted"), (second, "drafted")])
        third = self.run_cli("draft", "--json-file", self.file(
            letter(job, "Yet another opening with nothing shared", subject="S")))["application_id"]
        self.assertEqual(self.rows("SELECT application_id FROM events ORDER BY application_id"),
                         [(first,), (second,)])
        self.assertIn("dead", self.run_cli("sent", "--app", second, "--site-ref", "1",
                                           code=1)["error"])
        self.run_cli("sent", "--app", third, "--site-ref", "1")

    def test_other_jobs_and_non_drafted_rows_are_left_alone(self):
        job, other = self.job("~demo1"), self.job("~demo2")
        kept = self.draft(other)
        sent = self.draft(job)
        self.run_cli("sent", "--app", sent, "--site-ref", "1")
        approved = self.run_cli("draft", "--json-file", self.file(
            letter(job, "A second letter after the first was sent", subject="S")))["application_id"]
        ledger.mark_approved(self.db(), approved)
        self.run_cli("draft", "--json-file", self.file(
            letter(job, "A third letter with its own words here", subject="S")))
        self.assertEqual(self.rows("SELECT application_id, stage FROM events ORDER BY id"),
                         [(sent, "sent")])
        self.assertNotIn(kept, [r[0] for r in self.rows("SELECT application_id FROM events")])

    def test_a_drafted_row_that_reached_the_client_is_not_retired(self):
        job = self.job("~demo1")
        for stage in ("sent", "replied"):
            hand = self.draft(job)
            self.run_cli("event", "--app", hand, "--stage", stage, "--source", "upwork")
            self.draft(job)
            self.assertEqual(self.rows(
                "SELECT stage FROM events WHERE application_id = %d" % hand), [(stage,)])

    def test_a_failed_row_coming_back_retires_a_live_draft(self):
        job = self.job("~demo1")
        failed = self.draft(job)
        with self.db() as conn:
            conn.execute("UPDATE applications SET state = 'failed' WHERE id = ?", (failed,))
            live = conn.execute("INSERT INTO applications (job_pk, state, text_sent, style) "
                                "VALUES (?, 'drafted', 'x', 'A')", (job,)).lastrowid
        back = self.draft(job)
        self.assertEqual(back, failed)
        self.assertEqual(self.rows("SELECT application_id, stage FROM events"), [(live, "dead")])


class WriterTest(Base):
    def setUp(self):
        super().setUp()
        self.run_cli("init")

    def add(self, name, value, verb="add", code=0):
        return self.run_cli(name, verb, "--json-file", self.file(value), code=code)

    def size(self, table):
        return self.db().execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]

    def test_worksheet_set_and_list(self):
        self.assertEqual(self.run_cli("worksheet", "list"), {"worksheet": {}})
        self.assertEqual(self.add("worksheet", {"niche": "demo", "tools": ["a", "b"], "x": None},
                                  verb="set"), {"saved": ["niche", "tools", "x"]})
        self.add("worksheet", {"niche": "123"}, verb="set")
        self.assertEqual(self.run_cli("worksheet", "list")["worksheet"],
                         {"niche": "123", "tools": ["a", "b"], "x": None})
        for bad in ({}, [1], {"": 1}, {"  ": 1}):
            self.add("worksheet", bad, verb="set", code=1)
        self.assertEqual(self.size("worksheet"), 3)

    def test_standing_answers_are_one_worksheet_object(self):
        answers = {"main_tool": "Demo CRM", "main_tool_first_year": 2020,
                   "can_do_without_client_example": ["Tool A", "Tool B"], "takes_full_time": True,
                   "records_video_when_asked": "only for a post worth it",
                   "rate_negotiable": False}
        self.assertEqual(self.add("worksheet", {"standing_answers": answers}, verb="set"),
                         {"saved": ["standing_answers"]})
        self.assertEqual(self.run_cli("worksheet", "list")["worksheet"]["standing_answers"],
                         answers)

    def test_job_filters_setting_holds_the_users_lines(self):
        self.assertEqual(self.run_cli("settings", "get", "job_filters"),
                         {"key": "job_filters", "value": []})
        lines = ["Under 10 proposals", "Client has hired before", "Fixed price $200 to $600",
                 "No developer roles"]
        self.assertEqual(self.run_cli("settings", "set", "job_filters", "--json-file",
                                      self.file(lines)), {"key": "job_filters", "value": lines})
        out = self.run_cli("settings", "set", "job_filters", "--json-file",
                           self.file("Under 10 proposals"), code=1)
        self.assertIn("job_filters", out["error"])
        self.assertEqual(self.run_cli("settings", "get", "job_filters")["value"], lines)

    def test_proof_add_and_list(self):
        record = {"text": "Built a demo thing", "start_date": "2025-01-01", "end_date": None,
                  "link": "https://example.com", "evidence_id": "e1"}
        self.assertEqual(self.add("proof", record), {"id": 1})
        self.add("proof", {"text": "Only text"})
        first, second = self.run_cli("proof", "list")["proof"]
        self.assertEqual(first, dict(record, id=1))
        self.assertEqual((second["text"], second["link"]), ("Only text", None))
        for bad in ({}, {"text": " "}, {"text": 5}, {"text": "t", "extra": 1},
                    {"text": "t", "link": ["x"]}):
            self.add("proof", bad, code=1)
        self.assertEqual(self.size("proof"), 2)

    def test_proof_remove(self):
        self.add("proof", {"text": "Keep me"})
        self.add("proof", {"text": "Duplicate"})
        self.add("proof", {"text": "Keep me too"})
        # A middle id, so a delete that reaches neighbouring rows is caught.
        self.assertEqual(self.run_cli("proof", "remove", "--id", "2"), {"removed": 2})
        self.assertEqual(sorted(p["text"] for p in self.run_cli("proof", "list")["proof"]),
                         ["Keep me", "Keep me too"])
        self.run_cli("proof", "remove", "--id", "2", code=1)
        self.run_cli("proof", "remove", "--id", "x", code=2)
        self.assertEqual(self.size("proof"), 2)

    def test_only_proof_has_remove(self):
        for command in ("keywords", "qbank"):
            self.run_cli(command, "remove", "--id", "1", code=2)

    def test_keywords_add_and_list_and_excerpt_is_prunable(self):
        self.add("keywords", {"phrase": "crm setup", "count": 3, "source": "posts",
                              "note": "n", "excerpt": "made-up excerpt"})
        self.add("keywords", {"phrase": "plain"})
        first, second = self.run_cli("keywords", "list")["keywords"]
        self.assertEqual((first["phrase"], first["count"], first["excerpt"]),
                         ("crm setup", 3, "made-up excerpt"))
        self.assertTrue(first["excerpt_saved_at"].endswith("Z"))
        self.assertEqual((second["excerpt"], second["excerpt_saved_at"]), (None, None))
        for bad in ({}, {"phrase": ""}, {"phrase": "p", "count": "3"},
                    {"phrase": "p", "count": True}, {"phrase": "p", "excerpt": 4},
                    {"phrase": "p", "excerpt_saved_at": "2099-01-01T00:00:00Z"}):
            self.add("keywords", bad, code=1)
        self.assertEqual(self.size("keywords"), 2)
        with self.db() as conn:
            conn.execute("UPDATE keywords SET excerpt_saved_at = '2020-01-01T00:00:00Z' "
                         "WHERE excerpt IS NOT NULL")
        self.assertEqual(self.run_cli("prune")["keywords"], 1)
        self.assertIsNone(self.run_cli("keywords", "list")["keywords"][0]["excerpt"])

    def test_qbank_add_and_list(self):
        self.assertEqual(self.add("qbank", {"question": "Why you?", "answer": "Because."}),
                         {"id": 1})
        (row,) = self.run_cli("qbank", "list")["qbank"]
        self.assertEqual((row["question"], row["answer"]), ("Why you?", "Because."))
        self.assertTrue(row["approved_at"].endswith("Z"))
        for bad in ({"question": "q"}, {"question": "q", "answer": ""},
                    {"question": "q", "answer": "a", "approved_at": "x"}):
            self.add("qbank", bad, code=1)
        self.assertEqual(self.size("question_bank"), 1)
        self.assertEqual(self.size("actions"), 0)


class ScoreboardTest(Base):
    def test_start_prints_url_and_opens_it_and_stop_stops(self):
        from ujf.server import app
        with mock.patch.object(app, "run_detached", return_value={"port": 5123, "token": "tk"}), \
                mock.patch.object(app, "stop", return_value=True) as stop, \
                mock.patch("webbrowser.open", return_value=True) as opened:
            self.run_cli("init")
            self.assertEqual(self.run_cli("scoreboard", "start"),
                             {"url": "http://127.0.0.1:5123/?t=tk", "opened": True})
            opened.assert_called_once_with("http://127.0.0.1:5123/?t=tk")
            self.assertEqual(self.run_cli("scoreboard", "stop"), {"stopped": True})
            stop.assert_called_once_with()
        self.run_cli("scoreboard", "restart", code=2)

    def test_failures_and_a_missing_page_give_a_clear_message(self):
        from ujf.server import app
        self.run_cli("init")
        with mock.patch.object(app, "run_detached", side_effect=RuntimeError("did not start")), \
                mock.patch("webbrowser.open") as opened:
            self.assertEqual(self.run_cli("scoreboard", "start", code=1),
                             {"error": "did not start"})
            opened.assert_not_called()
        with mock.patch.dict(sys.modules, {"ujf.server": None}):
            for verb in ("start", "stop"):
                self.assertIn("command center is not installed",
                              self.run_cli("scoreboard", verb, code=1)["error"])


if __name__ == "__main__":
    unittest.main()
