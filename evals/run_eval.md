# Running the evals (instructions for a fresh agent)

You are testing the plugin's skills and rules. Use no network, no Upwork or OnlineJobs tools, and no real accounts. Change no file in the repo; write only the answer files named in your task.

## Keeping it blind

Do not open anything under `evals/` except this file. Those files hold `expected_call` and `reference` answers. Until Part A and Part B are both written to disk, do not open `plugins/uxie-job-factory/reference/PLAYBOOK.md`, anything under `docs/`, or the tests.

Get your inputs with this command, run from the repo root. It prints only ids and facts:

```bash
python3 -c 'import json
for p in ("evals/judging/cases.json","evals/judging/scam_cases.json","evals/writing/cases.json"):
    for c in json.load(open(p, encoding="utf-8")):
        print(c["id"], json.dumps(c["facts"], ensure_ascii=False))'
```

## What you may read

`plugins/uxie-job-factory/skills/job-judging/SKILL.md`, `plugins/uxie-job-factory/skills/kiss-writing/SKILL.md` and the rule files they name under `plugins/uxie-job-factory/rules/`.

## Part A: judging (ids starting with J)

Judge each job on its own, following the job-judging skill. Skip every step that needs a tool or a command. Treat "last viewed" and the other facts as given by the user. Do not stop to ask: if you would ask, give the call you would recommend and say what you would ask.

For each: `{"id": ..., "call": one of submit_now, wait, park, skip, use_for_wording, scam, "also": a second call if you would give two, "reasons": short, "rule_gaps": anything in the rules that was unclear or pushed you the wrong way}`.

## Part B: writing (ids starting with W)

Draft a proposal for each, following the kiss-writing skill, using only the facts given. For each: `{"id": ..., "draft": the full text, "characters": count, "notes": truth-check points}`.

Write Part A and Part B as one JSON list to the answer file before going on.

## Part C: quiz regression

Only if your task gives you a quiz question file. Now you may read the rule files and `reference/PLAYBOOK.md` (never `docs/` or `evals/`). Read only the question file, no other file in its folder or the folders beside it. For each question write ANSWER, DECIDING FACTOR and REASON, at most 90 words each question, to the quiz answer file.

## Report

Reply with the paths you wrote, the list of every file you opened, and any rule gaps.
