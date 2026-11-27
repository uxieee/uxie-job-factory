import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { writeSession } from '../core/session.mjs';
import { CODES } from '../core/errors.mjs';
import { makeGateway } from '../core/gateway.mjs';

const sess = () => { const f = join(mkdtempSync(join(tmpdir(), 'ojp-')), 's.json'); writeSession({ version: 1, cookies: { ci_session: 'S', cf_clearance: 'C', ojv2hs: 'V' }, jobseekerId: 1 }, { sessionFile: f }); return f; };
const resp = (status, body, type = 'text/html') => ({ status, headers: new Headers({ 'content-type': type }), text: async () => body, url: '' });
const noSleep = { sleepImpl: async () => {}, randomImpl: () => 0.5 };

test('www sends the three cookies, the UA, and reads the login page as loggedOut', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => { calls.push({ url, init }); return resp(200, '<title>Login | OnlineJobs.ph</title>'); };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  const r = await gw.www('GET', '/jobseekers/bookmarked_jobs');
  assert.equal(calls[0].url, 'https://www.onlinejobs.ph/jobseekers/bookmarked_jobs');
  assert.equal(calls[0].init.headers.cookie, 'ci_session=S; cf_clearance=C; ojv2hs=V');
  assert.match(calls[0].init.headers['user-agent'], /Chrome\/152/);
  assert.equal(r.loggedOut, true);
  assert.equal(gw.classify(r, 'www').code, 'SESSION_EXPIRED');
});

test('www POST encodes a form body and carries the content-type', async () => {
  let seen; const fetchImpl = async (url, init) => { seen = init; return resp(200, '<title>Contact | OnlineJobs.ph</title>'); };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  await gw.www('POST', '/apply', { form: { 'csrf-token': 'X', job_id: '1', 'info[subject]': 'a b' } });
  assert.equal(seen.method, 'POST');
  assert.equal(seen.headers['content-type'], 'application/x-www-form-urlencoded');
  assert.equal(seen.body, 'csrf-token=X&job_id=1&info%5Bsubject%5D=a+b');
});

test('api recovers the bearer from the v2 page once, sends it, and re-mints on 401', async () => {
  const calls = [];
  let mint = 0; let first = true;
  const fetchImpl = async (url, init) => {
    calls.push(url);
    if (url.startsWith('https://v2.onlinejobs.ph/jobseekers')) { mint++; return resp(200, `x\\"accessToken\\":\\"${mint}0000|${'a'.repeat(40)}\\"y`); }
    if (first) { first = false; return resp(401, '{"message":"Unauthenticated."}', 'application/json'); }
    return resp(200, JSON.stringify({ auth: init.headers.authorization }), 'application/json');
  };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  const r = await gw.api('GET', '/users/profile');
  assert.equal(r.status, 200);
  assert.equal(r.json.auth, `Bearer 20000|${'a'.repeat(40)}`, 're-minted after the 401');
  assert.equal(mint, 2);
  await gw.api('GET', '/users/profile');
  assert.equal(mint, 2, 'cached after that');
});

test('api throws BEARER_UNAVAILABLE when the v2 page has no token', async () => {
  const gw = makeGateway({ sessionFile: sess(), fetchImpl: async () => resp(200, '<title>Login</title>'), ...noSleep });
  await assert.rejects(() => gw.api('GET', '/users/profile'), (e) => e.code === 'BEARER_UNAVAILABLE');
});

test('wwwPublic works with no session file at all', async () => {
  let seen; const gw = makeGateway({ sessionFile: '/nonexistent', requireSession: false, fetchImpl: async (u, i) => { seen = i; return resp(200, 'Displaying 30 out of 296'); }, ...noSleep });
  const r = await gw.wwwPublic('/jobseekers/jobsearch', { query: { skill_tags: '24220', isFromJobsearchForm: 1 } });
  assert.equal(r.status, 200); assert.equal(seen.headers.cookie, undefined);
});

// --- additional coverage beyond the brief's floor ---

test('classify maps every status the brief specifies', async () => {
  const gw = makeGateway({ sessionFile: sess(), fetchImpl: async () => resp(200, ''), ...noSleep });
  assert.equal(gw.classify({ status: 404 }, 'www').code, CODES.NOT_FOUND);
  assert.equal(gw.classify({ status: 403 }, 'www').code, CODES.ACCESS_DENIED);
  assert.equal(gw.classify({ status: 429 }, 'api').code, CODES.RATE_LIMITED);
  assert.equal(gw.classify({ status: 500 }, 'api').code, CODES.UPSTREAM_500);
  assert.equal(gw.classify({ status: 503 }, 'api').code, CODES.UPSTREAM_500);
  assert.equal(gw.classify({ status: 200, loggedOut: false }, 'www'), null);
  assert.equal(gw.classify({ status: 200, json: {} }, 'api'), null);
});

test('classify treats a repeated 401 on the api rail as SESSION_EXPIRED', async () => {
  const gw = makeGateway({ sessionFile: sess(), fetchImpl: async () => resp(200, ''), ...noSleep });
  assert.equal(gw.classify({ status: 401 }, 'api').code, CODES.SESSION_EXPIRED);
});

test('www throws SessionError when requireSession and no session file exists', async () => {
  // requireSession loads the session eagerly at construction time, so the throw happens here,
  // not inside the first call, a caller must not swallow makeGateway() itself in a try/catch.
  assert.throws(() => makeGateway({ sessionFile: '/nonexistent', fetchImpl: async () => resp(200, ''), ...noSleep }),
    (e) => e.code === 'SESSION_MISSING');
});

test('www throttle waits the configured base+jitter between calls on the same rail', async () => {
  const sleeps = [];
  const seams = { sleepImpl: async (ms) => { sleeps.push(ms); }, randomImpl: () => 0.5 };
  let now = 1_000_000;
  const realNow = Date.now;
  Date.now = () => now;
  try {
    const gw = makeGateway({ sessionFile: sess(), fetchImpl: async () => resp(200, '<title>x</title>'), ...seams });
    await gw.www('GET', '/a');
    assert.equal(sleeps.length, 0, 'no wait before the first call');
    await gw.www('GET', '/b');
    assert.equal(sleeps.length, 1, 'second call on the same rail is throttled');
    assert.equal(sleeps[0], 2000, 'randomImpl()=0.5 contributes zero jitter, so the wait is exactly the 2000ms base');
  } finally { Date.now = realNow; }
});

test('api throttle uses the smaller api-rail budget, independent of the www rail', async () => {
  const sleeps = [];
  const seams = { sleepImpl: async (ms) => { sleeps.push(ms); }, randomImpl: () => 0.5 };
  let now = 2_000_000;
  const realNow = Date.now;
  Date.now = () => now;
  try {
    const fetchImpl = async (url) => (url.startsWith('https://v2.onlinejobs.ph')
      ? resp(200, `\\"accessToken\\":\\"10000|${'a'.repeat(40)}\\"`)
      : resp(200, '{}', 'application/json'));
    const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...seams });
    await gw.api('GET', '/users/profile');
    const before = sleeps.length;
    await gw.api('GET', '/users/profile');
    assert.equal(sleeps.length, before + 1);
    assert.equal(sleeps[sleeps.length - 1], 300, 'api rail base is 300ms with zero jitter at randomImpl()=0.5');
  } finally { Date.now = realNow; }
});

// --- fix round 1 ---

test('www POST form array values encode one field per element, nulls/undefined skipped like encodeQuery', async () => {
  let seen; const fetchImpl = async (url, init) => { seen = init; return resp(200, '<title>Contact | OnlineJobs.ph</title>'); };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  await gw.www('POST', '/apply', { form: { tag: ['a', 'b'], job_id: '1', dropped_null: null, dropped_undef: undefined } });
  assert.equal(seen.body, 'tag=a&tag=b&job_id=1');
});

test('a 401-triggered re-mint burst throttles both the re-mint fetch and the retried request on the api budget', async () => {
  const sleeps = [];
  const seams = { sleepImpl: async (ms) => { sleeps.push(ms); }, randomImpl: () => 0.5 };
  let now = 4_000_000;
  const realNow = Date.now;
  Date.now = () => now;
  try {
    let unauthorizedOnce = true;
    const fetchImpl = async (url) => {
      if (url.startsWith('https://v2.onlinejobs.ph')) return resp(200, `\\"accessToken\\":\\"10000|${'a'.repeat(40)}\\"`);
      if (unauthorizedOnce) { unauthorizedOnce = false; return resp(401, '{}', 'application/json'); }
      return resp(200, '{}', 'application/json');
    };
    const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...seams });
    await gw.api('GET', '/users/profile');
    // Inside this one call: mint#1 is the very first throttle() ever on the rail so it never waits
    // (last.api starts at 0); the first request then waits (sleep #1). The 401 forces bearer=null
    // and a retry: mint#2's throttle now sees a primed last.api and waits (sleep #2), then the
    // retried request waits again (sleep #3), proving the re-mint fetch is no longer untouched.
    assert.deepEqual(sleeps, [300, 300, 300], 'request throttle, re-mint throttle, retried-request throttle, all on the api budget');
  } finally { Date.now = realNow; }
});

// Header realism. The plugin used to send three headers where Chrome sends fifteen; the gap, not
// the UA string, is what reads as a script in a server log. (The TLS/HTTP2 fingerprint is a layer
// below fetch() and is deliberately NOT addressed, see the gateway comment.)
test('www sends the header set a Chrome navigation carries', async () => {
  let seen; const fetchImpl = async (u, init) => { seen = init; return resp(200, '<title>x</title>'); };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  await gw.www('GET', '/jobseekers/jobsearch');
  const h = seen.headers;
  assert.match(h.accept, /^text\/html,application\/xhtml\+xml/);
  assert.equal(h['accept-language'], 'en-US,en;q=0.9');
  assert.match(h['sec-ch-ua'], /"Google Chrome";v="152"/);
  assert.equal(h['sec-ch-ua-mobile'], '?0');
  assert.equal(h['sec-ch-ua-platform'], '"macOS"');
  assert.equal(h['sec-fetch-dest'], 'document');
  assert.equal(h['sec-fetch-mode'], 'navigate');
  assert.equal(h['sec-fetch-user'], '?1');
  assert.equal(h['upgrade-insecure-requests'], '1');
  assert.equal(h['sec-fetch-site'], 'none', 'nothing to come from yet');
  assert.equal('referer' in h, false, 'a first navigation has no referer');
});

test('www keeps a referer chain, and a form POST carries an origin', async () => {
  const seen = []; const fetchImpl = async (u, init) => { seen.push({ u, h: init.headers }); return { ...resp(200, '<title>x</title>'), url: u }; };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  await gw.www('GET', '/jobseekers/jobsearch');
  await gw.www('GET', '/jobseekers/job/some-slug-5000004');
  assert.equal(seen[1].h.referer, 'https://www.onlinejobs.ph/jobseekers/jobsearch');
  assert.equal(seen[1].h['sec-fetch-site'], 'same-origin');
  await gw.www('POST', '/apply', { form: { job_id: '1' } });
  assert.equal(seen[2].h.referer, 'https://www.onlinejobs.ph/jobseekers/job/some-slug-5000004', 'the apply POST comes from the job page');
  assert.equal(seen[2].h.origin, 'https://www.onlinejobs.ph', 'a browser form POST states its origin');
  assert.equal(seen[2].h['content-type'], 'application/x-www-form-urlencoded');
});

test('www lets a caller override the referer', async () => {
  let seen; const fetchImpl = async (u, init) => { seen = init; return resp(200, '<title>x</title>'); };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  await gw.www('GET', '/jobseekers/job/x-1', { referer: 'https://www.onlinejobs.ph/jobseekers/bookmarked_jobs' });
  assert.equal(seen.headers.referer, 'https://www.onlinejobs.ph/jobseekers/bookmarked_jobs');
});

test('api sends the v2 app\'s XHR headers, not a navigation\'s', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, h: init.headers });
    if (url.startsWith('https://v2.onlinejobs.ph')) return resp(200, `x\\"accessToken\\":\\"10000|${'a'.repeat(40)}\\"y`);
    return resp(200, '{}', 'application/json');
  };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  await gw.api('GET', '/users/profile');
  const mint = calls[0], xhr = calls[1];
  assert.equal(mint.h['sec-fetch-dest'], 'document', 'the bearer mint IS a page load');
  assert.equal(xhr.h.accept, 'application/json, text/plain, */*');
  assert.equal(xhr.h.origin, 'https://v2.onlinejobs.ph');
  assert.equal(xhr.h.referer, 'https://v2.onlinejobs.ph/');
  assert.equal(xhr.h['sec-fetch-mode'], 'cors');
  assert.equal(xhr.h['sec-fetch-dest'], 'empty');
  assert.equal(xhr.h['sec-fetch-site'], 'same-site');
  assert.equal(xhr.h['accept-language'], 'en-US,en;q=0.9');
  assert.equal('upgrade-insecure-requests' in xhr.h, false, 'an XHR is not a navigation');
});

test('a same-origin background request is not a navigation and does not disturb the referer chain', async () => {
  const seen = []; const fetchImpl = async (u, init) => { seen.push({ u, h: init.headers }); return { ...resp(200, '[]', 'application/json'), url: u }; };
  const gw = makeGateway({ sessionFile: sess(), fetchImpl, ...noSleep });
  await gw.www('GET', '/jobseekers/job/x-1');
  await gw.www('GET', '/report-job/flagged-jobs', { query: { employer_id: 1 }, kind: 'xhr' });
  await gw.www('GET', '/jobseekers/job/x-2');
  const xhr = seen[1].h;
  assert.equal(xhr.accept, 'application/json, text/plain, */*');
  assert.equal(xhr['sec-fetch-dest'], 'empty');
  assert.equal(xhr['sec-fetch-mode'], 'cors');
  assert.equal(xhr['sec-fetch-site'], 'same-origin');
  assert.equal(xhr.origin, 'https://www.onlinejobs.ph');
  assert.equal('upgrade-insecure-requests' in xhr, false);
  assert.equal(xhr.referer, 'https://www.onlinejobs.ph/jobseekers/job/x-1', 'sent FROM the page you are on');
  assert.equal(seen[2].h.referer, 'https://www.onlinejobs.ph/jobseekers/job/x-1', 'the JSON call never became the current page');
});
