from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from ujf import paths

SCHEMA_VERSION = 7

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


# Version 2: the reading of a post (JSON). Its quote ages out like the keyword excerpts.
_DDL_V2 = """
ALTER TABLE jobs ADD COLUMN reading TEXT;
ALTER TABLE jobs ADD COLUMN reading_saved_at TEXT;
"""

# Version 3: the word a post asked applicants to open with, so opening checks can skip it.
_DDL_V3 = """
ALTER TABLE applications ADD COLUMN code_word TEXT;
"""

# Version 4: which openings the user picked, rejected or edited, and why in their words.
_DDL_V4 = """
CREATE TABLE hooks (
    id INTEGER PRIMARY KEY,
    job_pk INTEGER REFERENCES jobs(id),
    site TEXT, gist TEXT, preview TEXT, stands_on TEXT,
    verdict TEXT CHECK (verdict IN ('picked','rejected','edited')),
    reason TEXT, final_preview TEXT,
    application_id INTEGER REFERENCES applications(id),
    style TEXT CHECK (style IN ('A','B')),
    at TEXT
);
"""

# Version 5: the writing style a job was assigned, and the one its letter was written in.
_DDL_V5 = """
ALTER TABLE jobs ADD COLUMN style TEXT CHECK (style IN ('A','B'));
ALTER TABLE applications ADD COLUMN style TEXT CHECK (style IN ('A','B'));
"""

# Version 6: the site's own id for a proven send (Upwork proposal id or OJP thread hash).
_DDL_V6 = """
ALTER TABLE applications ADD COLUMN site_ref TEXT;
"""

# Version 7: who sent an application that went out outside the plugin ("by hand", "another
# tool"). NULL on every send the plugin made itself. made_job is 1 when recording that send
# also made the job row, so taking the record back can take the job row with it.
_DDL_V7 = """
ALTER TABLE applications ADD COLUMN sent_by TEXT;
ALTER TABLE applications ADD COLUMN made_job INTEGER;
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
        if version < 2:
            for stmt in _DDL_V2.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            conn.execute("PRAGMA user_version = 2")
        if version < 3:
            for stmt in _DDL_V3.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            conn.execute("PRAGMA user_version = 3")
        if version < 4:
            for stmt in _DDL_V4.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            conn.execute("PRAGMA user_version = 4")
        if version < 5:
            for stmt in _DDL_V5.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            conn.execute("PRAGMA user_version = 5")
        if version < 6:
            for stmt in _DDL_V6.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            conn.execute("PRAGMA user_version = 6")
        if version < 7:
            for stmt in _DDL_V7.split(";"):
                if stmt.strip():
                    conn.execute(stmt)
            conn.execute("PRAGMA user_version = 7")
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
    try:
        migrate(conn)
    except BaseException:
        conn.close()  # a failed upgrade must not leave the file held open
        raise
    return conn
