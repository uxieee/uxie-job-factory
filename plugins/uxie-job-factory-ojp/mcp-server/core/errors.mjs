// The stable contract every tool returns: { ok, data } or { ok:false, code, detail, remediation }.
// Codes are machine-branchable, agents key on `code`, humans read `detail`, `remediation` names
// the next action. Never put a cookie, a CSRF token or an API key in any field.
//
// Same shape as other local MCP servers so an agent that knows one server
// knows the other. The secret scrub is a superset: it also knows OnlineJobs.ph's cookie names.

export const CODES = Object.freeze({
  SESSION_MISSING: 'SESSION_MISSING',   // no session.json, run /uxie-job-factory-ojp:ojp-connect
  SESSION_EXPIRED: 'SESSION_EXPIRED',   // www answered the login page, or a cookie is past expiry
  BEARER_UNAVAILABLE: 'BEARER_UNAVAILABLE', // v2 page carried no accessToken (ojv2hs dead)
  CONFIRM_REQUIRED: 'CONFIRM_REQUIRED',
  VALIDATION_FAILED: 'VALIDATION_FAILED',
  ALREADY_APPLIED: 'ALREADY_APPLIED',   // the job page shows the Applied marker (Date Applied) and no apply form
  JOB_CLOSED: 'JOB_CLOSED',             // the job page says "This job has been closed.", nothing was sent
  PARTIAL_SEND: 'PARTIAL_SEND',         // the send POST was already issued and a new thread never read back, treat as "may have sent", never retry blindly
  NOT_FOUND: 'NOT_FOUND',
  ACCESS_DENIED: 'ACCESS_DENIED',
  RATE_LIMITED: 'RATE_LIMITED',
  UPSTREAM_500: 'UPSTREAM_500',
  ENGINE_ABORT: 'ENGINE_ABORT',
});

const TOKENISH = /\bey[A-Za-z0-9._-]{20,}/g;
const TOKENISH_SCAN = /\bey[A-Za-z0-9._-]{20,}/;
const SECRET_LABEL = '(?:token(?:[-_ ]?id)?|(?:access|refresh|auth|id|oauth|csrf|xsrf|waf)[-_ ]?token|x[-_ ]csrf[-_ ]token|authorization|proxy[-_ ]?authorization|jwt|api[-_ ]?(?:key|secret)|public[-_ ]?api[-_ ]?(?:access[-_ ]?)?token|client[-_ ]?secret|secret[-_ ]?access[-_ ]?key|access[-_ ]?key|private[-_ ]?key|signing[-_ ]?key|password|credentials?|cookies?|set[-_ ]?cookie|session(?:[-_ ]?(?:id|token|key|secret|cookie|credentials?))?|mc_production-main|aws-waf-token|_mc_zd_dashboard_session|publishable[-_ ]?key|stripe[-_ ]?key)';
// The `(?<![/\\w-])` lookbehind keeps a URL PATH from reading as a labelled secret. ManyChat's own
// mint route is `/api/token/generate`, which the label+separator rule scored as `token/<value>`,
// so this server's own remediation text came back as "POST /api/token/ <redacted>", an instruction
// the reader could not follow. A real credential is written `token: X` or `token=X`, never as a
// path segment, so refusing to match after a slash costs nothing and keeps the guidance readable.
const LABELED_SECRET = new RegExp(`(?<![/\\w-])(${SECRET_LABEL})\\s*([:=/])\\s*(?:Bearer\\s+)?([^\\s,;&#/]+)`, 'gi');
const LABELED_SECRET_SCAN = new RegExp(`(?<![/\\w-])${SECRET_LABEL}\\s*[:=/]\\s*(?:Bearer\\s+)?[^\\s,;&#/]+`, 'i');
const BEARER_SECRET = /\bBearer\s+[A-Za-z0-9._:-]{8,}/gi;
const BEARER_SECRET_SCAN = /\bBearer\s+[A-Za-z0-9._:-]{8,}/i;
// A ManyChat public API key is `<digits>:<64 hex-ish chars>`; a Stripe publishable key `pk_live_…`.
const MC_API_KEY = /\b\d{5,}:[A-Za-z0-9]{40,}\b/g;
const MC_API_KEY_SCAN = /\b\d{5,}:[A-Za-z0-9]{40,}\b/;
const PK_KEY = /\bpk_(?:live|test)_[A-Za-z0-9]{10,}\b/g;
const PK_KEY_SCAN = /\bpk_(?:live|test)_[A-Za-z0-9]{10,}\b/;
// OnlineJobs.ph's Sanctum personal-access-token shape: `<id>|<40-char plaintext>`.
const SANCTUM = /\b\d{4,7}\|[A-Za-z0-9]{30,50}\b/g;
const SANCTUM_SCAN = /\b\d{4,7}\|[A-Za-z0-9]{30,50}\b/;
const SECRET_KEYS = new Set([
  'token', 'tokenid', 'accesstoken', 'refreshtoken', 'authtoken', 'idtoken', 'oauthtoken',
  'csrftoken', 'xsrftoken', 'xcsrftoken', 'csrf', 'authorization', 'proxyauthorization', 'jwt', 'bearer',
  'apikey', 'apisecret', 'publicapitoken', 'publicapiaccesstoken', 'clientsecret', 'secretaccesskey', 'accesskey', 'privatekey',
  'signingkey', 'password', 'credential', 'credentials', 'cookie', 'cookies', 'setcookie',
  'session', 'sessionid', 'sessiontoken', 'sessionkey', 'sessionsecret', 'sessioncookie',
  'sessioncredential', 'sessioncredentials',
  'cisession', 'ojv2hs', 'cfclearance', 'contactemail',
]);
const isSecretKey = (key) => SECRET_KEYS.has(String(key).replace(/[-_\s.]/g, '').toLowerCase());

// `scrub()` only knows credentials written `label: value` / `label=value`. HTML ships them as
// ATTRIBUTE PAIRS instead, `<input name="csrf-token" value="…">`, `<input name="contact_email"
// value="…">`, which that rule never matches, so raw_request's `htmlHead` handed a live CSRF
// token and the per-job contact_email blob straight back to the caller. Collapse the VALUE of any
// attribute pair whose NAME is a known secret key, in either attribute order, within one tag.
// Done per TAG rather than with one attribute-pair regex: attribute order then stops mattering,
// and an UNQUOTED value (`name=csrf-token value=abc`) is matched like any other, the pair-regex
// version missed both of those. Callers must strip BEFORE truncating any excerpt: a credential
// <input> straddling the cut would otherwise keep the half of itself that carries the value.
const TAG = /<[^>]*>/g;
const NAME_ATTR = /\bname\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))/i;
// On a credential-named tag every attribute value goes (value, content, data-*, anything), except
// the few that only say which field it is.
const ANY_ATTR = /([^\s"'=<>`/]+)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+)/g;
const KEPT_ATTRS = new Set(['name', 'type', 'id']);
export function stripHtmlCredentialAttributes(html) {
  return String(html ?? '').replace(TAG, (tag) => {
    const m = NAME_ATTR.exec(tag);
    const name = m ? (m[1] ?? m[2] ?? m[3]) : null;
    return name != null && isSecretKey(name) ? tag.replace(ANY_ATTR, (attr, key) => (KEPT_ATTRS.has(key.toLowerCase()) ? attr : `${key}="<redacted>"`)) : tag;
  });
}

// A value wrapped in `verbatim()` passes through the OUTBOUND scrub untouched. It exists for
// exactly one thing: apply_to_job's `preview.subject` / `preview.message`. Consent is the whole
// safety mechanism of that tool, and a scrubbed preview is not what goes on the wire, a cover
// letter reading "Credentials: BS Computer Science" was previewed as "Credentials: <redacted>"
// and sent in full, so the owner approved text that was not the text sent. These two strings came
// FROM the caller and go verbatim to the employer; echoing them back leaks nothing new. Never
// wrap anything the server read off the site, only caller-supplied outbound text.
export class Verbatim { constructor(value) { this.value = value; } }
export const verbatim = (value) => new Verbatim(value);

const hasSecretText = (text) => TOKENISH_SCAN.test(text) || LABELED_SECRET_SCAN.test(text)
  || BEARER_SECRET_SCAN.test(text) || MC_API_KEY_SCAN.test(text) || PK_KEY_SCAN.test(text) || SANCTUM_SCAN.test(text);

const scrub = (s) => {
  if (s == null) return s;
  const text = String(s);
  try {
    const structured = JSON.parse(text);
    if (structured && typeof structured === 'object') return JSON.stringify(scrubSecrets(structured));
  } catch { /* plain text */ }
  return text
    .replace(TOKENISH, '<redacted>')
    .replace(BEARER_SECRET, 'Bearer <redacted>')
    .replace(MC_API_KEY, '<redacted>')
    .replace(PK_KEY, '<redacted>')
    .replace(SANCTUM, '<redacted>')
    .replace(LABELED_SECRET, (_m, label, sep) => `${label}${sep} <redacted>`);
};

export function containsSecrets(value, key = '') {
  if (isSecretKey(key)) return true;
  if (value == null) return false;
  if (typeof value === 'string') return hasSecretText(value);
  if (Array.isArray(value)) return value.some((item) => containsSecrets(item, key));
  if (typeof value === 'object') {
    return Object.entries(value).some(([childKey, item]) => containsSecrets(childKey) || containsSecrets(item, childKey));
  }
  return false;
}

// Tool results are JSON-shaped, so scrub recursively at the contract boundary. A whole subtree
// under a secret-named key is replaced, not recursed into, a nested credential need not be
// token-shaped. Metadata ABOUT a credential must therefore live under a non-secret name
// (see session.mjs `sessionStatus`: `ciSessionExpiresAt`, never `cookie`).
export function scrubSecrets(value) {
  if (value instanceof Verbatim) return value.value;   // see `verbatim()`, preview text must match the wire
  if (typeof value === 'string') return scrub(value);
  if (Array.isArray(value)) return value.map(scrubSecrets);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [scrub(key), isSecretKey(key) ? '<redacted>' : scrubSecrets(item)]));
  }
  return value;
}

export const ok = (data) => ({ ok: true, data: scrubSecrets(data) });
export const fail = (code, detail, remediation, extra) => ({
  ok: false,
  code,
  detail: scrub(detail),
  remediation: scrub(remediation),
  ...(extra ? { data: scrubSecrets(extra) } : {}),
});

export const RECONNECT = 'SESSION GONE, RECONNECT IT YOURSELF, do not ask and do not stop. Run the '
  + '`uxie-job-factory-ojp:ojp-connect` command flow: it reads the onlinejobs.ph cookies from the chrome-devtools '
  + 'browser profile and rewrites the session file. The server keys its gateway cache on that file\'s identity '
  + 'and mtime, so the rewrite invalidates the cached (dead) cookies and the very NEXT tool call uses the new '
  + 'ones, no server restart. The user only acts if the browser session itself has lapsed (then they log in '
  + 'once in that profile, the reCAPTCHA is theirs). '
  + 'ONE reconnect per failure: if the retry fails the same way, stop and report it.';
