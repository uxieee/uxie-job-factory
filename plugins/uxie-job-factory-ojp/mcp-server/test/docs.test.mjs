// Tripwires for the prose an agent or a reader actually acts on. Tool descriptions are the ONLY
// documentation the calling model gets, and the README/SKILL text is what a human
// believes about what this server has proven. A stale sentence here is not cosmetic: one of them
// promised a refusal the code no longer performs, one asserted a shipped guarantee that has never
// been executed, and one omitted the outcome whose wrong next move messages an employer twice.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerTools } from '../core/tools.mjs';

const read = (rel) => readFileSync(new URL(rel, import.meta.url), 'utf8');
const descriptions = (() => {
  const d = {};
  registerTools({ registerTool: (name, def) => { d[name] = def.description; } }, { state: { sessionFile: '/x', stateFile: '/x' }, makeGw: () => ({}) });
  return d;
})();

test('every registered tool has a description', () => {
  assert.equal(Object.keys(descriptions).length, 13);
  for (const [name, text] of Object.entries(descriptions)) assert.ok(text && text.length > 20, `${name} needs a description`);
});

test('get_thread\'s description matches what the code does — numeric ids are SENT, not refused', () => {
  // The refusal-on-shape was deliberately removed (Task 7): a numeric id is sent as given and is
  // only reinterpreted as guidance if the server ALSO answers 404. The old sentence ("Numeric ids
  // are refused (they 404)") described a behaviour that no longer existed.
  assert.doesNotMatch(descriptions.get_thread, /Numeric ids are refused/i);
  assert.match(descriptions.get_thread, /not refused up front|sent as given/i);
  assert.match(descriptions.get_thread, /404/);
});

test('the descriptions of the two "empty vs unusable" tools say which zero is real', () => {
  assert.match(descriptions.get_employer_reports, /never a quiet zero|NOT "no reports"/i);
  assert.match(descriptions.search_jobs, /never reported as an empty result set|page shape drifted/i);
  // The header-only-drift path is a blessed SUCCESS, so the calling model has to be told the flag
  // exists and what a false reading means — otherwise total:null arrives unexplained.
  assert.match(descriptions.search_jobs, /headerMatched/);
  assert.match(descriptions.search_jobs, /null \(UNKNOWN, never 0\)|UNKNOWN, never 0/);
  assert.match(descriptions.get_job, /null means UNKNOWN, not clean/i);
  assert.match(descriptions.list_applications, /totalSource/);
});

test('raw_request\'s description states the /apply refusal and names apply_to_job', () => {
  assert.match(descriptions.raw_request, /\/apply on the www rail is REFUSED/);
  assert.match(descriptions.raw_request, /use apply_to_job/i);
});

test('apply_to_job\'s description states that the preview is byte-identical to the wire', () => {
  assert.match(descriptions.apply_to_job, /EXACTLY as they will go on the wire/);
  assert.match(descriptions.apply_to_job, /contactInfo/, 'the contact block goes to the employer too, so the description must say the preview shows it');
});

test('the README says what the live send proved and that tests are mocked', () => {
  const flat = read('../../README.md').replace(/\s+/g, ' ');
  assert.doesNotMatch(flat, /has never been executed by this codebase/);
  assert.match(flat, /SEND half of `apply_to_job` was executed live on 2026-09-11/);
  assert.match(flat, /fully mocked \(no test makes a network call\)/);
});

test('the ojp-pipeline skill tells the agent what to do about PARTIAL_SEND', () => {
  const skill = read('../../skills/ojp-pipeline/SKILL.md');
  assert.match(skill, /PARTIAL_SEND/);
  assert.match(skill, /never retry it|do not call `apply_to_job` for that job again/i);
});

test('connect.mjs no longer claims the profile-api identity fallback is unexercised', () => {
  const src = read('../scripts/connect.mjs');
  assert.doesNotMatch(src, /has NOT been exercised against a live response/);
  assert.match(src, /EXERCISED LIVE 2026-09-11/);
});

test('nobody is told the site has no applied marker — it has two (applied, closed)', async () => {
  const { INSTRUCTIONS } = await import('../core/instructions.mjs');
  for (const [name, text] of [['INSTRUCTIONS', INSTRUCTIONS], ['get_job', descriptions.get_job], ['apply_to_job', descriptions.apply_to_job], ['README.md', read('../../README.md')]]) {
    assert.doesNotMatch(text, /no text marker/i, `${name} repeats the disproved claim`);
  }
  assert.match(INSTRUCTIONS, /JOB_CLOSED/);
  assert.match(descriptions.get_job, /applyState/);
  assert.match(descriptions.apply_to_job, /JOB_CLOSED/);
});

test('no shipped file in this plugin contains an em dash', async () => {
  const { readdirSync } = await import('node:fs');
  const { fileURLToPath } = await import('node:url');
  const { join } = await import('node:path');
  const root = fileURLToPath(new URL('../../', import.meta.url));
  const bad = [];
  const walk = (dir) => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      const p = join(dir, e.name);
      if (e.isDirectory()) { if (!['node_modules', 'dist', 'test', 'catalog'].includes(e.name)) walk(p); }
      else if (readFileSync(p, 'utf8').includes('—')) bad.push(p.slice(root.length));
    }
  };
  walk(root);
  assert.deepEqual(bad, []);
});
