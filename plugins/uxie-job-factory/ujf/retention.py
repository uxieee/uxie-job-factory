"""The 30-day cleanup of raw Upwork values (spec 8, Upwork terms 8.6).

Our own labels, calls, reasons, text, notes and counts are never touched.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

_KEEP = timedelta(days=30)


def _expired(value: Optional[str], cutoff: datetime) -> bool:
    """Older than the cutoff. An unreadable or missing date counts as old."""
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return True
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t < cutoff


def _old_ids(conn: sqlite3.Connection, sql: str, cutoff: datetime) -> List[int]:
    return [row[0] for row in conn.execute(sql) if _expired(row[1], cutoff)]


def prune(conn: sqlite3.Connection, now: Optional[datetime] = None) -> Dict[str, int]:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - _KEEP
    with conn:
        # No exception for the latest one: no snapshot outlives 30 days.
        snapshots = _old_ids(conn, "SELECT id, taken_at FROM snapshots", cutoff)
        jobs = _old_ids(
            conn, "SELECT id, raw_saved_at FROM jobs "
            "WHERE upwork_title IS NOT NULL OR upwork_posted_at IS NOT NULL", cutoff)
        keywords = _old_ids(
            conn, "SELECT id, excerpt_saved_at FROM keywords WHERE excerpt IS NOT NULL", cutoff)
        conn.executemany("DELETE FROM snapshots WHERE id = ?", [(i,) for i in snapshots])
        conn.executemany(
            "UPDATE jobs SET upwork_title = NULL, upwork_posted_at = NULL WHERE id = ?",
            [(i,) for i in jobs])
        conn.executemany("UPDATE keywords SET excerpt = NULL WHERE id = ?", [(i,) for i in keywords])
    return {"snapshots": len(snapshots), "jobs": len(jobs), "keywords": len(keywords)}
