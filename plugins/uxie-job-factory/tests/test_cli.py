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

from ujf import actions, cli, db, gate, paths, settings  # noqa: E402

COMMANDS = {"init", "settings", "prune", "stuck", "judge", "draft", "await", "readback", "event",
            "snapshot", "summary", "export", "migrate", "profile-change", "scoreboard",
            "paste-sent", "worksheet", "proof", "keywords", "qbank"}
UP = "mcp__upwork__upwork__"
OJP = "mcp__plugin_uxie-job-factory-ojp_ojp__"
FIXTURES = PKG / "tests" / "fixtures"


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

    def job(self, job_id="~demo1", site="upwork", **more):
        record = dict({"site": site, "job_id": job_id, "label": "Demo job", "call": "submit_now"},
                      **more)
        return self.run_cli("judge", "record", "--json-file", self.file(record))["job_pk"]

    def draft(self, job_pk):
        return self.run_cli("draft", "--json-file", self.file(
            {"job_pk": job_pk, "subject": "S", "text": "Hello"}))["application_id"]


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
        from ujf import facts
        want = facts.sheet(job, {"rate": 22, "rate_floor": 18, "connects_budget_week": 150,
                                 "phase": None, "weights": self.run_cli(
                                     "settings", "get", "weights")["value"]})
        self.assertEqual(out["score"], want["score"])
        self.assertEqual(self.db().execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 0)
        self.run_cli("snapshot", "--json-file", self.file(snapshot_data(review_ratings=[5])))
        out = self.run_cli("judge", "sheet", "--json-file", self.file({"job": job}))
        self.assertIn("Phase 2.", "\n".join(out["lines"]))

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
                         ("'=HYPERLINK(1)", "drafted", "Hello"))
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
        self.assertEqual(self.run_cli("proof", "remove", "--id", "2"), {"removed": 2})
        self.assertEqual([p["text"] for p in self.run_cli("proof", "list")["proof"]], ["Keep me"])
        self.run_cli("proof", "remove", "--id", "2", code=1)
        self.run_cli("proof", "remove", "--id", "x", code=2)
        self.assertEqual(self.size("proof"), 1)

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
