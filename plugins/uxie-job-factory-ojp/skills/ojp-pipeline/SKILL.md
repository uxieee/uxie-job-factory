---
name: ojp-pipeline
description: Walk an OnlineJobs.ph job hunt end to end with the ojp tools - find new and matching jobs, inspect and vet them, draft for the ones the user picks, and submit only on their word. Use when the user says "find me jobs on OJP", "anything new on OJP", "apply to this", "check my OJP replies", or pastes an onlinejobs.ph URL.
---

# OJP pipeline

Seven steps. Nothing is sent without the user's word for a specific job.

1. **Search.** `search_jobs` with `skill_ids` (find ids with `list_skills`; ids are AND, so run unrelated
   skills separately) or `list_new_jobs` for everything since last time. Keyword search is a lossy
   fallback; say so if you use it.
2. **List.** Show id, title, type, posted, salary, skills. Note `capped:true`: narrow, don't page past 10.
3. **Inspect.** `get_job` with `include_reports:true`. Flag: `applyState` (only `open` can be applied to;
   `closed` and `applied` are skips), reports, employer age and post count, pay against the user's floor,
   and any subject-line token or numbered questions in the description.
4. **Decide.** The user decides. Offer `bookmark_job` for maybes.
5. **Draft.** Use only facts the user has given you about themselves. Follow every instruction in the post.
6. **Points.** Default is 1. Spend more only when the user asks. Confirm the balance with `get_apply_points`.
7. **Submit.** `apply_to_job` WITHOUT confirm, show the preview (its subject and message are the exact
   text that goes on the wire), then on the user's word for that job, call it WITH `confirm:true`.
   - **`PARTIAL_SEND` is not a failure - never retry it.** The send POST was already issued and the
     read-back could not prove a new thread, so the employer may already have the message. Retrying
     messages them twice. Read `list_applications` / `get_thread`, tell the user what you found, and let
     them decide. Do not call `apply_to_job` for that job again.
   - `ALREADY_APPLIED` and `JOB_CLOSED` are the opposite: nothing was sent and nothing can be. Move on.

After: `list_applications` shows `hasUnread`; `get_thread` reads the reply. Session errors: run
`/uxie-job-factory-ojp:ojp-connect` yourself once, then retry.
