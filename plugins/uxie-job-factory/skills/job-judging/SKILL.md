---
name: job-judging
description: Use when searching for Upwork jobs, judging a job or invite, re-checking saved jobs, or when the user pastes an Upwork job link.
---

# Judging jobs

## Load first

1. `${CLAUDE_PLUGIN_ROOT}/rules/untrusted-input.md`
2. `${CLAUDE_PLUGIN_ROOT}/rules/judging-upwork.md`
3. `${CLAUDE_PLUGIN_ROOT}/rules/scams.md`

For an OnlineJobs job use the `ojp` skill instead.

## Commands

Run with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front. Input files go in the `tmp` folder under the `home` that `python3 -m ujf init` prints.

- `python3 -m ujf settings get search_terms`, and the same for `terms_per_run`, `opens_per_run`, `rate`, `rate_floor`, `connects_budget_week`, `job_filters`.
- `python3 -m ujf worksheet list`, for `standing_answers`: what the user settled once at setup. Read it before any truth-check question. It also holds `qualifications_not_read`, the jobs to open early.
- `python3 -m ujf worksheet set --json-file <file>` with `{"qualifications_not_read": [{"job_id": "<job id>", "noted_at": "<UTC time>"}]}`, the whole list each time.
- `python3 -m ujf keywords add --json-file <file>` for words from `use_for_wording` posts: `phrase` (a few words), `count`, `source`, `note`, and `excerpt` only for a longer quote, which is deleted after 30 days.
- `python3 -m ujf judge sheet --json-file <file>` with `{"job": {...}}`. Keys it reads: `hire_rate_percent`, `open_jobs`, `total_spent`, `total_hires`, `avg_hourly_paid`, `posted_minutes_ago`, `proposals_tier`, `interviewing`, `invites_sent`, `connects_cost`, `budget_type` (`hourly` or `fixed`), `budget_min`, `budget_max`. Upwork returns `proposals_tier` only on search rows (`get` has none), so carry it from the search row into the sheet. Set `budget_type` from `job_type` on the search row; for a job you only opened with `get`, use `contractTerms.contractType`. Pass money values exactly as the tool returned them, such as "$1,198.34", and do not convert them. Leave out anything the tools did not return. Never put zero for a missing value. Show its `lines` as they are.
- `python3 -m ujf judge record --json-file <file>`. Required: `site` (`upwork`), `job_id`, `label`, `call`. Optional: `link`, `reasons`, `sheet` (the object `judge sheet` printed), `bid`, `cost`, `cost_unit` (`connects`), `minutes_after_post`, `reading`, `upwork_title`, `upwork_posted_at`. It prints `job_pk`.
  - `job_id` is the numeric job id as a string, exactly what will later go in `params.job_reference`.
  - `call` is one of `submit_now`, `wait`, `park`, `skip`, `use_for_wording`, `scam`.
  - `bid`, `cost` and `minutes_after_post` are JSON numbers, such as 20, never text such as "$20".
  - `reading` is required before any draft. It is an object with `client`, `sees_first`, `entry`, `crowd`, `fact`, `register` and, if useful, `why`, all as text, written as "Reading the post" in `rules/kiss-upwork.md` says. `entry` is the only field that may quote the post (15 words or fewer), and that quote is deleted after 30 days. Write every other field in your own words. `fact` is "none" when no true fact answers the post.
  - `label` is your own short description, such as "GHL automation, dental clinic". Never copy the post's title or text into `label` or `reasons`.

- When `connects_budget_week` is null, there is no cap. Judge on fit and freshness only, never say "over budget" or "budget left", and never skip or hold back a job because of how many Connects have been spent. The hard stops and the quality bar stay as they are. Still pass `connects_cost` to the sheet and record the cost, so spending is tracked.

## Tools

Upwork tools take `{action, org_uid, params}`.

- `find_jobs` actions `search`, `smart_search` and `get`
- `find_saved_jobs` action `list`
- `save_job` actions `save`, `unsave` and `hide`
- `list_freelancer_proposals` actions `invitations` and `list`

## Order of a run

1. **Saved jobs.** `find_saved_jobs`. Re-read only those whose activity may have moved, then judge again: submit now, keep waiting, or drop. A dropped job goes in the end-of-run batch to be unsaved.
2. **Invites.** `list_freelancer_proposals` action `invitations`. Judge each like any job. Keep each `invitation_uid` from this list (not from `list_offers`): accepting needs it. An accept item is not linked to its draft.
3. **New search.** Take the next `terms_per_run` terms from `search_terms`. For each, `find_jobs` action `search` with `title` first (job title only, 1 to 3 words), then `query` as a separate fallback call, since the two cannot be combined. Use `sort` recency; `search` cannot filter by date. Add one `smart_search` page with `mode` most_recent, never best_match in its place. Read the current UTC time once (`date -u`) and work out each row's age in minutes from its `published_date`; pass it as `posted_minutes_ago` to the sheet. Rows with `applied` true are dropped. Use `include_full_details` when collecting words.
4. **Open.** Run `find_jobs` action `get` only for rows that pass a first cut, at most `opens_per_run`, spaced out. If it reports `JOB_BROWSE_COOLDOWN`, stop opening and work from the search rows. `get` is also where a job's `preferred_qualifications` are read. Within the cap, open in this order: jobs posted under an hour that pass the filter lines, then jobs noted as "qualifications not read" that are still under a day old, then the rest. The noted jobs are the ones on the `qualifications_not_read` list. That way the cap rarely leaves a fresh fit unread. The order of opens never narrows, skips or shortens a search.

## For each job

1. Read the client's record first and the description last.
2. Check the hard stops. Run `judge sheet` and show its lines.
3. Upwork's tools do not show when the client last viewed the job. For a shortlisted job, ask the user to read "last viewed" and "interviewing" off the job page. If they cannot, say you are using proxies.
4. A missing must-have goes to the truth check. Read `standing_answers` first. If they say the user can do that tool or kind of work, mark the requirement "have": the fit is full, and you do not ask again. Ask only about what they do not cover: which part the user covers.
5. Preferred qualifications. Read a job's `preferred_qualifications` with `find_jobs` action `get` before showing it as `submit_now`, and list each unmet one beside the job. Unmet ones are never an automatic no. If the `opens_per_run` cap or `JOB_BROWSE_COOLDOWN` stopped the read, the job says "qualifications not read". Only the label changes: the job keeps the call it earned from what was read and its normal place in the order, and a job that passes every filter line sits with the passing jobs. A tool limit never changes a call and never causes a save on Upwork. Tell the user to open the job page, or that the next run opens it early, and add the job to `qualifications_not_read` with the current UTC time as `noted_at`. Keep that list short. Drop an entry once its job is read, closed, applied to or judged again, and drop any entry more than 2 days old. A job noted again keeps its first `noted_at`. Hold at most `opens_per_run` entries, the newest ones. Save the whole list after each change.
6. Filter lines. Read `settings get job_filters` once per run. With no lines saved, nothing changes and this step is skipped. Otherwise check the job against each line and note it as passed, missed or "unknown". "unknown" means the tools did not return that value, and it is never counted as a miss. The lines are the user's own. They only order the results: they never reject a job, never change its call, and never narrow, skip or shorten a search.
7. Give one of the six outcomes with reasons, and a bid inside the client's range when it is submit now. The helper score never rejects. The age group, then the user's filter lines, then newest-first set the order.
8. Run `judge record`. Add the `reading` for every job that may get a draft (`submit_now`, `wait` or `park`), while the post is in front of you. `skip` and `scam` need none. Do not call `style next` here: it belongs to writing.
9. Then act on the call. Make no `save_job` call yet; they all wait for the batch:
   - `wait` or `park`: note it for the batch.
   - `skip` or `scam`: note it for the batch.
   - `use_for_wording`: add its useful words with `keywords add`.
   - `submit_now`: draft with the `kiss-writing` skill.

## The end-of-run batch

After the last job is judged, make all the saves and hides as one batch at the end of the run:

- `save_job` action `save` for every new `wait` and `park` job.
- `save_job` action `unsave` for every saved job you dropped.
- `save_job` action `hide` for every `skip` and `scam` job.

These changes are paced at 4 a minute, 15 an hour and 40 a day, shared with other Upwork changes. If the plugin's own gate denies a call with "Upwork rate limit: wait N seconds", this batch does not end the run: wait N seconds, then carry on with that call. If Upwork itself returns a rate-limit error, stop the run and report when it can resume. If the wait is longer than a minute or two, tell the user how long it is and list the jobs still to do.

List what you saved, unsaved and hid. Tell the user which scam pattern fired.

For a single job, the batch comes after that job.

## Stop points

- Truth check: read `standing_answers` first, then stop and ask before drafting about anything they do not cover.
- A number the rules call unknown: ask the user.
- After the results: show each job's call and reasons, grouped by age as the `/check-jobs` command says ("Posted under an hour" first, then "Good, but over an hour old"). Inside each group, jobs that pass every filter line come before jobs that miss any, then newest first, and each job shows the lines it misses and the ones that are "unknown". A job whose preferred qualifications could not be read keeps its call and its place, with the label "qualifications not read". Then wait for the user to pick which ones to draft or send. Sending goes through the `sending` skill, one numbered item at a time.
