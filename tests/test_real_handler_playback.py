# -*- coding: UTF-8 -*-
"""The real handler, on a real theme folder, with real sound files.

Every entry-point test runs against ``FakeHandler``: its ``play_theme_sound``
returns True and its config is a dict the test fills in. That is how the whole
suite stayed green while a broken ``initTranslation()`` reached a user, and it
means nothing here was checking the code that actually plays a sound.

These tests build the real ``AudioThemesHandler``, point it at a theme folder
with real WAV files on disk, and read the sound it hands to the player. Only
the audio device is a stand-in, and it refuses anything that is not a WAV
header, the way a decoder does.
"""

import importlib
import os
import struct
import tempfile
import unittest
import wave

import nvda_runtime as rt

RATE = 22050


def write_wav(path, samples=None):
    if samples is None:
        samples = [1000] * 800
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(b"".join(struct.pack("<h", value) for value in samples))


class DevicePlayer:
    """The audio device boundary: it decodes what the real player would."""

    def __init__(self):
        self.played = []
        self.decoded = []

    def make_sound_object(self, path):
        with open(path, "rb") as handle:
            head = handle.read(12)
        if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            raise ValueError("not a WAV file: %s" % os.path.basename(path))
        self.decoded.append(path)
        return {"path": path, "data": head}

    def play_file(self, path, **kwargs):
        # The real player decodes here, which is why a corrupt file fails at
        # play time rather than at scan time.
        self.make_sound_object(path)
        self.played.append((path, kwargs))


class RealHandlerCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.handler_module = importlib.import_module("globalPlugins.audiothemes.handler")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.theme_dir = os.path.join(self.tmp.name, "Default")
        os.makedirs(self.theme_dir)

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def handler(self, theme):
        """The real handler, pointed at one theme and one fake device."""
        handler = self.handler_module.AudioThemesHandler()
        handler.player = DevicePlayer()
        handler.enabled = True
        handler.active_theme = theme
        handler._current_app_name = None
        return handler

    def theme(self, files=("button.wav",)):
        for name in files:
            write_wav(os.path.join(self.theme_dir, name))
        theme = self.handler_module.AudioTheme(
            name="Default", directory=self.theme_dir, author="tester", summary=""
        )
        return theme


class TestPlayingAThemeSound(RealHandlerCase):
    def test_a_sound_in_the_theme_plays_from_the_theme_folder(self):
        theme = self.theme()
        handler = self.handler(theme)
        theme.load(handler.player)
        self.assertIn("button.wav", theme.available_files)

        self.assertTrue(handler.play_theme_sound("button"))

        played = handler.player.played
        self.assertEqual(1, len(played), "the real handler never reached the player")
        path, options = played[0]
        self.assertEqual(os.path.join(self.theme_dir, "button.wav"), path)
        # A theme sound asks for the theme path, not for the typing path: the
        # level comes from the theme volume inside the player (_compute_volume),
        # and a volume here would have made it a typing sound - angle zeroed,
        # velocity-modulated, dropped after a keystroke (see
        # tests/test_theme_sound_playback.py).
        self.assertTrue(options.get("theme_sound"), "the theme sound asked for the typing path")
        self.assertNotIn("volume", options)
        self.assertFalse(options["audio3d"])

    def test_a_sound_the_theme_does_not_carry_is_not_played(self):
        theme = self.theme()
        handler = self.handler(theme)
        theme.load(handler.player)

        self.assertFalse(handler.play_theme_sound("nosuchsound"))
        self.assertEqual([], handler.player.played)

    def test_a_disabled_handler_plays_nothing(self):
        theme = self.theme()
        handler = self.handler(theme)
        theme.load(handler.player)
        handler.enabled = False

        self.assertFalse(handler.play_theme_sound("button"))
        self.assertEqual([], handler.player.played)

    def test_a_corrupt_sound_is_reported_and_never_played(self):
        # A theme file a decoder refuses: the user must not hear a click, and
        # the handler must say False instead of raising into the caller.
        path = os.path.join(self.theme_dir, "button.wav")
        with open(path, "wb") as handle:
            handle.write(b"this is not a wav file at all")
        theme = self.handler_module.AudioTheme(
            name="Default", directory=self.theme_dir, author="tester", summary=""
        )
        handler = self.handler(theme)
        theme.load(handler.player)

        # The decoder refused it, so no sound object was built for the role.
        self.assertEqual({}, theme.sounds)
        self.assertFalse(handler.play_theme_sound("button"))
        self.assertEqual([], handler.player.played, "a corrupt file must not reach the device")


if __name__ == "__main__":
    unittest.main()
