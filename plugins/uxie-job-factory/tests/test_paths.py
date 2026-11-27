from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ujf import cli, paths  # noqa: E402


class PathsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ujf-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self._old = os.environ.get("UJF_HOME")
        self.addCleanup(self._restore)
        self.home = os.path.join(self.tmp, "h")
        os.environ["UJF_HOME"] = self.home

    def _restore(self):
        if self._old is None:
            os.environ.pop("UJF_HOME", None)
        else:
            os.environ["UJF_HOME"] = self._old

    def test_home_respects_env(self):
        self.assertEqual(paths.home(), Path(self.home))
        self.assertTrue((Path(self.home) / "tmp").is_dir())
        self.assertEqual(paths.tmp_dir(), Path(self.home) / "tmp")

    def test_db_path_inside_home(self):
        self.assertEqual(paths.db_path(), Path(self.home) / "ujf.sqlite")

    def test_server_state_inside_home(self):
        self.assertEqual(paths.server_state(), Path(self.home) / "server.json")

    def test_default_home_is_dotfolder(self):
        os.environ.pop("UJF_HOME")
        self.assertEqual(paths.default_home(), Path.home() / ".uxie-job-factory")

    def test_cli_unknown_command_returns_2(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["no-such-command"]), 2)

    def test_cli_no_args_prints_help(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main([]), 0)
        self.assertIn("usage", out.getvalue().lower())

    def test_register_adds_subcommand(self):
        seen = []
        cli.register("t1-probe", lambda args: seen.append(1) or 0, "probe")
        self.addCleanup(cli.unregister, "t1-probe")
        self.assertEqual(cli.main(["t1-probe"]), 0)
        self.assertEqual(seen, [1])


if __name__ == "__main__":
    unittest.main()
