---
name: scoreboard
description: Use when the user asks how they are doing, wants the scoreboard or command center, wants to stop it, or wants to export their applications.
---

# Scoreboard

## Load first

1. `${CLAUDE_PLUGIN_ROOT}/rules/untrusted-input.md`
2. `${CLAUDE_PLUGIN_ROOT}/rules/goal-engine.md`

## Commands

Run with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

- `python3 -m ujf prune`
- `python3 -m ujf stuck`
- `python3 -m ujf snapshot --json-file <file>`
- `python3 -m ujf summary`
- `python3 -m ujf settings get phase_two_since` and `python3 -m ujf settings set phase_two_since --json-file <file>`, where the file holds only a quoted date such as `"2026-11-27"`.
- `python3 -m ujf worksheet list` and `python3 -m ujf worksheet set --json-file <file>` for `phase_asked_contracts`.
- `python3 -m ujf scoreboard start` and `python3 -m ujf scoreboard stop`
- `python3 -m ujf export --out <path the user chose>`
- `python3 -m ujf event --app <id> --stage viewed --source upwork`

## Tools

Upwork tools take `{action, org_uid, params}`. All are reads.

- `get_freelancer_financials` actions `summary`, `transactions` and `connects_balance`
- `list_contracts` actions `search` and `get`
- `get_profile` action `get`
- `list_freelancer_proposals` actions `list` and `get`

## Steps

1. `stop`: run `scoreboard stop`. `export`: run `export`. Then you are done.
2. Otherwise pull the numbers. Build one JSON file with every one of these keys, using null (or an empty list) when the tools do not give a value. Never guess and never put zero for unknown.

```json
{
  "taken_at": "ISO-8601 time of this pull",
  "earnings_total_gross": null,
  "earnings_total_net": null,
  "earnings_last_28d_gross": null,
  "earnings_last_28d_net": null,
  "connects_balance": null,
  "connects_spent_week": null,
  "jss": null,
  "ap_balance": null,
  "review_ratings": [],
  "earnings_by_week": [{"week_start": "YYYY-MM-DD", "gross": null, "net": null}],
  "contracts": [{"contract_id": "id", "job_id": "id or null", "earned_gross": null,
                 "earned_net": null, "started_at": "optional, from list_contracts"}]
}
```

`review_ratings` stays an empty list: these tools did not return client review ratings. Never guess one. `job_id` is what links a contract to an application. `list_contracts` `search` does not give it. Run one `get` per contract whose job id you do not already have, one at a time and spaced out, and read `contractDetails.job.id`. If a `get` fails or is rate limited, use null. Leave `started_at` out if the tool does not give it. `ap_balance` comes from `get_apply_points` in OnlineJobs connected mode, or from the user.

3. Run `snapshot`. It stores only these keys.
4. Record new stages for sent applications with `event` (for example `viewed` when `viewedByClient` is true).
5. Phase 2 question. Run `settings get phase_two_since`. If it is null and the user has an Upwork contract, read `phase_asked_contracts` with `worksheet list`. If that key is missing, or the pull shows a contract id that is not in it (a new contract), ask once: "Has a client rated you 4.5 or higher yet?" Only the user's own typed answer counts.
   - Yes: write today's date with `settings set phase_two_since --json-file <file>`.
   - No: leave `phase_two_since` null. Save every contract id from this pull with `worksheet set` as `{"phase_asked_contracts": [ids]}`, so the question comes back only after a new contract.
   - No clear answer: save nothing and carry on.
6. Run `summary` and show its text as it is. Name one bottleneck and one fix; add no numbers of your own. The summary prints the phase line, so do not work out the phase yourself.
7. Run `scoreboard start`. It opens the command center and prints its link. The link holds a private token, so tell the user not to share it. Running the scoreboard again refreshes the numbers.

## Stop points

- If a pull fails or a rate limit shows, say which numbers are missing and continue with null.
- The phase 2 question: ask it and wait for the answer before the summary.
- Before `export`: ask where to save the file if the user did not say.
