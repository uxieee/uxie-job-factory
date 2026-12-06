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

    def test_check_jobs_orders_by_the_users_filter_lines(self):
        body = flat("check-jobs")
        for needle in ("python3 -m ujf settings get job_filters",
                       "they order the jobs inside each age group",
                       "jobs that pass every line come first, then jobs that miss any, "
                       "newest first in each part",
                       "name the lines it misses", 'shows as "unknown"',
                       "never counted as a miss", "The lines are the user's own",
                       "They only order the results",
                       "never reject a job, never change its call, and never narrow, skip or "
                       "shorten a search",
                       "With no lines saved, nothing changes",
                       "On OnlineJobs the same lines apply where the site shows the value"):
            self.assertIn(needle, body, needle)
        results = body.split("## Results")[1]
        # The age group comes first, then the filter lines.
        self.assertLess(results.index("Posted under an hour"), results.index("job_filters"))
        # Searching is not touched: the lines appear nowhere before the results.
        self.assertNotIn("job_filters", body.split("## Results")[0])

    def test_check_jobs_reads_preferred_qualifications_before_submit_now(self):
        body = flat("check-jobs")
        for needle in ("Read each job's `preferred_qualifications` with `find_jobs` action "
                       "`get` before showing it as `submit_now`",
                       "list each unmet one beside the job", "never an automatic no",
                       "`opens_per_run` cap or `JOB_BROWSE_COOLDOWN`",
                       '"qualifications not read"', "Only the label changes",
                       "the job keeps its call and its normal place in the order",
                       "with the passing jobs if it passes every filter line",
                       "Tell the user to open the job page, or that the next run opens it "
                       "early",
                       "jobs posted under an hour that pass the filter lines, then jobs noted "
                       'as "qualifications not read" that are still under a day old, then the '
                       "rest"):
            self.assertIn(needle, body, needle)
        # A tool limit never turns into a call or a save.
        for line in text("check-jobs").splitlines():
            if "qualifications not read" in line:
                self.assertNotIn("`wait`", line)
                self.assertNotIn("save", line.lower())

    def test_check_jobs_catches_sends_made_outside_the_plugin(self):
        body = text("check-jobs")
        section = body.split("\n## Sends made outside the plugin\n")[1].split("\n## ")[0]
        section = " ".join(section.split())
        for needle in ("by hand on the site, or with another tool", "on every run",
                       "`list_freelancer_proposals` action `list`",
                       "`list_applications` on OnlineJobs in connected mode",
                       '"seen": [{"job_id": "<job id>", "site_ref": "<proposal id>"}]',
                       "thread hash", "python3 -m ujf sent-check --json-file <file>",
                       "It writes nothing", "`tracked`", "`untracked`",
                       "read it on the site, tell the user",
                       "`data.vendorProposals.edges[].node`",
                       "`site_ref` is `node.id`, the proposal id",
                       "`job_id` is `node.marketplaceJobPosting.id`, the numeric job id",
                       "The link is `node.marketplaceJobPosting.url`",
                       "The default list is the submitted proposals",
                       "Follow `pageInfo.hasNextPage`",
                       "`applications[]`", "`job_id` is `jobId`, a number",
                       "`site_ref` is `threadHashId`", "if `complete` is false",
                       "Never put a proposal id or thread hash in `job_id`",
                       "python3 -m ujf outside-sent --json-file <file>", "`sending` skill",
                       "paste mode"):
            self.assertIn(needle, section, needle)
        self.assertLess(section.index("sent-check"), section.index("outside-sent"))
        # It runs after the searches are listed and before the results are shown.
        self.assertLess(body.index("\n## Order\n"), body.index("\n## Sends made outside"))
        self.assertLess(body.index("\n## Sends made outside"), body.index("\n## Results\n"))

    def test_job_setup_asks_for_standing_answers_once(self):
        body = text("job-setup")
        section = body.split("\n## 3. Standing answers\n")[1].split("\n## ")[0]
        section = " ".join(section.split())
        for needle in ("Ask these once", "python3 -m ujf worksheet set --json-file <file>",
                       "one object under the key `standing_answers`",
                       "`main_tool_first_year`", "the first year they used it",
                       "`can_do_without_client_example`", "with no client example yet",
                       "`takes_full_time`", "`records_video_when_asked`", "`rate_negotiable`",
                       "Leave out a key they did not answer",
                       "settles a must-have without asking again",
                       "counts as one the user has", '"I can do" wording is allowed',
                       '"I built this for a client" still needs one'):
            self.assertIn(needle, section, needle)

    def test_job_setup_asks_for_the_users_own_filter_lines(self):
        body = text("job-setup")
        section = body.split("\n## 5. Your own filter lines\n")[1].split("\n## ")[0]
        section = " ".join(section.split())
        for needle in ("the most proposals a job may have", "a budget range",
                       "whether the client must have hired before", "roles to avoid",
                       "anything else", "in the user's words", '"Under 10 proposals"',
                       "python3 -m ujf settings set job_filters --json-file <file>",
                       "Never fill in a line the user did not give", "do not suggest a number",
                       "save an empty list", "They only set the order of results",
                       "never reject a job, never change its call and never narrow a search"):
            self.assertIn(needle, section, needle)
        headings = [l for l in body.splitlines() if l.startswith("## ") and l[3].isdigit()]
        self.assertEqual([h.split(".")[0] for h in headings],
                         ["## %d" % n for n in range(1, 11)])
        self.assertIn("skip steps 6 and 7", body)
        self.assertLess(body.index("## 6. Upwork"), body.index("## 7. Disintermediation policy"))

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
