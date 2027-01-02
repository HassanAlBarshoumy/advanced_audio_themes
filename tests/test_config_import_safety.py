# -*- coding: UTF-8 -*-
"""Importing a configuration never replaces the user's rules with a broken file.

The import wrote the package's earconsAndSpeechRules.json straight over the
user's file, before anything had checked that it was a rules list: a damaged
package, or one from an older version, wiped the rules that worked and only
then reported that the import had failed.

The rules are validated first, the file that is there is kept as a .backup, and
the new bytes are written beside it and swapped in, so a failed write leaves
the original exactly as it was.
"""

import importlib
import json
import os
import tempfile
import unittest
import zipfile

import nvda_runtime as rt

PACKAGE = "globalPlugins.audiothemes"


class ImportCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness()
        cls.h.__enter__()
        cls.settings = importlib.import_module(PACKAGE + ".settings")
        cls.phonetic = importlib.import_module(PACKAGE + ".phoneticPunctuation")
        cls.wx = cls.h.runtime.modules["wx"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rules = os.path.join(self.tmp.name, "earconsAndSpeechRules.json")
        self.good = json.dumps([{"type": "text", "pattern": "x"}]).encode("utf-8")
        with open(self.rules, "wb") as handle:
            handle.write(self.good)
        self.saved_rules_name = self.phonetic.rulesFileName
        self.phonetic.rulesFileName = self.rules
        self.h.runtime.message_boxes = []

    def tearDown(self):
        self.phonetic.rulesFileName = self.saved_rules_name
        self.tmp.cleanup()

    def read(self, path):
        with open(path, "rb") as handle:
            return handle.read()


class TestRulesFileWrite(ImportCase):
    def test_a_damaged_rules_file_is_refused_and_the_old_one_stays(self):
        with self.assertRaises(ValueError):
            self.settings._replace_rules_file_from_package(
                b'[{"type": "text", ', self.rules
            )
        self.assertEqual(self.good, self.read(self.rules))
        self.assertFalse(os.path.exists(self.rules + ".backup"))
        self.assertFalse(os.path.exists(self.rules + ".tmp-import"))

    def test_a_file_that_is_not_a_rules_list_is_refused(self):
        with self.assertRaises(ValueError):
            self.settings._replace_rules_file_from_package(b'{"rules": []}', self.rules)
        self.assertEqual(self.good, self.read(self.rules))

    def test_a_valid_rules_file_replaces_and_keeps_a_backup(self):
        new = json.dumps([{"type": "text", "pattern": "y"}]).encode("utf-8")
        self.settings._replace_rules_file_from_package(new, self.rules)
        self.assertEqual(new, self.read(self.rules))
        self.assertEqual(self.good, self.read(self.rules + ".backup"))
        self.assertFalse(os.path.exists(self.rules + ".tmp-import"))

    def test_a_failed_write_leaves_the_old_rules_in_place(self):
        new = json.dumps([{"type": "text", "pattern": "y"}]).encode("utf-8")
        real_replace = os.replace

        def replace(src, dst, *args, **kwargs):
            raise OSError(28, "No space left on device")

        os.replace = replace
        try:
            with self.assertRaises(OSError):
                self.settings._replace_rules_file_from_package(new, self.rules)
        finally:
            os.replace = real_replace
        self.assertEqual(self.good, self.read(self.rules))
        self.assertFalse(os.path.exists(self.rules + ".tmp-import"))


class TestConfigImportPath(ImportCase):
    """The real import entry point, driven through its file dialog."""

    def package(self, rules_bytes):
        path = os.path.join(self.tmp.name, "config.atcfg")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("earconsAndSpeechRules.json", rules_bytes)
        return path

    def import_package(self, path):
        panel = self.settings.AudioThemesSettingsPanel(None)
        fake_wx = self.settings.wx
        saved_dialog = getattr(fake_wx, "FileDialog", None)

        class FakeFileDialog:
            def __init__(self, *args, **kwargs):
                pass

            def ShowModal(self):
                return fake_wx.ID_OK

            def GetPath(self):
                return path

            def Destroy(self):
                pass

        fake_wx.FileDialog = FakeFileDialog
        try:
            panel.onImportConfig(None)
        finally:
            if saved_dialog is None:
                del fake_wx.FileDialog
            else:
                fake_wx.FileDialog = saved_dialog
        return panel

    def test_importing_a_package_with_damaged_rules_keeps_the_users_rules(self):
        self.import_package(self.package(b'[{"type": "text", '))
        self.assertEqual(self.good, self.read(self.rules))
        messages = [entry[0] for entry in self.h.runtime.message_boxes]
        self.assertTrue(messages, "the failed import has to say so")
        self.assertIn("valid rules list", messages[-1])

    def test_importing_a_package_with_good_rules_installs_them(self):
        new = json.dumps([{"type": "text", "pattern": "imported"}]).encode("utf-8")
        self.import_package(self.package(new))
        self.assertEqual(new, self.read(self.rules))
        self.assertEqual(self.good, self.read(self.rules + ".backup"))


if __name__ == "__main__":
    unittest.main()
