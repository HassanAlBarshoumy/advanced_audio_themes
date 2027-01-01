# -*- coding: UTF-8 -*-
"""The by-path play cache is bounded by memory, not only by entry count.

Every processed sound played by path (typing sounds, previews, the beacon) is
kept in an OrderedDict capped at fifty entries.  A fifty-entry cap does not
bound anything when the entries are whole sounds: a ten-second theme sound is
1.8 MB of 16-bit stereo at 44.1 kHz, so fifty of them are ninety megabytes, and
each volume step or angle adds another entry for the same file.
"""

import array
import os
import shutil
import struct
import unittest

import support
import nvda_runtime


def write_wav(path, samples, sample_rate=44100, channels=1):
    block_align = channels * 2
    fmt = struct.pack(
        "<HHIIHH", 1, channels, sample_rate, sample_rate * block_align, block_align, 16
    )
    payload = struct.pack("<%dh" % len(samples), *samples)
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", len(payload))
        + payload
    )
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", len(body)) + body)


class PlayFileCacheCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_play_file_cache_tmp")
        os.makedirs(self.tmp, exist_ok=True)
        self.path = os.path.join(self.tmp, "long.wav")
        # Two seconds of stereo: 705,600 bytes of 16-bit PCM.
        write_wav(self.path, [4000, -4000] * 88200, channels=2)
        original = unspoken.steam_audio.get_steam_audio
        unspoken.steam_audio.get_steam_audio = lambda: None
        try:
            self.player = unspoken.UnspokenPlayer()
        finally:
            unspoken.steam_audio.get_steam_audio = original
        self.player._cached_config = {
            "enable_audio_themes": True,
            "noSounds": False,
            "HRTF": True,
            "output_mode": "stereo",
            "UnspokenReverb": False,
            "AudioCache": True,
        }
        self.player.use_synth_volume = False
        self.player.volume = 100
        self._saved_bytes = unspoken.PLAY_FILE_CACHE_MAX_BYTES
        # A small cap keeps the test fast; the rule is the same one.
        unspoken.PLAY_FILE_CACHE_MAX_BYTES = 1_500_000

    def tearDown(self):
        for _player in getattr(self, "_players", []):
            try:
                _player.terminate()
            except Exception:
                pass
        self.unspoken.PLAY_FILE_CACHE_MAX_BYTES = self._saved_bytes
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def total_bytes(self):
        return sum(len(value) for value in self.player._play_file_cache.values())

    def test_the_cache_stays_under_its_byte_cap(self):
        for volume in range(60, 80):
            self.player._last_typing_time = 0.0
            self.player.play_file(self.path, volume=volume)
        self.assertGreater(len(self.player._play_file_cache), 1)
        self.assertLessEqual(
            self.total_bytes(),
            self.unspoken.PLAY_FILE_CACHE_MAX_BYTES,
            "the by-path cache grew past its byte cap",
        )

    def test_the_entry_cap_still_applies(self):
        saved = self.unspoken.PLAY_FILE_CACHE_MAX_ENTRIES
        self.unspoken.PLAY_FILE_CACHE_MAX_ENTRIES = 3
        try:
            for volume in range(60, 70):
                self.player._last_typing_time = 0.0
                self.player.play_file(self.path, volume=volume)
            self.assertLessEqual(len(self.player._play_file_cache), 3)
        finally:
            self.unspoken.PLAY_FILE_CACHE_MAX_ENTRIES = saved

    def test_a_cached_entry_is_still_served(self):
        self.player._last_typing_time = 0.0
        self.player.play_file(self.path, volume=70)
        before = len(self.player._play_file_cache)
        self.player._last_typing_time = 0.0
        self.player.play_file(self.path, volume=70)
        self.assertEqual(before, len(self.player._play_file_cache))


if __name__ == "__main__":
    unittest.main()
