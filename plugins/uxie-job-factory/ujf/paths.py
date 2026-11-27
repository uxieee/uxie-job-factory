from __future__ import annotations

import os
from pathlib import Path


def default_home() -> Path:
    return Path.home() / ".uxie-job-factory"


def _location() -> Path:
    env = os.environ.get("UJF_HOME")
    return Path(env).expanduser() if env else default_home()


def db_location() -> Path:
    """Where the database is or would be. Creates nothing (for the hooks)."""
    return _location() / "ujf.sqlite"


def home() -> Path:
    """UJF_HOME or ~/.uxie-job-factory; created with tmp/ inside."""
    h = _location()
    (h / "tmp").mkdir(parents=True, exist_ok=True)
    return h


def db_path() -> Path:
    return home() / "ujf.sqlite"


def tmp_dir() -> Path:
    return home() / "tmp"


def server_state() -> Path:
    return home() / "server.json"
