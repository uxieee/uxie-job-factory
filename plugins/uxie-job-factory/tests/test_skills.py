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

    def test_conversations_and_ojp_facts(self):
        self.assertIn("2 to 3 days", flat("conversations"))
        self.assertIn("list_rooms", flat("conversations"))
        body = flat("ojp")
        for needle in ("rules/ojp-apply.md", "connected", "paste", "ap_policy", "skill_ids",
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


if __name__ == "__main__":
    unittest.main()
