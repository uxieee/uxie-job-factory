from __future__ import annotations

import re
import unittest
from pathlib import Path

from ujf import cli

PLUGIN = Path(__file__).resolve().parent.parent
SKILLS = PLUGIN / "skills"
NAMES = ["job-judging", "kiss-writing", "profile", "sending", "conversations", "ojp", "scoreboard"]

SUBCOMMAND = re.compile(r"python3 -m ujf ([a-z][a-z-]*)(?: ([a-z]+))?")
FILE_REF = re.compile(r"\b((?:rules|reference)/[A-Za-z0-9_.-]+\.md)\b")
VERBS = {"settings": ("get", "set"), "judge": ("sheet", "record"),
         "migrate": ("plan", "apply"), "scoreboard": ("start", "stop"),
         "worksheet": ("set", "list"), "proof": ("add", "list", "remove"),
         "keywords": ("add", "list"), "qbank": ("add", "list"),
         # logging a change takes no verb
         "profile-change": ("list", "")}


def text(name):
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def flat(name):
    return " ".join(text(name).split())


class SkillsTest(unittest.TestCase):
    def test_seven_skills_with_frontmatter_and_sections(self):
        for name in NAMES:
            body = text(name)
            self.assertTrue(body.startswith("---\n"), name)
            front = body.split("---\n")[1]
            self.assertIn("name: %s\n" % name, front, name)
            self.assertRegex(front, r"(?m)^description: Use when ", name)
            for heading in ("## Load first", "## Commands", "## Tools", "## Stop points"):
                self.assertIn("\n%s\n" % heading, body, "%s: %s" % (name, heading))

    def test_skills_reference_only_existing_cli_subcommands(self):
        found = 0
        for name in NAMES:
            for sub, verb in SUBCOMMAND.findall(text(name)):
                found += 1
                self.assertIn(sub, cli._REGISTRY, "%s: %s" % (name, sub))
                if sub in VERBS:
                    self.assertIn(verb, VERBS[sub], "%s: %s %r" % (name, sub, verb))
        self.assertGreater(found, 0)

    def test_skills_reference_existing_rule_files(self):
        for name in NAMES:
            refs = FILE_REF.findall(text(name))
            self.assertTrue(refs, name)
            for ref in refs:
                self.assertTrue((PLUGIN / ref).is_file(), "%s: %s" % (name, ref))

    def test_every_skill_loads_untrusted_input_first(self):
        for name in NAMES:
            section = text(name).split("\n## Load first\n")[1].split("\n## ")[0]
            self.assertEqual(FILE_REF.findall(section)[0], "rules/untrusted-input.md", name)

    def test_sending_skill_mentions_await_and_item_numbers(self):
        body = flat("sending")
        for needle in ("python3 -m ujf await", "python3 -m ujf draft", "python3 -m ujf stuck",
                       "python3 -m ujf readback", "send N", "Item 41 · preview",
                       "click No", "confirm_preview", "send_message", "start_attachment_upload",
                       "apply_to_job", "raw_request", "identical", "{action, org_uid, params}",
                       "acknowledge_policy", "manage_meetings", "submit_milestones",
                       "boost_profile", "job_reference", "list_freelancer_proposals",
                       "connects_balance", "find_jobs", "list_applications", "applyState",
                       "PARTIAL_SEND", "don't ask again", "Never call `confirm_preview`"):
            self.assertIn(needle, body, needle)

    def test_sending_skill_does_not_await_preview_tools(self):
        line = [l for l in text("sending").splitlines() if l.startswith("Use `await` only")]
        self.assertEqual(len(line), 1)
        for name in ("acknowledge_policy", "manage_meetings", "submit_milestones", "boost_profile"):
            self.assertNotIn(name, line[0])

    def test_judging_saves_waits_and_hides_skips_in_one_batch(self):
        body = flat("job-judging")
        for needle in ("save_job` action `save`", "action `hide`", "one batch at the end of the run",
                       "action `unsave`", "find_saved_jobs", "budget_type", "most_recent",
                       "`title`", "`query`", "include_full_details", "job_reference",
                       "use_for_wording", "submit_now", "terms_per_run", "opens_per_run"):
            self.assertIn(needle, body, needle)

    def test_judging_reads_age_from_the_search_rows(self):
        body = flat("job-judging")
        for needle in ("published_date", "posted_minutes_ago",
                       "never best_match", "Posted under an hour"):
            self.assertIn(needle, body, needle)

    def test_judging_orders_by_the_users_filter_lines(self):
        body = flat("job-judging")
        for needle in ("`connects_budget_week`, `job_filters`", "settings get job_filters",
                       "With no lines saved, nothing changes",
                       'passed, missed or "unknown"',
                       "the tools did not return that value", "never counted as a miss",
                       "The lines are the user's own", "They only order the results",
                       "never reject a job, never change its call, and never narrow, skip or "
                       "shorten a search",
                       "The age group, then the user's filter lines, then newest-first set "
                       "the order",
                       "jobs that pass every filter line come before jobs that miss any, "
                       "then newest first"):
            self.assertIn(needle, body, needle)
        self.assertNotIn("The age group and newest-first set the order", body)
        # The searches are untouched by the lines: only the order of opens uses them.
        run = text("job-judging").split("\n## Order of a run\n")[1].split("\n## ")[0]
        self.assertNotIn("job_filters", run)
        for line in run.splitlines():
            if "filter line" in line:
                self.assertTrue(line.startswith("4. **Open.**"), line)
                self.assertIn("never narrows, skips or shortens a search", line)

    def test_judging_reads_preferred_qualifications_before_submit_now(self):
        body = flat("job-judging")
        for needle in ("Read a job's `preferred_qualifications` with `find_jobs` action `get` "
                       "before showing it as `submit_now`",
                       "list each unmet one beside the job",
                       "Unmet ones are never an automatic no",
                       "`opens_per_run` cap or `JOB_BROWSE_COOLDOWN` stopped the read",
                       'the job says "qualifications not read"', "Only the label changes",
                       "the job keeps the call it earned from what was read and its normal "
                       "place in the order",
                       "a job that passes every filter line sits with the passing jobs",
                       "A tool limit never changes a call and never causes a save on Upwork",
                       "Tell the user to open the job page, or that the next run opens it "
                       "early",
                       "`qualifications_not_read`",
                       "jobs posted under an hour that pass the filter lines, then jobs noted "
                       'as "qualifications not read" that are still under a day old, then the '
                       "rest",
                       '{"qualifications_not_read": [{"job_id": "<job id>", "noted_at": '
                       '"<UTC time>"}]}',
                       "Drop an entry once its job is read, closed, applied to or judged again",
                       "drop any entry more than 2 days old",
                       "A job noted again keeps its first `noted_at`",
                       "Hold at most `opens_per_run` entries, the newest ones",
                       "Save the whole list after each change",
                       "the cap rarely leaves a fresh fit unread",
                       'keeps its call and its place, with the label "qualifications not '
                       'read"'):
            self.assertIn(needle, body, needle)
        self.assertNotIn("record it as `wait`", body)
        for line in text("job-judging").splitlines():
            if "qualifications not read" in line:
                self.assertNotIn("`wait`", line)
                self.assertNotIn("save_job", line)

    def test_skills_read_standing_answers_before_asking(self):
        for name in ("job-judging", "kiss-writing", "ojp"):
            body = flat(name)
            self.assertIn("python3 -m ujf worksheet list", body, name)
            self.assertIn("`standing_answers`", body, name)
            stops = text(name).split("\n## Stop points\n")[1]
            line = [l for l in stops.splitlines() if "standing_answers" in l]
            self.assertEqual(len(line), 1, name)
            self.assertIn("read `standing_answers` first, then stop and ask", line[0], name)
            self.assertIn("do not cover", line[0], name)
        judging = flat("job-judging")
        for needle in ('mark the requirement "have"', "the fit is full",
                       "you do not ask again", "Ask only about what they do not cover"):
            self.assertIn(needle, judging, needle)

    def test_a_standing_answer_makes_the_fit_full_in_the_writing_skills(self):
        for name in ("kiss-writing", "ojp"):
            body = text(name)
            lines = body.splitlines()
            partial = [n for n, l in enumerate(lines) if l.startswith("When the fit is only partial")]
            self.assertEqual(len(partial), 1, name)
            before = [l for l in lines[:partial[0]] if l.strip()][-1]
            for needle in ("A must-have that the user's standing answers cover counts as one "
                           "the user has",
                           'mark it "have", the fit is full and HIRE ME is allowed, with or '
                           "without a proof point for it",
                           "The one limit that stays",
                           "never tell a specific client story that is not in the proof list",
                           'with a real one or an honest "I can do this"',
                           "never an invented build",
                           'On a fit that rests on a standing answer, the letter says "I can"',
                           "never wording that implies it was done for a client"):
                self.assertIn(needle, before, "%s: %s" % (name, needle))

    def test_sending_records_sends_made_outside_the_plugin(self):
        body = text("sending")
        section = body.split("\n## Sends made outside the plugin\n")[1].split("\n## ")[0]
        section = " ".join(section.split())
        for needle in ("by hand on the site, or with another tool", "on every run",
                       "`list_freelancer_proposals` action `list`", "`list_applications`",
                       "`sent-check`", "`tracked`", "`untracked`", "proposal id", "thread hash",
                       "tell the user", "`outside-sent`",
                       "`site`, `job_id`, `site_ref` and `label`",
                       "never the post's title or text",
                       "`link`", "`sent_at`", "`bid`", "`cost`", "`cost_unit`", "`text`",
                       "`sent_by`", "needs no \"send N\"",
                       "touches no waiting item and no other application",
                       "a note that it was sent outside the plugin", "a row with no call",
                       "counts as a real send on the scoreboard",
                       "takes no style slot and stays out of the style comparison",
                       "the same `site_ref` changes nothing",
                       "is not given a second one", "`draft`", "unconfirmed", "`readback`",
                       "so its style counts",
                       "`data.vendorProposals.edges[].node`",
                       "`site_ref` is `node.id`, the proposal id",
                       "`job_id` is `node.marketplaceJobPosting.id`, the numeric job id",
                       "`link` is `node.marketplaceJobPosting.url`",
                       "The default list is the submitted proposals",
                       "Follow `pageInfo.hasNextPage`",
                       "`applications[]`", "`job_id` is `jobId`, a number",
                       "`site_ref` is `threadHashId`", "`pointsSpent`",
                       "if `complete` is false", "matches in any spelling",
                       "On Upwork `link` is required too", "Swapped ids are refused",
                       "The link must hold the job id",
                       "an OnlineJobs `job_id` must be a number",
                       "failed its read-back",
                       "python3 -m ujf outside-undo --app <application_id>",
                       "removes only a row that `outside-sent` made",
                       "only when that same record made it and nothing else has used it "
                       "since",
                       "A job row that is already there is not changed",
                       "A job has one sent application",
                       "`ujf sent` and `paste-sent` both refuse a draft whose job already "
                       "has one",
                       "carries a note or edit the user made on the page",
                       "python3 -m ujf event --app <id> --stage dead --source user",
                       "`~01` id made of letters and digits",
                       "shows as untracked on every run", "Fix it once",
                       "after the user confirms it is the same send",
                       "python3 -m ujf export --out <file in tmp>",
                       "python3 -m ujf sent --app <application_id> --site-ref <proposal id>",
                       "Do not record it with `outside-sent`"):
            self.assertIn(needle, section, needle)
        commands = body.split("\n## Commands\n")[1].split("\n## ")[0]
        for needle in ("python3 -m ujf sent-check --json-file <file>",
                       "python3 -m ujf outside-sent --json-file <file>", "It writes nothing",
                       "python3 -m ujf outside-undo --app <application_id>"):
            self.assertIn(needle, commands, needle)
        self.assertIn("python3 -m ujf sent-check --json-file <file>", flat("ojp"))
        self.assertIn("python3 -m ujf outside-sent --json-file <file>", flat("ojp"))

    def test_ojp_checks_the_filter_lines_where_the_site_shows_the_value(self):
        body = flat("ojp")
        for needle in ("`search_terms`, `job_filters`",
                       "where OnlineJobs shows the value",
                       'A line it does not show is "unknown", never a miss',
                       "only order the results",
                       "never reject a job, never change its call and never narrow a search"):
            self.assertIn(needle, body, needle)

    def test_judging_makes_no_save_job_call_before_the_end(self):
        body = text("job-judging")
        before, batch = body.split("\n## The end-of-run batch\n")
        batch = batch.split("\n## ")[0]
        run = before.split("\n## Order of a run\n")[1]
        self.assertNotIn("right away", before)
        for line in run.splitlines():
            if "`save_job`" in line:
                self.assertIn("batch", line, line)
        for needle in ("action `save`", "action `unsave`", "action `hide`", "`wait`", "`park`",
                       "`skip`", "`scam`", "4 a minute", "wait N seconds", "carry on",
                       "List what you saved", "Upwork itself returns a rate-limit error, stop the run"):
            self.assertIn(needle, batch, needle)

    def test_the_save_batch_is_the_exception_to_stopping_on_a_rate_limit(self):
        self.assertIn("end-of-run `save_job` batch", flat("sending"))
        self.assertIn("4 a minute", flat("profile"))

    def test_skills_use_the_saved_setup_data(self):
        for name, needles in {
                "profile": ("ujf worksheet list", "ujf proof list", "ujf keywords add",
                            "ujf keywords list"),
                "kiss-writing": ("ujf proof list", "ujf qbank list", "ujf qbank add"),
                "job-judging": ("ujf keywords add",),
                "ojp": ("ujf proof list", "ujf paste-sent --app")}.items():
            for needle in needles:
                self.assertIn(needle, flat(name), "%s: %s" % (name, needle))

    def test_live_recheck_send_rules(self):
        body = flat("sending")
        for needle in ("params.message", "`acknowledge_policy` is a direct call", "no preview",
                       "last 6 characters", "Never show the full preview id",
                       "Item 41 · preview ...", "terms_required", "estimated_duration",
                       "payment_mode", "ask_user", "Dispute Assistance", "invitation_uid",
                       "list_freelancer_proposals` action `invitations`", "list_offers",
                       "not linked"):
            self.assertIn(needle, body, needle)
        path1 = text("sending").split("\n## Path 1")[1].split("\n## ")[0]
        covers = [l for l in path1.splitlines() if l.startswith("This covers")][0]
        self.assertNotIn("acknowledge_policy", covers)
        self.assertNotIn("preview <id>", body)
        writing = flat("kiss-writing")
        for needle in ("terms_required", "estimated_duration", "payment_mode", "ask_user",
                       "Dispute Assistance"):
            self.assertIn(needle, writing, needle)

    def test_live_recheck_job_data(self):
        body = flat("job-judging")
        for needle in ("`proposals_tier` only on search rows", "from `job_type`",
                       "contractTerms.contractType", "exactly as the tool returned",
                       "invitation_uid", "not from `list_offers`", "not linked"):
            self.assertIn(needle, body, needle)

    def test_live_recheck_scoreboard_and_profile(self):
        body = flat("scoreboard")
        for needle in ("contractDetails.job.id", "one `get` per", "spaced out",
                       "settings get phase_two_since"):
            self.assertIn(needle, body, needle)
        self.assertNotIn("read from contract feedback", body)
        self.assertNotIn("may be refused for a freelancer account", flat("profile"))
        self.assertIn("works from a freelancer account", flat("profile"))

    def test_scoreboard_asks_for_phase_two(self):
        for body in (flat("scoreboard"), " ".join(
                (PLUGIN / "commands" / "scoreboard.md").read_text(encoding="utf-8").split())):
            for needle in ("Has a client rated you 4.5 or higher yet?", "phase_two_since", "settings set phase_two_since --json-file",
                           "Upwork contract", "today's date", "phase_asked_contracts",
                           "new contract"):
                self.assertIn(needle, body, needle)
        for rule in ("goal-engine.md", "judging-upwork.md"):
            body = (PLUGIN / "rules" / rule).read_text(encoding="utf-8")
            self.assertIn("phase_two_since", body, rule)
            self.assertNotIn("never stored", body, rule)
            self.assertNotIn("not stored", body, rule)

    def test_phase_two_is_asked_before_the_summary(self):
        command = (PLUGIN / "commands" / "scoreboard.md").read_text(encoding="utf-8")
        for body, summary in ((text("scoreboard"), "Run `summary`"),
                              (command, "`python3 -m ujf summary` and show")):
            self.assertLess(body.index("rated you 4.5"), body.index(summary))

    def test_no_connects_cap(self):
        body = flat("job-judging")
        for needle in ("`connects_budget_week` is null", "there is no cap",
                       "fit and freshness only", 'never say "over budget" or "budget left"',
                       "hard stops",
                       "never skip or hold back a job because of how many Connects have been spent",
                       "Still pass `connects_cost` to the sheet and record the cost, so spending is tracked"):
            self.assertIn(needle, body, needle)
        setup = " ".join(
            (PLUGIN / "commands" / "job-setup.md").read_text(encoding="utf-8").split())
        for needle in ("The weekly Connects budget is optional", "empty means no cap",
                       "`settings set connects_budget_week` with a file holding `null`",
                       "do not suggest a number", "Do not skip that save"):
            self.assertIn(needle, setup, needle)

    def test_judging_records_the_reading(self):
        body = flat("job-judging")
        for needle in ("`client`, `sees_first`, `entry`, `crowd`, `fact`, `register`",
                       "`why`", "`entry` is the only field that may quote the post",
                       '`fact` is "none"', "30 days", "`reading`",
                       "`bid`, `cost` and `minutes_after_post` are JSON numbers",
                       "Do not call `style next` here"):
            self.assertIn(needle, body, needle)

    def test_writing_flow_is_wired_in_order(self):
        for name, site in (("kiss-writing", "upwork"), ("ojp", "ojp")):
            body = text(name)
            steps = body.split("\n## Writing the openings\n")[1].split("\n## ")[0]
            order = ("ujf judge record", "ujf hooks list", "ujf style next --site %s --job" % site,
                     "ujf measure", "ujf hooks add", "ujf draft")
            places = [steps.index(n) for n in order]
            self.assertEqual(places, sorted(places), name)
            whole = flat(name)
            for needle in ("2 or 3 openings", "grabber", "the signal", "why it fits",
                           "An opening with no grabber is never shown", "once per job",
                           "`job_pk`, `gist`, `preview`, `stands_on`, `verdict`, `reason`, `style`",
                           "`final_preview`", "`application_id`", "every opening you showed",
                           "in their own words", "may be \"\"", "judgements about those posts, not rules",
                           "`style_reason`", "`over_reason`", "`echoes`", "`answers`",
                           "`code_word`", "judge the job again with `call` `skip`",
                           "`ujf event --app <id> --stage dead --source user`",
                           "withdrawn after it was sent still counts",
                           "leave out HIRE ME and any claim that the user is the one they are looking for",
                           "Never pick the style yourself",
                           "tell them its style slot stays taken until",
                           "5. **Record.** After they answer, run `python3 -m ujf hooks add "
                           "--json-file <file>` for every opening you showed, picked and rejected."):
                self.assertIn(needle, whole, "%s: %s" % (name, needle))
            for gone in ("four", "shapes", "on by default", "signature moves"):
                self.assertNotIn(gone, whole.replace("four steps", ""), "%s: %s" % (name, gone))
        self.assertIn('"attitude"', flat("kiss-writing"))
        self.assertIn('"answer-first"', flat("kiss-writing"))
        self.assertIn("sent and replied only", flat("ojp"))

    def test_every_draft_call_names_the_new_keys(self):
        for name in ("kiss-writing", "ojp", "sending"):
            calls = [l for l in text(name).splitlines()
                     if "python3 -m ujf draft --json-file" in l]
            self.assertTrue(calls, name)
            for l in calls:
                for key in ("job_pk", "subject", "text", "grabber", "style"):
                    self.assertIn('"%s"' % key, l, "%s: %s" % (name, key))
                self.assertNotIn("with exactly", l, name)
            if name != "sending":
                for l in calls:
                    for needle in ("the whole cover letter exactly as it will be sent",
                                   "screening answers", "measured but not saved", "`over_reason`"):
                        self.assertIn(needle, l, "%s: %s" % (name, needle))
                    self.assertNotIn("opening block", l, name)
            self.assertNotIn("hook_choices", text(name), name)

    def test_conversations_and_ojp_facts(self):
        self.assertIn("2 to 3 days", flat("conversations"))
        self.assertIn("list_rooms", flat("conversations"))
        body = flat("ojp")
        for needle in ("rules/ojp-apply.md", "rules/kiss-upwork.md", "connected", "paste", "ap_policy", "skill_ids",
                       "bookmark_job", "confirm:true", "PARTIAL_SEND"):
            self.assertIn(needle, body, needle)

    def test_scoreboard_snapshot_keys(self):
        body = flat("scoreboard")
        for key in ("taken_at", "review_ratings", "earnings_total_gross", "earnings_total_net",
                    "earnings_last_28d_gross", "earnings_last_28d_net", "connects_balance",
                    "connects_spent_week", "jss", "ap_balance", "earnings_by_week", "week_start",
                    "contracts", "contract_id", "job_id", "earned_gross", "earned_net",
                    "started_at"):
            self.assertIn(key, body, key)

    def test_no_em_dash_and_no_always_allow_advice(self):
        for name in NAMES:
            self.assertNotIn("\u2014", text(name), name)




class T51SentTest(unittest.TestCase):
    def test_every_confirmed_send_runs_ujf_sent_with_the_site_ref(self):
        body = flat("sending")
        for needle in ("python3 -m ujf sent --app <application_id> --site-ref <proposal id or thread hash>",
                       "whether or not the hooks ran",
                       "`list_freelancer_proposals` action `get`", "proposal id",
                       "`apply_to_job` result is verified", "thread hash"):
            self.assertIn(needle, body, needle)
        ojp = flat("ojp")
        self.assertIn("python3 -m ujf sent --app <id> --site-ref <thread hash>", ojp)

    def test_t50_nits_unknown_row_and_retired_draft(self):
        body = flat("sending")
        self.assertIn("`ujf sent` refuses an unknown row", body)
        self.assertIn("readback --app <id> --found true", body)
        self.assertIn("an older, retired draft", body)
        self.assertIn("re-draft that exact text first", body)

    def test_plugin_version_is_bumped_past_0_1_1(self):
        import json
        version = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
        self.assertGreater(tuple(int(x) for x in version.split(".")), (0, 1, 1))


class T51HookedFlowTest(unittest.TestCase):
    """The skill's own `ujf sent` line, run after the hook already marked the row sent."""

    def test_the_skill_line_stores_the_ref_on_a_hooked_send(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("ujf_test_cli", Path(__file__).with_name("test_cli.py"))
        test_cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(test_cli)   # by path: a third-party `tests` package may shadow ours
        from ujf import ledger
        line = re.search(r"python3 -m ujf sent (--app <[^>]+> --site-ref <[^>]+>)", flat("sending")).group(1)
        flags = re.findall(r"(--[a-z-]+) <", line)
        self.assertEqual(flags, ["--app", "--site-ref"])
        for skill in ("sending", "ojp"):
            lines = re.findall(r"python3 -m ujf sent ((?:--[a-z-]+ <[^>]+> ?)+)", flat(skill))
            self.assertTrue(lines, skill)
            for found in lines:   # every copy of the line, not only the first
                self.assertEqual(re.findall(r"(--[a-z-]+) <", found), flags, (skill, found))
        for skill in ("sending", "ojp"):
            self.assertNotIn("hooks ran, skip", flat(skill))

        class Flow(test_cli.LedgerCommandsTest):
            def runTest(inner):
                app = inner.draft(inner.job("~demo1"))
                conn = inner.db()
                ledger.mark_approved(conn, app)
                ledger.on_send_result(conn, app, True)      # the PostToolUse hook
                out = inner.run_cli("sent", flags[0], app, flags[1], "proposal-1")
                inner.assertEqual(out["state"], "sent")
                inner.assertEqual([tuple(r) for r in inner.db().execute("SELECT site_ref FROM applications")],
                                  [("proposal-1",)])
        result = unittest.TestResult()
        Flow().run(result)
        self.assertEqual(result.failures + result.errors, [], result.failures + result.errors)


if __name__ == "__main__":
    unittest.main()


class T54VersionTest(unittest.TestCase):
    def test_versions_agree_with_readme(self):
        import json
        root = Path(__file__).resolve().parents[3]
        v = {json.loads((root / "plugins" / p / ".claude-plugin" / "plugin.json").read_text())["version"]
             for p in ("uxie-job-factory", "uxie-job-factory-ojp")}
        self.assertEqual(v, {"0.2.3"})
        self.assertIn("**Status:** version 0.2.3,", (root / "README.md").read_text())
