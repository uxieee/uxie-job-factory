import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { makeHandlers } from '../core/tools.mjs';
import { SessionError } from '../core/session.mjs';
import { CODES } from '../core/errors.mjs';
const fx = (n) => readFileSync(new URL(`./fixtures/${n}`, import.meta.url), 'utf8');
const state = { sessionFile: '/x', stateFile: '/tmp/s.json' };
// A job page WITH an apply form (the public fixture has none): inject one.
const jobWithForm = fx('job-public.html').replace('</body>', '<form action="/apply" method="post"><input type="hidden" name="csrf-token" value="C1"><input type="hidden" name="contact_email" value="BLOB"><input type="hidden" name="back_id" value="700001"><input type="hidden" name="job_id" value="5000001"><button type="submit">APPLY FOR THIS JOB</button></form></body>');
// Real logged-in pages, re-pointed at job 5000001 so they pass the rendered-job-id guard.
const appliedPage = fx('job-applied.html').replaceAll('5000002', '5000001');
const closedPage = fx('job-closed.html').replaceAll('5000003', '5000001');
const sent = '<h3>Job Application</h3><p>Awesome, you have successfully sent the email for your job application!</p>';

// The handler now takes a free, side-effect-free /message/sent SNAPSHOT before the send POST, then
// requires the post-send read-back to contain a thread that was NOT in that snapshot (a true
// differential, not a freshness heuristic). So the fake `api` must answer differently on the first
// call (pre-send snapshot: no existing thread) than on later calls (post-send read-back).
function fakeGw({ applied = false, readBack = true, page } = {}) {
  const log = [];
  let apiCalls = 0;
  return { log, makeGw: () => ({
    www: async (m, p, o = {}) => { log.push([m, p, o.form]); if (p.startsWith('/jobseekers/job/')) return { status: 200, html: page === 'closed' ? closedPage : page === 'unknown' ? fx('job-public.html') : applied ? appliedPage : jobWithForm, loggedOut: false }; if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html').replaceAll('5000004', '5000001'), loggedOut: false }; return { status: 200, html: sent, loggedOut: false }; },
    api: async () => {
      apiCalls += 1;
      if (apiCalls === 1) return { status: 200, json: { data: [] } };   // pre-send snapshot: nothing yet
      return { status: 200, json: { data: readBack ? [{ thread: { id: 1, job_id: 5000001, subject: 'S', hash_id: 'h1', apply_points: -3 }, latest_message_date: '2026-09-10T19:34:55Z' }] : [] } };
    },
    classify: () => null }) };
}
const sendCount = (log) => log.filter(([m, p, f]) => p === '/apply' && f && f['info[subject]']).length;
const noSend = sendCount;

test('without confirm: opens the composer, returns a preview, sends nothing', async () => {
  const { log, makeGw } = fakeGw();
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M' });
  assert.equal(r.ok, false); assert.equal(r.code, 'CONFIRM_REQUIRED');
  assert.equal(r.data.preview.points, 1); assert.equal(r.data.preview.applyPointsBefore, 60);
  assert.equal(noSend(log), 0, 'no send POST');
});

test('refuses an already-applied job outright, no flag can override it', async () => {
  const { log, makeGw } = fakeGw({ applied: true });
  const h = makeHandlers({ state, makeGw });
  const r = await h.apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.code, 'ALREADY_APPLIED');
  assert.equal(noSend(log), 0, 'no send POST for an already-applied job');
});

test('with confirm: sends the exact field set EXACTLY ONCE and proves it by differential read-back', async () => {
  const { log, makeGw } = fakeGw();
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, true); assert.equal(r.data.verified, true); assert.equal(r.data.threadHashId, 'h1'); assert.equal(r.data.pointsSpent, 3);
  assert.equal(r.data.proof, 'differential');
  assert.equal(sendCount(log), 1, 'exactly one send POST, a duplicate-send regression must fail this');
  const send = log.find(([m, p, f]) => p === '/apply' && f?.['info[subject]'])[2];
  assert.deepEqual(Object.keys(send).sort(), ['back_id', 'contact_email', 'contact_info', 'csrf-token', 'email_sent_count_today', 'info[email]', 'info[message]', 'info[name]', 'info[subject]', 'job_id', 'op', 'points', 'sent_to_e_id']);
  assert.equal(send.op, 'Send Email', 'the clicked button, without it the site treats the POST as a composer-open and sends nothing');
  assert.equal(send.points, '1'); assert.equal(send.job_id, '5000001');
});

test('banner without read-back → PARTIAL_SEND', async () => {
  const { makeGw } = fakeGw({ readBack: false });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'PARTIAL_SEND');
  assert.equal(r.data.sendIssued, true);
  assert.match(r.detail, /SEND POST WAS ISSUED/);
});

// --- Tests beyond the brief's four -----------------------------------------------------------

test('force:true is a dead/removed parameter, it cannot unlock a second application', async () => {
  const { log, makeGw } = fakeGw({ applied: true });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true, force: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'ALREADY_APPLIED');
  assert.equal(noSend(log), 0, 'passing force must not send when there is no form');
});

test('points exceeding the apply-point balance is refused before any send', async () => {
  const { log, makeGw } = fakeGw();
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', points: 100, confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'VALIDATION_FAILED');
  assert.equal(noSend(log), 0, 'no send POST when points exceed balance');
});

test('a composer that comes back for the wrong job aborts before sending', async () => {
  const log = [];
  const makeGw = () => ({
    www: async (m, p, o = {}) => {
      log.push([m, p, o.form]);
      if (p.startsWith('/jobseekers/job/')) return { status: 200, html: jobWithForm, loggedOut: false };
      if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html'), loggedOut: false }; // composer for a DIFFERENT job (5000004)
      return { status: 200, html: sent, loggedOut: false };
    },
    api: async () => ({ status: 200, json: { data: [] } }),
    classify: () => null,
  });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'ENGINE_ABORT');
  assert.equal(noSend(log), 0, 'no send POST when the composer is for the wrong job');
});

test('the rendered job page not matching the requested job_id aborts before the composer is even opened', async () => {
  const log = [];
  const makeGw = () => ({
    www: async (m, p, o = {}) => { log.push([m, p, o.form]); return { status: 200, html: jobWithForm, loggedOut: false }; }, // always renders job 5000001
    api: async () => ({ status: 200, json: { data: [] } }),
    classify: () => null,
  });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 999999, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'ENGINE_ABORT');
  assert.equal(log.length, 1, 'stopped after the job-page GET; never opened the composer');
});

test('missing subject or message is refused before any network call', async () => {
  const { log, makeGw } = fakeGw();
  const h = makeHandlers({ state, makeGw });
  const r1 = await h.apply_to_job({ job_id: 5000001, subject: '  ', message: 'M', confirm: true });
  assert.equal(r1.ok, false); assert.equal(r1.code, 'VALIDATION_FAILED');
  const r2 = await h.apply_to_job({ job_id: 5000001, subject: 'S', message: '', confirm: true });
  assert.equal(r2.ok, false); assert.equal(r2.code, 'VALIDATION_FAILED');
  assert.equal(log.length, 0, 'no network call at all when validation fails first');
});

test('the preview never leaks the contact_email blob read off the job page, nor does PARTIAL_SEND or a success payload', async () => {
  const { makeGw } = fakeGw();
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M' });
  assert.equal(r.ok, false);
  assert.equal(JSON.stringify(r).includes('BLOB'), false, 'contact_email value must not appear in the preview payload');

  const { makeGw: makeGwPartial } = fakeGw({ readBack: false });
  const rPartial = await makeHandlers({ state, makeGw: makeGwPartial }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(rPartial.code, 'PARTIAL_SEND');
  assert.equal(JSON.stringify(rPartial).includes('BLOB'), false, 'contact_email value must not appear in a PARTIAL_SEND payload');

  const { makeGw: makeGwOk } = fakeGw();
  const rOk = await makeHandlers({ state, makeGw: makeGwOk }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(rOk.ok, true);
  assert.equal(JSON.stringify(rOk).includes('BLOB'), false, 'contact_email value must not appear in the success payload');
});

// --- Fix round 1: CRITICAL 1 -------------------------------------------------------------------

test('a throw after the send POST (e.g. the api rail\'s bearer dying mid-apply) reports PARTIAL_SEND, never "nothing more was sent", and sent EXACTLY ONCE', async () => {
  const log = [];
  let apiCalls = 0;
  const makeGw = () => ({
    www: async (m, p, o = {}) => {
      log.push([m, p, o.form]);
      if (p.startsWith('/jobseekers/job/')) return { status: 200, html: jobWithForm, loggedOut: false };
      if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html').replaceAll('5000004', '5000001'), loggedOut: false };
      return { status: 200, html: sent, loggedOut: false };   // the send POST itself succeeds
    },
    api: async () => {
      apiCalls += 1;
      if (apiCalls === 1) return { status: 200, json: { data: [] } };   // pre-send snapshot succeeds
      throw new SessionError(CODES.BEARER_UNAVAILABLE, 'v2.onlinejobs.ph answered without an accessToken', 'RECONNECT');   // post-send read-back: the api rail's bearer died, a normal Tuesday
    },
    classify: () => null,
  });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false);
  assert.equal(r.code, 'PARTIAL_SEND', 'must not be ENGINE_ABORT/BEARER_UNAVAILABLE, the send already went out');
  assert.equal(r.data.sendIssued, true);
  assert.match(r.detail, /SEND POST WAS ISSUED/);
  assert.doesNotMatch(r.remediation.toLowerCase(), /reconnect it yourself|do not stop/, 'must not tell the caller to reconnect and retry, that would send a second message');
  assert.equal(sendCount(log), 1, 'the send POST was issued exactly once, proving the throw happened AFTER dispatch, not as a retry');
});

// --- Fix round 2: STILL OPEN 1, the read-back's failure fallback -----------------------------

function fakeGwFailedSnapshot({ freshDate, secondCallData } = {}) {
  const log = [];
  let apiCalls = 0;
  return { log, makeGw: () => ({
    www: async (m, p, o = {}) => { log.push([m, p, o.form]); if (p.startsWith('/jobseekers/job/')) return { status: 200, html: jobWithForm, loggedOut: false }; if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html').replaceAll('5000004', '5000001'), loggedOut: false }; return { status: 200, html: sent, loggedOut: false }; },
    api: async () => {
      apiCalls += 1;
      if (apiCalls === 1) return { status: 429, json: null };   // pre-send snapshot itself fails (rate limited), snapshotOk stays false
      return { status: 200, json: { data: secondCallData ?? [{ thread: { id: 1, job_id: 5000001, subject: 'S', hash_id: 'h1', apply_points: -3 }, latest_message_date: freshDate }] } };
    },
    classify: (res) => (res.status >= 400 ? { ok: false, code: 'RATE_LIMITED', detail: 'HTTP 429' } : null),
  }) };
}

test('snapshot failure + a fresh timestamp within 5 minutes of the send → verified via freshness, not an any-thread match', async () => {
  const { log, makeGw } = fakeGwFailedSnapshot({ freshDate: new Date().toISOString() });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.data.proof, 'freshness');
  assert.equal(r.data.threadHashId, 'h1');
  assert.equal(sendCount(log), 1);
});

test('snapshot failure + a STALE timestamp → PARTIAL_SEND, not an affirmed send (this is the bug the fallback must not re-admit)', async () => {
  const { makeGw } = fakeGwFailedSnapshot({ freshDate: '2020-01-01T00:00:00Z' });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false);
  assert.equal(r.code, 'PARTIAL_SEND');
  assert.equal(r.data.sendIssued, true);
});

test('snapshot failure + no thread for this job at all → PARTIAL_SEND, never verified:true', async () => {
  const { makeGw } = fakeGwFailedSnapshot({ secondCallData: [] });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false);
  assert.equal(r.code, 'PARTIAL_SEND');
});

test('a post-send thread with a null id can never serve as differential proof, even when the snapshot succeeded', async () => {
  const log = [];
  let apiCalls = 0;
  const makeGw = () => ({
    www: async (m, p, o = {}) => { log.push([m, p, o.form]); if (p.startsWith('/jobseekers/job/')) return { status: 200, html: jobWithForm, loggedOut: false }; if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html').replaceAll('5000004', '5000001'), loggedOut: false }; return { status: 200, html: sent, loggedOut: false }; },
    api: async () => {
      apiCalls += 1;
      if (apiCalls === 1) return { status: 200, json: { data: [] } };   // pre-send snapshot succeeds, empty
      // post-send: the only matching-job_id thread has a NULL id, must not be accepted as "not in the snapshot, therefore new"
      return { status: 200, json: { data: [{ thread: { id: null, job_id: 5000001, subject: 'S', hash_id: 'hnull', apply_points: -3 }, latest_message_date: new Date().toISOString() }] } };
    },
    classify: () => null,
  });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false, 'a null-id thread must not affirm the send');
  assert.equal(r.code, 'PARTIAL_SEND');
});

// --- Fix round 3: an absent or unusable snapshot is NOT an empty snapshot ---------------------
//
// Round 2 added a `TypeError` discriminator on the snapshot catch on the theory that only a
// programming error should surface. Round 3 reverts that: Node/undici throws
// `TypeError: fetch failed` for a genuine network failure, so that discriminator turned a routine
// pre-send network blip into an abort. Since the snapshot is a pre-send step, ANY failure to
// obtain it, malformed body, thrown error, whatever shape, must demote to the freshness
// fallback (or ultimately PARTIAL_SEND), never ENGINE_ABORT and never a silent "empty, therefore
// nothing sent yet" reading that lets a stale thread affirm the send.

function fakeGwMalformedSnapshot(snapshotResponse) {
  const log = [];
  let apiCalls = 0;
  return { log, makeGw: () => ({
    www: async (m, p, o = {}) => { log.push([m, p, o.form]); if (p.startsWith('/jobseekers/job/')) return { status: 200, html: jobWithForm, loggedOut: false }; if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html').replaceAll('5000004', '5000001'), loggedOut: false }; return { status: 200, html: sent, loggedOut: false }; },
    api: async () => {
      apiCalls += 1;
      if (apiCalls === 1) {
        if (typeof snapshotResponse === 'function') return snapshotResponse();   // may throw
        return snapshotResponse;   // a 200 with a malformed body
      }
      // post-send list: ONLY a stale, pre-existing thread (2020-dated), must never be read as new
      return { status: 200, json: { data: [{ thread: { id: 1, job_id: 5000001, subject: 'S', hash_id: 'hOLD', apply_points: -3 }, latest_message_date: '2020-01-01T00:00:00Z' }] } };
    },
    classify: () => null,
  }) };
}

test('reviewer\'s executed probe: snapshot 200/json:null + a post-send list with only a stale pre-existing thread → PARTIAL_SEND, never verified', async () => {
  const { log, makeGw } = fakeGwMalformedSnapshot({ status: 200, json: null });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false, JSON.stringify(r));
  assert.equal(r.code, 'PARTIAL_SEND');
  assert.notEqual(r.data?.threadHashId, 'hOLD');
  assert.equal(sendCount(log), 1);
});

test('snapshot 200/json:{data:null} → demotes to freshness (stale thread still refused, no ENGINE_ABORT)', async () => {
  const { makeGw } = fakeGwMalformedSnapshot({ status: 200, json: { data: null } });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false);
  assert.equal(r.code, 'PARTIAL_SEND');
});

test('snapshot 200/json:{data:{}} (non-iterable) → demotes to freshness, must not throw/abort', async () => {
  const { makeGw } = fakeGwMalformedSnapshot({ status: 200, json: { data: {} } });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false);
  assert.equal(r.code, 'PARTIAL_SEND');
  assert.notEqual(r.code, 'ENGINE_ABORT');
});

test('a snapshot fetch that rejects with TypeError(\'fetch failed\') demotes to freshness rather than aborting', async () => {
  const { makeGw } = fakeGwMalformedSnapshot(() => { throw new TypeError('fetch failed'); });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false);
  assert.notEqual(r.code, 'ENGINE_ABORT', 'a network TypeError on the pre-send snapshot must demote, not abort');
  assert.equal(r.code, 'PARTIAL_SEND');
});

test('a well-formed empty snapshot ({data:[]}) still counts as a real (differential) snapshot, a genuinely new thread still verifies', async () => {
  const { makeGw } = fakeGw();   // fakeGw's first api() call already answers {status:200, json:{data:[]}}
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.data.proof, 'differential');
});

test('guard() lets a legitimate cover letter through even when it contains a credential-shaped word', async () => {
  const { log, makeGw } = fakeGw();
  const message = 'Credentials: BS Computer Science, 5 years GoHighLevel experience. Password management is one of my specialties.';
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message, confirm: true });
  assert.notEqual(r.code, 'VALIDATION_FAILED', 'a cover letter mentioning "Credentials:"/"Password" must not be refused as a leaked credential');
  assert.equal(noSend(log) > 0 || r.ok === true, true);
});

// --- Fix round 4: an array that yields NO usable ids is also an unusable snapshot --------------
//
// `Array.isArray(data)` was still the same invariant broken one level in. `{data:[{}]}` and
// `{data:[{thread:{id:null}}]}` are arrays, so snapshotOk was set, snapshotIds stayed EMPTY, and
// the post-send `!snapshotIds.has(t.id)` then read a PRE-EXISTING thread as "absent from the
// snapshot, therefore new", verified:true, proof:'differential', on a send it never proved.
// Both shapes must demote to freshness, where the stale 2020-dated thread is correctly refused.

test('snapshot 200/{data:[{}]} (an array with zero usable ids) must NOT affirm a pre-existing thread', async () => {
  const { log, makeGw } = fakeGwMalformedSnapshot({ status: 200, json: { data: [{}] } });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false, `a stale thread must not be verified off an id-less snapshot: ${JSON.stringify(r)}`);
  assert.equal(r.code, 'PARTIAL_SEND');
  assert.notEqual(r.data?.threadHashId, 'hOLD');
  assert.equal(sendCount(log), 1);
});

test('snapshot 200/{data:[{thread:{id:null}}]} (ids present but all null) must NOT affirm a pre-existing thread', async () => {
  const { makeGw } = fakeGwMalformedSnapshot({ status: 200, json: { data: [{ thread: { id: null, job_id: 999, hash_id: 'hX' } }] } });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false, JSON.stringify(r));
  assert.equal(r.code, 'PARTIAL_SEND');
  assert.notEqual(r.data?.threadHashId, 'hOLD');
});

test('a snapshot array that DOES yield ids is still a real snapshot, a genuinely new thread verifies differentially', async () => {
  const log = [];
  let apiCalls = 0;
  const makeGw = () => ({
    www: async (m, p, o = {}) => { log.push([m, p, o.form]); if (p.startsWith('/jobseekers/job/')) return { status: 200, html: jobWithForm, loggedOut: false }; if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html').replaceAll('5000004', '5000001'), loggedOut: false }; return { status: 200, html: sent, loggedOut: false }; },
    api: async () => {
      apiCalls += 1;
      if (apiCalls === 1) return { status: 200, json: { data: [{ thread: { id: 7, job_id: 111, hash_id: 'hOther' } }] } };   // usable ids, none for this job
      return { status: 200, json: { data: [{ thread: { id: 9, job_id: 5000001, subject: 'S', hash_id: 'hNEW', apply_points: -3 }, latest_message_date: new Date().toISOString() }] } };
    },
    classify: () => null,
  });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.data.proof, 'differential');
  assert.equal(r.data.threadHashId, 'hNEW');
});

// --- Preview must equal the wire ---------------------------------------------------------------
//
// ok()/fail() scrub every string, so a cover letter containing "Credentials: BS Computer Science"
// was PREVIEWED as "Credentials: <redacted>" and SENT verbatim. Consent is the whole safety
// mechanism of this tool; the owner must approve the exact text that goes out.

test('the preview shows subject and message EXACTLY as they will be sent, the outbound scrub must not touch them', async () => {
  const { log, makeGw } = fakeGw();
  const subject = 'Test Jobseeker, credentials: BS Computer Science';
  const message = 'Credentials: BS Computer Science, 5 years GoHighLevel. Password management is one of my specialties.';
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject, message });
  assert.equal(r.code, 'CONFIRM_REQUIRED');
  assert.equal(r.data.preview.message, message, 'the previewed message must be byte-identical to what goes on the wire');
  assert.equal(r.data.preview.subject, subject, 'the previewed subject must be byte-identical to what goes on the wire');
  assert.equal(JSON.stringify(r).includes('<redacted>'), false, 'nothing in the preview may be redacted, a redacted preview is not what is sent');
  assert.equal(noSend(log), 0);
});

test('PARTIAL_SEND also carries the un-scrubbed preview, so the operator can see what may have gone out', async () => {
  const { makeGw } = fakeGw({ readBack: false });
  const message = 'Credentials: BS Computer Science.';
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message, confirm: true });
  assert.equal(r.code, 'PARTIAL_SEND');
  assert.equal(r.data.preview.message, message);
});

test('the verbatim exemption is scoped to subject/message only, site-read preview fields are still scrubbed', async () => {
  // The job page carries a Sanctum-shaped token in the employer name slot; it must NOT survive
  // into the preview just because subject/message next door are exempt.
  const leaky = jobWithForm.replace('<h1>', '<h1>100001|FAKEtokenFAKEtokenFAKEtokenFAKEtoken1234 ');
  const makeGw = () => ({
    www: async (m, p, o = {}) => { if (p.startsWith('/jobseekers/job/')) return { status: 200, html: leaky, loggedOut: false }; if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: fx('composer.html').replaceAll('5000004', '5000001'), loggedOut: false }; return { status: 200, html: sent, loggedOut: false }; },
    api: async () => ({ status: 200, json: { data: [] } }),
    classify: () => null,
  });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M' });
  assert.equal(r.code, 'CONFIRM_REQUIRED');
  assert.equal(JSON.stringify(r).includes('gX1yB4cAVtSBOWwBccyIh7jnfAzopaixS0Rn8B1x'), false, 'a token read off the SITE must still be scrubbed out of the preview');
});

// A missing apply form has three explanations and only one of them is "you already applied".
const opened = (log) => log.filter(([m, p]) => p === '/apply').length;

test('ALREADY_APPLIED is read off the page and carries the date the site shows', async () => {
  const { log, makeGw } = fakeGw({ applied: true });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'ALREADY_APPLIED');
  assert.equal(r.data.appliedDate, '2026-09-10');
  assert.equal(opened(log), 0, 'the composer is never opened');
});

test('a CLOSED job is refused as JOB_CLOSED, a closed post is not an application you made', async () => {
  const { log, makeGw } = fakeGw({ page: 'closed' });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, CODES.JOB_CLOSED);
  assert.doesNotMatch(r.detail, /already applied/i);
  assert.equal(opened(log), 0, 'the composer is never opened');
});

test('no form and NEITHER marker is ENGINE_ABORT, never ALREADY_APPLIED, an unexplained absence is not an answer', async () => {
  const { log, makeGw } = fakeGw({ page: 'unknown' });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'ENGINE_ABORT');
  assert.equal(opened(log), 0, 'the composer is never opened');
});

// The send button a browser clicks. Without `op=Send Email` the site reads the send as one more
// composer-open and nothing goes out, the plugin's first live send, 2026-09-11, did exactly that.
const liveComposer = fx('composer.html').replaceAll('5000004', '5000001');
const gwAnswering = ({ composer = liveComposer, sendAnswer = sent } = {}) => {
  const log = [];
  return { log, makeGw: () => ({
    www: async (m, p, o = {}) => { log.push([m, p, o.form]); if (p.startsWith('/jobseekers/job/')) return { status: 200, html: jobWithForm, loggedOut: false }; if (p === '/apply' && !o.form['info[subject]']) return { status: 200, html: composer, loggedOut: false }; return { status: 200, html: sendAnswer, title: 'Contact | OnlineJobs.ph', loggedOut: false }; },
    api: async () => ({ status: 200, json: { data: [] } }),
    classify: () => null }) };
};

test('a composer with no named submit control is refused BEFORE the send', async () => {
  const { log, makeGw } = gwAnswering({ composer: liveComposer.replace(/<button[^>]*name="op"[^>]*>/, '<button type="submit" class="btn">') });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.ok, false); assert.equal(r.code, 'ENGINE_ABORT');
  assert.equal(sendCount(log), 0, 'no send POST without the button');
});

test('a send the site answers with the composer again is PARTIAL_SEND, and says what came back', async () => {
  const { log, makeGw } = gwAnswering({ sendAnswer: liveComposer });
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(r.code, 'PARTIAL_SEND');
  assert.equal(r.data.response.reRenderedComposer, true);
  assert.equal(r.data.response.title, 'Contact | OnlineJobs.ph');
  assert.match(r.detail, /composer again/);
  assert.equal(sendCount(log), 1);
});

test('the preview shows the contact block the site appends, exactly as it will be sent', async () => {
  const { log, makeGw } = gwAnswering();
  const r = await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M' });
  assert.equal(r.code, 'CONFIRM_REQUIRED');
  assert.equal(r.data.preview.contactInfo, 'Test Jobseeker\nemail: jobseeker@example.com\nphone: 0000-000-0000');
  assert.equal(sendCount(log), 0);
});

test('a confirmed send waits a human beat in the composer; the preview waits for nothing', async () => {
  const mk = () => { const waits = []; const { log, makeGw } = gwAnswering(); const wrapped = () => ({ ...makeGw(), sleep: async (ms) => { waits.push(ms); } }); return { waits, log, makeGw: wrapped }; };
  const sent = mk();
  await makeHandlers({ state, makeGw: sent.makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', confirm: true });
  assert.equal(sent.waits.length, 1, 'exactly one deliberate pause');
  assert.ok(sent.waits[0] >= 6000, `paused ${sent.waits[0]}ms before sending`);
  const preview = mk();
  await makeHandlers({ state, makeGw: preview.makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M' });
  assert.deepEqual(preview.waits, [], 'nothing is being sent, so nothing to wait for');
});

test('an explicit points value is what goes on the wire', async () => {
  const { log, makeGw } = fakeGw();
  await makeHandlers({ state, makeGw }).apply_to_job({ job_id: 5000001, subject: 'S', message: 'M', points: 3, confirm: true });
  assert.equal(log.find(([, p, f]) => p === '/apply' && f?.['info[subject]'])[2].points, '3');
});
