// Integration coverage for scripts/connect.mjs's cookie-store DISCOVERY (Defect 1): when no
// chrome-devtools-mcp profile anywhere has an onlinejobs.ph login, connect.mjs must still exit 2
// with the "log in" message, and must name a real profile path it actually checked, never a
// stale hardcoded one. No network call happens on this path: connect.mjs exits before its first
// fetch once it finds no ci_session cookie.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { DatabaseSync } from 'node:sqlite';
import { mkdirSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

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
  const home = mkdtempSync(join(tmpdir(), 'ojp-connect-home-'));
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
  const home = mkdtempSync(join(tmpdir(), 'ojp-connect-home-'));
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
