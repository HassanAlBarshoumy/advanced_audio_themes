# -*- coding: UTF-8 -*-
"""An import never replaces an installed theme or pack without asking.

Installing a theme or a typing pack with the same name as one already installed
used to delete the installed folder first, with no warning: the user's own
theme, or a pack they had edited, was gone. The install now asks first, names
what it is about to replace, and treats "no" (or a closed dialog) as "keep what
I have": nothing is removed and nothing is installed.
"""

import json
import os
import tempfile
import unittest
import zipfile

import nvda_runtime as rt


class InstallCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.handler_module = importlib.import_module("globalPlugins.audiothemes.handler")
        cls.wx = cls.h.runtime.modules["wx"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.themes = os.path.join(self.tmp.name, "themes")
        os.makedirs(self.themes)
        self.saved_themes_dir = self.handler_module.THEMES_DIR
        self.handler_module.THEMES_DIR = self.themes
        # These fixtures are text standing in for a wav; the drop step has its
        # own test, so it is neutralised here.
        self.handler_module.drop_unreadable_audio = lambda *a, **k: []
        self.h.runtime.message_boxes = []
        self.h.runtime.message_box_result = self.wx.NO

    def tearDown(self):
        self.handler_module.THEMES_DIR = self.saved_themes_dir
        self.tmp.cleanup()

    def answer(self, yes):
        self.h.runtime.message_box_result = self.wx.YES if yes else self.wx.NO

    def installed_theme(self, name="Mine", content="old"):
        path = os.path.join(self.themes, name)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "button.wav"), "wb") as handle:
            handle.write(content.encode("utf-8"))
        return path

    def source_theme(self, name="Mine", content="new"):
        path = os.path.join(self.tmp.name, "source", name)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "button.wav"), "wb") as handle:
            handle.write(content.encode("utf-8"))
        with open(os.path.join(path, "info.json"), "w", encoding="utf-8") as handle:
            json.dump({"name": name, "author": "tester", "summary": ""}, handle)
        return path

    def read(self, path):
        with open(path, "rb") as handle:
            return handle.read().decode("utf-8")


class TestThemeFolderInstall(InstallCase):
    def test_a_new_theme_is_installed_without_asking(self):
        ok = self.handler_module.AudioThemesHandler.install_audio_themeFolder(
            self.source_theme()
        )
        self.assertTrue(ok)
        self.assertEqual([], self.h.runtime.message_boxes)

    def test_an_existing_theme_asks_first_and_names_it(self):
        self.installed_theme()
        self.answer(yes=False)
        self.handler_module.AudioThemesHandler.install_audio_themeFolder(self.source_theme())
        self.assertEqual(1, len(self.h.runtime.message_boxes))
        message, caption, style = self.h.runtime.message_boxes[0]
        self.assertIn("Mine", message)
        self.assertTrue(caption)
        # Enter presses the default button, so the safe answer has to be it.
        self.assertTrue(
            style & self.wx.NO_DEFAULT,
            "the replace confirmation must default to No",
        )

    def test_enter_keeps_the_installed_theme(self):
        """One stray Enter must not delete the user's theme.

        ``message_box_result`` alone handed the code whatever answer the test
        chose, so a dialog that defaulted to Yes (Enter wipes the installed
        copy) passed every test in this file. Here the message box answers the
        way Enter would, from the style the code passed.
        """
        installed = self.installed_theme()
        self.h.runtime.message_box_answers_with_the_default_button = True
        ok = self.handler_module.AudioThemesHandler.install_audio_themeFolder(
            self.source_theme()
        )
        self.assertFalse(ok, "Enter on the confirmation must keep the installed copy")
        self.assertEqual("old", self.read(os.path.join(installed, "button.wav")))

    def test_a_refused_replace_keeps_every_installed_file(self):
        installed = self.installed_theme()
        self.answer(yes=False)
        ok = self.handler_module.AudioThemesHandler.install_audio_themeFolder(
            self.source_theme()
        )
        self.assertFalse(ok)
        self.assertTrue(os.path.isfile(os.path.join(installed, "button.wav")))
        self.assertEqual("old", self.read(os.path.join(installed, "button.wav")))

    def test_an_accepted_replace_installs_the_new_files(self):
        installed = self.installed_theme()
        self.answer(yes=True)
        ok = self.handler_module.AudioThemesHandler.install_audio_themeFolder(
            self.source_theme()
        )
        self.assertTrue(ok)
        self.assertEqual("new", self.read(os.path.join(installed, "button.wav")))


class TestThemePackageInstall(InstallCase):
    def package(self, name="Mine", content=b"package sound"):
        path = os.path.join(self.tmp.name, "theme.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("info.json",
                             json.dumps({"name": name, "author": "tester", "summary": ""}))
            archive.writestr("button.wav", content)
        return path

    def test_a_new_package_is_installed_without_asking(self):
        ok = self.handler_module.AudioThemesHandler.install_audio_themePackage(self.package())
        self.assertTrue(ok)
        self.assertEqual([], self.h.runtime.message_boxes)

    def test_an_existing_theme_package_asks_first(self):
        self.installed_theme()
        self.answer(yes=False)
        self.handler_module.AudioThemesHandler.install_audio_themePackage(self.package())
        self.assertEqual(1, len(self.h.runtime.message_boxes))
        _message, _caption, style = self.h.runtime.message_boxes[0]
        self.assertTrue(style & self.wx.NO_DEFAULT, "the replace confirmation must default to No")

    def test_enter_keeps_the_installed_package(self):
        installed = self.installed_theme()
        self.h.runtime.message_box_answers_with_the_default_button = True
        ok = self.handler_module.AudioThemesHandler.install_audio_themePackage(self.package())
        self.assertFalse(ok, "Enter on the confirmation must keep the installed copy")
        self.assertEqual("old", self.read(os.path.join(installed, "button.wav")))

    def test_a_refused_package_keeps_the_installed_theme(self):
        installed = self.installed_theme()
        self.answer(yes=False)
        ok = self.handler_module.AudioThemesHandler.install_audio_themePackage(self.package())
        self.assertFalse(ok)
        self.assertEqual("old", self.read(os.path.join(installed, "button.wav")))

    def test_an_accepted_package_replaces_it(self):
        installed = self.installed_theme()
        self.answer(yes=True)
        ok = self.handler_module.AudioThemesHandler.install_audio_themePackage(self.package())
        self.assertTrue(ok)
        with open(os.path.join(installed, "button.wav"), "rb") as handle:
            self.assertEqual(b"package sound", handle.read())


class TestTypingPackInstall(InstallCase):
    def pack(self, name="PackOne", content=b"pack sound"):
        path = os.path.join(self.tmp.name, "pack.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("info.json", json.dumps({"name": name}))
            archive.writestr("key1.wav", content)
        return path

    def setUp(self):
        super().setUp()
        self.typing_root = os.path.join(self.tmp.name, "typing")
        os.makedirs(self.typing_root)
        self.saved_typing = self.handler_module.TYPING_SOUNDS_DIR
        self.handler_module.TYPING_SOUNDS_DIR = self.typing_root

    def tearDown(self):
        self.handler_module.TYPING_SOUNDS_DIR = self.saved_typing
        super().tearDown()

    def installed_pack(self):
        path = os.path.join(self.typing_root, "PackOne")
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "key1.wav"), "wb") as handle:
            handle.write(b"old pack sound")
        return path

    def test_a_new_pack_is_installed_without_asking(self):
        ok = self.handler_module.AudioThemesHandler.install_typing_soundPackage(self.pack())
        self.assertTrue(ok)
        self.assertEqual([], self.h.runtime.message_boxes)

    def test_an_existing_pack_asks_first(self):
        self.installed_pack()
        self.answer(yes=False)
        self.handler_module.AudioThemesHandler.install_typing_soundPackage(self.pack())
        self.assertEqual(1, len(self.h.runtime.message_boxes))
        _message, _caption, style = self.h.runtime.message_boxes[0]
        self.assertTrue(style & self.wx.NO_DEFAULT, "the replace confirmation must default to No")

    def test_enter_keeps_the_installed_pack(self):
        installed = self.installed_pack()
        self.h.runtime.message_box_answers_with_the_default_button = True
        ok = self.handler_module.AudioThemesHandler.install_typing_soundPackage(self.pack())
        self.assertFalse(ok, "Enter on the confirmation must keep the installed pack")
        with open(os.path.join(installed, "key1.wav"), "rb") as handle:
            self.assertEqual(b"old pack sound", handle.read())

    def test_a_refused_replace_keeps_the_installed_pack(self):
        installed = self.installed_pack()
        self.answer(yes=False)
        ok = self.handler_module.AudioThemesHandler.install_typing_soundPackage(self.pack())
        self.assertFalse(ok)
        with open(os.path.join(installed, "key1.wav"), "rb") as handle:
            self.assertEqual(b"old pack sound", handle.read())

    def test_an_accepted_replace_installs_the_new_pack(self):
        installed = self.installed_pack()
        self.answer(yes=True)
        ok = self.handler_module.AudioThemesHandler.install_typing_soundPackage(self.pack())
        self.assertTrue(ok)
        with open(os.path.join(installed, "key1.wav"), "rb") as handle:
            self.assertEqual(b"pack sound", handle.read())


if __name__ == "__main__":
    unittest.main()
