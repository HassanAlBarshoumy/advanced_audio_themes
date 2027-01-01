# -*- coding: UTF-8 -*-
"""Ideas 3 and 4 from the NavigationSounds study.

3. A corrupt file in a pack is dropped on its own and counted, and the
   operating system's leftovers are not counted as theme files at all.
4. Changing NVDA's output device mid-session rebuilds the players, instead of
   keeping the sounds on the old device until NVDA restarts.
"""

import os
import tempfile
import unittest
import zipfile

import nvda_runtime


class JunkCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        import sys

        self.handler = sys.modules["globalPlugins.audiothemes.handler"]

    def test_os_leftovers_are_recognised(self):
        for name in (
            "__MACOSX/._button.ogg",
            "theme/.DS_Store",
            "theme/Thumbs.db",
            "theme/desktop.ini",
            ".git/config",
        ):
            self.assertTrue(self.handler.is_archive_junk(name), name)

    def test_a_real_sound_is_not_junk(self):
        for name in ("theme/button.ogg", "theme/typingSounds/a.wav"):
            self.assertFalse(self.handler.is_archive_junk(name), name)

    def test_extraction_skips_them(self):
        with tempfile.TemporaryDirectory() as folder:
            pack_path = os.path.join(folder, "pack.zip")
            with zipfile.ZipFile(pack_path, "w") as pack:
                pack.writestr("theme/button.ogg", b"x")
                pack.writestr("__MACOSX/._button.ogg", b"x")
                pack.writestr("theme/.DS_Store", b"x")
            dest = os.path.join(folder, "out")
            os.makedirs(dest)
            with zipfile.ZipFile(pack_path) as pack:
                written = self.handler.safe_extract_archive(pack, dest)
        self.assertEqual(1, written, "the operating system's leftovers were extracted")


class DropCase(JunkCase):
    def decode(self, path):
        if path.endswith("bad.wav"):
            raise OSError("corrupt")
        return ([0.0], 44100, 1)

    def test_an_unreadable_file_is_moved_aside_not_deleted(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("good.ogg", "bad.wav", "notes.txt"):
                with open(os.path.join(folder, name), "wb") as handle:
                    handle.write(b"x")
            dropped = self.handler.drop_unreadable_audio(folder, decoder=self.decode)
            remaining = sorted(os.listdir(folder))
            moved = os.path.join(folder, self.handler.DROPPED_FOLDER_NAME, "bad.wav")
            kept = os.path.isfile(moved)
        self.assertEqual(["bad.wav"], dropped)
        self.assertEqual(["dropped", "good.ogg", "notes.txt"], remaining)
        self.assertTrue(kept, "the user's file was deleted instead of moved aside")

    def test_a_file_in_a_sub_folder_keeps_its_place(self):
        with tempfile.TemporaryDirectory() as folder:
            sub = os.path.join(folder, "typingSounds")
            os.makedirs(sub)
            with open(os.path.join(sub, "bad.wav"), "wb") as handle:
                handle.write(b"x")
            self.handler.drop_unreadable_audio(folder, decoder=self.decode)
            moved = os.path.join(folder, "dropped", "typingSounds", "bad.wav")
            self.assertTrue(os.path.isfile(moved), moved)

    def test_a_pack_with_nothing_wrong_drops_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "good.ogg"), "wb") as handle:
                handle.write(b"x")
            self.assertEqual([], self.handler.drop_unreadable_audio(folder, decoder=self.decode))


class DeviceCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        import sys

        self.module = sys.modules["globalPlugins.audiothemes.unspoken"]

    def player(self):
        class Stands:
            _output_device = "Speakers"
            _last_device_check = 0.0
            rebuilds = 0

            def _configured_output_device(self):
                return "Headphones"

            def create_wave_player(self):
                Stands.rebuilds += 1
                self._output_device = "Headphones"

        stands = Stands()
        stands.check_output_device = self.module.UnspokenPlayer.check_output_device.__get__(stands)
        return stands

    def test_a_device_change_rebuilds_the_players(self):
        stands = self.player()
        self.assertTrue(stands.check_output_device())
        self.assertEqual(1, stands.rebuilds)

    def test_the_same_device_does_not_rebuild(self):
        stands = self.player()
        stands._configured_output_device = lambda: "Speakers"
        self.assertFalse(stands.check_output_device())
        self.assertEqual(0, stands.rebuilds)

    def test_a_burst_of_changes_rebuilds_once(self):
        stands = self.player()
        self.assertTrue(stands.check_output_device())
        stands._configured_output_device = lambda: "Headset"
        self.assertFalse(stands.check_output_device(), "rebuilt again inside the same second")
        self.assertEqual(1, stands.rebuilds)


if __name__ == "__main__":
    unittest.main()
