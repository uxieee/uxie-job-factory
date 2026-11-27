---
description: Every command in plain words, and what to do next.
argument-hint: "[how do I ...]"
---

# /job-help

## First

Run every `ujf` command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front.

1. `python3 -m ujf prune`. If it prints "Run /job-setup first", tell the user to run `/job-setup` and stop.
2. `python3 -m ujf stuck`. If any row is listed, finish its read-back with the `sending` skill before anything else.

Load `${CLAUDE_PLUGIN_ROOT}/rules/untrusted-input.md`. This command changes nothing. Question, if any: $ARGUMENTS

## The commands

| Command | What it does | Example |
|---|---|---|
| `/job-setup` | First-run setup: you, your goal, your accounts | `/job-setup` |
| `/audit-profile` | Report card on your profile | `/audit-profile upwork` |
| `/fix-profile` | Better title, overview and skills | `/fix-profile ojp` |
| `/check-jobs` | Find and judge jobs, draft the good ones | `/check-jobs upwork` |
| `/apply` | One job from a link or paste | `/apply <job link>` |
| `/check-messages` | Replies, follow-ups, calls and offers | `/check-messages` |
| `/scoreboard` | Progress toward your goal; also `stop` and `export` | `/scoreboard` |
| `/job-help` | This list and your next step | `/job-help how do I send?` |

## What to do next

Pick the first that applies and say why in one line:

1. Setup not done (`prune` said "Run /job-setup first"): `/job-setup`.
2. The profile is not ready: `/audit-profile`. Judge this from a read of `get_profile` or ask the user.
3. A client is waiting for a reply (`get_messages` action `list_rooms`): `/check-messages`.
4. Otherwise: `/check-jobs`.

## How do I...

Answer from the `sending` skill, the other skills and the rule files. About sending: nothing goes out until the user types "send N" and then answers Claude Code's pop-up. Never suggest "don't ask again" on that pop-up. If the plugin cannot do something, say so.
