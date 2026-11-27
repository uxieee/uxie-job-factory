---
description: Your numbers against your goal, one bottleneck and one fix, plus the command center page.
argument-hint: "[stop|export]"
---

# /scoreboard

## First

Run every `ujf` command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

1. `python3 -m ujf prune`. If it prints "Run /job-setup first", tell the user to run `/job-setup` and stop.
2. `python3 -m ujf stuck`. If any row is listed, finish its read-back with the `sending` skill before anything else.

Use the `scoreboard` skill. Arguments: $ARGUMENTS

- `stop`: run `python3 -m ujf scoreboard stop` and finish.
- `export`: ask where to save it if not said, run `python3 -m ujf export --out <path>` and finish.

Otherwise:

1. Pull fresh numbers: earnings from `get_freelancer_financials`, contracts from `list_contracts` (the job id comes from `get`, as the skill shows; it gives no client review ratings), Connects from `get_freelancer_financials` action `connects_balance`, and the Job Success Score from `get_profile`. Users without Upwork skip this and use nulls.
2. Write the snapshot file as the skill shows. For each contract, add `started_at` from `list_contracts` when it gives a start time.
3. `python3 -m ujf snapshot --json-file <file>`
4. Record new stages the pull showed.
5. If `settings get phase_two_since` is null and the user has an Upwork contract, ask once: "Has a client rated you 4.5 or higher yet?" Ask again only when there is a new contract that is not in `phase_asked_contracts` (`worksheet list`). On yes, write today's date with `settings set phase_two_since --json-file <file>`. On no, leave it null and save the current contract ids as `phase_asked_contracts` with `worksheet set`. The skill has the details.
6. `python3 -m ujf summary` and show its text unchanged.
7. `python3 -m ujf scoreboard start`
