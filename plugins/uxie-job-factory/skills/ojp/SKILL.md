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
4. `${CLAUDE_PLUGIN_ROOT}/rules/kiss-upwork.md` (the reading, both styles and the shared rules apply here too)
5. `${CLAUDE_PLUGIN_ROOT}/rules/scams.md`

## Commands

Run with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

- `python3 -m ujf settings get ojp_mode`, and the same for `ap_policy`, `first_name`, `search_terms`, `job_filters`.
- `python3 -m ujf worksheet list`, for `standing_answers`: what the user settled once at setup. Read it before you stop to ask about a must-have.
- `python3 -m ujf judge record --json-file <file>` with `site` `ojp`, `job_id`, `label` (your own words), `call` (`submit_now`, `wait`, `park`, `skip`, `use_for_wording`, `scam`), and optionally `link`, `reasons`, `bid`, `cost`, `cost_unit` `ap`, `minutes_after_post`, `reading` (fields in the `job-judging` skill; required before any draft). `bid`, `cost` and `minutes_after_post` are JSON numbers. `job_id` is the exact string that will be passed to `apply_to_job` as `job_id`.
- `python3 -m ujf proof list` for the proof you may point to
- `python3 -m ujf measure --json-file <file>` with `{"site": "ojp", "subject": "<the subject>", "candidates": ["<first body line>"]}`, one call per subject. It writes nothing.
- `python3 -m ujf hooks list`, `python3 -m ujf hooks add --json-file <file>`
- `python3 -m ujf style next --site ojp --job <job_pk>`
- `python3 -m ujf event --app <id> --stage dead --source user`, for a draft the user will not send
- `python3 -m ujf paste-sent --app <id>` (paste mode only, after the user confirms the send)
- `python3 -m ujf draft --json-file <file>` with `{"job_pk": ..., "subject": "<the subject>", "text": "<the whole cover letter>", "grabber": "<what grabs attention and why it fits>", "style": "A or B"}`. `text` is the whole cover letter exactly as it will be sent: opening, anything the post asked for in the message, and sign-off. A letter over 240 characters, such as a reply to a long agency post or a fuller OnlineJobs message, needs `over_reason`. Upwork screening answers go in the optional `answers` list, which is measured but not saved. Add `code_word` when the post asks for one, and `style_reason` for a style other than the assigned one. Show the user any `over_reason`, `style_reason` and `echoes` (a warning that wording repeats an earlier opening) that come back.
- `python3 -m ujf await --json-file <file>` before a send
- `python3 -m ujf stuck` and `python3 -m ujf readback --app <id> --found true`
- `python3 -m ujf sent --app <id> --site-ref <thread hash>`
- `python3 -m ujf sent-check --json-file <file>` and `python3 -m ujf outside-sent --json-file <file>`, for applications the user made outside the plugin. The `sending` skill has the steps.
- `python3 -m ujf export --out <file in tmp>` to check for earlier applications and reused subjects. Delete the file afterwards.
- `python3 -m ujf event --app <id> --stage replied --source user`

## Tools

Connected mode only: `auth_status`, `list_skills`, `search_jobs`, `list_new_jobs`, `get_job`, `get_employer_reports`, `get_apply_points`, `bookmark_job`, `list_bookmarks`, `apply_to_job`, `list_applications`, `get_thread`. They come from the optional `uxie-job-factory-ojp` plugin.

## Modes

- **connected:** search with `skill_ids` (from `list_skills`; ids are AND, so search unrelated skills separately) or `list_new_jobs`. Keyword search misses fresh jobs. Read each job with `get_job` and `include_reports:true`. Only `applyState` `open` can be applied to. Report counts and reasons, never reporters' names.
- **paste:** the user pastes the link or text. Ask for the "About the employer" block. There is no search.
- **none:** if the user pastes a job anyway, treat it as paste mode.

## Judge, then draft

1. Judge with the six outcomes and reasons. There is no client history, so there is no helper score. If `job_filters` holds any lines, check the job against each one where OnlineJobs shows the value. A line it does not show is "unknown", never a miss. The lines are the user's own and only order the results, with jobs that have no misses first. They never reject a job, never change its call and never narrow a search.
2. `judge record`, with the `reading` for any job that may get a draft. For `wait` and `park` in connected mode, also use `bookmark_job`. Re-judge them on freshness and post changes only.
3. Follow Writing the openings, then the ten steps in `ojp-apply.md`. Recommend Apply Points from `ap_policy`; the box is never left blank. Flag a draft over about 120 words.
4. Show the checklist. `draft` runs in step 6 of Writing the openings.

## Writing the openings

Do these in order for each job.

1. **Reading.** The job needs a saved reading. If it has none, run `python3 -m ujf judge record --json-file <file>` again with the same job and call, adding `reading` (fields in the `job-judging` skill).
2. **Past picks.** Run `python3 -m ujf hooks list` once before writing. Read the rows as the user's judgements about those posts, not rules. Never turn one reason into a rule. Add to `voice_rules` only a one-line rule you proposed and they approved.
3. **Style.** Run `python3 -m ujf style next --site ojp --job <job_pk>` once per job, before writing, and only for a job that is getting openings. It prints `style`: A is "attitude", B is "answer-first". The job keeps it. Never pick the style yourself.
4. **Openings.** Write 2 or 3 openings in that style, each standing on a different line of the reading. Here an opening is a subject with its first body line (`ojp-apply.md`). Measure each pair with `ujf measure`. Show each one with its cut preview, never counted by hand, and its grabber. Mark your pick with the signal it comes from and why it fits. An opening with no grabber is never shown. Then stop: the user picks or edits.
5. **Record.** After they answer, run `python3 -m ujf hooks add --json-file <file>` for every opening you showed, picked and rejected. Each file has `job_pk`, `gist`, `preview`, `stands_on`, `verdict`, `reason`, `style`, and optionally `application_id`. `verdict` is `picked`, `rejected` or `edited`. `edited` also needs `final_preview`, the wording it ended up with. `reason` is what they said, in their own words, and may be "". Never invent one. `gist` and `stands_on` are your words, never post text.
6. **Draft.** Complete the letter around the picked opening, then run `ujf draft` with the whole letter and the same style (see Commands). If they ask for the other style, rewrite in it and pass `style_reason` with their reason. If `draft` refuses an opening as a repeat, write a new one and show it.

If the user decides not to send a job, tell them its style slot stays taken until you judge the job again with `call` `skip`, or mark its never-sent draft dead with `ujf event --app <id> --stage dead --source user`. Do one of the two with their yes. Record the openings they saw as `rejected` first. A proposal withdrawn after it was sent still counts as sent.

A must-have that the user's standing answers cover counts as one the user has: mark it "have", the fit is full and HIRE ME is allowed, with or without a proof point for it. The one limit that stays: never tell a specific client story that is not in the proof list, and answer a question that asks for a past example with a real one or an honest "I can do this", never an invented build. On a fit that rests on a standing answer, the letter says "I can", never wording that implies it was done for a client.

When the fit is only partial (any must-have is partly or no), leave out HIRE ME and any claim that the user is the one they are looking for, in either style. Style A opens with a confident line in CAPITALS (HIRE ME, or a varied cocky line from what the user truly does) and the client's phrase in capitals as well; HIRE ME is allowed on any full fit, in either style; HIRE ME may go at the start, the middle or the end, or be left out, and the whole line around it must not repeat. CAPITALS may also go once on the key words of the user's proof, such as "I built a BOOKING AND REMINDER FLOW". Make no promise of a result and no offer the post and the record do not give. "Hi there," is fine every time, with the CAPITALS line right after it. In the opening, never confess the gap: bridge with the true closest experience ("same kind of follow-up work"), name a tool only when the proof fact names that tool, and never say or imply the user has used the missing tool. The rules file has the full wording.

OnlineJobs gives no "opened" signal, so the two styles are compared on sent and replied only. In `preview` and `final_preview`, keep the subject and the first line together.

## Send

- **connected:** follow the `sending` skill. Call `apply_to_job` without confirm to see the preview, run `await` with the exact arguments, show the item, wait for "send N", then call it with `confirm:true` and those same arguments; the user answers the pop-up. `PARTIAL_SEND` means unknown: never retry it, do the read-back. When the send is verified, run `python3 -m ujf sent --app <id> --site-ref <thread hash>`.
- **paste:** give the subject, message, points and checklist. The user sends by hand. Ask whether they sent it. Only after they say yes, run `python3 -m ujf paste-sent --app <id>`. If they did not send it, log nothing. Say that paste mode has no read-back.

## Stop points

- Truth check on must-haves: read `standing_answers` first, then stop and ask about what they do not cover.
- Missing greeting name, link, rate or availability: ask.
- Before any connected send: numbered item, "send N", pop-up.
- In paste mode: wait for the user to confirm they sent it before logging.
