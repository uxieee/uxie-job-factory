---
description: Keyword research from real job posts, then a new title, overview and skills.
argument-hint: "[upwork|ojp]"
---

# /fix-profile

## First

Run every `ujf` command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

1. `python3 -m ujf prune`. If it prints "Run /job-setup first", tell the user to run `/job-setup` and stop.
2. `python3 -m ujf stuck`. If any row is listed, finish its read-back with the `sending` skill before anything else.

Use the `profile` skill, fix part. Arguments: $ARGUMENTS

- `upwork` or `ojp` picks one site. With no word, ask which one first.
- Keyword research from real job posts comes before any new wording.
- Respect pacing. Before new wording, run `python3 -m ujf profile-change list --site <upwork|ojp>` (newest first) and pace from its dates: a title gets 2 to 3 weeks before it is judged, and skills change 1 to 3 a week. Say each date you used. If it is too soon, say so and hold that field. Ask the user only when the list has no date for that field.
- **Upwork:** show old and new text. Each write goes through the `sending` skill: preview, numbered item, "send N", then the pop-up.
- **OnlineJobs:** give all the new text in one batch to paste in one sitting.
- Every profile write is followed by a log: once the change is confirmed on Upwork, or the user says they pasted it on OnlineJobs, run `python3 -m ujf profile-change --site <upwork|ojp> --field <field>`, one run per field.

End with a to-do list of what only the user can change.
