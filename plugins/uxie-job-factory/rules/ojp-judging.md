# Judging an OnlineJobs.ph job

An OnlineJobs employer has no client history, so there is no presence data. The calls are the same six outcomes as Upwork. [ours]

## Scored from

- Wage against hours, only when currency and period are clear. Otherwise say "unclear". [ours]
- Hard requirements, instruction density, and schedule fit. [ours]
- Freshness. "Posted on" is the last bump, not the first post. [ours]
- Duplicate or bulk posts such as agency volume hiring. [ours]
- Post length and English level. [ours]

## Red flags

- A 410 page means the employer was deactivated or banned. [ours]
- Commission-only pay or unpaid trial work both break OnlineJobs' terms. [ours]
- Money asked from the worker, or too good to be true. [Molongski: a11devVOtj8-M027, JsVb7LhSolk-M041]
- A failed "DO NOT APPLY if" line means skip. [ours]

## Employer reports

- Read employer reports. Show counts and reasons only, never the reporters' names. [ours]
- A brand-new employer with zero posts and a sub-floor rate is a judgment call for the user. [ours]

## Calls and waiting

- Wait and park jobs are re-judged on freshness and post changes only, never on client activity. [ours]
- Waits live in the local `jobs` table, using the server's bookmarks in connected mode. [ours]
- Search by skill id, never by keyword alone. Keyword search drops fresh jobs. [ours]
- Public job pages show title, type, hours, date updated, wage text, description, skill tags and employer id. Employer name, join date and post count need login, so ask the user to paste the About the employer block. [ours]
- Wordy low-pay posts are useful for wording. [Molongski: 26UlsLafnwY-supp-M004]
- On OnlineJobs, "use for wording" feeds the OnlineJobs word bank too. [ours]

## The user's filter lines

- The user's own filter lines (`job_filters`) apply here too, where OnlineJobs shows the value, such as the wage, the hours or the role. [ours]
- A line OnlineJobs does not show, such as a proposal count or whether the employer has hired before, is "unknown" and never a miss. [ours]
- The lines only order the results. They never reject a job, never change its call and never narrow a search. Jobs with no misses come first, and each part keeps its usual order. [ours]
