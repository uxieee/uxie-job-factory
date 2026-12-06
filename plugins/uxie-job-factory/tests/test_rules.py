from __future__ import annotations

import re
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
RULES = PLUGIN / "rules"
PLAYBOOK = PLUGIN / "reference" / "PLAYBOOK.md"

BULLET = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\S")
TAG_END = re.compile(r"\[(?:Molongski: [^\]\n]+|ours)\]\s*$")
MOLONGSKI = re.compile(r"\[Molongski: ([^\]\n]+)\]")

EXPECTED = [
    "judging-upwork.md", "scams.md", "kiss-upwork.md", "screening-questions.md",
    "profile-upwork.md", "keyword-research.md", "sending-upwork.md",
    "conversations.md", "ojp-apply.md", "ojp-judging.md", "ojp-profile.md",
    "goal-engine.md", "untrusted-input.md", "README.md",
]


OPEN_ORDER = ('jobs posted under an hour that pass the filter lines, then jobs noted as '
              '"qualifications not read" that are still under a day old, then the rest')


def rule_files():
    return sorted(RULES.glob("*.md"))


class RulesTest(unittest.TestCase):
    def test_all_rule_files_exist(self):
        for name in EXPECTED:
            self.assertTrue((RULES / name).is_file(), name)

    def test_every_rule_bullet_is_tagged(self):
        bad = []
        files = rule_files()
        self.assertTrue(files)
        for f in files:
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if BULLET.match(line) and not TAG_END.search(line):
                    bad.append("%s:%d %s" % (f.name, n, line[:80]))
        self.assertEqual(bad, [])

    def test_every_prose_line_is_tagged(self):
        bad = []
        for f in rule_files():
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                text = line.strip()
                if text and not text.startswith(("#", "|")) and not TAG_END.search(line):
                    bad.append("%s:%d %s" % (f.name, n, text[:80]))
        self.assertEqual(bad, [])

    def test_molongski_ids_exist_in_playbook(self):
        playbook = PLAYBOOK.read_text(encoding="utf-8")
        missing = []
        count = 0
        for f in rule_files():
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                for m in MOLONGSKI.finditer(line):
                    for rid in [x.strip() for x in m.group(1).split(",")]:
                        count += 1
                        if not rid or ("[%s]" % rid) not in playbook:
                            missing.append("%s:%d %s" % (f.name, n, rid))
        self.assertGreater(count, 0)
        self.assertEqual(missing, [])

    def test_kiss_rework_records_exist(self):
        playbook = PLAYBOOK.read_text(encoding="utf-8")
        records = {
            "26UlsLafnwY-R001": ("26UlsLafnwY&t=5717s", "nakakasawa"),
            "26UlsLafnwY-R002": ("26UlsLafnwY&t=4405s", "stronger punch"),
            "26UlsLafnwY-R003": ("26UlsLafnwY&t=4271s", "Daanan natin sa confidence"),
            "26UlsLafnwY-R004": ("26UlsLafnwY&t=4341s", "Wala kang laban doon"),
            "A1ckWuDhbU8-R001": ("A1ckWuDhbU8&t=8433s", "help your customers grow"),
            "KCKbs6w1n-w-R001": ("KCKbs6w1n-w&t=1174s", "hit the ground running"),
            "-pS28XcBSAA-R001": ("-pS28XcBSAA&t=8370s", "something witty"),
            "gWEb3nwoVmY-R001": ("gWEb3nwoVmY&t=5334s", "sa first word or first phrase"),
        }
        for rid, (link, quote) in records.items():
            lines = [l for l in playbook.splitlines() if ("[%s](" % rid) in l]
            self.assertTrue(any(link in l and quote in l for l in lines), rid)
        # The R001 quote sits on the D3b record itself, not only on D2/D3 lines that link it.
        d3b = playbook.split("## D3b. ", 1)[1].split("\n## ", 1)[0]
        for rid, (link, quote) in records.items():
            own = [l for l in d3b.splitlines() if ("[%s](" % rid) in l and link in l]
            self.assertTrue(any(quote in l for l in own), rid + " in D3b")
        # Both corrected places give the real reason.
        reasons = [l for l in playbook.splitlines()
                   if "nakakasawa" in l and "[26UlsLafnwY-R001](" in l]
        self.assertGreaterEqual(len(reasons), 3)
        # The learning-platform case skipped HIRE ME to avoid repeating it, not for weak English.
        self.assertNotIn("P3, the weak-English client, used", playbook)

    def test_kiss_two_styles(self):
        text = (RULES / "kiss-upwork.md").read_text(encoding="utf-8")
        flat = " ".join(text.split())

        def section(title):
            self.assertIn("\n## %s\n" % title, text, title)
            return text.split("\n## %s\n" % title, 1)[1].split("\n## ", 1)[0]

        a = section("Style A: attitude")
        for needle in ("cocky opener", "HIRE ME", "I live in", "savvy here", "Let me help you",
                       "own short phrase in capitals", "*wink* only right after a genuinely witty line"):
            self.assertIn(needle, a, needle)
        b = section("Style B: answer-first")
        for needle in ("answers a question the client asked", "a worry they did not spell out",
                       "a specific number or offer", "the thing they will grade",
                       "No CAPS line and no *wink* in this style"):
            self.assertIn(needle, b, needle)
        reading = section("Reading the post")
        for needle in ("what they see first", "in their own words", "why they care",
                       "crowd", "one true fact", "writes"):
            self.assertIn(needle, reading, needle)
        preview = section("The preview")
        for needle in ("180 characters", "measured by code", "mid-thought", "longer than 180 characters, up to 240",
                       "the full text finishes every sentence",
                       "spaces and line breaks collapsed exactly as the preview cut does"):
            self.assertIn(needle, preview, needle)
        tells = section("AI tells")
        for needle in ("lists of three", "not just X, it's Y", "question-then-quip", "delve",
                       "leverage", "tailored", "I understand your", "I am writing to",
                       "I have experience with", "thanks for posting", "fancy verb",
                       "vague praise", "em dash", "this is not AI"):
            self.assertIn(needle, tells, needle)
        for needle in ("at least one attention grabber", "name the grabber", "no reason, it stays out",
                       "not a closed list", "last 20 openings", "\"So yeah\"", "CAPS",
                       "one bold move", "next in turn", "never chosen by the writer",
                       "2 or 3 openings", "not a menu", "nothing is sent without"):
            self.assertIn(needle, flat, needle)
        for needle in ("An opening with no grabber is never shown",
                       "would still work on another post, or that sounds like what the crowd will send",
                       "A playful or cocky line must still be true",
                       "A number or an offer must be real",
                       "Write every opening for a job in that job's style",
                       "the hook's last line or cliffhanger", "The sign-off is exempt"):
            self.assertIn(needle, flat, needle)
        self.assertIn("in their words", b)
        self.assertNotIn("by default", flat.lower())
        # Each example cites a record that holds it; the "I live in" form is our own.
        for needle, tag in (("I live in", "[ours]"),
                            ("HIRE ME if...", "[Molongski: 26UlsLafnwY-M038]"),
                            ("savvy here", "[Molongski: Y-vcEH_zbS0-M021]"),
                            ('"Let me help you..."',
                             "[Molongski: 26UlsLafnwY-R001, A1ckWuDhbU8-R001]")):
            own = [l for l in a.splitlines() if needle in l]
            self.assertTrue(own and all(l.endswith(tag) for l in own), needle)
        for gone in ("on by default", "four real shapes", "Shape 1", "Pick the shape",
                     "on by-default"):
            self.assertNotIn(gone, flat, gone)
        # No bracket templates: the only square brackets are the trailing source tags.
        for line in text.splitlines():
            self.assertNotIn("[", TAG_END.sub("", line), line)
        # The records read for the rework are cited.
        for rid in ("26UlsLafnwY-R001", "26UlsLafnwY-R002", "-pS28XcBSAA-R001",
                    "gWEb3nwoVmY-R001"):
            self.assertIn(rid, text, rid)

    def test_no_em_dash_in_rules(self):
        paths = rule_files() + [PLUGIN / "reference" / "upwork-send-steps.md"]
        for f in paths:
            if f.exists():
                self.assertNotIn("—", f.read_text(encoding="utf-8"), f.name)

    def test_rules_cover_eval_misses(self):
        judging = (PLUGIN / "rules" / "judging-upwork.md").read_text(encoding="utf-8")
        kiss = (PLUGIN / "rules" / "kiss-upwork.md").read_text(encoding="utf-8")
        for needle in ("two hours a day", "little history is a warning",
                       "Unknown pay does not change", "the call is skip",
                       "interviews alone do not make a skip"):
            self.assertIn(needle, judging)
        for needle in ("one line of fit and the close", "Never claim that tool"):
            self.assertIn(needle, kiss)

    def test_freshness_orders_but_never_rejects(self):
        judging = (PLUGIN / "rules" / "judging-upwork.md").read_text(encoding="utf-8")
        for needle in ("60 minutes", "Posted under an hour", "Good, but over an hour old",
                       "never rejects a job", "higher helper score", "best-match feed never stands in"):
            self.assertIn(needle, judging, needle)

    def _ours(self, name, needles):
        """Each needle sits on a line of this rules file that is tagged ours, never his."""
        lines = (RULES / name).read_text(encoding="utf-8").splitlines()
        for needle in needles:
            own = [l for l in lines if needle in l]
            self.assertTrue(own, "%s: %s" % (name, needle))
            for line in own:
                self.assertTrue(line.endswith("[ours]"), line)
                self.assertNotIn("[Molongski", line)

    def test_filter_lines_order_but_never_reject(self):
        self._ours("judging-upwork.md", (
            "saved as `job_filters`", '"Under 10 proposals"',
            "These lines and their numbers are the user's own, not Molongski's",
            "He gave no thresholds",
            "never fills in a line the user did not give",
            "Filter lines only order the results",
            "They never reject a job, never change its call, and never narrow, skip or "
            "shorten a search",
            "The order is the age group first",
            "jobs that pass every filter line come before jobs that miss any",
            "Then newest first", "Each job shows which lines it misses",
            'is shown as "unknown"', "It is never counted as a miss",
            "With no filter lines saved, nothing changes",
            "The age group, then the user's filter lines, then newest-first set the order"))
        judging = (RULES / "judging-upwork.md").read_text(encoding="utf-8")
        self.assertNotIn("The age group and newest-first set the order", judging)
        # The playbook line the rule leans on is still there.
        self.assertIn("**No thresholds.**", PLAYBOOK.read_text(encoding="utf-8"))
        self._ours("ojp-judging.md", (
            "(`job_filters`) apply here too, where OnlineJobs shows the value",
            'is "unknown" and never a miss',
            "They never reject a job, never change its call and never narrow a search",
            "Jobs with no misses come first"))

    def test_preferred_qualifications_are_read_before_submit_now(self):
        self._ours("judging-upwork.md", (
            "Preferred qualifications are read with `find_jobs` action `get` before a job is "
            "shown as worth sending",
            "Each unmet preferred qualification is listed beside the job",
            "It is still never an automatic no",
            "`opens_per_run` cap or `JOB_BROWSE_COOLDOWN` stopped the read",
            'the job says "qualifications not read"', "Only the label changes",
            "The job keeps the call it earned from what was read, and its normal place in "
            "the order",
            "A tool limit never changes a call and never causes a save on Upwork",
            "A fresh post is not left for later because of one",
            "An unopened job that passes every filter line sits with the passing jobs, with "
            "the label",
            "Tell the user to open the job page, or that the next run opens it early",
            "Within the `opens_per_run` cap the order of opens is: " + OPEN_ORDER,
            "the cap rarely leaves a fresh fit unread", "It never narrows a search",
            "An entry is dropped once the job is read, closed, applied to or judged again, "
            "or after 2 days",
            "the list holds at most `opens_per_run` jobs"))
        # One opening order in the rule, the skill and the command.
        for path in ("skills/job-judging/SKILL.md", "commands/check-jobs.md"):
            body = " ".join((PLUGIN / path).read_text(encoding="utf-8").split())
            self.assertIn(OPEN_ORDER, body, path)
            self.assertNotIn("reads it first", body, path)
            self.assertNotIn("first any job noted", body, path)
        judging = (RULES / "judging-upwork.md").read_text(encoding="utf-8")
        # The older rules stay.
        for needle in ("Red marks on preferred qualifications are not an automatic no",
                       "Unmet preferred qualifications never block on their own",
                       "Do not leave a fresh post for later"):
            self.assertIn(needle, judging, needle)
        # The limit never becomes a call.
        for line in judging.splitlines():
            if "qualifications not read" in line:
                self.assertNotIn("`wait`", line)
        self.assertNotIn("recorded as `wait`", judging)

    def test_the_one_thing_is_the_whole_job_named_up_front(self):
        text = (RULES / "kiss-upwork.md").read_text(encoding="utf-8")
        reading = text.split("\n## Reading the post\n")[1].split("\n## ")[0].splitlines()
        at = next(n for n, l in enumerate(reading) if l.startswith("- The one thing:"))
        line = reading[at + 1]      # right next to "The one thing"
        for needle in ("When a post lists many parts, the one thing is the whole job it names "
                       "up front",
                       "A part that is only mentioned several times is not the pitch",
                       "unless the post is about that part", "[ours]"):
            self.assertIn(needle, line, needle)
        self.assertTrue(line.endswith("[ours]"))
        self.assertNotIn("[Molongski", line)

    def test_a_fit_on_a_standing_answer_says_i_can_everywhere(self):
        self._ours("kiss-upwork.md", (
            'On a fit that rests on a standing answer, the letter says "I can"',
            "never uses wording that implies the work was done for a client",
            'A standing answer that covers the one thing makes it a "have"'))
        kiss = (RULES / "kiss-upwork.md").read_text(encoding="utf-8")
        # The reading no longer says that no fact always means "partly" or skip.
        self.assertNotIn('the truth check decides between an honest "partly" and a skip', kiss)
        self._ours("judging-upwork.md", (
            'On a fit that rests on a standing answer, the letter says "I can"',))
        self._ours("screening-questions.md", (
            "A tool the user's standing answers say they can do is not one they lack",
            'Answer "I can do this"', "never an invented build"))
        self._ours("ojp-apply.md", (
            'A must-have the user\'s standing answers cover is a "have", so the fit is full',
            'The letter then says "I can", never wording that implies it was done for a '
            "client"))

    def test_standing_answers_make_a_must_have_one_the_user_has(self):
        text = (RULES / "judging-upwork.md").read_text(encoding="utf-8")
        truth = text.split("\n## Truth check\n")[1].split("\n## ")[0]
        for needle in ("settled once at setup", "the first year in their main tool",
                       "tools they can do with no client example yet",
                       "whether they take full-time work",
                       "whether they record a video when a post asks for one",
                       "whether their rate is negotiable", "`standing_answers`",
                       "Read the standing answers before asking",
                       "settles a must-have without asking again",
                       'a post\'s requirement for it is marked "have"',
                       "The fit is full and HIRE ME is allowed, with or without a proof point "
                       "for that requirement",
                       'allows "I can do" wording',
                       '"I built this for a client" still needs a proof point',
                       "never tells a specific client story that is not in the proof list",
                       'gets a real one, or an honest "I can do this" answer',
                       "never gets an invented build",
                       "Anything the standing answers do not cover is still asked"):
            self.assertIn(needle, truth, needle)
        kiss = (RULES / "kiss-upwork.md").read_text(encoding="utf-8")
        shared = kiss.split("\n## Rules both styles share\n")[1].split("\n## ")[0]
        for needle in ("The truth check reads the user's standing answers first",
                       'a post\'s requirement for it is marked "have"',
                       "The fit is full and HIRE ME is allowed, with or without a proof point "
                       "for that requirement",
                       'allows "I can do" wording', "The one limit that stays",
                       "never tells a specific client story that is not in the proof list",
                       'a real one or an honest "I can do this" answer',
                       "never an invented build"):
            self.assertIn(needle, shared, needle)
        # It sits right before the partial-fit bullets, so "have" is settled first.
        lines = shared.splitlines()
        partial = next(n for n, l in enumerate(lines) if "only partial" in l)
        self.assertIn("On a fit that rests on a standing answer", lines[partial - 1])
        self.assertIn("The one limit that stays", lines[partial - 2])
        self.assertIn("standing answers first", lines[partial - 3])
        self._ours("kiss-upwork.md", ("standing answer",))
        self._ours("judging-upwork.md", ("standing answer", "tanding answers"))

    def test_a_count_from_one_project_is_not_the_proof(self):
        text = (RULES / "kiss-upwork.md").read_text(encoding="utf-8")
        shared = text.split("\n## Rules both styles share\n")[1].split("\n## ")[0]
        line = [l for l in shared.splitlines() if "count from one project" in l]
        self.assertEqual(len(line), 1)
        for needle in ("workflows, automations, pages, emails", "is not used as the proof",
                       "unless the user says that number shows their scale",
                       "A small count reads as everything they have done",
                       "Lead with how long they have done the work",
                       "or with an outcome number from the record", "[ours]"):
            self.assertIn(needle, line[0], needle)

    def test_outside_sends_have_one_sending_rule(self):
        text = (RULES / "sending-upwork.md").read_text(encoding="utf-8")
        line = [l for l in text.splitlines() if "outside the plugin" in l]
        self.assertEqual(len(line), 1)
        for needle in ("by hand on the site or with another tool", "every `/check-jobs` run",
                       "the site's own list of sent proposals", "recorded as sent with a note",
                       "counts as a real send on the scoreboard", "takes no writing style",
                       "[ours]"):
            self.assertIn(needle, line[0], needle)

    def test_partial_fit_drops_the_claim(self):
        text = (RULES / "kiss-upwork.md").read_text(encoding="utf-8")
        shared = text.split("\n## Rules both styles share\n")[1].split("\n## ")[0]
        line = [l for l in shared.splitlines() if "only partial" in l]
        self.assertEqual(len(line), 1)
        for needle in ("leave out HIRE ME", "any claim that the user is the one they are looking for",
                       "both styles", "both Upwork and OnlineJobs", "partly or no", "[ours]"):
            self.assertIn(needle, line[0], needle)

    def test_kiss_slot_rules(self):
        def read(name):
            text = (RULES / name).read_text(encoding="utf-8")
            for line in text.splitlines():
                self.assertNotIn("[", TAG_END.sub("", line), name + ": " + line)
            for gone in ("shape", "on by default", "So yeah, I'm the one"):
                if gone == "shape":
                    self.assertNotRegex(text, r"(?i)\bshapes?\b", name)
                else:
                    self.assertNotIn(gone, text, name)
            return " ".join(text.split())

        screening = read("screening-questions.md")
        for needle in ("the KISS goes in the first question's box",
                       "kiss-upwork.md", "in the job's style",
                       "preview cut is measured on that first box",
                       "code word goes first and plain, exactly as asked",
                       "Put no slogan between the code word and the answer",
                       "then answer the question asked"):
            self.assertIn(needle, screening, needle)

        ojp = read("ojp-apply.md")
        for needle in ("kiss-upwork.md", "style A or style B", "next in turn for OnlineJobs",
                       "never chosen by the writer", "both styles and the shared rules",
                       "The subject is the hook", "about 60 characters",
                       "opens a question or claim that the first body line answers",
                       "no puns", "fake mid-word cuts",
                       "their format wins", "the hook moves to the first body line",
                       "pays off the subject without repeating it",
                       "code word goes first and plain, exactly as asked",
                       "below the opener", "one per line, in the post's order",
                       "2 or 3 openings", "inbox layout is unverified",
                       "Then the opening in the job's style.",
                       "Add at most the one fact, with one proof pointer",
                       "Step 2, truth check: mark each must-have as have, partly or no",
                       "A failed \"DO NOT APPLY if\" means skip and 0 points",
                       "Never claim what the user's facts cannot back",
                       "Emojis are off by default"):
            self.assertIn(needle, ojp, needle)
        # The subject-as-hook rule is ours: he never wrote for OnlineJobs.
        line = [l for l in (RULES / "ojp-apply.md").read_text(encoding="utf-8").splitlines()
                if "The subject is the hook" in l]
        self.assertTrue(line and all(l.endswith("[ours]") for l in line))

    def test_d12_bolder_round(self):
        def squash(path):
            return " ".join((PLUGIN / path).read_text(encoding="utf-8").split())

        kiss = squash("rules/kiss-upwork.md")
        for needle in (
                "Style A opens with a confident line in CAPITALS",
                "HIRE ME, or a varied cocky line built from what the user truly does",
                "I LIVE IN GOHIGHLEVEL", "THIS IS WHAT I DO",
                "never repeats in a batch or across the last 20",
                "CAPS on that line count as an attention grabber",
                "the client's phrase in capitals is still required",
                "HIRE ME is allowed on any full fit, with no crowd signal needed",
                "Style B stays answer-first but its tone is confident, never meek",
                "is fine every time", "right after the greeting"):
            self.assertIn(needle, kiss, needle)
        self.assertNotIn("HIRE ME suits certain situations and is not a default", kiss)
        self.assertNotIn("only HIRE ME in style A may be in CAPS", kiss)
        for line in (RULES / "kiss-upwork.md").read_text(encoding="utf-8").splitlines():
            if any(k in line for k in ("CAPITALS", "never meek")):
                self.assertTrue(TAG_END.search(line), line)
        self.assertIn("leave out HIRE ME", kiss)
        for name in ("kiss-writing", "ojp"):
            skill = squash("skills/%s/SKILL.md" % name)
            self.assertIn("confident line in CAPITALS", skill, name)
            self.assertIn("leave out HIRE ME", skill, name)
        ojp = squash("rules/ojp-apply.md")
        self.assertIn("confident CAPITALS line", ojp)

    def test_d13_proof_caps_free_hire_me_and_no_promises(self):
        def squash(path):
            return " ".join((PLUGIN / path).read_text(encoding="utf-8").split())

        kiss = squash("rules/kiss-upwork.md")
        for needle in (
                "key words of the proof",                       # 1
                "I built a BOOKING AND REMINDER FLOW",
                "up to 4 words from the user's proof record",
                "for either style, at the start, the middle or the end, or left out",   # 2, 3
                "There is no default place for it",
                "It may sit beside style A's CAPS line",
                "may repeat freely",
                "the no-repeat rule covers the whole line around HIRE ME",
                "A promise of a result",                        # 4
                "no more lost bookings", "an offer or detail the post and the record do not give",
                "one page", "at a front desk", "are misses"):
            self.assertIn(needle, kiss, needle)
        self.assertNotIn("never repeats in a batch. [ours]", kiss)
        self.assertNotIn("No HIRE ME, no CAPS line", kiss)
        for name in ("kiss-writing", "ojp"):
            skill = squash("skills/%s/SKILL.md" % name)
            self.assertIn("key words of the user's proof", skill, name)
            self.assertIn("HIRE ME may go at the start, the middle or the end", skill, name)
            self.assertIn("no promise of a result", skill, name)

    def test_d10_writing_fixes(self):
        def squash(path):
            return " ".join((PLUGIN / path).read_text(encoding="utf-8").split())

        kiss = squash("rules/kiss-upwork.md")
        for needle in (
                "The letter is complete sentences",          # fix 1
                "cut lands mid-thought",
                "An unfinished letter is a miss",
                "on the client's own exact words, up to 4 words",      # fix 2
                "once in the opening",
                "never on words they did not write",
                "Style A is cocky about what the user does have",   # fix 3
                "I live in GoHighLevel",
                "never confess the gap",
                "same kind of follow-up work",
                "name a tool in the bridge only when the proof fact names that tool",
                "never say or imply the user has used the missing tool",
                "Every opening puts capitals (CAPS) on the client's own exact words",
                "never joined to a tool, skill or result it does not name",  # fix 4
                "The truth check names the tool or result each fact backs",
                "No fixed opener",                            # fix 5
                "I'd first check",
                "last 20",
                "full grammar",                               # fix 7
                "never copy their errors"):
            self.assertIn(needle, kiss, needle)
        self.assertNotIn("End the preview on a cliffhanger", kiss)
        self.assertNotIn("on one short client phrase", kiss)
        # Every fix line is tagged like the rest.
        for line in (RULES / "kiss-upwork.md").read_text(encoding="utf-8").splitlines():
            if any(k in line for k in ("never confess", "complete sentences", "full grammar")):
                self.assertTrue(TAG_END.search(line), line)

        ojp = squash("rules/ojp-apply.md")
        for needle in ("opens a question or claim that the first body line answers",   # fix 6
                       "no puns", "fake mid-word cuts"):
            self.assertIn(needle, ojp, needle)
        self.assertNotIn("End the subject on a cliffhanger", ojp)

        for name in ("kiss-writing", "ojp"):
            skill = squash("skills/%s/SKILL.md" % name)
            for needle in ("never confess the gap", "same kind of", "only when the proof fact names that tool",
                           "never say or imply", "leave out HIRE ME"):
                self.assertIn(needle, skill, name + ": " + needle)


if __name__ == "__main__":
    unittest.main()
