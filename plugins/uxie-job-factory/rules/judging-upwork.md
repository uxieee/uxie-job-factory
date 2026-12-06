# Judging an Upwork job

Every bullet ends with a tag. A Molongski tag points to a record in `reference/PLAYBOOK.md`. The ours tag means it is our rule, not his. Where he gave no number, say "unknown" and ask the user. [ours]

## Order of work

- Fix the profile before spending Connects. An unoptimized profile wastes Connects and time. [Molongski: YBU-lwGTBTM-M028, BHtHT41e3vI-M022]
- Until then, practise judging posts without sending. [ours]
- "I can do this" is not a reason to apply. Apply when the client's numbers are good and the job is winnable. [Molongski: BHtHT41e3vI-M020, 26UlsLafnwY-M026]
- Read the client's panel first and the description last, so the text does not bias you. [Molongski: 26UlsLafnwY-M020, 26UlsLafnwY-M010]
- Build a short story from the client's numbers: spend against hires, average paid, hours, and what past similar work paid. [Molongski: 26UlsLafnwY-M018, 26UlsLafnwY-supp-M002]
- Last viewed by client and the activity block (proposals, interviewing, invites) are the most important signals. If the user cannot read them, say you are using proxies. [Molongski: 26UlsLafnwY-M013, dXfoJt76Qjs-M023]

## Hard stops (the only things that reject a job)

- Already applied, or the job cannot be applied to (`can_apply` false). [ours]
- A scam pattern from `scams.md`. [Molongski: JsVb7LhSolk-M041]
- Core work the user cannot do, or deep technical work above them. [Molongski: 26UlsLafnwY-M027]
- Payment verified alone is never the test. [Molongski: dXfoJt76Qjs-M022]
- A proposal count does not decide alone. [Molongski: Y-vcEH_zbS0-M018]
- Nothing else rejects a job. Verified payment, hire count, a $0 spend history, a proposal count, JSS, Rising Talent and region are never hard gates. [ours]
- Red marks on preferred qualifications are not an automatic no. Ask what you could say to get noticed. A bland profile with red marks has no chance. [Molongski: 26UlsLafnwY-M015]
- Unmet preferred qualifications never block on their own. [ours]
- Preferred qualifications are read with `find_jobs` action `get` before a job is shown as worth sending. [ours]
- Each unmet preferred qualification is listed beside the job. It is still never an automatic no. [ours]
- If the `opens_per_run` cap or `JOB_BROWSE_COOLDOWN` stopped the read, the job says "qualifications not read". Only the label changes. The job keeps the call it earned from what was read, and its normal place in the order. [ours]
- A tool limit never changes a call and never causes a save on Upwork. A fresh post is not left for later because of one. [ours]
- An unopened job that passes every filter line sits with the passing jobs, with the label. [ours]
- Tell the user to open the job page, or that the next run opens it early. Its job id is noted locally so that it does. [ours]
- That note is kept short. An entry is dropped once the job is read, closed, applied to or judged again, or after 2 days, and the list holds at most `opens_per_run` jobs. [ours]
- New and unverified is a warning, not a verdict. [Molongski: dXfoJt76Qjs-M052]

## Truth check

- A must-have the user lacks goes to the truth check: the user says which part they cover and the letter says so honestly, or they skip. [ours]
- A must-have the user only partly has is worded as partly. Never write a skill or tool the user said they lack. [ours]
- Standing answers are what the user settled once at setup: the first year in their main tool, tools they can do with no client example yet, whether they take full-time work, whether they record a video when a post asks for one, and whether their rate is negotiable. They are saved in the worksheet as `standing_answers`. [ours]
- Read the standing answers before asking. A standing answer settles a must-have without asking again. [ours]
- When the standing answers say the user can do a tool or kind of work, a post's requirement for it is marked "have". The fit is full and HIRE ME is allowed, with or without a proof point for that requirement. [ours]
- A standing answer allows "I can do" wording. "I built this for a client" still needs a proof point: the letter never tells a specific client story that is not in the proof list. [ours]
- A question that asks for a past example gets a real one, or an honest "I can do this" answer. It never gets an invented build. [ours]
- On a fit that rests on a standing answer, the letter says "I can". It never uses wording that implies the work was done for a client. [ours]
- Anything the standing answers do not cover is still asked. [ours]

## The call: one of six outcomes, with reasons

- **Submit now:** the user can do it, the story is fine, the client was seen recently, and the case is ready. Do not leave a fresh post for later. [Molongski: dXfoJt76Qjs-M058, Y-vcEH_zbS0-M017]
- **Save and wait:** everything fits except timing, such as a quiet or sleeping client. Save the job and re-read last viewed. [Molongski: 26UlsLafnwY-M029, 26UlsLafnwY-M019]
- **Park:** a weak fit or a client not hiring yet, such as a shopper with a far start date. Move on and keep a small chance. [Molongski: 26UlsLafnwY-M012, 26UlsLafnwY-M021]
- **Skip:** beyond the user's skill, asks too much, abandoned (post and last view days old), already choosing among several, or a client who mostly does not hire. [Molongski: 26UlsLafnwY-supp-M003, BHtHT41e3vI-M040]
- He parked, and did not skip, a job with 6 interviewing that the client had viewed 20 minutes earlier, where preferred qualifications showed red on a thin profile and a recent experience question was slow to answer. [Molongski: 26UlsLafnwY-M012]
- So "already choosing among several" means interviews on a client who has gone quiet. When the client was viewed minutes ago, interviews alone do not make a skip. With a weak fit or a slow question, the call is park. [ours]
- He skipped a wordy post where the client was already interviewing several and had not viewed it for about a day, and he still copied lines from it. [Molongski: 26UlsLafnwY-supp-M009]
- Unknown pay does not change that skip. When both skip and use for wording fit, the call is skip and the lines are still copied. [ours]
- He wavered on a day-old post with about 50 proposals and a 0% hire rate, then submitted because it was only two hours a day. [Molongski: 26UlsLafnwY-M033]
- So a small commitment can outweigh those warnings when the user can do the work. "Mostly does not hire" means a record of posting jobs and rarely hiring. A 0% rate on a client with little history is a warning, not a skip. [ours]
- **Use for wording:** wordy, low-pay posts are mined for overview, title and interview lines. [Molongski: 26UlsLafnwY-supp-M004]
- **Scam:** the patterns in `scams.md`. Low pay alone is never a scam. [ours]
- A low helper score can still be "submit now" when the reason is stated. The score never rejects. The age group, then the user's filter lines, then newest-first set the order. [ours]
- Proposal count does not decide alone. He has seen people picked at 20 to 50, and in those submits the client had viewed minutes earlier and the fit was good. [Molongski: Y-vcEH_zbS0-M018, 26UlsLafnwY-M003]
- How many red flags are enough, when quiet becomes dead, and any hire-rate or age cutoff are unknown. Ask the user instead of inventing a number. [Molongski: BHtHT41e3vI-M040]

## Client types

- Short, plain, even misspelled posts are often direct clients. Do not filter them out. [Molongski: gS_77NmeQ5o-M027, gS_77NmeQ5o-M020]
- Long, wordy posts for low pay usually mean a middleman. Skip them and use for wording. [Molongski: 26UlsLafnwY-supp-M003, YBU-lwGTBTM-M014]
- Low pay across many task types can be a good start if the user can do the tasks and thinks long term. The platform floor is $3 an hour and $5 fixed. [Molongski: 7ChOFjBLGTc-M003]
- A start date far away marks a shopper. Park the job. [Molongski: 26UlsLafnwY-M021]
- A low-baller who offers nothing the user can learn is a quiet skip. [Molongski: -pS28XcBSAA-M027]

## Price-sensitive clients and waiting

- A price-sensitive client is not skipped by default. Wait, watch last viewed, and bid inside the range when it moves. [Molongski: 26UlsLafnwY-M029, 26UlsLafnwY-M030]
- Waiting jobs are saved with `save_job save` and re-judged at the start of each `/check-jobs`. [ours]
- He used last viewed as a sign the client is online. [Molongski: BHtHT41e3vI-M012]
- It does not mean online, so say "viewed recently". [ours]

## Bids

- In one live example he moved the bid from $8 to $9 inside an $8 to $15 range. [Molongski: Y-vcEH_zbS0-M020]
- Bid inside the client's range and above the profile rate, in every phase. [ours]
- The bid is what the client pays before Upwork's fee. Show the fee before submit. [Molongski: 26UlsLafnwY-M035]
- If no rate is stated, ask for their budget. [Molongski: m7KN-RdW15s-E026]

## Phases (one rule)

- Phase 1 scores small, quick, clear jobs higher, even at lower pay, to win first reviews. [Molongski: gS_77NmeQ5o-M025, A1ckWuDhbU8-M038]
- Phase 2 starts at the first client review rated 4.5 or higher. The 4.5 line is ours. It comes from the user's own answer, saved with its date as `phase_two_since`, or from live ratings if Upwork's tools ever return them. Never guess it. [ours]
- Raise the ask with each new client and pass through every rate. [Molongski: ulOPcucz5SU-E017, m7KN-RdW15s-E009]
- In phase 2, prefer ongoing clients with real spend, and bid toward the top of the range when history supports it. [ours]
- A user who only uses OnlineJobs has no phase, so the phase line is hidden. [ours]

## Invites

- An invite is not a duty. Qualify every invite and do not take one that does not fit. [Molongski: a11devVOtj8-M019]
- Review invites first. [ours]
- Never accept an invite for interview practice, because it uses a real client's time. [ours]
- Declining sends a notice to the client, so it needs the user's yes. [ours]
- He guessed that invite-only posts may need no Connects. [Molongski: a11devVOtj8-M017]
- Upwork's help says accepting or declining an invite costs no Connects (checked 2026-11-25). [ours]

## Search

- Search by task as well as role name, and include the wrong role names clients use, because untrained direct clients mislabel posts. [Molongski: dXfoJt76Qjs-M057, gS_77NmeQ5o-M020]
- Open only jobs that pass a first cut and space the opens out. Cap opens per run. [ours]
- Within the `opens_per_run` cap the order of opens is: jobs posted under an hour that pass the filter lines, then jobs noted as "qualifications not read" that are still under a day old, then the rest. That way the cap rarely leaves a fresh fit unread. This only sets which jobs are opened first. It never narrows a search. [ours]
- Learning is not applying: to apply, work from the newest posts. [Molongski: dXfoJt76Qjs-M050]
- The 30 plus term list is ordered roles, then tasks, then tools. Only list tools the user has really used. [Molongski: gS_77NmeQ5o-M023, BHtHT41e3vI-M005]
- Test every term. A term with no results is dropped. [Molongski: BHtHT41e3vI-M030]
- Freshness sets the order of Upwork results. The user's own line is 60 minutes: show "Posted under an hour" first, then "Good, but over an hour old", newest first in each group, with each job's age. It is a display line, not a cutoff. [ours]
- A job's age group orders and groups the results. It never rejects a job and never changes its call. [ours]
- A fresh job that fits is shown before an older job with a higher helper score. [ours]
- Every run reads the newest posts: the recency title searches and the most_recent page. The best-match feed never stands in for them, because it can show the same posts for hours. [ours]

## The user's filter lines

- The user can give their own filter lines in plain words, such as "Under 10 proposals", "Client has hired before", "Fixed price $200 to $600" or "No developer roles". They are saved as `job_filters`. [ours]
- These lines and their numbers are the user's own, not Molongski's. He gave no thresholds, so the plugin adds none and never fills in a line the user did not give. [ours]
- Filter lines only order the results. They never reject a job, never change its call, and never narrow, skip or shorten a search. [ours]
- The order is the age group first. Inside each age group, jobs that pass every filter line come before jobs that miss any. Then newest first. [ours]
- Each job shows which lines it misses. [ours]
- A line that cannot be checked for a job, because the tools did not return that value, is shown as "unknown". It is never counted as a miss, so a job with unknown lines and no misses sorts with the jobs that pass. [ours]
- With no filter lines saved, nothing changes. [ours]
