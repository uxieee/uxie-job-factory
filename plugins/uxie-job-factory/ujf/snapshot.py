"""Timestamped figures pulled by /scoreboard (spec 6.5c) and the contract join (spec 6.5).

Only the keys listed here are stored, so nothing else from an Upwork response stays on disk.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ujf import ledger

_NUMBERS = ("earnings_total_gross", "earnings_total_net", "earnings_last_28d_gross",
            "earnings_last_28d_net", "connects_balance", "connects_spent_week", "jss",
            "ap_balance")
_LISTS = {
    "earnings_by_week": ("week_start", "gross", "net"),
    "contracts": ("contract_id", "job_id", "earned_gross", "earned_net"),
}
_KEYS = ("taken_at", "review_ratings") + _NUMBERS + tuple(_LISTS)
# States in which a contract can belong to the application: it was sent, or may have been.
_LINKABLE = "('sent', 'unknown', 'approved')"


def _is_number(value: Any) -> bool:
    return value is None or (isinstance(value, (int, float)) and not isinstance(value, bool))


def _require(mapping: Any, keys: tuple, where: str) -> None:
    if not isinstance(mapping, dict):
        raise ValueError("%s must be an object" % where)
    missing = [k for k in keys if k not in mapping]
    if missing:
        raise ValueError("%s is missing: %s" % (where, ", ".join(missing)))


def _utc_text(value: Any, name: str = "taken_at") -> str:
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("%s must be an ISO-8601 time" % name)
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(data: Any) -> Dict[str, Any]:
    """A validated copy holding only the listed keys. Values may be null."""
    _require(data, _KEYS, "snapshot")
    clean = {key: data[key] for key in _KEYS}
    clean["taken_at"] = _utc_text(data["taken_at"])
    for key in _NUMBERS:
        if not _is_number(clean[key]):
            raise ValueError("%s must be a number or null" % key)
    ratings = clean["review_ratings"]
    if not isinstance(ratings, list) or not all(_is_number(r) for r in ratings):
        raise ValueError("review_ratings must be a list of numbers")
    for key, fields in _LISTS.items():
        if not isinstance(clean[key], list):
            raise ValueError("%s must be a list" % key)
        for item in clean[key]:
            _require(item, fields, key)
            for field in fields:
                if field.startswith(("earned_", "gross", "net")) and not _is_number(item[field]):
                    raise ValueError("%s.%s must be a number or null" % (key, field))
        clean[key] = [{f: item[f] for f in fields} for item in clean[key]]
    # Optional, so it is copied separately from the required contract fields.
    for stored, item in zip(clean["contracts"], data["contracts"]):
        if item.get("started_at") is not None:
            stored["started_at"] = _utc_text(item["started_at"], "contracts.started_at")
    return clean


def _application_for(conn: sqlite3.Connection, job_id: Any) -> Optional[int]:
    if job_id is None:
        return None
    row = conn.execute(
        "SELECT a.id FROM applications a JOIN jobs j ON j.id = a.job_pk "
        "WHERE j.site = 'upwork' AND j.job_id = ? AND a.state IN %s "
        "ORDER BY a.state = 'sent' DESC, a.id DESC LIMIT 1" % _LINKABLE, (str(job_id),)).fetchone()
    return row["id"] if row else None


def write(conn: sqlite3.Connection, data: dict) -> int:
    """Validate, store, and link contracts to applications. Returns snapshots.id.

    Each stored contract gets application_id (null when it is not from a tracked application).
    Upwork money stays in the snapshot only, so it ages out with it (spec 8).
    """
    clean = _clean(data)
    with conn:
        linked: Dict[int, List[dict]] = {}
        for item in clean["contracts"]:
            item["application_id"] = _application_for(conn, item["job_id"])
            if item["application_id"] is not None:
                linked.setdefault(item["application_id"], []).append(item)
        for app_id, items in linked.items():
            conn.execute("UPDATE applications SET contract_id = ? WHERE id = ?",
                         (items[-1]["contract_id"], app_id))
            starts = [i["started_at"] for i in items if "started_at" in i]
            # Inside this transaction; ledger.add_event would commit early.
            # A hired event that already exists is never moved.
            ledger._insert_event(conn, app_id, "hired", "upwork",
                                 min(starts) if starts else clean["taken_at"])
        return conn.execute(
            "INSERT INTO snapshots (taken_at, payload) VALUES (?, ?)",
            (clean["taken_at"], json.dumps(clean))).lastrowid


def latest(conn: sqlite3.Connection) -> Optional[dict]:
    row = conn.execute(
        "SELECT payload FROM snapshots ORDER BY taken_at DESC, id DESC LIMIT 1").fetchone()
    return json.loads(row["payload"]) if row else None


def unlinked_contracts(data: Optional[dict]) -> list:
    """Contracts not from a tracked application. Pass a stored snapshot (see latest) or None."""
    return [c for c in (data or {}).get("contracts", []) if c.get("application_id") is None]
