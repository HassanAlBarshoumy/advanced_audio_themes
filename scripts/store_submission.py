#!/usr/bin/env python3
# -*- coding: UTF-8 -*-
"""Build the add-on store submission for a release, and check it before it is sent.

The store takes a JSON document per add-on, not a package: the package lives in
the GitHub release and the document points at it and pins its SHA-256.  This
script turns ``manifest.ini`` plus a package into that document.

    python scripts/store_submission.py --asset path/to.an.nvda-addon
    python scripts/store_submission.py --asset ... --dry-run     # print, do not write
    python scripts/store_submission.py --asset ... --output addon.json

**Unverified shape:** the field names below follow the add-on datastore
submission as it is documented today (``addonId``, ``releases[].version``,
``minNVDAVersion``, ``lastTestedVersion``, ``channel``, ``URL``, ``sha256``).
This machine has no network, so the document has not been validated against the
store's own schema.  The workflow that uses it starts in ``dry_run`` mode for
exactly that reason: the first real submission has to be read by a person.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "manifest.ini"
REQUIRED = ("name", "summary", "version", "description", "changelog",
            "author", "url", "minimumNVDAVersion", "lastTestedNVDAVersion")


def read_manifest(path: Path = MANIFEST) -> dict[str, str]:
    """The manifest as a plain dict.

    An NVDA manifest is not an INI file: it has no section header, and a value
    may open a triple quoted block.  The closing quotes are accepted either on
    a line of their own or at the end of the block's last line of text - both
    forms are in the wild, and a reader that only knows the first swallows
    every key after the block, the changelog included.
    """
    fields: dict[str, str] = {}
    key: str | None = None
    block: list[str] = []
    in_block = False
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        if in_block:
            closing = raw.rstrip()
            if closing == '"""':
                fields[key] = "\n".join(block)
                key, block, in_block = None, [], False
            elif closing.endswith('"""'):
                block.append(closing[:-3])
                fields[key] = "\n".join(block)
                key, block, in_block = None, [], False
            else:
                block.append(raw)
            continue
        stripped = raw.strip()
        if not stripped or stripped[0] in "#;":
            continue
        name, separator, value = raw.partition("=")
        if not separator:
            continue
        name, value = name.strip(), value.strip()
        if value.startswith('"""'):
            if len(value) >= 6 and value.endswith('"""'):
                fields[name] = value[3:-3]
            else:
                first = value[3:]
                key, block, in_block = name, ([first] if first else []), True
        elif len(value) >= 2 and value[0] == value[-1] == '"':
            fields[name] = value[1:-1]
        else:
            fields[name] = value
    if in_block:
        raise SystemExit("%s: the triple quoted value of %r is never closed" % (path, key))
    return fields


def asset_sha256(asset: Path) -> str:
    return hashlib.sha256(asset.read_bytes()).hexdigest()


def build(manifest: dict[str, str], asset: Path) -> dict:
    missing = [field for field in REQUIRED if not manifest.get(field)]
    if missing:
        raise SystemExit("manifest.ini is missing: %s" % ", ".join(missing))
    version = manifest["version"]
    return {
        "addonId": manifest["name"],
        "displayName": manifest["summary"],
        "description": manifest["description"],
        "homepage": manifest["url"],
        "releases": [
            {
                "version": version,
                "description": manifest["summary"],
                "changelog": manifest["changelog"],
                "minNVDAVersion": manifest["minimumNVDAVersion"],
                "lastTestedVersion": manifest["lastTestedNVDAVersion"],
                "channel": "stable",
                "URL": "%s/releases/download/v%s/%s-%s.nvda-addon"
                       % (manifest["url"], version, manifest["name"], version),
                "sha256": asset_sha256(asset),
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--asset", required=True, type=Path, help="the built .nvda-addon")
    parser.add_argument("--manifest", default=MANIFEST, type=Path)
    parser.add_argument("--output", type=Path, help="write the JSON here")
    parser.add_argument("--dry-run", action="store_true", help="print it, write nothing")
    arguments = parser.parse_args(argv)
    if not arguments.asset.is_file():
        raise SystemExit("%s: no such package" % arguments.asset)
    document = build(read_manifest(arguments.manifest), arguments.asset)
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if arguments.output and not arguments.dry_run:
        arguments.output.write_text(text, encoding="utf-8")
        print("wrote %s for version %s" % (arguments.output, document["releases"][0]["version"]))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
