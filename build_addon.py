"""Build the NVDA add-on package (.nvda-addon).

The add-on name and version are read from ``manifest.ini`` - the same file NVDA
itself reads - so the built file name can never disagree with the manifest.

When the script runs inside GitHub Actions it also publishes ``name``,
``version``, ``filename`` and ``path`` as step outputs through ``$GITHUB_OUTPUT``.

Standing user rule: this add-on is NEVER built locally - every build happens
on GitHub Actions. The script enforces that: it refuses to run outside a
workflow job and exits with code 2.

Usage (GitHub Actions only):
    python build_addon.py
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import sys
import zipfile

sys.dont_write_bytecode = True

ADDON_DIR = os.path.dirname(os.path.abspath(__file__))
MANIFEST_PATH = os.path.join(ADDON_DIR, "manifest.ini")

# Every workflow job on GitHub Actions sets GITHUB_ACTIONS=true. Any other
# environment means someone is running the packager on their own machine,
# which the standing user rule forbids.
GITHUB_ACTIONS_ENV = "GITHUB_ACTIONS"

LOCAL_BUILD_REFUSAL = (
	"Refusing to build locally: this add-on is built on GitHub Actions only "
	"(standing user rule - no local builds, now or in the future).\n"
	"  Build    : gh workflow run build.yml\n"
	"  Download : gh run download <run-id> -n advanced_audio_themes-<version>\n"
	"  Release  : gh workflow run release.yml -f version=<x.y>"
)


class LocalBuildRefused(Exception):
	"""Raised when the packager is invoked outside GitHub Actions."""


def enforce_ci_only_build() -> None:
	"""Abort unless running inside a GitHub Actions workflow job.

	There is deliberately no local override: the user wants every build of
	this add-on produced on GitHub, never on this machine.
	"""
	if os.environ.get(GITHUB_ACTIONS_ENV) == "true":
		return
	raise LocalBuildRefused(LOCAL_BUILD_REFUSAL)

# Development-only files and folders: never shipped inside the package.
# ".gitnexus" is a local code-intelligence index (hundreds of MB of cache) and
# ".claude" holds the agent skill notes; neither is read by the add-on at
# runtime, and both are git-ignored, so they must never inflate the package.
# "tests" is the repository test suite: NVDA never imports it, and it must not
# travel inside an installed add-on. The tool caches below are created by ruff,
# pytest, mypy and virtualenvs on a developer machine; they are git-ignored, so
# they only exist locally - which is exactly when they used to slip into a
# package built from that working copy.
EXCLUDE_DIRS = {
	".git",
	".github",
	".gitnexus",
	".claude",
	".idea",
	".mypy_cache",
	".pytest_cache",
	".ruff_cache",
	".venv",
	".vscode",
	"__pycache__",
	"build",
	"dist",
	"htmlcov",
	"node_modules",
	"packs-src",
	"scripts",
	"tests",
}
EXCLUDE_FILES = {
	".editorconfig",
	".gitattributes",
	".gitignore",
	".gitmodules",
	".pre-commit-config.yaml",
	".python-version",
	".ruff.toml",
	"AGENTS.md",
	"AGENTS-HISTORY.md",
	"CLAUDE.md",
	"build_addon.py",
	"buildVars.py",
	"pyproject.toml",
	"requirements-dev.txt",
	"requirements.txt",
	"ruff.toml",
	"SConstruct",
	"sconstruct",
	"manifest.ini.tpl",
	"prepareDefaultConfig.py",
	"uv.lock",
}
# ".po" is the translator source; NVDA reads only the compiled ".mo". ".md" is
# the manual's source; NVDA opens "docFileName" (readme.html). ".bak" is NOT
# excluded on purpose: the theme sound sets ship files such as menubutton.bak.
EXCLUDE_SUFFIXES = (
	".coverage",
	".log",
	".md",
	".nvda-addon",
	".orig",
	".po",
	".pot",
	".pyc",
	".pyo",
	".py~",
	".rej",
	".sha256",
)

# Tracked paths that must never be packaged even when they exist on disk.
# The x86 copies of the Steam Audio engine are dead weight: NVDA has shipped
# 64-bit only since 2023.1, this add-on requires >= 2024.1, and the loader in
# unspoken/steam_audio.py always resolves lib/x64 first. Keeping the guard here
# means re-adding the binaries cannot silently put ~16 MB back into the package.
EXCLUDE_PATHS = ("globalPlugins/audiothemes/unspoken/lib/x86",)

REQUIRED_MANIFEST_KEYS = ("name", "summary", "version", "author")

# A ZIP entry records the file's modification time, and a fresh ``git clone``
# sets that to the moment of the checkout. Two builds of one commit therefore
# embedded two different times and hashed differently, which is what made a
# re-run of release.yml fail against the package v10.4 had already published.
# Every entry now carries the same fixed time: 1980-01-01 00:00:00 is the
# earliest instant the format can store, and it is what the reproducible-build
# toolchains use. Sub-second precision and the local time zone are not stored
# at all, so nothing about the machine survives into the package.
FIXED_DATE_TIME = (1980, 1, 1, 0, 0, 0)

# The rest of an entry is pinned for the same reason. ``ZipFile.write`` copies
# the file's own permission bits and lets zipfile record which platform wrote
# the archive: Unix stores 0644 and marks the entry as Unix, Windows stores no
# mode at all and marks it as DOS. Both are bytes in the archive, so both are
# fixed here - a regular file, rw-r--r--, always recorded as Unix.
FIXED_CREATE_SYSTEM = 3
FIXED_EXTERNAL_ATTR = (stat.S_IFREG | 0o644) << 16


class BuildError(Exception):
	"""Raised when the package cannot be produced for a clear reason."""


def parse_manifest(path: str = MANIFEST_PATH) -> dict[str, str]:
	"""Return the top-level ``key = value`` pairs of an NVDA manifest.ini.

	Multi line values (the triple quoted ``description``) are removed first so
	their contents can never be mistaken for a key.
	"""
	with open(path, "rb") as manifest_file:
		text = manifest_file.read().decode("utf-8-sig")
	text = re.sub(r'""".*?"""', '""', text, flags=re.S)
	values: dict[str, str] = {}
	for line in text.splitlines():
		match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
		if not match:
			continue
		value = match.group(2)
		if len(value) >= 2 and value[0] == value[-1] == '"':
			value = value[1:-1]
		values.setdefault(match.group(1), value)
	return values


def addon_name_and_version() -> tuple[str, str]:
	"""Return ``(name, version)`` after validating the mandatory manifest keys."""
	values = parse_manifest()
	missing = [key for key in REQUIRED_MANIFEST_KEYS if not values.get(key)]
	if missing:
		raise BuildError("manifest.ini is missing required keys: %s" % ", ".join(missing))
	return values["name"], values["version"]


def should_exclude(relative_path: str) -> bool:
	"""Tell whether a path inside the add-on directory must stay out of the package."""
	normalised_path = relative_path.replace("\\", "/")
	for excluded_path in EXCLUDE_PATHS:
		if normalised_path == excluded_path or normalised_path.startswith(excluded_path + "/"):
			return True
	parts = normalised_path.split("/")
	for part in parts:
		if part in EXCLUDE_DIRS:
			return True
	file_name = parts[-1]
	if file_name in EXCLUDE_FILES:
		return True
	return file_name.endswith(EXCLUDE_SUFFIXES)


def write_github_outputs(**outputs: str) -> None:
	"""Publish step outputs when running on GitHub Actions (no-op elsewhere)."""
	output_file = os.environ.get("GITHUB_OUTPUT")
	if not output_file:
		return
	with open(output_file, "a", encoding="utf-8") as handle:
		for key, value in outputs.items():
			handle.write("%s=%s\n" % (key, value))


def package_entries() -> list[tuple[str, str]]:
	"""Return every file that belongs in the package as (name in it, path on disk).

	The list is sorted by the name inside the archive. ``os.walk`` hands folders
	and files out in whatever order the filesystem keeps them, which is not the
	same on two machines and not even on two checkouts of the same commit - and
	that order ends up in the archive, so two builds of one commit listed the
	same files in a different sequence and hashed differently.
	"""
	entries: list[tuple[str, str]] = []
	for folder, sub_folders, files in os.walk(ADDON_DIR):
		# Prune instead of filtering afterwards: ".git" can hold thousands
		# of files and we must never even walk into it.
		sub_folders[:] = [name for name in sub_folders if name not in EXCLUDE_DIRS]
		for file_name_on_disk in files:
			full_path = os.path.join(folder, file_name_on_disk)
			relative_path = os.path.relpath(full_path, ADDON_DIR)
			if should_exclude(relative_path):
				continue
			entries.append((relative_path.replace(os.sep, "/"), full_path))
	# Sorted on the name inside the archive, not on the path on disk, so the
	# order is the same whatever the platform's path separator is.
	entries.sort()
	return entries


def make_entry(archive_name: str) -> zipfile.ZipInfo:
	"""Describe one archive entry with every field that varies pinned."""
	entry = zipfile.ZipInfo(archive_name, date_time=FIXED_DATE_TIME)
	entry.compress_type = zipfile.ZIP_LZMA
	entry.create_system = FIXED_CREATE_SYSTEM
	entry.external_attr = FIXED_EXTERNAL_ATTR
	entry.internal_attr = 0
	return entry


def write_package(output_path: str, entries: list[tuple[str, str]]) -> None:
	"""Write ``entries`` into ``output_path`` as a byte-reproducible archive.

	The same entries always produce the same bytes: the order comes from the
	caller's sorted list, every entry's timestamp, mode and platform field are
	the fixed values above, and the contents are copied verbatim.
	"""
	# LZMA shrinks the package by roughly a quarter compared with deflate: the
	# bulk of the add-on is WAV audio and the Steam Audio DLL, and NVDA installs
	# add-ons with Python's zipfile module, which reads LZMA natively.
	with zipfile.ZipFile(output_path, "w", zipfile.ZIP_LZMA) as package:
		for archive_name, full_path in entries:
			with open(full_path, "rb") as source:
				with package.open(make_entry(archive_name), "w") as destination:
					shutil.copyfileobj(source, destination)


def build() -> str:
	"""Create ``<name>-<version>.nvda-addon`` next to this script."""
	enforce_ci_only_build()
	name, version = addon_name_and_version()
	file_name = "%s-%s.nvda-addon" % (name, version)
	output_path = os.path.join(ADDON_DIR, file_name)

	entries = package_entries()
	write_package(output_path, entries)

	with zipfile.ZipFile(output_path) as package:
		if "manifest.ini" not in package.namelist():
			os.remove(output_path)
			raise BuildError("the built package has no manifest.ini at its root")

	size_mb = os.path.getsize(output_path) / (1024 * 1024)
	print("Add-on  : %s %s" % (name, version))
	print("Entries : %d" % len(entries))
	print("Package : %s (%.1f MB)" % (output_path, size_mb))

	write_github_outputs(name=name, version=version, filename=file_name, path=output_path)
	return output_path


def main() -> int:
	try:
		build()
	except LocalBuildRefused as refusal:
		print(str(refusal), file=sys.stderr)
		return 2
	except BuildError as error:
		print("Build failed: %s" % error, file=sys.stderr)
		return 1
	return 0


if __name__ == "__main__":
	sys.exit(main())
