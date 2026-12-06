"""scripts/check_identifiers.py: what it says and returns with and without a list."""
from __future__ import annotations

import importlib.util
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "check_identifiers.py"


def load():
    spec = importlib.util.spec_from_file_location("check_identifiers", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IdentifierScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = Path(self.tmp)
        (self.root / "notes.md").write_text("plain text about demo-word-one\n", encoding="utf-8")
        self.scan = load()

    def run_main(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = self.scan.main(list(argv), root=str(self.root))
        return code, out.getvalue()

    def give_list(self, *lines):
        (self.root / "tests").mkdir(exist_ok=True)
        (self.root / "tests" / "identifiers.txt").write_text("\n".join(lines) + "\n",
                                                             encoding="utf-8")

    def test_no_list_says_nothing_was_checked_and_still_passes(self):
        code, said = self.run_main()
        self.assertEqual(code, 0)   # public CI has no list and must stay green
        self.assertIn("NOT CHECKED", said)
        self.assertIn("tests/identifiers.txt", said)
        self.assertNotIn("no identifiers found", said)

    def test_require_list_fails_when_the_list_is_missing_or_empty(self):
        code, said = self.run_main("--require-list")
        self.assertNotEqual(code, 0)
        self.assertIn("NOT CHECKED", said)
        self.give_list("# only a comment", "")
        self.assertNotEqual(self.run_main("--require-list")[0], 0)
        self.assertEqual(self.run_main()[0], 0)

    def test_with_a_list_it_scans_and_reports(self):
        self.give_list("demo-word-two")
        for argv in ((), ("--require-list",)):
            code, said = self.run_main(*argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("no identifiers found", said)
            self.assertNotIn("NOT CHECKED", said)
        self.give_list("demo-word-one")
        code, said = self.run_main("--require-list")
        self.assertEqual(code, 1)
        self.assertIn("notes.md:1", said)
        self.assertIn("1 identifier hit(s)", said)

    def test_an_unknown_flag_is_refused(self):
        with self.assertRaises(SystemExit):
            with redirect_stderr(io.StringIO()):
                self.run_main("--nope")


if __name__ == "__main__":
    unittest.main()
