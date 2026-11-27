from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import List, Optional

ALLOWED = {
    "drafted": {"approved"},
    "approved": {"sent", "unknown"},
    "unknown": {"sent", "unknown", "failed"},
    "failed": {"drafted"},
}

# Empty read-backs needed before an application counts as not sent (lists can lag).
_CHECKS_TO_FAIL = 2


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


def create_draft(conn: sqlite3.Connection, job_pk: int, subject: Optional[str], text: Optional[str]) -> int:
    """A new drafted row. A failed row for the same job goes back to drafted instead."""
    with conn:
        failed = conn.execute(
            "SELECT id FROM applications WHERE job_pk = ? AND state = 'failed' "
            "ORDER BY id DESC LIMIT 1", (job_pk,)).fetchone()
        if failed is not None:
            _move(conn, failed["id"], "drafted")
            conn.execute(
                "UPDATE applications SET subject = ?, text_sent = ?, checks = 0, "
                "approved_at = NULL, sent_at = NULL WHERE id = ?",
                (subject, text, failed["id"]))
            return failed["id"]
        return conn.execute(
            "INSERT INTO applications (job_pk, state, subject, text_sent) VALUES (?, 'drafted', ?, ?)",
            (job_pk, subject, text)).lastrowid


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
        now = _now()
        cur = conn.execute(
            "UPDATE applications SET state = 'sent', sent_at = ? "
            "WHERE id = ? AND state = 'drafted'", (now, app_id))
        if cur.rowcount != 1:
            raise ValueError("application %s changed while updating" % app_id)
        _insert_event(conn, app_id, "sent", "user", now)
    return "sent"


def stuck(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM applications WHERE state IN ('approved', 'unknown') ORDER BY id").fetchall()


def add_event(conn: sqlite3.Connection, app_id: int, stage: str, source: str,
              at: Optional[str] = None) -> None:
    """Record a stage once; a repeat of the same stage is ignored."""
    with conn:
        _insert_event(conn, app_id, stage, source, at or _now())
