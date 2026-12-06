from __future__ import annotations

import re
import unittest
from pathlib import Path

from ujf import cli, settings

PLUGIN = Path(__file__).resolve().parent.parent
COMMANDS = PLUGIN / "commands"
NAMES = ["job-setup", "audit-profile", "fix-profile", "check-jobs", "apply", "check-messages",
         "scoreboard", "job-help"]

SUBCOMMAND = re.compile(r"python3 -m ujf ([a-z][a-z-]*)(?: ([a-z]+))?")
SKILL_REF = re.compile(r"`([a-z-]+)` skill")
FILE_REF = re.compile(r"\b((?:rules|reference)/[A-Za-z0-9_.-]+\.md)\b")
VERBS = {"settings": ("get", "set"), "judge": ("sheet", "record"),
         "migrate": ("plan", "apply"), "scoreboard": ("start", "stop"),
         "worksheet": ("set", "list"), "proof": ("add", "list", "remove"),
         "keywords": ("add", "list"), "qbank": ("add", "list"),
         # logging a change takes no verb
         "profile-change": ("list", "")}


def text(name):
    return (COMMANDS / (name + ".md")).read_text(encoding="utf-8")


def flat(name):
    return " ".join(text(name).split())


class CommandsTest(unittest.TestCase):
    def test_all_eight_commands_exist(self):
        self.assertEqual(sorted(p.stem for p in COMMANDS.glob("*.md")), sorted(NAMES))
        for name in NAMES:
            self.assertTrue(text(name).startswith("---\ndescription: "), name)

    def test_commands_start_with_prune_and_stuck(self):
        for name in NAMES:
            subs = [m[0] for m in SUBCOMMAND.findall(text(name))]
            if name == "job-setup":
                # prune and stuck need the database, which init creates.
                self.assertEqual(subs[0], "init", name)
                subs = subs[1:]
            self.assertEqual(subs[:2], ["prune", "stuck"], name)
            self.assertIn("\n## First\n", text(name), name)

    def test_commands_reference_existing_skills_and_cli(self):
        for name in NAMES:
            body = text(name)
            for sub, verb in SUBCOMMAND.findall(body):
                self.assertIn(sub, cli._REGISTRY, "%s: %s" % (name, sub))
                if sub in VERBS:
                    self.assertIn(verb, VERBS[sub], "%s: %s %r" % (name, sub, verb))
            skills = SKILL_REF.findall(body)
            self.assertTrue(skills, name)
            for skill in skills:
                self.assertTrue((PLUGIN / "skills" / skill / "SKILL.md").is_file(),
                                "%s: %s" % (name, skill))
            for ref in FILE_REF.findall(body):
                self.assertTrue((PLUGIN / ref).is_file(), "%s: %s" % (name, ref))
            for key in re.findall(r"settings (?:get|set) ([a-z_]+)", body):
                self.assertIn(key, settings.DEFAULTS, "%s: %s" % (name, key))

    def test_no_em_dash_in_commands(self):
        for name in NAMES:
            self.assertNotIn("\u2014", text(name), name)

    def test_job_setup_covers_every_step_in_order(self):
        body = flat("job-setup")
        order = ["python3 -m ujf init", "__find_jobs", "python3 -m ujf worksheet set",
                 "goal_basis", "get_profile", "acknowledge_policy", "ojp_mode", "ap_policy",
                 "python3 -m ujf migrate plan"]
        places = [body.index(n) for n in order]
        self.assertEqual(places, sorted(places))
        for needle in ("more than one", "remove", "proof add", "keywords add", "qbank add",
                       "goal_start_date", "goal_target_date", "gross", "net", "voice_rules",
                       "first_name", "no preview", "direct call", "pop-up",
                       "/uxie-job-factory-ojp:ojp-connect", "Contact Info", "counts",
                       "unmappable", "migrate apply --plan-file", "after the user says yes"):
            self.assertIn(needle, body, needle)
        self.assertNotIn("python3 -m ujf await", body)

    def test_check_jobs_order_budget_and_site_words(self):
        body = flat("check-jobs")
        places = [body.index(n) for n in ("find_saved_jobs", "list_freelancer_proposals",
                                          "smart_search")]
        self.assertEqual(places, sorted(places))
        for needle in ("terms_per_run", "opens_per_run", "`upwork`", "`ojp`", "connected",
                       "one batch at the end", "$ARGUMENTS", "send N"):
            self.assertIn(needle, body, needle)

    def test_check_jobs_groups_upwork_results_by_age(self):
        body = flat("check-jobs")
        for needle in ("Posted under an hour", "Good, but over an hour old", "published_date",
                       "newest first", "never changes a job's call", "never best_match",
                       "OnlineJobs results keep their usual order", "age unknown", "2 d"):
            self.assertIn(needle, body, needle)
        self.assertLess(body.index("Posted under an hour"), body.index("Good, but over an hour old"))

    def test_check_jobs_takes_one_reply_for_the_run(self):
        body = flat("check-jobs")
        for needle in ("2 or 3 openings", "One reply covers the whole run", "nothing is sent",
                       "`call` `skip`", "frees its style slot"):
            self.assertIn(needle, body, needle)

    def test_apply_paste_mode_logs_only_after_confirmation(self):
        body = flat("apply")
        self.assertIn("Only after the user says they sent it, run `python3 -m ujf paste-sent "
                      "--app <application_id>`", body)
        for needle in ("$ARGUMENTS", "upwork.com", "onlinejobs.ph", "send N", "pop-up"):
            self.assertIn(needle, body, needle)

    def test_scoreboard_command(self):
        body = flat("scoreboard")
        places = [body.index(n) for n in ("get_freelancer_financials", "list_contracts",
                                          "python3 -m ujf snapshot", "python3 -m ujf summary",
                                          "python3 -m ujf scoreboard start")]
        self.assertEqual(places, sorted(places))
        for needle in ("started_at", "review", "connects_balance", "`stop`", "`export`"):
            self.assertIn(needle, body, needle)

    def test_job_help_lists_every_command_and_the_next_step(self):
        body = flat("job-help")
        for name in NAMES:
            self.assertIn("/" + name, body, name)
        self.assertIn("Run /job-setup first", body)
        self.assertIn("rules/untrusted-input.md", body)

    def test_no_dont_ask_again_advice(self):
        for name in NAMES:
            for line in text(name).splitlines():
                if "don't ask again" in line:
                    self.assertIn("Never", line, name)

    def test_profile_pacing_reads_logged_dates(self):
        skill = (PLUGIN / "skills" / "profile" / "SKILL.md").read_text(encoding="utf-8")
        for name, body in (("fix-profile", text("fix-profile")), ("profile skill", skill)):
            body = " ".join(body.split())
            for needle in ("python3 -m ujf profile-change list --site",
                           "2 to 3 weeks", "1 to 3 a week",
                           "Ask the user only when the list has no date",
                           "profile-change --site <upwork|ojp> --field <field>",
                           "Every profile write"):
                self.assertIn(needle, body, "%s: %s" % (name, needle))
            self.assertNotIn("if you do not know", body, name)
            self.assertNotIn("Ask when each last changed", body, name)

    def test_ojp_skill_uses_paste_sent(self):
        body = (PLUGIN / "skills" / "ojp" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("python3 -m ujf paste-sent --app", body)
        self.assertNotIn("--stage sent", body)


if __name__ == "__main__":
    unittest.main()
