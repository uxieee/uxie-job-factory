// Pure HTML → objects for the PHP host. No I/O, no session. Every selector here was read off the
// live markup captured 2026-09-11 (test/fixtures/*.html); when the site changes, the fixture
// tests are the tripwire.
import { parse as parseHtml } from 'node-html-parser';

const BASE = 'https://www.onlinejobs.ph';
const text = (el) => (el ? el.text.replace(/\s+/g, ' ').trim() : '');
const num = (s) => { const m = String(s ?? '').match(/\d+/); return m ? Number(m[0]) : null; };

export const pageTitle = (html) => (html.match(/<title>([^<]*)<\/title>/i)?.[1] ?? '').trim();
// Auth failure on www is HTTP 200 + the login page. Status codes lie; the title does not.
export const isLoginPage = (html) => /^Login \| OnlineJobs\.ph$/.test(pageTitle(html));

const jobFromHref = (href) => {
  const m = href.match(/\/jobseekers\/job\/([a-z0-9\-]+?)-(\d+)$/);
  return m ? { slug: m[1], id: Number(m[2]) } : null;
};

// Returns a PARSE-CONFIDENCE signal alongside the results: `headerMatched` says whether the
// "Displaying N out of M" phrase was actually found. Without it, a drifted header and a drifted
// card selector both produce {total:0, shown:0, jobs:[]}, indistinguishable from a genuinely
// empty result set, which search_jobs would then report as a cheerful "no jobs match today".
// An unusable source is not an empty source; the caller (tools.mjs search_jobs) fails on
// headerMatched:false AND zero cards, and only on both.
export function parseSearch(html) {
  const root = parseHtml(html);
  const m = html.match(/Displaying\s+(\d+)\s+out of\s+(\d+)/);
  const headerMatched = Boolean(m);
  const shown = m ? Number(m[1]) : 0; const total = m ? Number(m[2]) : 0;
  const jobs = [];
  for (const a of root.querySelectorAll('a[href*="/jobseekers/job/"]')) {
    const card = a.querySelector('.jobpost-cat-box'); if (!card) continue;   // only the card anchors, not "See More"
    const ref = jobFromHref(a.getAttribute('href') ?? ''); if (!ref) continue;
    const h4 = card.querySelector('h4'); const badge = h4?.querySelector('.badge');
    const title = text(h4).replace(text(badge), '').trim();
    jobs.push({
      ...ref, url: `${BASE}/jobseekers/job/${ref.slug}-${ref.id}`, title,
      type: badge ? text(badge) : null,
      postedAt: card.querySelector('[data-temp]')?.getAttribute('data-temp') ?? null,
      salary: text(card.querySelector('dd')) || null,
      snippet: text(card.querySelector('.desc')).replace(/See More$/, '').trim() || null,
      skills: card.querySelectorAll('.job-tag a').map((s) => ({ slug: (s.getAttribute('href') ?? '').split('/c/')[1] ?? '', name: text(s) })),
      isNew: /\bnew\b/i.test(card.querySelector('.badge.new, .badge-new')?.text ?? ''),
    });
  }
  return { total, shown, capped: total >= 300, headerMatched, jobs };
}

// Each stat block on the job page is `dl.row > dt (icon) + dd > h3 (LABEL) + p (value)`.
// Reading it by DOM structure survives copy/whitespace changes better than a flattened-text regex.
function statValue(root, label) {
  for (const h3 of root.querySelectorAll('h3')) {
    if (text(h3) === label) {
      const p = h3.parentNode?.querySelector('p');
      return p ? text(p) : null;
    }
  }
  return null;
}

export function parseJob(html) {
  const root = parseHtml(html);
  const id = num(html.match(/const jobId\s*=\s*(\d+)/)?.[1]);
  const employerId = num(html.match(/const employerId\s*=\s*(\d+)/)?.[1]);
  const desc = text(root.querySelector('#job-description'));
  const skills = root.querySelectorAll('a[href*="/jobseekers/search/c/"]')
    .filter((a) => /card-worker-topskill|badge/.test(a.getAttribute('class') ?? ''))
    .map((a) => ({ slug: (a.getAttribute('href') ?? '').split('/c/')[1] ?? '', name: text(a) }));
  const form = root.querySelector('form[action="/apply"]');
  const applyForm = form
    ? Object.fromEntries(form.querySelectorAll('input[name]').map((i) => [i.getAttribute('name'), i.getAttribute('value') ?? '']))
    : null;
  // "ABOUT THE EMPLOYER" (contact name / member since / total job posts) ships only to a
  // logged-in session, logged out it is an empty `d-none` placeholder. No block, no employer.
  const empHeading = [...root.querySelectorAll('*')].find((e) => text(e) === 'ABOUT THE EMPLOYER');
  const empBlock = empHeading?.parentNode ?? null;
  const empText = empBlock ? text(empBlock) : '';
  const empMatch = empText.match(/Business or Contact Name:\s*(.+?)\s*Member since:\s*(.+?)\s*Total Job Posts:\s*(\d+)/);
  // The apply state has four answers, and the site marks two of them in the job header (an <h3>
  // under the title, seen only by a session): "Date Applied: YYYY-MM-DD" under a disabled Applied
  // button, or "This job has been closed.". A missing form alone answers nothing, the logged-out
  // page and a drifted page look exactly like that, so it is "unknown", never "applied".
  const h3s = root.querySelectorAll('h3').map((e) => text(e));
  const appliedDate = h3s.map((t) => t.match(/Date Applied:\s*(\d{4}-\d{2}-\d{2})/)?.[1]).find(Boolean) ?? null;
  const closed = h3s.some((t) => /^\s*This job has been closed\./i.test(t));
  return {
    id, employerId,
    title: text(root.querySelector('h1')) || null,
    employerName: text(root.querySelector('.got-questions a, .fs-18.fw-600 a')) || null,
    typeOfWork: statValue(root, 'TYPE OF WORK'),
    salary: statValue(root, 'WAGE / SALARY'),
    hoursPerWeek: statValue(root, 'HOURS PER WEEK'),
    dateUpdated: statValue(root, 'DATE UPDATED'),
    description: desc, skills,
    employer: empMatch ? { contactName: empMatch[1].trim(), memberSince: empMatch[2].trim(), totalJobPosts: Number(empMatch[3]) } : null,
    canApply: Boolean(form), applyForm, appliedDate, closed,
    applyState: form ? 'open' : appliedDate ? 'applied' : closed ? 'closed' : 'unknown',
    linksMasked: /Why is this blurred/i.test(text(root.querySelector('body'))),
  };
}

export function parseComposer(html) {
  const root = parseHtml(html);
  const form = root.querySelector('#appy-form');
  if (!form) return { isComposer: false, fields: {}, submit: null, apLeft: null, jobId: null, subjectRequired: false, messageRequired: false };
  // Every named control a BROWSER submits, not just the <input>s. The send button is
  // `<button name="op" value="Send Email">`, and a browser sends `op` because it is the button that
  // was clicked. Without it the server reads the POST as one more composer-open and sends nothing:
  // the plugin's first live send, on 2026-09-11, did exactly that (PARTIAL_SEND, nothing in
  // message/sent, AP untouched). The page's own submit handler also appends `contact_info` from
  // #contact-info-content, the profile contact block, so that is sent too. The button is written
  // last so a stray `op` elsewhere on the page can never stand in for it.
  const fields = {};
  for (const i of form.querySelectorAll('input[name], textarea[name]')) {
    const n = i.getAttribute('name');
    if (n === 'info[subject]' || n === 'info[message]' || n === 'points') continue;
    fields[n] = i.tagName === 'TEXTAREA' ? i.text : (i.getAttribute('value') ?? '');
  }
  const ci = root.querySelector('#contact-info-content');
  if (ci) fields.contact_info = ci.text.replace(/^\r?\n/, '');
  const btn = form.querySelector('button[type="submit"][name]');
  const submit = btn ? { name: btn.getAttribute('name'), value: btn.getAttribute('value') ?? '' } : null;
  if (submit) fields[submit.name] = submit.value;
  const ap = text(root).match(/(\d+)\s*apply points left/);
  return {
    isComposer: true, fields, submit, apLeft: ap ? Number(ap[1]) : null, jobId: num(fields.job_id),
    subjectRequired: Boolean(form.querySelector('input[name="info[subject]"]')?.hasAttribute('required')),
    messageRequired: Boolean(form.querySelector('textarea[name="info[message]"]')?.hasAttribute('required')),
  };
}

export function parseSendResult(html) {
  const m = html.replace(/\s+/g, ' ').match(/Awesome, you have successfully sent the email for your job application!/);
  return { sent: Boolean(m), banner: m ? m[0] : null };
}
