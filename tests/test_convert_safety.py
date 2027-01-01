# -*- coding: UTF-8 -*-
"""Converting a theme sound must never delete the user's own file.

The "Convert all theme sounds now" button passed delete_original=True, so every
sound it converted was removed from the theme folder afterwards.  The default is
now False in all three conversion functions, so no caller - present or future -
can delete a theme file without asking for it explicitly.
"""

import inspect
import os
import tempfile
import unittest

import nvda_runtime as rt


class ConvertSafetyCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.converter = importlib.import_module("globalPlugins.audiothemes.unspoken.audio_converter")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "button.ogg")
        with open(self.src, "wb") as handle:
            handle.write(b"dummy source")
        self.saved_decode = self.converter._decode_any
        self.converter._decode_any = lambda path, allow_ffmpeg=True: ([0.0] * 500, 22050, 1)

    def tearDown(self):
        self.converter._decode_any = self.saved_decode
        self.tmp.cleanup()

    def target(self):
        return os.path.join(self.tmp.name, "button.wav")


class TestDefaults(ConvertSafetyCase):
    def test_every_conversion_function_keeps_the_original_by_default(self):
        for name in ("convert_file", "convert_folder", "convert_all"):
            with self.subTest(function=name):
                signature = inspect.signature(getattr(self.converter, name))
                self.assertIs(False, signature.parameters["delete_original"].default)


class TestConversionBehaviour(ConvertSafetyCase):
    def test_a_conversion_leaves_the_original_in_place(self):
        ok, message = self.converter.convert_file(self.src, ".wav")
        self.assertTrue(ok, message)
        self.assertTrue(os.path.isfile(self.src))
        self.assertTrue(os.path.isfile(self.target()))

    def test_an_explicit_request_still_removes_it(self):
        ok, message = self.converter.convert_file(self.src, ".wav", delete_original=True)
        self.assertTrue(ok, message)
        self.assertFalse(os.path.exists(self.src))
        self.assertTrue(os.path.isfile(self.target()))

    def test_converting_a_folder_keeps_every_source(self):
        self.converter.convert_folder(self.tmp.name, ".wav")
        self.assertTrue(os.path.isfile(self.src))


if __name__ == "__main__":
    unittest.main()
