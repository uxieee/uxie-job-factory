---
description: Replies, follow-ups that are due, budget talk, calls, interview prep and offers.
argument-hint: "[upwork|ojp]"
---

# /check-messages

## First

Run every `ujf` command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

1. `python3 -m ujf prune`. If it prints "Run /job-setup first", tell the user to run `/job-setup` and stop.
2. `python3 -m ujf stuck`. If any row is listed, finish its read-back with the `sending` skill before anything else.

Use the `conversations` skill, and the `sending` skill for anything sent. Arguments: $ARGUMENTS

The word `upwork` or `ojp` narrows the run. With no word, check both sites in use. OnlineJobs threads are read only in connected mode (`python3 -m ujf settings get ojp_mode`); otherwise ask the user to paste the message.

1. Rooms and threads where the client wrote come first.
2. For each: a reply draft. Then follow-ups due after 2 to 3 days of client silence.
3. Budget comes before price. Help book calls, prepare for interviews and sum up offers.
4. Upwork: show the exact text as a numbered item, wait for "send N", then the pop-up. One at a time.
5. OnlineJobs: give the reply text for the user to paste on the site.
