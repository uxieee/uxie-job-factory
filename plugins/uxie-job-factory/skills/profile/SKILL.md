---
name: profile
description: Use when auditing or rewriting an Upwork or OnlineJobs profile, doing keyword research, or building the user's search terms.
---

# Profile

## Load first

1. `${CLAUDE_PLUGIN_ROOT}/rules/untrusted-input.md`
2. `${CLAUDE_PLUGIN_ROOT}/rules/profile-upwork.md`
3. `${CLAUDE_PLUGIN_ROOT}/rules/keyword-research.md`
4. `${CLAUDE_PLUGIN_ROOT}/rules/ojp-profile.md` (OnlineJobs only)

## Commands

Run with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

- `python3 -m ujf settings get search_terms` and `python3 -m ujf settings set search_terms --json-file <file>`. The file holds the JSON value itself, here a list of strings.
- `python3 -m ujf worksheet list` and `python3 -m ujf proof list` for what the user told you at setup. New answers go in with `python3 -m ujf worksheet set --json-file <file>`.
- `python3 -m ujf proof remove --id <id>` drops a duplicate or wrong proof point. Ask the user first.
- `python3 -m ujf keywords list`, and `python3 -m ujf keywords add --json-file <file>` with `phrase`, `count`, `source`, `note`, to keep the word bank.
- `python3 -m ujf profile-change list --site <upwork|ojp>` for the dates of past changes, newest first.
- Every profile write is followed by `python3 -m ujf profile-change --site <upwork|ojp> --field <field>`, once the write is confirmed on Upwork or the user says they pasted it on OnlineJobs. Use one run per field, with the names `title`, `overview`, `skills` or `rate`, or a short name for anything else.

## Tools

Upwork tools take `{action, org_uid, params}`.

- `get_profile` action `get`
- `find_jobs` action `search` with `include_full_details`
- `find_freelancers` actions `search` and `get_profile` for competitor titles and rates (works from a freelancer account; if it is refused, say so and go on)
- `update_profile`, for example `update_title`, `update_overview`, `set_skills`
- `confirm_preview`, only through the `sending` skill

## Audit (read only)

Read the profile live. For OnlineJobs read the public link or a paste. Report pass or fail for each item with the fix: photo, title, overview, skills, portfolio, rate, video and everything else. You cannot see the photo or page layout unless the user shows them, so ask instead of guessing.

## Fix

1. Start from the user's worksheet answers and proof. Without them, ask; do not write a title from a niche label alone.
2. Collect words from real job posts and count them yourself. Test them. Include "use for wording" jobs from this session.
3. Respect pacing from the logged dates: run `python3 -m ujf profile-change list --site <upwork|ojp>`. A title gets 2 to 3 weeks before it is judged, and skills change 1 to 3 a week. Say each date you used. If it is too soon, say so and hold that field. Ask the user only when the list has no date for that field.
4. Write the title (at most 70 characters), the overview (at most 5000, no links or bare domains, which the live tool rejects) and the skills. `set_skills` replaces the whole set (at most 20), so read the current skills first and send the full list.
5. Check skill names with an unconfirmed `update_profile` preview: rejected names come back.
6. Save the final search words with `settings set search_terms`.
7. Writes go one at a time through the `sending` skill. Confirmed changes are paced at 4 a minute and 15 an hour, so on a rate limit say how long to wait and which writes are left. For OnlineJobs, give all the text in one batch to paste.
8. End with a to-do list of what only the user can change.

## Stop points

- Missing worksheet facts: stop and ask.
- Before any write: show the old and new text and wait for the user to agree on the wording.
- Each write: a numbered item, then "send N", then the pop-up.
