"""The 30-day cleanup of raw Upwork values (spec 8, Upwork terms 8.6) and quoted post text.

Our own labels, calls, reasons, text, notes and counts are never touched.
"""
from __future__ import annotations

import json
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


def _without_quote(stored: str) -> Optional[str]:
    """The reading with its quoted entry removed. One that cannot be read is dropped whole."""
    try:
        value = json.loads(stored)
    except ValueError:
        return None
    return json.dumps(dict(value, entry=None)) if isinstance(value, dict) else None


def _old_quotes(conn: sqlite3.Connection, cutoff: datetime) -> list:
    """(new reading, job id) for each old reading that still has something to remove."""
    out = []
    for pk, saved, stored in conn.execute(
            "SELECT id, reading_saved_at, reading FROM jobs WHERE reading IS NOT NULL"):
        if _expired(saved, cutoff):
            kept = _without_quote(stored)
            if kept != stored:
                out.append((kept, pk))
    return out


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
        readings = _old_quotes(conn, cutoff)
        conn.executemany("UPDATE jobs SET reading = ? WHERE id = ?", readings)
        conn.executemany("DELETE FROM snapshots WHERE id = ?", [(i,) for i in snapshots])
        conn.executemany(
            "UPDATE jobs SET upwork_title = NULL, upwork_posted_at = NULL WHERE id = ?",
            [(i,) for i in jobs])
        conn.executemany("UPDATE keywords SET excerpt = NULL WHERE id = ?", [(i,) for i in keywords])
    return {"snapshots": len(snapshots), "jobs": len(jobs), "keywords": len(keywords),
            "readings": len(readings)}
