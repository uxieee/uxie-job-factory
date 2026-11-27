import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CODES, ok, fail, scrubSecrets, containsSecrets, stripHtmlCredentialAttributes, verbatim, RECONNECT } from '../core/errors.mjs';

test('scrubs a Sanctum bearer wherever it appears', () => {
  const tok = '100001|FAKEtokenFAKEtokenFAKEtokenFAKEtoken1234';
  assert.equal(scrubSecrets(`Bearer ${tok}`), 'Bearer <redacted>');
  assert.equal(scrubSecrets(`accessToken: ${tok}`), 'accessToken: <redacted>');
  assert.equal(scrubSecrets(`saw ${tok} in payload`), 'saw <redacted> in payload');
  assert.deepEqual(scrubSecrets({ cookies: { ci_session: 'abc' }, note: 'fine' }), { cookies: '<redacted>', note: 'fine' });
});

test('containsSecrets flags OJP cookie names and token shapes', () => {
  assert.equal(containsSecrets({ ci_session: 'x' }), true);
  assert.equal(containsSecrets({ ojv2hs: 'x' }), true);
  assert.equal(containsSecrets({ 'csrf-token': 'x' }), true);
  assert.equal(containsSecrets({ subject: 'Test Jobseeker – Systems VA – REFORMER' }), false);
  assert.equal(containsSecrets('12345|abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMN'), true);
});

test('ok/fail shape', () => {
  assert.deepEqual(ok({ a: 1 }), { ok: true, data: { a: 1 } });
  const f = fail(CODES.CONFIRM_REQUIRED, 'preview only', 'pass confirm:true');
  assert.equal(f.ok, false); assert.equal(f.code, 'CONFIRM_REQUIRED');
});

test('stripHtmlCredentialAttributes redacts credential-named input attributes the label scrub cannot see', () => {
  // `name="csrf-token" value="X"` is not `csrf-token: X`, so LABELED_SECRET never matched it.
  const html = '<input type="hidden" name="csrf-token" value="LIVE123456"><input name=\'contact_email\' value=\'BLOBVALUE\'>';
  const out = stripHtmlCredentialAttributes(html);
  assert.equal(out.includes('LIVE123456'), false);
  assert.equal(out.includes('BLOBVALUE'), false);
  assert.equal(scrubSecrets(html).includes('LIVE123456'), true, 'documents WHY the strip is needed: the generic scrub alone misses attribute form');
});

test('stripHtmlCredentialAttributes handles value-before-name order and leaves ordinary fields alone', () => {
  assert.equal(stripHtmlCredentialAttributes('<input value="SECRETV" name="ci_session">').includes('SECRETV'), false);
  assert.equal(stripHtmlCredentialAttributes('<input name="job_id" value="5000001">'), '<input name="job_id" value="5000001">');
  assert.equal(stripHtmlCredentialAttributes(null), '');
});

test('verbatim() carries a string through the outbound scrub untouched, and is scoped to what it wraps', () => {
  const letter = 'Credentials: BS Computer Science. Password management is a specialty.';
  assert.notEqual(scrubSecrets(letter), letter, 'the scrub would otherwise mangle this cover letter');
  assert.equal(scrubSecrets(verbatim(letter)), letter);
  const r = fail(CODES.CONFIRM_REQUIRED, 'preview only', 'confirm', { preview: { message: verbatim(letter), employer: 'token: abc123456789' } });
  assert.equal(r.data.preview.message, letter);
  assert.match(r.data.preview.employer, /<redacted>/, 'the exemption must not spread to its siblings');
});

test('RECONNECT tells the truth about when a rewritten session file takes effect', () => {
  // It used to promise "the server re-reads that file on every call" while the gateway was
  // memoised for the life of the process, so an agent followed the remediation, retried, failed
  // identically, and was told to stop.
  assert.doesNotMatch(RECONNECT, /re-reads that file on every call/);
  assert.match(RECONNECT, /mtime/);
  assert.match(RECONNECT, /no server restart/);
});

test('stripHtmlCredentialAttributes matches UNQUOTED attribute values and is attribute-order blind', () => {
  assert.equal(stripHtmlCredentialAttributes('<input name=csrf-token value=RAWSECRET>').includes('RAWSECRET'), false);
  assert.equal(stripHtmlCredentialAttributes('<input value=RAWSECRET name=ci_session>').includes('RAWSECRET'), false);
  assert.equal(stripHtmlCredentialAttributes('<input name=job_id value=5000001>'), '<input name=job_id value=5000001>');
  // A tag with a secret name but no value attribute is left alone rather than mangled.
  assert.equal(stripHtmlCredentialAttributes('<input name="csrf-token">'), '<input name="csrf-token">');
});
