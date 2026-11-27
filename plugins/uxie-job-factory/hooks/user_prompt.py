#!/usr/bin/env python3
"""UserPromptSubmit hook: records the user's yes.

Any failure exits 0 with no output, which approves nothing and does not block the prompt.
"""
from __future__ import annotations

import json
import os
import sys


def main() -> None:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from ujf import approval, db, paths

    data = json.loads(sys.stdin.read())
    if data.get("agent_id"):  # a subagent's prompt is written by Claude, not the user
        return
    prompt = data.get("prompt")
    if not approval.parse(prompt)[0]:
        return
    if not paths.db_path().exists():  # never create the database from a hook
        return
    conn = db.connect()
    try:
        context = approval.handle(conn, prompt)
    finally:
        conn.close()
    if context:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit", "additionalContext": context}}))


if __name__ == "__main__":
    try:
        main()
    except BaseException:  # noqa: B036 - fail closed: approve nothing
        pass
    sys.exit(0)
