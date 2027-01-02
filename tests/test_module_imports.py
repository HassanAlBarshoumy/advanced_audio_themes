# -*- coding: UTF-8 -*-
"""Every add-on module must actually import.

NVDA imports these modules at startup. A missing import, a name used before it
is bound or a broken module-level expression raises at that moment, and the
add-on never appears in the user's add-on list. The rest of the suite reads the
sources with ``ast``, so nothing ever ran them and a load-time failure could
reach a release.

This test imports each module for real, against the stand-ins in
``nvda_stubs``. A module that genuinely cannot be imported outside NVDA goes in
``EXEMPT`` with the reason; an entry there that starts importing is reported as
stale, so the list cannot quietly grow into a silencer.
"""

import importlib
import os
import sys
import tempfile
import unittest

import nvda_stubs
import support

# relative path -> why this module cannot be imported here.
EXEMPT = {
    # A one-off generator for the bundled rules file: it reads the developer's
    # own NVDA config from %USERPROFILE% and rewrites defaultEarconsAndSpeechRules.json.
    # NVDA never imports it, and its output is committed to the repository.
    "globalPlugins/audiothemes/prepareDefaultConfig.py": "developer utility, not imported by NVDA",
}

PACKAGE = "globalPlugins"


def _module_name(path):
    return ".".join(path.relative_to(support.ROOT).with_suffix("").parts)


def _addon_modules():
    return [path for path in support.python_files() if PACKAGE in path.parts]


class TestModuleImports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.added_stubs = nvda_stubs.install()
        sys.path.insert(0, str(support.ROOT))
        # One module writes a default config under a relative AppData path at
        # load time, the way it does during installation inside NVDA. Running
        # in a scratch directory lets it do its own file work for real.
        cls.previous_cwd = os.getcwd()
        cls.scratch = tempfile.TemporaryDirectory()
        os.chdir(cls.scratch.name)

    @classmethod
    def tearDownClass(cls):
        os.chdir(cls.previous_cwd)
        cls.scratch.cleanup()
        try:
            sys.path.remove(str(support.ROOT))
        except ValueError:
            pass
        nvda_stubs.uninstall(cls.added_stubs)

    def test_every_module_imports(self):
        failures = []
        for path in _addon_modules():
            # as_posix(), not str(): str(WindowsPath) uses backslashes on
            # Windows, so no key of EXEMPT would ever match there and the
            # exempt developer utility would be imported anyway - it reads the
            # developer's own %USERPROFILE%\AppData\Roaming\nvda file at load
            # time and raises FileNotFoundError on a machine without NVDA.
            relative = path.relative_to(support.ROOT).as_posix()
            if relative in EXEMPT:
                continue
            try:
                importlib.import_module(_module_name(path))
            except Exception as error:  # noqa: BLE001 - the point is the message
                failures.append("%s: %s: %s" % (relative, type(error).__name__, error))
        self.assertEqual([], failures, "modules that failed to import:\n" + "\n".join(failures))

    def test_exemptions_are_still_needed(self):
        stale = []
        for relative in EXEMPT:
            path = support.ROOT / relative
            try:
                importlib.import_module(_module_name(path))
            except Exception:  # noqa: BLE001 - still broken, so the entry is still needed
                continue
            stale.append(relative)
        self.assertEqual([], stale, "exempt modules that import fine now:\n" + "\n".join(stale))
