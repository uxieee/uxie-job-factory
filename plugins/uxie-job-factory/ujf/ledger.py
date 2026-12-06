from __future__ import annotations

import math
import re
import sqlite3
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, List, Optional

ALLOWED = {
    "drafted": {"approved"},
    "approved": {"sent", "unknown"},
    "unknown": {"sent", "unknown", "failed"},
    "failed": {"drafted"},
}

# Empty read-backs needed before an application counts as not sent (lists can lag).
_CHECKS_TO_FAIL = 2
# An application that reached the site: marked sent, or given a sent event by hand.
_WENT_OUT = ("(a.state = 'sent' OR EXISTS (SELECT 1 FROM events e "
             "WHERE e.application_id = a.id AND e.stage = 'sent'))")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _state(conn: sqlite3.Connection, app_id: int) -> str:
    row = conn.execute("SELECT state FROM applications WHERE id = ?", (app_id,)).fetchone()
    if row is None:
        raise ValueError("no application %s" % app_id)
    return row["state"]


def _move(conn: sqlite3.Connection, app_id: int, new: str) -> None:
    """One checked transition. Call inside "with conn:"."""
    old = _state(conn, app_id)
    if new not in ALLOWED.get(old, ()):
        raise ValueError("illegal transition %s -> %s" % (old, new))
    # Guarding on the old state makes a concurrent change fail instead of being overwritten.
    cur = conn.execute(
        "UPDATE applications SET state = ? WHERE id = ? AND state = ?", (new, app_id, old))
    if cur.rowcount != 1:
        raise ValueError("application %s changed while updating" % app_id)


def _insert_event(conn: sqlite3.Connection, app_id: int, stage: str, source: str, at: str) -> None:
    # A targeted ON CONFLICT: "OR IGNORE" would also swallow a bad stage or source.
    conn.execute(
        "INSERT INTO events (application_id, stage, source, at) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(application_id, stage) DO NOTHING",
        (app_id, stage, source, at))


def _send(conn: sqlite3.Connection, app_id: int) -> None:
    _move(conn, app_id, "sent")
    now = _now()
    conn.execute("UPDATE applications SET sent_at = ? WHERE id = ?", (now, app_id))
    row = conn.execute(
        "SELECT j.site FROM applications a JOIN jobs j ON j.id = a.job_pk WHERE a.id = ?",
        (app_id,)).fetchone()
    _insert_event(conn, app_id, "sent", row["site"] if row else "user", now)


# How a letter's opening is compared with earlier ones.
_RECENT_OPENINGS = 20
_PREVIEW_CHARS = 180
_SAME_WORDS = 6   # this many identical first words is the same opening
_SHARED_RUN = 4   # this many words in a row, inside the preview, is an echo
_CLOSE_RATIO = 0.75  # how alike two first-word lists are before it is an echo

# A name only counts when it is capitalised and the greeting then stops, so
# "Hello world is broken" keeps all of its words.
_GREETING = re.compile(
    r"\s*(?i:hi|hello|hey|good (?:morning|afternoon|evening)|dear|greetings|howdy)\b"
    r"(?:[ \t]+(?:(?i:there|all|team|everyone|folks)\b|(?:Dr|Mr|Mrs|Ms)\.|[A-Z][\w'\u2019-]*|and\b|&)){0,5}"
    r"[ \t]*(?:[,!.:\u2013\u2014-]|\n|$)")


def _opening(text: str, code_word: Optional[str] = None) -> str:
    """The letter from its first real word: no greeting, no code word."""
    rest = _GREETING.sub("", text.lstrip(), count=1) if _GREETING.match(text) else text
    rest = rest.lstrip()
    word = (code_word or "").strip()
    if word:
        found = re.match(re.escape(word) + r"(?!\w)\W*", rest, re.IGNORECASE)
        if found:
            rest = rest[found.end():]
            if _GREETING.match(rest):
                rest = _GREETING.sub("", rest, count=1).lstrip()
    return rest


def _words(text: str) -> List[str]:
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text.replace("\u2019", "'").casefold())


# Per job, the letter that speaks for it: the one sent, else the newest draft. "discarded"
# means that letter was marked dead before it could go out, so no client read it.
_LETTERS = (
    "WITH latest AS (SELECT COALESCE(MAX(CASE WHEN state = 'sent' THEN id END), MAX(id)) AS id "
    " FROM applications WHERE TRIM(COALESCE(text_sent, '')) <> '' GROUP BY job_pk), "
    "letters AS (SELECT a.*, (a.state IN ('drafted', 'failed') AND EXISTS ("
    "  SELECT 1 FROM events e WHERE e.application_id = a.id AND e.stage = 'dead')) AS discarded "
    " FROM applications a JOIN latest l ON l.id = a.id) ")


def _recent_openings(conn: sqlite3.Connection, job_pk: int) -> List[dict]:
    """Other jobs' openings: one letter each from the last 20, then the last 20 picked hooks.

    A job whose letter was discarded counts for nothing here, neither the letter nor the hooks
    picked for it. Older drafts it replaced stay replaced.
    """
    rows = conn.execute(
        _LETTERS + "SELECT id, text_sent, code_word FROM letters "
        "WHERE job_pk IS NOT ? AND NOT discarded ORDER BY id DESC LIMIT ?",
        (job_pk, _RECENT_OPENINGS)).fetchall()
    out = [{"application_id": r["id"], "text": _opening(r["text_sent"], r["code_word"])}
           for r in rows]
    # An edited hook was picked too; what counts is the wording it ended up with.
    hooks = conn.execute(
        _LETTERS + "SELECT h.id, COALESCE(h.final_preview, h.preview) AS text, "
        "(SELECT a.code_word FROM applications a WHERE a.job_pk = h.job_pk "
        " AND a.code_word IS NOT NULL ORDER BY a.id DESC LIMIT 1) AS code_word "
        "FROM hooks h WHERE h.verdict IN ('picked', 'edited') AND h.job_pk IS NOT ? "
        "AND NOT EXISTS (SELECT 1 FROM letters x WHERE x.job_pk = h.job_pk AND x.discarded) "
        "ORDER BY h.id DESC LIMIT ?", (job_pk, _RECENT_OPENINGS)).fetchall()
    out += [{"hook_id": r["id"], "text": _opening(r["text"], r["code_word"])} for r in hooks]
    return out


def check_opening(conn: sqlite3.Connection, job_pk: int, text: str,
                  code_word: Optional[str] = None) -> List[dict]:
    """Refuse an opening that repeats a recent one; return the partial echoes to warn about."""
    mine = _opening(text, code_word)
    first = _words(mine)[:_SAME_WORDS]
    preview = _words(mine[:_PREVIEW_CHARS])
    echoes = []
    for past in _recent_openings(conn, job_pk):
        source = {k: v for k, v in past.items() if k != "text"}
        theirs = _words(past["text"])[:_SAME_WORDS]
        if first and first == theirs:
            name = ("picked hook %s" % past["hook_id"] if "hook_id" in past
                    else "application %s" % past["application_id"])
            raise ValueError(
                "the same first six words as %s: \"%s\". Write a new opening."
                % (name, " ".join(first)))
        other = _words(past["text"][:_PREVIEW_CHARS])
        run = SequenceMatcher(None, preview, other, autojunk=False).find_longest_match(
            0, len(preview), 0, len(other))
        if run.size >= _SHARED_RUN:
            shared = preview[run.a:run.a + run.size]
        else:
            close = SequenceMatcher(None, first, theirs, autojunk=False)
            if not first or close.ratio() < _CLOSE_RATIO:
                continue
            shared = [w for m in close.get_matching_blocks() for w in first[m.a:m.a + m.size]]
        echoes.append(dict(source, shared=" ".join(shared)))
    return echoes


STYLES = ("A", "B")  # "attitude" and "answer-first"
# A job judged like this is not being applied to, so it holds no place in the alternation.
# Withdrawing a proposal is recorded the same way: judge the job again as skip.
_NOT_APPLYING = ("skip", "park", "scam", "use_for_wording")


def expected_style(conn: sqlite3.Connection, job_pk: int) -> Optional[str]:
    """The writing style assigned to this job, or None before `style next` has run for it."""
    row = conn.execute("SELECT style FROM jobs WHERE id = ?", (job_pk,)).fetchone()
    return row["style"] if row else None


def _live_assignments(conn: sqlite3.Connection, site: str) -> dict:
    """How many jobs on this site hold each style. A draft marked dead before it was ever
    sent was thrown away; a sent one that later died still went out, so it still counts.
    A job whose send was made outside the plugin holds none: no letter in its style went out."""
    rows = conn.execute(
        "SELECT j.style, COUNT(*) AS n FROM jobs j WHERE j.site = ? AND j.style IS NOT NULL "
        "AND COALESCE(j.call, '') NOT IN (%s) "
        "AND NOT EXISTS (SELECT 1 FROM applications o WHERE o.job_pk = j.id "
        " AND o.sent_by IS NOT NULL) "
        "AND NOT EXISTS (SELECT 1 FROM applications a JOIN events e ON e.application_id = a.id "
        " WHERE e.stage = 'dead' AND a.state <> 'sent' "
        " AND a.id = (SELECT MAX(b.id) FROM applications b WHERE b.job_pk = j.id)) "
        "GROUP BY j.style" % ",".join("?" * len(_NOT_APPLYING)),
        (site,) + _NOT_APPLYING).fetchall()
    return {r["style"]: r["n"] for r in rows}


def next_style(conn: sqlite3.Connection, site: str, job_pk: int) -> str:
    """This job's style, assigning one the first time: the less used on its site, A on a tie."""
    # IMMEDIATE, so two sessions asking at once cannot both count the same state.
    conn.execute("BEGIN IMMEDIATE")
    try:
        job = conn.execute("SELECT site, style FROM jobs WHERE id = ?", (job_pk,)).fetchone()
        if job is None:
            raise ValueError("no job %s" % job_pk)
        if job["site"] != site:
            raise ValueError("job %s is an %s job, not %s" % (job_pk, job["site"], site))
        style = job["style"]
        if style is None:
            held = _live_assignments(conn, site)
            style = min(STYLES, key=lambda s: held.get(s, 0))
            conn.execute("UPDATE jobs SET style = ? WHERE id = ?", (style, job_pk))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return style


def create_draft(conn: sqlite3.Connection, job_pk: int, subject: Optional[str], text: Optional[str],
                 code_word: Optional[str] = None, style: Optional[str] = None) -> int:
    """A new drafted row. A failed row for the same job goes back to drafted instead."""
    with conn:
        failed = conn.execute(
            "SELECT id FROM applications WHERE job_pk = ? AND state = 'failed' "
            "ORDER BY id DESC LIMIT 1", (job_pk,)).fetchone()
        if failed is not None:
            _move(conn, failed["id"], "drafted")
            conn.execute(
                "UPDATE applications SET subject = ?, text_sent = ?, code_word = ?, style = ?, "
                "checks = 0, approved_at = NULL, sent_at = NULL WHERE id = ?",
                (subject, text, code_word, style, failed["id"]))
            app_id = failed["id"]
        else:
            app_id = conn.execute(
                "INSERT INTO applications (job_pk, state, subject, text_sent, code_word, style) "
                "VALUES (?, 'drafted', ?, ?, ?, ?)",
                (job_pk, subject, text, code_word, style)).lastrowid
        _retire_older_drafts(conn, job_pk, app_id)
        return app_id


def _is_dead(conn: sqlite3.Connection, app_id: int) -> bool:
    return conn.execute("SELECT 1 FROM events WHERE application_id = ? AND stage = 'dead'",
                        (app_id,)).fetchone() is not None


def _retire_older_drafts(conn: sqlite3.Connection, job_pk: int, keep: int) -> None:
    """One live draft per job: every other drafted row for it gets a dead event.

    A drafted row with any event but dead (sent, viewed, replied...) reached the client
    (recorded by hand), so it is not a live draft.
    """
    now = _now()
    for row in conn.execute(
            "SELECT a.id FROM applications a WHERE a.job_pk = ? AND a.state = 'drafted' "
            "AND a.id <> ? AND NOT EXISTS (SELECT 1 FROM events e "
            "WHERE e.application_id = a.id AND e.stage <> 'dead')",
            (job_pk, keep)).fetchall():
        _insert_event(conn, row["id"], "dead", "user", now)


def _refuse_second_sent(conn: sqlite3.Connection, app_id: int) -> None:
    """One sent application per job: a leftover draft is not a second send."""
    other = conn.execute(
        "SELECT a.id, a.sent_by FROM applications a WHERE a.id <> ? AND a.job_pk = "
        "(SELECT job_pk FROM applications WHERE id = ?) AND " + _WENT_OUT
        + " ORDER BY a.id LIMIT 1", (app_id, app_id)).fetchone()
    if other is not None:
        hint = (" If that one is a wrong outside record, take it back first: "
                "ujf outside-undo --app %d" % other["id"]) if other["sent_by"] else ""
        raise ValueError("this job already has a sent application (%d), so a second one is "
                         "not recorded.%s" % (other["id"], hint))


def record_sent(conn: sqlite3.Connection, app_id: int, site_ref: object) -> str:
    """A send already proven by a read-back on the site: drafted or approved to sent.

    This records what happened and stores the site's own id for it. It allows nothing:
    the gate never reads application state. On a row a hook already moved to sent it
    only fills in a missing ref (no state change, no new event); the same ref again is a
    no-op and a different one is refused.
    """
    if not isinstance(site_ref, str) or not site_ref.strip():
        raise ValueError("sent needs the site ref from the read-back (proposal id or thread hash)")
    ref = site_ref.strip()
    with conn:
        old = _state(conn, app_id)
        if old not in ("drafted", "approved", "sent"):
            raise ValueError(
                "sent needs a drafted, approved or sent application; this one is %s" % old)
        if _is_dead(conn, app_id):
            raise ValueError("application %s is dead (retired); it cannot be marked sent" % app_id)
        if old != "sent":
            _refuse_second_sent(conn, app_id)
        if old == "sent":
            have = conn.execute("SELECT site_ref FROM applications WHERE id = ?",
                                (app_id,)).fetchone()["site_ref"]
            if have is not None and have != ref:
                raise ValueError("application %s already holds site ref %s" % (app_id, have))
            cur = conn.execute("UPDATE applications SET site_ref = ? WHERE id = ? "
                               "AND state = 'sent' AND site_ref IS NULL", (ref, app_id))
            if have is None and cur.rowcount != 1:
                raise ValueError("application %s changed while updating" % app_id)
            return "sent"
        if old == "drafted":
            _move(conn, app_id, "approved")
            conn.execute("UPDATE applications SET approved_at = ? WHERE id = ?", (_now(), app_id))
        _send(conn, app_id)
        conn.execute("UPDATE applications SET site_ref = ? WHERE id = ?", (ref, app_id))
    return "sent"


NO_DRAFT = ("No drafted application matches this job, so this item is not linked and its result "
            "will not update the application log.")


def newest_draft(conn: sqlite3.Connection, site: str, job_id: Optional[str]) -> Optional[int]:
    """The newest drafted application for this job on this site, or None."""
    if job_id is None:
        return None
    row = conn.execute(
        "SELECT a.id FROM applications a JOIN jobs j ON j.id = a.job_pk "
        "WHERE j.site = ? AND j.job_id = ? AND a.state = 'drafted' ORDER BY a.id DESC LIMIT 1",
        (site, job_id)).fetchone()
    return row["id"] if row else None


def mark_approved(conn: sqlite3.Connection, app_id: int) -> None:
    with conn:
        _move(conn, app_id, "approved")
        conn.execute("UPDATE applications SET approved_at = ? WHERE id = ?", (_now(), app_id))


def on_send_result(conn: sqlite3.Connection, app_id: int, ok: Optional[bool]) -> str:
    """True: sent. False (error, timeout) or None (OJP PARTIAL_SEND): unknown."""
    with conn:
        if ok is True:
            _send(conn, app_id)
            return "sent"
        _move(conn, app_id, "unknown")
        return "unknown"


def on_readback(conn: sqlite3.Connection, app_id: int, found: bool) -> str:
    """Resolve a stuck row. Only two empty read-backs make it failed."""
    with conn:
        old = _state(conn, app_id)
        if old not in ("approved", "unknown"):
            raise ValueError("read-back on a %s application" % old)
        if found:
            _send(conn, app_id)
            return "sent"
        if old == "approved":
            _move(conn, app_id, "unknown")
        conn.execute(
            "UPDATE applications SET checks = COALESCE(checks, 0) + 1 WHERE id = ?", (app_id,))
        checks = conn.execute(
            "SELECT checks FROM applications WHERE id = ?", (app_id,)).fetchone()["checks"]
        if checks >= _CHECKS_TO_FAIL:
            _move(conn, app_id, "failed")
            return "failed"
        return "unknown"


def paste_sent(conn: sqlite3.Connection, app_id: int) -> str:
    """The user says they sent an OnlineJobs draft by hand (paste mode): drafted to sent.

    This records what happened. It allows nothing, so it is kept out of ALLOWED, and it is
    never used for Upwork, where every send goes through the gate.
    """
    with conn:
        row = conn.execute(
            "SELECT a.state, j.site FROM applications a LEFT JOIN jobs j ON j.id = a.job_pk "
            "WHERE a.id = ?", (app_id,)).fetchone()
        if row is None:
            raise ValueError("no application %s" % app_id)
        if row["site"] != "ojp":
            raise ValueError("paste-sent is only for OnlineJobs applications")
        if row["state"] != "drafted":
            raise ValueError("paste-sent needs a drafted application; this one is %s"
                             % row["state"])
        _refuse_second_sent(conn, app_id)
        now = _now()
        cur = conn.execute(
            "UPDATE applications SET state = 'sent', sent_at = ? "
            "WHERE id = ? AND state = 'drafted'", (now, app_id))
        if cur.rowcount != 1:
            raise ValueError("application %s changed while updating" % app_id)
        _insert_event(conn, app_id, "sent", "user", now)
    return "sent"


# -- sends made outside the plugin ----------------------------------------------
SITES = ("upwork", "ojp")
_COST_UNITS = {"upwork": "connects", "ojp": "ap"}
_NOT_SAID = "not said"  # sent_by when the caller gave none: the column itself marks the row
_FUNNEL_AFTER_SENT = ("viewed", "replied", "interview", "hired")


def _site(site: Any) -> str:
    if site not in SITES:
        raise ValueError("site must be upwork or ojp")
    return site


def _name(name: str, value: Any, numbers: bool = False) -> str:
    """A non-blank string, stripped. A job id may also come as a whole number."""
    if numbers and type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("%s must be a non-blank string" % name)
    return value.strip()


def _bare(site: str, text: str) -> str:
    """An Upwork job id without its URL dressing: "~02<number>" (and the older "~01<number>")
    is the number. Imported history kept the "~" spelling; judge record stores the number."""
    if site != "upwork":
        return text
    bare = text.lstrip("~")
    if text.startswith("~") and re.fullmatch(r"0[12]\d+", bare, re.ASCII):
        bare = bare[2:]
    return bare


def _job_key(site: str, job_id: Any) -> str:
    """The job id in the one form used for matching and for new rows."""
    key = _bare(site, _name("job_id", job_id, numbers=True))
    if not key:
        raise ValueError("job_id must be a non-blank string")
    if site == "ojp" and not re.fullmatch(r"\d+", key, re.ASCII):
        raise ValueError("an OnlineJobs job_id is a number (jobId). The thread hash goes in "
                         "site_ref.")
    return key


def _spellings(site: str, key: str) -> tuple:
    """Every way a stored job id may spell this job."""
    if site != "upwork":
        return (key,)
    return (key, "~" + key, "~01" + key, "~02" + key)


def _job_row(conn: sqlite3.Connection, site: str, key: str) -> Optional[sqlite3.Row]:
    spellings = _spellings(site, key)
    return conn.execute(
        "SELECT * FROM jobs WHERE site = ? AND job_id IN (%s) ORDER BY id LIMIT 1"
        % ",".join("?" * len(spellings)), (site,) + spellings).fetchone()


def _optional_text(name: str, value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("%s must be text" % name)
    return value if value.strip() else None


def _amount(name: str, value: Any) -> Optional[float]:
    if value is None:
        return None
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0):
        raise ValueError("%s must be a number of 0 or more, or null" % name)
    return value


_ZONE = re.compile(r"(\d{2}:\d{2}(?::\d{2})?)(?:\.\d+)?(?:([Zz])|([+-]\d{2}):?(\d{2})?)?$")


def _iso_text(value: str) -> str:
    """A time as datetime.fromisoformat reads it on every Python from 3.9: "Z", "+0800" and
    "+08" become "+00:00" and "+08:00", and fractions of a second are dropped."""
    def fix(found):
        clock, zulu, hours, minutes = found.groups()
        if zulu:
            return clock + "+00:00"
        return clock + ("%s:%s" % (hours, minutes or "00") if hours else "")
    return _ZONE.sub(fix, value.strip(), count=1)


def _utc_time(value: Any) -> str:
    """An ISO time as the stored UTC form. A time with no zone is read as UTC."""
    problem = "sent_at must be an ISO time such as 2026-12-05T08:30:00Z"
    if not isinstance(value, str) or not value.strip():
        raise ValueError(problem)
    try:
        moment = datetime.fromisoformat(_iso_text(value))
    except ValueError:
        raise ValueError(problem) from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _link_names_job(site: str, link: str, key: str) -> bool:
    """True when the address carries this job id as a whole id, not as part of a longer one."""
    lead = r"(?<![0-9A-Za-z])(?:~0[12]|~)?" if site == "upwork" else r"(?<![0-9])"
    return re.search(lead + re.escape(key) + r"(?![0-9A-Za-z])", link) is not None


def _recorded_send(conn: sqlite3.Connection, site: str, key: str,
                   site_ref: str) -> Optional[sqlite3.Row]:
    """The application that already stands for this send, with by_ref saying how it matched:
    it holds this site ref, or it is a send for this job on this site."""
    row = conn.execute(
        "SELECT a.id, a.job_pk, a.state, a.site_ref, 1 AS by_ref FROM applications a "
        "JOIN jobs j ON j.id = a.job_pk WHERE j.site = ? AND a.site_ref = ? "
        "ORDER BY a.id LIMIT 1", (site, site_ref)).fetchone()
    if row is not None:
        return row
    spellings = _spellings(site, key)
    return conn.execute(
        "SELECT a.id, a.job_pk, a.state, a.site_ref, 0 AS by_ref FROM applications a "
        "JOIN jobs j ON j.id = a.job_pk WHERE j.site = ? AND j.job_id IN (%s) AND %s "
        "ORDER BY a.id LIMIT 1" % (",".join("?" * len(spellings)), _WENT_OUT),
        (site,) + spellings).fetchone()


def _refuse_swapped(conn: sqlite3.Connection, site: str, key: str, site_ref: str) -> None:
    """A job id that is on file as a site ref, or a site ref that is on file as a job id,
    means the two were passed the wrong way round."""
    as_ref = conn.execute(
        "SELECT 1 FROM applications a JOIN jobs j ON j.id = a.job_pk "
        "WHERE j.site = ? AND a.site_ref = ?", (site, key)).fetchone()
    as_job = _job_row(conn, site, _bare(site, site_ref)) if _bare(site, site_ref) else None
    if as_ref is not None or as_job is not None:
        raise ValueError(
            "job_id and site_ref look swapped: %s is on file as a %s. job_id is the job's "
            "own id and site_ref is the proposal id or thread hash."
            % ((key, "site ref") if as_ref is not None else (site_ref, "job id")))


def sent_check(conn: sqlite3.Connection, site: str, seen: Any) -> dict:
    """Compare the site's own list of sent proposals with the tracker. Writes nothing.

    seen: [{"job_id", "site_ref"}], as read off the site. An entry is tracked when a sent
    application exists for that job on this site, or one already holds that site ref.
    Upwork job ids match in any spelling; an untracked one comes back as the plain number.
    """
    _site(site)
    if not isinstance(seen, list):
        raise ValueError("seen must be a list of {job_id, site_ref} objects")
    untracked, tracked = [], 0
    for entry in seen:
        if not isinstance(entry, dict):
            raise ValueError("seen must be a list of {job_id, site_ref} objects")
        key = _job_key(site, entry.get("job_id"))
        site_ref = _name("site_ref", entry.get("site_ref"))
        if _recorded_send(conn, site, key, site_ref) is not None:
            tracked += 1
            continue
        _refuse_swapped(conn, site, key, site_ref)
        untracked.append({"job_id": key, "site_ref": site_ref})
    return {"tracked": tracked, "untracked": untracked}


def record_outside_sent(conn: sqlite3.Connection, site: str, job_id: Any, site_ref: Any,
                        label: Any, link: Any = None, sent_at: Any = None, bid: Any = None,
                        cost: Any = None, cost_unit: Any = None, text: Any = None,
                        sent_by: Any = None) -> dict:
    """Record a send the user made outside the plugin, by hand on the site or with another tool.

    It records what already happened and allows nothing: no state moves, no waiting item is
    read or changed, and no other application is touched. The new row starts as sent, with
    no style (none was assigned) and a sent event, so it counts in the funnel and stays out
    of the style comparison. A missing job row is made with no call, like imported history:
    the plugin never judged it, and all six calls would claim it had. A job row that is
    already there is not changed; a bid or cost that differs from it goes in the note.

    The same site ref again is a no-op. A job that already has a sent application gets no
    second one. A job whose own send is unconfirmed, or failed its read-back and was not
    thrown away, is refused: that send is most likely the one the site is showing.

    Upwork needs the job's own link, and on either site a link must carry the job id, so a
    proposal id or thread hash passed as the job id is refused.
    """
    _site(site)
    key = _job_key(site, job_id)
    site_ref = _name("site_ref", site_ref)
    label = _name("label", label)
    link = (_optional_text("link", link) or "").strip() or None
    text = _optional_text("text", text)
    sent_by = (_optional_text("sent_by", sent_by) or "").strip() or None
    bid, cost = _amount("bid", bid), _amount("cost", cost)
    if cost_unit is not None and cost_unit != _COST_UNITS[site]:
        raise ValueError("cost_unit for %s is %s" % (site, _COST_UNITS[site]))
    cost_unit = _COST_UNITS[site] if cost is not None else None  # no unit without a cost
    if site == "upwork" and link is None:
        raise ValueError("an Upwork record needs link, the job's own address "
                         "(marketplaceJobPosting.url). It is checked against job_id.")
    if link is not None and not _link_names_job(site, link, key):
        raise ValueError("the link does not hold job id %s. Check that job_id and site_ref "
                         "are not swapped." % key)
    when = _now() if sent_at is None else _utc_time(sent_at)
    note = "Sent outside the plugin (%s)." % sent_by if sent_by else "Sent outside the plugin."
    if sent_at is None:
        note += " No sent time was given, so the sent time is the time it was recorded."

    # IMMEDIATE, so two sessions recording the same send cannot both find nothing.
    conn.execute("BEGIN IMMEDIATE")
    try:
        out = _outside_sent(conn, site, key, site_ref, label, link, when, bid, cost,
                            cost_unit, text, sent_by or _NOT_SAID, note)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return out


def _outside_sent(conn, site, key, site_ref, label, link, when, bid, cost, cost_unit,
                  text, sent_by, note) -> dict:
    have = _recorded_send(conn, site, key, site_ref)
    if have is not None:
        out = {"application_id": have["id"], "job_pk": have["job_pk"], "state": have["state"],
               "created": False}
        if not have["by_ref"]:
            out["note"] = ("This job already has a sent application (%d), so nothing was "
                           "added." % have["id"])
            if have["site_ref"] is None:
                out["note"] += (" It holds no site ref yet. To store this one: "
                                "ujf sent --app %d --site-ref %s" % (have["id"], site_ref))
        return out
    _refuse_swapped(conn, site, key, site_ref)
    job = _job_row(conn, site, key)
    draft, made_job = None, 0
    if job is None:
        made_job = 1
        job_pk = conn.execute(
            "INSERT INTO jobs (site, job_id, link, label, bid, cost, cost_unit) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (site, key, link, label, bid, cost, cost_unit)).lastrowid
    else:
        job_pk = job["id"]
        waiting = conn.execute(
            "SELECT id FROM applications WHERE job_pk = ? AND state IN ('approved', 'unknown') "
            "ORDER BY id LIMIT 1", (job_pk,)).fetchone()
        if waiting is not None:
            raise ValueError(
                "application %d for this job is unconfirmed, and it is most likely this send. "
                "Finish its read-back first: ujf readback --app %d --found true"
                % (waiting["id"], waiting["id"]))
        # Two empty read-backs made it failed, but lists can lag: a send now on the site is
        # most likely that one. Its own path keeps its style; an outside row would lose it.
        failed = conn.execute(
            "SELECT a.id FROM applications a WHERE a.job_pk = ? AND a.state = 'failed' "
            "AND NOT EXISTS (SELECT 1 FROM events e WHERE e.application_id = a.id "
            " AND e.stage = 'dead') ORDER BY a.id DESC LIMIT 1", (job_pk,)).fetchone()
        if failed is not None:
            raise ValueError(
                "application %d for this job failed its read-back, and the site now shows a "
                "send. If that is the plugin's letter, save it again with ujf draft (the "
                "failed row comes back as drafted), then run: ujf sent --app %d --site-ref %s "
                "so its style counts. If the user sent a different letter by hand, mark the "
                "failed one dead first: ujf event --app %d --stage dead --source user"
                % (failed["id"], failed["id"], site_ref, failed["id"]))
        # A job row that is already there is not changed, so taking this record back
        # leaves no trace. What differs from it is kept in the note instead.
        if bid is not None and job["bid"] != bid:
            note += " Bid as sent: %g." % bid
        if cost is not None and job["cost"] != cost:
            note += " Cost as sent: %g %s." % (cost, cost_unit)
        draft = conn.execute(
            "SELECT a.id FROM applications a WHERE a.job_pk = ? AND a.state = 'drafted' "
            "AND NOT EXISTS (SELECT 1 FROM events e WHERE e.application_id = a.id) "
            "ORDER BY a.id DESC LIMIT 1", (job_pk,)).fetchone()
    app_id = conn.execute(
        "INSERT INTO applications (job_pk, state, text_sent, notes, sent_at, site_ref, sent_by, "
        "made_job) VALUES (?, 'sent', ?, ?, ?, ?, ?, ?)",
        (job_pk, text, note, when, site_ref, sent_by, made_job)).lastrowid
    _insert_event(conn, app_id, "sent", site, when)
    out = {"application_id": app_id, "job_pk": job_pk, "state": "sent", "created": True}
    if draft is not None:
        out["draft"] = draft["id"]
    return out


def undo_outside_sent(conn: sqlite3.Connection, app_id: int) -> dict:
    """Take back a wrong outside record. Only a row that outside-sent made can be removed.

    The row and its sent event go. The job row goes too only when that same record made it
    and nothing else has used it since: no other application, no picked or rejected opening,
    no call, no style, no reading. A record with a later stage, money or a contract on it
    reached a client, so it is kept. So is one the user edited on the page.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
        if row is None:
            raise ValueError("no application %s" % app_id)
        if row["sent_by"] is None:
            raise ValueError("application %s was not recorded with outside-sent, so it is not "
                             "removed here" % app_id)
        later = [r["stage"] for r in conn.execute(
            "SELECT stage FROM events WHERE application_id = ? ORDER BY id", (app_id,))
            if r["stage"] in _FUNNEL_AFTER_SENT]
        if later or row["earned"] is not None or row["contract_id"] is not None:
            raise ValueError("application %s has later history (%s), so it is a real send and "
                             "is kept" % (app_id, ", ".join(later) or "money or a contract"))
        # The page logs each edit by row id. Removing the row would leave those lines
        # behind, and a later application could be given the same id.
        edited = [r["field"] for r in conn.execute(
            "SELECT DISTINCT field FROM edits WHERE tbl = 'applications' AND row_id = ? "
            "ORDER BY field", (app_id,))]
        if edited:
            raise ValueError(
                "application %s was edited on the page (%s), so it is kept. To clear a wrong "
                "record by hand, mark it dead: ujf event --app %s --stage dead --source user, "
                "and say in its note that it was recorded by mistake."
                % (app_id, ", ".join(edited), app_id))
        linked = (conn.execute("SELECT 1 FROM hooks WHERE application_id = ?",
                               (app_id,)).fetchone()
                  or conn.execute("SELECT 1 FROM actions WHERE application_id = ?",
                                  (app_id,)).fetchone())
        if linked is not None:
            raise ValueError("application %s is linked to an opening or a numbered item, so it "
                             "is kept" % app_id)
        conn.execute("DELETE FROM events WHERE application_id = ?", (app_id,))
        conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))
        job_removed = False
        if row["made_job"]:
            job_removed = conn.execute(
                "DELETE FROM jobs WHERE id = ? AND call IS NULL AND judged_at IS NULL "
                "AND style IS NULL AND reading IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM applications a WHERE a.job_pk = jobs.id) "
                "AND NOT EXISTS (SELECT 1 FROM hooks h WHERE h.job_pk = jobs.id)",
                (row["job_pk"],)).rowcount == 1
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return {"removed": app_id, "job_removed": job_removed}


def stuck(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM applications WHERE state IN ('approved', 'unknown') ORDER BY id").fetchall()


def add_event(conn: sqlite3.Connection, app_id: int, stage: str, source: str,
              at: Optional[str] = None) -> None:
    """Record a stage once; a repeat of the same stage is ignored."""
    with conn:
        _insert_event(conn, app_id, stage, source, at or _now())


_VERDICTS = ("picked", "rejected", "edited")
_HOOKS_SHOWN = 12


def add_hook(conn: sqlite3.Connection, job_pk: int, gist: str, preview: str, stands_on: str,
             verdict: str, reason: str, style: str, final_preview: Optional[str] = None,
             application_id: Optional[int] = None) -> int:
    """Keep one judgement the user made about an opening. The reason is stored untouched."""
    for name, value in (("gist", gist), ("preview", preview), ("stands_on", stands_on)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("%s must be a non-blank string" % name)
    if verdict not in _VERDICTS:
        raise ValueError("verdict must be one of: %s" % ", ".join(_VERDICTS))
    if style not in STYLES:
        raise ValueError("style must be \"A\" or \"B\"")
    if not isinstance(reason, str):
        raise ValueError("reason must be a string; it may be empty")
    if final_preview is not None and not isinstance(final_preview, str):
        raise ValueError("final_preview must be a string")
    if verdict == "edited" and not (final_preview or "").strip():
        raise ValueError("an edited hook needs final_preview, the wording it ended up with")
    with conn:
        job = conn.execute("SELECT site FROM jobs WHERE id = ?", (job_pk,)).fetchone()
        if job is None:
            raise ValueError("no job %s" % job_pk)
        if application_id is not None and conn.execute(
                "SELECT 1 FROM applications WHERE id = ? AND job_pk = ?",
                (application_id, job_pk)).fetchone() is None:
            raise ValueError("application %s is not one of job %s's" % (application_id, job_pk))
        return conn.execute(
            "INSERT INTO hooks (job_pk, site, gist, preview, stands_on, verdict, reason, "
            "final_preview, application_id, style, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (job_pk, job["site"], gist, preview, stands_on, verdict, reason, final_preview,
             application_id, style, _now())).lastrowid


def _stages(conn: sqlite3.Connection, hook: dict) -> List[str]:
    """What happened to the application a picked hook went out in. A rejected one never did."""
    if hook["verdict"] == "rejected":
        return []
    app_id = hook["application_id"]
    if app_id is None:
        # Picked before the draft existed: take the job's newest application that was sent.
        # A send made outside the plugin did not carry this opening, so it is not that one.
        row = conn.execute(
            "SELECT MAX(a.id) FROM applications a JOIN events e ON e.application_id = a.id "
            "WHERE a.job_pk = ? AND e.stage = 'sent' AND a.sent_by IS NULL",
            (hook["job_pk"],)).fetchone()
        app_id = row[0]
    return [r["stage"] for r in conn.execute(
        "SELECT stage FROM events WHERE application_id = ? ORDER BY id", (app_id,))]


def latest_hooks(conn: sqlite3.Connection) -> List[dict]:
    """The latest 12 judgements of every verdict, newest first, each with its events."""
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM hooks ORDER BY id DESC LIMIT ?", (_HOOKS_SHOWN,))]
    return [dict(row, events=_stages(conn, row)) for row in rows]
