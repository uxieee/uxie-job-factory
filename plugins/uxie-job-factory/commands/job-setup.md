---
description: First-run setup: your worksheet, goal, Upwork connection, OnlineJobs mode and old history.
---

# /job-setup

## First

Run every `ujf` command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

1. `python3 -m ujf init`. It creates the data folder (or reuses it) and prints `home`. Input files for the commands below go in its `tmp` folder; delete each one after use.
2. `python3 -m ujf prune`
3. `python3 -m ujf stuck`. If any row is listed, finish its read-back with the `sending` skill before anything else.

Load `${CLAUDE_PLUGIN_ROOT}/rules/untrusted-input.md`. Use the `profile` skill for how the worksheet is used and the `sending` skill for the one step that writes.

Go one step at a time and ask, never assume. Never fill in an answer the user did not give. If setup was run before, read what is saved (`settings get`, `worksheet list`, `proof list`, `qbank list`) and only change what the user wants changed.

## 1. One Upwork server

Look at your tool names. If tools ending in `__find_jobs` come from more than one Upwork server, tell the user to remove the extra one (for example one added at user scope) so every call goes through one place. Wait until they have.

## 2. Worksheet: start with yourself

Ask for: skills, tools really used, tools being learned, things done, adjectives, niche, dream client and voice notes. See `rules/keyword-research.md` for what each is for.

- Save answers with `python3 -m ujf worksheet set --json-file <file>` (one object, a name for each answer).
- For each proof point: `python3 -m ujf proof add --json-file <file>` with `text`, and `start_date`, `end_date`, `link`, `evidence_id` only if the user gives them. Dates must be true.
- For words the user already knows clients use: `python3 -m ujf keywords add --json-file <file>` with `phrase`, and optionally `count`, `source`, `note`.
- For screening answers the user already stands by: `python3 -m ujf qbank add --json-file <file>` with `question` and `answer`.
- Save voice notes with `python3 -m ujf settings set voice_rules --json-file <file>` and the first name with `settings set first_name`.

Each settings file holds the JSON value itself.

## 3. Standing answers

Ask these once, so a job post that asks for one of them does not stop a run each time. Save them together with `python3 -m ujf worksheet set --json-file <file>`, as one object under the key `standing_answers`:

- `main_tool` and `main_tool_first_year`: their main tool, and the first year they used it.
- `can_do_without_client_example`: tools or kinds of work they can do, with no client example yet.
- `takes_full_time`: whether they take full-time work.
- `records_video_when_asked`: whether they record a video when a post asks for one.
- `rate_negotiable`: whether their rate is negotiable.

The file looks like `{"standing_answers": {"main_tool": "<tool>", "main_tool_first_year": <year>, "takes_full_time": <true or false>}}`, with the other keys beside those. Where an answer is more than yes or no, save it in the user's own words. Leave out a key they did not answer. Saving replaces the whole object, so to change one answer, read `worksheet list` and save them all again.

Say what these do. A standing answer settles a must-have without asking again: the requirement counts as one the user has, and "I can do" wording is allowed. It is never a proof point. "I built this for a client" still needs one, and a question that asks for a past example gets a real one or an honest "I can do this".

## 4. Goal and rate

Ask, and save each with `python3 -m ujf settings set <key> --json-file <file>`:

- `settings set goal_amount`, `settings set goal_currency`
- `settings set goal_basis`: `gross` (what the client paid, the default) or `net` (after fees). Explain both.
- `settings set goal_start_date` and `settings set goal_target_date` as YYYY-MM-DD
- `settings set sites_counted`: which sites count toward the goal
- `settings set rate`, `settings set rate_floor`, `settings set rate_ladder` (the steps they plan to raise through)
- `settings set hours_per_week`
- The weekly Connects budget is optional, and leaving it empty means no cap. Say so when you ask, and do not suggest a number. Save it with `settings set connects_budget_week`: their number, or, if they leave it empty, `settings set connects_budget_week` with a file holding `null`. Do not skip that save, because an unsaved setting may still hold a default.

Offer `settings set freelancer_plus_reminder_at` if they want that reminder.

## 5. Your own filter lines

Ask whether the user has their own lines for which jobs to see first. Ask about each of these: the most proposals a job may have, a budget range, whether the client must have hired before, roles to avoid, and anything else.

- Write each answer as one plain line in the user's words, such as "Under 10 proposals", "Client has hired before", "Fixed price $200 to $600" or "No developer roles".
- Save the list with `python3 -m ujf settings set job_filters --json-file <file>`. The file holds a JSON list of the lines.
- Never fill in a line the user did not give, and do not suggest a number. If they have none, save an empty list.

Say what the lines do. They only set the order of results: jobs that pass every line are shown first. They never reject a job, never change its call and never narrow a search.

## 6. Upwork

Guide the Upwork MCP login (`/mcp`, then the Upwork server). Then read live: `get_account`, `get_profile` action `get`, `get_freelancer_financials` actions `summary` and `connects_balance`, and `list_contracts` for contracts. Show what you read. Do not save live account facts as settings.

If the user does not use Upwork, skip steps 6 and 7.

## 7. Disintermediation policy

Show the policy text as Upwork's tools give it, in full. Do not write it from memory. Ask whether they have read and understood it. Only after the user says yes:

1. Call `manage_proposals` action `acknowledge_policy`. It is a direct call with no preview and no item, so there is no "send N" here. Claude Code shows a pop-up, and the user's answer to it is the yes.
2. If the call errors or the result is unclear, check before you call it again. The `sending` skill has the rules.

If they do not say yes, skip it and say what it blocks.

## 8. OnlineJobs

Ask which mode and save it with `settings set ojp_mode`: `connected`, `paste` or `none`. Say once that OnlineJobs' terms ban automated means and the risk is theirs.

- **connected:** needs Node, Chrome and chrome-devtools-mcp, and was built and tested on macOS. Ask them to install the `uxie-job-factory-ojp` plugin from the same marketplace, then run `/uxie-job-factory-ojp:ojp-connect`. If it will not run, offer paste mode.
- **paste:** they paste links or text and send by hand.

## 9. Apply Points and Contact Info (OnlineJobs users)

- Explain what `rules/ojp-apply.md` says about Apply Points, ask how many they want to spend each time, and save it with `settings set ap_policy`.
- Draft the Contact Info box from details the user gives. They paste it on OnlineJobs themselves; there is no tool that writes it. Use no email or phone number the user did not give you for this.

## 10. Old history

Ask if they have old application logs (an Upwork JSONL file or an OnlineJobs spreadsheet). If so:

1. `python3 -m ujf migrate plan --upwork <file> --ojp <file>` (either flag alone is fine).
2. Show the counts and each unmappable row with its reason.
3. Only after the user says yes, run `python3 -m ujf migrate apply --plan-file <plan_file>` with the path `plan` printed.

## Finish

Say what was saved and what was skipped. Suggest `/audit-profile`.
