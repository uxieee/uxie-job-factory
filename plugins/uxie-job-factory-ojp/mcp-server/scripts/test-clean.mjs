// Runs the test suite with its own empty temp folder and fails if anything is left in it,
// so every test (and the code it runs) must remove the temp folders it makes. Nothing outside
// that folder is read or deleted.
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = mkdtempSync(join(tmpdir(), 'ojp-suite-'));
let status = 1;
try {
  const r = spawnSync(process.execPath, ['--test', 'test/**/*.test.mjs', ...process.argv.slice(2)],
    { stdio: 'inherit', env: { ...process.env, TMPDIR: base, TMP: base, TEMP: base } });
  status = r.status ?? 1;
  const left = readdirSync(base);
  if (left.length) {
    console.error(`test-clean: the suite left ${left.length} temp folder(s): ${left.join(', ')}`);
    status = 1;
  } else {
    console.error('test-clean: no temp folders left behind');
  }
} finally {
  rmSync(base, { recursive: true, force: true });
}
process.exit(status);
