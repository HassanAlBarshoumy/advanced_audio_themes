# -*- coding: UTF-8 -*-
"""The shipped package carries the add-on only, never development files.

``build_addon.py`` decides what goes into the .nvda-addon by walking the source
tree and dropping everything ``should_exclude`` rejects.  The package used to
ship the repository test suite, the linter configuration and its cache, the
translator .po sources and the markdown manuals: none of them is read by NVDA at
runtime, and all of them inflate every download.
"""

import hashlib
import os
import tempfile
import unittest
import zipfile

import support

BUILD_ADDON = "build_addon.py"

# Development files that were actually inside the 9.53 package, plus the tool
# caches that only exist on a developer machine (which is when a package built
# from that working copy carried them).
DEV_ONLY_PATHS = (
    "tests/support.py",
    "tests/test_packaging.py",
    "ruff.toml",
    ".ruff_cache/0.14.2/12345",
    ".pytest_cache/v/cache/lastfailed",
    ".mypy_cache/3.13/module.data.json",
    ".venv/lib/python3.13/site-packages/thing.py",
    "node_modules/pkg/index.js",
    "README.md",
    "doc/en/readme.md",
    "doc/ar/readme.md",
    "locale/en/LC_MESSAGES/nvda.po",
    "locale/de/LC_MESSAGES/nvda.pot",
    "AGENTS.md",
    "AGENTS-HISTORY.md",
    "buildVars.py",
    "pyproject.toml",
    "uv.lock",
)

# Files NVDA itself opens, or the add-on imports, and therefore must survive.
RUNTIME_PATHS = (
    "manifest.ini",
    "installTasks.py",
    "COPYING.txt",
    "doc/readme.html",
    "doc/en/readme.html",
    "doc/style.css",
    "doc/zh_CN/readme.html",
    "locale/en/LC_MESSAGES/nvda.mo",
    "locale/en/manifest.ini",
    "globalPlugins/audiothemes/__init__.py",
    "globalPlugins/audiothemes/handler.py",
    "globalPlugins/audiothemes/browserNavEngine/quickJump.py",
)


def load_build_addon():
    """Execute build_addon.py without running a build (only module level runs)."""
    path = support.ROOT / BUILD_ADDON
    namespace = {"__file__": str(path), "__name__": "build_addon_under_test"}
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), namespace)
    return namespace


class TestPackageContents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build_addon = load_build_addon()
        cls.exclude = staticmethod(cls.build_addon["should_exclude"])
        cls.entries = cls.packaged_entries()

    @classmethod
    def packaged_entries(cls):
        """The file list build() would write, without producing a package."""
        exclude_dirs = cls.build_addon["EXCLUDE_DIRS"]
        should_exclude = cls.build_addon["should_exclude"]
        entries = []
        for folder, sub_folders, files in os.walk(support.ROOT):
            sub_folders[:] = [name for name in sub_folders if name not in exclude_dirs]
            for file_name in files:
                relative = os.path.relpath(
                    os.path.join(folder, file_name), support.ROOT
                ).replace(os.sep, "/")
                if not should_exclude(relative):
                    entries.append(relative)
        return sorted(entries)

    def test_development_files_are_excluded(self):
        for path in DEV_ONLY_PATHS:
            with self.subTest(path=path):
                self.assertTrue(
                    self.exclude(path), "%s would be shipped inside the package" % path
                )

    def test_runtime_files_are_kept(self):
        for path in RUNTIME_PATHS:
            with self.subTest(path=path):
                self.assertFalse(
                    self.exclude(path), "%s is needed at runtime but excluded" % path
                )

    def test_package_has_manifest_at_its_root(self):
        self.assertIn("manifest.ini", self.entries)

    def test_package_is_not_empty(self):
        self.assertGreater(len(self.entries), 400)

    def test_package_ships_no_development_path(self):
        offenders = [
            entry
            for entry in self.entries
            if entry.split("/")[0] in ("tests",)
            or entry.endswith((".po", ".pot", ".md", ".pyc"))
            or entry.split("/")[-1] in ("ruff.toml", "pyproject.toml", "README.md")
        ]
        self.assertEqual(offenders, [], "development files in the package:\n%s" % "\n".join(offenders))

    def test_package_ships_the_compiled_translations(self):
        self.assertTrue(
            any(entry.endswith("LC_MESSAGES/nvda.mo") for entry in self.entries)
        )

    def test_package_ships_the_help_file(self):
        self.assertIn("doc/en/readme.html", self.entries)


class TestReproduciblePackage(unittest.TestCase):
    """The same sources must always produce the same bytes.

    The v10.4 release published a package with one SHA-256, and a re-run of
    release.yml on the same commit produced a different one, so the release
    guard refused to touch the published package and the run failed. Nothing in
    the package had changed: the archive carried each file's modification time
    (a fresh checkout sets that to "now") and listed the files in the order the
    filesystem happened to hand them out.
    """

    @classmethod
    def setUpClass(cls):
        cls.build_addon = load_build_addon()
        cls.make_entry = staticmethod(cls.build_addon["make_entry"])
        cls.write_package = staticmethod(cls.build_addon["write_package"])
        cls.package_entries = staticmethod(cls.build_addon["package_entries"])

    def test_every_entry_has_the_same_fixed_metadata(self):
        entry = self.make_entry("globalPlugins/audiothemes/__init__.py")
        # 1980-01-01 00:00:00: the earliest time a ZIP entry can store.
        self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
        # Recorded as Unix with mode 0644 whatever platform runs the build.
        self.assertEqual(entry.create_system, 3)
        self.assertEqual(entry.external_attr, 0o100644 << 16)
        self.assertEqual(entry.compress_type, zipfile.ZIP_LZMA)

    def test_the_package_lists_its_files_in_sorted_order(self):
        names = [name for name, _ in self.package_entries()]
        self.assertEqual(names, sorted(names))
        self.assertEqual(len(names), len(set(names)), "duplicate entry in the package")

    def test_two_builds_of_the_same_files_are_byte_identical(self):
        contents = {
            "manifest.ini": b"[addon]\nname = demo\n",
            "doc/readme.html": b"<html><body>demo</body></html>",
            "globalPlugins/demo/__init__.py": b"import globalPluginHandler\n",
        }
        packages = []
        # The same files, written twice with deliberately different modification
        # times: the second copy is what a later checkout would look like.
        for stamp in (946684800, 1735689600):
            with tempfile.TemporaryDirectory() as root:
                for name, data in contents.items():
                    path = os.path.join(root, name)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "wb") as handle:
                        handle.write(data)
                    os.utime(path, (stamp, stamp))
                output = os.path.join(root, "demo.nvda-addon")
                entries = [(name, os.path.join(root, name)) for name in sorted(contents)]
                self.write_package(output, entries)
                with open(output, "rb") as handle:
                    packages.append(hashlib.sha256(handle.read()).hexdigest())
        self.assertEqual(
            packages[0],
            packages[1],
            "the same files built twice produced two different packages",
        )

    def test_the_archive_keeps_the_order_it_is_given(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "b.txt")
            with open(path, "wb") as handle:
                handle.write(b"b")
            output = os.path.join(root, "demo.nvda-addon")
            self.write_package(output, [("z/b.txt", path), ("a.txt", path)])
            with zipfile.ZipFile(output) as package:
                self.assertEqual(package.namelist(), ["z/b.txt", "a.txt"])


if __name__ == "__main__":
    unittest.main()
