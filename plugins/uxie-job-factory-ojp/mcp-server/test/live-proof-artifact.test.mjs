// Coverage for live-proof.mjs's pure artifact-history/pointer-preservation logic (Defect 3) and
// its three-way exit-code mapping (Defect 4). These are exported specifically so they can be
// tested without running the gate itself (which needs network + a real session), importing
// live-proof.mjs must never make a network call or spawn the gate; that is enforced by the
// `isMainModule` guard in the script itself, not by anything in this file.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  parsePointerStatus, shouldUpdatePointer, buildArtifactBody, gateStatusToExit, GATE_STATUS, EXIT,
} from '../scripts/live-proof.mjs';

test('gateStatusToExit maps the three states to the three documented exit codes', () => {
  assert.equal(gateStatusToExit(GATE_STATUS.PASS), EXIT.PASS);
  assert.equal(gateStatusToExit(GATE_STATUS.PASS), 0);
  assert.equal(gateStatusToExit(GATE_STATUS.NOT_EXERCISED), EXIT.NOT_EXERCISED);
  assert.equal(gateStatusToExit(GATE_STATUS.NOT_EXERCISED), 2);
  assert.equal(gateStatusToExit(GATE_STATUS.FAIL), EXIT.FAIL);
  assert.equal(gateStatusToExit(GATE_STATUS.FAIL), 1);
});

test('parsePointerStatus reads the machine marker and degrades safely when absent', () => {
  const body = buildArtifactBody({ rows: [], gateOutcome: 'x', gateStatus: GATE_STATUS.PASS, applicationsBefore: 1, applicationsAfter: 1, timestamp: '2026-01-01T00:00:00.000Z' });
  assert.equal(parsePointerStatus(body), 'pass');
  assert.equal(parsePointerStatus('# no marker here'), null);
  assert.equal(parsePointerStatus(''), null);
  assert.equal(parsePointerStatus(undefined), null);
  assert.equal(parsePointerStatus('<!-- gate-status: not_exercised -->'), 'not_exercised');
  assert.equal(parsePointerStatus('<!-- gate-status: fail -->'), 'fail');
});

test('shouldUpdatePointer: never lets a run that is not PASS clobber a pointer that recorded PASS', () => {
  assert.equal(shouldUpdatePointer({ previousStatus: GATE_STATUS.PASS, currentStatus: GATE_STATUS.FAIL }), false);
  assert.equal(shouldUpdatePointer({ previousStatus: GATE_STATUS.PASS, currentStatus: GATE_STATUS.NOT_EXERCISED }), false);
});

test('shouldUpdatePointer: every other combination updates normally', () => {
  assert.equal(shouldUpdatePointer({ previousStatus: GATE_STATUS.PASS, currentStatus: GATE_STATUS.PASS }), true);
  assert.equal(shouldUpdatePointer({ previousStatus: GATE_STATUS.FAIL, currentStatus: GATE_STATUS.NOT_EXERCISED }), true);
  assert.equal(shouldUpdatePointer({ previousStatus: GATE_STATUS.NOT_EXERCISED, currentStatus: GATE_STATUS.FAIL }), true);
  assert.equal(shouldUpdatePointer({ previousStatus: null, currentStatus: GATE_STATUS.FAIL }), true);
  assert.equal(shouldUpdatePointer({ previousStatus: null, currentStatus: GATE_STATUS.PASS }), true);
  assert.equal(shouldUpdatePointer({ previousStatus: GATE_STATUS.FAIL, currentStatus: GATE_STATUS.PASS }), true);
});

test('buildArtifactBody embeds a parseable marker matching the given status and reports the exit code', () => {
  const body = buildArtifactBody({
    rows: [{ name: 'auth_status', ok: true, code: null, summary: 'state=ok' }],
    gateOutcome: 'CONFIRM_REQUIRED as expected; applications total unchanged (56)',
    gateStatus: GATE_STATUS.PASS,
    applicationsBefore: 56,
    applicationsAfter: 56,
    timestamp: '2026-09-11T00:00:00.000Z',
  });
  assert.match(body, /<!-- gate-status: pass -->/);
  assert.match(body, /gate status: pass \(exit code 0\)/);
  assert.match(body, /\| auth_status \| ✅ \| state=ok \|/);
  assert.match(body, /sent threads before=56 after=56/);
});

test('gateTotal counts ONLY an envelope-backed total, a row-count fallback is not a reading', async () => {
  const { gateTotal } = await import('../scripts/live-proof.mjs');
  assert.equal(gateTotal({ ok: true, data: { total: 56, totalSource: 'meta' } }), 56);
  assert.equal(gateTotal({ ok: true, data: { total: 0, totalSource: 'meta' } }), 0, 'a real zero from meta is still a reading');
  // The vacuous pass this closes: a malformed-but-200 body falls back to rows.length on BOTH
  // sides of the gate, diffs 0 -> 0, and "proves" nothing was sent while measuring nothing.
  assert.equal(gateTotal({ ok: true, data: { total: 0, totalSource: 'rows' } }), null);
  assert.equal(gateTotal({ ok: true, data: { total: 12, totalSource: 'rows' } }), null);
  assert.equal(gateTotal({ ok: false, code: 'SESSION_EXPIRED' }), null);
  assert.equal(gateTotal(undefined), null);
});

test('summariseGetJob prints reports=unknown for a null (failed) lookup instead of throwing the row away', async () => {
  const { summariseGetJob } = await import('../scripts/live-proof.mjs');
  // After the reports fix a FAILED lookup answers null. `d.reports.length` threw on it, run()
  // caught the throw, and the committed artifact lost the whole row to "(summary unavailable)".
  assert.equal(summariseGetJob({ employerId: 1, alreadyApplied: false, reports: null, linksMasked: true }),
    'employer=1 alreadyApplied=false reports=unknown masked=true');
  assert.equal(summariseGetJob({ employerId: 1, alreadyApplied: false, reports: [], linksMasked: false }),
    'employer=1 alreadyApplied=false reports=0 masked=false');
  assert.equal(summariseGetJob({ employerId: 2, alreadyApplied: true, reports: [{}, {}], linksMasked: false }),
    'employer=2 alreadyApplied=true reports=2 masked=false');
});
