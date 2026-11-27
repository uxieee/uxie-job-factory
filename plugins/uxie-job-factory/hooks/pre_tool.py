#!/usr/bin/env python3
"""PreToolUse hook: the approval gate (spec 6.4b).

It fails closed: anything unexpected exits 2, which blocks the call, and hooks.json also sets
onFailure to block for the cases where this script cannot run at all. It prints nothing for a
call it has no opinion on, and never prints "allow".
"""
from __future__ import annotations

import json
import os
import sys


def main() -> None:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from ujf import db, gate, paths

    data = json.loads(sys.stdin.read())
    name, tool_input = data["tool_name"], data["tool_input"]
    if not isinstance(name, str) or not isinstance(tool_input, dict):
        raise ValueError("unexpected hook input")
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else None
    conn = None
    try:
        # Never create the database from a hook.
        if gate.needs_db(name, tool_input) and paths.db_location().exists():
            conn = db.connect()
        verdict, reason = gate.decide(name, tool_input, conn, cwd=cwd)
    except Exception as error:  # noqa: BLE001
        if not gate.needs_db(name, tool_input):
            raise
        verdict, reason = "deny", ("The uxie-job-factory approval check failed (%s), so this call "
                                   "was blocked." % type(error).__name__)
    finally:
        if conn is not None:
            conn.close()
    if verdict != "allow":
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": verdict,
            "permissionDecisionReason": reason}}))


if __name__ == "__main__":
    try:
        main()
        sys.stdout.flush()
    except BaseException as error:  # noqa: B036 - fail closed
        print("uxie-job-factory blocked this call: its safety check failed (%s)."
              % type(error).__name__, file=sys.stderr)
        sys.exit(2)
    sys.exit(0)
