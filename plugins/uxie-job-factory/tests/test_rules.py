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
