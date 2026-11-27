from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from ujf import paths

SCHEMA_VERSION = 1

_DDL_V1 = """
CREATE TABLE settings (
    key TEXT PRIMARY KEY, value TEXT, changed_at TEXT
);
CREATE TABLE settings_history (
    id INTEGER PRIMARY KEY, key TEXT, old TEXT, new TEXT, changed_at TEXT
);
CREATE TABLE worksheet (
    key TEXT PRIMARY KEY, value TEXT, updated_at TEXT
);
CREATE TABLE proof (
    id INTEGER PRIMARY KEY, text TEXT, start_date TEXT, end_date TEXT, link TEXT, evidence_id TEXT
);
CREATE TABLE question_bank (
    id INTEGER PRIMARY KEY, question TEXT, answer TEXT, approved_at TEXT
);
CREATE TABLE keywords (
    id INTEGER PRIMARY KEY, phrase TEXT, count INTEGER, source TEXT, note TEXT,
    excerpt TEXT, excerpt_saved_at TEXT
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY,
    site TEXT CHECK (site IN ('upwork','ojp')),
    job_id TEXT,
    link TEXT,
    label TEXT,
    call TEXT CHECK (call IN ('submit_now','wait','park','skip','use_for_wording','scam')),
    reasons TEXT,
    score INTEGER,
    score_inputs_known INTEGER,
    bid REAL,
    cost INTEGER,
    cost_unit TEXT CHECK (cost_unit IN ('connects','ap')),
    minutes_after_post INTEGER,
    saved_state TEXT,
    upwork_title TEXT,
    upwork_posted_at TEXT,
    raw_saved_at TEXT,
    judged_at TEXT,
    UNIQUE (site, job_id)
);
CREATE TABLE applications (
    id INTEGER PRIMARY KEY,
    job_pk INTEGER REFERENCES jobs(id),
    state TEXT CHECK (state IN ('drafted','approved','sent','unknown','failed')),
    subject TEXT,
    text_sent TEXT,
    notes TEXT,
    follow_up TEXT,
    earned REAL,
    contract_id TEXT,
    approved_at TEXT,
    sent_at TEXT,
    checks INTEGER DEFAULT 0
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    application_id INTEGER REFERENCES applications(id),
    stage TEXT CHECK (stage IN ('sent','viewed','replied','interview','hired','dead')),
    source TEXT CHECK (source IN ('upwork','ojp','user')),
    at TEXT,
    UNIQUE (application_id, stage)
);
CREATE TABLE actions (
    -- The id is the item number the user types (D1), so it is never reused.
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool TEXT, action TEXT, preview_id TEXT, content_hash TEXT, label TEXT,
    application_id INTEGER,
    status TEXT CHECK (status IN ('awaiting','approved','used','expired')),
    created_at TEXT, approved_at TEXT, used_at TEXT,
    result_ok INTEGER, result_text TEXT
);
CREATE TABLE snapshots (
    id INTEGER PRIMARY KEY, taken_at TEXT, payload TEXT
);
CREATE TABLE profile_changes (
    id INTEGER PRIMARY KEY, site TEXT, field TEXT, at TEXT
);
CREATE TABLE edits (
    id INTEGER PRIMARY KEY, tbl TEXT, row_id INTEGER, field TEXT, old TEXT, new TEXT, at TEXT
);
CREATE TABLE rate_calls (
    id INTEGER PRIMARY KEY, grp TEXT, at TEXT
);
"""


def migrate(conn: sqlite3.Connection) -> None:
    """Bring the schema to SCHEMA_VERSION using PRAGMA user_version."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION:
        return
    # BEGIN IMMEDIATE so two first-time connects do not both create tables.
    conn.execute("BEGIN IMMEDIATE")
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            for stmt in _DDL_V1.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            conn.execute("PRAGMA user_version = 1")
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    """Open the database: WAL, 5000 ms busy timeout, Row rows, foreign keys on, migrated."""
    p = Path(path) if path is not None else paths.db_path()
    # Default (legacy) transaction handling, so "with conn:" commits or rolls back a batch.
    # check_same_thread=False so the local server's handler threads may use a connection.
    conn = sqlite3.connect(str(p), timeout=5.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn)
    return conn
