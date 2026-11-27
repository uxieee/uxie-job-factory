#!/usr/bin/env node
// Local entry. The credential is a session file on this machine (OJP_SESSION_FILE, default ~/.uxie-ojp-mcp/session.json).
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join, resolve } from 'node:path';
import { makeGatewayFactory } from './core/gw-cache.mjs';
import { registerTools } from './core/tools.mjs';
import { INSTRUCTIONS } from './core/instructions.mjs';
import { DEFAULT_SESSION_DIR, DEFAULT_SESSION_FILE } from './core/session.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const pkgVersion = typeof __MCP_VERSION__ !== 'undefined' ? __MCP_VERSION__
  : (() => { try { return JSON.parse(readFileSync(resolve(HERE, 'package.json'), 'utf8')).version; } catch { return '0.0.0-dev'; } })();
const state = { sessionFile: process.env.OJP_SESSION_FILE ?? DEFAULT_SESSION_FILE, stateFile: join(DEFAULT_SESSION_DIR, 'state.json'), fetchImpl: fetch, engineVersion: pkgVersion };

// One gateway per rail-kind for the life of the process, so the API bearer survives between
// tool calls instead of being re-minted every time, but keyed on the SESSION FILE's identity and
// mtime, so /ojp-connect rewriting that file invalidates the cached gateway and the next tool call
// picks up the new cookies with no restart. See core/gw-cache.mjs for the full reasoning.
const makeGw = makeGatewayFactory({ sessionFile: state.sessionFile });

const server = new McpServer({ name: 'ojp', version: pkgVersion }, { instructions: INSTRUCTIONS });
registerTools(server, { state, makeGw });
await server.connect(new StdioServerTransport());
