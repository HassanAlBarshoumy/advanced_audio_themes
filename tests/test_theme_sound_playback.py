# -*- coding: UTF-8 -*-
"""A theme sound requested by name is a theme sound, not a typing sound.

The audio beacon, end of document, the paragraph chime and the sentence-nav
cues are played through ``handler.play_theme_sound``, which used to hand
``play_file`` a volume.  A volume is what marks a typing sound, so those
sounds lost their angle (the spatial position never reached Steam Audio), had
their level moved by the typing velocity multiplier, were dropped entirely
when a keystroke had happened 40 ms earlier, and played on a typing player
where the next keystroke could cut them.
"""

import array
import os
import shutil
import struct
import threading
import time
import types
import unittest

import support
import nvda_runtime


def write_wav(path, seconds=0.05, rate=44100, channels=1, bits=16, peak=0.9):
    frames = bytearray()
    for i in range(int(rate * seconds)):
        value = int(peak * 32767 * (1 if i % 2 == 0 else -1))
        for _ in range(channels):
            frames += struct.pack("<h", value)
    block = channels * bits // 8
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate * block, block, bits)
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


class FakeSteam:
    """Records the angles Steam Audio is asked to position a sound at."""

    def __init__(self):
        self.initialized = True
        self.calls = []

    def initialize(self, sample_rate=44100, frame_size=1024):
        return True

    def cleanup(self):
        self.initialized = False

    def set_reverb_settings(self, **kwargs):
        return True

    def process_sound(self, buffer, angle_x, angle_y):
        self.calls.append(("process", angle_x, angle_y))
        return b"\x00\x00" * (len(buffer) * 2)

    def apply_reverb(self, buffer):
        self.calls.append(("reverb",))
        return buffer

    def angles(self):
        return [(call[1], call[2]) for call in self.calls if call[0] == "process"]


def peak_of(pcm_bytes):
    samples = array.array("h")
    samples.frombytes(pcm_bytes)
    return max((abs(value) for value in samples), default=0)


class ThemeSoundCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_theme_sound_tmp")
        os.makedirs(self.tmp, exist_ok=True)
        self.path = os.path.join(self.tmp, "beacon.wav")
        write_wav(self.path)

    def tearDown(self):
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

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
            "HRTF": True,
            "output_mode": "stereo",
            "UnspokenReverb": False,
            "AudioCache": True,
            "enable_ffmpeg": False,
        }
        player.use_synth_volume = False
        player.volume = 100
        return player

    def wait_for(self, condition, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.005)
        return condition()

    def total_feeds(self, player):
        players = [player.wave_player] + list(getattr(player, "_lane_players", []) or [])
        return sum(len(p.fed) for p in players)

    def fed_bytes(self, player):
        players = [player.wave_player] + list(getattr(player, "_lane_players", []) or [])
        for candidate in players:
            if candidate.fed:
                return candidate.lastBuffer
        return None

    # -- the fix ---------------------------------------------------------
    def test_a_theme_sound_keeps_its_angle(self):
        """The beacon's direction reaches Steam Audio instead of being zeroed."""
        steam = FakeSteam()
        player = self.make_player(steam)
        player.play_file(
            self.path, audio3d=True, angle_x=45.0, angle_y=30.0, theme_sound=True
        )
        self.assertTrue(self.wait_for(lambda: self.total_feeds(player) >= 1))
        self.assertEqual([(45.0, 30.0)], steam.angles())

    def test_a_theme_sound_is_not_dropped_after_a_keystroke(self):
        """A keystroke 20 ms earlier no longer swallows the beacon."""
        player = self.make_player()
        player._last_typing_time = time.monotonic() - 0.02
        player.play_file(self.path, audio3d=True, angle_x=10.0, theme_sound=True)
        self.assertTrue(self.wait_for(lambda: self.total_feeds(player) >= 1))
        self.assertNotEqual("typing-fast", player._last_gate)

    def test_a_theme_sound_keeps_the_theme_volume(self):
        """No typing velocity multiplier: the level is the theme volume."""
        player = self.make_player()
        player.volume = 100
        player.play_file(self.path, audio3d=False, theme_sound=True)
        self.assertTrue(self.wait_for(lambda: self.total_feeds(player) >= 1))
        fed = self.fed_bytes(player)
        self.assertIsNotNone(fed)
        source = player.make_sound_object(self.path)
        player._ensure_processed(source)
        expected = peak_of(self.unspoken._mono_to_stereo_bytes(source["data"]))
        self.assertEqual(expected, peak_of(fed))

    def test_a_theme_sound_does_not_stop_the_element_sound(self):
        """It takes a lane; the element's sound on the main player keeps going."""
        player = self.make_player()
        player.wave_player.stops = 0
        player.play_file(self.path, audio3d=False, theme_sound=True)
        self.assertTrue(self.wait_for(lambda: self.total_feeds(player) >= 1))
        self.assertEqual(0, player.wave_player.stops)

    def test_a_theme_sound_does_not_use_a_typing_player(self):
        player = self.make_player()
        player.play_file(self.path, audio3d=False, theme_sound=True)
        self.assertTrue(self.wait_for(lambda: self.total_feeds(player) >= 1))
        self.assertEqual([0] * len(player.typing_players), [len(p.fed) for p in player.typing_players])

    def test_a_typing_sound_is_unchanged(self):
        """The typing path still drops the angle and uses a typing player."""
        steam = FakeSteam()
        player = self.make_player(steam)
        player._last_typing_time = 0.0
        player.play_file(self.path, volume=20, audio3d=True, angle_x=45.0, angle_y=30.0)
        self.assertTrue(
            self.wait_for(lambda: sum(len(p.fed) for p in player.typing_players) >= 1)
        )
        self.assertEqual([], steam.angles())
        self.assertEqual(0, self.total_feeds(player))

    # -- the caller ------------------------------------------------------
    def test_play_theme_sound_asks_for_a_theme_sound(self):
        """handler.play_theme_sound no longer passes a volume."""
        from globalPlugins.audiothemes import handler

        calls = []

        class RecordingPlayer:
            def play_file(self, path, **kwargs):
                calls.append((path, kwargs))

        theme = types.SimpleNamespace(
            directory=self.tmp, available_files={"beacon.wav"}
        )
        instance = handler.AudioThemesHandler.__new__(handler.AudioThemesHandler)
        instance.enabled = True
        instance.active_theme = theme
        instance.player = RecordingPlayer()
        instance._cached_config = {"volume": 20}
        instance._app_sound_overrides = {}
        instance._current_app_name = None
        instance._config_lock = threading.Lock()
        instance._theme_cache = {}
        instance._ensure_player = lambda: instance.player
        instance._is_app_disabled_for_category = lambda category: False
        instance.get_theme_for_app = lambda app: theme

        played = instance.play_theme_sound("beacon", angle_x=45.0, angle_y=30.0)

        self.assertTrue(played)
        self.assertEqual(1, len(calls))
        _path, kwargs = calls[0]
        self.assertTrue(kwargs.get("theme_sound"))
        self.assertNotIn("volume", kwargs)
        self.assertEqual(45.0, kwargs.get("angle_x"))
        self.assertEqual(30.0, kwargs.get("angle_y"))
        self.assertTrue(kwargs.get("audio3d"))


if __name__ == "__main__":
    unittest.main()
