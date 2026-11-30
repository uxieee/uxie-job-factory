// Read + decrypt cookies for one host family out of a Chromium `Cookies` SQLite store.
//
// The chrome-devtools-mcp browser (~/.cache/chrome-devtools-mcp/chrome-profile) and the Playwright
// MCP browsers are launched with `--use-mock-keychain --password-store=basic`, so on macOS their
// cookie values are AES-128-CBC under a key derived from the literal password "mock_password"
// (PBKDF2-HMAC-SHA1, salt "saltysalt", 1003 rounds, 16 bytes, IV = 16 spaces). No Keychain prompt.
// A regular Chrome profile would need `security find-generic-password -w -s "Chrome Safe Storage"`;
// that path is offered as a fallback and the prompt it raises is the user's to accept.
//
// Chrome ≥ 130 prefixes the decrypted value with SHA-256(host_key) (32 bytes); stripped when present.
//
// Values NEVER go to stdout. Callers get a { name → value } map to write into a 0600 file.
import { DatabaseSync } from 'node:sqlite';
import { copyFileSync, existsSync, mkdtempSync, readdirSync, rmSync, statSync } from 'node:fs';
import { tmpdir, homedir } from 'node:os';
import { join } from 'node:path';
import { pbkdf2Sync, createDecipheriv, createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';

// chrome-devtools-mcp used to launch a single shared profile (`chrome-profile`). It now launches
// one PER PROJECT (`profile-<project>`), so the old constant can point at a profile nobody has
// touched in weeks while the live login sits in a sibling directory. Kept as the fallback default
// (and as the explicit target of `--cookies`) so a machine that still only has the old layout, or
// a caller that names a path directly, is unaffected.
export const CHROME_DEVTOOLS_BASE = join(homedir(), '.cache', 'chrome-devtools-mcp');
export const DEVTOOLS_COOKIES = join(CHROME_DEVTOOLS_BASE, 'chrome-profile', 'Default', 'Cookies');
export const MOCK_KEYCHAIN_PASSWORD = 'mock_password';

// The domain itself or a real subdomain of it; a look-alike host must never match.
const HOST_WHERE = '(host_key = ? or host_key like ?)';
const hostArgs = (domain) => [domain, `%.${domain}`];
// Rows are applied lowest rank first, so a duplicate cookie name ends on the highest-ranked host.
const hostRank = (host, domain) => (host === `www.${domain}` ? 2 : host === `.${domain}` ? 1 : 0);

export const deriveKey = (password) => pbkdf2Sync(password, 'saltysalt', 1003, 16, 'sha1');

// Chrome 158 (seen 2026-11-27) writes `v11` cookies even under the mock keychain, and the v10 key
// does not open them. This error lets connect.mjs fall back to letting Chrome decrypt its own store
// (scripts/chrome-cdp.mjs) instead of guessing at a new key.
export class UnsupportedCookieVersion extends Error {
  constructor(version) { super(`unsupported cookie encryption version (${version})`); this.name = 'UnsupportedCookieVersion'; this.version = version; }
}

export function decryptValue(key, encrypted, hostKey) {
  const b = Buffer.from(encrypted);
  if (b.length === 0) return '';
  const version = b.subarray(0, 3).toString();
  if (version !== 'v10') throw new UnsupportedCookieVersion(version.replace(/[^\x20-\x7e]/g, '?'));
  const d = createDecipheriv('aes-128-cbc', key, Buffer.alloc(16, 0x20));
  let out = Buffer.concat([d.update(b.subarray(3)), d.final()]);
  const h = createHash('sha256').update(hostKey).digest();
  if (out.length >= 32 && out.subarray(0, 32).equals(h)) out = out.subarray(32);
  return out.toString('utf8');
}

// Chrome stores expires_utc as microseconds since 1601-01-01; 0 = session cookie.
export const chromeTimeToIso = (micros) => {
  const n = typeof micros === 'bigint' ? Number(micros) : Number(micros);
  if (!n) return null;
  return new Date(n / 1000 - 11644473600000).toISOString();
};

const keychainPassword = () => {
  try {
    return execFileSync('security', ['find-generic-password', '-w', '-s', 'Chrome Safe Storage'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
  } catch { return null; }
};

// Cheap row-count for one Cookies store, no decryption, just "does this profile know this host
// at all". Copies the file first for the same reason readCookies does (Chrome holds it locked).
function countHostRows(dbPath, domain) {
  const dir = mkdtempSync(join(tmpdir(), 'ojp-cookie-scan-'));
  try {
    const copy = join(dir, 'Cookies');
    copyFileSync(dbPath, copy);
    const db = new DatabaseSync(copy, { readOnly: true });
    const row = db.prepare(`select count(*) as n from cookies where ${HOST_WHERE}`).get(...hostArgs(domain));
    db.close();
    return Number(row?.n) || 0;
  } catch {
    return 0; // unreadable/corrupt/locked profile, treat as "no evidence", never as a crash
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// Discover which `*/Default/Cookies` store under chrome-devtools-mcp's cache actually holds rows
// for `domain`, instead of trusting a single hardcoded profile name. chrome-devtools-mcp now
// keeps a separate profile per project (`profile-misc`, `profile-cj-jones`, ...); the old shared
// `chrome-profile` can go stale for weeks while a sibling profile is the one with the live login.
//
// Returns { dbPath, profile, chosen, reason, candidates }, `chosen` is true only when a profile
// with rows>0 was picked; `candidates` (name/dbPath/rows/mtimeMs) is safe to log, it carries paths
// and counts, never cookie values.
export function findCookieStore({ domain = 'onlinejobs.ph', baseDir = CHROME_DEVTOOLS_BASE, fallback = DEVTOOLS_COOKIES } = {}) {
  if (!existsSync(baseDir)) {
    return { dbPath: fallback, profile: null, chosen: false, candidates: [], reason: `${baseDir} does not exist, falling back to the default profile path` };
  }
  let entries;
  try { entries = readdirSync(baseDir, { withFileTypes: true }).filter((d) => d.isDirectory()); }
  catch (e) { return { dbPath: fallback, profile: null, chosen: false, candidates: [], reason: `could not list ${baseDir}: ${e.message}, falling back to the default profile path` }; }

  const candidates = [];
  for (const entry of entries) {
    const dbPath = join(baseDir, entry.name, 'Default', 'Cookies');
    if (!existsSync(dbPath)) continue;
    let mtimeMs = 0;
    try { mtimeMs = statSync(dbPath).mtimeMs; } catch { /* leave 0, sorts last */ }
    const rows = countHostRows(dbPath, domain);
    candidates.push({ profile: entry.name, dbPath, rows, mtimeMs });
  }

  if (candidates.length === 0) {
    return { dbPath: fallback, profile: null, chosen: false, candidates, reason: `no */Default/Cookies profile found under ${baseDir}, falling back to the default profile path` };
  }

  const withRows = candidates.filter((c) => c.rows > 0).sort((a, b) => b.mtimeMs - a.mtimeMs);
  if (withRows.length > 0) {
    const best = withRows[0];
    const reason = withRows.length > 1
      ? `${withRows.length} profiles carry onlinejobs.ph cookies; chose the most recently modified (${best.profile})`
      : `only ${best.profile} carries onlinejobs.ph cookies`;
    return { dbPath: best.dbPath, profile: best.profile, chosen: true, candidates, reason };
  }

  // Nobody has rows for the host. Point at the most-recently-modified profile anyway so the
  // caller's "no login" diagnostic names a real, current path rather than a stale default,
  // still correctly reports exit 2 ("no login anywhere"), just without misleading the user
  // about which profile that verdict came from.
  const newest = [...candidates].sort((a, b) => b.mtimeMs - a.mtimeMs)[0];
  return { dbPath: newest.dbPath, profile: newest.profile, chosen: false, candidates, reason: `no profile under ${baseDir} carries onlinejobs.ph cookies (checked ${candidates.length}), most recently modified was ${newest.profile}` };
}

// Returns { cookies: {name:{value, host, expiresAt}}, keySource } for `domain` and its subdomains.
// The store is COPIED first: Chrome holds it locked while running.
export function readCookies({ dbPath = DEVTOOLS_COOKIES, domain = 'onlinejobs.ph', passwords = null } = {}) {
  if (!existsSync(dbPath)) throw new Error(`no Cookies store at ${dbPath}`);
  const dir = mkdtempSync(join(tmpdir(), 'ojp-cookies-'));
  const copy = join(dir, 'Cookies');
  copyFileSync(dbPath, copy);
  try {
    const db = new DatabaseSync(copy, { readOnly: true });
    // expires_utc exceeds 2^53 for far-future cookies; cast to text so node:sqlite does not throw.
    const rows = db.prepare(`select host_key, name, encrypted_value, cast(expires_utc as text) as expires_utc from cookies where ${HOST_WHERE}`).all(...hostArgs(domain))
      .sort((a, b) => hostRank(a.host_key, domain) - hostRank(b.host_key, domain));
    db.close();
    // Diverges from the ManyChat original: a profile that never visited this host at all has zero
    // rows here, which is NOT a decrypt failure, it's "no login", the exit-2 case in connect.mjs.
    // Falling through to the decrypt loop below would hit `rows.length && bad===0` as false and
    // throw a generic Error, which connect.mjs's catch turns into exit 1 (wrong: reviewer finding,
    // task-2 fix round 1). Return an empty jar instead so the caller's own `!ci` check handles it.
    if (rows.length === 0) return { cookies: {}, keySource: 'none', rows: 0 };
    const candidates = passwords ?? [MOCK_KEYCHAIN_PASSWORD];
    let lastErr = null;
    for (const pw of candidates) {
      const key = deriveKey(pw);
      const out = {}; let bad = 0; let unsupported = 0; let firstUnsupported = null;
      for (const r of rows) {
        try {
          const v = decryptValue(key, r.encrypted_value, r.host_key);
          if (!/^[\x20-\x7e]*$/.test(v)) { bad++; continue; }
          out[r.name] = { value: v, host: r.host_key, expiresAt: chromeTimeToIso(r.expires_utc) };
        } catch (e) { bad++; lastErr = e; if (e instanceof UnsupportedCookieVersion) { unsupported++; firstUnsupported ??= e; } }
      }
      // No password opens a format we do not know. One such row is enough: the jar would be
      // incomplete, so skip the Keychain prompt and let connect.mjs ask a headless Chrome.
      if (unsupported > 0) throw firstUnsupported;
      if (rows.length && bad === 0) return { cookies: out, keySource: pw === MOCK_KEYCHAIN_PASSWORD ? 'mock-keychain' : 'password', rows: rows.length };
    }
    if (!passwords) {
      // Not a mock-keychain profile: try the real Keychain once (this raises the macOS prompt).
      const pw = keychainPassword();
      if (pw) return readCookies({ dbPath, domain, passwords: [pw] });
    }
    throw new Error(`could not decrypt ${rows.length} cookie rows${lastErr ? ` (${lastErr.message})` : ''}`);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
