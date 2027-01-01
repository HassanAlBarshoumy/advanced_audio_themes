#!/usr/bin/env python3
# -*- coding: UTF-8 -*-
"""Fail when the published GitNexus index was built on a different commit.

The index on the rolling ``codemap-index`` release is only useful while it
describes the code an agent is about to edit.  It went stale silently once: the
workflow only rebuilt it for a few paths, so a commit that touched the manifest
or the documentation left the published index behind, and every query answered
about a tree that no longer existed.

Two places use this script, so the rule is written once:

* the workflow that builds the index, right before it publishes, so an artifact
  built on anything but the checkout's HEAD is never published;
* the daily staleness job, which compares the published manifest with the head
  of the default branch and fails (and so notifies) when they differ.

Exit codes: 0 when the two commits are the same, 1 when they differ or the
manifest cannot be read at all (an unreadable manifest is never "fresh").
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def read_commit(manifest: str) -> str:
    """The commit recorded in the index manifest, or "" when it cannot be read."""
    try:
        if manifest == "-":
            data = json.load(sys.stdin)
        else:
            data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print("cannot read the index manifest %s: %s" % (manifest, error))
        return ""
    commit = data.get("commit") if isinstance(data, dict) else None
    if not isinstance(commit, str) or not commit.strip():
        print("the index manifest %s carries no commit" % manifest)
        return ""
    return commit.strip()


def head_commit() -> str:
    """The commit this checkout is on."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        print("cannot read HEAD: %s" % error)
        return ""
    return result.stdout.strip()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--manifest",
        default="gitnexus-index.json",
        help="the index manifest to check ('-' reads it from standard input)",
    )
    parser.add_argument(
        "--head",
        default="",
        help="the commit to compare against (default: this checkout's HEAD)",
    )
    arguments = parser.parse_args(argv[1:])

    built = read_commit(arguments.manifest)
    wanted = arguments.head.strip() or head_commit()
    if not built or not wanted:
        print("::error::the index freshness could not be checked")
        return 1
    print("index commit: %s" % built[:8])
    print("head commit : %s" % wanted[:8])
    if built != wanted:
        print(
            "::error::the GitNexus index is stale: it was built on %s but the code is at %s. "
            "Rebuild it (Actions -> GitNexus index -> Run workflow) before querying it."
            % (built[:8], wanted[:8])
        )
        return 1
    print("the index is current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
