# -*- coding: UTF-8 -*-
"""Only an add-on whose code is inside this package may be named.

A user's instruction after 10.23: the conflict dialog appears only for add-ons
whose code is really part of Advanced Audio Themes.  Every other installed
add-on is not mentioned at all - no dialog, no warning, no log line.  The list
is therefore gated on the engine's file and its own symbol being here, not on a
name somebody typed.
"""

import json
import os
import sys
import tempfile
import types
import unittest

import support


class BundledTableCase(unittest.TestCase):
    def setUp(self):
        # Loaded by path: the module is standard library only, and importing the
        # package would need the whole fake NVDA this file does not use.
        self.bundled = support.load_module(
            "globalPlugins/audiothemes/bundled.py", "audiothemes_bundled_table"
        )
        self.package_dir = str(support.ROOT / "globalPlugins" / "audiothemes")

    def test_every_entry_is_really_in_this_package(self):
        ids = self.bundled.bundled_ids()
        self.assertEqual(
            {"browserNav", "SentenceNav", "phoneticPunctuation"},
            set(ids),
            "an entry names an engine this package does not carry: %r" % (ids,),
        )

    def test_the_names_the_dialog_shows_come_with_the_entries(self):
        ids = self.bundled.bundled_ids()
        self.assertEqual("BrowserNav", ids["browserNav"])
        self.assertEqual("Earcons and Speech Rules", ids["phoneticPunctuation"])

    def test_an_entry_whose_engine_is_gone_stops_counting(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual({}, self.bundled.bundled_ids(empty))

    def test_a_file_without_the_engine_symbol_does_not_count(self):
        with tempfile.TemporaryDirectory() as scratch:
            os.makedirs(os.path.join(scratch, "browserNavEngine"))
            with open(os.path.join(scratch, "browserNavEngine", "__init__.py"), "w") as handle:
                handle.write("# nothing of BrowserNav here\n")
            self.assertEqual({}, self.bundled.bundled_ids(scratch))

    def test_an_add_on_this_package_does_not_carry_is_never_named(self):
        ids = set(self.bundled.bundled_ids())
        for name in (
            "WorldVoice",
            "NVDAExtensionGlobalPlugin",
            "translate",
            "navSounds",
            "audiothemes",
            "audio_themes_NG",
            "instantTranslate",
        ):
            self.assertNotIn(name, ids, "%s would be announced without its code being here" % name)


class FakeAddon:
    def __init__(self, name):
        self.name = name


class InstallTasksCase(unittest.TestCase):
    """installTasks reaches the same table, from the files it ships."""

    @classmethod
    def setUpClass(cls):
        # load_module installs its stubs in sys.modules; a test file that leaves
        # them there breaks whatever runs next.
        cls.saved_modules = {
            name: sys.modules.get(name)
            for name in ("globalVars", "addonHandler", "config", "logHandler", "audiothemes_install_tasks_bundled")
        }
        cls.root = tempfile.TemporaryDirectory()
        cls.config_path = os.path.join(cls.root.name, "nvda")
        os.makedirs(cls.config_path)
        cls.log = support.StubLog()
        cls.tasks = support.load_module(
            "installTasks.py",
            "audiothemes_install_tasks_bundled",
            stubs={
                "globalVars": {"appArgs": types.SimpleNamespace(configPath=cls.config_path)},
                "addonHandler": {
                    "initTranslation": lambda: None,
                    "getAvailableAddons": lambda: [],
                },
                "config": {"conf": types.SimpleNamespace(profiles=[{}], save=lambda: None)},
                "logHandler": {"log": cls.log},
            },
            force_stubs=True,
        )

    @classmethod
    def tearDownClass(cls):
        for name, module in cls.saved_modules.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
        cls.root.cleanup()

    def conflict_file(self):
        return os.path.join(self.config_path, "audio-themes", ".pending_conflict.json")

    def run_check(self, *names):
        if os.path.isfile(self.conflict_file()):
            os.remove(self.conflict_file())
        self.tasks.addonHandler.getAvailableAddons = lambda: [FakeAddon(name) for name in names]
        self.tasks._checkConflictingAddons()
        if not os.path.isfile(self.conflict_file()):
            return None
        with open(self.conflict_file()) as handle:
            return json.load(handle)

    def test_install_tasks_uses_the_same_table(self):
        self.assertEqual(
            {"browserNav", "SentenceNav", "phoneticPunctuation"},
            set(self.tasks._bundledIds()),
        )

    def test_only_a_bundled_add_on_is_recorded(self):
        self.assertEqual(
            ["browserNav"],
            self.run_check("browserNav", "NVDAExtensionGlobalPlugin", "WorldVoice", "translate"),
        )

    def test_a_non_bundled_add_on_records_nothing_at_all(self):
        for name in ("NVDAExtensionGlobalPlugin", "translate", "WorldVoice", "navSounds", "audio_themes_NG"):
            self.assertIsNone(self.run_check(name), "%s was reported" % name)

    def test_no_add_on_is_named_in_the_log(self):
        self.run_check("NVDAExtensionGlobalPlugin", "translate", "WorldVoice")
        named = [
            text
            for level, text in self.log.messages
            if level in ("warning", "error")
            and any(name in text for name in ("NVDAExtensionGlobalPlugin", "translate", "WorldVoice"))
        ]
        self.assertEqual([], named, "installTasks named an add-on it does not carry: %r" % (named,))

    def test_install_tasks_keeps_no_list_of_its_own(self):
        text = support.read_text("installTasks.py")
        for name in ("WorldVoice", "NVDAExtensionGlobalPlugin", "translate", "navSounds", "shared_ids"):
            self.assertNotIn(name, text, "installTasks still carries its own list of add-on names")


if __name__ == "__main__":
    unittest.main()
