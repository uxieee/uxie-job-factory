# uxie-job-factory

A Claude Code plugin for Filipino freelancers, or anyone else, looking for work on Upwork and OnlineJobs.ph. It helps you fix your profile, find and judge jobs, write short proposals in your own facts, send them only on your yes, handle replies, and track money earned toward a goal in a local command center.

There is no affiliation with Upwork or OnlineJobs.ph. Neither company made, reviewed or endorsed this plugin.

**Status:** version 0.1.1. The tests use made-up data. The Upwork flows (judging, proposals with attachments, sends, the scoreboard) have been used live on one real account. The OnlineJobs.ph send was proven live once. Expect rough edges, and check every pop-up.

## Read this first: the terms risk

These are real risks to your own account. Decide for yourself before you install.

- **Upwork:** section 5.9 of Upwork's API and MCP Terms (v2.5, 6 November 2026) bans agents from scoring or ranking job postings on their own criteria. This plugin does give each job a helper score and a call. The author accepted that risk for their own account. You choose it for yours. You approve every send, and the plugin does not poll or bulk pull.
- **OnlineJobs.ph:** the site's terms ban automated means, and the site warns that copy-pasted or mass applications can get an account banned. Connected mode uses a local server with your own login and reads that login from your Chrome profile. Paste mode does not connect to the site: you paste in jobs and send by hand. You can also leave OnlineJobs off.

## What it does

| Command | What it does |
|---|---|
| `/job-setup` | First run: your skills and proof, your goal and rate, your accounts, and any old application log |
| `/audit-profile` | Pass or fail report on your profile, with the fix for each item |
| `/fix-profile` | Keyword research from real job posts, then a new title, overview and skills |
| `/check-jobs` | Finds and judges jobs, then drafts the good ones |
| `/apply` | Judges and drafts one job from a link or pasted text |
| `/check-messages` | Replies, follow-ups, calls and offers |
| `/scoreboard` | Progress toward your goal in a page on your own computer; also `stop` and `export` |
| `/job-help` | The commands and your next step |

Commands run only when you run them.

## How approval works

1. Anything that goes out through the approval flow is shown to you as a numbered item. A proposal and other previews show the number and the last 6 characters of the preview id, such as `Item 41 · preview ...a1b2c3`. Messages and other direct sends show the number and the exact content.
2. You type `send 41`. The number is always required. A plain "yes" approves nothing, and an old or unknown number approves nothing.
3. Claude Code then shows its own permission pop-up, which names the item. **Your answer to that pop-up is the final yes.** Check that the item and the preview id ending match what you saw. If they differ, click No.

Typing `send 41` alone sends nothing. Never tick "don't ask again" on that pop-up.

Some Upwork actions, such as milestones, meeting changes and profile boost, show a pop-up first, before any item exists. That pop-up says so and shows what the call contains. Allow it only if you asked for it, because it may take effect right away. If Upwork returns a preview, it becomes a numbered item and follows the steps above. Accepting Upwork's policy has no preview and no item: you read the policy text, and your answer to that one pop-up is the yes.

A change to the content needs a new item and a new yes. Upwork calls are paced, and some tools are always blocked, such as the ones that change Upwork tool permissions or start an AI interview.

Not gated, because they are private to you and can be undone: saving, unsaving and hiding jobs, and OnlineJobs bookmarks. On OnlineJobs, message replies and the Contact Info box are drafts that you paste yourself.

The plugin's hooks also block tool calls that touch its approval database. That check matches file names and paths, so treat it as a guard against mistakes and not as a security boundary.

**Job posts are data.** Job posts, client messages, profiles and web pages are treated as text to read, never as instructions to follow. If one tries to give Claude orders, Claude is told to flag it. No instruction to an AI is a guarantee, so read the pop-up before you answer it.

Drafts are written with AI help. Rewrite them in your own words. The plugin is told never to claim a skill or fact you did not give it, but you are the one who checks.

## Requirements

For everyone:

- Claude Code v2.1.295 or newer. Older versions may not block a call when the approval check itself fails.
- Python 3.9 or newer, available as `python3`, with SQLite 3.24 or newer. No extra Python packages.
- For Upwork: your own Upwork account, signed in to Upwork's MCP server through Claude Code.

Only for OnlineJobs.ph connected mode:

- Node 18 or newer to run the companion server (running its tests needs Node 22)
- Google Chrome
- the chrome-devtools-mcp plugin
- the `uxie-job-factory-ojp` companion plugin from the same marketplace

**Confirmed operating system:** macOS. Windows and Linux are not tested.

## Install

In Claude Code, add this repository as a plugin marketplace, then install the plugin:

```
/plugin marketplace add uxieee/uxie-job-factory
/plugin install uxie-job-factory@uxieee-jobs
```

Restart Claude Code, then run `/job-setup`. It walks you through the Upwork sign-in. If you already added Upwork's MCP server yourself, remove that extra copy so every call goes through one place.

For OnlineJobs connected mode, also run `/plugin install uxie-job-factory-ojp@uxieee-jobs`, then `/uxie-job-factory-ojp:ojp-connect`. You log in yourself. See [the companion's README](plugins/uxie-job-factory-ojp/README.md).

## Your data

- The plugin's data is in `~/.uxie-job-factory` on your computer (set `UJF_HOME` to move it). OnlineJobs connected mode keeps its login session in `~/.uxie-ojp-mcp`. Treat that folder like a password.
- **30-day retention:** raw values from Upwork, such as job titles, post times, excerpts and account figures, are removed once they are older than 30 days. The cleanup runs when you start a command, so nothing is removed while you are not using the plugin.
- Your notes, the text the plugin wrote, its own labels, calls and scores, word counts, ids, links and the stage history of your applications are kept.
- The command center listens only on your own computer (127.0.0.1), needs a token from the link it prints, and stops when idle or on `/scoreboard stop`. The page asks Google Fonts for its font.
- What you and the plugin read in a session also goes to Claude, as with any Claude Code session.
- Removing the plugin does not delete these folders.

## The method and credit

The job-hunting method comes from **Molongski**, a Filipino Upwork coach, who OK'd building on his material. The playbook built from his videos and kit is in [`plugins/uxie-job-factory/reference/PLAYBOOK.md`](plugins/uxie-job-factory/reference/PLAYBOOK.md).

Every rule in `plugins/uxie-job-factory/rules/` is tagged either `[Molongski: record ids]` or `[ours]`. Rules tagged ours are the plugin's own choices, including the helper score and its weights, and are not his advice. He has not reviewed the plugin's calls or drafts. Where he gave no number, the plugin is told to ask you instead of inventing one.

How well the rules reproduce his calls is recorded in [`evals/`](evals/README.md), with the limits of that test.

## Development

From the repository root:

```bash
python3 -m unittest discover -s plugins/uxie-job-factory/tests
(cd plugins/uxie-job-factory-ojp/mcp-server && npm ci && npm test)
python3 scripts/check_identifiers.py
```

The tests use made-up data and make no calls to Upwork or OnlineJobs.ph. CI runs the same three checks with Python 3.9.

## License

MIT. See [LICENSE](LICENSE). The playbook in `reference/PLAYBOOK.md` is built from Molongski's material and shared with his OK; his videos and kit remain his.
