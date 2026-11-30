import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { mkdirSync, rmSync, utimesSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createCipheriv, createHash } from 'node:crypto';
import { decryptValue, deriveKey, readCookies, chromeTimeToIso, findCookieStore, MOCK_KEYCHAIN_PASSWORD, UnsupportedCookieVersion } from '../scripts/cookie-store.mjs';
import { tempDir } from './tmp.mjs';

const encrypt = (key, value, host, withHash) => {
  const c = createCipheriv('aes-128-cbc', key, Buffer.alloc(16, 0x20));
  const plain = withHash ? Buffer.concat([createHash('sha256').update(host).digest(), Buffer.from(value)]) : Buffer.from(value);
  return Buffer.concat([Buffer.from('v10'), c.update(plain), c.final()]);
};

test('decrypts a mock-keychain Chrome cookie store, with and without the Chrome ≥130 host hash prefix', () => {
  const key = deriveKey(MOCK_KEYCHAIN_PASSWORD);
  assert.equal(decryptValue(key, encrypt(key, 'hello', '.onlinejobs.ph', false), '.onlinejobs.ph'), 'hello');
  assert.equal(decryptValue(key, encrypt(key, 'hello', '.onlinejobs.ph', true), '.onlinejobs.ph'), 'hello');
  const dir = tempDir('ojp-cookie-');
  const db = new DatabaseSync(join(dir, 'Cookies'));
  db.exec('create table cookies (host_key text, name text, encrypted_value blob, expires_utc integer, path text, is_httponly integer)');
  const ins = db.prepare('insert into cookies values (?,?,?,?,?,?)');
  const farFuture = 13467401564831857n;   // > 2^53: the real store carries these
  ins.run('www.onlinejobs.ph', 'ci_session', encrypt(key, 'SESSIONVALUE', 'www.onlinejobs.ph', true), 13390000000000000n, '/', 1);
  ins.run('.onlinejobs.ph', 'cf_clearance', encrypt(key, 'CFVALUE', '.onlinejobs.ph', true), farFuture, '/', 1);
  ins.run('v2.onlinejobs.ph', 'ojv2hs', encrypt(key, 'V2VALUE', 'v2.onlinejobs.ph', true), 0n, '/', 1);
  ins.run('.example.com', 'other', encrypt(key, 'x', '.example.com', true), 0n, '/', 0);
  db.close();
  const r = readCookies({ dbPath: join(dir, 'Cookies'), domain: 'onlinejobs.ph' });
  assert.equal(r.keySource, 'mock-keychain');
  assert.deepEqual(Object.keys(r.cookies).sort(), ['cf_clearance', 'ci_session', 'ojv2hs']);
  assert.equal(r.cookies.ci_session.value, 'SESSIONVALUE');
  assert.equal(r.cookies.cf_clearance.value, 'CFVALUE');
  assert.equal('other' in r.cookies, false);
  assert.match(r.cookies.ci_session.expiresAt, /^20\d\d-/);
  assert.equal(r.cookies.ojv2hs.expiresAt, null, 'session cookie (expires_utc 0) reports null');
  assert.equal(chromeTimeToIso(0), null);
});

test('a store with zero rows for the host filter returns an empty jar, not a thrown error', () => {
  const key = deriveKey(MOCK_KEYCHAIN_PASSWORD);
  const dir = tempDir('ojp-cookie-empty-');
  const db = new DatabaseSync(join(dir, 'Cookies'));
  db.exec('create table cookies (host_key text, name text, encrypted_value blob, expires_utc integer, path text, is_httponly integer)');
  const ins = db.prepare('insert into cookies values (?,?,?,?,?,?)');
  ins.run('.example.com', 'other', encrypt(key, 'x', '.example.com', true), 0n, '/', 0);
  db.close();
  const r = readCookies({ dbPath: join(dir, 'Cookies'), domain: 'onlinejobs.ph' });
  assert.deepEqual(r.cookies, {});
  assert.equal(r.rows, 0);
});

// --- findCookieStore: chrome-devtools-mcp now launches one profile PER PROJECT. These cover the
// discovery logic that replaces the old hardcoded `chrome-profile` path (Defect 1).

const emptyCookiesSchema = 'create table cookies (host_key text, name text, encrypted_value blob, expires_utc integer, path text, is_httponly integer)';

// Writes a raw (undecrypted, findCookieStore only needs to prove "a row for this host exists")
// row so the plumbing under test does not need real Chrome encryption.
function makeProfile(baseDir, profileName, { withHostRow, mtimeOffsetMs = 0 } = {}) {
  const dir = join(baseDir, profileName, 'Default');
  mkdirSync(dir, { recursive: true });
  const dbPath = join(dir, 'Cookies');
  const db = new DatabaseSync(dbPath);
  db.exec(emptyCookiesSchema);
  if (withHostRow) {
    db.prepare('insert into cookies values (?,?,?,?,?,?)').run('.onlinejobs.ph', 'ci_session', Buffer.from('irrelevant-for-discovery'), 0, '/', 1);
  } else {
    db.prepare('insert into cookies values (?,?,?,?,?,?)').run('.example.com', 'other', Buffer.from('x'), 0, '/', 0);
  }
  db.close();
  const t = new Date(Date.now() + mtimeOffsetMs);
  utimesSync(dbPath, t, t);
  return dbPath;
}

test('findCookieStore: only one of several profiles carries rows for the host, that one is chosen', () => {
  const base = tempDir('ojp-devtools-base-');
  makeProfile(base, 'chrome-profile', { withHostRow: false });
  makeProfile(base, 'profile-cj-jones', { withHostRow: false });
  const winner = makeProfile(base, 'profile-misc', { withHostRow: true });
  makeProfile(base, 'profile-osg-systems', { withHostRow: false });

  const r = findCookieStore({ domain: 'onlinejobs.ph', baseDir: base, fallback: join(base, 'chrome-profile', 'Default', 'Cookies') });
  assert.equal(r.dbPath, winner);
  assert.equal(r.profile, 'profile-misc');
  assert.equal(r.chosen, true);
});

test('findCookieStore: two profiles carry rows for the host, the most recently modified wins', () => {
  const base = tempDir('ojp-devtools-base-');
  makeProfile(base, 'profile-stale', { withHostRow: true, mtimeOffsetMs: -60 * 60 * 1000 });
  const winner = makeProfile(base, 'profile-fresh', { withHostRow: true, mtimeOffsetMs: 0 });

  const r = findCookieStore({ domain: 'onlinejobs.ph', baseDir: base });
  assert.equal(r.dbPath, winner);
  assert.equal(r.profile, 'profile-fresh');
  assert.equal(r.chosen, true);
});

test('findCookieStore: no profile carries rows for the host, reports unchosen, still names a real path (never throws)', () => {
  const base = tempDir('ojp-devtools-base-');
  makeProfile(base, 'profile-a', { withHostRow: false });
  makeProfile(base, 'profile-b', { withHostRow: false });

  const r = findCookieStore({ domain: 'onlinejobs.ph', baseDir: base });
  assert.equal(r.chosen, false);
  assert.ok(r.candidates.length === 2);
  assert.ok(r.candidates.every((c) => c.rows === 0));
  // This is the path connect.mjs's real "no login anywhere" (exit 2) message will name, it must
  // point at a profile that was actually checked, not a stale hardcoded default.
  assert.ok(r.candidates.some((c) => c.dbPath === r.dbPath));
});

test('findCookieStore: a missing chrome-devtools-mcp base directory falls back to the default path cleanly', () => {
  const missingBase = join(tempDir('ojp-devtools-missing-'), 'does-not-exist');
  const fallback = join(missingBase, 'chrome-profile', 'Default', 'Cookies');
  const r = findCookieStore({ domain: 'onlinejobs.ph', baseDir: missingBase, fallback });
  assert.equal(r.dbPath, fallback);
  assert.equal(r.chosen, false);
  assert.deepEqual(r.candidates, []);
  assert.match(r.reason, /does not exist/);
});

test('only onlinejobs.ph and its subdomains are read, and a duplicate name resolves to the www host', () => {
  const key = deriveKey(MOCK_KEYCHAIN_PASSWORD);
  const dir = tempDir('ojp-cookie-hosts-');
  try {
    const db = new DatabaseSync(join(dir, 'Cookies'));
    db.exec(emptyCookiesSchema);
    const ins = db.prepare('insert into cookies values (?,?,?,?,?,?)');
    const add = (host, value) => ins.run(host, 'ci_session', encrypt(key, value, host, true), 0n, '/', 1);
    add('evilonlinejobs.ph', 'EVIL1');
    add('onlinejobs.ph.example.com', 'EVIL2');
    add('www.onlinejobs.ph', 'REAL');
    add('v2.onlinejobs.ph', 'OTHER');
    db.close();
    const r = readCookies({ dbPath: join(dir, 'Cookies') });
    assert.equal(r.rows, 2);
    assert.equal(r.cookies.ci_session.value, 'REAL');
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

// T25: a profile upgraded to Chrome 158 keeps old v10 rows and writes new v11 rows. Any v11 row
// must send connect.mjs to the headless Chrome fallback, before any Keychain prompt.
const v11 = (value) => Buffer.concat([Buffer.from('v11'), Buffer.from(value)]);
function mixedStore(rows) {
  const dir = tempDir('ojp-cookie-mixed-');
  const db = new DatabaseSync(join(dir, 'Cookies'));
  db.exec('create table cookies (host_key text, name text, encrypted_value blob, expires_utc integer, path text, is_httponly integer)');
  const ins = db.prepare('insert into cookies values (?,?,?,?,?,?)');
  for (const [host, name, blob] of rows) ins.run(host, name, blob, 0n, '/', 1);
  db.close();
  return dir;
}

for (const [label, order] of [['v10 first', ['v10', 'v11']], ['v11 first', ['v11', 'v10']], ['v11 only', ['v11']]]) {
  test(`a store with any v11 row throws UnsupportedCookieVersion (${label}), with or without passwords`, () => {
    const key = deriveKey(MOCK_KEYCHAIN_PASSWORD);
    const rows = order.map((v, i) => v === 'v10'
      ? ['.onlinejobs.ph', `_ga${i}`, encrypt(key, 'GA', '.onlinejobs.ph', true)]
      : ['www.onlinejobs.ph', `ci_session${i}`, v11('opaque')]);
    const dir = mixedStore(rows);
    try {
      for (const passwords of [[MOCK_KEYCHAIN_PASSWORD], ['wrong-password', MOCK_KEYCHAIN_PASSWORD]]) {
        assert.throws(() => readCookies({ dbPath: join(dir, 'Cookies'), domain: 'onlinejobs.ph', passwords }),
          (e) => e instanceof UnsupportedCookieVersion && e.version === 'v11');
      }
    } finally { rmSync(dir, { recursive: true, force: true }); }
  });
}
