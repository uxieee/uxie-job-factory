"""The CSV export (spec 6.5c). Raw Upwork values are left out: they must age out (spec 8)."""
from __future__ import annotations

import csv
import os
import sqlite3
from pathlib import Path

from ujf import paths

_COLUMNS = (
    ("site", "j.site"), ("job_id", "j.job_id"), ("link", "j.link"), ("label", "j.label"),
    ("call", "j.call"), ("reasons", "j.reasons"), ("score", "j.score"), ("bid", "j.bid"),
    ("cost", "j.cost"), ("cost_unit", "j.cost_unit"), ("judged_at", "j.judged_at"),
    ("application_id", "a.id"), ("state", "a.state"), ("subject", "a.subject"),
    ("text_sent", "a.text_sent"), ("notes", "a.notes"), ("follow_up", "a.follow_up"),
    ("earned", "a.earned"), ("sent_at", "a.sent_at"),
)
_FORMULA_STARTS = ("=", "+", "-", "@")


def _cell(value: object) -> object:
    """Text a spreadsheet would run as a formula gets a leading quote. Numbers stay numbers."""
    if value is None:
        return ""
    if isinstance(value, str) and (value[:1] in ("\t", "\r", "\n")
                                   or value.lstrip().startswith(_FORMULA_STARTS)):
        return "'" + value
    return value


def _is_database(out: Path) -> bool:
    database = str(paths.db_location())
    for suffix in ("", "-wal", "-shm", "-journal"):
        protected = database + suffix
        if os.path.realpath(str(out)).casefold() == os.path.realpath(protected).casefold():
            return True
        try:
            if os.path.samefile(str(out), protected):
                return True
        except OSError:
            pass
    return False


def write_csv(conn: sqlite3.Connection, out: Path) -> int:
    """One row per job and application (a job with none gets one row). Returns the row count."""
    out = Path(out).expanduser()
    if _is_database(out):
        raise ValueError("the export cannot be written over the database")
    rows = conn.execute(
        "SELECT %s FROM jobs j LEFT JOIN applications a ON a.job_pk = j.id ORDER BY j.id, a.id"
        % ", ".join(sql for _, sql in _COLUMNS)).fetchall()
    with open(out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([name for name, _ in _COLUMNS])
        writer.writerows([_cell(value) for value in row] for row in rows)
    return len(rows)
