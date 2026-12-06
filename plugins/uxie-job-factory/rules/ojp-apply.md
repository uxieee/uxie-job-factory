# OnlineJobs.ph: writing and sending an application

Molongski never wrote, showed or judged an OnlineJobs application. This is our adaptation of his Upwork KISS, and the output says so. He only said his formula carries over, not as an exact copy. [Molongski: gS_77NmeQ5o-M006]

## Facts the writer respects

- The apply form has a required Subject, a required Message, a saved Contact Info box and an Apply Points box. There is no file upload. [ours]
- OnlineJobs warns that copy-pasted mass applying can get an account banned. Fewer, more thoughtful applications get hired. [ours]
- Apply Points: verified accounts get 10 per day, max 60 held. Unverified accounts get none and cannot apply. A blank box costs 1, and with 0 nothing sends. [ours]
- Employers see the count and are told a low-points applicant is probably not a great candidate. [ours]
- The Apply Points amount is the user's policy from `/job-setup`. Never hard-code a number. [ours]
- Sharing contact details is normal on OnlineJobs and not a red flag by itself. Free-plan employers cannot see Contact Info. [ours]
- OnlineJobs has no rule on AI-written applications. Each post sets its own. [ours]

## Voice: his KISS, not a CV

- Write from `kiss-upwork.md`: the reading, both styles and the shared rules apply here too. He only said the formula carries over. [Molongski: gS_77NmeQ5o-M006]
- Each application gets style A or style B, whichever is next in turn for OnlineJobs as the plugin reports it, never chosen by the writer. [ours]
- The preview rules apply to the subject and the first body line. The Upwork preview length and greeting do not carry over as they are. [ours]
- Offer 2 or 3 openings in that style. Here an opening is a subject with its first body line. [ours]

## Where the hook goes

- The subject is the hook, in the job's style and the employer's register, about 60 characters. [ours]
- In style A the subject carries the confident CAPITALS line when it fits in 60 characters, else the first body line does. [ours]
- The subject opens a question or claim that the first body line answers, with no puns and no fake mid-word cuts, such as a subject that runs one letter past 60. Measure it by code. How much of it the employer's inbox shows is not known: the inbox layout is unverified. [ours]
- When the post dictates a subject format, their format wins and the hook moves to the first body line. [ours]
- Otherwise the first body line pays off the subject without repeating it. [ours]
- A code word goes first and plain, exactly as asked, in the place the post names. The hook follows it at once, with no slogan in between. [ours]
- Numbered items the post asks for go below the opener, short, one per line, in the post's order. They never replace the opener. [ours]

## The ten steps

- Step 1, instructions first: subject formats (fill the user's name from settings), opening keywords and last-word codes, numbered items in the post's order, and how to send. Email-routed posts take the address from the user and use 0 points. Posts that ban emailing go through OnlineJobs only. [ours]
- Step 2, truth check: mark each must-have as have, partly or no. Word "partly" as partly. A failed "DO NOT APPLY if" means skip and 0 points. Never claim what the user's facts cannot back. [ours]
- A must-have the user's standing answers cover is a "have", so the fit is full. The letter then says "I can", never wording that implies it was done for a client. [ours]
- Step 3, entry point: one phrase in the employer's exact words. [Molongski: 26UlsLafnwY-M037]
- Step 4, subject: write it as set out in Where the hook goes. [ours]
- Close with "Let's talk." and the first name, and keep to the pain point, KISS style. [Molongski: 26UlsLafnwY-M041]
- Step 5, body: greet with the contact name when the post or the page shows one, else "Hi there". Then the opening in the job's style. Add at most the one fact, with one proof pointer. Each required item goes on its own short line: rate in their currency, availability, links, answers. A last-word code goes last. [ours]
- Step 6, links: standing details live in Contact Info. The one proof link and any link the post asks for go in the body. Resumes, samples and recordings go as view-only links. On last-word posts, warn that Contact Info may be appended after the code word. [ours]
- Step 7, length: no word target. Flag drafts over about 120 words. Emojis are off by default, which is our untested choice. [ours]
- AI may guide, but "more than 60%" of the text should be the user's own. He said this about Upwork proposals. [Molongski: dXfoJt76Qjs-M036]
- Step 8, AI rules: if the post rejects AI-written work, give notes, not a ready draft. Never claim a text was not written with AI. [ours]
- Step 9, points: recommend from the user's policy, quote OnlineJobs' real guidance, never blank. [ours]
- Step 10, before sending: a checklist of subject token, last-word token, Loom or samples to prepare, and send method. No reused openers or subjects. [ours]

## Modes and sending

- Connected mode sends through the OnlineJobs server only after the user's yes on that exact application, with success confirmed by read-back. `PARTIAL_SEND` means unknown. [ours]
- Paste mode: the user sends by hand and the log entry is written only after they confirm they sent it. [ours]
- OnlineJobs replies and Contact Info have no write tool in v1. Draft the text for the user to paste. [ours]
- Never drop to a gated tool such as `raw_request` with a write method. [ours]

## Dropped from the old skill

- Stack-count fit-check, opener lab, three subject lanes, "translate, don't repeat the listing", the invented three-avatar panel, the 100 to 150 word target, the standing five-line links block and the Pakwan filter are dropped. [ours]
- Compliance buckets (trap tokens, no-AI clauses), exact-token handling and honesty rules are kept. [ours]
