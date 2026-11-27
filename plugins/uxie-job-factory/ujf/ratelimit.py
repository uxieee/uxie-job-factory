"""Sliding-window pacing for Upwork calls (plan, Global Constraints)."""
from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

# group: (per minute, per hour, per day)
LIMITS = {
    "proposals": (20, 60, 150),
    "changes": (4, 15, 40),
    "search": (15, 150, 750),
    "viewing": (5, 75, 250),
    "reads": (20, 250, 750),
}
_WINDOWS = (60, 3600, 86400)
MEETING_READS = ("list", "list_recaps", "get_meeting_summary", "get_full_transcript",
                 "free_slots", "get")
_PROPOSAL_ACTIONS = ("create", "accept_invitation", "edit", "withdraw")
_CHANGE_TOOLS = ("confirm_preview", "send_message", "save_job", "submit_milestones",
                 "start_attachment_upload", "confirm_attachment_upload")
_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def group(server_kind: Optional[str], base_tool: str, tool_input: dict,
          row_action: Optional[str] = None) -> Optional[str]:
    """The rate group, or None when the call is not to Upwork.

    row_action is the action of the approval behind a confirm_preview.
    """
    if server_kind != "upwork":
        return None
    action = tool_input.get("action")
    if base_tool == "confirm_preview" and row_action in _PROPOSAL_ACTIONS:
        return "proposals"
    if (base_tool in _CHANGE_TOOLS
            or (base_tool == "manage_meetings" and action not in MEETING_READS)
            or (base_tool == "boost_profile" and action != "get_status")
            or (base_tool == "manage_proposals" and action == "acknowledge_policy")):
        return "changes"
    if base_tool == "find_jobs" and action in ("search", "smart_search"):
        return "search"
    if base_tool in ("find_freelancers", "get_profile"):
        return "viewing"
    return "reads"


def check_and_count(conn: sqlite3.Connection, grp: str,
                    now: Optional[datetime] = None) -> Tuple[bool, int]:
    """(allowed, seconds to wait). Only an allowed call is counted."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)
    # BEGIN IMMEDIATE: hooks run in parallel, so reading and counting must be one step.
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM rate_calls WHERE grp = ? AND at <= ?",
                     (grp, (now - timedelta(seconds=_WINDOWS[-1])).strftime(_FORMAT)))
        times = [r[0] for r in conn.execute(
            "SELECT at FROM rate_calls WHERE grp = ? ORDER BY at", (grp,))]
        wait = 0
        for limit, window in zip(LIMITS[grp], _WINDOWS):
            start = (now - timedelta(seconds=window)).strftime(_FORMAT)
            inside = [t for t in times if t > start]
            if len(inside) >= limit:
                # A slot opens when enough of the oldest calls leave the window.
                leaving = datetime.strptime(inside[len(inside) - limit], _FORMAT).replace(
                    tzinfo=timezone.utc)
                seconds = (leaving + timedelta(seconds=window) - now).total_seconds()
                wait = max(wait, 1, math.ceil(seconds))
        if not wait:
            conn.execute("INSERT INTO rate_calls (grp, at) VALUES (?, ?)",
                         (grp, now.strftime(_FORMAT)))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return (not wait, wait)
