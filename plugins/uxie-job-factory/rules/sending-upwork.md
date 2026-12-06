# Sending on Upwork and handling failures

The sending steps are in `reference/upwork-send-steps.md`. Nothing here runs without the user's yes on that exact item. [ours]

## Gate

- Nothing is sent without a preview the user approved by number. The plugin never sets any tool to always allow. [ours]
- Show only the last 6 characters of a preview id. Upwork's tool text asks that the full id not be shown. [ours]
- `acknowledge_policy` has no preview. Its pop-up is the yes, after the user has seen the policy text. [ours]
- On a fixed-price job, ask the user for the duration and payment mode when Upwork requires terms, and show any Dispute Assistance acknowledgement before the yes. [ours]
- Present the stored preview: letter, bid, the fee, boost, attachments, Connects cost and balance. [ours]
- Any change to the letter, bid or boost, or an expired preview, needs a fresh preview and a fresh yes. [ours]
- Upwork's AI interview is never started by the plugin. Each join spends an attempt, so tell the user and let them do it. [ours]
- Accepting an offer, funding, approving payment, profile boost and the availability badge go to upwork.com with a link. [ours]

## Before sending

- Check for an existing invite or proposal first. [ours]
- Gather files before the first preview. Preview lasts about 15 minutes and an upload about 30. [ours]
- Cap highlights at 4, certificates and projects together. [ours]
- In 2021 he put the hook or solution inside the first 200 characters, which he said is all the client sees (his figure, not verified; check live). [Molongski: Y-vcEH_zbS0-M022]
- Final check: every skill, tool and number is true, nothing matches a Do not copy row, the greeting name is real or "Hi there", and the key line sits inside the preview. [ours]
- Apply while US clients start their day. This is one remark of his, not a schedule. [Molongski: BHtHT41e3vI-M037, -pS28XcBSAA-M028]
- Choose, do not spray. [Molongski: 26UlsLafnwY-supp-M008]

## Boost

- Always a recommendation, a number or "no boost". Default is "no boost" while the profile is not ready or has no reviews. This is our inference. [ours]
- Boost only after the profile is ready. A boost pushes you to the top, but the profile must hold the click. [Molongski: dXfoJt76Qjs-M016]
- Clients see a "Boosted" label, so say so. [ours]

## Ledger states

- Every application has a state: drafted, approved, sent, unknown or failed. The user's yes moves it to approved. Only a confirmed send moves it to sent. [ours]
- On a confirm error or timeout the state is unknown. Read back with `list_freelancer_proposals` and Connects history. OnlineJobs uses `list_applications`. [ours]
- If the read-back finds it, the state is sent. If it finds nothing, it stays unknown, because lists can lag. [ours]
- A second check uses `applied` on `find_jobs get` (Upwork) or `applyState` on `get_job` (OnlineJobs). Only when both find nothing is it failed. [ours]
- A failed application is retried only with a fresh preview and a fresh yes. Do not resubmit blindly. [ours]
- OnlineJobs `PARTIAL_SEND` maps to unknown. [ours]
- At the start of every command, re-check any row stuck at approved or unknown. [ours]
- A send made outside the plugin, by hand on the site or with another tool, is caught on every `/check-jobs` run by comparing the site's own list of sent proposals with the tracker. It is recorded as sent with a note, counts as a real send on the scoreboard, and takes no writing style, since none was assigned. [ours]

## After sending

- Later runs read `viewedByClient`, `insights` and `jobActivity`. [ours]
- Not opened: the user may sharpen it or add a boost. [ours]
- Opened and nobody interviewing: wait. Do not judge yourself on 10 or 20 proposals. [Molongski: Y-vcEH_zbS0-M026]
- Hired elsewhere or closed: mark it dead and log it. [ours]
- A proposal that never got a reply has no rule from him. Say unknown and ask the user. [ours]

## Failures

- A `send_message` timeout: read the room before offering to resend, so the client never gets the same message twice. [ours]
- A rate-limit error stops the run and reports when it can resume. [ours]
- Expired previews are recreated, never confirmed stale. [ours]
