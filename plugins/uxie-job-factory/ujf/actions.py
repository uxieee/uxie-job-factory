"""The approval log for outward actions (spec 6.4b).

Only approve_numbers() moves a row to approved, and only the UserPromptSubmit hook calls it.
There is deliberately no CLI subcommand for it.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import List, Optional

WINDOW = timedelta(minutes=15)
_IGNORED_KEYS = ("confirm", "preview_id")
# find_approved: match any action. The preview id or content hash then does the matching.
ANY = object()


def _utc(now: Optional[datetime]) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _fmt(t: datetime) -> str:
    # Fixed width, so stored times compare correctly as text.
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def content_hash(tool: str, tool_input: dict) -> str:
    """SHA-256 of canonical {tool, input}, without the confirm and preview_id keys."""
    base = tool.rsplit("__", 1)[-1]
    content = {k: v for k, v in tool_input.items() if k not in _IGNORED_KEYS}
    canonical = json.dumps({"tool": base, "input": content}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def awaiting(conn: sqlite3.Connection, now: Optional[datetime] = None) -> List[sqlite3.Row]:
    """Live awaiting rows in id order. Older ones are flipped to expired."""
    cutoff = _fmt(_utc(now) - WINDOW)
    with conn:
        conn.execute(
            "UPDATE actions SET status = 'expired' WHERE status = 'awaiting' AND created_at < ?",
            (cutoff,))
    return conn.execute("SELECT * FROM actions WHERE status = 'awaiting' ORDER BY id").fetchall()


def add_awaiting(conn: sqlite3.Connection, tool: str, action: Optional[str], label: str, *,
                 preview_id: Optional[str] = None, content_hash: Optional[str] = None,
                 application_id: Optional[int] = None, now: Optional[datetime] = None) -> int:
    """Add a row waiting for the user's yes. Returns its item number: the row's permanent id."""
    t = _utc(now)
    with conn:
        new_id = conn.execute(
            "INSERT INTO actions (tool, action, preview_id, content_hash, label, application_id, "
            "status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'awaiting', ?)",
            (tool, action, preview_id, content_hash, label, application_id, _fmt(t))).lastrowid
    return new_id


def find_awaiting(conn: sqlite3.Connection, tool: str, content_hash: str,
                  now: Optional[datetime] = None) -> Optional[sqlite3.Row]:
    """The oldest live awaiting row for this tool and content, if there is one."""
    return next((r for r in awaiting(conn, now)
                 if r["tool"] == tool and r["content_hash"] == content_hash), None)


def link(conn: sqlite3.Connection, action_id: int, application_id: int) -> None:
    """Point a row that is still waiting at another application."""
    with conn:
        conn.execute("UPDATE actions SET application_id = ? "
                     "WHERE id = ? AND status = 'awaiting'", (application_id, action_id))


def approve_numbers(conn: sqlite3.Connection, numbers: List[int],
                    now: Optional[datetime] = None) -> List[sqlite3.Row]:
    """Approve the named item numbers (row ids) that are live awaiting rows.

    A stale or unknown number approves nothing: numbers never shift to another item.
    """
    t = _utc(now)
    live = {r["id"] for r in awaiting(conn, t)}
    ids = [n for n in sorted(set(numbers)) if n in live]
    done = []
    with conn:
        for action_id in ids:
            cur = conn.execute(
                "UPDATE actions SET status = 'approved', approved_at = ? "
                "WHERE id = ? AND status = 'awaiting'", (_fmt(t), action_id))
            if cur.rowcount == 1:
                done.append(action_id)
    return [conn.execute("SELECT * FROM actions WHERE id = ?", (i,)).fetchone() for i in done]


def find_approved(conn: sqlite3.Connection, tool: str, action: object, *,
                  preview_id: Optional[str] = None, content_hash: Optional[str] = None,
                  now: Optional[datetime] = None) -> Optional[sqlite3.Row]:
    """The oldest approved, unused, still fresh row for this tool, action and id or hash.

    Without a preview_id or content_hash nothing matches, except acknowledge_policy, which has
    neither and is matched by tool and action.
    """
    if preview_id is None and content_hash is None and action != "acknowledge_policy":
        return None
    sql = ("SELECT * FROM actions WHERE status = 'approved' AND used_at IS NULL "
           "AND approved_at >= ? AND tool = ?")
    args = [_fmt(_utc(now) - WINDOW), tool]
    if action is not ANY:
        sql += " AND action IS ?"
        args.append(action)
    if preview_id is not None:
        sql += " AND preview_id = ?"
        args.append(preview_id)
    if content_hash is not None:
        sql += " AND content_hash = ?"
        args.append(content_hash)
    return conn.execute(sql + " ORDER BY id LIMIT 1", args).fetchone()


def unspent(conn: sqlite3.Connection, tool: str, *, preview_id: Optional[str] = None,
            content_hash: Optional[str] = None) -> List[sqlite3.Row]:
    """Every approved, unused row for this tool and id or hash, however old.

    For recording a result: the permission prompt may be answered long after the 15 minutes.
    The gate must keep using find_approved.
    """
    if preview_id is None and content_hash is None:
        return []
    column, value = (("preview_id", preview_id) if preview_id is not None
                     else ("content_hash", content_hash))
    return conn.execute(
        "SELECT * FROM actions WHERE status = 'approved' AND used_at IS NULL AND tool = ? "
        "AND %s = ? ORDER BY id" % column, (tool, value)).fetchall()


def mark_used(conn: sqlite3.Connection, action_id: int) -> None:
    """Spend an approval. Raises ValueError if it is not an unused approved row."""
    with conn:
        cur = conn.execute(
            "UPDATE actions SET status = 'used', used_at = ? "
            "WHERE id = ? AND status = 'approved' AND used_at IS NULL",
            (_fmt(_utc(None)), action_id))
    if cur.rowcount != 1:
        raise ValueError("action %s is not an unused approval" % action_id)


def record_result(conn: sqlite3.Connection, action_id: int, ok: bool, text: str) -> None:
    with conn:
        cur = conn.execute(
            "UPDATE actions SET result_ok = ?, result_text = ? WHERE id = ?",
            (1 if ok else 0, text, action_id))
    if cur.rowcount != 1:
        raise ValueError("no action %s" % action_id)
