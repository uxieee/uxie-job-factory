"""Reads the user's own yes out of a prompt and records it (spec 6.4b).

This is the only caller of actions.approve_numbers. Anything that is not clearly a yes
approves nothing: the whole message must be yes words, optionally followed by item numbers.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import List, Optional, Tuple

from ujf import actions, ledger

_MAX_CHARS = 60
_MAX_LABEL = 200
# Text that Claude Code or another session put in the prompt, not the user.
_NOT_THE_USER = ("<task-notification", "<cross-session-message", "<system-reminder",
                 "[system notification")

_WORD = r"(?:do it|send it|yes|yeah|yep|y|send|go|okay|ok|approved|approve|sure)"
_NUMBER_JOIN = r"(?:\s*,\s*(?:(?:and|&)\s*)?|\s*&\s*|\s+and\s+|\s+)"
_YES = re.compile(
    r"%s(?:[\s,]+%s)*(?:[\s,]+(?P<numbers>[0-9]+(?:%s[0-9]+)*))?" % (_WORD, _WORD, _NUMBER_JOIN),
    re.ASCII)

_ASK = "Ask the user which item numbers to approve."
_STALE = ("Item %d is no longer waiting (expired or already done). Nothing was approved for it. "
          "Show the user the current awaiting list with its numbers and ask again.")


def parse(prompt: str) -> Tuple[bool, List[int]]:
    """(is_yes, item numbers named)."""
    if not isinstance(prompt, str):
        return False, []
    text = prompt.strip()
    if len(text) > _MAX_CHARS:
        return False, []
    text = text.lower()
    if any(marker in text for marker in _NOT_THE_USER):
        return False, []
    match = _YES.fullmatch(text.rstrip(".! \t\r\n"))
    if match is None:
        return False, []
    return True, [int(n) for n in re.findall(r"[0-9]+", match.group("numbers") or "")]


def _label(row: sqlite3.Row) -> str:
    # One line, bounded: labels can carry outside text and must not look like new instructions.
    return " ".join(str(row["label"] or "").split())[:_MAX_LABEL]


def _listing(rows: List[sqlite3.Row]) -> List[str]:
    if not rows:
        return ["Nothing is waiting now."]
    return ["Waiting for approval:"] + ["Item %d: %s" % (r["id"], _label(r)) for r in rows]


def _approved_lines(conn: sqlite3.Connection, rows: List[sqlite3.Row]) -> List[str]:
    lines = []
    for row in rows:
        if row["application_id"] is not None:
            _approve_application(conn, row["application_id"])
        lines.append("Approved item %d: %s." % (row["id"], _label(row)))
    return lines


def _approve_application(conn: sqlite3.Connection, app_id: int) -> None:
    # The user's yes moves a drafted application to approved (spec 6.4). Edits and
    # withdrawals of an already sent application keep their state.
    try:
        ledger.mark_approved(conn, app_id)
    except ValueError:
        pass


def handle(conn: sqlite3.Connection, prompt: str, now: Optional[datetime] = None) -> str:
    """Record the yes, if this is one. Returns the context for Claude ("" for nothing to say)."""
    is_yes, numbers = parse(prompt)
    if not is_yes:
        return ""
    if not numbers:
        # D3: a bare yes never approves, even with one item waiting.
        live = actions.awaiting(conn, now)
        if not live:
            return ""
        return "\n".join(
            ["No item number was given, so nothing was approved. " + _ASK] + _listing(live))
    approved = actions.approve_numbers(conn, numbers, now)
    lines = _approved_lines(conn, approved)
    done = {r["id"] for r in approved}
    stale = [n for n in dict.fromkeys(numbers) if n not in done]
    if stale:
        lines += [_STALE % n for n in stale]
        lines += _listing(actions.awaiting(conn, now))
    return "\n".join(lines)
