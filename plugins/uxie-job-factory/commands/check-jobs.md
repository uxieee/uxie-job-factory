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
3. **New searches:** terms from `settings get search_terms`, as many as `settings get terms_per_run`, plus one `smart_search` most_recent page (never best_match in its place). Open at most `settings get opens_per_run` jobs.

Save wait and park jobs and hide skips and scams in one batch at the end, as the `job-judging` skill says.

## Results

Show Upwork jobs in two groups, newest first in each: **Posted under an hour**, then **Good, but over an hour old**. Start each job line with its age, such as "12 min", "3 h" or "2 d", from the search row's `published_date` against the current UTC time (`date -u`). A saved job or invite with no search row this run shows "age unknown" and goes in the older group. If nothing was posted under an hour ago, say so at the top. Skips and scams sit in their age group with their call. The group never changes a job's call. OnlineJobs results keep their usual order, because OnlineJobs shows only the last bump date.

Give each job its call with reasons. For those worth sending, show 2 or 3 openings each, as the writing skill says, numbered by job and opening, with your pick marked. One reply covers the whole run, such as "job 1: opening 2, job 2: opening 1, job 3: none, too stiff". Then record the openings and draft. If the user will not send a job, judge it again with `call` `skip` (or mark its draft dead) so it frees its style slot, and tell them so.

The user says which to send, and nothing is sent without that. Then take them one at a time: final preview with letter, bid, boost, and Connects or Apply Points, wait for "send N", then the pop-up.
