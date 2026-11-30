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

## Stop points

- After showing an item: stop and wait for "send N".
- After a denied pop-up or a blocked call: stop and report it.
- When a row is unknown: stop sending that job until the read-back is finished.
- On a rate limit: stop the run (except that `save_job` batch).

Not available through the tools: accepting an offer, funding, approving payment, profile boost and the availability badge. Give the user the upwork.com link. The Upwork AI interview is never started by the plugin; the user does it.
