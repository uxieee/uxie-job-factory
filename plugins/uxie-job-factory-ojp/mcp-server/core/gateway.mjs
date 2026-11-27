// The ONE place an OnlineJobs.ph call happens. Two rails, one login:
//   www , CodeIgniter HTML; cookies ci_session + cf_clearance (+ ojv2hs, harmless); CSRF is a FORM FIELD the
//          caller passes, never a header. Auth failure is HTTP 200 + the login page: `loggedOut` says so.
//   api , Laravel JSON; a Sanctum bearer that lives only in the server-rendered payload of a v2 page.
//          Recovered lazily with the ojv2hs cookie, cached in memory, re-minted once on 401, never persisted.
// Every call returns a normalised object and never throws on an HTTP outcome; credential problems throw a
// coded SessionError that tools map to the contract.
import { cookieHeader, readSession, SessionError } from './session.mjs';
import { CODES, RECONNECT } from './errors.mjs';
import { isLoginPage, pageTitle } from './parse.mjs';

export const WWW = 'https://www.onlinejobs.ph';
export const V2 = 'https://v2.onlinejobs.ph';
export const API = 'https://api.onlinejobs.ph/api/v1';
const UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36';
// HEADER REALISM. A browser sends a dozen headers beyond the UA, and their absence is the loudest
// thing about this client in a server log: no accept-language, no client hints, no sec-fetch-*, no
// referer. These are the sets Chrome 152 on macOS sends for the three request kinds this plugin
// makes, a top-level navigation, a form POST navigation, and the v2 app's XHR to the API.
// NOT addressed here, deliberately: the TLS/HTTP2 fingerprint of the connection itself, which sits
// a layer below fetch() and cannot be changed from Node. See README "Terms of Use".
const CLIENT_HINTS = {
  'sec-ch-ua': '"Chromium";v="152", "Google Chrome";v="152", "Not?A_Brand";v="24"',
  'sec-ch-ua-mobile': '?0',
  'sec-ch-ua-platform': '"macOS"',
};
const NAV_ACCEPT = 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7';
const ACCEPT_LANGUAGE = 'en-US,en;q=0.9';
// A navigation: what Chrome sends when you click a link or submit a form. sec-fetch-site is 'none'
// for a typed/first URL and 'same-origin' once there is a referer on the same host, the same rule
// a browser applies, so the chain stays self-consistent.
const navHeaders = (referer) => ({
  'user-agent': UA,
  accept: NAV_ACCEPT,
  'accept-language': ACCEPT_LANGUAGE,
  ...CLIENT_HINTS,
  'sec-fetch-dest': 'document',
  'sec-fetch-mode': 'navigate',
  'sec-fetch-site': referer ? (referer.startsWith(WWW) ? 'same-origin' : 'cross-site') : 'none',
  'sec-fetch-user': '?1',
  'upgrade-insecure-requests': '1',
  ...(referer ? { referer } : {}),
});
// A same-origin background request the page's own JS makes (www's flagged-jobs JSON). It is NOT a
// navigation, dest is empty, there is no upgrade-insecure-requests and no sec-fetch-user, and it
// does not change the page you are on, so it must not disturb the referer chain either.
const wwwXhrHeaders = (referer) => ({
  'user-agent': UA,
  accept: 'application/json, text/plain, */*',
  'accept-language': ACCEPT_LANGUAGE,
  ...CLIENT_HINTS,
  'sec-fetch-dest': 'empty',
  'sec-fetch-mode': 'cors',
  'sec-fetch-site': 'same-origin',
  origin: WWW,
  ...(referer ? { referer } : {}),
});
// The API is reached by the v2 app's own XHR, never by navigation: different accept, no
// upgrade-insecure-requests, and the origin/referer of the app that makes the call.
const xhrHeaders = () => ({
  'user-agent': UA,
  accept: 'application/json, text/plain, */*',
  'accept-language': ACCEPT_LANGUAGE,
  ...CLIENT_HINTS,
  'sec-fetch-dest': 'empty',
  'sec-fetch-mode': 'cors',
  'sec-fetch-site': 'same-site',
  origin: V2,
  referer: `${V2}/`,
});
const THROTTLE = { www: [2000, 500], api: [300, 150] };   // [base, jitter] ms
// The v2 page's inline JSON ships the token with escaped quotes: ..."accessToken":"12345|abc...".
const BEARER_RE = /\\?"accessToken\\?":\\?"(\d{4,7}\|[A-Za-z0-9]{30,50})/;
const defaultSleep = (ms) => new Promise((r) => setTimeout(r, ms));

const encodeQuery = (q) => { if (!q) return ''; const p = new URLSearchParams(); for (const [k, v] of Object.entries(q)) { if (v == null) continue; Array.isArray(v) ? v.forEach((x) => p.append(k, String(x))) : p.append(k, String(v)); } const s = p.toString(); return s ? `?${s}` : ''; };
const encodeForm = (f) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(f ?? {})) { if (v == null) continue; Array.isArray(v) ? v.forEach((x) => p.append(k, String(x))) : p.append(k, String(v)); } return p.toString(); };

export function makeGateway({ sessionFile, fetchImpl = fetch, sleepImpl = defaultSleep, randomImpl = Math.random, requireSession = true } = {}) {
  let session = null;
  const loadSession = () => { if (!session) session = readSession({ sessionFile }); return session; };
  if (requireSession) loadSession();
  const last = { www: 0, api: 0 };
  const throttle = async (rail) => { const [base, jit] = THROTTLE[rail]; const wait = last[rail] + base + (randomImpl() * 2 - 1) * jit - Date.now(); if (wait > 0) await sleepImpl(wait); last[rail] = Date.now(); };

  // The referer chain: a browser always says which page it came from, and a request series with no
  // referer anywhere reads as a script. Each www call remembers the URL it landed on and the next
  // one cites it, exactly as clicking through would; a caller can override with `referer`.
  let lastWww = null;
  async function www(method, path, { query, form, withSession = true, referer, kind = 'navigate' } = {}) {
    await throttle('www');
    const url = `${WWW}${path}${encodeQuery(query)}`;
    const headers = kind === 'xhr' ? wwwXhrHeaders(referer ?? lastWww) : navHeaders(referer ?? lastWww);
    if (withSession) headers.cookie = cookieHeader(loadSession().cookies);
    const init = { method, headers, redirect: 'follow' };
    if (form) { headers['content-type'] = 'application/x-www-form-urlencoded'; headers.origin = WWW; init.body = encodeForm(form); }
    const r = await fetchImpl(url, init);
    const html = await r.text();
    if (kind !== 'xhr') lastWww = r.url || url;   // an XHR does not change the page you are on
    return { status: r.status, html, title: pageTitle(html), loggedOut: r.status === 200 && isLoginPage(html), url: r.url };
  }
  const wwwPublic = (path, opts = {}) => www('GET', path, { ...opts, withSession: false });

  let bearer = null;
  async function mintBearer() {
    // The mint hits v2.onlinejobs.ph, not api.onlinejobs.ph, but it's part of the cost of an api()
    // call, deliberately borrowing the api rail's budget rather than a copy-paste slip, and not
    // worth a third throttle bucket for one request.
    await throttle('api');
    const r = await fetchImpl(`${V2}/jobseekers`, { headers: { ...navHeaders(null), cookie: cookieHeader(loadSession().cookies) }, redirect: 'follow' });
    const m = (await r.text()).match(BEARER_RE);
    if (!m) throw new SessionError(CODES.BEARER_UNAVAILABLE, `v2.onlinejobs.ph/jobseekers answered ${r.status} without an accessToken (the ojv2hs cookie is missing or dead)`, RECONNECT);
    bearer = m[1];
    return bearer;
  }
  async function api(method, path, { query, json } = {}, retried = false) {
    if (!bearer) await mintBearer();
    await throttle('api');
    const headers = { ...xhrHeaders(), authorization: `Bearer ${bearer}` };
    const init = { method, headers };
    if (json !== undefined) { headers['content-type'] = 'application/json'; init.body = JSON.stringify(json); }
    const r = await fetchImpl(`${API}${path}${encodeQuery(query)}`, init);
    if (r.status === 401 && !retried) { bearer = null; return api(method, path, { query, json }, true); }
    let body = null; try { body = JSON.parse(await r.text()); } catch { /* non-JSON */ }
    return { status: r.status, json: body };
  }

  function classify(res, rail) {
    if (!res) return { ok: false, code: CODES.ENGINE_ABORT, detail: 'no response', remediation: 'Inspect the call.' };
    const { status } = res;
    if (rail === 'www' && res.loggedOut) return { ok: false, code: CODES.SESSION_EXPIRED, detail: 'www.onlinejobs.ph answered the login page (HTTP 200): the session is gone', remediation: RECONNECT };
    if (status === 401) return { ok: false, code: CODES.SESSION_EXPIRED, detail: 'api.onlinejobs.ph refused the bearer twice', remediation: RECONNECT };
    if (status === 403) return { ok: false, code: CODES.ACCESS_DENIED, detail: 'HTTP 403', remediation: 'Authenticated but refused, a permission rule, not a session problem.' };
    if (status === 404) return { ok: false, code: CODES.NOT_FOUND, detail: 'HTTP 404: no such route or object', remediation: 'Check the path and ids; on the API, thread ids are HASH ids.' };
    if (status === 429) return { ok: false, code: CODES.RATE_LIMITED, detail: 'HTTP 429', remediation: 'Slow down and retry after a pause.' };
    if (status >= 500) return { ok: false, code: CODES.UPSTREAM_500, detail: `HTTP ${status}`, remediation: 'Do not retry unchanged.' };
    return null;
  }
  // Exposed so a caller can wait a human-shaped beat where a person would be typing (apply_to_job
  // between opening the composer and sending). Uses the injected sleep, so tests never really wait.
  const sleep = (ms) => sleepImpl(ms);
  return { www, wwwPublic, api, classify, sleep };
}
