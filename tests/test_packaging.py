# -*- coding: UTF-8 -*-
"""The shipped package carries the add-on only, never development files.

``build_addon.py`` decides what goes into the .nvda-addon by walking the source
tree and dropping everything ``should_exclude`` rejects.  The package used to
ship the repository test suite, the linter configuration and its cache, the
translator .po sources and the markdown manuals: none of them is read by NVDA at
runtime, and all of them inflate every download.
"""

import os
import unittest

import support

BUILD_ADDON = "build_addon.py"

# Development files that were actually inside the 9.53 package, plus the tool
# caches that only exist on a developer machine (which is when a package built
# from that working copy carried them).
DEV_ONLY_PATHS = (
    "tests/support.py",
    "tests/test_packaging.py",
    "scripts/gitnexus.sh",
    "scripts/gitnexus-lookup.sh",
    "scripts/rewrite_index_paths.py",
    "scripts/check_index_freshness.py",
    "scripts/update_translations.py",
    "scripts/addon_version.py",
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
            if entry.split("/")[0] in ("tests", "scripts", ".github", ".gitnexus")
            or entry.endswith((".po", ".pot", ".md", ".pyc"))
            or entry.split("/")[-1] in ("ruff.toml", "pyproject.toml", "README.md")
        ]
        self.assertEqual(offenders, [], "development files in the package:\n%s" % "\n".join(offenders))

    def test_the_package_is_written_in_a_stable_order(self):
        # os.walk reports whatever order the filesystem gives it. Two checkouts
        # of the same commit gave the same 422 entries in a different order, so
        # the package checksum moved while nothing in it had changed, and the
        # release guard refused a rebuild that should have been identical.
        source = (support.ROOT / BUILD_ADDON).read_text(encoding="utf-8")
        self.assertIn("sorted(name for name in sub_folders", source)
        self.assertIn("for file_name_on_disk in sorted(files)", source)

    def test_the_tooling_folders_ship_nothing(self):
        # The user gets the add-on, not the repository: scripts/ is how the work
        # on it is done, and shipping it meant every change to a tool changed
        # the package checksum without changing anything the add-on does.
        for folder in ("scripts", "tests"):
            with self.subTest(folder=folder):
                shipped = [e for e in self.entries if e.split("/")[0] == folder]
                self.assertEqual([], shipped, "%s would be shipped: %r" % (folder, shipped[:5]))
                self.assertTrue(self.exclude(folder + "/anything.py"))

    def test_package_ships_the_compiled_translations(self):
        self.assertTrue(
            any(entry.endswith("LC_MESSAGES/nvda.mo") for entry in self.entries)
        )

    def test_package_ships_the_help_file(self):
        self.assertIn("doc/en/readme.html", self.entries)


if __name__ == "__main__":
    unittest.main()
