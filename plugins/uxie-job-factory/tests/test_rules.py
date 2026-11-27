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


if __name__ == "__main__":
    unittest.main()
