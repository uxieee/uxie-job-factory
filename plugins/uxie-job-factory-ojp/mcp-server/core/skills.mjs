import { readFileSync } from 'node:fs';

// Task 9 bundles the taxonomy via an esbuild `define` named __SKILLS__; when
// that define is absent (running from source / under `node --test`) fall
// back to reading the committed JSON file directly. Keep both paths working.
const RAW = typeof __SKILLS__ !== 'undefined' ? __SKILLS__ : JSON.parse(readFileSync(new URL('../catalog/skills-taxonomy.json', import.meta.url), 'utf8'));

let cache = null;

// Matches how onlinejobs.ph writes its own /jobseekers/search/c/<slug> hrefs:
// lowercase, spaces/punctuation collapsed to a single "-", "&" kept literal.
const slugify = (s) => s.toLowerCase().replace(/[^a-z0-9&]+/g, '-').replace(/^-+|-+$/g, '');

// The site's slug is "<parent>--<name>", where <parent> is the level
// directly ABOVE the skill in its path, the top-level category for a
// 2-level skill (Marketing » GoHighLevel → marketing--gohighlevel), but the
// SUBCATEGORY, not the top category, for a 3-level skill (Office and
// Administration » AI Tools » AI Automation → ai-tools--ai-automation, not
// office-and-administration--ai-automation). Verified against real hrefs in
// test/fixtures/search-baseline.html.
export const slugFor = (s) => {
  const path = s.path && s.path.length ? s.path : [s.category, s.name];
  const parent = path.length >= 2 ? path[path.length - 2] : path[0];
  return `${slugify(parent)}--${slugify(s.name)}`;
};

// Private: builds (once) and returns the LIVE internal map. Never hand this
// out to external callers, only internal functions on the hot path
// (searchSkills, validateSkillIds) may read it directly, and must never
// mutate it. Public callers get a copy from loadSkills() below.
function internalCache() {
  if (cache) return cache;
  cache = new Map();
  for (const v of Object.values(RAW)) cache.set(v.id, { ...v, slug: slugFor(v) });
  return cache;
}

// Public: returns a FRESH Map each call, so a caller mutating the result
// (.set/.delete) cannot corrupt the shared taxonomy for the rest of the
// process. Still supports .get()/.has()/.size/.values() like the internal
// cache, only the aliasing changes.
export function loadSkills() {
  return new Map(internalCache());
}

export function searchSkills(query, limit = 10) {
  const q = query.toLowerCase().replace(/\s+/g, '');
  const score = (s) => {
    const n = s.name.toLowerCase().replace(/\s+/g, '');
    if (n === q) return 3;
    if (n.startsWith(q)) return 2;
    if (n.includes(q)) return 1;
    if (s.label.toLowerCase().replace(/\s+/g, '').includes(q)) return 0.5;
    return 0;
  };
  return [...internalCache().values()]
    .map((s) => ({ s, k: score(s) }))
    .filter((x) => x.k > 0)
    .sort((a, b) => b.k - a.k || a.s.name.localeCompare(b.s.name))
    .slice(0, limit)
    .map(({ s }) => ({ id: s.id, name: s.name, label: s.label, slug: s.slug }));
}

export function validateSkillIds(ids) {
  const m = internalCache();
  const unknown = ids.filter((i) => !m.has(Number(i)));
  return { ok: unknown.length === 0, unknown };
}
