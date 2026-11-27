---
description: Report card on your whole profile, pass or fail per item with the fix. Changes nothing.
argument-hint: "[upwork|ojp]"
---

# /audit-profile

## First

Run every `ujf` command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

1. `python3 -m ujf prune`. If it prints "Run /job-setup first", tell the user to run `/job-setup` and stop.
2. `python3 -m ujf stuck`. If any row is listed, finish its read-back with the `sending` skill before anything else.

Use the `profile` skill, audit part. Arguments: $ARGUMENTS

- `upwork` or `ojp` picks one site. With no word, audit each site the user uses (`python3 -m ujf settings get ojp_mode`; `none` means Upwork only).
- Read Upwork live. For OnlineJobs read the public profile link or a paste.
- Check every item: photo, title, overview, skills, portfolio, rate, video and everything else. Pass or fail each one, with the fix.
- This command changes nothing. Make no write calls.

End by suggesting `/fix-profile`.
