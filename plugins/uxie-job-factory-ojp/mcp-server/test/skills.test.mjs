import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadSkills, searchSkills, validateSkillIds, slugFor } from '../core/skills.mjs';

test('taxonomy loads 1211 skills', () => { assert.equal(loadSkills().size, 1211); });
test('search finds both GoHighLevel skills by fragment, exact-name first', () => {
  const r = searchSkills('highlevel');
  // Brief's literal `.sort()` (no comparator) sorts numbers lexicographically
  // as strings, so [24220, 248].sort() is [24220, 248], never [248, 24220],
  // regardless of implementation. Use a numeric comparator to test the real
  // intent (both ids present, order-independent) without weakening it.
  assert.deepEqual(r.slice(0, 2).map((s) => s.id).sort((a, b) => a - b), [248, 24220]);
  assert.equal(r[0].name, 'GoHighLevel');
});
test('validate refuses unknown ids and reports them', () => {
  assert.deepEqual(validateSkillIds([24220, 248]), { ok: true, unknown: [] });
  assert.deepEqual(validateSkillIds([24220, 99999999]), { ok: false, unknown: [99999999] });
});
test('slug matches the site (lowercase, spaces → -, category--skill)', () => {
  assert.equal(slugFor(loadSkills().get(24220)), 'marketing--gohighlevel');
  assert.equal(slugFor(loadSkills().get(248)), 'real-estate--gohighlevel-real-estate');
});
test('slug for a three-level skill uses the SUBCATEGORY, not the top category', () => {
  // Office and Administration » AI Tools » AI Automation → the site writes
  // "ai-tools--ai-automation" (fixture: test/fixtures/search-baseline.html),
  // not "office-and-administration--ai-automation".
  assert.equal(slugFor(loadSkills().get(48417)), 'ai-tools--ai-automation');
  assert.equal(slugFor(loadSkills().get(137)), 'amazon--keepa');
  assert.equal(slugFor(loadSkills().get(39987)), 'logistics-management--supply-chain-management');
});
test('slug preserves & the way the site does (Web Design & Page Layout)', () => {
  const webDesign = [...loadSkills().values()].find((s) => s.name === 'Web Design & Page Layout');
  assert.ok(webDesign, 'fixture skill "Web Design & Page Layout" must exist in the taxonomy');
  assert.equal(slugFor(webDesign), 'design--web-design-&-page-layout');
});

test('mutating the map returned by loadSkills() does not corrupt the shared taxonomy', () => {
  const m1 = loadSkills();
  m1.set(99999, { id: 99999, name: 'bogus' });
  assert.equal(m1.size, 1212);

  const m2 = loadSkills();
  assert.equal(m2.has(99999), false);
  assert.equal(m2.size, 1211);
});

test('validateSkillIds accepts a mixed string/number id array in one call', () => {
  assert.deepEqual(validateSkillIds(['24220', 248, '99999999']), { ok: false, unknown: ['99999999'] });
});
