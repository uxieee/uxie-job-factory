import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { readSession, writeSession, sessionStatus, SessionError, cookieHeader } from '../core/session.mjs';

const tmp = () => join(mkdtempSync(join(tmpdir(), 'ojp-')), 'session.json');

test('missing file → SESSION_MISSING with a remediation naming ojp-connect', () => {
  const f = tmp();
  assert.throws(() => readSession({ sessionFile: f }), (e) => e instanceof SessionError && e.code === 'SESSION_MISSING' && /ojp-connect/.test(e.remediation));
  assert.equal(sessionStatus({ sessionFile: f }).state, 'missing');
});

test('round-trips a session and reports claims, never values', () => {
  const f = tmp();
  writeSession({ version: 1, cookies: { ci_session: 'S', cf_clearance: 'C', ojv2hs: 'V' }, jobseekerId: 1000001, name: 'Test',
    capturedAt: '2026-09-11T00:00:00Z', ciSessionExpiresAt: '2099-01-01T00:00:00Z', ojv2hsExpiresAt: null }, { sessionFile: f });
  const s = readSession({ sessionFile: f });
  assert.equal(s.jobseekerId, 1000001);
  assert.equal(cookieHeader(s.cookies), 'ci_session=S; cf_clearance=C; ojv2hs=V');
  const st = sessionStatus({ sessionFile: f });
  assert.equal(st.state, 'ok'); assert.equal(st.jobseekerId, 1000001);
  assert.equal(/"ci_session"|"ojv2hs"|"cf_clearance"/.test(JSON.stringify(st)), false);
});

test('expired ci_session → SESSION_EXPIRED', () => {
  const f = tmp();
  writeSession({ version: 1, cookies: { ci_session: 'S' }, jobseekerId: 1, ciSessionExpiresAt: '2000-01-01T00:00:00Z' }, { sessionFile: f });
  assert.throws(() => readSession({ sessionFile: f }), (e) => e.code === 'SESSION_EXPIRED');
});
