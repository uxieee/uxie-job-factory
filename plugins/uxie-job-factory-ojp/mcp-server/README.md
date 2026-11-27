# ojp

Local stdio MCP server over OnlineJobs.ph's own rails. This file is only the facts a maintainer needs
to work in `core/`. Setup is in `../README.md`.

## Three hosts, one login

- **`www.onlinejobs.ph`**: CodeIgniter, HTML. Search, job detail, and the apply flow live here.
  Cookies: `ci_session` (the session proper), `cf_clearance` (Cloudflare edge), `ojv2hs` (harmless
  on this rail, but required to mint the API bearer below). CSRF, where the site wants it, is a
  **form field** the caller passes; never a header. Auth failure is **HTTP 200 with the login
  page**, not a 4xx. `gateway.mjs`'s `isLoginPage`/`loggedOut` check is the only thing that catches
  it.
- **`v2.onlinejobs.ph`**: Next.js. Not called by any tool directly; `gateway.mjs`'s `mintBearer()`
  fetches `/jobseekers` here to recover the Sanctum bearer the API rail needs, using the `ojv2hs`
  cookie. The bearer is cached in memory only, per gateway instance, and re-minted once on a 401.
- **`api.onlinejobs.ph`**: Laravel, JSON. Bookmarks, apply points, applications, message threads.
  Bearer auth (`Authorization: Bearer <id>|<token>`), minted as above and never persisted to disk.

## Enforced rules (in code, not just in prompts)

1. `apply_to_job`'s `points` argument defaults to **1**.
2. A job whose page carries no apply form is **refused outright**, with the reason the page gives:
   `ALREADY_APPLIED` (the site's Applied marker and Date Applied), `JOB_CLOSED` ("This job has been
   closed."), or `ENGINE_ABORT` when neither marker is there. No parameter can force any of them.
3. `raw_request` is read-only on the www rail, and refuses any path that means `apply`.
4. Any write (`apply_to_job`, or a non-GET `raw_request` on the api rail) needs **`confirm:true`** or the request
   is never issued. Without it, `apply_to_job` returns a preview instead.

## Session

The credential is a file (`~/.uxie-ojp-mcp/session.json` by default, override with
`OJP_SESSION_FILE`), written by `scripts/connect.mjs` behind `/uxie-job-factory-ojp:ojp-connect`. Every
tool call re-reads it, so no restart needed after a reconnect. `core/errors.mjs`'s secret scrub knows this site's cookie names (`ci_session`,
`cf_clearance`, `ojv2hs`) and its Sanctum token shape (`\d{4,7}\|[A-Za-z0-9]{30,50}`).

## Layout

- `core/gateway.mjs`: the one place an onlinejobs.ph call happens (both rails, throttled, classified).
- `core/tools.mjs`: transport-blind tool definitions (`makeHandlers` for tests, `registerTools` for the SDK).
- `core/parse.mjs`: HTML/JSON scraping for job cards, job detail, the apply composer, send results.
- `core/session.mjs`: the session file contract and `SessionError`.
- `core/skills.mjs`: the 1,211-skill taxonomy (reads the esbuild `__SKILLS__` define when bundled, the JSON file otherwise).
- `core/sitemap.mjs`: `sitemap1.xml` walk + watermark file for `list_new_jobs`.
- `scripts/connect.mjs`: the `ojp-connect` executor (chrome-devtools cookie store → session file).
- `scripts/build.mjs` / `scripts/esbuild-config.mjs`: bundles `stdio.mjs` + deps + the skills
  taxonomy into `dist/server.mjs`, so the plugin runs with plain `node` and no `npm install`.
  `test/bundle.test.mjs` asserts the committed bundle is byte-identical to a fresh build; run
  `npm run build` after any change under `core/` or `stdio.mjs` before committing.

## Test / build

```
npm test    # node --test "test/**/*.test.mjs"; no network calls
npm run build
```
