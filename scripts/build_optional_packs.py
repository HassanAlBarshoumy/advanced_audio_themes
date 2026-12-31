# -*- coding: UTF-8 -*-
"""Build the downloadable pack archives and the manifest the add-on reads.

This script never builds the add-on. It turns ``packs-src/<pack>/`` (lossless
FLAC sources, one folder per pack) into the three quality archives a user can
download, and writes ``packs.json`` with each archive's URL, size and SHA-256.

The archives are deliberately reproducible: entries are sorted and stamped
with a fixed date, so rebuilding the same sources gives the same bytes and the
same checksum, and an already published pack never has to be replaced.

Usage (from the repository root):

    python scripts/build_optional_packs.py --out dist/packs \
        --base-url https://github.com/<owner>/<repo>/releases/download/packs-v1

``--base-url`` is the address the archives will be published at. It is a
required argument on purpose: the manifest must never carry a link nobody has
published. Publish the files first, then commit the generated ``packs.json``
where the add-on reads it (see optional_packs.DEFAULT_MANIFEST_URL).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = os.path.join(ROOT, "packs-src")
CATALOG = os.path.join(ROOT, "globalPlugins", "audiothemes", "optional_packs.json")

# The same quality keys the add-on uses, with the Vorbis quality ffmpeg needs.
# "lossless" keeps the FLAC source untouched.
QUALITY_ENCODERS = {
    "lossless": None,
    "high": ["-c:a", "libvorbis", "-q:a", "6"],
    "small": ["-c:a", "libvorbis", "-q:a", "4"],
}
QUALITY_EXTENSIONS = {"lossless": ".flac", "high": ".ogg", "small": ".ogg"}
FIXED_DATE = (1980, 1, 1, 0, 0, 0)


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def catalog_packs() -> list[dict]:
    with open(CATALOG, encoding="utf-8") as handle:
        return json.load(handle).get("packs") or []


def encoded_files(source_dir: str, quality: str, work_dir: str) -> dict[str, str]:
    """{archive path: file on disk} for one pack at one quality."""
    encoder = QUALITY_ENCODERS[quality]
    extension = QUALITY_EXTENSIONS[quality]
    result = {}
    for name in sorted(os.listdir(source_dir)):
        source = os.path.join(source_dir, name)
        if not os.path.isfile(source):
            continue
        stem, ext = os.path.splitext(name)
        if ext.lower() != ".flac":
            result[name] = source
            continue
        if encoder is None:
            result[name] = source
            continue
        target = os.path.join(work_dir, stem + extension)
        subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", source] + encoder + [target],
            check=True,
        )
        result[stem + extension] = target
    return result


def write_archive(pack: dict, quality: str, files: dict[str, str], out_path: str) -> int:
    """Write one reproducible zip and return its size on disk."""
    folder = pack.get("folder") or pack["id"]
    prefix = ""
    if pack.get("kind") == "browsernav":
        prefix = "browsernav/"
    entries = sorted(files)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in entries:
            info = zipfile.ZipInfo(prefix + folder + "/" + name, date_time=FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(files[name], "rb") as handle:
                archive.writestr(info, handle.read())
    return os.path.getsize(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=os.path.join(ROOT, "dist", "packs"))
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--only", default="", help="comma separated pack ids")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    if not base_url.lower().startswith("https://"):
        print("--base-url must be an https address", file=sys.stderr)
        return 2
    wanted = {item.strip() for item in args.only.split(",") if item.strip()}
    os.makedirs(args.out, exist_ok=True)
    manifest = {"version": 1, "packs": {}}
    for pack in catalog_packs():
        pack_id = pack["id"]
        if wanted and pack_id not in wanted:
            continue
        source_dir = os.path.join(SOURCES, pack_id)
        if not os.path.isdir(source_dir):
            print("missing source folder: %s" % source_dir, file=sys.stderr)
            return 1
        tiers = {}
        for quality in QUALITY_ENCODERS:
            with tempfile.TemporaryDirectory(prefix="aat-pack-") as work_dir:
                files = encoded_files(source_dir, quality, work_dir)
                name = "%s-%s.zip" % (pack_id, quality)
                path = os.path.join(args.out, name)
                size = write_archive(pack, quality, files, path)
                tiers[quality] = {
                    "url": "%s/%s" % (base_url, name),
                    "size": size,
                    "sha256": sha256_of(path),
                    "files": len(files),
                }
                print("%-28s %-9s %8d bytes  %s" % (name, quality, size, tiers[quality]["sha256"]))
        manifest["packs"][pack_id] = tiers
    manifest_path = os.path.join(args.out, "packs.json")
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print("\nwrote %s" % manifest_path)
    print("upload every .zip to the release, then commit this packs.json to the store repository.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
