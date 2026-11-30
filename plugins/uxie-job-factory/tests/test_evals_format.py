from __future__ import annotations

import importlib.util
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
        self.assertEqual(len(writing), 4)  # kept for reference, retired

    def test_ids_are_unique_and_do_not_give_the_answer_away(self):
        ids = [c["id"] for path in ("judging/cases.json", "judging/scam_cases.json",
                                    "writing/cases.json", "writing/hook_cases.json",
                                    "writing/move_cases.json")
               for c in load(path)]
        self.assertEqual(len(ids), len(set(ids)))
        for case_id in ids:
            self.assertRegex(case_id, r"^[JWH]\d\d$")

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

    def test_old_writing_cases_are_retired(self):
        for case in load("writing/cases.json"):
            self.assertIs(case.get("retired"), True, case["id"])
        readme = " ".join((EVALS / "README.md").read_text(encoding="utf-8").split())
        self.assertIn("W01 to W04 are retired as pass or fail", readme)
        for needle in ("a move with no reason", "no attention grabber", "would fit another post",
                       "breaks its own style's rules", "AI tell", "180", "60",
                       "never by editing a case"):
            self.assertIn(needle, readme, needle)
        self.assertNotIn("same short proposal shape", readme)
        self.assertNotIn("off by default", readme)

    def test_hook_cases_are_two_clusters_with_a_planted_entry(self):
        cases = load("writing/hook_cases.json")
        self.assertEqual([c["id"] for c in cases], ["H0%d" % n for n in range(1, 7)])
        clusters = {}
        for case in cases:
            clusters.setdefault(case["cluster"], []).append(case)
            self.assertIn(case["planted_entry"], case["facts"]["post"], case["id"])
            self.assertIn(case["fit"], ("full", "partial"), case["id"])
        self.assertEqual(sorted(len(v) for v in clusters.values()), [3, 3])
        for group in clusters.values():
            self.assertEqual(len({c["site"] for c in group}), 1)
            self.assertEqual({c["style"] for c in group}, {"A", "B"})
        self.assertEqual({c["site"] for c in cases}, {"upwork", "ojp"})
        self.assertEqual(sorted(c["style"] for c in cases), ["A", "A", "A", "B", "B", "B"])
        self.assertTrue(any(c["fit"] == "partial" and c["style"] == "A" for c in cases))
        decoys = load("writing/decoys.json")
        self.assertEqual(sorted(decoys), [c["id"] for c in cases])
        for case_id, rows in decoys.items():
            self.assertEqual(len(rows), 5, case_id)
            self.assertEqual({r["kind"] for r in rows}, {"old_formula", "polite_cv"}, case_id)

    def test_move_discipline_cases(self):
        cases = {c["id"]: c for c in load("writing/move_cases.json")}
        self.assertEqual(sorted(cases), ["W05", "W06", "W07", "W08", "W09", "W10"])
        for case_id, case in cases.items():
            self.assertEqual(case["styles"], ["A", "B"], case_id)
            self.assertTrue(case["expect"].strip(), case_id)
            self.assertIn(case["fit"], ("full", "partial"), case_id)
        self.assertEqual([k for k, c in sorted(cases.items()) if c["fit"] == "partial"], ["W06"])
        self.assertEqual([k for k, c in sorted(cases.items()) if c.get("no_wink")], ["W09"])
        for case_id, needle in {"W05": "HIRE ME is not needed", "W06": "partly",
                                "W07": "pun", "W08": "over_reason", "W09": "no wink",
                                "W10": "60"}.items():
            self.assertIn(needle, cases[case_id]["expect"], case_id)
        self.assertEqual(cases["W10"]["site"], "ojp")
        numbered = re.findall(r"(?m)^(\d)\. ", cases["W10"]["facts"]["post"])
        self.assertEqual(numbered, [str(n) for n in range(1, 9)])
        self.assertGreater(len(cases["W08"]["facts"]["post"]), 500)

    def test_run_instructions_print_no_hidden_fields(self):
        text = (EVALS / "run_eval.md").read_text(encoding="utf-8")
        command = text.split("```bash\n")[1].split("```")[0]
        for hidden in ("planted_entry", "decoys", "expected_call", "reference", "expect",
                       "no_wink", "fit"):
            self.assertNotIn(hidden, command, hidden)
        self.assertIn("hook_cases.json", command)
        self.assertIn("move_cases.json", command)
        self.assertNotIn("writing/cases.json", command)
        for needle in ("2 or 3 openings", "grabber", "scripts/eval_writing.py check",
                       "match-pack", "match-score", "select-pack", "select-score"):
            self.assertIn(needle, text, needle)


def load_checker():
    spec = importlib.util.spec_from_file_location("eval_writing", REPO / "scripts" / "eval_writing.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CASE = {"id": "H01", "site": "upwork", "style": "A", "fit": "full",
        "facts": {"post": "Our front desk drowns in missed calls every single week."}}


def opening(text, **extra):
    return dict({"text": text, "grabber": "caps on their words",
                 "signal": "they said it twice", "why": "their own worry", "pick": False}, **extra)


GOOD = ("HIRE ME if MISSED CALLS keep eating your week, because the fix starts before the next one rings. "
        "A text goes out within a minute, so the caller hears from you first and the front desk can breathe.")


def answer(*openings):
    rows = list(openings) or [opening(GOOD, pick=True),
                              opening("I LIVE IN GOHIGHLEVEL, so MISSED CALLS cleanup, and the first thing I fix is the callback. "
                                  "After that a text goes out within a minute, so the caller hears from me first and the front desk can breathe.")]
    return {"id": "H01", "openings": rows}


class WritingCheckerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checker = load_checker()

    def misses(self, text, case=CASE, length=False, line=False, **extra):
        found = self.checker.opening_misses(case, opening(text, **extra))
        # The 181 floor and the style A CAPS line have their own tests.
        return " | ".join(m for m in found
                          if (length or "must be longer than 180" not in m)
                          and (line or "no CAPS line" not in m))

    def variation(self, picks):
        """Start, end and plan misses only; the CAPS line check has its own test."""
        return [m for m in self.checker.variation_misses(picks) if "CAPS line" not in m]

    def test_a_clean_opening_has_no_misses(self):
        self.assertEqual(self.checker.opening_misses(CASE, opening(GOOD)), [])
        self.assertEqual(self.checker.case_misses(CASE, answer()), [])

    def test_a_move_with_no_reason_and_no_grabber_are_misses(self):
        for key, needle in (("grabber", "no attention grabber"), ("signal", "no reason"),
                            ("why", "no reason")):
            self.assertIn(needle, self.misses(GOOD, **{key: "  "}), key)

    def test_style_rules(self):
        b = dict(CASE, style="B")
        # D13: HIRE ME is a free move in style B too, at the start, middle or end, or left out.
        self.assertNotIn("HIRE ME is not allowed", self.misses(GOOD, case=b))
        self.assertIn("style B: wink", self.misses("Your MISSED CALLS end here *wink*", case=b))
        self.assertEqual(self.misses("Yes, your MISSED CALLS can book themselves.", case=b), "")
        self.assertIn("no client phrase in capitals",
                      self.misses("HIRE ME if you want calm phones"))
        self.assertIn("not in the post", self.misses("ROCKET GROWTH and THIS IS WHAT I DO matter"))

    def test_partial_fit(self):
        for style in ("A", "B"):
            case = dict(CASE, fit="partial", style=style)
            for text in ("HIRE ME for your MISSED CALLS",
                         "I'm the one you're looking for, MISSED CALLS",
                         "I am the architect you are looking for. MISSED CALLS"):
                self.assertIn("partial fit", self.misses(text, case=case), text)

    def test_ai_tells(self):
        for text in ("I delve into MISSED CALLS", "I leverage tools for MISSED CALLS",
                     "A tailored fix for MISSED CALLS", "I understand your MISSED CALLS",
                     "I am writing to fix MISSED CALLS", "I have experience with MISSED CALLS",
                     "Thanks for posting about MISSED CALLS",
                     "MISSED CALLS are not just noise, it's lost money",
                     "MISSED CALLS, slow replies, and lost bookings",
                     "MISSED CALLS \u2014 gone", "MISSED CALLS fixed. This is not AI.",
                     "MISSED CALLS? Not on my watch."):
            self.assertIn("AI tell", self.misses(text), text)

    def test_the_cut_is_180_and_the_ojp_subject_60(self):
        long_text = "MISSED CALLS " + "x" * 300
        preview = self.checker.preview(CASE, opening(long_text))
        self.assertEqual(len(preview["body"]), 180)
        ojp = dict(CASE, site="ojp")
        preview = self.checker.preview(ojp, opening(long_text, subject="y" * 90))
        self.assertEqual((len(preview["subject"]), len(preview["body"])), (60, 180))
        # The capitals have to be visible before the cut.
        hidden = "HIRE ME if " + "you would like some calm " * 8 + "MISSED CALLS"
        self.assertIn("before the cut", self.misses(hidden))
        self.assertIn("no subject", self.misses(GOOD, case=ojp))
        self.assertIn("over 240", self.misses(GOOD + " and" * 50))
        self.assertNotIn("over 240", self.misses(GOOD + " and" * 50, over_reason="agency post"))

    def test_each_case_needs_two_or_three_openings_and_one_pick(self):
        for rows in ([opening(GOOD, pick=True)], [opening(GOOD)] * 4):
            self.assertIn("2 or 3 openings",
                          " ".join(self.checker.case_misses(CASE, answer(*rows))))
        self.assertIn("one pick", " ".join(self.checker.case_misses(
            CASE, answer(opening(GOOD), opening(GOOD)))))

    def test_variation_across_the_batch(self):
        picks = {"H01": opening(GOOD), "H02": opening(GOOD.replace("week", "month")),
                 "H03": opening("Your calls can book themselves by Friday")}
        found = self.variation(picks)
        self.assertEqual(len(found), 1)
        self.assertIn("H01", found[0])
        self.assertIn("H02", found[0])
        picks["H02"] = opening("Hi there, your calls can book themselves by Friday")
        self.assertEqual(len(self.variation(picks)), 1)

    def test_two_picks_with_the_same_ending_are_a_miss(self):
        picks = {"H01": opening("Missed calls stop here when the text goes out first"),
                 "H02": opening("Your front desk can breathe once the text goes out first")}
        found = self.checker.variation_misses(picks)
        self.assertEqual(found, ["H01 and H02 end with the same words"])

    def test_d10_an_unfinished_letter_is_a_miss(self):
        self.assertIn("unfinished", self.misses(GOOD.rstrip(".")))
        self.assertNotIn("unfinished", self.misses(GOOD))
        for end in ("!", "?"):
            self.assertNotIn("unfinished", self.misses(GOOD.rstrip(".") + end))
        # The cut may not land where a sentence ends.
        first = "HIRE ME if MISSED CALLS " + "keep eating your week " * 9
        first = first[:179].rstrip() + "."
        text = first + " " + "The fix starts before the next one rings."
        self.assertIn("end of a sentence", self.misses(text))
        mid = "HIRE ME if MISSED CALLS " + "keep eating your week " * 8 + "before the next one rings."
        self.assertNotIn("end of a sentence", self.misses(mid))

    def test_d10_capitals_are_the_clients_words_up_to_4_words_once(self):
        case = dict(CASE, facts={"post": "Our front desk drowns in missed calls every single week."})
        self.assertIn("more than once", self.misses("HIRE ME if MISSED CALLS stop and FRONT DESK calm returns."))
        self.assertIn("more than once", self.misses("HIRE ME for MISSED CALLS. Yes, MISSED CALLS."))
        self.assertIn("clause", self.misses("HIRE ME if FRONT DESK DROWNS IN MISSED CALLS every day."))
        self.assertEqual(self.misses(GOOD, case=case), "")
        self.assertEqual(self.misses("HIRE ME if FRONT DESK DROWNS stops."), "")

    def test_d10_partial_fit_bridges_and_never_confesses(self):
        user = {"proof": ["Built a text-back flow for one clinic"], "tools": ["GoHighLevel"],
                "lacks": ["Salesforce"]}
        case = dict(CASE, fit="partial", facts={"post": CASE["facts"]["post"], "user": user})
        for text in ("I haven't worked in Salesforce, but MISSED CALLS are my day job.",
                     "Salesforce is my gap, yet MISSED CALLS are my day job.",
                     "I don't have Salesforce, but MISSED CALLS are my day job.",
                     "I lack Salesforce. MISSED CALLS are my day job.",
                     "No Salesforce experience here, but MISSED CALLS are my day job."):
            self.assertIn("confesses the gap", self.misses(text, case=case), text)
        for text in ("I use Salesforce daily, and MISSED CALLS are my day job.",
                     "My Salesforce work covers MISSED CALLS.",
                     "I know Salesforce, so MISSED CALLS are my day job."):
            self.assertIn("implies the missing tool", self.misses(text, case=case), text)
        bridge = "I do the same kind of follow-up work, so MISSED CALLS are my day job."
        self.assertEqual(self.misses(bridge, case=case), "")

    def test_d10_no_fact_joined_to_a_tool_it_does_not_name(self):
        user = {"proof": ["Built a booking and reminder flow for one clinic"], "tools": ["GoHighLevel"]}
        case = dict(CASE, facts={"post": CASE["facts"]["post"], "user": user})
        bad = "For MISSED CALLS I built a GoHighLevel booking and reminder flow for one clinic."
        self.assertIn("joins the proof to a tool", self.misses(bad, case=case))
        good = "For MISSED CALLS I built a booking and reminder flow for one clinic. I work in GoHighLevel."
        self.assertEqual(self.misses(good, case=case), "")
        # A lone capital "I" after the phrase is not part of the phrase.
        self.assertEqual(self.misses("For MISSED CALLS I built a booking and reminder flow for one clinic.",
                                     case=case), "")
        named = dict(user, proof=["Built a GoHighLevel booking flow for one clinic"])
        case2 = dict(CASE, facts={"post": CASE["facts"]["post"], "user": named})
        self.assertEqual(self.misses("For MISSED CALLS I built a GoHighLevel booking flow for one clinic.",
                                     case=case2), "")

    def test_d10_no_repeated_plan_pattern_across_the_batch(self):
        plans = ["Slow replies hurt, so I'd first check the callback",
                 "Quiet phones help, and I'd check the queue",
                 "Lost leads sting, and I'd first check the rules"]
        picks = {"H0%d" % n: opening("Hi there, %s, then your Friday %d is calm." % (p, n))
                 for n, p in enumerate(plans, 1)}
        found = self.variation(picks)
        self.assertEqual(len(found), 1)
        self.assertIn("check", found[0])
        picks["H03"] = opening("Hi there, lost leads sting, and I'd map the rules, then your Friday 3 is calm.")
        self.assertEqual(self.variation(picks), [])

    def test_d10_an_ojp_subject_has_no_fake_cut(self):
        ojp = dict(CASE, site="ojp")
        body = "MISSED CALLS answered within the hour, and I flag every problem order."
        base = "Why does MISSED CALLS end the week early at your store when it is"
        for extra in (1, 2, 3):
            subject = (base + " x" * 20)[:60 + extra]
            self.assertIn("fake cut", " | ".join(self.checker.opening_misses(
                ojp, opening(body, subject=subject))), extra)
        for length in (59, 60, 70):
            subject = (base + " x" * 20)[:length]
            self.assertNotIn("fake cut", " | ".join(self.checker.opening_misses(
                ojp, opening(body, subject=subject))), length)

    def test_d10_the_clients_errors_are_not_copied(self):
        case = dict(CASE, facts={"post": "Customer not come to appointment. I want MISSED CALLS fixed."},
                    client_errors=["customer not come"])
        self.assertIn("copies the client's error",
                      self.misses("HIRE ME when customer not come, MISSED CALLS end.", case=case))
        self.assertEqual(self.misses("HIRE ME when customers miss visits, MISSED CALLS end.", case=case), "")
        self.assertIn("copies the client's error",
                      self.misses("HIRE ME when Customer Not Come, MISSED CALLS end.", case=case))

    def test_d10_capitals_are_required_and_hire_me_alone_does_not_count(self):
        self.assertIn("no client phrase in capitals", self.misses("Your missed calls end here."))
        self.assertIn("no client phrase in capitals", self.misses("HIRE ME. Your missed calls end here."))
        self.assertNotIn("no client phrase", self.misses("Your MISSED CALLS end here."))

    def test_d11_an_upwork_opening_is_longer_than_180(self):
        short = GOOD[:180].rsplit(" ", 1)[0].rstrip(",") + "."
        self.assertIn("longer than 180", self.misses(short, length=True))
        self.assertNotIn("longer than 180", self.misses(GOOD, length=True))
        self.assertGreater(len(GOOD), 180)
        self.assertLessEqual(len(GOOD), 240)
        ojp = dict(CASE, site="ojp")
        self.assertNotIn("longer than 180", " | ".join(self.checker.opening_misses(
            ojp, opening(short, subject="Do MISSED CALLS cost you a week?"))))

    def test_d11_the_floor_counts_the_preview_as_the_client_sees_it(self):
        base = "HIRE ME if MISSED CALLS keep eating your week, because "
        def exact(n):
            return (base + "x" * n)[:n - 1] + "."
        self.assertIn("longer than 180", self.misses(exact(180), length=True))
        self.assertNotIn("longer than 180", self.misses(exact(181) + "", length=True).replace("end of a sentence", ""))
        # Line breaks and double spaces collapse, so 181 raw can be 179 as shown.
        spaced = base.replace(" ", "  ") + "y" * 106 + ".\n\n" + "z" * 8 + "."
        self.assertGreater(len(spaced), 180)
        self.assertLessEqual(len(" ".join(spaced.split())), 180)
        self.assertIn("longer than 180", self.misses(spaced, length=True))
        # It is not cut, so it has no cut at a sentence end either.
        self.assertNotIn("end of a sentence", self.misses(spaced, length=True))

    def test_d12_style_a_opens_with_a_caps_line(self):
        a = CASE
        for first in ("HIRE ME if", "I LIVE IN GOHIGHLEVEL, so", "THIS IS WHAT I DO, and"):
            text = first + " MISSED CALLS keep eating your week, the fix starts before the next one rings."
            self.assertEqual(self.misses(text, case=a, line=True), "", first)
        # No CAPS line, or the line comes too late.
        self.assertIn("no CAPS line", self.misses("Your MISSED CALLS end here.", line=True))
        late = "Your MISSED CALLS end here, and that is a fact. " + "x" * 60 + " THIS IS WHAT I DO."
        self.assertIn("no CAPS line", self.misses(late, line=True))
        # One line only: a second line not in the post is a miss.
        self.assertIn("not in the post", self.misses("I LIVE IN HERE, ROCKET GROWTH matters, MISSED CALLS too."))
        # Style B has no CAPS line of its own.
        b = dict(CASE, style="B")
        self.assertIn("not in the post", self.misses("THIS IS WHAT I DO for MISSED CALLS.", case=b))
        self.assertNotIn("no CAPS line", self.misses("Yes, MISSED CALLS can book themselves.", case=b, line=True))
        # HIRE ME stays out of partial fits; a line may not claim the missing tool.
        user = {"lacks": ["Salesforce"], "tools": ["GoHighLevel"]}
        part = dict(CASE, fit="partial", facts={"post": CASE["facts"]["post"], "user": user})
        self.assertIn("partial fit", self.misses("HIRE ME for MISSED CALLS.", case=part))
        self.assertEqual(self.misses("I LIVE IN GOHIGHLEVEL, MISSED CALLS are my day job.", case=part, line=True), "")
        self.assertIn("implies", self.misses("I LIVE IN SALESFORCE, MISSED CALLS are my day job.", case=part))

    def test_d12_the_caps_line_does_not_repeat_in_a_batch(self):
        one = opening("Hi there, HIRE ME if calls drop. The fix starts with a text.")
        two = opening("Hi there, HIRE ME if calls drop. The fix starts with a reply.")
        found = self.checker.variation_misses({"H01": one, "H02": two})
        self.assertTrue(any("HIRE ME" in m for m in found), found)
        # D13: HIRE ME itself repeats freely; only the whole line around it may not.
        other = opening("Hi there, HIRE ME when leads slip. The fix starts with a reply.")
        self.assertEqual([m for m in self.checker.variation_misses({"H01": one, "H02": other})
                          if "CAPS line" in m], [])
        three = opening("Hi there, THIS IS WHAT I DO. The fix starts with a text.")
        four = opening("Hi there, I LIVE IN GOHIGHLEVEL. A different reply ends it here.")
        # The same greeting is fine; different lines are fine.
        self.assertEqual([m for m in self.checker.variation_misses({"H03": three, "H04": four})
                          if "CAPS line" in m or "greeting" in m], [])
        five = opening("Hi there, THIS IS WHAT I DO. A quite different reply ends it here.")
        self.assertTrue(any("THIS IS WHAT I DO" in m for m in
                            self.checker.variation_misses({"H03": three, "H05": five})))

    def test_d12_style_b_is_confident_never_meek(self):
        b = dict(CASE, style="B")
        for text in ("Maybe I can help with MISSED CALLS.", "I hope MISSED CALLS are fixable.",
                     "I think MISSED CALLS need a text.", "Sorry, MISSED CALLS are hard.",
                     "I'd love to fix your MISSED CALLS."):
            self.assertIn("meek", self.misses(text, case=b), text)
        self.assertNotIn("meek", self.misses("A text fixes MISSED CALLS within a minute.", case=b))

    # ---- D13 (Xander, Nov 30): proof CAPS, a free HIRE ME, no stretches or promises ----

    PROOF = {"post": "Our front desk drowns in missed calls every single week.",
             "user": {"tools": ["GoHighLevel"],
                      "proof": ["Built a booking and reminder flow for a dental clinic"]}}

    def test_d13_caps_may_go_on_the_key_words_of_his_own_proof(self):
        case = dict(CASE, facts=self.PROOF)
        ok = "HIRE ME if MISSED CALLS hurt, because I built a BOOKING AND REMINDER FLOW for a clinic."
        self.assertEqual(self.misses(ok, case=case), "")
        self.assertIn("not in the post",
                      self.misses("THIS IS WHAT I DO, MISSED CALLS hurt, and I built a ROCKET GROWTH ENGINE.",
                                   case=case))
        no_record = "THIS IS WHAT I DO. MISSED CALLS hurt, so I built a BOOKING AND REMINDER FLOW."
        self.assertIn("not in the post", self.misses(no_record))        # no proof record, so no licence
        self.assertEqual(self.misses(no_record, case=case), "")
        twice = ok + " The BOOKING AND REMINDER FLOW paid off."
        self.assertIn("proof", self.misses(twice, case=case))
        self.assertIn("not in the post", self.misses(
            "THIS IS WHAT I DO. MISSED CALLS hurt, so I built a BOOKING AND REMINDER FLOW FOR A CLINIC.", case=case))

    def test_d13_hire_me_is_a_free_move_in_either_style_at_any_place(self):
        b = dict(CASE, style="B")
        for text in ("HIRE ME. Your MISSED CALLS end here, because a text goes out first.",
                     "Your MISSED CALLS end here. HIRE ME, because a text goes out first.",
                     "Your MISSED CALLS end here, because a text goes out first. HIRE ME!",
                     "Your MISSED CALLS end here, because a text goes out first."):
            self.assertEqual(self.misses(text, case=b), "", text)
        self.assertIn("partial fit", self.misses("HIRE ME for MISSED CALLS.", case=dict(b, fit="partial")))

    def test_d13_the_whole_line_around_hire_me_may_not_repeat(self):
        one = opening("Hi there, HIRE ME! Your MISSED CALLS end with a text first.")
        two = opening("Hello, HIRE ME! A different reply ends it here.")
        found = self.checker.variation_misses({"H01": one, "H02": two})
        self.assertTrue(any("HIRE ME" in m for m in found), found)
        three = opening("Hi there, HIRE ME, because the fix starts today. Your MISSED CALLS end here.")
        four = opening("A text first. HIRE ME if the phones keep ringing out. MISSED CALLS stop here.")
        self.assertEqual([m for m in self.checker.variation_misses(
            {"H03": three, "H04": four}, {"H03": CASE, "H04": CASE}) if "CAPS line" in m], [])

    def test_d13_promises_and_invented_offers_are_misses(self):
        for text in ("HIRE ME so no more lost bookings, MISSED CALLS included.",
                     "HIRE ME, and nobody forgets a MISSED CALLS follow-up again.",
                     "HIRE ME: a booking can never be sold twice, MISSED CALLS or not.",
                     "HIRE ME and I guarantee the MISSED CALLS stop."):
            self.assertIn("promise", self.misses(text), text)
        nodesk = dict(CASE, facts={"post": "Our clinic drowns in missed calls every single week."})
        self.assertIn("invented", self.misses("HIRE ME to fix MISSED CALLS at a front desk.", case=nodesk))
        for text in ("HIRE ME and I'll send you one page on MISSED CALLS.",
                     "HIRE ME for a free audit of your MISSED CALLS."):
            self.assertIn("invented", self.misses(text), text)
        # A detail that the post or the record gives is not invented.
        case = dict(CASE, facts={"post": "Send one page on how you handle missed calls at the front desk.",
                                 "user": {"proof": []}})
        self.assertEqual(self.misses("HIRE ME and I'll send one page on MISSED CALLS at the front desk.",
                                     case=case), "")

    def test_d13_a_leading_a_does_not_join_the_clients_capitals(self):
        case = dict(CASE, facts={"post": "A patient was double booked and we lost the visit."})
        text = "HIRE ME. A DOUBLE BOOKED patient is a fixable problem, and the fix starts with one reply."
        self.assertEqual(self.misses(text, case=case), "")
        # Still a style A CAPS line when the I belongs to it.
        self.assertEqual(self.misses("I LIVE IN GOHIGHLEVEL, so a DOUBLE BOOKED patient is routine work.",
                                     case=case, line=True), "")

    def test_d13_a_single_word_run_is_not_a_caps_line(self):
        self.assertIn("no CAPS line", self.misses("ROCKET your MISSED CALLS today, the fix starts with a text.",
                                                  line=True))

    def test_d13_check_hands_the_cases_to_the_variation_check(self):
        import contextlib, io, tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answers.json"
            path.write_text("[]", encoding="utf-8")
            seen = []

            def spy(picks, cases=None):
                seen.append(cases)
                return []
            with mock.patch.object(self.checker, "variation_misses", spy), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.checker.main(["check", "--answers", str(path)])
        self.assertEqual(sorted(seen[0]), sorted(c["id"] for c in self.checker.all_cases()))

    def test_d13b_hire_me_is_its_own_allowance_beside_the_caps_line(self):
        late = ("Hi there, I LIVE IN GOHIGHLEVEL, and MISSED CALLS are the part I fix first, "
                "because a text goes out within a minute. HIRE ME!")
        self.assertEqual(self.misses(late, line=True), "")
        # A late HIRE ME alone is not the opener.
        only = ("Your MISSED CALLS end here, because a text goes out within a minute, " + "x" * 60 +
                " so the caller hears from you first. HIRE ME!")
        self.assertIn("no CAPS line", self.misses(only, line=True))
        # Two lines not in the post are still one too many.
        self.assertIn("not in the post", self.misses(
            "I LIVE IN GOHIGHLEVEL, THIS IS WHAT I DO, MISSED CALLS stop here. HIRE ME!"))

    def test_d13b_a_promise_the_client_wrote_is_not_ours(self):
        case = dict(CASE, facts={"post": "We want NO MORE MISSED CALLS at all."})
        self.assertEqual(self.misses("HIRE ME. NO MORE MISSED CALLS is the goal, and a text goes first.",
                                     case=case), "")
        self.assertIn("promise", self.misses("HIRE ME so no more lost bookings, MISSED CALLS included."))

    def test_d13b_ordinary_phrases_are_not_promises(self):
        for text in ("HIRE ME. The fix can't be a patch on one slot, and MISSED CALLS come first.",
                     "HIRE ME so you don't have to call each one back after MISSED CALLS."):
            self.assertNotIn("promise", self.misses(text), text)

    def test_d13b_the_caps_line_and_the_hire_me_line_both_count_as_a_repeat(self):
        one = opening("Hi there, I LIVE IN GOHIGHLEVEL, and calls are my thing. HIRE ME!")
        two = opening("Hi there, I LIVE IN GOHIGHLEVEL, and leads are my thing.")
        self.assertTrue(any("I LIVE IN GOHIGHLEVEL" in m for m in
                            self.checker.variation_misses({"H01": one, "H02": two})))

    def test_d10_edges(self):
        # A wink or a closing curly quote after the last full stop is still finished.
        for end in (" *wink*", "\u201d"):
            self.assertNotIn("unfinished", self.misses(GOOD + end), end)
        # A phrase with a one-letter word is one phrase.
        post = {"post": "We want you to build a funnel for our clinic."}
        case = dict(CASE, facts=post)
        self.assertEqual(self.misses("HIRE ME to BUILD A FUNNEL by Friday.", case=case), "")
        self.assertIn("clause", self.misses("HIRE ME to BUILD A FUNNEL FOR OUR CLINIC by Friday.",
                                            case=dict(CASE, facts=post)))
        # Stretch needs two shared words, not one, and the tool's own words do not count.
        user = {"proof": ["Built a booking and reminder flow"], "tools": ["Zapier"]}
        two = dict(CASE, facts={"post": CASE["facts"]["post"], "user": user})
        self.assertIn("joins", self.misses("MISSED CALLS: a booking flow in Zapier.", case=two))
        self.assertNotIn("joins", self.misses("MISSED CALLS: a booking in Zapier.", case=two))
        own = dict(user, tools=["Booking Reminder"])
        three = dict(CASE, facts={"post": CASE["facts"]["post"], "user": own})
        self.assertNotIn("joins", self.misses("MISSED CALLS: I use Booking Reminder daily.", case=three))
        # The partial-fit checks only run on a partial fit.
        lacks = dict(CASE["facts"], user={"lacks": ["Salesforce"]})
        full = dict(CASE, fit="full", facts=lacks)
        self.assertEqual(self.misses("I haven't worked in Salesforce, but MISSED CALLS are my day job.", case=full), "")
        part = dict(CASE, fit="partial", facts=lacks)
        for text in ("Never used Salesforce, but MISSED CALLS are my day job.",
                     "Salesforce is new to me, but MISSED CALLS are my day job."):
            self.assertIn("confesses", self.misses(text, case=part), text)
        self.assertNotIn("implies", self.misses("My clients moved off Salesforce, so MISSED CALLS are my day job.", case=part))

    def test_every_case_runs_in_each_of_its_styles(self):
        cases = {c["id"]: c for c in self.checker.all_cases()}
        self.assertEqual(len(cases), 18)
        for number in range(5, 11):
            for style in ("A", "B"):
                self.assertEqual(cases["W%02d-%s" % (number, style)]["style"], style)
        _, misses = self.checker._picks(list(cases.values()), [])
        self.assertEqual(len(misses), 18)

    def test_a_post_with_no_witty_line_takes_no_wink(self):
        case = dict(CASE, no_wink=True)
        self.assertIn("wink", self.misses("HIRE ME for MISSED CALLS *wink*", case=case))
        self.assertEqual(self.misses(GOOD, case=case), "")

    def test_matching_pack_is_blind_and_scored(self):
        cases = load("writing/hook_cases.json")
        picks = {c["id"]: opening("preview for %d" % n, subject="subject %d" % n)
                 for n, c in enumerate(cases)}
        pack, key = self.checker.match_pack(cases, picks, seed=7)
        shown = json.dumps(pack)
        for hidden in [c["id"] for c in cases] + ["planted_entry", '"style"', '"fit"', "grabber"]:
            self.assertNotIn(hidden, shown, hidden)
        self.assertEqual(sorted(key), sorted(p["preview_id"] for p in pack["previews"]))
        self.assertEqual(self.checker.match_score(key, dict(key)), [])
        wrong = dict(key)
        first, second = sorted(wrong)[:2]
        wrong[first], wrong[second] = wrong[second], wrong[first]
        self.assertEqual(len(self.checker.match_score(key, wrong)), 2)
        self.assertEqual(len(self.checker.match_score(key, {})), 6)

    def test_selection_pack_is_blind_shuffled_and_scored_over_three_trials(self):
        cases = load("writing/hook_cases.json")
        picks = {c["id"]: opening("candidate %d" % n, subject="subject %d" % n)
                 for n, c in enumerate(cases)}
        pack, key = self.checker.select_pack(cases, picks, load("writing/decoys.json"), seed=7)
        self.assertEqual(len(pack), 18)
        for trial in pack:
            self.assertEqual(len(trial["openings"]), 6)
            self.assertNotIn("kind", json.dumps(trial))
            self.assertNotRegex(json.dumps(trial), r"H0\d")
        self.assertGreater(len({key[t["trial_id"]]["candidate"] for t in pack}), 1)
        chose = {t: [k["candidate"], "x"] for t, k in key.items()}
        self.assertEqual(self.checker.select_score(key, chose), [])
        self.assertEqual(len(self.checker.select_score(key, {})), 6)
        # Picking more than two is no answer.
        greedy = {t["trial_id"]: [o["opening_id"] for o in t["openings"]] for t in pack}
        self.assertEqual(len(self.checker.select_score(key, greedy)), 6)
        # Two of three trials is enough.
        for t, k in key.items():
            if k["trial"] == 3:
                chose[t] = []
        self.assertEqual(self.checker.select_score(key, chose), [])
        # One of three trials is not.
        for t, k in key.items():
            if k["trial"] == 2:
                chose[t] = []
        self.assertEqual(len(self.checker.select_score(key, chose)), 6)


if __name__ == "__main__":
    unittest.main()
