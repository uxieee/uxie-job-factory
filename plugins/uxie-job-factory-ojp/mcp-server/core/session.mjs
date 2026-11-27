// The credential is a FILE on the user's machine, written by scripts/connect.mjs behind
// /uxie-job-factory-ojp:ojp-connect. `readSession` is a fresh read every time it is called; a gateway
// calls it once and holds the result, and core/gw-cache.mjs keys the per-process gateway cache on
// this file's identity+mtime, so a reconnect that rewrites the file invalidates the cached
// gateway and the next tool call reads the new cookies, with no server restart. Nothing here
// returns a cookie to a caller, status reports are claims ABOUT the session, never values.
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { CODES, RECONNECT } from './errors.mjs';

export const DEFAULT_SESSION_DIR = join(homedir(), '.uxie-ojp-mcp');
export const DEFAULT_SESSION_FILE = join(DEFAULT_SESSION_DIR, 'session.json');
export const SESSION_COOKIE = 'ci_session';   // www.onlinejobs.ph (CodeIgniter)
export const V2_COOKIE = 'ojv2hs';            // v2.onlinejobs.ph, mints the API bearer
export const EDGE_COOKIE = 'cf_clearance';    // .onlinejobs.ph (Cloudflare)

export class SessionError extends Error {
  constructor(code, detail, remediation) { super(detail); this.code = code; this.detail = detail; this.remediation = remediation; }
}

// session.json v1:
// { version:1, cookies:{ci_session, cf_clearance, ojv2hs}, jobseekerId, name,
//   identitySource: "html-scrape"|"profile-api"|"html-scrape+profile-api"|null (how jobseekerId/name
//   were resolved, or null if neither could be, connect.mjs never guesses these, it leaves them
//   null and says so rather than reporting a stale or fabricated value), capturedAt,
//   ciSessionExpiresAt: iso|null, ojv2hsExpiresAt: iso|null, source:"chrome-devtools-profile" }
export function readSession({ sessionFile = DEFAULT_SESSION_FILE } = {}) {
  if (!sessionFile || !existsSync(sessionFile)) {
    throw new SessionError(CODES.SESSION_MISSING, `no session file at ${sessionFile ?? '(unset)'}`,
      'NO SESSION YET, set one up yourself rather than asking. Run the `uxie-job-factory-ojp:ojp-connect` flow '
      + '(scripts/connect.mjs): it reads the onlinejobs.ph cookies from the chrome-devtools browser profile and '
      + 'writes the session file. If that profile holds no OnlineJobs.ph login, the user logs in once there '
      + '(the reCAPTCHA is theirs to pass). Then retry the call that failed.');
  }
  let s;
  try { s = JSON.parse(readFileSync(sessionFile, 'utf8')); }
  catch { throw new SessionError(CODES.SESSION_MISSING, `session file at ${sessionFile} is not JSON`, RECONNECT); }
  if (!s?.cookies?.[SESSION_COOKIE]) throw new SessionError(CODES.SESSION_MISSING, `session file has no ${SESSION_COOKIE} cookie`, RECONNECT);
  if (s.ciSessionExpiresAt && Date.parse(s.ciSessionExpiresAt) < Date.now()) {
    throw new SessionError(CODES.SESSION_EXPIRED, `the ${SESSION_COOKIE} cookie expired at ${s.ciSessionExpiresAt}`, RECONNECT);
  }
  return s;
}

export function writeSession(session, { sessionFile = DEFAULT_SESSION_FILE } = {}) {
  mkdirSync(dirname(sessionFile), { recursive: true, mode: 0o700 });
  const tmp = `${sessionFile}.tmp-${process.pid}`;
  writeFileSync(tmp, JSON.stringify(session, null, 2) + '\n', { mode: 0o600 });
  renameSync(tmp, sessionFile);
  return sessionFile;
}

export const cookieHeader = (cookies) => Object.entries(cookies ?? {}).map(([k, v]) => `${k}=${v}`).join('; ');
const daysUntil = (iso) => (iso ? Math.round(((Date.parse(iso) - Date.now()) / 86400000) * 10) / 10 : null);

// Claims only. Key names avoid the secret denylist in errors.mjs, which scrubs whole subtrees.
export function sessionStatus({ sessionFile = DEFAULT_SESSION_FILE } = {}) {
  try {
    const s = JSON.parse(readFileSync(sessionFile, 'utf8'));
    const present = Boolean(s?.cookies?.[SESSION_COOKIE]);
    const expired = s.ciSessionExpiresAt ? Date.parse(s.ciSessionExpiresAt) < Date.now() : false;
    return {
      sessionFile, present, state: !present ? 'missing' : expired ? 'expired' : 'ok',
      jobseekerId: s.jobseekerId ?? null, name: s.name ?? null, identitySource: s.identitySource ?? null, capturedAt: s.capturedAt ?? null,
      ciSessionExpiresAt: s.ciSessionExpiresAt ?? null, ciSessionDaysRemaining: daysUntil(s.ciSessionExpiresAt),
      v2CookiePresent: Boolean(s?.cookies?.[V2_COOKIE]), edgeCookiePresent: Boolean(s?.cookies?.[EDGE_COOKIE]),
      ...(expired ? { error: { code: CODES.SESSION_EXPIRED, detail: `cookie expired at ${s.ciSessionExpiresAt}`, remediation: RECONNECT } } : {}),
    };
  } catch (e) {
    return { sessionFile, present: false, state: 'missing', error: { code: CODES.SESSION_MISSING, detail: e.code === 'ENOENT' ? `no session file at ${sessionFile}` : e.message, remediation: RECONNECT } };
  }
}
