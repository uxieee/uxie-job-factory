// The reconnect-takes-effect invariant. The first version of the gateway cache memoised one
// gateway per process forever; a gateway reads the session file exactly once, so after
// /ojp-connect rewrote that file every tool went on using the DEAD cookies until the server was
// restarted, while auth_status, which reads the file directly, reported state:'ok', and the
// RECONNECT remediation promised the retry would work. These tests pin the invalidation.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { makeGatewayFactory } from '../core/gw-cache.mjs';
import { writeSession } from '../core/session.mjs';

const sessionJson = (ci) => ({ version: 1, cookies: { ci_session: ci, ojv2hs: 'v', cf_clearance: 'c' }, jobseekerId: 1, capturedAt: new Date().toISOString() });

test('the gateway is memoised while the session file is unchanged (the bearer must survive between calls)', () => {
  let built = 0;
  const makeGw = makeGatewayFactory({ sessionFile: '/x/session.json', makeGateway: () => ({ id: ++built }), statImpl: () => ({ ino: 1, mtimeMs: 100, size: 10 }) });
  assert.equal(makeGw({}), makeGw({}));
  assert.equal(built, 1, 'a second call must not re-build (and so must not re-mint the bearer)');
});

test('rewriting the session file invalidates the cached gateway, no restart needed', () => {
  let built = 0;
  let stat = { ino: 1, mtimeMs: 100, size: 10 };
  const makeGw = makeGatewayFactory({ sessionFile: '/x/session.json', makeGateway: () => ({ id: ++built }), statImpl: () => stat });
  const first = makeGw({});
  stat = { ino: 2, mtimeMs: 100, size: 10 };   // writeSession() renames a temp file over the target: new inode, maybe same ms
  const second = makeGw({});
  assert.notEqual(first, second, 'a reconnect must not keep serving the dead cookies');
  assert.equal(built, 2);
  assert.equal(makeGw({}), second, 'and the new one is then cached in its turn');
});

test('the public and session gateways are cached separately and invalidate independently of each other', () => {
  const built = [];
  let stat = { ino: 1, mtimeMs: 100, size: 10 };
  const makeGw = makeGatewayFactory({ sessionFile: '/x/session.json', makeGateway: (o) => { const g = { requireSession: o.requireSession }; built.push(g); return g; }, statImpl: () => stat });
  const pub = makeGw({ requireSession: false });
  const ses = makeGw({});
  assert.notEqual(pub, ses);
  assert.equal(built.length, 2);
  stat = { ino: 9, mtimeMs: 900, size: 12 };
  assert.notEqual(makeGw({ requireSession: false }), pub);
  assert.notEqual(makeGw({}), ses);
});

test('an absent session file stamps without throwing, and appearing later invalidates the cache', () => {
  let built = 0;
  const dir = mkdtempSync(join(tmpdir(), 'ojp-gw-'));
  const sessionFile = join(dir, 'session.json');
  const makeGw = makeGatewayFactory({ sessionFile, makeGateway: () => ({ id: ++built }) });
  const before = makeGw({ requireSession: false });          // no file on disk yet
  assert.equal(makeGw({ requireSession: false }), before);
  writeFileSync(sessionFile, JSON.stringify(sessionJson('a')));
  assert.notEqual(makeGw({ requireSession: false }), before, 'the file appearing must invalidate the "absent" stamp');
});

test('END TO END on the real filesystem: a rewritten session file yields a gateway that sends the NEW cookie', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'ojp-gw-live-'));
  const sessionFile = join(dir, 'session.json');
  writeSession(sessionJson('OLD-COOKIE'), { sessionFile });

  const seen = [];
  const fetchImpl = async (url, init) => { seen.push(init.headers.cookie); return { status: 200, url, text: async () => '<title>ok</title>' }; };
  // The real gateway, only with fetch and sleep stubbed, this exercises readSession for real.
  const { makeGateway } = await import('../core/gateway.mjs');
  const makeGw = makeGatewayFactory({ sessionFile, makeGateway: (o) => makeGateway({ sessionFile, fetchImpl, sleepImpl: async () => {}, ...o }) });

  await makeGw({}).www('GET', '/jobseekers/job/x-1');
  writeSession(sessionJson('NEW-COOKIE'), { sessionFile });   // /ojp-connect ran
  await makeGw({}).www('GET', '/jobseekers/job/x-1');

  assert.match(seen[0], /OLD-COOKIE/);
  assert.match(seen[1], /NEW-COOKIE/, 'after a reconnect the very next call must use the new cookies, with no restart');
});
