from __future__ import annotations

import copy
import json
import re
import sqlite3
from datetime import date, datetime, timezone
from typing import Any

# Helper-score weights are ours, not Molongski's (see Task 9). Unknown features are
# dropped and the rest renormalized by facts.py.
_WEIGHTS = {
    "hire_rate": 15, "spend_per_hire": 15, "avg_rate_paid": 10, "freshness": 20,
    "competition": 15, "connects_cost": 10, "rate_fit": 15,
}

DEFAULTS = {
    "goal_amount": 20000,
    "goal_currency": "USD",
    "goal_basis": "gross",            # gross | net
    "goal_start_date": None,
    "goal_target_date": None,
    "sites_counted": ["upwork"],
    "rate": None,
    "rate_floor": None,
    "rate_ladder": [],
    "hours_per_week": None,
    "connects_budget_week": 150,      # null means no cap
    "ap_policy": 3,
    "ojp_mode": "none",               # connected | paste | none
    "search_terms": [],
    "terms_per_run": 7,
    "opens_per_run": 12,
    "weights": _WEIGHTS,
    "voice_rules": [],
    "boost_policy": "recommend",
    "idle_minutes": 30,
    "freelancer_plus_reminder_at": None,
    "first_name": None,
    "phase_two_since": None,          # the date the user said a client rated them 4.5 or more
    # The user's own plain-language lines ("Under 10 proposals"). They only order results:
    # no code reads them, and nothing here rejects a job or narrows a search.
    "job_filters": [],
}

EDITABLE_FROM_PAGE = frozenset({
    "goal_amount", "goal_target_date", "goal_basis", "sites_counted", "rate",
    "rate_ladder", "hours_per_week", "connects_budget_week", "ap_policy", "search_terms",
    "phase_two_since",
})


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_date(value: Any) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def get(conn: sqlite3.Connection, key: str) -> Any:
    """JSON-decoded stored value, or a copy of the default."""
    if key not in DEFAULTS:
        raise KeyError(key)
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None:
        return copy.deepcopy(DEFAULTS[key])
    return json.loads(row["value"])


def set(conn: sqlite3.Connection, key: str, value: Any) -> None:  # noqa: A001
    """Store a value and write a settings_history row (old and new, JSON)."""
    if key not in DEFAULTS:
        raise KeyError(key)
    if key == "phase_two_since" and not (value is None or _is_date(value)):
        raise ValueError("phase_two_since must be a date like 2026-11-27, or null")
    if key == "job_filters" and not (isinstance(value, list) and all(
            isinstance(line, str) and line.strip() for line in value)):
        raise ValueError("job_filters must be a list of the user's own lines, such as "
                         "[\"Under 10 proposals\"]; an empty list means no lines")
    new = json.dumps(value)
    now = _now()
    with conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        old = row["value"] if row is not None else json.dumps(DEFAULTS[key])
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value, changed_at) VALUES (?, ?, ?)",
            (key, new, now),
        )
        conn.execute(
            "INSERT INTO settings_history (key, old, new, changed_at) VALUES (?, ?, ?, ?)",
            (key, old, new, now),
        )
