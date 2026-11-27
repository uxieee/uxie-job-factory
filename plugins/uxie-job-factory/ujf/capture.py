"""What the PostToolUse hooks do with a finished call (spec 6.4b).

A write that made a preview becomes an awaiting item. A guarded call that ran, whether it
worked or not, spends its approval (D2) and moves a linked application to sent or unknown.
No part of a tool's response is stored, apart from a preview id or an error code.

The exact shape of an MCP tool_response is not documented: T23 confirms it live.
"""
from __future__ import annotations

import json
import re
import sqlite3
from typing import List, Optional

from ujf import actions, gate, ledger, ratelimit

_PROPOSAL_PREVIEWS = ("create", "accept_invitation", "edit", "withdraw", "decline_invitation",
                      "send_proposal", "acknowledge_policy")
_LABEL_KEYS = ("job_reference", "proposal_id", "invitation_id", "offer_id", "contract_id",
               "milestone_id", "meeting_id", "room_id", "ad_id")
_APPLYING = ("create", "accept_invitation")
_FAILED_STATUS = ("error", "failed", "failure", "timeout")
_CODE = re.compile(r"[A-Z][A-Z0-9_]{2,40}")
_MAX_LABEL = 200
_TERMS_REQUIRED = ("Upwork needs more terms (estimated duration and payment mode); nothing was "
                   "sent.")


def _from_blocks(blocks: list) -> Optional[dict]:
    for block in blocks:
        if isinstance(block, dict) and isinstance(block.get("text"), str):
            try:
                value = json.loads(block["text"])
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


def payload(tool_response: object) -> Optional[dict]:
    """The response as a dict, or None (for instance, for an error string)."""
    value = tool_response
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if isinstance(value, list):
        return _from_blocks(value)
    if isinstance(value, dict):
        if isinstance(value.get("content"), list):
            return _from_blocks(value["content"])
        return value
    return None


def _succeeded(tool_response: object, data: Optional[dict], failed: bool) -> bool:
    """Only a readable response with no sign of an error counts. Anything else is unknown."""
    if failed or not data:
        return False
    if isinstance(tool_response, dict) and (tool_response.get("isError")
                                            or tool_response.get("is_error")):
        return False
    status = data.get("status")
    return not (data.get("isError") or data.get("error") or data.get("errors")
                or data.get("ok") is False or data.get("success") is False
                or (isinstance(status, str) and status.lower() in _FAILED_STATUS))


def _preview_id(data: dict) -> Optional[str]:
    """The preview id closest to the top. Two different ones at that depth mean none."""
    level: list = [data]
    while level:
        found, deeper = set(), []
        for node in level:
            if isinstance(node, dict):
                value = node.get("preview_id")
                if isinstance(value, str) and value:
                    found.add(value)
                deeper += node.values()
            elif isinstance(node, list):
                deeper += node
        if found:
            return found.pop() if len(found) == 1 else None
        level = deeper
    return None


def _needs_terms(data: dict) -> bool:
    for node in (data, data.get("data")):
        status = node.get("status") if isinstance(node, dict) else None
        if isinstance(status, str) and status.lower() == "terms_required":
            return True
    return False


def _preview_action(base: str, tool_input: dict) -> Optional[str]:
    """The action to store for a call that makes a preview, or None for any other call.

    Only manage_proposals keeps its bare action name: the rate limiter reads names such as
    create and edit as proposal sends, so other tools get their tool name in front.
    """
    action = tool_input.get("action")
    action = action if isinstance(action, str) else ""
    if base == "manage_proposals":
        return action if action in _PROPOSAL_PREVIEWS else None
    makes_preview = (
        base in ("respond_to_offer", "update_profile", "submit_milestones")
        or (base == "manage_meetings" and action not in ratelimit.MEETING_READS)
        or (base == "boost_profile" and action != "get_status"))
    return "%s:%s" % (base, action) if makes_preview else None


def _label(base: str, tool_input: dict) -> str:
    action = tool_input.get("action")
    action = action if isinstance(action, str) else ""
    params = tool_input.get("params")
    params = params if isinstance(params, dict) else {}
    name = action if base == "manage_proposals" else ("%s %s" % (base, action)).strip()
    if base != "update_profile":
        merged = dict(tool_input, **params)
        about = ["%s %s" % (key, merged[key]) for key in _LABEL_KEYS
                 if isinstance(merged.get(key), (str, int))]
        if about:
            return " ".join(("%s for %s" % (name, ", ".join(about))).split())[:_MAX_LABEL]
    # Field names only: a label must not carry the text being written.
    fields = ", ".join(sorted(k for k in params if k != "preview_id"))
    return " ".join(("%s: %s" % (name, fields) if fields else name).split())[:_MAX_LABEL]


def _appears_in(preview_id: str, node: object) -> bool:
    if isinstance(node, dict):
        return any(_appears_in(preview_id, part) for pair in node.items() for part in pair)
    if isinstance(node, list):
        return any(_appears_in(preview_id, part) for part in node)
    return preview_id in str(node)


def _job_reference(tool_input: dict) -> Optional[str]:
    # Only from params, which is what Upwork reads.
    params = tool_input.get("params")
    if not isinstance(params, dict):
        return None
    for key in ("job_reference", "job_id"):
        value = params.get(key)
        if isinstance(value, str) or type(value) is int:
            return str(value)
    return None


def _capture_preview(conn: sqlite3.Connection, base: str, action: str, tool_input: dict,
                     ok: bool, data: Optional[dict]) -> str:
    if not ok:
        return ("Upwork %s did not return a readable preview (it failed or the result could not "
                "be read), so nothing is waiting for approval." % base)
    preview_id = _preview_id(data or {})
    if preview_id is None:
        if base == "manage_proposals" and _needs_terms(data or {}):
            return _TERMS_REQUIRED
        return ("No single preview id was found in the result, so nothing is waiting for "
                "approval. Check on Upwork whether the call took effect before trying again.")
    # The label comes from this call, so the id must be one this call made. An id that was
    # sent in, or is already on record, could belong to something else.
    if _appears_in(preview_id, tool_input):
        return ("The preview id in the result was already in the call, so nothing is waiting "
                "for approval. Make a new preview.")
    label = _label(base, tool_input)
    actions.awaiting(conn)  # expires old rows first
    known = conn.execute("SELECT * FROM actions WHERE preview_id = ? ORDER BY id",
                         (preview_id,)).fetchall()
    note = ""
    if known:
        row = next((r for r in known if r["status"] == "awaiting" and r["action"] == action
                    and r["label"] == label), None)
        if row is None:
            return ("That preview id is already on record for another call or a finished item, "
                    "so nothing new is waiting for approval. Make a new preview.")
        item, label = row["id"], row["label"]
    else:
        app_id = None
        # Only a new proposal: a withdraw or edit must never mark a draft as sent.
        if base == "manage_proposals" and action in _APPLYING:
            reference = _job_reference(tool_input)
            app_id = ledger.newest_draft(conn, "upwork", reference)
            if app_id is None:
                note = " " + ledger.NO_DRAFT
        # Stored as confirm_preview because that is the call the yes will allow.
        item = actions.add_awaiting(conn, "confirm_preview", action, label,
                                    preview_id=preview_id, application_id=app_id)
    return ("Upwork preview saved as item %d: %s (preview %s). Show this as item %d and wait "
            "for the user's yes.%s" % (item, label, " ".join(preview_id.split()), item, note))


def _matching(conn: sqlite3.Connection, base: str, tool_input: dict) -> List[sqlite3.Row]:
    if base == "confirm_preview":
        params = tool_input.get("params")
        preview_id = params.get("preview_id") if isinstance(params, dict) else None
        if not isinstance(preview_id, str) or not preview_id:
            return []
        return actions.unspent(conn, base, preview_id=preview_id)
    return actions.unspent(conn, base, content_hash=actions.content_hash(base, tool_input))


def _record(conn: sqlite3.Connection, base: str, tool_input: dict, ok: bool,
            data: Optional[dict]) -> Optional[str]:
    rows = _matching(conn, base, tool_input)
    if not rows:
        return None
    code = (data or {}).get("code")
    if ok:
        text = "ok"
    else:
        text = code if isinstance(code, str) and _CODE.fullmatch(code) else "error"
    # Every identical approval is spent, so none is left over to allow the same send again.
    for row in rows:
        try:
            actions.mark_used(conn, row["id"])
        except ValueError:
            continue  # another hook run got there first
        actions.record_result(conn, row["id"], ok, text)
    for app_id in sorted({r["application_id"] for r in rows if r["application_id"] is not None}):
        try:
            ledger.on_send_result(conn, app_id, True if ok else None)
        except ValueError:
            pass  # for instance, withdrawing an application that is already sent
    items = ", ".join(str(r["id"]) for r in rows)
    if ok:
        return "Recorded: the approval for item %s is used and the call succeeded." % items
    return ("Recorded: the approval for item %s is used and the result is a failure or unknown. "
            "Do not send it again. Check on the site whether it went through, and tell the "
            "user." % items)


def handle(conn: sqlite3.Connection, tool_name: str, tool_input: dict, tool_response: object,
           failed: bool = False) -> Optional[str]:
    """Record one finished call. Returns the additionalContext for Claude, or None."""
    kind, base, level = gate.classify(tool_name, tool_input)
    if kind is None or level == "denied":
        return None
    data = payload(tool_response)
    ok = _succeeded(tool_response, data, failed)
    if level == "guarded":
        return _record(conn, base, tool_input, ok, data)
    if kind == "upwork":
        action = _preview_action(base, tool_input)
        if action is not None:
            return _capture_preview(conn, base, action, tool_input, ok, data)
    return None
