#!/usr/bin/env python3
"""Fail if the repo contains the owner's personal identifiers.

Greps every text file under the repo root (skipping .git, node_modules, docs and
the identifiers file itself) for each non-empty line of tests/identifiers.txt.
That file is local and gitignored, so no identifier is ever written in the
repo, this script included. Without it the scan has nothing to look for: it
says "NOT CHECKED" and exits 0, so public CI (which has no list) still passes.
Pass --require-list where a real scan is expected: it then exits 2 with no
list. Exit 1 on any hit. Stdlib only.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# docs/ holds the build record (spec, plan, evidence) which names the owner by necessity.
# .wt/ holds local working copies of the repo, each with its own scan.
SKIP_DIRS = {".git", ".wt", "node_modules", "__pycache__", "docs"}
SKIP_FILES = {os.path.join("tests", "identifiers.txt")}


def load_patterns(root: str = ROOT):
    pats = []
    path = os.path.join(root, "tests", "identifiers.txt")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#"):
                    pats.append(re.compile(re.escape(line), re.I))
    return pats


def scan(root: str = ROOT, patterns=None):
    patterns = patterns if patterns is not None else load_patterns(root)
    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            if rel in SKIP_FILES:
                continue
            try:
                with open(full, encoding="utf-8") as fh:
                    for n, line in enumerate(fh, 1):
                        for p in patterns:
                            if p.search(line):
                                hits.append((rel, n, p.pattern))
            except (UnicodeDecodeError, OSError):
                continue
    return hits


def main(argv=None, root: str = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--require-list", action="store_true",
                        help="exit 2 when tests/identifiers.txt is missing or empty, "
                             "instead of passing without a scan")
    args = parser.parse_args(argv)
    patterns = load_patterns(root)
    if not patterns:
        print("NOT CHECKED: there is no tests/identifiers.txt list here (or it is empty), "
              "so no file was scanned. This is not a clean result.")
        if args.require_list:
            print("--require-list was given, so this counts as a failure.")
            return 2
        return 0
    hits = scan(root, patterns)
    for rel, n, pat in hits:
        print("%s:%d matches %s" % (rel, n, pat))
    if hits:
        print("%d identifier hit(s)" % len(hits))
        return 1
    print("no identifiers found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
