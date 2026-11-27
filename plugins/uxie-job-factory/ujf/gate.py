"""Decides what the PreToolUse hook does with a tool call (spec 6.4b).

"allow" means the gate stays silent, so Claude Code's usual permission rules apply.
A guarded call is never "allow": with a matching approval it is "ask", so the user's click on
Claude Code's permission prompt is the final yes (D2). The gate never spends an approval;
the PostToolUse hook does that when the result arrives. Upwork writes that make a preview are
also "ask" but need no approval first: there is nothing to approve until the preview exists,
and the send itself is the later confirm_preview.

Upwork tools take {action, org_uid, params}; the arguments are inside params.
"""
from __future__ import annotations

import json
import os
import sqlite3
import unicodedata
from datetime import datetime
from typing import Optional, Tuple

from ujf import actions, paths, ratelimit

_ALWAYS_DENIED = ("set_tool_permission", "set_tool_mode", "submit_feedback", "start_ai_interview",
                  # Not in the spec and its effect is unknown until T23 checks it live.
                  "store_uploaded_files")
_NEEDS_APPROVAL = ("confirm_preview", "send_message", "start_attachment_upload",
                   "confirm_attachment_upload")
_MAX_LABEL = 200
_ID_SHOWN = 6  # Upwork asks that preview ids not be shown in full
_DB_NAME = "ujf.sqlite"
_DB_SUFFIXES = ("", "-wal", "-shm", "-journal")

NO_DATABASE = "Run /job-setup first"
_NOT_APPROVED = (
    "Not approved: no fresh approval matches this exact call. Show the user the exact item with "
    "its number and wait for them to type send and that number. Any change to the content needs "
    "a new item and a new yes.")
_DENIED = ("This tool is always blocked by uxie-job-factory. The user can do this themselves "
           "if they want it.")
_DB_PROTECTED = "This would touch the uxie-job-factory approval database, which is blocked."

Verdict = Tuple[str, str]
_ALLOW: Verdict = ("allow", "")


def split(tool_name: str) -> Tuple[str, str]:
    """(server part, base tool). The server part is "" for a tool that is not from MCP."""
    if not tool_name.startswith("mcp__"):
        return "", tool_name
    server, _, base = tool_name[len("mcp__"):].rpartition("__")
    return server, base


def classify(tool_name: str, tool_input: dict):
    """(server kind, base tool, "denied" | "guarded" | "prompt" | "open")."""
    server, base = split(tool_name)
    server = server.lower()
    action = tool_input.get("action")
    wanted = action.strip().lower() if isinstance(action, str) else None
    if "upwork" in server:
        if base in _ALWAYS_DENIED or (base == "manage_proposals" and wanted == "start_ai_interview"):
            return "upwork", base, "denied"
        if base in _NEEDS_APPROVAL:
            return "upwork", base, "guarded"
        prompt = (
            base == "submit_milestones"
            or (base == "manage_meetings" and action not in ratelimit.MEETING_READS)
            or (base == "boost_profile" and action != "get_status")
            or (base == "manage_proposals" and wanted == "acknowledge_policy"))
        return "upwork", base, "prompt" if prompt else "open"
    if "ojp" in server:
        confirm = tool_input.get("confirm")
        method = tool_input.get("method", "GET")
        guarded = (
            (base == "apply_to_job" and confirm is not None and confirm is not False)
            or (base == "raw_request" and method not in ("GET", None)))
        return "ojp", base, "guarded" if guarded else "open"
    return None, base, "open"


def needs_db(tool_name: str, tool_input: dict) -> bool:
    """Whether deciding needs the database. Other tools must work even if it is broken."""
    kind, _, level = classify(tool_name, tool_input)
    return kind == "upwork" or level != "open"


def _is_database(file_path: str, cwd: Optional[str]) -> bool:
    target = os.path.expanduser(file_path)
    if cwd and not os.path.isabs(target):
        target = os.path.join(cwd, target)
    database = str(paths.db_location())
    for suffix in _DB_SUFFIXES:
        protected = database + suffix
        # Case-folded because the macOS file system ignores case.
        if os.path.realpath(target).casefold() == os.path.realpath(protected).casefold():
            return True
        try:
            if os.path.samefile(target, protected):
                return True
        except OSError:
            pass
    return False


def _touches_database(base: str, tool_input: dict, cwd: Optional[str]) -> bool:
    if base == "Bash":
        command = str(tool_input.get("command", "")).casefold()
        return _DB_NAME in command or str(paths.db_location()).casefold() in command
    key = {"Write": "file_path", "Edit": "file_path", "NotebookEdit": "notebook_path"}.get(base)
    if key is not None:
        path = tool_input.get(key)
        return isinstance(path, str) and _is_database(path, cwd)
    return False


def _visible(text: str) -> str:
    """Escape characters that could hide or rewrite what the permission prompt shows."""
    out = []
    for char in text:
        hidden = (unicodedata.category(char) in ("Cc", "Cs", "Zl", "Zp")
                  or unicodedata.bidirectional(char) in
                  ("LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"))
        if hidden and char not in "\n\t":
            out.append(char.encode("unicode_escape").decode("ascii"))
        else:
            out.append(char)
    return "".join(out)


def _ask_reason(row: sqlite3.Row, base: str, tool_input: dict) -> str:
    label = _visible(" ".join(str(row["label"] or "").split()))[:_MAX_LABEL]
    head = "Item %d: %s" % (row["id"], label)
    if base == "confirm_preview":
        # The end of the id from this call, so the user can compare it with the one shown in
        # chat. _approval has already required it to be a non-empty string.
        tail = " ".join(tool_input["params"]["preview_id"].split())[-_ID_SHOWN:]
        return "%s (preview ...%s)" % (head, _visible(tail))
    # Direct tools have no preview to look at, so everything being sent is shown, uncut.
    return "\n".join([head, "Exactly what will be sent with %s:" % base] + _fields(tool_input))


def _fields(tool_input: dict) -> list:
    """One entry per input field, with params opened up so its text is shown as written."""
    pairs = []
    for key, value in tool_input.items():
        if key in ("confirm", "preview_id"):
            continue
        if key == "params" and isinstance(value, dict):
            pairs += [("params.%s" % name, inner) for name, inner in value.items()]
        else:
            pairs.append((key, value))
    return [_visible("%s: %s" % (
        key, value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)))
        for key, value in pairs]


def _prompt_reason(base: str, tool_input: dict) -> str:
    action = tool_input.get("action")
    name = "%s %s" % (base, _visible(" ".join(str(action).split()))) if action else base
    return "\n".join(
        ["Upwork %s. This has no approved item and may take effect right away. Allow it only if "
         "this is what you asked for:" % name] + _fields(tool_input))


def _approval(conn: sqlite3.Connection, base: str, tool_input: dict,
              now: Optional[datetime]) -> Optional[sqlite3.Row]:
    if base == "confirm_preview":
        # Only params.preview_id: it is what Upwork executes. A top-level one means nothing.
        params = tool_input.get("params")
        preview_id = params.get("preview_id") if isinstance(params, dict) else None
        if not isinstance(preview_id, str) or not preview_id:
            return None
        return actions.find_approved(conn, base, actions.ANY, preview_id=preview_id, now=now)
    return actions.find_approved(
        conn, base, actions.ANY, content_hash=actions.content_hash(base, tool_input), now=now)


def decide(tool_name: str, tool_input: dict, conn: Optional[sqlite3.Connection],
           now: Optional[datetime] = None, cwd: Optional[str] = None) -> Verdict:
    """("allow" | "ask" | "deny", reason). conn is None when there is no database yet."""
    if _touches_database(tool_name, tool_input, cwd):
        return "deny", _DB_PROTECTED
    kind, base, level = classify(tool_name, tool_input)
    if conn is None:
        return _ALLOW if level == "open" else ("deny", NO_DATABASE)
    if level == "denied":
        return "deny", _DENIED
    row = None
    if level == "guarded":
        row = _approval(conn, base, tool_input, now)
        if row is None:
            return "deny", _NOT_APPROVED
    # After the approval check, so a refused call does not use up the allowance.
    grp = ratelimit.group(kind, base, tool_input, row_action=row["action"] if row else None)
    if grp is not None:
        allowed, wait = ratelimit.check_and_count(conn, grp, now=now)
        if not allowed:
            return "deny", "Upwork rate limit: wait %d seconds." % wait
    if level == "prompt":
        return "ask", _prompt_reason(base, tool_input)
    if row is None:
        return _ALLOW
    return "ask", _ask_reason(row, base, tool_input)
