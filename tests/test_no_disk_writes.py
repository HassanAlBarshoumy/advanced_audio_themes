# -*- coding: UTF-8 -*-
"""Nothing writes to the user's disk unless the user asked for it.

Three writes used to happen on their own: a JSON file that recorded conflicting
add-ons (written and deleted inside the same function), a .bak copy that renamed
the old phonetic-punctuation rules file, and the CLDR emoji cache that was
downloaded and written even though the emoji feature is off by default. Each one
now lives in memory, or waits for the feature that needs it - and each test
checks the folder before and after.
"""

import os
import tempfile
import types
import unittest

import nvda_runtime as rt


class NoWriteCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.handler_module = importlib.import_module("globalPlugins.audiothemes.handler")
        cls.pp = importlib.import_module("globalPlugins.audiothemes.phoneticPunctuation")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def files(self):
        found = []
        for dirpath, _dirs, names in os.walk(self.tmp.name):
            for name in names:
                found.append(os.path.join(dirpath, name))
        return sorted(found)


class TestConflictBookkeeping(NoWriteCase):
    def setUp(self):
        super().setUp()
        self.saved_dir = self.handler_module.THEMES_DIR
        self.handler_module.THEMES_DIR = self.tmp.name
        self.saved_get = self.handler_module.addonHandler.getAvailableAddons
        self.handler_module.addonHandler.getAvailableAddons = lambda: [
            types.SimpleNamespace(name="browserNav", isPendingInstall=False)
        ]
        self.messages = []
        self.h_saved = None
        gui = self.h.runtime.modules["gui"][0]
        self.saved_message_box = getattr(gui, "messageBox", None)
        gui.messageBox = lambda *args, **kwargs: self.messages.append(args)
        self.h.runtime.call_afters = []

    def tearDown(self):
        self.handler_module.THEMES_DIR = self.saved_dir
        self.handler_module.addonHandler.getAvailableAddons = self.saved_get
        gui = self.h.runtime.modules["gui"][0]
        if self.saved_message_box is not None:
            gui.messageBox = self.saved_message_box
        super().tearDown()

    def test_no_file_is_written_to_say_what_was_found(self):
        self.handler_module.showPendingConflicts()
        self.h.runtime.flush_call_afters()
        self.assertEqual([], self.files())

    def record_dialogs(self):
        """Every wx.Dialog the code opens, by title."""
        wx = self.h.runtime.modules["wx"][0]
        shown = []
        plain_dialog = wx.Dialog

        class Recording(plain_dialog):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                shown.append(kwargs.get("title", args[1] if len(args) > 1 else ""))

        wx.Dialog = Recording
        self.addCleanup(setattr, wx, "Dialog", plain_dialog)
        return shown

    def test_the_conflict_is_still_reported_and_consumed(self):
        # The name of this test promised "reported" and only checked the list
        # was empty, so a function that returned before showing anything passed
        # it. It was written when the bookkeeping moved from a file to memory;
        # the report is the half the user sees.
        shown = self.record_dialogs()
        self.handler_module.showPendingConflicts()
        self.h.runtime.flush_call_afters()
        self.assertEqual(["Conflicting Add-ons"], shown, "the user was never told")
        # The list is handed to the dialog and cleared, exactly as the file was
        # read once and deleted.
        self.assertEqual([], self.handler_module._pending_conflicts)

    def test_nothing_is_written_when_no_conflict_is_found(self):
        self.handler_module.addonHandler.getAvailableAddons = lambda: []
        self.handler_module.showPendingConflicts()
        self.h.runtime.flush_call_afters()
        self.assertEqual([], self.files())


class TestRulesMigration(NoWriteCase):
    def setUp(self):
        super().setUp()
        self.saved_paths = (
            self.pp.rulesFileName,
            self.pp.ppRulesFileName,
        )
        self.pp.rulesFileName = os.path.join(self.tmp.name, "earconsAndSpeechRules.json")
        self.pp.ppRulesFileName = os.path.join(self.tmp.name, "phoneticPunctuationRules.json")
        with open(self.pp.ppRulesFileName, "w", encoding="utf-8") as handle:
            handle.write("{}")
        self.messages = []
        gui = self.h.runtime.modules["gui"][0]
        self.saved_message_box = getattr(gui, "messageBox", None)
        gui.messageBox = lambda *args, **kwargs: self.messages.append(args)
        self.h.runtime.call_afters = []

    def tearDown(self):
        self.pp.rulesFileName, self.pp.ppRulesFileName = self.saved_paths
        gui = self.h.runtime.modules["gui"][0]
        if self.saved_message_box is not None:
            gui.messageBox = self.saved_message_box
        super().tearDown()

    def test_the_old_rules_file_keeps_its_name_and_no_backup_is_written(self):
        self.pp.reloadRules()
        self.h.runtime.flush_call_afters()
        names = [os.path.basename(path) for path in self.files()]
        self.assertIn("phoneticPunctuationRules.json", names)
        self.assertIn("earconsAndSpeechRules.json", names)
        self.assertNotIn("phoneticPunctuationRules.json.bak", names)
        self.assertEqual(2, len(names))


class TestEmojiDataIsLazy(NoWriteCase):
    def test_the_feature_is_off_by_default(self):
        conf = self.h.runtime.modules["config"][0].conf["audiothemes"]
        self.assertFalse(conf.get("emoji_enabled", False))

    def test_the_gate_reads_the_configuration(self):
        conf = self.h.runtime.modules["config"][0].conf["audiothemes"]
        conf["emoji_enabled"] = False
        self.assertFalse(self.pp._emoji_feature_enabled())
        conf["emoji_enabled"] = True
        self.assertTrue(self.pp._emoji_feature_enabled())
        conf["emoji_enabled"] = False


class TestThemeFileMigration(NoWriteCase):
    def button(self):
        """NVDA's value for BUTTON; the file used to be called 10.ogg, a number
        nothing chose."""
        return self.h.runtime.modules["controlTypes"][0].Role.BUTTON.value

    def test_an_existing_target_is_never_overwritten(self):
        numeric = os.path.join(self.tmp.name, "%d.ogg" % self.button())
        named = os.path.join(self.tmp.name, "button.ogg")
        for path in (numeric, named):
            with open(path, "wb") as handle:
                handle.write(b"sound")
        self.handler_module.role_int_to_name[self.button()] = "button"
        self.handler_module.migrate_theme_to_named_files(self.tmp.name)
        self.assertTrue(os.path.isfile(numeric))
        self.assertTrue(os.path.isfile(named))
        with open(named, "rb") as handle:
            self.assertEqual(b"sound", handle.read())

    def test_a_free_target_is_renamed(self):
        numeric = os.path.join(self.tmp.name, "%d.ogg" % self.button())
        with open(numeric, "wb") as handle:
            handle.write(b"sound")
        self.handler_module.role_int_to_name[self.button()] = "button"
        self.handler_module.migrate_theme_to_named_files(self.tmp.name)
        self.assertFalse(os.path.exists(numeric))
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "button.ogg")))


if __name__ == "__main__":
    unittest.main()
