---
description: Connect the ojp server: read the onlinejobs.ph session cookies out of the chrome-devtools browser profile (the user logs in there once, behind a Google reCAPTCHA), write ~/.uxie-ojp-mcp/session.json, and prove both rails answer. Also the re-connect path on SESSION_EXPIRED / SESSION_MISSING.
---

# /uxie-job-factory-ojp:ojp-connect

The credential is a browser session on **www.onlinejobs.ph** (`ci_session`, plus `cf_clearance` and
`ojv2hs`). There is no API token. Sign-in sits behind a **Google reCAPTCHA that only a human can
pass**, so the user logs in **once** in the chrome-devtools browser profile, and this command
harvests the session from that profile's own cookie store. You never see a cookie value: it goes
straight from the browser's SQLite store into a `0600` session file, and every step below reports
claims about the session; never the values themselves. **Do not print a cookie, and do not ask the
user to paste one.**

Why that profile: chrome-devtools-mcp launches Chrome with `--use-mock-keychain`, so its
`Default/Cookies` store decrypts without a macOS Keychain prompt. A regular Chrome profile would
raise a Keychain dialog instead. The session capture still works there, but the user has to click
through it.

## Steps

1. **Capture the session:**
   ```bash
   node "${CLAUDE_PLUGIN_ROOT}/mcp-server/scripts/connect.mjs"
   ```
   Read the exit code:
   - **`0`**: ok. Prints session claims (`present`, `state`, `jobseekerId`, `name`,
     `ciSessionExpiresAt`, …) as JSON. Continue to step 2.
   - **`2`**: no OnlineJobs.ph login in that browser profile (or it expired). Open
     `https://www.onlinejobs.ph/login` in the chrome-devtools browser with
     `mcp__chrome-devtools__navigate_page` (or `new_page` if no page is open yet), and tell the
     user: *"Please log in at onlinejobs.ph in the browser I just opened. The reCAPTCHA is yours
     to pass, I can't do it for you."* Wait for them to confirm they're logged in, then re-run this
     same command from step 1. Do not attempt to solve the reCAPTCHA yourself.
   - **`1`**: anything else (e.g. the cookie store couldn't be read). Report the stderr message
     verbatim and stop; this is not a login problem.

2. **Verify the session claims.** Call the `auth_status` tool. Expect `state:"ok"` with a
   `jobseekerId` and a `ciSessionExpiresAt` in the future. If it still reports `missing` or
   `expired` after a successful step 1, something is wrong with the session file path
   (`OJP_SESSION_FILE`) rather than the login. Do not loop back to step 1 a second time.

3. **Live proof both rails answer.** Call the `get_apply_points` tool. It reads
   `www.onlinejobs.ph`'s cookie session to mint the `api.onlinejobs.ph` bearer and then calls the
   API rail. A clean numeric `applyPoints` back proves the www cookie, the `ojv2hs` cookie, and
   the bearer mint all work together. A `SESSION_EXPIRED` or `BEARER_UNAVAILABLE` error here means
   step 1's capture was incomplete (usually `ojv2hs` missing). Open
   `https://v2.onlinejobs.ph/jobseekers` once in the same browser profile (it sets that cookie),
   then re-run step 1.

## Re-connect (SESSION_EXPIRED / SESSION_MISSING from any tool)

Run step 1 again. If the browser profile's login is still alive, the re-capture is silent: no
reCAPTCHA, no user action. Only when the browser session itself has lapsed does the user need to
sign in again (step 1's exit-`2` path). **One reconnect per failure**: if the retried call fails the
same way, stop and report it rather than looping.

## Credential rule

Never print, log, or ask the user for `ci_session`, `cf_clearance`, `ojv2hs`, or the API bearer.
The session file is `0600`; `auth_status` and `connect.mjs --status` report claims only (presence,
expiry, jobseeker id); never values.
