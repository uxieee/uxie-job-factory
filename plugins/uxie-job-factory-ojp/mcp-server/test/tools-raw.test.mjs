import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeHandlers } from '../core/tools.mjs';

const state = { sessionFile: '/x', stateFile: '/tmp/s.json' };
const gwWith = (routes) => () => ({
  www: async (m, path, o = {}) => routes.www?.(m, path, o) ?? { status: 200, html: '<title>t</title>', loggedOut: false },
  api: async (m, path, o = {}) => routes.api?.(m, path, o) ?? { status: 200, json: { ok: true } },
  classify: () => null,
});

// --- path shape ------------------------------------------------------------------------------

test('raw_request refuses a path that does not start with /, before touching the network', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => { throw new Error('should not be called'); }, api: () => { throw new Error('should not be called'); } }) });
  const r = await h.raw_request({ rail: 'api', path: 'message/unread-count' });
  assert.equal(r.ok, false); assert.equal(r.code, 'VALIDATION_FAILED');
});

// --- write gate --------------------------------------------------------------------------------

test('raw_request refuses a non-GET method without confirm:true and sends NOTHING', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => { throw new Error('should not be called'); }, api: () => { throw new Error('should not be called'); } }) });
  const r = await h.raw_request({ rail: 'api', method: 'POST', path: '/bookmarks', body: { job_id: 1 } });
  assert.equal(r.ok, false); assert.equal(r.code, 'CONFIRM_REQUIRED');
});

test('raw_request sends a POST once confirm:true is passed', async () => {
  let called = null;
  const h = makeHandlers({ state, makeGw: gwWith({ api: (m, p, o) => { called = [m, p, o]; return { status: 201, json: { job_id: 1 } }; } }) });
  const r = await h.raw_request({ rail: 'api', method: 'POST', path: '/bookmarks', body: { job_id: 1 }, confirm: true });
  assert.equal(r.ok, true);
  assert.deepEqual(called, ['POST', '/bookmarks', { query: undefined, json: { job_id: 1 } }]);
});

// --- rail routing ------------------------------------------------------------------------------

test('raw_request GET on the api rail returns status + json', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ api: () => ({ status: 200, json: { unread: 3 } }) }) });
  const r = await h.raw_request({ rail: 'api', path: '/message/unread-count' });
  assert.equal(r.ok, true); assert.deepEqual(r.data, { status: 200, json: { unread: 3 } });
});

test('raw_request GET on the www rail returns status/title/length/htmlHead, not the full page', async () => {
  const html = `<title>Bookmarked</title>${'x'.repeat(5000)}`;
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, title: 'Bookmarked', loggedOut: false }) }) });
  const r = await h.raw_request({ rail: 'www', path: '/jobseekers/bookmarked_jobs' });
  assert.equal(r.ok, true);
  assert.equal(r.data.status, 200); assert.equal(r.data.title, 'Bookmarked'); assert.equal(r.data.length, html.length);
  assert.equal(r.data.htmlHead.length, 4000);
});

test('raw_request refuses every write on the www rail, even with confirm:true, without touching the network', async () => {
  const h = makeHandlers({ state, makeGw: () => { throw new Error('must not be reached'); } });
  for (const method of ['POST', 'PUT', 'DELETE']) {
    const r = await h.raw_request({ rail: 'www', method, path: '/jobseekers/save_search', body: { name: 's' }, confirm: true });
    assert.equal(r.ok, false, method);
    assert.equal(r.code, 'VALIDATION_FAILED');
    assert.match(r.detail, /read-only/);
  }
});

for (const path of ['/index.php/apply', '/apply;x=1', '/apply.html', '/x/apply', '/%2561pply', '/index.php%2Fapply', '/apply%3Bx']) {
  test(`raw_request refuses a send-endpoint variant on GET too: ${path}`, async () => {
    const h = makeHandlers({ state, makeGw: () => { throw new Error('must not be reached'); } });
    const r = await h.raw_request({ rail: 'www', path });
    assert.equal(r.code, 'VALIDATION_FAILED');
    assert.match(r.detail, /SEND endpoint/);
  });
}

test('htmlHead redacts content= on a credential-named meta tag', async () => {
  const html = '<title>t</title><meta name="csrf-token" content="METASECRET123"><meta name="viewport" content="width=1">';
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, title: 't', loggedOut: false }) }) });
  const r = await h.raw_request({ rail: 'www', path: '/x' });
  assert.equal(r.data.htmlHead.includes('METASECRET123'), false);
  assert.ok(r.data.htmlHead.includes('width=1'));
});

test('raw_request classifies a bad response instead of returning ok:true', async () => {
  const gw = () => ({ www: async () => ({ status: 500, html: '', loggedOut: false }), api: async () => ({ status: 200, json: {} }), classify: (res) => (res.status >= 500 ? { ok: false, code: 'UPSTREAM_500', detail: 'HTTP 500', remediation: '' } : null) });
  const h = makeHandlers({ state, makeGw: gw });
  const r = await h.raw_request({ rail: 'www', path: '/whatever' });
  assert.equal(r.ok, false); assert.equal(r.code, 'UPSTREAM_500');
});

// --- The send endpoint is not reachable through here ------------------------------------------
//
// `/apply` on www IS the job-application send. Through raw_request a POST with confirm:true would
// skip the preview, the ALREADY_APPLIED refusal, the wrong-job guards AND the new-thread
// read-back in one call. Until now it was blocked only by an accident, guard()'s credential scan
// refuses a `contact_email` key and the send cannot be built without one. An incidental defence
// is not a defence, and it is undocumented, so nothing tells a caller why the door is shut.

for (const [label, args] of [
  ['POST with confirm:true', { rail: 'www', method: 'POST', path: '/apply', body: { 'info[subject]': 's', 'info[message]': 'm', points: '3' }, confirm: true }],
  ['POST without confirm', { rail: 'www', method: 'POST', path: '/apply', body: { 'info[subject]': 's' } }],
  ['GET', { rail: 'www', path: '/apply' }],
  ['a trailing slash', { rail: 'www', method: 'POST', path: '/apply/', confirm: true }],
  ['a query string', { rail: 'www', method: 'POST', path: '/apply?job_id=5000001', confirm: true }],
]) {
  test(`raw_request refuses /apply on the www rail (${label}) and names apply_to_job, sending NOTHING`, async () => {
    const h = makeHandlers({ state, makeGw: gwWith({ www: () => { throw new Error('the send endpoint must never be reached through raw_request'); }, api: () => { throw new Error('should not be called'); } }) });
    const r = await h.raw_request(args);
    assert.equal(r.ok, false, `must be refused: ${JSON.stringify(r)}`);
    assert.equal(r.code, 'VALIDATION_FAILED');
    assert.match(r.detail, /SEND endpoint/);
    assert.match(r.remediation, /Use apply_to_job/);
  });
}

test('raw_request does NOT refuse a different www path that merely starts with the same letters', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html: '<title>t</title>', loggedOut: false }) }) });
  const r = await h.raw_request({ rail: 'www', path: '/applications' });
  assert.equal(r.ok, true);
});

test('raw_request does NOT refuse /apply on the API rail (different host, not the send endpoint)', async () => {
  const h = makeHandlers({ state, makeGw: gwWith({ api: () => ({ status: 200, json: { x: 1 } }) }) });
  const r = await h.raw_request({ rail: 'api', path: '/apply' });
  assert.equal(r.ok, true);
});

// --- htmlHead must not hand back credentials in ATTRIBUTE form --------------------------------
//
// README claims no credential ever appears in a tool result. The contract scrub only knows
// `label: value` / `label=value`; an HTML form writes `name="csrf-token" value="…"`, which that
// rule never matched, so a live CSRF token and the per-job contact_email blob passed through.

test('raw_request www: htmlHead redacts credential-named input attributes (csrf-token, contact_email)', async () => {
  const html = '<title>Apply</title><form><input type="hidden" name="csrf-token" value="LIVECSRF0123456789">'
    + '<input type="hidden" name="contact_email" value="deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdead">'
    + '<input value="ojv2hsVALUE" name="ojv2hs" type="hidden">'
    + '<input type="hidden" name="job_id" value="5000001"></form>';
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, title: 'Apply', loggedOut: false }) }) });
  const r = await h.raw_request({ rail: 'www', path: '/jobseekers/job/x-5000001' });
  assert.equal(r.ok, true);
  assert.equal(r.data.htmlHead.includes('LIVECSRF0123456789'), false, 'a live CSRF token must not leave in a tool result');
  assert.equal(r.data.htmlHead.includes('deadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdeadbeefdead'), false, 'the contact_email blob must not leave in a tool result');
  assert.equal(r.data.htmlHead.includes('ojv2hsVALUE'), false, 'value-before-name attribute order must be caught too');
  assert.match(r.data.htmlHead, /<redacted>/);
  assert.ok(r.data.htmlHead.includes('5000001'), 'non-credential fields must survive, this is still a debugging tool');
});

// --- The /apply refusal must be applied to what the ORIGIN will be asked for -------------------
//
// gateway.mjs builds `${WWW}${path}` and hands it to fetch, and WHATWG normalises before the
// request goes out: '/jobseekers/../apply' IS 'https://www.onlinejobs.ph/apply'. Testing the
// caller's raw string alone checked something the server never sees, so the refusal was walkable
// with three extra characters, leaving the send endpoint guarded only by the incidental
// credential-scan defence the fix itself called insufficient.

for (const [label, path] of [
  ['one level up', '/jobseekers/../apply'],
  ['two levels up', '/a/b/../../apply'],
  ['percent-encoded dots', '/jobseekers/%2e%2e/apply'],
  ['traversal with a trailing slash', '/jobseekers/../apply/'],
]) {
  test(`raw_request refuses a traversal that resolves onto the send endpoint (${label}) without touching the network`, async () => {
    const h = makeHandlers({ state, makeGw: () => { throw new Error('the gateway must never be constructed for a refused path'); } });
    const r = await h.raw_request({ rail: 'www', method: 'POST', path, body: { 'info[subject]': 's' }, confirm: true });
    assert.equal(r.ok, false, `must be refused: ${JSON.stringify(r)}`);
    assert.equal(r.code, 'VALIDATION_FAILED');
  });
}

for (const [label, path] of [
  ['a single-dot segment', '/./apply'],
  ['a doubled leading slash', '//apply'],
  ['a percent-encoded letter', '/%61pply'],
  ['all three at once', '//%2e/%61pply'],
]) {
  test(`raw_request refuses a path that RESOLVES onto the send endpoint without any ".." (${label})`, async () => {
    // These are the cases the ".." rejection cannot see. They pin the normalisation itself: the
    // check must read what the origin will be asked for, not the caller's raw string.
    const h = makeHandlers({ state, makeGw: () => { throw new Error('the gateway must never be constructed for a refused path'); } });
    const r = await h.raw_request({ rail: 'www', method: 'POST', path, body: { 'info[subject]': 's' }, confirm: true });
    assert.equal(r.ok, false, `must be refused: ${JSON.stringify(r)}`);
    assert.equal(r.code, 'VALIDATION_FAILED');
    assert.match(r.detail, /SEND endpoint/, 'and refused AS the send endpoint, not incidentally');
    assert.match(r.detail, /resolves to/);
  });
}

test('a `..` segment is refused outright on BOTH rails, whatever it resolves to, silently normalising one is how the next bypass gets written', async () => {
  const h = makeHandlers({ state, makeGw: () => { throw new Error('the gateway must never be constructed for a refused path'); } });
  for (const args of [
    { rail: 'www', path: '/jobseekers/../bookmarked_jobs' },
    { rail: 'api', path: '/message/../message/sent' },
  ]) {
    const r = await h.raw_request(args);
    assert.equal(r.ok, false);
    assert.equal(r.code, 'VALIDATION_FAILED');
    assert.match(r.detail, /contains a "\.\." segment/);
  }
});

test('a plain /apply is still refused, and an ordinary path still works, the traversal fix narrowed nothing', async () => {
  const hRefuse = makeHandlers({ state, makeGw: () => { throw new Error('must not be reached'); } });
  const refused = await hRefuse.raw_request({ rail: 'www', path: '/apply' });
  assert.equal(refused.code, 'VALIDATION_FAILED');
  assert.match(refused.detail, /SEND endpoint/);

  let seen = null;
  const hOk = makeHandlers({ state, makeGw: gwWith({ www: (m, p) => { seen = p; return { status: 200, html: '<title>Bookmarked</title>', title: 'Bookmarked', loggedOut: false }; } }) });
  const r = await hOk.raw_request({ rail: 'www', path: '/jobseekers/bookmarked_jobs' });
  assert.equal(r.ok, true);
  assert.equal(seen, '/jobseekers/bookmarked_jobs', 'an ordinary path is passed through untouched');
});

test('htmlHead strips credentials BEFORE the 4 KB slice, an <input> straddling the cut must not escape', async () => {
  // The tag must STRADDLE the cut in the way that matters: the start of its value inside the first
  // 4000 chars, its closing `>` outside them. Slicing first then truncates the tag mid-value, the
  // tag regex (which needs a closing `>`) no longer matches it, and the visible half of the
  // credential survives the strip. A fixture whose value falls wholly past the cut proves nothing.
  const prefix = '<title>Apply</title>';
  const tag = `<input type="hidden" name="csrf-token" value="STRADDLINGSECRET${'x'.repeat(400)}">`;
  const html = prefix + 'y'.repeat(3900 - prefix.length) + tag;
  assert.ok(html.indexOf('STRADDLINGSECRET') < 4000, 'the secret must START inside the cut');
  assert.ok(html.indexOf('>', 3900 + 10) > 4000, 'and the tag must CLOSE outside it');
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, title: 'Apply', loggedOut: false }) }) });
  const r = await h.raw_request({ rail: 'www', path: '/jobseekers/job/x-1' });
  assert.equal(r.ok, true);
  assert.equal(r.data.htmlHead.includes('STRADDLINGSECRET'), false, 'strip the whole page, then slice, never the other way round');
  assert.equal(r.data.length, html.length, 'length still reports the WHOLE page, not the redacted excerpt');
});

test('htmlHead redacts an UNQUOTED credential attribute value', async () => {
  const html = '<title>t</title><input type=hidden name=csrf-token value=UNQUOTEDSECRET123><input name=job_id value=5000001>';
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, title: 't', loggedOut: false }) }) });
  const r = await h.raw_request({ rail: 'www', path: '/x' });
  assert.equal(r.data.htmlHead.includes('UNQUOTEDSECRET123'), false);
  assert.ok(r.data.htmlHead.includes('5000001'), 'non-credential fields still survive');
});

test('raw_request refuses apply routed through the query string', async () => {
  const h = makeHandlers({ state, makeGw: () => { throw new Error('must not be reached'); } });
  for (const args of [{ path: '/index.php?/apply' }, { path: '/?%2Fapply' }, { path: '/index.php', query: { '/apply': '' } }]) {
    const r = await h.raw_request({ rail: 'www', ...args });
    assert.equal(r.code, 'VALIDATION_FAILED', JSON.stringify(args));
    assert.match(r.detail, /SEND endpoint/);
  }
});

test('htmlHead redacts data-* values on a credential-named tag', async () => {
  const html = '<title>t</title><input name="csrf-token" type="hidden" data-token=DATASECRET1 data-v="DATASECRET2">';
  const h = makeHandlers({ state, makeGw: gwWith({ www: () => ({ status: 200, html, title: 't', loggedOut: false }) }) });
  const r = await h.raw_request({ rail: 'www', path: '/x' });
  assert.equal(/DATASECRET/.test(r.data.htmlHead), false);
  assert.match(r.data.htmlHead, /name="csrf-token" type="hidden"/);
});
