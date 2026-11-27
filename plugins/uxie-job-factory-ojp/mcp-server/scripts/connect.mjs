#!/usr/bin/env node
// The /uxie-job-factory-ojp:ojp-connect executor. Reads the onlinejobs.ph cookies out of the chrome-devtools
// browser profile (mock keychain, no prompt), proves them with one www fetch and one v2 fetch, and
// writes the session file (0600). Prints CLAIMS about the session, never a cookie or the bearer.
//
//   node scripts/connect.mjs [--cookies <Cookies db>] [--session-file <path>] [--status]
//
// Exit codes: 0 ok · 2 no OnlineJobs.ph login in that profile (user must sign in there once) · 1 other.
import { readCookies, findCookieStore, DEVTOOLS_COOKIES, UnsupportedCookieVersion } from './cookie-store.mjs';
import { readCookiesViaChrome } from './chrome-cdp.mjs';
import { DEFAULT_SESSION_FILE, SESSION_COOKIE, V2_COOKIE, EDGE_COOKIE, sessionStatus, writeSession, cookieHeader } from '../core/session.mjs';

const args = process.argv.slice(2);
const opt = (name, dflt = null) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : dflt; };
const sessionFile = opt('--session-file', process.env.OJP_SESSION_FILE ?? DEFAULT_SESSION_FILE);
const WWW = 'https://www.onlinejobs.ph';
const V2 = 'https://v2.onlinejobs.ph';
const API = 'https://api.onlinejobs.ph/api/v1';
const UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36';

if (args.includes('--status')) { console.log(JSON.stringify(sessionStatus({ sessionFile }), null, 2)); process.exit(0); }

// `--cookies` is an explicit override and always wins (it unblocked a live run once already).
// Otherwise, discover which chrome-devtools-mcp profile actually holds the login, the server now
// launches one profile PER PROJECT, so a hardcoded profile name can point at a stale one for weeks
// while the live login sits in a sibling directory. The chosen path is printed below; it is a
// filesystem path, not a secret, so it is safe to surface in the same line as the diagnosis.
const cookiesOverride = opt('--cookies', null);
let dbPath;
let discovery;
if (cookiesOverride) {
  dbPath = cookiesOverride;
  discovery = { profile: null, chosen: null, reason: 'explicit --cookies override' };
} else {
  discovery = findCookieStore({ domain: 'onlinejobs.ph', fallback: DEVTOOLS_COOKIES });
  dbPath = discovery.dbPath;
}
console.error(`connect: using cookie store ${dbPath} (${discovery.reason})`);

let jar;
try { jar = readCookies({ dbPath, domain: 'onlinejobs.ph' }); }
catch (e) {
  if (!(e instanceof UnsupportedCookieVersion)) { console.error(`connect: cannot read the cookie store: ${e.message}`); process.exit(1); }
  // A cookie format we cannot decode (Chrome 158 writes v11): let a headless Chrome on a temp copy
  // of the profile decrypt it instead.
  console.error(`connect: ${e.message}; asking a headless Chrome on a temp copy of the profile to read it`);
  try { jar = await readCookiesViaChrome({ dbPath, domain: 'onlinejobs.ph' }); }
  catch (e2) { console.error(`connect: cannot read the cookie store through Chrome either: ${e2.message}`); process.exit(1); }
}
const ci = jar.cookies[SESSION_COOKIE];
if (!ci) {
  console.error(`connect: no ${SESSION_COOKIE} cookie in ${dbPath} (${jar.rows} onlinejobs rows). Log in at ${WWW}/login in THAT browser profile once (the reCAPTCHA is yours to pass), then re-run.`);
  process.exit(2);
}
if (ci.expiresAt && Date.parse(ci.expiresAt) < Date.now()) {
  console.error(`connect: the ${SESSION_COOKIE} cookie expired at ${ci.expiresAt}. Log in again at ${WWW}/login in that browser profile, then re-run.`);
  process.exit(2);
}
// Only the three cookies the rails need travel to the session file. Analytics cookies stay behind.
const cookies = { [SESSION_COOKIE]: ci.value };
if (jar.cookies[EDGE_COOKIE]) cookies[EDGE_COOKIE] = jar.cookies[EDGE_COOKIE].value;
if (jar.cookies[V2_COOKIE]) cookies[V2_COOKIE] = jar.cookies[V2_COOKIE].value;
const cookie = cookieHeader(cookies);
const h = { cookie, 'user-agent': UA, accept: 'text/html' };

// 1. Prove the www session: bookmarked_jobs renders the login page (HTTP 200!) when the session is dead.
const w = await fetch(`${WWW}/jobseekers/bookmarked_jobs`, { headers: h, redirect: 'manual' });
const wHtml = w.status === 200 ? await w.text() : '';
if (w.status !== 200 || /<title>\s*Login \| OnlineJobs\.ph/i.test(wHtml)) {
  console.error(`connect: ${WWW}/jobseekers/bookmarked_jobs answered ${w.status}${/Login \|/.test(wHtml) ? ' with the LOGIN page' : ''}: the www session is dead. Log in again in the browser profile, then re-run.`);
  process.exit(2);
}
// 2. Prove the v2 session and learn who we are. The bearer is captured (never persisted) both to
// prove the session and, if the best-effort scrape below comes up empty, to ask the API rail
// directly who owns it.
const v = await fetch(`${V2}/jobseekers`, { headers: h, redirect: 'manual' });
const vHtml = v.status === 200 ? await v.text() : '';
const bearerMatch = vHtml.match(/\\?"accessToken\\?":\\?"(\d{4,7}\|[A-Za-z0-9]{30,50})/);
if (!bearerMatch) {
  console.error(`connect: ${V2}/jobseekers answered ${v.status} without an accessToken: the ${V2_COOKIE} cookie is missing or dead. Open ${V2}/jobseekers once in the browser profile (it sets the cookie), then re-run.`);
  process.exit(2);
}
const bearer = bearerMatch[1];

// Best-effort scrape of the identity fields out of the pages we already fetched. This is NOT load
// bearing, connect succeeds either way, so a shape drift here must never surface as a silent
// `null` with no explanation (that's what happened live: the v2 payload changed shape and the
// regexes below stopped matching, but nothing said so).
let jobseekerId = Number((vHtml.match(/\\?"jobseeker_id\\?":\s*(\d+)/) || [])[1]) || Number((wHtml.match(/\/jobseekers\/info\/(\d+)/) || [])[1]) || null;
let name = (vHtml.match(/\\?"first_name\\?":\\?"([^"\\]{1,60})/) || [])[1] ?? null;
let identitySource = jobseekerId != null || name != null ? 'html-scrape' : null;

// Fall back to the API rail's own profile endpoint (the gateway's mintBearer() proves the same
// bearer shape exists, this reuses that fact rather than the gateway itself, since connect.mjs
// runs before any session file exists for the gateway to read). Best-effort: any failure here
// leaves the fields exactly as the scrape left them, never guessed, never overwritten with junk.
// EXERCISED LIVE 2026-09-11: the v2 payload's shape had drifted so the scrape above matched
// nothing, and this fallback resolved the jobseekerId from GET /users/profile and wrote
// identitySource:"profile-api" into the session file. Both branches below have run for real.
if (jobseekerId == null || name == null) {
  try {
    const p = await fetch(`${API}/users/profile`, { headers: { 'user-agent': UA, accept: 'application/json', authorization: `Bearer ${bearer}` } });
    if (p.status === 200) {
      const body = await p.json().catch(() => null);
      const prof = body?.data ?? body ?? null;
      if (prof && typeof prof === 'object') {
        if (jobseekerId == null && prof.jobseeker_id != null) { jobseekerId = Number(prof.jobseeker_id) || null; identitySource = identitySource ? `${identitySource}+profile-api` : 'profile-api'; }
        if (name == null && (prof.name ?? prof.first_name) != null) { name = String(prof.name ?? prof.first_name); identitySource = identitySource ? `${identitySource}+profile-api` : 'profile-api'; }
      }
    }
  } catch { /* best effort only, identity stays whatever the scrape left it as */ }
}

const unresolved = [];
if (jobseekerId == null) unresolved.push('jobseekerId');
if (name == null) unresolved.push('name');
if (unresolved.length) {
  console.error(`connect: could not resolve ${unresolved.join(' and ')} (optional identity field${unresolved.length > 1 ? 's' : ''}, the session itself is still valid and was written). Neither field was guessed; both are left null rather than reporting a stale or fabricated value.`);
}

const session = { version: 1, cookies, jobseekerId, name, identitySource, capturedAt: new Date().toISOString(),
  ciSessionExpiresAt: ci.expiresAt ?? null, ojv2hsExpiresAt: jar.cookies[V2_COOKIE]?.expiresAt ?? null, source: 'chrome-devtools-profile' };
writeSession(session, { sessionFile });
console.log(JSON.stringify({ ...sessionStatus({ sessionFile }), keySource: jar.keySource, wwwProven: true, v2Proven: true,
  cookieStore: dbPath, cookieProfile: discovery.profile, identitySource, identityUnresolved: unresolved }, null, 2));
