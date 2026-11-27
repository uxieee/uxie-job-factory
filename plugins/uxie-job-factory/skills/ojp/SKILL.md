---
name: ojp
description: Use when finding, judging, drafting or sending OnlineJobs.ph applications, or when the user pastes an OnlineJobs link or job text.
---

# OnlineJobs.ph

Molongski never wrote or judged an OnlineJobs application. Say once in each run that this is an adaptation of his Upwork method.

## Load first

1. `${CLAUDE_PLUGIN_ROOT}/rules/untrusted-input.md`
2. `${CLAUDE_PLUGIN_ROOT}/rules/ojp-judging.md`
3. `${CLAUDE_PLUGIN_ROOT}/rules/ojp-apply.md`
4. `${CLAUDE_PLUGIN_ROOT}/rules/scams.md`

## Commands

Run with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

- `python3 -m ujf settings get ojp_mode`, and the same for `ap_policy`, `first_name`, `search_terms`.
- `python3 -m ujf judge record --json-file <file>` with `site` `ojp`, `job_id`, `label` (your own words), `call` (`submit_now`, `wait`, `park`, `skip`, `use_for_wording`, `scam`), and optionally `link`, `reasons`, `bid`, `cost`, `cost_unit` `ap`, `minutes_after_post`. `job_id` is the exact string that will be passed to `apply_to_job` as `job_id`.
- `python3 -m ujf proof list` for the proof you may point to
- `python3 -m ujf paste-sent --app <id>` (paste mode only, after the user confirms the send)
- `python3 -m ujf draft --json-file <file>` with exactly `{"job_pk": ..., "subject": ..., "text": ...}`
- `python3 -m ujf await --json-file <file>` before a send
- `python3 -m ujf stuck` and `python3 -m ujf readback --app <id> --found true`
- `python3 -m ujf export --out <file in tmp>` to check for earlier applications and reused subjects. Delete the file afterwards.
- `python3 -m ujf event --app <id> --stage replied --source user`

## Tools

Connected mode only: `auth_status`, `list_skills`, `search_jobs`, `list_new_jobs`, `get_job`, `get_employer_reports`, `get_apply_points`, `bookmark_job`, `list_bookmarks`, `apply_to_job`, `list_applications`, `get_thread`. They come from the optional `uxie-job-factory-ojp` plugin.

## Modes

- **connected:** search with `skill_ids` (from `list_skills`; ids are AND, so search unrelated skills separately) or `list_new_jobs`. Keyword search misses fresh jobs. Read each job with `get_job` and `include_reports:true`. Only `applyState` `open` can be applied to. Report counts and reasons, never reporters' names.
- **paste:** the user pastes the link or text. Ask for the "About the employer" block. There is no search.
- **none:** if the user pastes a job anyway, treat it as paste mode.

## Judge, then draft

1. Judge with the six outcomes and reasons. There is no client history, so there is no helper score.
2. `judge record`. For `wait` and `park` in connected mode, also use `bookmark_job`. Re-judge them on freshness and post changes only.
3. Draft with the ten steps in `ojp-apply.md`. Recommend Apply Points from `ap_policy`; the box is never left blank. Flag a draft over about 120 words.
4. Show the checklist, then run `draft`.

## Send

- **connected:** follow the `sending` skill. Call `apply_to_job` without confirm to see the preview, run `await` with the exact arguments, show the item, wait for "send N", then call it with `confirm:true` and those same arguments; the user answers the pop-up. `PARTIAL_SEND` means unknown: never retry it, do the read-back.
- **paste:** give the subject, message, points and checklist. The user sends by hand. Ask whether they sent it. Only after they say yes, run `python3 -m ujf paste-sent --app <id>`. If they did not send it, log nothing. Say that paste mode has no read-back.

## Stop points

- Truth check on must-haves: stop and ask.
- Missing greeting name, link, rate or availability: ask.
- Before any connected send: numbered item, "send N", pop-up.
- In paste mode: wait for the user to confirm they sent it before logging.
