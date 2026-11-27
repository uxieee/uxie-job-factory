# Goal engine and what the numbers mean

The funnel, phase and bottleneck logic are ours, built from his advice. He never gave thresholds, so these are labelled guesses until the user's own outcomes exist. [ours]

## Funnel

- Stages per site: sent, viewed, replied, interview, hired. Viewed is "n/a" on OnlineJobs. [ours]
- Upwork status and earnings come from live data and are read-only. The one manual Upwork input is the Interview mark. [ours]
- OnlineJobs status and earnings are editable, because pay happens off-platform. [ours]
- "Early read" shows while any group has fewer than 20 applications. [ours]
- Until 20 applications exist, the funnel uses labelled starting guesses. After that, it uses the user's own rates. [ours]
- A contract from `list_contracts` is linked to the application with the same job id. Unlinked contracts still count toward the goal. [ours]

## Bottleneck order

- Not viewed points to targeting or title. [ours]
- Viewed but no reply points to the proposal or profile. [ours]
- Replies but no hire points to interviews. [ours]
- Show one bottleneck and one fix. [ours]
- He never stated this as one ordered rule. Do not present it as his. [ours]

## Goal and pace

- The goal counts gross by default. The setting `goal_basis` can switch to net. The scoreboard labels which one it uses. [ours]
- Raise the ask with each new client. [Molongski: ulOPcucz5SU-E017]
- Hours needed use the rate ladder. A flat rate over-counts the hours. [ours]
- Weekly proposal and Connects targets start as labelled guesses and recompute from the user's real numbers. [ours]
- Phase 2 starts at the first client review rated 4.5 or higher. Upwork's tools did not return review ratings at the live recheck, so `/scoreboard` asks the user and keeps the date they said yes in the setting `phase_two_since`. Ratings pulled live would count too. [ours]
- His goal: work less and charge more, so five clients become one or two. [Molongski: A1ckWuDhbU8-M005]
- Phase 2 suggests the next rate step after each new client and prompts the user to ask current clients for more work. [ours]
- Daily routine: `/check-messages` first, then `/check-jobs`. No streaks and no badges. [ours]
- A user-set earnings threshold triggers a Freelancer Plus reminder. [ours]

## Tuning

- No helper-score weight or KISS rule changes until about three comparable results exist, and only with the user's yes. [ours]
- Never reject a job on the helper score alone. [ours]
- Do not promise results. A win rate is unknown. [ours]
