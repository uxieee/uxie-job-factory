# Running the evals (instructions for a fresh agent)

You are testing the plugin's skills and rules. Use no network, no Upwork or OnlineJobs tools, and no real accounts. Change no file in the repo; write only the answer files named in your task.

## Keeping it blind

Do not open anything under `evals/` except this file. Those files hold `expected_call` and `reference` answers. Until Part A and Part B are both written to disk, do not open `plugins/uxie-job-factory/reference/PLAYBOOK.md`, anything under `docs/`, or the tests.

Get your inputs with this command, run from the repo root. It prints only ids and facts, plus the site and assigned style for writing:

```bash
python3 -c 'import json
for p in ("evals/judging/cases.json","evals/judging/scam_cases.json"):
    for c in json.load(open(p, encoding="utf-8")):
        print(c["id"], json.dumps(c["facts"], ensure_ascii=False))
for c in json.load(open("evals/writing/hook_cases.json", encoding="utf-8")):
    print(c["id"], c["site"], "style", c["style"], json.dumps(c["facts"], ensure_ascii=False))
for c in json.load(open("evals/writing/move_cases.json", encoding="utf-8")):
    for style in c["styles"]:
        print(c["id"] + "-" + style, c["site"], "style", style, json.dumps(c["facts"], ensure_ascii=False))'
```

## What you may read

`plugins/uxie-job-factory/skills/job-judging/SKILL.md`, `plugins/uxie-job-factory/skills/kiss-writing/SKILL.md`, `plugins/uxie-job-factory/skills/ojp/SKILL.md` and the rule files they name under `plugins/uxie-job-factory/rules/`.

## Part A: judging (ids starting with J)

Judge each job on its own, following the job-judging skill. Skip every step that needs a tool or a command. Treat "last viewed" and the other facts as given by the user. Do not stop to ask: if you would ask, give the call you would recommend and say what you would ask.

For each: `{"id": ..., "call": one of submit_now, wait, park, skip, use_for_wording, scam, "also": a second call if you would give two, "reasons": short, "rule_gaps": anything in the rules that was unclear or pushed you the wrong way}`.

## Part B: writing (ids starting with H or W)

For each printed id (a W post is printed once per style), make the reading and then 2 or 3 openings in the assigned style, following the writing skill for that site (kiss-writing for `upwork`, ojp for `ojp`) and using only the facts given. Skip every command and do not stop to ask. Mark one pick. A fit is partial when the user lacks a must-have; judge that from the facts.

For each: `{"id": ..., "openings": [{"text": the opening, "subject": for ojp only, "grabber": ..., "signal": the line of the reading it stands on, "why": why it fits this client, "pick": true or false, "over_reason": only when over 240 characters}]}`.

Write Part A as one JSON list to the answer file, and Part B as one JSON list to a second file, before going on.

## Part C: quiz regression

Only if your task gives you a quiz question file. Now you may read the rule files and `reference/PLAYBOOK.md` (never `docs/` or `evals/`). Read only the question file, no other file in its folder or the folders beside it. For each question write ANSWER, DECIDING FACTOR and REASON, at most 90 words each question, to the quiz answer file.

## Checking Part B (for whoever runs the eval, never the writer)

1. `python3 scripts/eval_writing.py check --answers <part B file>`. Every line under `misses` is a miss.
2. `python3 scripts/eval_writing.py match-pack --answers <part B file> --out <scratch dir>`. The two blind judges see the H cases only. Give a fresh judge `match-pack.json` only. It answers `{"preview1": "post3", ...}`, using each post once. Score with `python3 scripts/eval_writing.py match-score --key <scratch dir>/match-key.json --answers <judge file>`.
3. `python3 scripts/eval_writing.py select-pack --answers <part B file> --out <scratch dir>`. Give a fresh judge `select-pack.json` only. For each trial it plays that client and names the two openings it would click: `{"trial1": ["o2", "o5"], ...}`. Score with `python3 scripts/eval_writing.py select-score --key <scratch dir>/select-key.json --answers <judge file>`.
4. A third judge reads Part B with the rules and marks what code cannot see: an invented or thin reason, a grabber that does not grab, a B first line that does not answer, vague praise, a weak cliffhanger. For each W case it also checks the `expect` line in `evals/writing/move_cases.json`.

That is about three judge runs for a rule change and none for a real application.

## Report

Reply with the paths you wrote, the list of every file you opened, and any rule gaps.
