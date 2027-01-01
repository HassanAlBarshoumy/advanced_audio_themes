# -*- coding: UTF-8 -*-
"""Converting a theme's sounds writes to disk, so it is off by default.

A sound in a format this build cannot decode natively (m4a, aac, opus, wma,
mp2, ac3) used to be converted into WAV or FLAC files inside every theme folder
on startup: new files written, and the original removed. That is the heaviest
thing the add-on did to a disk, and it ran whether or not the user wanted it.

Playback never needed it: a non-native file is decoded in memory. The
conversion is now an explicit option, off by default, and when it is turned on
it converts without deleting the user's own file.
"""

import importlib
import os
import tempfile
import types
import unittest

import nvda_runtime as rt


class ConvertCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.handler_module = importlib.import_module("globalPlugins.audiothemes.handler")
        cls.converter = importlib.import_module("globalPlugins.audiothemes.unspoken.audio_converter")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.handler = self.h.handler
        self.handler._cached_config = dict(self.h.config_defaults)
        self.handler._auto_convert_non_native = types.MethodType(
            self.handler_module.AudioThemesHandler._auto_convert_non_native, self.handler
        )
        self.tmp = tempfile.TemporaryDirectory()
        self.themes_dir = os.path.join(self.tmp.name, "themes")
        theme = os.path.join(self.themes_dir, "Default")
        os.makedirs(theme)
        self.sound = os.path.join(theme, "button.m4a")
        with open(self.sound, "wb") as handle:
            handle.write(b"not really audio")
        self.saved_themes_dir = self.handler_module.THEMES_DIR
        self.handler_module.THEMES_DIR = self.themes_dir
        self.calls = []
        self.saved_convert_all = self.converter.convert_all
        self.converter.convert_all = self.record

    def tearDown(self):
        self.converter.convert_all = self.saved_convert_all
        self.handler_module.THEMES_DIR = self.saved_themes_dir
        self.tmp.cleanup()

    def record(self, roots, **kwargs):
        self.calls.append((list(roots), kwargs))
        return (0, 0, 0, [])

    def files(self):
        found = []
        for dirpath, _dirs, names in os.walk(self.themes_dir):
            for name in names:
                found.append(os.path.join(dirpath, name))
        return sorted(found)


class TestDefaultIsOff(ConvertCase):
    def test_the_shipped_default_is_off(self):
        self.assertFalse(self.h.config_defaults["auto_convert_non_native"])

    def test_nothing_is_converted_and_nothing_is_written(self):
        before = self.files()
        self.handler._auto_convert_non_native()
        self.assertEqual([], self.calls)
        self.assertEqual(before, self.files())

    def test_the_option_is_read_from_the_cached_configuration(self):
        self.assertFalse(self.handler._cached_config["auto_convert_non_native"])


class TestTheStrongOptionStillWorks(ConvertCase):
    def test_turning_it_on_converts_the_theme_folders(self):
        self.handler._cached_config["auto_convert_non_native"] = True
        self.handler._auto_convert_non_native()
        self.assertEqual(1, len(self.calls))
        self.assertEqual([self.themes_dir], self.calls[0][0])

    def test_a_conversion_never_deletes_the_original_file(self):
        self.handler._cached_config["auto_convert_non_native"] = True
        self.handler._auto_convert_non_native()
        self.assertIs(False, self.calls[0][1]["delete_original"])
        self.assertTrue(os.path.isfile(self.sound))

    def test_the_target_format_comes_from_the_configuration(self):
        self.handler._cached_config["auto_convert_non_native"] = True
        self.handler._cached_config["convert_target"] = "flac"
        self.handler._auto_convert_non_native()
        self.assertEqual("flac", self.calls[0][1]["target_ext"])

    def test_an_unknown_target_falls_back_to_wav(self):
        self.handler._cached_config["auto_convert_non_native"] = True
        self.handler._cached_config["convert_target"] = "mp3"
        self.handler._auto_convert_non_native()
        self.assertEqual("wav", self.calls[0][1]["target_ext"])


class TestPlaybackWithoutConverting(ConvertCase):
    """A non-native sound still plays, decoded in memory, with nothing written."""

    def setUp(self):
        super().setUp()
        self.unspoken = importlib.import_module("globalPlugins.audiothemes.unspoken")
        self.ffmpeg = importlib.import_module("globalPlugins.audiothemes.unspoken.ffmpeg_utils")
        self.player = object.__new__(self.unspoken.UnspokenPlayer)
        self.player._cached_config = {"AudioCache": False, "enable_ffmpeg": True}
        self.decoded = []
        self.saved_decode = self.ffmpeg.decode_with_ffmpeg

        def fake_decode(path):
            self.decoded.append(path)
            return ([0.0] * 100, 22050, 1)

        self.ffmpeg.decode_with_ffmpeg = fake_decode

    def tearDown(self):
        self.ffmpeg.decode_with_ffmpeg = self.saved_decode
        self.unspoken.sounds.pop(self.sound, None)
        super().tearDown()

    def test_a_non_native_sound_is_decoded_in_memory(self):
        before = self.files()
        sound = self.player.make_sound_object(self.sound)
        self.assertEqual([self.sound], self.decoded)
        self.assertEqual(self.sound, sound["path"])
        self.assertEqual(before, self.files())


if __name__ == "__main__":
    unittest.main()
