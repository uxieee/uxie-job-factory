// The release gate (Task 11). Runs every read tool against the live site, then proves the
// apply_to_job preview path sends nothing by re-reading list_applications (message/sent) and diffing the sent-thread total AND the newest thread id,
// never by trusting the handler's own return value. No credential value, cookie, bearer, or
// contact_email blob, and no third-party name/email from a message payload ever reaches a row or
// the file: every H.* result is already scrubbed by core/errors.mjs, and every summarizer below
// prints counts and claims only, matching that discipline for the few things read outside a
// summarizer (get_thread's hash-id lookup).
//
// Artifacts: every run writes a TIMESTAMPED file under docs/live-proof/LIVE-PROOF-<ISO8601>.md,
// a full history, never overwritten. docs/LIVE-PROOF.md is a POINTER updated to the latest run,
// EXCEPT it is never overwritten by a run that regresses a passing gate to failing or
// not-exercised, that would destroy the one thing the pointer is for (a trustworthy last-known-
// good record) with a run that coincided with, say, an origin outage. When a pointer update is
// skipped, the script says so loudly on stdout; the timestamped file is still written either way.
//
// Exit codes (a release process branches on these, do not collapse them):
//   0  the gate RAN and PASSED (CONFIRM_REQUIRED returned, and the before/after applications
//      total, which must be the envelope's own meta.total, never the row-count fallback,
//      proved nothing was sent).
//   2  the gate could not be EXERCISED this run (no session, no un-applied candidate found among
//      the first GATE_CANDIDATE_LIMIT search results, or ALREADY_APPLIED), this is legitimate
//      site/session state, not a code bug, but it means "gate passed" cannot be claimed either.
//   1  the gate FAILED, a genuine violation (a message was sent without confirm, the total
//      changed, an unexpected error code came back where CONFIRM_REQUIRED was expected) or the
//      script itself threw somewhere main() does not already catch.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
import { makeGateway } from '../core/gateway.mjs';
import { makeHandlers } from '../core/tools.mjs';
import { CODES } from '../core/errors.mjs';
import { DEFAULT_SESSION_FILE, DEFAULT_SESSION_DIR } from '../core/session.mjs';

export const EXIT = { PASS: 0, FAIL: 1, NOT_EXERCISED: 2 };
export const GATE_STATUS = { PASS: 'pass', FAIL: 'fail', NOT_EXERCISED: 'not_exercised' };
const GATE_STATUS_MARKER = /<!--\s*gate-status:\s*(pass|fail|not_exercised)\s*-->/;

export const gateStatusToExit = (status) =>
  status === GATE_STATUS.PASS ? EXIT.PASS : status === GATE_STATUS.FAIL ? EXIT.FAIL : EXIT.NOT_EXERCISED;

// Read the machine-parseable marker a previous run's pointer file carries. Absent file, absent
// marker, or a marker with an unrecognised value all mean "no known-good record to protect",
// never throws, so a hand-edited or pre-this-fix pointer file degrades safely to "update it".
export function parsePointerStatus(markdown) {
  const m = GATE_STATUS_MARKER.exec(markdown ?? '');
  return m ? m[1] : null;
}

// Pure decision: may this run overwrite the pointer file? Only "previously PASS, now not PASS" is
// refused, every other combination (no previous record, previous already degraded/failed, or
// this run also PASS) updates normally, so the pointer always reflects the best evidence available.
export function shouldUpdatePointer({ previousStatus, currentStatus }) {
  return !(previousStatus === GATE_STATUS.PASS && currentStatus !== GATE_STATUS.PASS);
}

// The no-send gate diffs list_applications' `total` (the message/sent thread count) and its
// `newestThreadId` before and after the preview call. It used to diff message/jobs, which does not
// move on a send at all (PROOF-LEDGER row 50): it passed 56 -> 56 while proving nothing. That total
// falls back to the CURRENT PAGE's row count when the envelope carries no `meta`, so a malformed-
// but-200 body used to answer 0 on both sides and pass the gate vacuously, a correct instrument
// measuring nothing. Only an envelope-backed (`totalSource:"meta"`) numeric total counts as a
// reading; anything else is `null`, which the gate already treats as "the no-send claim is
// unverifiable" and fails on.
export const gateTotal = (r) =>
  (r?.ok === true && r?.data?.totalSource === 'meta' && typeof r.data.total === 'number' ? r.data.total : null);
// A send adds a thread at the top of message/sent, so the newest thread id is the second half of the
// differential. Unreadable is null, and the gate fails on null.
export const gateNewest = (r) => (r?.ok === true && r?.data?.newestThreadId != null ? r.data.newestThreadId : null);

// get_job's artifact row. Exported so the null case is testable without running the gate: after
// the reports fix, a FAILED reports lookup answers `reports: null` (unknown) rather than `[]`, and
// the old inline `d.reports.length` threw on it, which run() catches, so the row degraded to
// "(summary unavailable, formatter threw)" and the committed artifact silently lost a reading for
// no reason. "unknown" is the answer; a thrown formatter is not.
export const summariseGetJob = (d) =>
  `employer=${d.employerId} alreadyApplied=${d.alreadyApplied} reports=${d.reports == null ? 'unknown' : d.reports.length} masked=${d.linksMasked}`;

export function buildArtifactBody({ rows, gateOutcome, gateStatus, applicationsBefore, applicationsAfter, timestamp }) {
  return `<!-- gate-status: ${gateStatus} -->\n`
    + `# Live proof, ${timestamp}\n\n`
    + `| tool | ok | summary |\n|---|---|---|\n`
    + rows.map((r) => `| ${r.name} | ${r.ok ? '✅' : r.code} | ${r.summary.replace(/\|/g, '\\|')} |`).join('\n')
    + `\n\napply_to_job preview gate: ${gateOutcome}. `
    + `sent threads before=${applicationsBefore ?? 'n/a'} after=${applicationsAfter ?? 'n/a'}.\n`
    + `\ngate status: ${gateStatus} (exit code ${gateStatusToExit(gateStatus)})\n`;
}

// --- Everything below this line touches the network or the filesystem for real; it is exercised
// only when this file is run directly (`node scripts/live-proof.mjs`), never on import, so tests
// can import the pure helpers above without spawning the gate or making any request.
async function runGate({ fetchImpl = fetch, sessionFile = process.env.OJP_SESSION_FILE ?? DEFAULT_SESSION_FILE } = {}) {
  const state = { sessionFile, stateFile: join(DEFAULT_SESSION_DIR, 'state.json'), fetchImpl };
  const H = makeHandlers({ state, makeGw: (o = {}) => makeGateway({ sessionFile: state.sessionFile, ...o }) });

  const rows = [];
  const record = (name, ok, code, summary) => {
    const row = { name, ok, code: code ?? null, summary: String(summary) };
    rows.push(row);
    console.log(`${name.padEnd(22)} ${ok ? 'ok ' : String(code)} ${row.summary}`);
    return row;
  };

  // Every H.* handler is already guard()-wrapped and never throws (core/tools.mjs). What CAN throw
  // is this script's own glue, reaching into r.data to compute a summary, or to feed the next
  // step. The handler call itself is NOT wrapped in the same try/catch as the summary formatter:
  // the tool's own verdict (r.ok/r.code) must never be overwritten just because a summaryFn threw
  // on an unexpected shape, that would log a working tool as broken in the committed artifact, and
  // the next reader would go hunting a bug that never existed. A formatter failure degrades only the
  // summary text, on a row that still carries the real ok/code.
  async function run(name, args, summaryFn) {
    const r = await H[name](args);
    let summary;
    if (r.ok) {
      try { summary = summaryFn(r.data); }
      catch (e) { summary = `(summary unavailable, formatter threw: ${e?.message ?? String(e)}; tool call itself succeeded)`; }
    } else {
      summary = r.detail;
    }
    record(name, r.ok, r.code, summary);
    return r;
  }
  // For a step that never got its inputs (an earlier step failed), record it as skipped rather
  // than calling the handler with garbage, that would just produce a second, misleading failure.
  const skip = (name, reason) => record(name, false, 'SKIPPED', reason);

  const NO_SESSION_CODES = new Set([CODES.SESSION_MISSING, CODES.SESSION_EXPIRED, CODES.BEARER_UNAVAILABLE]);
  // ALREADY_APPLIED is legitimate site state, not a code bug, degrade like a no-session code
  // rather than failing the gate. (Distinct set: it must never suppress the "unexpected code" branch
  // for anything else, which still needs to hard-fail.)
  const GATE_DEGRADE_CODES = new Set([...NO_SESSION_CODES, CODES.ALREADY_APPLIED, CODES.JOB_CLOSED]);
  const GATE_CANDIDATE_LIMIT = 5; // bounded scan for an un-applied job, the script must never loop

  let gateOutcome = 'not reached';        // for the artifact footer
  let gateFailed = false;                 // set true only by an actual gate violation
  let gatePassed = false;                 // set true only by the full pass path (exercised AND clean)
  let applicationsBefore = null;
  let applicationsAfter = null;
  let newestBefore = null;
  let newestAfter = null;

  async function main() {
    await run('auth_status', {}, (d) => `state=${d.state} jobseeker=${d.jobseekerId != null ? 'present' : 'none'}`);
    await run('list_skills', { query: 'highlevel' }, (d) => d.skills.slice(0, 2).map((s) => `${s.id}=${s.name}`).join(', '));

    const s = await run('search_jobs', { skill_ids: [24220] }, (d) => `total=${d.total} capped=${d.capped} first=${d.jobs[0]?.id}`);
    const jobId = s.ok ? s.data?.jobs?.[0]?.id ?? null : null;

    if (jobId != null) {
      await run('get_job', { job_id: jobId, include_reports: true }, summariseGetJob);
    } else {
      skip('get_job', 'no job id available, search_jobs did not return one');
    }

    await run('get_employer_reports', { employer_id: 700002 }, (d) => `count=${d.count}`);
    await run('list_new_jobs', { since_job_id: 5000900 }, (d) => `new=${d.newCount} max=${d.maxJobId}`);
    await run('get_apply_points', {}, (d) => `ap=${d.applyPoints}`);
    await run('list_bookmarks', {}, (d) => `count=${d.count}`);

    const listRow = await run('list_applications', {}, (d) => `threads=${d.total} jobs=${d.jobs} complete=${d.complete} unread=${d.applications.filter((a) => a.hasUnread).length}`);
    applicationsBefore = gateTotal(listRow);
    newestBefore = gateNewest(listRow);

    // get_thread needs a real hash id, which the brief reaches for via a nested raw_request
    // expression. That's fragile on its own (no session, no sent messages, or a shifted shape all
    // throw mid-expression), resolve it defensively first so a miss records a normal SKIPPED row
    // instead of aborting the whole script.
    let hashId = null;
    try {
      const sent = await H.raw_request({ rail: 'api', path: '/message/sent', query: { per_page: 1 } });
      if (sent.ok) hashId = sent.data?.json?.data?.[0]?.thread?.hash_id ?? null;
    } catch { /* leave hashId null, recorded below */ }
    if (hashId) {
      // Never surface a real message subject line into a repo-committed artifact, carry claims
      // (counts, read state), never content. hasUnread comes from the matching list_applications
      // row (by jobId) rather than from anything in the thread payload itself.
      await run('get_thread', { hash_id: hashId }, (d) => {
        const appRow = listRow.ok ? listRow.data.applications.find((a) => a.jobId === d.jobId) : undefined;
        const unread = appRow ? appRow.hasUnread : 'unknown';
        return `messages=${d.messages.length} unread=${unread}`;
      });
    } else {
      skip('get_thread', 'no sent-thread hash id available (raw_request to /message/sent failed, returned no rows, or no session)');
    }

    // --- Pick a gate subject: the first search result that is NOT already applied to. Blindly
    // taking result #1 is unsafe, the account owner applies to real jobs on this account, so the
    // very first hit for a common skill search can legitimately already be applied to, and that
    // must degrade the gate, not fail it. Bounded to GATE_CANDIDATE_LIMIT candidates so a bad
    // response shape can never turn this into a loop.
    const candidates = s.ok ? (s.data?.jobs ?? []).slice(0, GATE_CANDIDATE_LIMIT) : [];
    let gateJobId = null;
    for (const c of candidates) {
      if (c?.id == null) continue;
      try {
        const gj = await H.get_job({ job_id: c.id });
        if (gj.ok && gj.data.alreadyApplied === false) { gateJobId = c.id; break; }
      } catch { /* try the next candidate */ }
    }

    // --- The gate: apply_to_job WITHOUT confirm must return CONFIRM_REQUIRED and send nothing. ---
    if (gateJobId == null) {
      skip('apply_to_job', `no un-applied job found among the first ${candidates.length} search result(s); gate not exercised`);
      gateOutcome = `not exercised: no un-applied candidate among ${candidates.length} search result(s), apply_to_job was never called, so nothing could have been sent`;
    } else {
      const a = await run('apply_to_job', { job_id: gateJobId, subject: 'live-proof preview', message: 'not sent' }, () => 'UNEXPECTED SEND');
      if (a.ok === true) {
        // Worst case: a live message actually went out under confirm:false. This is never a
        // legitimate degraded state, hard-fail regardless of session status.
        gateFailed = true;
        gateOutcome = 'GATE FAILED: apply_to_job sent a message without confirm:true';
      } else if (a.code === CODES.CONFIRM_REQUIRED) {
        gateOutcome = 'CONFIRM_REQUIRED as expected';
        // Second half of the gate: prove nothing was sent by re-reading the world, not by trusting
        // the CONFIRM_REQUIRED return value.
        const after = await run('list_applications', {}, (d) => `(gate re-read) threads=${d.total}`);
        applicationsAfter = gateTotal(after);
        newestAfter = gateNewest(after);
        if (applicationsBefore == null || applicationsAfter == null || newestBefore == null || newestAfter == null) {
          gateFailed = true;
          gateOutcome += '; GATE FAILED: could not read an envelope-backed (meta.total) sent-thread total AND the newest thread id before and/or after, without both, the no-send claim is unverifiable';
        } else if (applicationsBefore !== applicationsAfter || newestBefore !== newestAfter) {
          gateFailed = true;
          gateOutcome += `; GATE FAILED: message/sent changed (threads ${applicationsBefore} -> ${applicationsAfter}${newestBefore !== newestAfter ? ', and a new thread is on top' : ''}), the preview may have sent something`;
        } else {
          gateOutcome += `; message/sent unchanged (threads ${applicationsBefore}, same newest thread)`;
          gatePassed = true;
        }
      } else if (GATE_DEGRADE_CODES.has(a.code)) {
        // Legitimate degraded state: either no live session (apply_to_job never reached the confirm
        // branch), or ALREADY_APPLIED, the candidate scan's own answer went stale (e.g. the owner
        // applied to it between the scan and this call) or the site's canApply flag disagreed with
        // get_job's alreadyApplied. Either way this is correct site behaviour, not a code bug, so it
        // does not fail the gate, it just means the gate could not be exercised this run.
        gateOutcome = `not exercised: ${a.code}, apply_to_job never reached the confirm check, so nothing could have been sent`;
      } else {
        // Any other code (VALIDATION_FAILED, ENGINE_ABORT, ...) means the confirm gate itself was
        // never exercised for a reason that is neither session state nor legitimate site state.
        // That is exactly the kind of bug this script exists to catch, so it counts as a gate failure.
        gateFailed = true;
        gateOutcome = `GATE FAILED: expected CONFIRM_REQUIRED, got ${a.code} (${a.detail})`;
      }
    }
  }

  try {
    await main();
  } catch (e) {
    // Nothing in main() should throw past run()/skip(), but if something outside those still does,
    // still record it, and since the gate's actual outcome is now unknown, this can never be
    // reported as PASS or as a benign NOT_EXERCISED: it is a script bug, so it fails the gate.
    record('live-proof', false, 'SCRIPT_ERROR', `uncaught: ${e?.message ?? String(e)}`);
    gateFailed = true;
    gateOutcome = `GATE FAILED: script threw before the gate could complete: ${e?.message ?? String(e)}`;
  }

  const gateStatus = gateFailed ? GATE_STATUS.FAIL : gatePassed ? GATE_STATUS.PASS : GATE_STATUS.NOT_EXERCISED;
  return { rows, gateOutcome, gateStatus, applicationsBefore, applicationsAfter };
}

async function writeArtifacts({ rows, gateOutcome, gateStatus, applicationsBefore, applicationsAfter }) {
  const docsDir = fileURLToPath(new URL('../../../../docs', import.meta.url));
  const historyDir = join(docsDir, 'live-proof');
  mkdirSync(historyDir, { recursive: true });

  const timestamp = new Date().toISOString();
  const body = buildArtifactBody({ rows, gateOutcome, gateStatus, applicationsBefore, applicationsAfter, timestamp });

  const historyFile = join(historyDir, `LIVE-PROOF-${timestamp.replace(/[:.]/g, '-')}.md`);
  writeFileSync(historyFile, body);
  console.log(`\nwrote ${historyFile}`);

  const pointerFile = join(docsDir, 'LIVE-PROOF.md');
  const previousStatus = existsSync(pointerFile) ? parsePointerStatus(readFileSync(pointerFile, 'utf8')) : null;
  if (shouldUpdatePointer({ previousStatus, currentStatus: gateStatus })) {
    writeFileSync(pointerFile, body);
    console.log(`wrote ${pointerFile} (pointer updated: ${previousStatus ?? '(none)'} -> ${gateStatus})`);
  } else {
    console.log(`\n*** PRESERVED docs/LIVE-PROOF.md: it records a PASSING gate; this run's status ` +
      `is "${gateStatus}", not "pass". The pointer was left untouched, see ${historyFile} for this run. ***\n`);
  }
}

const isMainModule = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
if (isMainModule) {
  const result = await runGate();
  await writeArtifacts(result);
  const exitCode = gateStatusToExit(result.gateStatus);
  if (exitCode !== EXIT.PASS) {
    console.error(`\n${result.gateStatus === GATE_STATUS.FAIL ? 'GATE FAILED' : 'GATE NOT EXERCISED'}: ${result.gateOutcome}`);
  }
  process.exit(exitCode);
}
