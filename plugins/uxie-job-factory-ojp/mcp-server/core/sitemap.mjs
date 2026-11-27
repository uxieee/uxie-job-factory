// sitemap1.xml lists every job URL (49,500 on 2026-09-11), fresh within a day, no <lastmod>.
// Job ids are roughly sequential, so "new since last run" = ids above a stored high-water mark.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
const SITEMAP = 'https://www.onlinejobs.ph/sitemap1.xml';
const UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36';
export async function fetchJobIds(fetchImpl = fetch) {
  const r = await fetchImpl(SITEMAP, { headers: { 'user-agent': UA } });
  const xml = await r.text();
  const entries = [...xml.matchAll(/<loc>https:\/\/www\.onlinejobs\.ph\/jobseekers\/job\/([a-z0-9\-]+?)-(\d+)<\/loc>/g)].map((m) => ({ slug: m[1], id: Number(m[2]) }));
  return { entries, max: entries.reduce((a, e) => Math.max(a, e.id), 0), count: entries.length, status: r.status };
}
export const readWatermark = (f) => (existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')).maxJobId ?? 0 : 0);
export function writeWatermark(f, maxJobId) { mkdirSync(dirname(f), { recursive: true }); writeFileSync(f, JSON.stringify({ maxJobId, updatedAt: new Date().toISOString() }, null, 2)); }
