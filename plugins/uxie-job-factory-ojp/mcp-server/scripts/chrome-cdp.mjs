// Fallback cookie reader: let Chrome decrypt its own store.
//
// Chrome 158 writes `v11` cookies that the v10 mock-keychain decoder in cookie-store.mjs cannot
// open. Rather than chase each new key scheme, this copies the profile's `Local State` and
// `Default/Cookies` into a fresh temp dir, starts a headless Chrome on that COPY with the same
// `--use-mock-keychain --password-store=basic` flags chrome-devtools-mcp uses, and asks it for its
// cookies over the DevTools protocol (Storage.getCookies). The live profile is never opened by a
// second Chrome, and the temp copy is always removed.
//
// Values NEVER go to stdout. Callers get the same { cookies: {name:{value, host, expiresAt}} } jar
// as readCookies().
import { spawn } from 'node:child_process';
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';

export const DEFAULT_CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

const matches = (host, domain) => {
  const h = host.replace(/^\./, '');
  return h === domain || h.endsWith(`.${domain}`);
};
const rank = (host, domain) => (host === `www.${domain}` ? 2 : host === `.${domain}` ? 1 : 0);

// `.../<profile>/Default/Cookies` -> `.../<profile>` (the user-data-dir Chrome is launched with).
export const profileDirOf = (dbPath) => dirname(dirname(dbPath));

// CDP cookies -> the readCookies() jar shape. Rows go lowest rank first so www wins a duplicate.
export function jarFromCdpCookies(list, domain = 'onlinejobs.ph') {
  const rows = list.filter((c) => matches(c.domain, domain)).sort((a, b) => rank(a.domain, domain) - rank(b.domain, domain));
  const cookies = {};
  for (const c of rows) {
    cookies[c.name] = { value: c.value, host: c.domain, expiresAt: c.expires > 0 ? new Date(c.expires * 1000).toISOString() : null };
  }
  return { cookies, keySource: 'chrome-cdp', rows: rows.length };
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Starts headless Chrome on `userDataDir` and returns every cookie it holds. Exported for the
// live path only; tests inject their own fetcher.
export async function fetchCookiesWithChrome(userDataDir, { chromePath = process.env.OJP_CHROME_PATH ?? DEFAULT_CHROME, timeoutMs = 15000 } = {}) {
  if (!existsSync(chromePath)) throw new Error(`Chrome not found at ${chromePath} (set OJP_CHROME_PATH)`);
  const chrome = spawn(chromePath, ['--headless=new', '--use-mock-keychain', '--password-store=basic',
    `--user-data-dir=${userDataDir}`, '--remote-debugging-port=0', '--no-first-run', '--no-default-browser-check',
    '--disable-extensions', '--disable-sync', '--disable-background-networking', 'about:blank'], { stdio: 'ignore' });
  try {
    const portFile = join(userDataDir, 'DevToolsActivePort');
    let port = null;
    for (let waited = 0; !port && waited < timeoutMs; waited += 100) {
      await sleep(100);
      if (existsSync(portFile)) port = readFileSync(portFile, 'utf8').split('\n')[0].trim() || null;
    }
    if (!port) throw new Error('headless Chrome did not open a DevTools port in time');
    const version = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
    const ws = new WebSocket(version.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = () => reject(new Error('could not open the DevTools socket')); });
    try {
      const reply = await new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error('Storage.getCookies timed out')), timeoutMs);
        ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id === 1) { clearTimeout(timer); resolve(d); } };
        ws.send(JSON.stringify({ id: 1, method: 'Storage.getCookies' }));
      });
      if (reply.error) throw new Error(`Storage.getCookies failed: ${reply.error.message}`);
      return reply.result?.cookies ?? [];
    } finally { ws.close(); }
  } finally {
    chrome.kill();
    await sleep(300); // let Chrome release the temp profile before it is removed
  }
}

export async function readCookiesViaChrome({ dbPath, domain = 'onlinejobs.ph', fetchCookies = fetchCookiesWithChrome, tmpBase = tmpdir() } = {}) {
  if (!existsSync(dbPath)) throw new Error(`no Cookies store at ${dbPath}`);
  const dir = mkdtempSync(join(tmpBase, 'ojp-cdp-'));
  try {
    mkdirSync(join(dir, 'Default'));
    const localState = join(profileDirOf(dbPath), 'Local State');
    if (existsSync(localState)) copyFileSync(localState, join(dir, 'Local State'));
    copyFileSync(dbPath, join(dir, 'Default', 'Cookies'));
    return jarFromCdpCookies(await fetchCookies(dir), domain);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
