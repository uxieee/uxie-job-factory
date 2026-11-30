#!/usr/bin/env python3
"""Code checks for the writing evals, and the blind packs a judge agent reads.

No network and no database. Run from the repo root:

  python3 scripts/eval_writing.py check --answers <answers.json>
  python3 scripts/eval_writing.py match-pack --answers <answers.json> --out <scratch dir>
  python3 scripts/eval_writing.py match-score --key <match-key.json> --answers <judge.json>
  python3 scripts/eval_writing.py select-pack --answers <answers.json> --out <scratch dir>
  python3 scripts/eval_writing.py select-score --key <select-key.json> --answers <judge.json>

A pack never holds the answers; the key file does, so give a judge the pack only.
These checks find what code can see. A judge still has to rule on whether a grabber
works, whether its reason is real, vague praise and the cliffhanger.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "plugins" / "uxie-job-factory"))

from ujf import cli, ledger  # noqa: E402  the cut and the repeat rule match the product's

WRITING = REPO / "evals" / "writing"

_HOOK_CHARS = 240
_CLAUSE_WORDS = 4   # more capitalised words in a row than this is a clause
_END_WORDS = 4      # this many identical last words is the same ending
_TRIALS = 3
_TRIALS_NEEDED = 2  # [ours] the candidate has to be chosen in 2 of 3 trials
_CHOICES = 2        # the judge opens two of the six

_STOCK = ("delve", "leverag", "tailored", "i understand your", "i am writing to",
          "i'm writing to", "i have experience with", "thanks for posting",
          "thank you for posting")
_TELLS = (
    ("em dash", "\u2014"),
    ('"not just X, it\'s Y"', r"\bnot (?:just|only)\b[^.!?]{1,80}?[,;] ?(?:it'?s|it is|but)\b"),
    ("a list of three", r"\w+, (?:[\w'-]+ ){0,2}[\w'-]+,? (?:and|or) \w+"),
    ("a question-then-quip", r"\?\s+not\b[^.?!]{0,40}[.!]"),
    ("a not-AI disclaimer", r"\bnot (?:written (?:by|with) )?ai\b"),
)
_HIRE_ME = r"\bhire me\b"
_THE_ONE = r"\b(?:i'm|i am) the [\w' -]{0,30}?(?:you're|you are) looking for"
_CONFESS = (r"\bi (?:haven't|have not|don't|do not|didn't|did not|lack|never)\b[^.]{0,40}?%s",
            r"%s[^.]{0,20}\b(?:my gap|a gap|isn't mine|is not mine)",
            r"\bno %s\b", r"\bmy gap\b", r"\bnever used\b[^.]{0,20}?%s", r"%s is new to me")
_CLAIMS_USE = (r"\b(?:i (?:use|used|know|work in|live in|have used)|experience (?:in|with)|years of)\b"
               r"[^.]{0,25}?%s|\bmy %s")
_PLAN = re.compile(r"\bi(?:'d| would)\s+(?:first\s+)?([a-z]+)")
_PLAN_LIMIT = 3     # [ours] the same "I'd <verb>" in this many picks is a repeated pattern
_SKIP_WORDS = {"with", "that", "from", "this", "have", "their", "built", "year", "years", "for"}
_CAPS_WORD = r"(?:[A-Z][A-Z'-]*[A-Z]|[AI](?=\s+[A-Z]{2}))"  # a lone A or I joins only a capitals run
_CAPS_RUN = re.compile(r"(?<![\w'])%s(?: +%s)*(?![\w'])" % (_CAPS_WORD, _CAPS_WORD))
_LINE_WITHIN = 100  # [ours] the style A CAPS line sits in the first line of the opening
_MEEK = r"\b(?:maybe|perhaps|hopefully|i hope|i think|i guess|sorry|i'd love to|i would love to|if you don't mind)\b"


def _filled(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _plain(text: str) -> str:
    return " ".join(text.replace("’", "'").split())


def preview(case: dict, opening: dict) -> dict:
    """What the client sees before the click, cut by the product's own rule."""
    out = {"body": cli._cut(opening.get("text", ""), cli._PREVIEW_CHARS)["preview"]}
    if case["site"] == "ojp":
        out["subject"] = cli._cut(opening.get("subject") or "", cli._SUBJECT_CHARS)["preview"]
    return out


_PROOF_FILLER = {"a", "an", "and", "the", "of", "for", "to", "i", "my", "in", "on", "with"}
_PROMISES = (r"\bno more\b", r"\bnobody (?:forgets|misses|loses)\b", r"\bno ?one (?:forgets|misses|loses)\b",
             r"\bnever (?:miss|lose|forget|double)", r"\b(?:can ?not|can't|won't) (?:be (?:sold|booked|missed|lost|double)|happen|slip)",
             r"\bguarantee", r"\bso (?:nobody|no one|nothing|you never)\b",
             r"\bnever (?:be )?(?:sold|booked|missed|lost)\b")
_INVENTED = (r"\bone[- ]page\b", r"\bfront desk\b", r"\bfree (?:audit|mockup|trial|call|sample|review|plan)\b",
             r"\bin \d+ (?:hours|days|minutes|weeks)\b", r"\b(?:first|one) (?:week|month) free\b")


def _proof_words(case: dict) -> set:
    proof = " ".join((case["facts"].get("user") or {}).get("proof") or [])
    return set(re.findall(r"[a-z']+", proof.casefold()))


def _is_proof_run(case: dict, run: str) -> bool:
    words = [w.casefold() for w in run.split()]
    keys = [w for w in words if w not in _PROOF_FILLER]
    return 1 < len(words) <= _CLAUSE_WORDS and bool(keys) and all(w in _proof_words(case) for w in keys)


def _caps_parts(case: dict, whole: str):
    """The client's capitals runs, the proof runs, and the other runs (CAPS line candidates)."""
    post = _plain(case["facts"]["post"]).casefold()
    runs = []
    for run in _CAPS_RUN.findall(re.sub(r"\bHIRE ME\b", "|", whole)):
        head, _, rest = run.partition(" ")
        if head in ("A", "I") and rest and run.casefold() not in post and rest.casefold() in post:
            run = rest   # a sentence that starts with A is not part of the client's phrase
        runs.append(run)
    client = [r for r in runs if r.casefold() in post]
    proof = [r for r in runs if r not in client and _is_proof_run(case, r)]
    other = [r for r in runs if r not in client and r not in proof and len(r.split()) > 1]
    return runs, client, other, proof


def _hire_line(whole: str):
    """The sentence around HIRE ME, greeting stripped, or None."""
    for sentence in _sentences(whole):
        if re.search(r"\bHIRE ME\b", sentence):
            line = re.sub(r"^(?:hi|hello|hey)\b[^,]*,\s*", "", sentence, flags=re.I)
            return re.sub(r"[^\w' ]+", "", line).strip().casefold()
    return None


def _caps_keys(case: dict, opening: dict) -> list:
    """What must not repeat across picks: the CAPS line, and the whole sentence around HIRE ME."""
    whole = _plain(" / ".join(p for p in (opening.get("subject") or "", opening.get("text") or "") if p))
    other = _caps_parts(case, whole)[2]
    keys = [("line", other[0].casefold())] if other else []
    hire = _hire_line(whole)
    return keys + ([("hire me", hire)] if hire else [])


def _capital_misses(case: dict, opening: dict, whole: str) -> list:
    shown = " ".join(preview(case, opening).values())
    runs, in_post, other, proof = _caps_parts(case, whole)
    post = _plain(case["facts"]["post"]).casefold()
    client, misses = [], []
    for run in in_post:
        words = run.split()
        if len(words) > _CLAUSE_WORDS:
            misses.append("capitals on a clause: %s" % run)
        elif len(words) > 1 or len(run) >= 4:
            client.append(run)
    hire = re.search(r"\bHIRE ME\b", whole)
    if case["style"] == "A" and not (case["fit"] == "partial" and hire and not other):
        spots = [whole.find(o) for o in other[:1]] + ([hire.start()] if hire else [])
        others = other[1:]
        if not spots or min(spots) > _LINE_WITHIN:
            misses.append("style A: no CAPS line in the first line (HIRE ME or a confident line in capitals)")
    else:
        others = other
    misses += ["capitals on words that are not in the post: %s" % o for o in others]
    if len(in_post) > 1:
        misses.append("capitals more than once")
    if len(proof) > 1:
        misses.append("capitals on the proof more than once: %s" % ", ".join(proof))
    if not client:
        misses.append("no client phrase in capitals")
    elif not any(run in shown for run in client):
        misses.append("the client's capitals do not show before the cut")
    return misses


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z]{4,}", text.casefold()) if w not in _SKIP_WORDS}


def _sentences(text: str) -> list:
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _stretch_misses(case: dict, whole: str) -> list:
    """A sentence that holds two words of a proof fact and a tool the proof does not name."""
    user = case["facts"].get("user") or {}
    misses = []
    for proof in user.get("proof") or []:
        names = proof.casefold()
        for tool in user.get("tools") or []:
            if tool.casefold() in names:
                continue
            for sentence in _sentences(whole):
                if tool.casefold() in sentence.casefold() and \
                        len(_words(sentence) & _words(proof) - _words(tool)) >= 2:
                    misses.append("joins the proof to a tool the record does not name: %s" % tool)
    return misses


def _promise_misses(case: dict, lower: str) -> list:
    """A promise of a result, or an offer the post and the record do not give."""
    given = json.dumps(case["facts"]).casefold().replace("\\u2019", "'")
    misses = ["promise: %s" % m.group(0) for p in _PROMISES for m in [re.search(p, lower)]
              if m and not re.search(p, given)]
    for pattern in _INVENTED:
        found = re.search(pattern, lower)
        if found and not re.search(pattern, given):
            misses.append("invented offer or detail: %s" % found.group(0))
    return misses


def _partial_misses(case: dict, lower: str) -> list:
    misses = []
    for lack in (case["facts"].get("user") or {}).get("lacks") or []:
        term = re.escape(lack.casefold())
        if any(re.search(p.replace("%s", term), lower) for p in _CONFESS):
            misses.append("partial fit: confesses the gap (%s); bridge with the closest true work" % lack)
        if re.search(_CLAIMS_USE.replace("%s", term), lower):
            misses.append("partial fit: implies the missing tool is used (%s)" % lack)
    return misses


def opening_misses(case: dict, opening: dict) -> list:
    """Every miss code can see in one opening of this case."""
    misses = []
    if not _filled(opening.get("grabber")):
        misses.append("no attention grabber is named")
    if not (_filled(opening.get("signal")) and _filled(opening.get("why"))):
        misses.append("a move with no reason: give both the signal and why it fits")
    if case["site"] == "ojp" and not _filled(opening.get("subject")):
        misses.append("no subject")
    text = opening.get("text") or ""
    parts = [opening.get("subject") or "", text]
    whole = _plain(" / ".join(p for p in parts if p))
    lower = whole.casefold()
    if case["style"] == "B":
        if re.search(r"\bwink\b", lower):
            misses.append("style B: wink is not allowed")
    if case.get("no_wink") and re.search(r"\bwink\b", lower):
        misses.append("wink on a post that gives no witty line")
    if case["fit"] == "partial" and (re.search(_HIRE_ME, lower) or re.search(_THE_ONE, lower)):
        misses.append("partial fit: no HIRE ME and no claim to be the one they are looking for")
    if case["fit"] == "partial":
        misses += _partial_misses(case, lower)
    misses += _stretch_misses(case, whole)
    misses += _promise_misses(case, lower)
    misses += ["copies the client's error: %s" % e for e in case.get("client_errors") or []
               if e.casefold() in lower]
    if not re.search(r"[.!?][\"'\u2019\u201d)\]]*$", re.sub(r"\s*\*wink\*\s*$", "", text.strip())):
        misses.append("unfinished: the letter stops mid-sentence")
    shown = preview(case, opening)["body"]
    if cli._cut(text, cli._PREVIEW_CHARS)["cut"] and re.search(r"[.!?]$", shown.rstrip()):
        misses.append("the cut lands at the end of a sentence, so nothing is left to read on")
    subject = opening.get("subject") or ""
    if case["site"] == "ojp" and 0 < len(subject) - cli._SUBJECT_CHARS <= 3:
        misses.append("subject has a fake cut: the 60 cut only trims %d letters" %
                      (len(subject) - cli._SUBJECT_CHARS))
    if re.search(_MEEK, lower.replace("\u2019", "'")):
        misses.append("meek: %s" % re.search(_MEEK, lower.replace("\u2019", "'")).group(0))
    misses += _capital_misses(case, opening, whole)
    misses += ["AI tell: stock phrase \"%s\"" % s for s in _STOCK if s in lower]
    for part in parts:
        body = _plain(ledger._opening(part)).casefold()  # a greeting's comma is not a list
        misses += ["AI tell: %s" % name for name, pattern in _TELLS if re.search(pattern, body)]
    if case["site"] == "upwork" and not cli._cut(text, cli._PREVIEW_CHARS)["cut"]:
        misses.append("an Upwork opening must be longer than %d characters so the cut lands mid-thought"
                      % cli._PREVIEW_CHARS)
    if len(text.strip()) > _HOOK_CHARS and not _filled(opening.get("over_reason")):
        misses.append("over %d characters with no over_reason" % _HOOK_CHARS)
    return misses


def case_misses(case: dict, answer: dict) -> list:
    rows = answer.get("openings") or []
    misses = []
    if not 2 <= len(rows) <= 3:
        misses.append("needs 2 or 3 openings, got %d" % len(rows))
    if sum(1 for r in rows if r.get("pick") is True) != 1:
        misses.append("needs exactly one pick")
    for number, row in enumerate(rows, 1):
        misses += ["opening %d: %s" % (number, m) for m in opening_misses(case, row)]
    return misses


def variation_misses(picks: dict, cases: dict = None) -> list:
    """No two picks in a batch start or end the same way, or share a CAPS line."""
    words = {k: ledger._words(ledger._opening(v["text"])) for k, v in picks.items()}
    ids = sorted(words)
    misses = []
    for i, first in enumerate(ids):
        for second in ids[i + 1:]:
            a, b = words[first], words[second]
            if a[:ledger._SAME_WORDS] == b[:ledger._SAME_WORDS]:
                misses.append("%s and %s start with the same words" % (first, second))
            elif a[-_END_WORDS:] == b[-_END_WORDS:]:
                misses.append("%s and %s end with the same words" % (first, second))
    lines = {}
    for key, pick in picks.items():
        case = (cases or {}).get(key) or {"facts": {"post": ""}, "style": "A", "fit": "full"}
        for kind, line in _caps_keys(case, pick):
            lines.setdefault((kind, line), []).append(key)
    for (kind, line), keys in sorted(lines.items()):
        if len(keys) > 1:
            label = "CAPS line" if kind == "line" else "line around HIRE ME"
            misses.append("%s share the %s %s" % (" and ".join(sorted(keys)), label, line.upper()))
    plans = {}
    for key, pick in picks.items():
        for verb in set(_PLAN.findall(_plain(pick["text"]).casefold().replace("\u2019", "'"))):
            plans.setdefault(verb, []).append(key)
    for verb, keys in sorted(plans.items()):
        if len(keys) >= _PLAN_LIMIT:
            misses.append("%d picks share the plan pattern \"I'd %s\": %s" %
                          (len(keys), verb, ", ".join(sorted(keys))))
    return misses


def match_pack(cases: list, picks: dict, seed: int):
    """Previews and posts, each shuffled. The key says which post each preview was written for."""
    rng = random.Random(seed)
    posts, previews = list(cases), list(cases)
    rng.shuffle(posts)
    rng.shuffle(previews)
    post_ids = {c["id"]: "post%d" % n for n, c in enumerate(posts, 1)}
    pack = {"posts": [{"post_id": post_ids[c["id"]], "post": c["facts"]["post"]} for c in posts],
            "previews": []}
    key = {}
    for number, case in enumerate(previews, 1):
        name = "preview%d" % number
        pack["previews"].append({"preview_id": name, "shown": preview(case, picks[case["id"]])})
        key[name] = post_ids[case["id"]]
    return pack, key


def match_score(key: dict, answers: dict) -> list:
    """Previews the judge could not place. Each one is generic."""
    return sorted(k for k, post in key.items() if answers.get(k) != post)


def select_pack(cases: list, picks: dict, decoys: dict, seed: int):
    """Three shuffled trials per case: the pick among five decoys."""
    rng = random.Random(seed)
    trials = [(case, n) for case in cases for n in range(1, _TRIALS + 1)]
    rng.shuffle(trials)
    pack, key = [], {}
    for number, (case, trial) in enumerate(trials, 1):
        rows = [(True, picks[case["id"]])] + [(False, d) for d in decoys[case["id"]]]
        rng.shuffle(rows)
        name = "trial%d" % number
        shown = []
        for position, (is_candidate, row) in enumerate(rows, 1):
            shown.append({"opening_id": "o%d" % position, "shown": preview(case, row)})
            if is_candidate:
                key[name] = {"case": case["id"], "trial": trial, "candidate": "o%d" % position}
        pack.append({"trial_id": name, "post": case["facts"]["post"], "openings": shown})
    return pack, key


def select_score(key: dict, answers: dict) -> list:
    """Cases whose pick the judge chose in fewer than two of three trials."""
    wins = {t["case"]: 0 for t in key.values()}
    for name, trial in key.items():
        chosen = answers.get(name) or []
        if len(chosen) <= _CHOICES and trial["candidate"] in chosen:
            wins[trial["case"]] += 1
    return sorted(case for case, n in wins.items() if n < _TRIALS_NEEDED)


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def all_cases() -> list:
    """The six hook cases, then each move case once per style, as W05-A and W05-B."""
    moves = [dict(case, id="%s-%s" % (case["id"], style), style=style)
             for case in _read(WRITING / "move_cases.json") for style in case["styles"]]
    return _read(WRITING / "hook_cases.json") + moves


def _picks(cases: list, answers: list):
    by_id = {a.get("id"): a for a in answers}
    picks, misses = {}, []
    for case in cases:
        answer = by_id.get(case["id"])
        if answer is None:
            misses.append("%s: no answer" % case["id"])
            continue
        misses += ["%s: %s" % (case["id"], m) for m in case_misses(case, answer)]
        chosen = [r for r in answer.get("openings") or [] if r.get("pick") is True]
        if chosen:
            picks[case["id"]] = chosen[0]
    return picks, misses


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="writing evals")
    parser.add_argument("verb", choices=("check", "match-pack", "match-score",
                                         "select-pack", "select-score"))
    parser.add_argument("--answers", required=True)
    parser.add_argument("--key")
    parser.add_argument("--out")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)

    if args.verb.endswith("-score"):
        if not args.key:
            parser.error("--key is required")
        score = match_score if args.verb == "match-score" else select_score
        misses = score(_read(args.key), _read(args.answers))
        print(json.dumps({"misses": misses}, indent=1))
        return 1 if misses else 0

    # The blind judges see the hook cases only.
    cases = all_cases() if args.verb == "check" else _read(WRITING / "hook_cases.json")
    picks, misses = _picks(cases, _read(args.answers))
    if args.verb == "check":
        misses += variation_misses(picks, {c["id"]: c for c in cases})
        print(json.dumps({"misses": misses}, indent=1))
        return 1 if misses else 0
    if not args.out:
        parser.error("--out is required")
    if any(case["id"] not in picks for case in cases):
        print(json.dumps({"misses": misses}, indent=1))
        return 1
    if args.verb == "match-pack":
        name, (pack, key) = "match", match_pack(cases, picks, args.seed)
    else:
        name, (pack, key) = "select", select_pack(cases, picks, _read(WRITING / "decoys.json"),
                                                  args.seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for kind, value in (("pack", pack), ("key", key)):
        (out / ("%s-%s.json" % (name, kind))).write_text(json.dumps(value, indent=1),
                                                         encoding="utf-8")
    print(json.dumps({"pack": str(out / (name + "-pack.json")),
                      "key": str(out / (name + "-key.json"))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
