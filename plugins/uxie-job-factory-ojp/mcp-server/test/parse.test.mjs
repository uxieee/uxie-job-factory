import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { isLoginPage, parseSearch, parseJob, parseComposer, parseSendResult } from '../core/parse.mjs';
const fx = (n) => readFileSync(new URL(`./fixtures/${n}`, import.meta.url), 'utf8');

test('login page is recognised by title, not status', () => {
  assert.equal(isLoginPage(fx('login.html')), true);
  assert.equal(isLoginPage(fx('job-public.html')), false);
});

test('search page: total, 30 cards, card fields', () => {
  const r = parseSearch(fx('search-baseline.html'));
  assert.equal(r.shown, 30); assert.ok(r.total >= 30); assert.equal(r.capped, r.total >= 300);
  assert.equal(r.jobs.length, 30);
  const j = r.jobs[0];
  assert.match(String(j.id), /^\d{6,8}$/);
  assert.equal(j.url, `https://www.onlinejobs.ph/jobseekers/job/${j.slug}-${j.id}`);
  assert.ok(j.title.length > 3);
  assert.ok(['Full Time', 'Part Time', 'Gig', null].includes(j.type));
  assert.match(j.postedAt, /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/);
  assert.ok(Array.isArray(j.skills));
  if (j.skills.length) assert.match(j.skills[0].slug, /^[a-z0-9&%\-]+--?[a-z0-9&%\-]*$/i);
});

test('job page: fields, employer block, apply state', () => {
  const j = parseJob(fx('job-public.html'));
  assert.equal(j.id, 5000001);
  assert.equal(j.employerId, 700001);
  assert.equal(j.title, 'Go High Level Expert');
  assert.ok(j.description.length > 100);
  assert.ok(j.skills.length >= 1);
  // The "ABOUT THE EMPLOYER" block ships as an empty, `d-none` placeholder on the
  // logged-out public page (see task-3-report.md for the fixture evidence), the
  // contact name / member-since / post-count text is not served without a session.
  // This is not a selector bug: there is nothing to select.
  assert.equal(j.employer, null);
  assert.equal(j.canApply, false, 'logged-out fixture has no apply form');
  assert.equal(j.applyForm, null);
  assert.equal(j.linksMasked, true);
});

test('composer: every field, AP balance, required flags', () => {
  const c = parseComposer(fx('composer.html'));
  assert.equal(c.isComposer, true);
  assert.equal(c.jobId, 5000004);
  assert.equal(c.apLeft, 60);
  assert.equal(c.subjectRequired, true); assert.equal(c.messageRequired, true);
  assert.deepEqual(Object.keys(c.fields).sort(), ['back_id', 'contact_email', 'contact_info', 'csrf-token', 'email_sent_count_today', 'info[email]', 'info[name]', 'job_id', 'op', 'sent_to_e_id']);
  assert.equal(c.fields.email_sent_count_today, '0');
  // What a browser sends when the button is clicked, and what the page's submit handler appends.
  assert.deepEqual(c.submit, { name: 'op', value: 'Send Email' });
  assert.equal(c.fields.op, 'Send Email', "the composer's own button, never the sign-up form's op on the same page");
  assert.equal(c.fields.contact_info, 'Test Jobseeker\nemail: jobseeker@example.com\nphone: 0000-000-0000');
});

test('send result banner', () => {
  assert.deepEqual(parseSendResult('<h3>Job Application</h3><p>Awesome, you have successfully sent the email for your job application!</p>'), { sent: true, banner: 'Awesome, you have successfully sent the email for your job application!' });
  assert.equal(parseSendResult(fx('composer.html')).sent, false);
});

test('parseSearch reports a parse-confidence signal: headerMatched', () => {
  assert.equal(parseSearch(fx('search-baseline.html')).headerMatched, true);
  assert.equal(parseSearch('<html><body>Displaying 0 out of 0</body></html>').headerMatched, true, 'a genuine zero still matches the header');
  const drifted = parseSearch('<html><body><div class="results">nothing we know</div></body></html>');
  assert.equal(drifted.headerMatched, false);
  assert.deepEqual([drifted.total, drifted.shown, drifted.jobs.length], [0, 0, 0], 'drift and a real empty board are indistinguishable WITHOUT the signal');
});

test('the committed composer fixture carries no real-looking contact_email blob', () => {
  // A 60-char per-job contact_email blob for a real job id was committed here, exactly the
  // artifact class this project forbids in a public repo.
  const c = parseComposer(fx('composer.html'));
  assert.equal(c.fields.contact_email, 'BLOB-FIXTURE');
  assert.doesNotMatch(fx('composer.html'), /value="[0-9a-f]{32,}"/, 'no long hex blob may be committed in a fixture');
});

// The apply state has FOUR answers, not two. The site marks two of them in the job header: an
// applied job shows a disabled "Applied" button and "Date Applied: YYYY-MM-DD", a closed job shows
// "This job has been closed." Reading "no apply form" as "already applied" was the eighth instance
// of the absent-source-read-as-a-positive-answer class, it labelled three closed jobs as applied
// on 2026-09-11 while none of them appeared in the tracker or in list_applications.
const withForm = (html) => html.replace('</body>', '<form action="/apply" method="post"><input type="hidden" name="job_id" value="1"></form></body>');

test('job page: an applied job is read off the page, with its date', () => {
  const j = parseJob(fx('job-applied.html'));
  assert.equal(j.id, 5000002);
  assert.equal(j.canApply, false);
  assert.equal(j.appliedDate, '2026-09-10');
  assert.equal(j.closed, false);
  assert.equal(j.applyState, 'applied');
});

test('job page: a closed job is CLOSED, not applied', () => {
  const j = parseJob(fx('job-closed.html'));
  assert.equal(j.id, 5000003);
  assert.equal(j.canApply, false);
  assert.equal(j.appliedDate, null);
  assert.equal(j.closed, true);
  assert.equal(j.applyState, 'closed');
});

test('job page: an apply form means open, whatever else the page says', () => {
  const j = parseJob(withForm(fx('job-public.html')));
  assert.equal(j.canApply, true);
  assert.equal(j.applyState, 'open');
});

test('job page: no form and neither marker is UNKNOWN, never applied, never closed', () => {
  const j = parseJob(fx('job-public.html'));
  assert.equal(j.canApply, false);
  assert.equal(j.appliedDate, null);
  assert.equal(j.closed, false);
  assert.equal(j.applyState, 'unknown');
});

test('composer: no named submit control means submit:null, a send built from it would be ignored', () => {
  const c = parseComposer(fx('composer.html').replace(/<button[^>]*name="op"[^>]*>/, '<button type="submit" class="btn">'));
  assert.equal(c.isComposer, true);
  assert.equal(c.submit, null);
  assert.notEqual(c.fields.op, 'Send Email');
});
