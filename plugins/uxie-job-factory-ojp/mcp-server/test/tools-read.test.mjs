import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { makeHandlers } from '../core/tools.mjs';
import { tempDir } from './tmp.mjs';

const fx = (n) => readFileSync(new URL(`./fixtures/${n}`, import.meta.url), 'utf8');
const gwWith = (routes) => () => ({
  wwwPublic: async (path, { query } = {}) => routes.www(path, query),
  www: async (m, path, o = {}) => routes.www(path, o.query, o.form),
  api: async (m, path, o = {}) => routes.api(m, path, o),
  classify: () => null,
});
const tmpState = () => join(tempDir('ojp-state-'), 'state.json');
const state = { sessionFile: '/nonexistent', stateFile: '/tmp/ojp-test-state.json' };

test('search_jobs refuses an unknown skill id before touching the network', async () => {
  // NOTE: the brief's literal id (42) turns out to be a real skill in the current taxonomy
  // snapshot ("Marketing » Email Marketing » Sender"), validateSkillIds correctly accepts it.
  // Swapped in a guaranteed-unknown id so this test actually exercises the refusal path;
  // see task-6-report.md for the deviation writeup.
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => { throw new Error('should not be called'); } }) });
  const r = await h.search_jobs({ skill_ids: [24220, 999999999] });
  assert.equal(r.ok, false); assert.equal(r.code, 'VALIDATION_FAILED'); assert.deepEqual(r.data.unknown, [999999999]);
});

test('search_jobs sends skill_tags as CSV with the three type flags and parses cards', async () => {
  let q; const h = makeHandlers({ state, makeGw: gwWith({ www: (p, query) => { q = query; return { status: 200, html: fx('search-baseline.html'), loggedOut: false }; } }) });
  const r = await h.search_jobs({ skill_ids: [24220, 248], keyword: 'x', types: ['fullTime'], page: 2 });
  assert.equal(q.skill_tags, '24220,248'); assert.equal(q.jobkeyword, 'x'); assert.equal(q.fullTime, 'on'); assert.equal(q.gig, undefined);
  assert.equal(r.ok, true); assert.equal(r.data.jobs.length, 30); assert.equal(r.data.page, 2); assert.equal(r.data.offset, 30);
  assert.ok('capped' in r.data);
});

test('get_job parses the page and, with reports, inlines the employer flags', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({
    www: (p) => ({ status: 200, html: p.includes('/report-job/') ? JSON.stringify({ data: [{ report_type: 'Scam job post', reason: 'r', created_at: '2026-04-01 00:00:00', job_id: '1', title: 't' }] }) : fx('job-public.html'), loggedOut: false }) }) });
  const r = await h.get_job({ job_id: 5000001, include_reports: true });
  assert.equal(r.ok, true); assert.equal(r.data.employerId, 700001); assert.equal(r.data.reports.length, 1);
  assert.equal(r.data.reports[0].reporterName, undefined, 'reporter PII is not passed through');
});

test('list_skills searches the taxonomy', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({}) });
  const r = await h.list_skills({ query: 'highlevel' });
  assert.equal(r.ok, true); assert.equal(r.data.skills[0].id, 24220);
});

// --- Tests beyond the brief's four -----------------------------------------------------------

test('search_jobs requires at least a skill id or a keyword', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => { throw new Error('should not be called'); } }) });
  const r = await h.search_jobs({});
  assert.equal(r.ok, false); assert.equal(r.code, 'VALIDATION_FAILED');
});

test('search_jobs maps page to the offset PATH SEGMENT, not a query param, and page 1 hits the bare path', async () => {
  const seenPaths = [];
  const h = makeHandlers({ state, makeGw: () => ({
    www: async (m, path, { query } = {}) => { seenPaths.push(path); assert.equal(query.offset, undefined); return { status: 200, html: fx('search-baseline.html'), loggedOut: false }; },
    classify: () => null,
  }) });
  await h.search_jobs({ skill_ids: [24220], page: 1 });
  await h.search_jobs({ skill_ids: [24220], page: 3 });
  assert.equal(seenPaths[0], '/jobseekers/jobsearch');
  assert.equal(seenPaths[1], '/jobseekers/jobsearch/60');
});

test('search_jobs sets capped:true and a narrowing note when the site reports >=300 total', async () => {
  const html = 'Displaying 30 out of 300' + fx('search-baseline.html').replace(/Displaying \d+ out of \d+/, '');
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, loggedOut: false }) }) });
  const r = await h.search_jobs({ skill_ids: [24220] });
  assert.equal(r.data.capped, true);
  assert.match(r.data.note, /caps any search at 300/);
});

test('search_jobs computes hasMore true when more pages remain under the 300 cap', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: fx('search-baseline.html'), loggedOut: false }) }) });
  const r = await h.search_jobs({ skill_ids: [24220], page: 1 });
  // fixture reports "Displaying 30 out of 296" -> more pages remain
  assert.equal(r.data.hasMore, true);
});

test('search_jobs computes hasMore false on the last page', async () => {
  const html = fx('search-baseline.html').replace(/Displaying \d+ out of \d+/, 'Displaying 30 out of 296');
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, loggedOut: false }) }) });
  const r = await h.search_jobs({ skill_ids: [24220], page: 10 }); // offset 270 + shown 30 = 300, total 296 -> not < min(296,300)=296
  assert.equal(r.data.hasMore, false);
});

test('get_job with a dead session falls back to the public page and reports sessionUsed:false, employer:null', async () => {
  const h = makeHandlers({ state, makeGw: (opts) => { if (opts && opts.requireSession === undefined) { const e = new Error('no session'); e.code = 'SESSION_MISSING'; throw e; } return { wwwPublic: async () => ({ status: 200, html: fx('job-public.html'), loggedOut: false }), classify: () => null }; } });
  const r = await h.get_job({ job_id: 5000001 });
  assert.equal(r.ok, true);
  assert.equal(r.data.sessionUsed, false);
  assert.equal(r.data.alreadyApplied, null);
  assert.equal(r.data.employer, null, 'ABOUT THE EMPLOYER is session-gated; logged out it must be null, not a bug');
});

test('get_job on the public fallback path classifies a 429 as RATE_LIMITED, not NOT_FOUND', async () => {
  const h = makeHandlers({ state, makeGw: (opts) => { if (opts && opts.requireSession === undefined) { const e = new Error('no session'); e.code = 'SESSION_MISSING'; throw e; } return { wwwPublic: async () => ({ status: 429, html: '', loggedOut: false }), classify: (res) => (res.status === 429 ? { ok: false, code: 'RATE_LIMITED', detail: 'HTTP 429', remediation: 'Slow down.' } : null) }; } });
  const r = await h.get_job({ job_id: 5000001 });
  assert.equal(r.ok, false); assert.equal(r.code, 'RATE_LIMITED');
});

test('get_job on the public fallback path classifies a 500 as UPSTREAM_500, not NOT_FOUND', async () => {
  const h = makeHandlers({ state, makeGw: (opts) => { if (opts && opts.requireSession === undefined) { const e = new Error('no session'); e.code = 'SESSION_MISSING'; throw e; } return { wwwPublic: async () => ({ status: 500, html: '', loggedOut: false }), classify: (res) => (res.status >= 500 ? { ok: false, code: 'UPSTREAM_500', detail: 'HTTP 500', remediation: 'Do not retry unchanged.' } : null) }; } });
  const r = await h.get_job({ job_id: 5000001 });
  assert.equal(r.ok, false); assert.equal(r.code, 'UPSTREAM_500');
});

test('get_job on the public fallback path maps a login-page response to SESSION_MISSING, not SESSION_EXPIRED', async () => {
  const h = makeHandlers({ state, makeGw: (opts) => { if (opts && opts.requireSession === undefined) { const e = new Error('no session'); e.code = 'SESSION_MISSING'; throw e; } return { wwwPublic: async () => ({ status: 200, html: '<title>Login | OnlineJobs.ph</title>', loggedOut: true }), classify: (res, rail) => (rail === 'www' && res.loggedOut ? { ok: false, code: 'SESSION_EXPIRED', detail: 'login page', remediation: 'reconnect' } : null) }; } });
  const r = await h.get_job({ job_id: 5000001 });
  assert.equal(r.ok, false); assert.equal(r.code, 'SESSION_MISSING');
});

test('get_job deletes applyForm from the result even when a session is present', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: fx('job-public.html'), loggedOut: false }) }) });
  const r = await h.get_job({ job_id: 5000001 });
  assert.equal(r.ok, true);
  assert.equal('applyForm' in r.data, false);
});

test('get_job returns NOT_FOUND on a 404', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 404, html: '', loggedOut: false }) }) });
  const r = await h.get_job({ job_id: 999999999 });
  assert.equal(r.ok, false); assert.equal(r.code, 'NOT_FOUND');
});

test('get_employer_reports strips reporter PII from every returned field', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: JSON.stringify({ data: [{ report_type: 'Scam job post', reason: 'r', created_at: '2026-04-01 00:00:00', job_id: '1', title: 't', total_rank: '3', reporter_name: 'Real Name', reporter_id: 555 }] }), loggedOut: false }) }) });
  const r = await h.get_employer_reports({ employer_id: 700001 });
  assert.equal(r.ok, true);
  assert.deepEqual(Object.keys(r.data.reports[0]).sort(), ['createdAt', 'jobId', 'jobTitle', 'rank', 'reason', 'reportType']);
});

test('list_new_jobs filters by watermark, sorts newest first, honours limit, and can advance the watermark', async () => {
  const stateFile = tmpState();
  const localState = { ...state, stateFile, fetchImpl: async () => ({ text: async () => [10, 20, 30].map((id) => `<loc>https://www.onlinejobs.ph/jobseekers/job/x-${id}</loc>`).join('\n'), status: 200 }) };
  const h = makeHandlers({ state: localState, makeGw: gwWith({}) });
  const r = await h.list_new_jobs({ since_job_id: 10, limit: 1, advance_watermark: true });
  assert.equal(r.ok, true);
  assert.equal(r.data.newCount, 2); // 20 and 30
  assert.equal(r.data.jobs.length, 1); // limit
  assert.equal(r.data.jobs[0].id, 30); // newest first
  assert.equal(r.data.watermarkAdvanced, true);
  const saved = JSON.parse(readFileSync(stateFile, 'utf8'));
  assert.equal(saved.maxJobId, 30);
});

test('list_new_jobs falls back to the stored watermark when since_job_id is omitted', async () => {
  const stateFile = tmpState();
  writeFileSync(stateFile, JSON.stringify({ maxJobId: 20 }));
  const localState = { ...state, stateFile, fetchImpl: async () => ({ text: async () => [10, 20, 30].map((id) => `<loc>https://www.onlinejobs.ph/jobseekers/job/x-${id}</loc>`).join('\n'), status: 200 }) };
  const h = makeHandlers({ state: localState, makeGw: gwWith({}) });
  const r = await h.list_new_jobs({});
  assert.equal(r.ok, true);
  assert.equal(r.data.since, 20);
  assert.equal(r.data.newCount, 1); // only 30
});

test('list_new_jobs does NOT write the watermark when the sitemap parses zero entries, and says so', async () => {
  const stateFile = tmpState();
  writeFileSync(stateFile, JSON.stringify({ maxJobId: 100 }));
  const localState = { ...state, stateFile, fetchImpl: async () => ({ text: async () => '<urlset></urlset>', status: 200 }) };
  const h = makeHandlers({ state: localState, makeGw: gwWith({}) });
  const r = await h.list_new_jobs({ advance_watermark: true });
  assert.equal(r.ok, true);
  assert.equal(r.data.watermarkAdvanced, false);
  assert.match(r.data.note, /parsed zero entries/);
  const saved = JSON.parse(readFileSync(stateFile, 'utf8'));
  assert.equal(saved.maxJobId, 100, 'watermark must be untouched, not reset');
});

test('list_new_jobs never regresses the stored watermark below its current value', async () => {
  const stateFile = tmpState();
  writeFileSync(stateFile, JSON.stringify({ maxJobId: 100 }));
  // a stale/truncated sitemap serving ids below the stored watermark
  const localState = { ...state, stateFile, fetchImpl: async () => ({ text: async () => [40, 50].map((id) => `<loc>https://www.onlinejobs.ph/jobseekers/job/x-${id}</loc>`).join('\n'), status: 200 }) };
  const h = makeHandlers({ state: localState, makeGw: gwWith({}) });
  const r = await h.list_new_jobs({ advance_watermark: true });
  assert.equal(r.ok, true);
  assert.equal(r.data.watermarkAdvanced, true);
  const saved = JSON.parse(readFileSync(stateFile, 'utf8'));
  assert.equal(saved.maxJobId, 100, 'stored watermark must not regress to the stale sitemap max');
});

test('list_new_jobs reports ENGINE_ABORT when the sitemap does not answer 200', async () => {
  const localState = { ...state, stateFile: tmpState(), fetchImpl: async () => ({ text: async () => '', status: 503 }) };
  const h = makeHandlers({ state: localState, makeGw: gwWith({}) });
  const r = await h.list_new_jobs({});
  assert.equal(r.ok, false); assert.equal(r.code, 'ENGINE_ABORT');
});

test('auth_status reports missing when no session file exists', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({}) });
  const r = await h.auth_status({});
  assert.equal(r.ok, true);
  assert.equal(r.data.state, 'missing');
});

test('guard() refuses a tool argument that looks like a credential, before calling the handler', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => { throw new Error('should not be called'); } }) });
  const r = await h.search_jobs({ keyword: 'password: abc123456789012345678901' });
  assert.equal(r.ok, false); assert.equal(r.code, 'VALIDATION_FAILED');
});

// --- An unusable source is not an empty source: the vetting path ------------------------------
//
// get_employer_reports sits immediately before an irreversible send, and an agent reads
// `count:0, reports:[]` as "this employer is clean". `(body.data ?? [])` produced exactly that
// reassurance from a 200 whose body had drifted, was null, or was not an array at all.

for (const [label, payload] of [
  ['{"data":null}', JSON.stringify({ data: null })],
  ['{} (no data key at all)', JSON.stringify({})],
  ['{"data":{}} (an object, not a list)', JSON.stringify({ data: {} })],
  ['{"data":"none"} (a string)', JSON.stringify({ data: 'none' })],
]) {
  test(`get_employer_reports refuses a 200 whose body is ${label}, it must never read as "no reports"`, async () => {
    const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: payload, loggedOut: false }) }) });
    const r = await h.get_employer_reports({ employer_id: 700001 });
    assert.equal(r.ok, false, `must not answer ok with a clean-looking count: ${JSON.stringify(r)}`);
    assert.equal(r.code, 'ENGINE_ABORT');
    assert.match(r.detail, /NOT "no reports against this employer"/);
    assert.match(r.remediation, /Do NOT treat this employer as vetted or clean/);
  });
}

test('get_employer_reports still answers count:0 for a REAL empty list, a genuine zero is not an error', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: JSON.stringify({ data: [] }), loggedOut: false }) }) });
  const r = await h.get_employer_reports({ employer_id: 700001 });
  assert.equal(r.ok, true); assert.equal(r.data.count, 0); assert.deepEqual(r.data.reports, []);
});

test('get_job: a FAILED reports lookup leaves reports NULL, not [], "unknown" must be distinguishable from "none"', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({
    www: (p) => ({ status: 200, html: p.includes('/report-job/') ? JSON.stringify({ data: null }) : fx('job-public.html'), loggedOut: false }) }) });
  const r = await h.get_job({ job_id: 5000001, include_reports: true });
  assert.equal(r.ok, true);
  assert.equal(r.data.reports, null, 'an empty array here reads as "clean employer" while the error sits unread beside it');
  assert.equal(r.data.reportsError.ok, false);
  assert.equal(r.data.reportsError.code, 'ENGINE_ABORT');
});

test('get_job: a SUCCESSFUL but empty reports lookup is still an empty ARRAY, not null', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({
    www: (p) => ({ status: 200, html: p.includes('/report-job/') ? JSON.stringify({ data: [] }) : fx('job-public.html'), loggedOut: false }) }) });
  const r = await h.get_job({ job_id: 5000001, include_reports: true });
  assert.deepEqual(r.data.reports, []);
  assert.equal(r.data.reportsError, undefined);
});

// --- An unusable source is not an empty source: the search path -------------------------------
//
// list_new_jobs already guards its zero-entry case. search_jobs did not: if the "Displaying N out
// of M" phrase OR the card selector drifted, parseSearch returned {total:0, shown:0, jobs:[]} and
// search_jobs answered `ok`, which an agent reports to Test as "no jobs match today".

test('search_jobs REFUSES a page that matches neither the count header nor a single job card', async () => {
  const drifted = '<html><head><title>Search | OnlineJobs.ph</title></head><body><div class="results"><p>Nothing our selectors know about.</p></div></body></html>';
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: drifted, title: 'Search | OnlineJobs.ph', loggedOut: false }) }) });
  const r = await h.search_jobs({ skill_ids: [24220] });
  assert.equal(r.ok, false, 'a drifted page must not be reported as an empty result set');
  assert.equal(r.code, 'ENGINE_ABORT');
  assert.match(r.detail, /This is NOT "no jobs match"/);
});

test('search_jobs SUCCEEDS on a genuinely empty result set (header matched, "out of 0"), a real zero is not an error', async () => {
  const empty = '<html><head><title>Search | OnlineJobs.ph</title></head><body><h2>Displaying 0 out of 0</h2></body></html>';
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: empty, title: 'Search | OnlineJobs.ph', loggedOut: false }) }) });
  const r = await h.search_jobs({ skill_ids: [24220] });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.data.total, 0); assert.equal(r.data.jobs.length, 0);
  assert.equal(r.data.headerMatched, true);
});

// The SEVENTH instance of the invariant. On a header-only drift the cards still parse, so the call
// legitimately succeeds, but reporting the header's zero beside them (`total:0, shown:0,
// hasMore:false` next to thirty jobs) is arithmetically consistent and the most confident possible
// lie: an agent deciding whether to page further reads that zero and stops. The counts must come
// from the cards, and the number the page refused to give must stay UNKNOWN.
const noHeaderHtml = () => fx('search-baseline.html').replace(/Displaying \d+ out of \d+/, 'Results');

test('search_jobs on a HEADER-ONLY drift derives shown from the cards and leaves total UNKNOWN, never 0', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: noHeaderHtml(), loggedOut: false }) }) });
  const r = await h.search_jobs({ skill_ids: [24220] });
  assert.equal(r.ok, true);
  assert.equal(r.data.headerMatched, false, 'the parse-confidence signal must be visible to the caller');
  assert.equal(r.data.jobs.length, 30);
  assert.equal(r.data.total, null, 'total must be null (unknown), 0 next to thirty jobs is a claim, and a false one');
  assert.notEqual(r.data.total, 0);
  assert.equal(r.data.shown, 30, 'shown comes from the cards that actually parsed');
  assert.equal(r.data.capped, null, 'capped is derived from total, so it is unknown too');
  assert.match(r.data.note, /could not be read/);
});

test('search_jobs on a header-only drift computes hasMore from a FULL page, not from a total it does not have', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: noHeaderHtml(), loggedOut: false }) }) });
  const full = await h.search_jobs({ skill_ids: [24220], page: 1 });
  assert.equal(full.data.hasMore, true, '30 cards on a 30-per-page board means there may be more');

  // A page that did not fill: one card, no header. That is the last page, and it must say so
  // without inventing a total to compare against.
  const shortHtml = '<html><body><a href="/jobseekers/job/x-1"><div class="jobpost-cat-box"><h4>One</h4></div></a></body></html>';
  const short = await makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: shortHtml, loggedOut: false }) }) }).search_jobs({ skill_ids: [24220] });
  assert.equal(short.ok, true);
  assert.equal(short.data.shown, 1);
  assert.equal(short.data.total, null);
  assert.equal(short.data.hasMore, false, 'a page that did not fill is the last page');
});

test('a header that DID match still reports the real total, the unknown-count path must not leak into the normal one', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: fx('search-baseline.html'), loggedOut: false }) }) });
  const r = await h.search_jobs({ skill_ids: [24220] });
  assert.equal(r.data.headerMatched, true);
  assert.equal(typeof r.data.total, 'number');
  assert.equal(typeof r.data.capped, 'boolean');
});

test('get_job with a session tells a CLOSED job from an APPLIED one', async () => {
  const on = (html) => makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, loggedOut: false }) }) });
  const c = await on(fx('job-closed.html')).get_job({ job_id: 5000003 });
  assert.equal(c.ok, true);
  assert.equal(c.data.applyState, 'closed'); assert.equal(c.data.closed, true);
  assert.equal(c.data.alreadyApplied, null, 'a closed page says nothing about whether you applied: unknown, not true');
  const a = await on(fx('job-applied.html')).get_job({ job_id: 5000002 });
  assert.equal(a.data.applyState, 'applied'); assert.equal(a.data.alreadyApplied, true);
  assert.equal(a.data.appliedDate, '2026-09-10'); assert.equal(a.data.closed, false);
});

test('get_job with a session: an open job is alreadyApplied:false; no form and no marker is null, never true', async () => {
  const on = (html) => makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, loggedOut: false }) }) });
  const open = await on(fx('job-public.html').replace('</body>', '<form action="/apply" method="post"></form></body>')).get_job({ job_id: 5000001 });
  assert.equal(open.data.applyState, 'open'); assert.equal(open.data.alreadyApplied, false);
  const unknown = await on(fx('job-public.html')).get_job({ job_id: 5000001 });
  assert.equal(unknown.data.applyState, 'unknown'); assert.equal(unknown.data.alreadyApplied, null);
});

test('search and employer reports carry the session when there is one, session-less only as fallback', async () => {
  const used = [];
  const page = () => ({ status: 200, html: fx('search-baseline.html'), loggedOut: false });
  const withSession = () => ({ www: async (m, p) => { used.push(['www', p]); return page(); }, wwwPublic: async (p) => { used.push(['public', p]); return page(); }, classify: () => null });
  await makeHandlers({ state, makeGw: withSession }).search_jobs({ skill_ids: [24220] });
  assert.deepEqual(used.map(([k]) => k), ['www'], 'a live session means cookies on the search too, no mixed identity');
  used.length = 0;
  const noSession = () => ({
    www: async () => { const e = new Error('no session'); e.code = 'SESSION_MISSING'; throw e; },
    wwwPublic: async (p) => { used.push(['public', p]); return page(); }, classify: () => null });
  const r = await makeHandlers({ state, makeGw: noSession }).search_jobs({ skill_ids: [24220] });
  assert.equal(r.ok, true, 'search still works with no login at all');
  assert.deepEqual(used.map(([k]) => k), ['public']);
});

test('a job page is fetched at the URL the site itself links to, once search has seen the job', async () => {
  const paths = [];
  const gw = () => ({
    www: async (m, p) => { paths.push(p); return { status: 200, html: p.includes('jobsearch') ? fx('search-baseline.html') : fx('job-public.html'), loggedOut: false }; },
    wwwPublic: async (p) => { paths.push(p); return { status: 200, html: fx('job-public.html'), loggedOut: false }; },
    classify: () => null,
  });
  const h = makeHandlers({ state, makeGw: gw });
  const s = await h.search_jobs({ skill_ids: [24220] });
  const first = s.data.jobs[0];
  await h.get_job({ job_id: first.id });
  assert.equal(paths.at(-1), `/jobseekers/job/${first.slug}-${first.id}`, 'the slug search returned, not the bare id form');
  await h.get_job({ job_id: 999999 });
  assert.equal(paths.at(-1), '/jobseekers/job/job-999999', 'a job never seen still resolves by id');
});
