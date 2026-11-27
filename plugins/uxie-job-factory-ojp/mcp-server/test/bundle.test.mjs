// OJP has no two-rail auth_status and no inlined endpoint catalogue to prove (that's ManyChat's
// bundle test), this one asserts only what carries over structurally: the bundle boots and lists
// its tools, and the committed dist/server.mjs is byte-identical to a fresh in-memory build (the
// guard against a stale committed bundle drifting from source).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { build } from 'esbuild';
import { readFileSync, existsSync } from 'node:fs';
import { buildOptions, OUTFILE } from '../scripts/esbuild-config.mjs';

const TOOL_COUNT = 13;

test('committed dist/server.mjs boots over stdio with NO session file and registers all 13 tools', async () => {
  assert.ok(existsSync(OUTFILE), 'run npm run build');
  const t = new StdioClientTransport({ command: 'node', args: [OUTFILE], env: { ...process.env, OJP_SESSION_FILE: '/nonexistent/session.json' }, stderr: 'pipe' });
  let err = ''; t.stderr?.on('data', (d) => { err += d; });
  const c = new Client({ name: 'bundle-test', version: '0' }, { capabilities: {} });
  try {
    await c.connect(t);
    const { tools } = await c.listTools();
    assert.equal(tools.length, TOOL_COUNT);
    assert.ok(tools.some((tl) => tl.name === 'raw_request'), 'raw_request must be registered');
    const r = await c.callTool({ name: 'auth_status', arguments: {} });
    const body = JSON.parse(r.content[0].text);
    assert.equal(body.data.state, 'missing');
    // The skills taxonomy must be reachable from the BUNDLE itself (via __SKILLS__), not only from
    // source, this is what proves the define actually inlined the JSON rather than shipping it twice.
    const s = await c.callTool({ name: 'list_skills', arguments: { query: 'highlevel' } });
    const sBody = JSON.parse(s.content[0].text);
    assert.ok(sBody.data.skills.length > 0, 'skills taxonomy is inlined in the bundle');
    assert.equal(sBody.data.skills[0].id, 24220);
  } catch (e) { assert.fail(`bundle failed: ${e.message}\n${err.slice(0, 800)}`); }
  finally { await c.close().catch(() => {}); }
});

test('committed dist/server.mjs is in sync with source (rebuild-and-diff)', async () => {
  const result = await build(buildOptions({ write: false, logLevel: 'silent' }));
  assert.equal(result.outputFiles[0].text, readFileSync(OUTFILE, 'utf8'), 'dist/server.mjs is stale, run npm run build');
});
