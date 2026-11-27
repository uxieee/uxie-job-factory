export const INSTRUCTIONS = `OnlineJobs.ph: job search and application over the site's own rails, local stdio, one browser login.

TWO RAILS, ONE LOGIN. www.onlinejobs.ph (PHP, HTML) carries job search, job detail and APPLY; api.onlinejobs.ph
(JSON) carries bookmarks, apply points, applications and message threads. Auth is added for you.

SEARCH BY SKILL ID, NOT KEYWORD. list_skills finds ids (GoHighLevel = 24220, Gohighlevel Real Estate = 248).
Keyword search is relevance-ranked and dropped a day-old GoHighLevel job from its top 30; skill_tags did not.
skill_ids are AND. Results cap at 300 (10 pages of 30); list_new_jobs walks the sitemap instead and has no cap.

APPLY STATE = get_job's applyState, read off the job page (a session is needed to see it). "open": the apply
form is there; the only state you can apply to. "applied": the page shows the Applied marker and a Date
Applied. "closed": the page says "This job has been closed." "unknown": no form and neither marker (logged
out, or the page drifted). alreadyApplied is true only for "applied" and false only for "open"; anything else
is null. list_applications (every sent thread, from message/sent) is the second source; your own tracker is
the third.
apply_to_job refuses every state but "open" (ALREADY_APPLIED, JOB_CLOSED, or ENGINE_ABORT for "unknown");
nothing overrides them, and the composer is never opened.

APPLYING IS OUTWARD-FACING AND IRREVERSIBLE: it messages a real employer from the user's real account, and the
site warns that copy-pasted mass applications can get the account banned. Draft per listing through the
user's own drafting process. apply_to_job without confirm:true sends NOTHING and returns a preview (subject, message,
points, employer, apply-point balance). points defaults to 1; spend more only when the user says so. Success is a READ-BACK:
the new thread must appear in message/sent; otherwise the result is PARTIAL_SEND.

VET BEFORE APPLYING. get_job with include_reports:true (or get_employer_reports) returns scam / recruiting-agency
reports filed against the employer. A brand-new employer with zero posts and a sub-floor rate is a judgment call
for the user, not for you.

ERRORS: SESSION_MISSING / SESSION_EXPIRED / BEARER_UNAVAILABLE → run the uxie-job-factory-ojp:ojp-connect flow
yourself (one reconnect per failure). NOT_FOUND on the API usually means you passed a numeric id where a HASH id
is expected (threads).`;
