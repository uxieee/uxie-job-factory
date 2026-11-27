#!/usr/bin/env python3
"""PostToolUse and PostToolUseFailure hook: saves previews and send results (spec 6.4b).

It cannot block a call that already ran. If it cannot record, it exits 2 so Claude is told,
and it never prints any part of the tool's response.
"""
from __future__ import annotations

import json
import os
import sys


def main() -> None:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from ujf import capture, db, gate, paths

    data = json.loads(sys.stdin.read())
    name, tool_input = data["tool_name"], data["tool_input"]
    if not isinstance(name, str) or not isinstance(tool_input, dict):
        raise ValueError("unexpected hook input")
    if not gate.needs_db(name, tool_input):
        return
    # Never create the database from a hook.
    if not paths.db_location().exists():
        return
    event = data.get("hook_event_name")
    failed = event == "PostToolUseFailure"
    response = data.get("tool_response")
    if response is None:
        response = data.get("error")
    conn = db.connect()
    try:
        context = capture.handle(conn, name, tool_input, response, failed=failed)
    finally:
        conn.close()
    if context:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUseFailure" if failed else "PostToolUse",
            "additionalContext": context}}))


if __name__ == "__main__":
    try:
        main()
        sys.stdout.flush()
    except BaseException as error:  # noqa: B036 - say so instead of failing quietly
        print("uxie-job-factory could not record the result of this call (%s). Do not send it "
              "again. Check on the site whether it went through, and tell the user."
              % type(error).__name__, file=sys.stderr)
        sys.exit(2)
    sys.exit(0)
