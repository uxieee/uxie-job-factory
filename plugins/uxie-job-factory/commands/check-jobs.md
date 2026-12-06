---
description: Re-check saved jobs, review invites and search for new ones, with a call and a draft for each.
argument-hint: "[upwork|ojp]"
---

# /check-jobs

## First

Run every `ujf` command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

1. `python3 -m ujf prune`. If it prints "Run /job-setup first", tell the user to run `/job-setup` and stop.
2. `python3 -m ujf stuck`. If any row is listed, finish its read-back with the `sending` skill before anything else.

Use the `job-judging` skill for Upwork, the `ojp` skill for OnlineJobs, the `kiss-writing` skill for drafts and the `sending` skill for sends. Arguments: $ARGUMENTS

## Which sites

The word `upwork` or `ojp` narrows the run to that site. With no word, run both when both are set up. OnlineJobs is searched only when `python3 -m ujf settings get ojp_mode` says `connected`. In paste mode, say they can paste a job into `/apply`.

## Order

1. **Saved jobs:** `find_saved_jobs`, re-read those that may have moved, judge them again. OnlineJobs: `list_bookmarks`.
2. **Invites:** `list_freelancer_proposals` action `invitations`.
3. **New searches:** terms from `settings get search_terms`, as many as `settings get terms_per_run`, plus one `smart_search` most_recent page (never best_match in its place). Open at most `settings get opens_per_run` jobs, in this order: jobs posted under an hour that pass the filter lines, then jobs noted as "qualifications not read" that are still under a day old, then the rest.

Save wait and park jobs and hide skips and scams in one batch at the end, as the `job-judging` skill says.

## Sends made outside the plugin

The user sometimes applies by hand on the site, or with another tool. Catch those on every run, for each site in the run:

1. Read the site's own list of sent proposals: `list_freelancer_proposals` action `list` on Upwork, and `list_applications` on OnlineJobs in connected mode.
   - Upwork: the rows are `data.vendorProposals.edges[].node`. `site_ref` is `node.id`, the proposal id. `job_id` is `node.marketplaceJobPosting.id`, the numeric job id. The link is `node.marketplaceJobPosting.url`. The default list is the submitted proposals. Follow `pageInfo.hasNextPage` until there are no more pages.
   - OnlineJobs: the rows are `applications[]`, one per job. `job_id` is `jobId`, a number. `site_ref` is `threadHashId`. With no `page` the tool walks every page; if `complete` is false, say the list was cut short.
2. Write `{"site": "upwork", "seen": [{"job_id": "<job id>", "site_ref": "<proposal id>"}]}` to a file (on OnlineJobs, `"site": "ojp"` and the thread hash as `site_ref`) and run `python3 -m ujf sent-check --json-file <file>`. It writes nothing. It prints how many are `tracked`, and the `untracked` ones. Never put a proposal id or thread hash in `job_id`: ids that look swapped are refused.
3. For each untracked one: read it on the site, tell the user what you found, and record it with `python3 -m ujf outside-sent --json-file <file>`, as the `sending` skill says. If there are more than a few, say how many and ask before reading them all.

In paste mode OnlineJobs has no list to read, so say that this check was skipped there.

## Results

Show Upwork jobs in two groups, newest first in each: **Posted under an hour**, then **Good, but over an hour old**. Start each job line with its age, such as "12 min", "3 h" or "2 d", from the search row's `published_date` against the current UTC time (`date -u`). A saved job or invite with no search row this run shows "age unknown" and goes in the older group. If nothing was posted under an hour ago, say so at the top. Skips and scams sit in their age group with their call. The group never changes a job's call. OnlineJobs results keep their usual order, because OnlineJobs shows only the last bump date.

If `python3 -m ujf settings get job_filters` holds any lines, they order the jobs inside each age group: jobs that pass every line come first, then jobs that miss any, newest first in each part. Beside each job, name the lines it misses. A line that cannot be checked, because the tools did not return that value, shows as "unknown" and is never counted as a miss. The lines are the user's own. They only order the results: they never reject a job, never change its call, and never narrow, skip or shorten a search. With no lines saved, nothing changes. On OnlineJobs the same lines apply where the site shows the value, and jobs with no misses come first.

Read each job's `preferred_qualifications` with `find_jobs` action `get` before showing it as `submit_now`, and list each unmet one beside the job. An unmet one is never an automatic no. If the `opens_per_run` cap or `JOB_BROWSE_COOLDOWN` stopped the read, the job says "qualifications not read". Only the label changes: the job keeps its call and its normal place in the order, with the passing jobs if it passes every filter line. Tell the user to open the job page, or that the next run opens it early.

Give each job its call with reasons. For those worth sending, show 2 or 3 openings each, as the writing skill says, numbered by job and opening, with your pick marked. One reply covers the whole run, such as "job 1: opening 2, job 2: opening 1, job 3: none, too stiff". Then record the openings and draft. If the user will not send a job, judge it again with `call` `skip` (or mark its draft dead) so it frees its style slot, and tell them so.

The user says which to send, and nothing is sent without that. Then take them one at a time: final preview with letter, bid, boost, and Connects or Apply Points, wait for "send N", then the pop-up.
