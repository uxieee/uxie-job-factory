// Transport-blind tool definitions. Every handler returns the contract and never throws; secrets never
// enter an argument or leave in a result. makeHandlers() exposes the handlers for tests; registerTools()
// binds them to the SDK.
import { z } from 'zod';
import { CODES, containsSecrets, fail, ok, RECONNECT, stripHtmlCredentialAttributes, verbatim } from './errors.mjs';
import { SessionError, sessionStatus } from './session.mjs';
import { parseComposer, parseJob, parseSearch, parseSendResult } from './parse.mjs';
import { searchSkills, validateSkillIds, loadSkills } from './skills.mjs';
import { fetchJobIds, readWatermark, writeWatermark } from './sitemap.mjs';
import { WWW } from './gateway.mjs';

const fromThrown = (e) => (e instanceof SessionError || (e?.code && e?.remediation))
  ? fail(e.code, e.detail ?? e.message, e.remediation)
  : fail(CODES.ENGINE_ABORT, e?.message ?? String(e), 'Unexpected failure, inspect detail; nothing more was sent.');
// `exemptFreeText` names arguments the credential scan skips entirely, free-text fields (a cover
// letter subject/message) can legitimately contain a word like "Credentials:" without being a
// leaked credential. Every other argument, and every other tool, is still scanned in full.
const guard = (fn, { exemptFreeText = [] } = {}) => async (args) => {
  try {
    const toScan = exemptFreeText.length ? Object.fromEntries(Object.entries(args ?? {}).filter(([k]) => !exemptFreeText.includes(k))) : args;
    if (containsSecrets(toScan)) return fail(CODES.VALIDATION_FAILED, 'a tool argument contains a credential-looking value (value withheld)', 'Remove credentials from tool arguments; auth comes only from the session file.');
    return await fn(args);
  } catch (e) { return fromThrown(e); }
};

const TYPES = { gig: 'gig', partTime: 'partTime', fullTime: 'fullTime' };
// The www send endpoint, with or without a trailing slash, query string or fragment. raw_request
// refuses it, tested against BOTH the caller's path and the normalised one, because the fetch
// URL is normalised by WHATWG before it leaves (see `normalisePath`).
// Any segment that means `apply` counts: /index.php/apply, /apply;x and /apply.html included.
const APPLY_PATH = /(?:^|[/?])apply(?:[/?#;.&=]|$)/i;
// A dot-dot segment, literal or percent-encoded (the URL parser treats `%2e` as `.` when deciding
// what a single/double-dot segment is, so `/jobseekers/%2e%2e/apply` normalises to `/apply` too).
const TRAVERSAL = /(?:^|\/)(?:\.|%2e){2}(?:[/?#]|$)/i;
// Every string the origin could plausibly resolve this path to. gateway.mjs builds `${WWW}${path}`
// and hands it to fetch, and WHATWG resolves the URL before the request goes out, so a check that
// reads only the caller's raw string is checking something the server never sees:
//   /jobseekers/../apply  and  /./apply   both leave here as  /apply
//   //apply                                arrives as         //apply  (routed as /apply by PHP)
//   /%61pply                               arrives encoded, and the origin decodes it
// The refusal is tested against all of them. Returns null only if the path cannot form a URL.
const pathCandidates = (path) => {
  let pathname; let search;
  try { ({ pathname, search } = new URL(`${WWW}${path}`)); } catch { return null; }
  let decoded = pathname + search; // CodeIgniter can route by query string (index.php?/apply)
  // Decode until it stops changing, so a double-encoded letter is caught too.
  for (let i = 0; i < 3; i++) { try { decoded = decodeURIComponent(decoded); } catch { break; /* malformed escape */ } }
  const collapse = (p) => p.replace(/\/{2,}/g, '/');
  return [...new Set([path, pathname, decoded, collapse(pathname), collapse(decoded)])];
};
const jobPath = (id, slug) => `/jobseekers/job/${slug ?? 'job'}-${id}`;   // the slug is cosmetic; the id resolves
// Reports carry the reporting jobseeker's real name and id. Keep the signal, drop the PII.
const cleanReport = (r) => ({ reportType: r.report_type, reason: r.reason, createdAt: r.created_at, jobId: Number(r.job_id), jobTitle: r.title, rank: Number(r.total_rank) });

// A logged-in browser sends its cookies on EVERY request to the site. Fetching the search page or
// the public reports endpoint session-less while a live session exists is a mixed-identity pattern
// no browser produces, and it was visible in the live header trace on 2026-09-11. Prefer the
// session; fall back to the session-less path only when there is genuinely no session (both pages
// are public, so the fallback keeps working with no login at all). Verified live: logged-in and
// logged-out search return the same 30 job ids in the same order with the same total.
async function pageWithSessionIfAny(gw, path, opts = {}) {
  try { return await gw.www('GET', path, opts); }
  catch (e) {
    if (e.code !== CODES.SESSION_MISSING && e.code !== CODES.SESSION_EXPIRED) throw e;
    return gw.wwwPublic(path, opts);
  }
}

export function makeHandlers({ state, makeGw }) {
  // The site's own links carry the slug (/jobseekers/job/<slug>-<id>); `job-<id>` resolves too but
  // is a URL no link on the site produces. search_jobs and list_new_jobs both already know the real
  // slug, so remember it and use it for the job pages and the apply that follow. Process-local and
  // bounded: a miss just falls back to the id form.
  const slugs = new Map();
  const SLUG_CACHE_MAX = 2000;
  const rememberSlugs = (rows) => {
    for (const r of rows ?? []) {
      if (r?.id == null || !r.slug) continue;
      if (slugs.size >= SLUG_CACHE_MAX) slugs.clear();
      slugs.set(Number(r.id), r.slug);
    }
  };
  const slugFor = (id, given) => given ?? slugs.get(Number(id));

  const H = {};
  H.auth_status = guard(async () => ok(sessionStatus({ sessionFile: state.sessionFile })));

  H.list_skills = guard(async ({ query, limit = 10 }) => ok({ skills: searchSkills(query, limit), total: loadSkills().size }));

  H.search_jobs = guard(async ({ skill_ids = [], keyword, types = ['gig', 'partTime', 'fullTime'], page = 1 }) => {
    if (!skill_ids.length && !keyword) return fail(CODES.VALIDATION_FAILED, 'pass skill_ids and/or keyword', 'Use list_skills to find ids; the unfiltered board is 300 recent jobs.');
    const v = validateSkillIds(skill_ids);
    if (!v.ok) return fail(CODES.VALIDATION_FAILED, `unknown skill id(s): ${v.unknown.join(', ')}, the site would silently return the UNFILTERED board`, 'Look ids up with list_skills.', { unknown: v.unknown });
    const query = { isFromJobsearchForm: 1, ...(skill_ids.length ? { skill_tags: skill_ids.join(',') } : {}), ...(keyword ? { jobkeyword: keyword } : {}) };
    for (const t of types) query[TYPES[t]] = 'on';
    const offset = (page - 1) * 30;
    const gw = makeGw({ requireSession: false });
    const res = await pageWithSessionIfAny(gw, offset ? `/jobseekers/jobsearch/${offset}` : '/jobseekers/jobsearch', { query });
    const bad = gw.classify(res, 'www'); if (bad) return bad;
    const parsed = parseSearch(res.html);
    rememberSlugs(parsed.jobs);
    // An unusable page is NOT an empty result set. If BOTH the "Displaying N out of M" header and
    // every job-card selector came up empty, the page shape drifted (or this was not the board at
    // all) and {total:0, jobs:[]} would be reported as a cheerful "no jobs match today", the same
    // class of bug as the zeroed watermark and the empty-snapshot affirmation. A GENUINELY empty
    // search still matches the header ("Displaying 0 out of 0") and must still succeed, so both
    // signals have to be absent before this refuses.
    if (!parsed.headerMatched && parsed.jobs.length === 0) {
      return fail(CODES.ENGINE_ABORT, 'the search response matched neither the "Displaying N out of M" header nor a single job card, the page shape drifted, or this was not the job board. This is NOT "no jobs match".',
        'Do not read this as an empty result set and do not tell the user there is nothing new. Re-check the search markup against test/fixtures/search-baseline.html (the parse tests are the tripwire) before trusting any search answer.',
        { page, offset, title: res.title, length: res.html.length });
    }
    const pageSize = 30;
    // Header-only drift (the count phrase is gone but cards DID parse) is the seventh appearance of
    // the same invariant. Reporting the header's zero here, `total:0, shown:0, hasMore:false`
    // beside thirty parsed jobs, is arithmetically consistent and the most confident possible lie:
    // an agent deciding whether to page further reads that zero and stops. An unreadable source
    // must not produce a confident number, so the counts come from the CARDS and the count the
    // page refused to tell us stays `null` (unknown), never 0 (a claim). `capped` is derived from
    // `total`, so it is unknown too. hasMore falls back to "did a full page come back?".
    if (!parsed.headerMatched) {
      const shown = parsed.jobs.length;
      return ok({ ...parsed, total: null, shown, capped: null, page, offset, pageSize,
        hasMore: shown >= pageSize && offset + shown < 300,
        note: 'The "Displaying N out of M" result count could not be read from this page (headerMatched:false), so `total` and `capped` are UNKNOWN (null), not zero. `shown` and `hasMore` are derived from the job cards that actually parsed on this page. Do not report a result count from this answer; page on until hasMore is false instead.' });
    }
    return ok({ ...parsed, page, offset, pageSize, hasMore: offset + parsed.shown < Math.min(parsed.total, 300),
      note: parsed.capped ? 'The site caps any search at 300 results. Narrow with another skill id, or use list_new_jobs (sitemap, no cap).' : undefined });
  });

  H.get_employer_reports = guard(async ({ employer_id }) => {
    const gw = makeGw({ requireSession: false });
    // The site's own page fetches this JSON in the background; sending it as a navigation put a
    // JSON endpoint in the referer chain, which no browser would do.
    const res = await pageWithSessionIfAny(gw, '/report-job/flagged-jobs', { query: { employer_id }, kind: 'xhr' });
    const bad = gw.classify(res, 'www'); if (bad) return bad;
    let body; try { body = JSON.parse(res.html); } catch { return fail(CODES.ENGINE_ABORT, 'flagged-jobs did not answer JSON', 'Inspect the employer id.'); }
    // This sits on the VETTING path, immediately before an irreversible send: an agent reads
    // count:0 as "this employer is clean". `(body.data ?? [])` turned a 200 with a drifted, null
    // or non-array body into exactly that reassurance. An unusable source is not an empty source,
    // only a real array (including a real empty one) may answer "no reports filed".
    if (!Array.isArray(body?.data)) {
      return fail(CODES.ENGINE_ABORT, `flagged-jobs answered ${res.status} but \`data\` was not an array (got ${body?.data === undefined ? 'no data key' : body?.data === null ? 'null' : typeof body.data}), the shape drifted. This is NOT "no reports against this employer".`,
        'Do NOT treat this employer as vetted or clean, and do not apply on the strength of it. Re-check /report-job/flagged-jobs by hand, or vet the employer another way first.',
        { employerId: Number(employer_id) });
    }
    const reports = body.data.map(cleanReport);
    return ok({ employerId: Number(employer_id), count: reports.length, reports });
  });

  H.get_job = guard(async ({ job_id, slug, include_reports = false }) => {
    let gw; let withSession = true;
    try { gw = makeGw({}); } catch (e) { if (e.code !== CODES.SESSION_MISSING && e.code !== CODES.SESSION_EXPIRED) throw e; gw = makeGw({ requireSession: false }); withSession = false; }
    const path = jobPath(job_id, slugFor(job_id, slug));
    const res = withSession ? await gw.www('GET', path) : await gw.wwwPublic(path);
    if (res.status === 404) return fail(CODES.NOT_FOUND, `no job ${job_id}`, 'Check the id.');
    const bad = gw.classify(res, 'www');
    if (bad) {
      // classify()'s loggedOut verdict means SESSION_EXPIRED, which is only true when we HAD a
      // session. On the public leg we never sent one, so a login-page response there means the
      // route needs a session we don't have, SESSION_MISSING, not SESSION_EXPIRED. Every other
      // verdict (403/429/5xx/etc.) is equally true on both legs and must not be swallowed.
      if (!withSession && bad.code === CODES.SESSION_EXPIRED) {
        return fail(CODES.SESSION_MISSING, 'the public (no-session) job page came back as the login page, this route needs a session', RECONNECT);
      }
      return bad;
    }
    const job = parseJob(res.html);
    if (!job.id) return fail(CODES.NOT_FOUND, `job ${job_id} did not render a job page (title: ${res.title})`, 'The job may have been removed.');
    // Only two states answer "have I applied?": the site's Applied marker says yes, an apply form
    // says no. Closed and unknown say nothing about it, and neither does a page without a session
    // (the markers are session-only, so a logged-out "not closed" is unknown too).
    const out = { ...job, url: `https://www.onlinejobs.ph${jobPath(job.id, slug)}`, sessionUsed: withSession,
      closed: withSession || job.closed ? job.closed : null,
      alreadyApplied: !withSession ? null : job.applyState === 'applied' ? true : job.applyState === 'open' ? false : null };
    delete out.applyForm;   // the contact_email blob is credential-shaped; apply_to_job re-reads it itself
    // A reports lookup that FAILED must not degrade to `[]`: the empty array is what a reader
    // actually reads, and it says "clean employer" while an error object sits unread beside it.
    // `null` is the only honest answer for "unknown", reportsError carries the reason.
    if (include_reports && job.employerId) { const r = await H.get_employer_reports({ employer_id: job.employerId }); out.reports = r.ok ? r.data.reports : null; out.reportsError = r.ok ? undefined : r; }
    return ok(out);
  });

  H.list_new_jobs = guard(async ({ since_job_id, advance_watermark = false, limit = 200 }) => {
    const storedWatermark = readWatermark(state.stateFile);
    const since = since_job_id ?? storedWatermark;
    const { entries, max, count, status } = await fetchJobIds(state.fetchImpl);
    rememberSlugs(entries);
    if (status !== 200) return fail(CODES.ENGINE_ABORT, `sitemap1.xml answered ${status}`, 'Retry later.');
    const fresh = entries.filter((e) => e.id > since).sort((a, b) => b.id - a.id);
    // Two failure modes for the watermark write, guarded separately because they fail
    // differently: (a) a 200 that parsed zero entries means the sitemap's shape drifted out
    // from under our regex, writing anything then is writing a guess, so hold the watermark
    // and say why. (b) entries DID parse, but never let the write regress the stored value,
    // a stale/truncated sitemap could otherwise silently rewind the watermark and re-report
    // hundreds of old jobs as new on the next run.
    let watermarkAdvanced = false; let note;
    if (advance_watermark) {
      if (count === 0) {
        note = 'sitemap1.xml parsed zero entries from a 200 response, the watermark was held, not advanced.';
      } else {
        writeWatermark(state.stateFile, Math.max(max, storedWatermark));
        watermarkAdvanced = true;
      }
    }
    return ok({ since, maxJobId: max, sitemapCount: count, newCount: fresh.length, jobs: fresh.slice(0, limit).map((e) => ({ ...e, url: `https://www.onlinejobs.ph/jobseekers/job/${e.slug}-${e.id}` })), watermarkAdvanced, ...(note ? { note } : {}) });
  });

  const apiCall = async (gw, m, p, o) => { const res = await gw.api(m, p, o); return { res, bad: gw.classify(res, 'api') }; };

  H.get_apply_points = guard(async () => {
    const gw = makeGw({}); const { res, bad } = await apiCall(gw, 'GET', '/users/profile'); if (bad) return bad;
    return ok({ applyPoints: Number(res.json?.total_apply_points ?? NaN), jobseekerId: res.json?.jobseeker_id ?? null });
  });

  H.list_bookmarks = guard(async () => {
    const gw = makeGw({}); const { res, bad } = await apiCall(gw, 'GET', '/bookmarks'); if (bad) return bad;
    const rows = Array.isArray(res.json) ? res.json : (res.json?.data ?? []);
    return ok({ count: rows.length, bookmarks: rows.map((b) => ({ id: b.id, jobId: b.job_id, note: b.note, jobTitle: b.job_title, jobDate: b.job_date, jobUpdatedAt: b.job_updated_at })) });
  });

  H.bookmark_job = guard(async ({ job_id, note = '' }) => {
    const gw = makeGw({});
    const { res, bad } = await apiCall(gw, 'POST', '/bookmarks', { json: { job_id, note } }); if (bad) return bad;
    // A 201 here has lied before (the pin endpoint answered 201 with job_id:false and saved nothing). Read it back.
    const back = await H.list_bookmarks({}); if (!back.ok) return back;
    const row = back.data.bookmarks.find((b) => Number(b.jobId) === Number(job_id));
    // Raw echo is safe ONLY because /bookmarks answers {job_id, note_id}, no third-party name/email in
    // this body. A handler pointed at a message-shaped endpoint must NOT reuse this shape unvetted.
    if (!row) return fail(CODES.PARTIAL_SEND, `POST /bookmarks answered ${res.status} but job ${job_id} is not in the bookmarks list`, 'Nothing to retry blindly; inspect data.response.', { response: res.json });
    return ok({ verified: true, bookmark: row });
  });

  // The applications ledger is message/sent: an application IS a sent thread (thread.job_id, with
  // thread.apply_points stored negative). This tool used to read message/jobs, which is NOT that,
  // on 2026-09-11 it held 56 job ids, every one of them in message/sent, and omitted the three most
  // recent applications, one of them sent a minute earlier. It does not move on a send, so the
  // live-proof no-send gate that diffed it passed 56 -> 56 while proving nothing (PROOF-LEDGER 50).
  // No `page` walks every page (bounded) so dedup sees the whole account; a `page` reads just one.
  const MAX_SENT_PAGES = 20;
  H.list_applications = guard(async ({ page, per_page = 100 }) => {
    const gw = makeGw({});
    const first = page ?? 1;
    const threads = []; let metaTotal; let lastPage = 1; let complete = true;
    for (let p = first; ; p++) {
      const { res, bad } = await apiCall(gw, 'GET', '/message/sent', { query: { page: p, per_page } }); if (bad) return bad;
      const data = res.json?.data;
      // A drifted body is not an empty ledger: "no applications" is read right before a send.
      if (!Array.isArray(data)) return fail(CODES.ENGINE_ABORT, `message/sent page ${p} carried no data array`, 'The response shape drifted, do not read this as "no applications".', { page: p });
      if (p === first) { metaTotal = res.json?.meta?.total; lastPage = Number(res.json?.meta?.last_page ?? 1) || 1; }
      threads.push(...data);
      if (page != null || p >= lastPage) break;
      if (p - first + 1 >= MAX_SENT_PAGES) { complete = false; break; }
    }
    // `total` keeps two provenances apart for a caller that uses it as evidence: the envelope's own
    // count of sent threads (authoritative), or a fallback to the rows actually read (derived).
    const fromMeta = metaTotal != null && Number.isFinite(Number(metaTotal));
    const byJob = new Map();
    for (const r of threads) {
      const t = r?.thread; if (t?.job_id == null) continue;
      const jobId = Number(t.job_id);
      if (!byJob.has(jobId)) byJob.set(jobId, { jobId, threadHashId: t.hash_id ?? null, jobHashId: t.job_hash_id ?? null, subject: t.subject ?? null, pointsSpent: Math.abs(Number(t.apply_points ?? 0)), latestMessageDate: r.latest_message_date ?? null, hasUnread: Boolean(r.unread_status) });
    }
    return ok({ total: fromMeta ? Number(metaTotal) : threads.length, totalSource: fromMeta ? 'meta' : 'rows', newestThreadId: threads[0]?.thread?.id ?? null,
      lastPage, complete: page != null ? null : complete, jobs: byJob.size, applications: [...byJob.values()] });
  });

  H.get_thread = guard(async ({ hash_id, page = 1, per_page = 20 }) => {
    // Don't refuse on shape alone, that's a guess about the id space we never fully observed.
    // Send the request as given; only reinterpret a 404 when the id also looked numeric, since
    // thread routes take the HASH id and a numeric thread.id is the obvious mistake to make.
    const looksNumeric = /^\d+$/.test(String(hash_id));
    const gw = makeGw({}); const { res, bad } = await apiCall(gw, 'GET', `/message/thread/${encodeURIComponent(hash_id)}`, { query: { page, per_page } });
    if (bad) {
      if (bad.code === CODES.NOT_FOUND && looksNumeric) {
        return fail(CODES.VALIDATION_FAILED, 'hash_id looks numeric and the API answered 404, thread routes take the HASH id (numeric ids 404)', 'Use thread.hash_id from list_applications / message/sent.');
      }
      return bad;
    }
    const rows = res.json?.data ?? [];
    return ok({ page, total: res.json?.meta?.total ?? rows.length, subject: rows[0]?.thread?.subject ?? null, jobId: rows[0]?.thread?.job_id ?? null, jobTitle: rows[0]?.thread?.job_title ?? null,
      messages: rows.map((m) => ({ id: m.message?.message_id, from: m.owner?.name ?? null, fromIsEmployer: Boolean(m.owner?.employer_type), body: m.message?.body, created: m.message?.created })) });
  });

  // Applying is two POSTs to the SAME url (`/apply`): the first (whose form is the job page's
  // hidden fields) opens the composer and is proven side-effect-free; the second (the composer's
  // own hidden fields plus subject/message/points) sends. Every guard below runs BEFORE the
  // second POST is ever built, see task-8-report.md for the reachability ledger.
  //
  // Fix round 1 / CRITICAL 1: everything from the send POST onward runs in its own try/catch,
  // guarded by `sendIssued`. The api rail's bearer expires independently of the www rail (see
  // gateway.mjs mintBearer), so a routine bearer death AFTER the send has already gone out must
  // never surface as guard()'s generic ENGINE_ABORT + "nothing more was sent", that would tell a
  // caller to reconnect and retry, messaging the employer a second time. Once sendIssued is true,
  // every throw and every otherwise-unclassifiable response becomes PARTIAL_SEND.
  //
  // Fix round 2: the read-back's snapshot-failure fallback no longer degrades to "any thread for
  // this job" (that re-admits the exact banner-is-not-proof bug this whole mechanism exists to
  // close), it degrades to a freshness check (latest_message_date within 5 minutes of the send),
  // and a null thread.id can never serve as differential proof on either side of the comparison.
  H.apply_to_job = guard(async ({ job_id, subject, message, points = 1, confirm = false }) => {
    if (!subject?.trim() || !message?.trim()) return fail(CODES.VALIDATION_FAILED, 'subject and message are both required by the site', 'Draft both first; nothing was sent.');
    const gw = makeGw({});
    // 1. The job page: is the apply form there? Its hidden fields (incl. the per-job contact_email blob) are re-read every time.
    const jp = await gw.www('GET', jobPath(job_id, slugFor(job_id))); const badJ = gw.classify(jp, 'www'); if (badJ) return badJ;
    const job = parseJob(jp.html);
    if (!job.id) return fail(CODES.NOT_FOUND, `job ${job_id} did not render`, 'Check the id; nothing was sent.');
    if (job.id !== Number(job_id)) return fail(CODES.ENGINE_ABORT, `asked for job ${job_id} but the page rendered job ${job.id}`, 'Nothing was sent; inspect the rail.');
    // `force` was removed: the site deletes the apply form once you have applied, so there is no
    // second-application path a caller-side flag could ever unlock. A parameter that can never
    // change the outcome is a false promise, so the refusal below is unconditional.
    // No form has three explanations and the page names two of them. The third, no marker at
    // all, is refused as a drift, never guessed into "already applied".
    if (!job.canApply) {
      const j = { id: job.id, title: job.title, employerId: job.employerId };
      if (job.applyState === 'applied') return fail(CODES.ALREADY_APPLIED, `you applied to job ${job_id} on ${job.appliedDate}, the page shows the Applied marker and no apply form. Nothing can force a second application.`, 'Nothing was sent.', { job: j, appliedDate: job.appliedDate });
      if (job.applyState === 'closed') return fail(CODES.JOB_CLOSED, `job ${job_id} is closed, the page says "This job has been closed." and carries no apply form.`, 'Nothing was sent. Pick another job.', { job: j });
      return fail(CODES.ENGINE_ABORT, `job ${job_id} carries no apply form and neither the Applied nor the closed marker (title: ${jp.title}), the page shape may have drifted.`, 'Nothing was sent. Open the job in a browser before trying again.', { job: j });
    }
    // 2. Open the composer (proven side-effect-free). Verify it is for THIS job and read the balance.
    const cp = await gw.www('POST', '/apply', { form: job.applyForm }); const badC = gw.classify(cp, 'www'); if (badC) return badC;
    const comp = parseComposer(cp.html);
    if (!comp.isComposer || comp.jobId !== job.id) return fail(CODES.ENGINE_ABORT, `POST /apply did not open a composer for job ${job.id} (title: ${cp.title})`, 'Nothing was sent; inspect the rail.');
    if (comp.apLeft != null && points > comp.apLeft) return fail(CODES.VALIDATION_FAILED, `points ${points} exceeds the balance ${comp.apLeft}`, 'Lower points; nothing was sent.');
    // A composer without a named submit control cannot be sent the way a browser sends it: the site
    // ignores a POST that lacks the clicked button's `op`, and the result is a PARTIAL_SEND that
    // spent nothing and proved nothing. Refuse before dispatch instead.
    if (!comp.submit) return fail(CODES.ENGINE_ABORT, `the composer for job ${job.id} carries no named submit control (the site's send button is <button name="op">), a send without it is ignored by the site`, 'Nothing was sent; the composer shape may have drifted.');
    // subject/message are `verbatim()` so the outbound scrub leaves them ALONE. Consent is this
    // tool's entire safety mechanism, and the wire carries these two strings unmodified: a cover
    // letter reading "Credentials: BS Computer Science" was previewed as "Credentials: <redacted>"
    // and then sent in full, so the user approved text that was not the text sent. They came from
    // the caller and go straight to the employer, so echoing them back leaks nothing new. Every
    // other field here, all of it read off the site, is still scrubbed.
    const preview = { jobId: job.id, title: job.title, employer: job.employer, employerId: job.employerId, subject: verbatim(subject), message: verbatim(message), contactInfo: comp.fields.contact_info == null ? null : verbatim(comp.fields.contact_info), points, applyPointsBefore: comp.apLeft, sentTodayBefore: Number(comp.fields.email_sent_count_today ?? NaN) };
    if (confirm !== true) return fail(CODES.CONFIRM_REQUIRED, 'preview only, nothing was sent', 'This messages a real employer and cannot be unsent. Show the preview to the user; on their word for THIS job, call again with confirm:true.', { preview });
    // 2b. A free, side-effect-free snapshot of the sent-thread ids for this job, taken BEFORE the
    // send. When it succeeds, the post-send check requires a thread that is genuinely NEW, absent
    // from this snapshot, a true differential, never an any-thread-for-this-job match. A null
    // thread.id can never serve as proof (it cannot be told apart from any other null), so null ids
    // are dropped from the snapshot set AND excluded from post-send candidates.
    //
    // Fix round 3: an absent or unusable snapshot is NOT an empty snapshot. `gateway.mjs`'s api()
    // sets json:null on a non-JSON body, and a 200 with a malformed/missing/non-array `data` (null,
    // {}, {data:null}, {data:{}}, ...) would otherwise read as "genuinely nothing sent yet" and let
    // a stale pre-existing thread affirm the send. So `snapshotOk` requires `Array.isArray(data)`,
    // anything else, including any thrown error (a real network failure, not just a "programming
    // error"), demotes to the freshness fallback below. This is a PRE-SEND step: nothing has been
    // dispatched yet, so demoting (fall to freshness, or refuse) is always the safe direction,
    // there is nothing here worth distinguishing "rail failure" from "malformed body" for.
    //
    // Fix round 4: `Array.isArray(data)` alone was still the same bug one level in. An array that
    // yields ZERO usable thread ids ({data:[{}]}, {data:[{thread:{id:null}}]}) is an unusable
    // source, not an empty one, yet it set snapshotOk, and the post-send `!snapshotIds.has(t.id)`
    // then affirmed a PRE-EXISTING thread as verified:true, proof:'differential'. So a non-empty
    // array must also have produced at least one id. A genuinely empty array (length 0) is still a
    // real, usable snapshot: it says "no sent threads yet", which is exactly what it means.
    let snapshotOk = false;
    const snapshotIds = new Set();
    try {
      const snap = await gw.api('GET', '/message/sent', { query: { page: 1, per_page: 10 } });
      const data = snap.json?.data;
      if (!gw.classify(snap, 'api') && Array.isArray(data)) {
        const ids = new Set();
        for (const r of data) { const id = r?.thread?.id; if (id != null) ids.add(id); }
        if (data.length === 0 || ids.size > 0) {
          snapshotOk = true;
          for (const id of ids) snapshotIds.add(id);
        }
      }
    } catch { /* snapshot unavailable for any reason, fall back to freshness-only matching below; nothing was sent yet */ }
    // 3. Send: every hidden field the composer carried, plus the three the user supplies.
    const form = { ...comp.fields, 'info[subject]': subject, 'info[message]': message, points: String(points) };
    try {
      // This try block deliberately begins BEFORE the send is dispatched: every exit from here on,
      // the dispatch itself throwing, a bad response, a read-back throwing, reports sendIssued:true
      // by construction, never guard()'s generic "nothing more was sent".
      // A person sits in the composer while they read their letter over; this client would do it in
      // the two seconds the throttle allows, and open-then-send-in-2s is the shape of a script.
      // Wait a human-length beat first. The preview path returns above and never reaches here.
      await gw.sleep?.(6000 + Math.floor(Math.random() * 9000));
      const sendTime = Date.now();
      const sp = await gw.www('POST', '/apply', { form });
      const badS = gw.classify(sp, 'www');
      if (badS) return fail(CODES.PARTIAL_SEND, `THE SEND POST WAS ISSUED, a message may already be in the employer's inbox. The site's response to it could not be classified cleanly (${badS.code}: ${badS.detail}).`, 'Do NOT resend. Check list_applications / get_thread before doing anything else, a retry may message the employer twice.', { sendIssued: true, banner: null, preview });
      const result = parseSendResult(sp.html);
      // 4. Read it back on the OTHER rail. The banner is a 200; a genuinely NEW thread is the proof.
      //    Snapshot succeeded → differential only (a pre-existing/re-matched thread never affirms).
      //    Snapshot failed    → freshness only (latest_message_date within 5 minutes of the send),
      //    NOT an any-thread-matches fallback; that would re-admit exactly the bug this read-back exists to close.
      const sentRes = await gw.api('GET', '/message/sent', { query: { page: 1, per_page: 10 } });
      const rows = sentRes.json?.data ?? [];
      const forThisJob = rows.filter((r) => Number(r.thread?.job_id) === job.id);
      let thread; let proof;
      if (snapshotOk) {
        thread = forThisJob.map((r) => r.thread).find((t) => t?.id != null && !snapshotIds.has(t.id));
        proof = 'differential';
      } else {
        const fresh = forThisJob.find((r) => { const ts = Date.parse(r.latest_message_date); return !Number.isNaN(ts) && Math.abs(sendTime - ts) <= 5 * 60 * 1000; });
        thread = fresh?.thread;
        proof = 'freshness';
      }
      // Record what the site actually answered. A response that is the composer again is what a
      // composer-open returns, strong evidence the send was ignored, but it stays PARTIAL_SEND:
      // only the read-backs (message/sent, the job page's Applied marker, the AP balance) settle it.
      const reRenderedComposer = parseComposer(sp.html).isComposer;
      if (!thread) return fail(CODES.PARTIAL_SEND, `THE SEND POST WAS ISSUED, a message may already be in the employer's inbox. ${snapshotOk ? 'no thread absent from the pre-send snapshot appeared for this job' : 'the pre-send snapshot itself failed and no thread for this job has a timestamp within 5 minutes of the send'} (banner: ${result.sent ? 'shown' : 'not shown'}; the site answered ${sp.status} "${sp.title}"${reRenderedComposer ? ', which is the composer again, what a composer-open returns, so the send was most likely ignored' : ''}).`, 'Do NOT resend. Check list_applications / get_thread before doing anything else, a retry may message the employer twice.', { sendIssued: true, banner: result.banner, response: { status: sp.status, title: sp.title, reRenderedComposer }, preview });
      const pointsSpent = Math.abs(Number(thread.apply_points ?? points));
      return ok({ verified: true, sent: true, proof, jobId: job.id, title: job.title, employerId: job.employerId, threadHashId: thread.hash_id, subject: thread.subject, pointsSpent, applyPointsBefore: comp.apLeft, applyPointsAfter: comp.apLeft != null ? comp.apLeft - pointsSpent : null, banner: result.banner });
    } catch (e) {
      // Every throw from the moment the send POST is dispatched onward, a rejected fetch, the api
      // rail's bearer dying mid-apply, anything, lands here. The send may already have gone out;
      // this must never be answered as guard()'s generic "nothing more was sent".
      return fail(CODES.PARTIAL_SEND, `THE SEND POST WAS ISSUED, a message may already be in the employer's inbox. The read-back that would prove it threw: ${e?.message ?? String(e)}.`, 'Do NOT reconnect-and-retry. Check list_applications / get_thread before doing anything else, a retry may message the employer twice.', { sendIssued: true, banner: null, preview });
    }
  }, { exemptFreeText: ['subject', 'message'] });

  // Escape hatch for the ~35 catalogued endpoints no typed tool wraps.
  // A write (anything but GET) sends NOTHING
  // without confirm:true, checked before makeGw() is even called. `body` travels as `json` on
  // the api rail and as `form` on www; www's encodeForm handles arrays and drops null/undefined
  // the same way encodeQuery does, which matters here specifically because this tool is the one
  // place a caller-supplied object reaches encodeForm unshaped.
  H.raw_request = guard(async ({ rail, method = 'GET', path, query, body, confirm = false }) => {
    if (!path.startsWith('/')) return fail(CODES.VALIDATION_FAILED, 'path must start with /', 'e.g. /message/unread-count on the api rail, /jobseekers/bookmarked_jobs on www.');
    // Two halves, because they fail differently and a guard on the send endpoint that can be
    // walked around with three extra characters is a comment, not a guard.
    //
    // (a) Refuse traversal outright. `..` has no legitimate use against either rail's routes, and
    // silently normalising one away is how the NEXT bypass gets written, the refusal has to be
    // visible to whoever tried it.
    if (TRAVERSAL.test(path)) {
      return fail(CODES.VALIDATION_FAILED, `path contains a ".." segment (${path}), raw_request takes a literal route, never a relative one`,
        'Pass the route you actually mean, e.g. /message/unread-count or /jobseekers/bookmarked_jobs. Nothing was sent.');
    }
    // (b) Test the SEND-endpoint refusal against what the origin will really be asked for.
    // `/apply` on www IS the send endpoint: reached through here, a POST with confirm:true would
    // bypass the preview, the ALREADY_APPLIED refusal, the wrong-job guards and the new-thread
    // read-back, all at once. It was blocked today only by an accident, guard()'s credential scan
    // refuses a `contact_email` key and the send cannot be built without one, and an incidental
    // defence is not a defence. Refuse on any method: a GET there is useless anyway, so there is
    // no legitimate use to preserve and no method gap to leave. Checking the raw string ALONE was
    // itself bypassable (`/jobseekers/../apply`), so both forms are tested.
    const resolved = pathCandidates(path);
    // A `query` object lands on the same URL, so its keys can route too.
    const candidates = resolved && [...resolved, ...Object.keys(query ?? {}).map((k) => `?${k}`)];
    if (candidates === null) {
      return fail(CODES.VALIDATION_FAILED, `path is not a usable URL path (${path})`, 'Pass a plain route beginning with /. Nothing was sent.');
    }
    // Report the rewritten form when there is one, so the refusal says what the path resolves to.
    const hitsApply = candidates.find((c) => c !== path && APPLY_PATH.test(c)) ?? candidates.find((c) => APPLY_PATH.test(c));
    if (rail === 'www' && hitsApply !== undefined) {
      return fail(CODES.VALIDATION_FAILED, `${method} ${path}${hitsApply === path ? '' : ` (resolves to ${hitsApply})`} on the www rail is the job-application SEND endpoint, raw_request will never send an application`,
        'Use apply_to_job instead: it previews first and sends nothing without confirm:true, refuses an already-applied job, checks the composer is for the right job, and proves the send by reading a genuinely new thread back. Nothing was sent.');
    }
    // The only www write this server needs is the application send, and apply_to_job owns it.
    // An empty allowlist cannot be walked around the way a send-path denylist can.
    if (rail === 'www' && method !== 'GET') {
      return fail(CODES.VALIDATION_FAILED, `${method} ${path}: the www rail is read-only through raw_request`, 'Use apply_to_job to send an application; other writes go through the api rail. Nothing was sent.');
    }
    if (method !== 'GET' && confirm !== true) return fail(CODES.CONFIRM_REQUIRED, `${method} ${path} is a write`, 'Pass confirm:true only with the user\'s word; nothing was sent.');
    const gw = makeGw({});
    if (rail === 'api') {
      const res = await gw.api(method, path, { query, json: body });
      const bad = gw.classify(res, 'api'); if (bad) return bad;
      return ok({ status: res.status, json: res.json });
    }
    const res = await gw.www(method, path, { query, form: body });
    const bad = gw.classify(res, 'www'); if (bad) return bad;
    // The contract-boundary scrub only knows `label: value` / `label=value`; HTML writes its
    // credentials as attribute pairs (`<input name="csrf-token" value="…">`), which that rule
    // never matched, so htmlHead used to return a live CSRF token and the per-job contact_email
    // blob in full. Collapse those pairs here, before the generic scrub runs on top. Strip the
    // WHOLE page and slice afterwards, never the other way round: a credential <input> straddling
    // the 4 KB cut would otherwise be truncated mid-tag and survive the strip with its value.
    return ok({ status: res.status, title: res.title, length: res.html.length, htmlHead: stripHtmlCredentialAttributes(res.html).slice(0, 4000) });
  });

  return H;
}

const S = {
  auth_status: {},
  list_skills: { query: z.string().min(1), limit: z.number().int().min(1).max(50).optional() },
  search_jobs: { skill_ids: z.array(z.number().int()).max(3).optional(), keyword: z.string().optional(), types: z.array(z.enum(['gig', 'partTime', 'fullTime'])).optional(), page: z.number().int().min(1).max(10).optional() },
  get_employer_reports: { employer_id: z.number().int() },
  get_job: { job_id: z.number().int(), slug: z.string().optional(), include_reports: z.boolean().optional() },
  list_new_jobs: { since_job_id: z.number().int().optional(), advance_watermark: z.boolean().optional(), limit: z.number().int().min(1).max(2000).optional() },
  get_apply_points: {},
  list_bookmarks: {},
  bookmark_job: { job_id: z.number().int(), note: z.string().max(500).optional() },
  list_applications: { page: z.number().int().min(1).optional(), per_page: z.number().int().min(1).max(100).optional() },
  get_thread: { hash_id: z.string().min(6), page: z.number().int().min(1).optional(), per_page: z.number().int().min(1).max(100).optional() },
  apply_to_job: { job_id: z.number().int(), subject: z.string().min(1).max(200), message: z.string().min(1).max(20000), points: z.number().int().min(0).max(60).optional(), confirm: z.boolean().optional() },
  raw_request: { rail: z.enum(['www', 'api']), method: z.enum(['GET', 'POST', 'PUT', 'PATCH', 'DELETE']).optional(), path: z.string().min(1), query: z.record(z.string(), z.any()).optional(), body: z.record(z.string(), z.any()).optional(), confirm: z.boolean().optional() },
};
const D = {
  auth_status: 'Claims about the captured OnlineJobs.ph session (present, expiry, jobseeker id), never cookie values.',
  list_skills: 'Search the 1,211-skill taxonomy by name fragment; returns ids for search_jobs. GoHighLevel = 24220, Gohighlevel Real Estate = 248.',
  search_jobs: 'Search the job board. skill_ids (max 3, AND) and/or keyword; types default to all three; page 1-10 (30 per page, site caps at 300). Unknown skill ids are REFUSED because the site would silently return the unfiltered board. Prefer skill_ids: keyword is relevance-ranked and lossy. ALWAYS check headerMatched: true means the \'Displaying N out of M\' count was read off the page and total/capped are real; false means it could not be, so total and capped come back null (UNKNOWN, never 0) and shown/hasMore are derived from the cards that parsed, do not quote a result count from such an answer. A response that matches neither the header nor a single job card is ENGINE_ABORT (the page shape drifted), it is never reported as an empty result set; a real empty search still matches the header and returns total:0 normally.',
  get_employer_reports: 'Scam / recruiting-agency reports filed against an employer id (public). Reporter names are stripped. count:0 means the site returned a real, empty list, a drifted or non-array body is ENGINE_ABORT, never a quiet zero, because this is read as "employer is clean" right before an irreversible send.',
  get_job: 'Full job detail by id: description (unmasked with a session), salary, hours, skills, employer name / member-since / total posts, employerId, and the apply state: applyState is \'open\' (apply form present), \'applied\' (the site\'s Applied marker, with appliedDate), \'closed\' ("This job has been closed.") or \'unknown\' (no form and neither marker, logged out, or the page drifted). alreadyApplied is true only for applied and false only for open; closed and unknown answer null (UNKNOWN, never true). Only apply to an open job. include_reports inlines get_employer_reports: reports is an ARRAY when the lookup succeeded (empty array = genuinely no reports) and NULL when it failed, null means UNKNOWN, not clean, and reportsError carries the reason.',
  list_new_jobs: 'Jobs newer than a job-id watermark, from sitemap1.xml (whole board, fresh within a day, no 300 cap). Pass advance_watermark:true to remember the newest id in ~/.uxie-ojp-mcp/state.json.',
  get_apply_points: 'Current apply-point balance from the profile (the site stores it as a string).',
  list_bookmarks: 'Saved jobs from the API (id, jobId, note, title).',
  bookmark_job: 'Save a job with an optional note, POST /bookmarks, then read back; an unverified write returns PARTIAL_SEND.',
  list_applications: 'Every job applied to, read from message/sent, an application IS a sent thread. One row per job: jobId, threadHashId (for get_thread), jobHashId, subject, pointsSpent, latestMessageDate, hasUnread. With no page it walks every page and complete says whether it reached the end; with a page it reads just that page. total is the account\'s sent-thread count and totalSource says where it came from: "meta" is the envelope\'s own count, "rows" means none was carried and total is only the rows read, never use a "rows" total as evidence. newestThreadId moves on every send. A body with no data array is ENGINE_ABORT, never "no applications". (message/jobs is NOT this list: it is a partial subset that omits recent applications and does not move on a send.)',
  get_thread: 'Messages in one application thread by HASH id (thread.hash_id from list_applications / message/sent), employer replies included with bodies. A numeric-looking id is NOT refused up front, the id space was never fully mapped, so it is sent as given; only if the API also answers 404 is it reinterpreted as VALIDATION_FAILED with hash-id guidance. A numeric id that answers 200 is returned normally.',
  apply_to_job: 'SEND a job application, messages a real employer from the user\'s real account and CANNOT be unsent. Without confirm:true it only opens the composer and returns a preview (subject, message, points, employer, apply-point balance). points defaults to 1. Refuses any job whose page has no apply form, and says why: ALREADY_APPLIED (the Applied marker, with appliedDate), JOB_CLOSED ("This job has been closed."), or ENGINE_ABORT (neither marker, the page may have drifted). Nothing overrides any of them and the composer is never opened. Success is proven by reading a genuinely NEW thread back from message/sent, differenced against a pre-send snapshot (data.proof:"differential"); if that snapshot itself failed, a fresh-timestamp match within 5 minutes of the send is accepted instead (data.proof:"freshness"), an any-thread-for-this-job match is never accepted on its own. Anything short of that is PARTIAL_SEND, which means the send POST was already issued and a retry risks a duplicate message, check list_applications / get_thread before doing anything else. applyPointsAfter is derived arithmetic (balance minus spend), not a fresh observation; call get_apply_points for that. The preview\'s subject and message are returned EXACTLY as they will go on the wire (they are exempt from the outbound credential scrub), so what the user approves is what is sent. So is contactInfo: the profile contact block (name, email, phone) the site\'s own form appends to every application, sent exactly as shown.',
  raw_request: 'Escape hatch for the catalogued-but-unwrapped endpoints. Auth is added for you. Writes (anything but GET) need confirm:true or nothing is sent. The www rail is READ-ONLY here (GET only). /apply on the www rail is REFUSED on every method, that is the application send endpoint and reaching it here would skip the preview, the already-applied refusal and the read-back; use apply_to_job. www returns the page title and the first 4 KB of HTML (credential-named input attributes redacted); api returns JSON.',
};

export function registerTools(server, { state, makeGw }) {
  const H = makeHandlers({ state, makeGw });
  for (const [name, handler] of Object.entries(H)) {
    server.registerTool(name, { description: D[name], inputSchema: z.object(S[name] ?? {}).passthrough() },
      async (args) => { const r = await handler(args ?? {}); return { content: [{ type: 'text', text: JSON.stringify(r) }], isError: r.ok === false }; });
  }
}
