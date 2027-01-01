# -*- coding: UTF-8 -*-
"""Replacing an installed theme or pack never takes the old copy with it.

The install used to delete the installed folder first and put the new copy in
its place afterwards. A full disk, a locked file or any other failure at that
point left the user with neither the new theme nor the one they had, and the
failure path then deleted what was left of the new copy as well.

The new copy is staged beside the target and swapped in, and the installed copy
is renamed aside and put back when the swap fails. These tests inject the
failure at the moment the old code had already deleted the old copy.
"""

import json
import os
import tempfile
import unittest
import zipfile

import nvda_runtime as rt

PACKAGE = "globalPlugins.audiothemes"


class ReplaceCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.handler_module = importlib.import_module(PACKAGE + ".handler")
        cls.wx = cls.h.runtime.modules["wx"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.themes = os.path.join(self.tmp.name, "themes")
        self.typing = os.path.join(self.tmp.name, "typing")
        os.makedirs(self.themes)
        os.makedirs(self.typing)
        self.saved_themes = self.handler_module.THEMES_DIR
        self.saved_typing = self.handler_module.TYPING_SOUNDS_DIR
        self.handler_module.THEMES_DIR = self.themes
        self.handler_module.TYPING_SOUNDS_DIR = self.typing
        self.handler_module.AudioThemesHandler._invalidate_themes_cache()
        self.h.runtime.message_boxes = []
        self.h.runtime.message_box_result = self.wx.YES

    def tearDown(self):
        self.handler_module.THEMES_DIR = self.saved_themes
        self.handler_module.TYPING_SOUNDS_DIR = self.saved_typing
        self.handler_module.AudioThemesHandler._invalidate_themes_cache()
        self.tmp.cleanup()

    def read(self, path):
        with open(path, "rb") as handle:
            return handle.read()

    def installed_theme(self, name="Mine", content=b"old"):
        path = os.path.join(self.themes, name)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "button.wav"), "wb") as handle:
            handle.write(content)
        return path

    def source_theme(self, name="Mine", files=None):
        path = os.path.join(self.tmp.name, "source", name)
        os.makedirs(path, exist_ok=True)
        for filename, content in (files or {"button.wav": b"new"}).items():
            with open(os.path.join(path, filename), "wb") as handle:
                handle.write(content)
        with open(os.path.join(path, "info.json"), "w", encoding="utf-8") as handle:
            json.dump({"name": name, "author": "tester", "summary": ""}, handle)
        return path

    def package(self, name="Mine", content=b"new"):
        path = os.path.join(self.tmp.name, "theme.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(
                "info.json",
                json.dumps({"name": name, "author": "tester", "summary": ""}),
            )
            archive.writestr("button.wav", content)
        return path

    def pack(self, name="PackOne", content=b"new pack sound"):
        path = os.path.join(self.tmp.name, "pack.zip")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("info.json", json.dumps({"name": name}))
            archive.writestr("key1.wav", content)
        return path

    def work_folders(self, root):
        return [name for name in os.listdir(root) if name.startswith(".")]


class TestThemePackageReplace(ReplaceCase):
    def test_a_failed_swap_keeps_the_installed_theme(self):
        """The move that puts the new package in place fails: the old stays."""
        installed = self.installed_theme()
        target = os.path.abspath(os.path.join(self.themes, "Mine"))
        real_rename = os.rename
        seen = {"first": False}

        def rename(src, dst, *args, **kwargs):
            if os.path.abspath(dst) == target and not seen["first"]:
                # The first move whose destination is the theme folder is the
                # one that would replace it. Refuse it, as a full disk does.
                seen["first"] = True
                raise OSError(28, "No space left on device")
            return real_rename(src, dst, *args, **kwargs)

        os.rename = rename
        try:
            ok = self.handler_module.AudioThemesHandler.install_audio_themePackage(
                self.package()
            )
        finally:
            os.rename = real_rename
        self.assertFalse(ok)
        self.assertEqual(b"old", self.read(os.path.join(installed, "button.wav")))
        self.assertEqual(["Mine"], sorted(os.listdir(self.themes)))

    def test_a_successful_package_replace_installs_and_cleans_up(self):
        installed = self.installed_theme()
        ok = self.handler_module.AudioThemesHandler.install_audio_themePackage(
            self.package()
        )
        self.assertTrue(ok)
        self.assertEqual(b"new", self.read(os.path.join(installed, "button.wav")))
        self.assertEqual(["Mine"], sorted(os.listdir(self.themes)))
        self.assertEqual([], self.work_folders(self.themes))


class TestThemeFolderReplace(ReplaceCase):
    def test_a_failed_copy_keeps_the_installed_theme(self):
        """The copy dies half way, as it does when the disk fills up."""
        installed = self.installed_theme()
        source = self.source_theme(
            files={"button.wav": b"new", "extra.wav": b"second file"}
        )
        handler_shutil = self.handler_module.shutil
        real_copy2 = handler_shutil.copy2
        calls = {"count": 0}

        def copy2(src, dst, *args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError(28, "No space left on device")
            return real_copy2(src, dst, *args, **kwargs)

        handler_shutil.copy2 = copy2
        try:
            ok = self.handler_module.AudioThemesHandler.install_audio_themeFolder(source)
        finally:
            handler_shutil.copy2 = real_copy2
        self.assertFalse(ok)
        self.assertEqual(b"old", self.read(os.path.join(installed, "button.wav")))
        self.assertEqual(["Mine"], sorted(os.listdir(self.themes)))

    def test_a_successful_folder_replace_installs_and_cleans_up(self):
        installed = self.installed_theme()
        ok = self.handler_module.AudioThemesHandler.install_audio_themeFolder(
            self.source_theme()
        )
        self.assertTrue(ok)
        self.assertEqual(b"new", self.read(os.path.join(installed, "button.wav")))
        self.assertEqual(["Mine"], sorted(os.listdir(self.themes)))
        self.assertEqual([], self.work_folders(self.themes))


class TestTypingPackReplace(ReplaceCase):
    def installed_pack(self):
        path = os.path.join(self.typing, "PackOne")
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "key1.wav"), "wb") as handle:
            handle.write(b"old pack sound")
        return path

    def test_a_failed_extract_keeps_the_installed_pack(self):
        installed = self.installed_pack()
        handler_module = self.handler_module
        real_extract = handler_module.safe_extract_archive

        def extract(pack, dest_dir, *args, **kwargs):
            # Write one file, then fail the way a full disk does: the old code
            # had already deleted the installed pack at this point.
            with open(os.path.join(dest_dir, "key1.wav"), "wb") as handle:
                handle.write(b"half a pack")
            raise OSError(28, "No space left on device")

        handler_module.safe_extract_archive = extract
        try:
            ok = handler_module.AudioThemesHandler.install_typing_soundPackage(
                self.pack()
            )
        finally:
            handler_module.safe_extract_archive = real_extract
        self.assertFalse(ok)
        self.assertEqual(
            b"old pack sound", self.read(os.path.join(installed, "key1.wav"))
        )
        self.assertEqual(["PackOne"], sorted(os.listdir(self.typing)))
        self.assertEqual([], self.work_folders(self.typing))


class TestWorkFoldersStayHidden(ReplaceCase):
    def test_a_leftover_work_folder_is_not_listed_as_a_theme(self):
        self.installed_theme()
        os.makedirs(os.path.join(self.themes, ".replaced-0123abcd"))
        self.handler_module.AudioThemesHandler._invalidate_themes_cache()
        names = [
            theme.folder
            for theme in self.handler_module.AudioThemesHandler.get_installed_themes()
        ]
        self.assertEqual(["Mine"], names)

    def test_a_leftover_work_folder_is_not_listed_as_a_pack(self):
        os.makedirs(os.path.join(self.typing, ".staging-0123abcd"))
        os.makedirs(os.path.join(self.typing, "PackOne"))
        self.assertEqual(
            ["PackOne"],
            self.handler_module.list_typing_sound_packs((self.typing,)),
        )


if __name__ == "__main__":
    unittest.main()
