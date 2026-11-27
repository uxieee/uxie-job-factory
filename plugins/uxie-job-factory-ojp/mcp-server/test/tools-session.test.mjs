import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeHandlers } from '../core/tools.mjs';

const state = { sessionFile: '/x', stateFile: '/tmp/s.json' };
const apiGw = (routes) => () => ({ api: async (m, p, o = {}) => routes(m, p, o), classify: (r) => (r.status >= 400 ? { ok: false, code: 'NOT_FOUND', detail: '', remediation: '' } : null) });

// --- The brief's four --------------------------------------------------------------------------

test('get_apply_points reads the string and returns a number', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 200, json: { total_apply_points: '54', jobseeker_id: 1000001 } })) });
  assert.deepEqual((await h.get_apply_points({})).data, { applyPoints: 54, jobseekerId: 1000001 });
});

test('bookmark_job posts {job_id, note} and PROVES it by read-back', async () => {
  const calls = []; let saved = false;
  const h = makeHandlers({ state, makeGw: apiGw((m, p, o) => { calls.push([m, p, o.json]); if (m === 'POST') { saved = true; return { status: 201, json: { job_id: 5000001, note_id: 9000001 } }; } return { status: 200, json: saved ? [{ id: 9000001, job_id: 5000001, note: 'n', job_title: 'T' }] : [] }; }) });
  const r = await h.bookmark_job({ job_id: 5000001, note: 'n' });
  assert.deepEqual(calls[0], ['POST', '/bookmarks', { job_id: 5000001, note: 'n' }]);
  assert.equal(r.ok, true); assert.equal(r.data.verified, true); assert.equal(r.data.bookmark.id, 9000001);
});

test('bookmark_job reports an unverified write as PARTIAL, not success', async () => {
  const h = makeHandlers({ state, makeGw: apiGw((m) => (m === 'POST' ? { status: 201, json: { job_id: false, note_id: 1 } } : { status: 200, json: [] })) });
  const r = await h.bookmark_job({ job_id: 5, note: '' });
  assert.equal(r.ok, false); assert.equal(r.code, 'PARTIAL_SEND');
});

test('get_thread: a numeric-looking id that 404s returns VALIDATION_FAILED with hash-id guidance', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 404, json: {} })) });
  const r = await h.get_thread({ hash_id: '9000002' });
  assert.equal(r.ok, false); assert.equal(r.code, 'VALIDATION_FAILED');
  assert.match(r.detail, /HASH id/);
});

test('get_thread: a numeric-looking id that 200s is NOT refused (the old false positive)', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 200, json: { data: [] } })) });
  const r = await h.get_thread({ hash_id: '9000002' });
  assert.equal(r.ok, true); assert.equal(r.data.messages.length, 0);
});

test('get_thread: a non-numeric id that 404s returns plain NOT_FOUND, not the hash guidance', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 404, json: {} })) });
  const r = await h.get_thread({ hash_id: 'abcdef12' });
  assert.equal(r.ok, false); assert.equal(r.code, 'NOT_FOUND');
});

// --- Beyond the brief ----------------------------------------------------------------------------

test('list_bookmarks handles a BARE array response (no envelope)', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 200, json: [{ id: 1, job_id: 5, note: 'n', job_title: 'T', job_date: 'd', job_updated_at: 'u' }] })) });
  const r = await h.list_bookmarks({});
  assert.equal(r.ok, true); assert.equal(r.data.count, 1);
  assert.deepEqual(r.data.bookmarks[0], { id: 1, jobId: 5, note: 'n', jobTitle: 'T', jobDate: 'd', jobUpdatedAt: 'u' });
});

test('list_bookmarks handles the {data,links,meta} envelope shape', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 200, json: { data: [{ id: 2, job_id: 6, note: '', job_title: 'X', job_date: null, job_updated_at: null }], links: {}, meta: {} } })) });
  const r = await h.list_bookmarks({});
  assert.equal(r.ok, true); assert.equal(r.data.count, 1); assert.equal(r.data.bookmarks[0].jobId, 6);
});

test('bookmark_job matches the read-back row by job_id even when other bookmarks exist', async () => {
  const h = makeHandlers({ state, makeGw: apiGw((m) => (m === 'POST'
    ? { status: 201, json: { job_id: 7, note_id: 9 } }
    : { status: 200, json: [{ id: 1, job_id: 3, note: 'other', job_title: 'A' }, { id: 9, job_id: 7, note: 'mine', job_title: 'B' }] })) });
  const r = await h.bookmark_job({ job_id: 7, note: 'mine' });
  assert.equal(r.ok, true); assert.equal(r.data.bookmark.id, 9); assert.equal(r.data.bookmark.note, 'mine');
});

test('get_thread attributes messages to the employer vs self and carries subject/job fields', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({
    status: 200,
    json: {
      data: [
        { message: { message_id: 1, body: 'hi', created: '2026-01-01' }, owner: { name: 'Acme Corp', employer_type: 1 }, thread: { subject: 'Re: Job', job_id: 5, job_title: 'Dev' } },
        { message: { message_id: 2, body: 'hello back', created: '2026-01-02' }, owner: { name: 'Test Jobseeker', employer_type: 0 }, thread: { subject: 'Re: Job', job_id: 5, job_title: 'Dev' } },
      ],
      meta: { total: 2 },
    },
  })) });
  const r = await h.get_thread({ hash_id: 'abcdef12' });
  assert.equal(r.ok, true);
  assert.equal(r.data.subject, 'Re: Job'); assert.equal(r.data.jobId, 5); assert.equal(r.data.jobTitle, 'Dev'); assert.equal(r.data.total, 2);
  assert.equal(r.data.messages[0].fromIsEmployer, true); assert.equal(r.data.messages[0].from, 'Acme Corp');
  assert.equal(r.data.messages[1].fromIsEmployer, false); assert.equal(r.data.messages[1].from, 'Test Jobseeker');
});

test('get_thread sends the hash id in the path and pagination in the query', async () => {
  const h = makeHandlers({ state, makeGw: apiGw((m, p, o) => {
    assert.equal(p, '/message/thread/abcdef12');
    assert.deepEqual(o.query, { page: 1, per_page: 20 });
    return { status: 200, json: { data: [] } };
  }) });
  const r = await h.get_thread({ hash_id: 'abcdef12' });
  assert.equal(r.ok, true); assert.equal(r.data.total, 0); assert.equal(r.data.messages.length, 0);
});

test('get_apply_points propagates the gateway error contract instead of throwing', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 404, json: {} })) });
  const r = await h.get_apply_points({});
  assert.equal(r.ok, false); assert.equal(r.code, 'NOT_FOUND');
});

test('bookmark_job never leaks a credential-shaped note argument', async () => {
  const h = makeHandlers({ state, makeGw: apiGw(() => ({ status: 200, json: [] })) });
  const r = await h.bookmark_job({ job_id: 1, password: 'hunter2secretvalue' });
  assert.equal(r.ok, false); assert.equal(r.code, 'VALIDATION_FAILED');
});

// --- `total` provenance: an instrument that cannot be vacuous --------------------------------
//


// list_applications reads message/sent, an application IS a sent thread. message/jobs, which it
// used to read, is a partial subset that omits recent applications and does not move on a send
// (PROOF-LEDGER row 50), so a no-send gate that diffed it proved nothing.
const st = { sessionFile: '/x', stateFile: '/tmp/ojp-s.json' };
const sentRow = (id, job, hash, points = -3, unread = false) => ({ unread_status: unread, latest_message_date: '2026-09-11T01:46:05.000000Z', thread: { id, job_id: job, subject: `s${id}`, hash_id: hash, job_hash_id: `j${job}`, apply_points: points } });
const sentGw = (pages) => { const calls = []; return { calls, makeGw: () => ({ api: async (m, p, o = {}) => { calls.push([p, o.query]); return { status: 200, json: pages[(o.query?.page ?? 1) - 1] }; }, classify: () => null }) }; };

test('list_applications reads message/sent, never message/jobs, walks every page, one row per job', async () => {
  const { calls, makeGw } = sentGw([
    { data: [sentRow(3, 5000004, 'h3'), sentRow(2, 5000005, 'h2')], meta: { total: 3, last_page: 2 } },
    { data: [sentRow(1, 5000005, 'h1', -5)], meta: { total: 3, last_page: 2 } },
  ]);
  const r = await makeHandlers({ state: st, makeGw }).list_applications({});
  assert.equal(r.ok, true);
  assert.ok(calls.every(([p]) => p === '/message/sent'), 'message/jobs is not the applications list');
  assert.deepEqual(calls.map(([, q]) => q.page), [1, 2]);
  assert.equal(r.data.total, 3); assert.equal(r.data.totalSource, 'meta'); assert.equal(r.data.complete, true);
  assert.equal(r.data.jobs, 2, 'two threads on one job are one application');
  assert.equal(r.data.newestThreadId, 3);
  assert.deepEqual(r.data.applications.map((a) => [a.jobId, a.threadHashId, a.pointsSpent]), [[5000004, 'h3', 3], [5000005, 'h2', 3]]);
});

test('list_applications with a page reads just that page', async () => {
  const { calls, makeGw } = sentGw([{ data: [] }, { data: [sentRow(1, 1, 'h1')], meta: { total: 101, last_page: 2 } }]);
  const r = await makeHandlers({ state: st, makeGw }).list_applications({ page: 2, per_page: 100 });
  assert.equal(calls.length, 1); assert.equal(calls[0][1].page, 2);
  assert.equal(r.data.complete, null); assert.equal(r.data.total, 101);
});

test('list_applications marks a row-count fallback as totalSource:"rows", it is not evidence about the account', async () => {
  const { makeGw } = sentGw([{ data: [sentRow(1, 1, 'h1')] }]);
  const r = await makeHandlers({ state: st, makeGw }).list_applications({});
  assert.equal(r.data.total, 1); assert.equal(r.data.totalSource, 'rows');
});

test('a message/sent body with no data array is ENGINE_ABORT, never "no applications"', async () => {
  const { makeGw } = sentGw([{ meta: { total: 5 } }]);
  const r = await makeHandlers({ state: st, makeGw }).list_applications({});
  assert.equal(r.ok, false); assert.equal(r.code, 'ENGINE_ABORT');
});
