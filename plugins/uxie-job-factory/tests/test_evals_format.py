from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
EVALS = REPO / "evals"
PLAYBOOK = REPO / "plugins" / "uxie-job-factory" / "reference" / "PLAYBOOK.md"

CALLS = {"submit_now", "wait", "park", "skip", "use_for_wording", "scam", "not_scam"}
SIGNS = ["off_platform_contact", "too_good_to_be_true", "marketplace_selling",
         "vague_contact_for_more_info", "money_request"]
EXCLUDED = ["X5", "X6", "X7", "X8", "X9", "X10", "S4"]


def load(path):
    return json.loads((EVALS / path).read_text(encoding="utf-8"))


def worked_case(ref):
    match = re.search(r"\b([SWPX]\d+)\b", ref)
    return match.group(1) if match else None


class EvalsFormatTest(unittest.TestCase):
    def test_cases_have_required_keys(self):
        for path in ("judging/cases.json", "judging/scam_cases.json"):
            cases = load(path)
            self.assertTrue(cases, path)
            for case in cases:
                for key in ("id", "facts", "expected_call", "playbook_ref"):
                    self.assertTrue(case.get(key), "%s %s %s" % (path, case.get("id"), key))
                self.assertIn(case["expected_call"], CALLS, case["id"])
                self.assertTrue(set(case.get("also_accept", [])) <= CALLS, case["id"])
        writing = load("writing/cases.json")
        for case in writing:
            for key in ("id", "facts", "reference", "client_phrase", "playbook_ref"):
                self.assertTrue(case.get(key), "%s %s" % (case.get("id"), key))
        self.assertEqual(len(writing), 4)

    def test_ids_are_unique_and_do_not_give_the_answer_away(self):
        ids = [c["id"] for path in ("judging/cases.json", "judging/scam_cases.json",
                                    "writing/cases.json") for c in load(path)]
        self.assertEqual(len(ids), len(set(ids)))
        for case_id in ids:
            self.assertRegex(case_id, r"^[JW]\d\d$")

    def test_excluded_cases_absent(self):
        refs = [worked_case(c["playbook_ref"]) for c in load("judging/cases.json")]
        for name in EXCLUDED:
            self.assertNotIn(name, refs)
        for name in ("S1", "S2", "S3", "W1", "W2", "W3", "P1", "P2", "X1", "X2", "X3", "X4"):
            self.assertIn(name, refs)
        table = PLAYBOOK.read_text(encoding="utf-8")
        for name in refs:
            self.assertIn("\n| %s |" % name, table)

    def test_every_scam_sign_has_a_case(self):
        cases = load("judging/scam_cases.json")
        for sign in SIGNS:
            self.assertEqual([c["expected_call"] for c in cases if c.get("sign") == sign],
                             ["scam"], sign)
        control = [c for c in cases if c.get("sign") == "new_and_unverified_only"]
        self.assertEqual([c["expected_call"] for c in control], ["not_scam"])

    def test_writing_references_are_in_the_playbook(self):
        playbook = " ".join(PLAYBOOK.read_text(encoding="utf-8").replace("> ", " ").split())
        playbook = playbook.replace("\\*", "*")
        for case in load("writing/cases.json"):
            for line in case["reference"].split("\n"):
                if line.strip():
                    self.assertIn(" ".join(line.split()), playbook, case["id"])

    def test_run_instructions_keep_the_answers_hidden(self):
        text = (EVALS / "run_eval.md").read_text(encoding="utf-8")
        for needle in ("expected_call", "reference", "Do not open", "PLAYBOOK"):
            self.assertIn(needle, text)
        for name in ("README.md", "run_eval.md"):
            self.assertNotIn("—", (EVALS / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
