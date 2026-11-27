// Per-process gateway memoisation, INVALIDATED BY THE SESSION FILE.
//
// Why memoise at all: a gateway caches the API bearer in a closure over its own instance, and
// tools.mjs calls makeGw() fresh on every tool invocation. Without a cache every API call would
// re-mint the bearer (an extra ~200 KB v2.onlinejobs.ph fetch plus a throttle tick).
//
// Why invalidate: the first version of this cache memoised one gateway per process FOREVER, and
// a gateway loads the session file exactly once (gateway.mjs's `loadSession` closure). After
// /ojp-connect rewrote the session file, every tool went on using the dead cookies until the
// server was restarted, while auth_status, which reads the file directly, cheerfully reported
// state:'ok'. The remediation text told the agent the reconnect would take effect; it did not.
//
// The stamp is identity + mtime, not mtime alone: writeSession() writes a temp file and renames
// it over the target, so the inode changes on every reconnect even if two writes land inside the
// same millisecond. An absent or unreadable file stamps as 'absent', it never throws here; the
// gateway itself is what raises SESSION_MISSING, with the remediation attached.
//
// This lives in its own module rather than at module scope in gateway.mjs: each call to
// makeGatewayFactory() owns its own Map, so nothing is shared across session files or leaks
// between tests.
import { statSync } from 'node:fs';
import { makeGateway as defaultMakeGateway } from './gateway.mjs';

export function makeGatewayFactory({ sessionFile, makeGateway = defaultMakeGateway, statImpl = statSync } = {}) {
  const cache = new Map();
  const stamp = () => {
    try { const s = statImpl(sessionFile); return `${s.ino}:${s.mtimeMs}:${s.size}`; }
    catch { return 'absent'; }
  };
  // Only two distinct `requireSession` values are ever requested (true from get_job's first
  // attempt, false everywhere else and from get_job's fallback), so two entries is the whole cache.
  return (opts = {}) => {
    const key = opts.requireSession === false ? 'public' : 'session';
    const current = stamp();
    const hit = cache.get(key);
    if (hit && hit.stamp === current) return hit.gw;
    const gw = makeGateway({ sessionFile, ...opts });   // may throw SESSION_MISSING, nothing is cached then
    cache.set(key, { stamp: current, gw });
    return gw;
  };
}
