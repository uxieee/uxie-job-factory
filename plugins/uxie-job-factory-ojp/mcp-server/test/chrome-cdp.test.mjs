// The Chrome-decrypts-it-itself fallback (Chrome 158 writes `v11` cookies that the v10 decoder
// cannot open). No real Chrome runs here: the jar mapping is pure, and readCookiesViaChrome takes
// an injected `fetchCookies` so the copy + cleanup plumbing is tested without a browser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { jarFromCdpCookies, readCookiesViaChrome, profileDirOf } from '../scripts/chrome-cdp.mjs';
import { decryptValue, deriveKey, MOCK_KEYCHAIN_PASSWORD, UnsupportedCookieVersion } from '../scripts/cookie-store.mjs';

const cdp = (domain, name, value, expires = -1) => ({ domain, name, value, expires });

test('jarFromCdpCookies keeps only onlinejobs.ph and real subdomains, www wins a duplicate name', () => {
  const jar = jarFromCdpCookies([
    cdp('evilonlinejobs.ph', 'ci_session', 'EVIL1'),
    cdp('onlinejobs.ph.example.com', 'ci_session', 'EVIL2'),
    cdp('www.onlinejobs.ph', 'ci_session', 'REAL', 1800000000),
    cdp('v2.onlinejobs.ph', 'ci_session', 'OTHER'),
    cdp('.onlinejobs.ph', 'ojv2hs', 'V2', -1),
    cdp('.example.com', 'other', 'x'),
  ], 'onlinejobs.ph');
  assert.equal(jar.rows, 3);
  assert.equal(jar.keySource, 'chrome-cdp');
  assert.deepEqual(Object.keys(jar.cookies).sort(), ['ci_session', 'ojv2hs']);
  assert.equal(jar.cookies.ci_session.value, 'REAL');
  assert.equal(jar.cookies.ci_session.host, 'www.onlinejobs.ph');
  assert.equal(jar.cookies.ci_session.expiresAt, new Date(1800000000 * 1000).toISOString());
  assert.equal(jar.cookies.ojv2hs.expiresAt, null, 'a session cookie (expires -1) reports null');
});

test('profileDirOf finds the user-data-dir two levels above Default/Cookies', () => {
  assert.equal(profileDirOf('/a/b/chrome-profile/Default/Cookies'), '/a/b/chrome-profile');
});

test('readCookiesViaChrome copies the store to a temp dir, hands it to the fetcher, then removes it', async () => {
  const base = mkdtempSync(join(tmpdir(), 'ojp-cdp-test-'));
  try {
    mkdirSync(join(base, 'prof', 'Default'), { recursive: true });
    writeFileSync(join(base, 'prof', 'Local State'), '{}');
    writeFileSync(join(base, 'prof', 'Default', 'Cookies'), 'db');
    let seen = null;
    const jar = await readCookiesViaChrome({
      dbPath: join(base, 'prof', 'Default', 'Cookies'),
      tmpBase: base,
      fetchCookies: async (userDataDir) => {
        seen = userDataDir;
        assert.ok(existsSync(join(userDataDir, 'Default', 'Cookies')));
        assert.ok(existsSync(join(userDataDir, 'Local State')));
        return [cdp('www.onlinejobs.ph', 'ci_session', 'S')];
      },
    });
    assert.equal(jar.cookies.ci_session.value, 'S');
    assert.notEqual(seen, join(base, 'prof'), 'never runs Chrome on the live profile');
    assert.equal(existsSync(seen), false, 'the temp copy is removed');
    assert.deepEqual(readdirSync(base).sort(), ['prof']);
  } finally { rmSync(base, { recursive: true, force: true }); }
});

test('readCookiesViaChrome removes the temp copy even when the fetcher fails', async () => {
  const base = mkdtempSync(join(tmpdir(), 'ojp-cdp-test-'));
  try {
    mkdirSync(join(base, 'prof', 'Default'), { recursive: true });
    writeFileSync(join(base, 'prof', 'Default', 'Cookies'), 'db');
    await assert.rejects(readCookiesViaChrome({ dbPath: join(base, 'prof', 'Default', 'Cookies'), tmpBase: base,
      fetchCookies: async () => { throw new Error('boom'); } }), /boom/);
    assert.deepEqual(readdirSync(base).sort(), ['prof']);
  } finally { rmSync(base, { recursive: true, force: true }); }
});

test('a v11 cookie raises UnsupportedCookieVersion, so connect.mjs knows to fall back', () => {
  const key = deriveKey(MOCK_KEYCHAIN_PASSWORD);
  assert.throws(() => decryptValue(key, Buffer.concat([Buffer.from('v11'), Buffer.alloc(16)]), 'x'), UnsupportedCookieVersion);
});
