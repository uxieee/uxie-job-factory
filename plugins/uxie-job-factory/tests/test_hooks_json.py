from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
HOOKS = json.loads((PKG / "hooks" / "hooks.json").read_text())["hooks"]


def command(script, **more):
    return dict({"type": "command",
                 "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/%s"' % script}, **more)


class HooksJsonTest(unittest.TestCase):
    def test_exact_registration(self):
        post = [{"matcher": "mcp__.*", "hooks": [command("post_tool.py")]}]
        self.assertEqual(HOOKS, {
            "PreToolUse": [{"matcher": "mcp__.*|^Bash$|^Write$|^Edit$|^NotebookEdit$",
                            "hooks": [command("pre_tool.py", onFailure="block")]}],
            "UserPromptSubmit": [{"hooks": [command("user_prompt.py")]}],
            "PostToolUse": post,
            "PostToolUseFailure": post})

    def test_every_command_uses_the_plugin_root_and_the_script_exists(self):
        for entries in HOOKS.values():
            for entry in entries:
                for hook in entry["hooks"]:
                    match = re.fullmatch(r'python3 "\$\{CLAUDE_PLUGIN_ROOT\}/(hooks/\w+\.py)"',
                                         hook["command"])
                    self.assertIsNotNone(match, hook)
                    self.assertTrue((PKG / match.group(1)).is_file(), hook)

    def test_pre_tool_matcher_covers_the_guarded_names(self):
        matcher = re.compile(HOOKS["PreToolUse"][0]["matcher"])
        for name in ("mcp__upwork__upwork__confirm_preview", "Bash", "Write", "Edit",
                     "NotebookEdit"):
            self.assertTrue(matcher.search(name), name)
        self.assertIsNone(matcher.search("Read"))


if __name__ == "__main__":
    unittest.main()
