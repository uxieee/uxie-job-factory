// Integration coverage for scripts/connect.mjs's cookie-store DISCOVERY (Defect 1): when no
// chrome-devtools-mcp profile anywhere has an onlinejobs.ph login, connect.mjs must still exit 2
// with the "log in" message, and must name a real profile path it actually checked, never a
// stale hardcoded one. No network call happens on this path: connect.mjs exits before its first
// fetch once it finds no ci_session cookie.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { DatabaseSync } from 'node:sqlite';
import { existsSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tempDir } from './tmp.mjs';

const scriptPath = fileURLToPath(new URL('../scripts/connect.mjs', import.meta.url));

function makeEmptyProfile(baseDir, profileName) {
  const dir = join(baseDir, profileName, 'Default');
  mkdirSync(dir, { recursive: true });
  const dbPath = join(dir, 'Cookies');
  const db = new DatabaseSync(dbPath);
  db.exec('create table cookies (host_key text, name text, encrypted_value blob, expires_utc integer, path text, is_httponly integer)');
  db.prepare('insert into cookies values (?,?,?,?,?,?)').run('.example.com', 'other', Buffer.from('x'), 0, '/', 0);
  db.close();
  return dbPath;
}

test('connect.mjs exits 2 with the log-in message when no chrome-devtools profile has onlinejobs.ph rows, naming the checked path', () => {
  const home = tempDir('ojp-connect-home-');
  const base = join(home, '.cache', 'chrome-devtools-mcp');
  const profilePaths = [makeEmptyProfile(base, 'chrome-profile'), makeEmptyProfile(base, 'profile-misc')];
  const sessionFile = join(home, 'session.json');

  const r = spawnSync(process.execPath, [scriptPath, '--session-file', sessionFile], {
    env: { ...process.env, HOME: home },
    encoding: 'utf8',
  });

  assert.equal(r.status, 2);
  assert.match(r.stderr, /Log in at https:\/\/www\.onlinejobs\.ph\/login in THAT browser profile/);
  // It must report which store it actually chose, that store's path must be one of the real
  // profiles it scanned, not the old hardcoded chrome-profile path by coincidence-only.
  assert.match(r.stderr, /connect: using cookie store /);
  assert.ok(profilePaths.some((p) => r.stderr.includes(p)), 'stderr should name one of the scanned profile paths');
});

test('connect.mjs --cookies override bypasses discovery and is used verbatim', () => {
  const home = tempDir('ojp-connect-home-');
  const base = join(home, '.cache', 'chrome-devtools-mcp');
  makeEmptyProfile(base, 'profile-decoy'); // present but must be ignored, override wins
  const overridePath = makeEmptyProfile(home, 'explicit-override');
  const sessionFile = join(home, 'session.json');

  const r = spawnSync(process.execPath, [scriptPath, '--session-file', sessionFile, '--cookies', overridePath], {
    env: { ...process.env, HOME: home },
    encoding: 'utf8',
  });

  assert.equal(r.status, 2); // still no login there, but it must have used the override path, not discovery
  assert.match(r.stderr, /explicit --cookies override/);
  assert.ok(r.stderr.includes(overridePath));
  assert.ok(!r.stderr.includes('profile-decoy'));
});

test('connect.mjs falls back to headless Chrome when the store mixes v10 and v11 rows', () => {
  const home = tempDir('ojp-connect-home-');
  try {
    const dbPath = join(home, 'Cookies');
    const db = new DatabaseSync(dbPath);
    db.exec('create table cookies (host_key text, name text, encrypted_value blob, expires_utc integer, path text, is_httponly integer)');
    const ins = db.prepare('insert into cookies values (?,?,?,?,?,?)');
    ins.run('.onlinejobs.ph', '_ga', Buffer.concat([Buffer.from('v10'), Buffer.alloc(32, 1)]), 0, '/', 0);
    ins.run('www.onlinejobs.ph', 'ci_session', Buffer.concat([Buffer.from('v11'), Buffer.alloc(32, 2)]), 0, '/', 1);
    db.close();
    // A fake `security` first on PATH: the real macOS Keychain is never asked, even if the
    // fallback breaks, and the test fails if the lookup is reached at all.
    const bin = join(home, 'bin');
    const called = join(home, 'security-called');
    mkdirSync(bin);
    writeFileSync(join(bin, 'security'), `#!/bin/sh\ntouch "${called}"\nexit 1\n`, { mode: 0o755 });
    // A Chrome path that does not exist: the fallback is reached, then fails without any network.
    const r = spawnSync(process.execPath, [scriptPath, '--session-file', join(home, 'session.json'), '--cookies', dbPath], {
      env: { ...process.env, HOME: home, OJP_CHROME_PATH: join(home, 'no-chrome'), PATH: `${bin}:${process.env.PATH}` },
      encoding: 'utf8',
    });
    assert.match(r.stderr, /unsupported cookie encryption version \(v11\); asking a headless Chrome/);
    assert.match(r.stderr, /cannot read the cookie store through Chrome either/);
    assert.equal(r.status, 1);
    assert.equal(existsSync(called), false, 'the Keychain lookup must not run');
  } finally { rmSync(home, { recursive: true, force: true }); }
});
