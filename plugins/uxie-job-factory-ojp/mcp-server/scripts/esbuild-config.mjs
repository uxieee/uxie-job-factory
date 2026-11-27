// Shared esbuild config for the bundled server, used by scripts/build.mjs and test/bundle.test.mjs
// so the committed bundle and the sync-check can never disagree on defines.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));
export const ROOT = resolve(HERE, '..');
export const OUTFILE = resolve(ROOT, 'dist/server.mjs');

export function buildOptions(extra = {}) {
  const pkg = JSON.parse(readFileSync(resolve(ROOT, 'package.json'), 'utf8'));
  return {
    entryPoints: [resolve(ROOT, 'stdio.mjs')],
    bundle: true,
    platform: 'node',
    format: 'esm',
    define: {
      __MCP_VERSION__: JSON.stringify(pkg.version),
      __SKILLS__: readFileSync(resolve(ROOT, 'catalog/skills-taxonomy.json'), 'utf8'),
    },
    logLevel: 'warning',
    ...extra,
  };
}
