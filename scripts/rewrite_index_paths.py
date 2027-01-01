#!/usr/bin/env python3
# -*- coding: UTF-8 -*-
"""Point a downloaded GitNexus index at the checkout it now lives in.

The index records the absolute paths of the machine that built it, which is the
CI checkout (``/home/runner/work/<repo>/<repo>``).  The CLI refuses an index
whose recorded storage is not this checkout -- "Storage metadata identifies a
different repository or storage directory" -- so a downloaded index was
unusable everywhere except on the runner that produced it, and every agent fell
back to a local build of several minutes.

This rewrites those recorded paths to the checkout the index was unpacked into,
and leaves every other field alone.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

#: What the CI checkout path looks like: the runner workspace for this repo.
CI_MARKER = "/advanced_audio_themes/advanced_audio_themes"

MANIFESTS = (".gitnexus/meta.json", ".gitnexus/gitnexus.json")


def rewrite(node: object, root: str) -> object:
    """Every recorded path that points inside the CI checkout, moved to *root*."""
    if isinstance(node, dict):
        return {key: rewrite(value, root) for key, value in node.items()}
    if isinstance(node, list):
        return [rewrite(value, root) for value in node]
    if isinstance(node, str) and node.startswith("/") and CI_MARKER in node:
        _before, _separator, after = node.partition(CI_MARKER)
        return _under(root, after)
    return node


def _under(root: str, suffix: str) -> str:
    """*root* followed by the recorded suffix, with this platform's separators.

    The recorded path is always a POSIX one ("/.gitnexus/..."), because it was
    written on the Linux runner. Gluing it to a Windows root produced
    "C:\\checkout/.gitnexus", a path the CLI may refuse to open. The suffix is
    split and joined again instead, so the result uses os.sep throughout.
    """
    parts = [part for part in suffix.split("/") if part]
    return os.path.join(root, *parts) if parts else root


def rewrite_files(root: Path) -> list[str]:
    """Rewrite the manifests under *root*; returns the files that changed."""
    changed = []
    for name in MANIFESTS:
        path = root / name
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(rewrite(data, str(root))), encoding="utf-8")
        changed.append(str(path))
    return changed


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", default=".", help="the checkout the index was unpacked into")
    arguments = parser.parse_args(argv[1:])
    root = Path(arguments.root).resolve()
    if not (root / ".gitnexus").is_dir():
        print("no .gitnexus in %s" % root, file=sys.stderr)
        return 1
    changed = rewrite_files(root)
    if not changed:
        print("no index manifest to rewrite in %s" % root, file=sys.stderr)
        return 1
    for name in changed:
        print("rewrote %s" % name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
