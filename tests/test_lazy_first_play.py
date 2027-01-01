# -*- coding: UTF-8 -*-
"""The first play of a sound that has not been decoded yet must be audible.

A theme is scanned without decoding (``handler._LazySound``): the scan knows
every role and its file, and the samples arrive on first read. ``play()`` asked
whether the sound was empty *before* reading it, and the answer for a lazy sound
is always "empty" - the dict holds only its path, and materialising it produces
``raw_data``, not the ``data`` the check also looked for (processing happens in
``_ensure_processed``). So the first play of every sound the prefetch thread had
not reached yet returned in silence, with no gate recorded and nothing in the
log. The second play worked, because by then the dict had been filled.

These tests drive the real ``UnspokenPlayer`` and the real ``_LazySound`` from
the add-on against the fake NVDA runtime; only the audio device is a stand-in.
"""

import os
import shutil
import struct
import threading
import time
import unittest

import support
import nvda_runtime


def write_wav(path, frames, sample_rate=44100, channels=1, bits=16):
    block_align = channels * bits // 8
    byte_rate = sample_rate * block_align
    fmt = struct.pack("<HHIIHH", 1, channels, sample_rate, byte_rate, block_align, bits)
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", len(frames))
        + frames
    )
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", len(body)) + body)


class Device:
    """The audio device boundary: records what reached it."""

    def __init__(self):
        self.feeds = []
        self.stops = 0
        self.closed = False

    def feed(self, data):
        self.feeds.append(len(data) if hasattr(data, "__len__") else 0)

    def stop(self):
        self.stops += 1

    def close(self):
        self.closed = True


class LazyPlayCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import handler, unspoken

        self.handler_module = handler
        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_lazy_play_tmp")
        os.makedirs(self.tmp, exist_ok=True)

    def tearDown(self):
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def make_player(self, steam=None):
        unspoken = self.unspoken
        original = unspoken.steam_audio.get_steam_audio
        unspoken.steam_audio.get_steam_audio = lambda: steam
        try:
            player = unspoken.UnspokenPlayer()
        finally:
            unspoken.steam_audio.get_steam_audio = original
        player._cached_config = {
            "enable_audio_themes": True,
            "noSounds": False,
            "output_mode": "stereo",
            "UnspokenReverb": False,
            "AudioCache": True,
            "enable_ffmpeg": False,
        }
        player.use_synth_volume = False
        player.volume = 100
        player.wave_player = Device()
        player.typing_players = [Device() for _ in range(2)]
        return player

    def wait_for(self, condition, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.005)
        return condition()

    def fed(self, player, count=1):
        return self.wait_for(lambda: len(player.wave_player.feeds) >= count)

    def wav(self, name, seconds=0.0523, peak=0.9):
        path = os.path.join(self.tmp, name)
        frames = bytearray()
        for i in range(int(44100 * seconds)):
            value = int(peak * 32767 * (1 if i % 2 == 0 else -1))
            frames += struct.pack("<h", value)
        write_wav(path, bytes(frames))
        return path


class FirstPlayIsAudibleTests(LazyPlayCase):
    def test_an_undecoded_sound_plays_on_its_first_use(self):
        player = self.make_player()
        path = self.wav("first.wav")
        sound = self.handler_module._LazySound(path, player, role=9)
        self.assertNotIn("raw_data", sound, "the sound was decoded before the play")

        player.play({"name": "first", "role": 9}, sound)

        self.assertTrue(self.fed(player), "the first play of an undecoded sound was silent")
        self.assertGreater(player.wave_player.feeds[0], 0)

    def test_it_is_decoded_once_and_not_on_the_second_play(self):
        player = self.make_player()
        path = self.wav("once.wav")
        sound = self.handler_module._LazySound(path, player, role=9)
        decoded = []
        original = player.make_sound_object

        def counting(target):
            decoded.append(target)
            return original(target)

        player.make_sound_object = counting
        player.play({"name": "a", "role": 9}, sound)
        self.assertTrue(self.fed(player), "the first play was silent")
        time.sleep(0.06)
        player.play({"name": "b", "role": 9}, sound)
        self.assertTrue(
            self.fed(player, count=2), "the second play was silent"
        )
        self.assertEqual(1, len(decoded), "the sound was decoded more than once")

    def test_a_file_the_decoder_refuses_stays_silent_and_does_not_raise(self):
        player = self.make_player()
        path = os.path.join(self.tmp, "broken.wav")
        with open(path, "wb") as handle:
            handle.write(b"not a wave file at all")
        sound = self.handler_module._LazySound(path, player, role=9)

        player.play({"name": "broken", "role": 9}, sound)

        self.assertFalse(self.fed(player, count=1))
        self.assertEqual([], player.wave_player.feeds)

    def test_the_handler_path_plays_the_first_time_too(self):
        """The real route: a theme loaded lazily, played by role key."""
        player = self.make_player()
        self.wav("button.wav")
        self.wav("link.wav")
        theme = self.handler_module.AudioTheme(
            name="Lazy", directory=self.tmp, author="", summary=""
        )
        theme.load(player, lazy=True)
        self.assertIsInstance(
            theme.sounds.get(9), self.handler_module._LazySound,
            "the theme did not load lazily",
        )
        handler = self.handler_module.AudioThemesHandler.__new__(
            self.handler_module.AudioThemesHandler
        )
        handler.enabled = True
        handler.active_theme = theme
        handler.player = player
        handler._cached_config = dict(player._cached_config)
        handler._app_sound_overrides = {}
        handler._app_profiles_cache = {}
        handler._theme_cache = {}
        handler._config_lock = threading.RLock()

        handler.play({"name": "obj", "role": 9, "foreground_app": "app"}, 9)

        self.assertTrue(
            self.fed(player),
            "a theme sound played for the first time through the handler was silent",
        )


if __name__ == "__main__":
    unittest.main()
