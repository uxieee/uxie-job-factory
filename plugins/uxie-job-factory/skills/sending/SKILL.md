---
name: sending
description: Use when anything is about to leave the user's account on Upwork or OnlineJobs, such as a proposal, invite answer, message, upload, meeting, milestone, profile write or OnlineJobs application, or when a send failed or is unconfirmed.
---

# Sending

## Load first

Read these before anything else, in this order:

1. `${CLAUDE_PLUGIN_ROOT}/rules/untrusted-input.md`
2. `${CLAUDE_PLUGIN_ROOT}/rules/sending-upwork.md`
3. `${CLAUDE_PLUGIN_ROOT}/reference/upwork-send-steps.md` (Upwork proposals and invites)
4. `${CLAUDE_PLUGIN_ROOT}/rules/ojp-apply.md` (OnlineJobs applications only)

## Commands

Run every command with `PYTHONPATH="${CLAUDE_PLUGIN_ROOT}"` in front. `python3 -m ujf init` prints the data folder as `home`; write input JSON files to its `tmp` folder. Every command prints JSON. If it prints `error`, stop and tell the user.

- `python3 -m ujf draft --json-file <file>` with `{"job_pk": ..., "subject": ..., "text": ..., "grabber": ..., "style": ...}`, plus the optional keys. Drafts are made by the `kiss-writing` or `ojp` skill after the user picks an opening; those skills say what each key holds. `draft` refuses a job with no saved reading or no assigned style, so never draft from here without them. `job_pk` comes from `python3 -m ujf judge record --json-file <file>`.
- `python3 -m ujf await --json-file <file>` with `{"tool": ..., "input": ..., "label": ...}`.
- `python3 -m ujf stuck`
- `python3 -m ujf readback --app <application_id> --found true` or `--found false`
- `python3 -m ujf sent --app <application_id> --site-ref <proposal id or thread hash>`
- `python3 -m ujf sent-check --json-file <file>` with `{"site": ..., "seen": [{"job_id": ..., "site_ref": ...}]}`. It writes nothing.
- `python3 -m ujf outside-sent --json-file <file>` with `{"site": ..., "job_id": ..., "site_ref": ..., "label": ..., "link": ...}`, plus the optional keys below.
- `python3 -m ujf outside-undo --app <application_id>`, to take back a wrong outside record.

## Tools

Upwork tools take `{action, org_uid, params}`. Never add a key of your own to an Upwork or OnlineJobs call.

- Upwork: `manage_proposals`, `confirm_preview`, `get_preview`, `update_profile`, `respond_to_offer`, `manage_meetings`, `submit_milestones`, `boost_profile`, `send_message`, `get_messages`, `start_attachment_upload`, `get_upload_status`, `confirm_attachment_upload`, `list_freelancer_proposals`, `get_freelancer_financials`, `find_jobs`.
- OnlineJobs: `apply_to_job`, `raw_request`, `list_applications`, `get_thread`, `get_job`.

## How the user says yes

1. You show one item in full, with its number.
2. The user types "send N", always with the number. A bare yes approves nothing. Never type, fake or relay it.
3. You make the call. Claude Code shows its own pop-up permission prompt naming the item. The user answers it, and that is the final yes. Never ask or suggest that the user tick "don't ask again" on it, or change permissions to get past it.

Never call `confirm_preview`, or a call that needs `await`, without an item the user approved by number. If a call is denied, do not retry it. Say what was denied and wait.

An approval lasts 15 minutes and covers that exact content. Any change means a new item and a new "send N". Hold one item awaiting a decision at a time.

## Path 1: tools that return a preview

This covers `manage_proposals` (create, accept_invitation, edit, withdraw, decline_invitation, send_proposal), `update_profile` writes, `respond_to_offer` decline and request_changes, `manage_meetings` writes, `submit_milestones` and `boost_profile` writes. Do not use `await` for any of them.

1. For a new proposal or an accepted invitation, make sure the draft exists (run `draft` through the writing skill) before the preview call, so the item links to the draft. The `job_id` you gave `judge record` must be the exact string you pass as `params.job_reference` (the numeric job id). `accept_invitation` takes `invitation_uid` from `list_freelancer_proposals` action `invitations` (not from `list_offers`) and has no `job_reference`, so the item is not linked to its draft. Say so, and say the draft will stay marked drafted.
2. For a new proposal, follow the two previews in the send steps. Only the second one is presented for approval.
3. Call the preview tool. Meeting writes, milestones and boost writes also show a pop-up on this first call; the user answers it.
   - Fixed-price `create` can answer `status: "terms_required"`. That is not a preview and nothing was sent. Ask the user for the estimated duration and the payment mode, check the allowed values with `get_tool_help`, and call `create` again with `estimated_duration` and `payment_mode`. Never pick them yourself.
   - If that preview carries an `ask_user` Dispute Assistance acknowledgement, show its full text to the user and let them answer it before you ask for "send N".
4. The hook reports the item number and preview id. Show only the last 6 characters of that id, here and everywhere you talk to the user. Never show the full preview id; it stays inside the tool calls. Show the whole stored preview (use `get_preview` if the result is not complete): letter, bid and fee, boost, each attachment, highlights, Connects cost and balance, or the full text of whatever else will happen. Head it like this: `Item 41 · preview ...<last 6 characters>`.
5. Tell the user: "The pop-up will name the same item and the same last 6 characters. If they differ, click No." Then ask for "send N" with that number and stop.
6. After the approval is recorded, call `confirm_preview` with the full `preview_id` in `params`, and the `type` the preview names.

If a call in this list returns no preview id, no item is saved. It may already have taken effect (the pop-up on that call was the yes), so check on Upwork and do not repeat it.

Warnings to say before the item: withdrawing does not return Connects and blocks re-applying to a boosted job; declining an invitation notifies the client; a meeting cancel reason is shown to the other person, so use the user's own words.

## `acknowledge_policy`

`acknowledge_policy` is a direct call on `manage_proposals`: no params, no preview, no item and no `await`. Show the user the disintermediation policy text first, and call it only after they have read it and say they understand it. The pop-up on that call is the yes. If it errored or the result is unclear, check before you call it again.

## Path 2: direct sends with `await`

Use `await` only for `send_message`, `start_attachment_upload`, `confirm_attachment_upload`, OnlineJobs `apply_to_job` and OnlineJobs `raw_request` writes.

1. Build the exact input you will call the tool with. For Upwork that is the live `{action, org_uid, params}` object. For `send_message` action `send`, the message text goes in `params.message`. For an OnlineJobs application it is the tool's own arguments; make sure the draft exists, then call `apply_to_job` without confirm to see its preview.
2. Write `{"tool": "<tool name>", "input": <that object>, "label": "<what will be sent, to whom>"}` to a file in `tmp` and run `await`. It prints the item `number`.
3. Show the exact text or file name, headed `Item N`. The pop-up shows the same item number and the fields being sent. If they differ, the user clicks No. Ask for "send N" and stop.
4. Call the tool with input identical to the file, every key and every character (for `apply_to_job`, the same input plus `confirm:true`). Anything different is blocked.

Scan every outgoing Upwork message for contact details, outside links and free-work offers before step 2. Uploads are permanent once confirmed, so say that. Never use `raw_request` to get around a gated tool.

## After a send, and failures

Run `python3 -m ujf stuck` after any send that errored, timed out or looked odd, and at the start of every command. For each row:

1. Look for it on the site. Upwork: `list_freelancer_proposals` and the Connects history from `get_freelancer_financials` action `connects_balance`. OnlineJobs: `list_applications`.
2. Run `readback --app <id> --found true` or `--found false`.
3. If it was not found, the state stays unknown, because lists can lag. Check a second time, later in the run, adding `applied` on `find_jobs` action `get` (Upwork) or `applyState` on `get_job` (OnlineJobs). Run `readback` again with what you saw. Only two empty checks make it failed.
4. Tell the user the state. A failed application is sent again only with a new preview or item and a new "send N".

- OnlineJobs `PARTIAL_SEND` means unknown. Never send that job again until the read-back is done.
- `send_message` timeout: read the room with `get_messages` before offering to resend.
- A rate-limit message: stop the run and say when it can resume. The one exception is the end-of-run `save_job` batch in the `job-judging` skill, which waits and carries on.
- An expired preview: make a new one. Never confirm a stale id.

After a confirmed proposal, read it back with `list_freelancer_proposals` action `get` and report the stored `terms.connectsBid`.

## Recording a confirmed send

Every send the site confirms is recorded with `python3 -m ujf sent --app <application_id> --site-ref <proposal id or thread hash>`, whether or not the hooks ran:

- Upwork: after `confirm_preview`, when `list_freelancer_proposals` action `get` shows the proposal, pass its proposal id.
- OnlineJobs: when the `apply_to_job` result is verified (the new thread is in the sent list), pass its thread hash.

`ujf sent` refuses an unknown row. When a send was unclear and a later read-back proves it, run `readback --app <id> --found true` instead.

If the user sent an older, retired draft rather than the current one, re-draft that exact text first with `draft`, then run `ujf sent` on the new row.

## Sends made outside the plugin

The user sometimes applies by hand on the site, or with another tool. `/check-jobs` looks for these on every run.

1. Read the site's own list of sent proposals: `list_freelancer_proposals` action `list` on Upwork, `list_applications` on OnlineJobs in connected mode. Take the fields exactly:
   - Upwork: the rows are `data.vendorProposals.edges[].node`. `site_ref` is `node.id`, the proposal id. `job_id` is `node.marketplaceJobPosting.id`, the numeric job id. `link` is `node.marketplaceJobPosting.url`. The default list is the submitted proposals. Follow `pageInfo.hasNextPage` until there are no more pages.
   - OnlineJobs: the rows are `applications[]`, one per job. `job_id` is `jobId`, a number. `site_ref` is `threadHashId`. `pointsSpent` is the cost in Apply Points. With no `page` the tool walks every page; if `complete` is false, say the list was cut short.
2. Run `sent-check` with that list. `site` is `upwork` or `ojp`. It prints `tracked`, a count, and `untracked`, a list. An entry is tracked when a sent application exists for that job, or one already holds that `site_ref`. An Upwork job id matches in any spelling, so old history saved as `~01...` or `~02...` matches the number.
3. For each untracked one, read it on the site (`list_freelancer_proposals` action `get` on Upwork; `get_thread` with the `threadHashId` on OnlineJobs, where the user's own first message holds the letter in `body` and the sent time in `created`) and tell the user what you found. If there are more than a few, say how many and ask before reading them all.
4. Record it with `outside-sent`. Required: `site`, `job_id`, `site_ref` and `label`, your own short description, never the post's title or text. On Upwork `link` is required too. Add what you have of `sent_at` (the ISO time the site gives), `bid` and `cost` (JSON numbers), `cost_unit` (`connects` or `ap`), `text` (the letter as sent) and `sent_by` (such as "by hand" or "another tool"; ask the user if you do not know).

Swapped ids are refused. The link must hold the job id, an OnlineJobs `job_id` must be a number, and an id that is already on file as the other kind is refused. If that happens, read the fields again. Do not retry with the two swapped by guess.

What `outside-sent` does:

- It records what already happened. It sends nothing, needs no "send N", and touches no waiting item and no other application.
- The new application is sent from the start, with the `site_ref`, the sent time, the letter, and a note that it was sent outside the plugin. A job the plugin never judged gets a row with no call. A job row that is already there is not changed.
- It counts as a real send on the scoreboard. Record later stages on it with `ujf event`, like any other application.
- No style was assigned, so it takes no style slot and stays out of the style comparison.
- Running it again with the same `site_ref` changes nothing. A job that already has a sent application is not given a second one.
- If it prints `draft`, the job still has an unsent draft, which was left as it is. Tell the user. With their yes, mark it dead with `python3 -m ujf event --app <id> --stage dead --source user`.
- If it refuses because an application for that job is unconfirmed, that send is most likely the one on the site. Finish its read-back with `readback` first.
- If it refuses because an application for that job failed its read-back, the list most likely lagged and the send is the plugin's own. Save the letter again with `draft`, which brings the failed row back, then run `ujf sent` on it, so its style counts. Only if the user says they sent a different letter by hand, mark the failed one dead and run `outside-sent` again.

A wrong outside record is taken back with `python3 -m ujf outside-undo --app <application_id>`. It removes only a row that `outside-sent` made, with its sent event. The job row goes too only when that same record made it and nothing else has used it since. A record with a later stage on it is a real send and is kept. So is one that carries a note or edit the user made on the page: removing it would leave that edit pointing at another application. To clear such a record by hand, mark it dead with `python3 -m ujf event --app <id> --stage dead --source user`, and ask the user to say in its note that it was recorded by mistake. Tell the user before you undo one.

A job has one sent application. `ujf sent` and `paste-sent` both refuse a draft whose job already has one, and name it.

Old imported history can hold an Upwork job under a `~01` id made of letters and digits. That id cannot be turned into the number, so the send shows as untracked on every run. Fix it once, after the user confirms it is the same send. Find the imported row's `application_id` with `python3 -m ujf export --out <file in tmp>`, which lists it beside the job's link, and delete the file. Then run `python3 -m ujf sent --app <application_id> --site-ref <proposal id>`. The row now holds the proposal id and is tracked from then on. Do not record it with `outside-sent`.

If the letter that went out is the plugin's own current draft, pasted by hand, it is not an outside send. Record it with `python3 -m ujf sent --app <application_id> --site-ref <proposal id or thread hash>` instead, so its style counts.

## Stop points

- After showing an item: stop and wait for "send N".
- After a denied pop-up or a blocked call: stop and report it.
- When a row is unknown: stop sending that job until the read-back is finished.
- On a rate limit: stop the run (except that `save_job` batch).

Not available through the tools: accepting an offer, funding, approving payment, profile boost and the availability badge. Give the user the upwork.com link. The Upwork AI interview is never started by the plugin; the user does it.
