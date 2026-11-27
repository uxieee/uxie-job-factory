# Upwork sending steps

Adapted from the tested steps of the previous application skill and updated to today's tool names (QA rows 19 to 22 of the capability assessment). These steps are **to be rechecked live** at the live-recheck task. Every outward call here is guarded by the plugin's hooks and needs the user's yes on that exact item.

## New proposal

1. Check for an existing invite or proposal first. Read `list_freelancer_proposals action=invitations`, then page `action=list` (its `status` filter is now documented as working, to be rechecked live, so still read each row's own status). If an invite exists, use the invitation path below. `manage_proposals create` on an invited or already-applied job is rejected (VJ-JA-10).
2. Gather files first. Run any upload (`start_attachment_upload`, then `get_upload_status`) before the first preview. A proposal or invitation upload is kept on upload and needs no `confirm_attachment_upload` (confirming has no effect; documented, to be rechecked live). Only message, offer and milestone fallback uploads need it, after the user's yes, because a confirmed file cannot be deleted through the API. An upload session lasts about 30 minutes, a preview about 15, so an upload started after the preview can outlive it. If `get_upload_status` says ok, carry on.
3. Preview 1: `manage_proposals action=create` with `job_reference` (the numeric id, not the ciphertext id), `cover_letter` and `charged_amount`. Nothing is sent. On a fixed-price job it can first answer `status: "terms_required"`: ask the user for the estimated duration and the payment mode, then call again with `estimated_duration` and `payment_mode`. It reveals the boost block, structured screening questions and unmet preferred qualifications. Never present it for approval.
4. Answer the structured screening questions into `answers`. Questions written in the job description are answered in the letter, once.
5. Decide the boost: always a recommendation, either a number or "no boost". The default is "no boost" while the profile is not ready or has no reviews (our inference). Never exceed `boost.max_boost_connects` as the preview returns it. A boost can be added later with `edit` if the proposal sits unread.
6. Offer highlights from `list_freelancer_proposals action=list_highlights` (certificates, portfolio projects and past contracts). The cap is 4 in total, counting certificates and projects together. Count before preview 2, because a fifth item passes the previews and then drops every attachment at confirm. Attach by id. Do not paste titles into the letter.
7. Preview 2: `manage_proposals action=create` again with every approved parameter (`answers`, `boost_connects`, `attachments`, `certificate_ids`, `portfolio_project_ids`). Everything must be set at create, because `confirm_preview` runs only the stored params.
8. Present the stored preview from `params`, not `review_fields`. Show the letter, bid and the fee, the boost number, any `ask_user` Dispute Assistance acknowledgement in full (the user must see it before "send N"), each attachment named, "N of 4" highlights, `connects_cost` and `connects_balance`. Never hold two previews awaiting a decision, and never confirm a `preview_id` older than the last create.
9. After the user's yes, `confirm_preview type='proposal'` with preview 2's `preview_id`.
10. Read back with `list_freelancer_proposals action=get` and report `terms.connectsBid` as stored. If confirm errors or times out, the state is unknown: read back first (proposals and Connects history), then check `applied` on `find_jobs get`, and only then call it failed.

## Accepting an invitation

1. Use `manage_proposals action=accept_invitation` with `invitation_uid` (from `list_freelancer_proposals action=invitations`, not `list_offers`; there is no `job_reference`, so the item is not linked to its draft), `cover_letter`, `bid` and the approved `attachments` and `answers`. It costs no Connects and has no boost block.
2. Show the preview in full, then after the user's yes `confirm_preview type='proposal_accept_invitation'`.

## Other rules

- Show only the last 6 characters of a preview id to the user.
- An expired preview, or any change to letter, bid or boost, needs a fresh preview and a fresh yes.
- A preview lasts about 15 minutes. Re-create it if it expires while waiting.
- Outside a preview, read the Connects balance with `get_freelancer_financials action=connects_balance`. Every create preview also shows `connects_balance`.
- On the boost path, a zero Connects balance read from a missing field is not a real zero. A missing field is unknown, never zero.
- `edit` changes the cover letter, rate, attachments, highlights and answers of a sent proposal, and can add a boost, so on paper a dropped attachment set can be replaced (the 4 highlight cap still holds). It needs one live preview test before the plugin relies on it.
- Withdrawing does not return Connects and blocks re-applying to a boosted job.
- Send nothing with a contact detail, an outside link or a free-work offer.
