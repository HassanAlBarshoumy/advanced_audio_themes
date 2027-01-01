# -*- coding: UTF-8 -*-
"""Decoded audio stays in RAM, under a byte cap, and is never written to disk.

A session that visits many themes used to keep every decoded sound forever (a
count cap of 256 entries says nothing about bytes: 256 long sounds is a lot of
RAM). The cache is now capped by bytes with least-recently-used eviction, and a
sound that is evicted is decoded again from its own file the next time it is
needed - the file is the source of truth, and nothing is written anywhere.
"""

import array
import importlib
import os
import tempfile
import unittest

import nvda_runtime as rt

ONE_MB = 1024 * 1024


class CapCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.unspoken = importlib.import_module("globalPlugins.audiothemes.unspoken")
        cls.wav_decode = importlib.import_module("globalPlugins.audiothemes.unspoken.wav_decode")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.decodes = []
        self.saved_decode = self.wav_decode.decode_wav_to_float
        self.wav_decode.decode_wav_to_float = self.decode
        self.saved_cap = self.unspoken.SOUNDS_CACHE_MAX_BYTES
        with self.unspoken.sounds_lock:
            self.unspoken.sounds.clear()
        self.player = object.__new__(self.unspoken.UnspokenPlayer)
        self.player._cached_config = {"AudioCache": True, "enable_ffmpeg": False}

    def tearDown(self):
        self.wav_decode.decode_wav_to_float = self.saved_decode
        self.unspoken.SOUNDS_CACHE_MAX_BYTES = self.saved_cap
        with self.unspoken.sounds_lock:
            self.unspoken.sounds.clear()
        self.tmp.cleanup()

    def decode(self, path):
        self.decodes.append(os.path.basename(path))
        # 1 MB of float32 per sound.
        return (array.array("f", [0.0] * (ONE_MB // 4)), 22050, 1)

    def make(self, name):
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as handle:
            handle.write(b"dummy")
        return self.player.make_sound_object(path)

    def files(self):
        return sorted(os.listdir(self.tmp.name))


class TestSoundsCache(CapCase):
    def test_the_cap_is_in_bytes_and_keeps_the_cache_under_it(self):
        self.unspoken.SOUNDS_CACHE_MAX_BYTES = 3 * ONE_MB
        for name in ("a.wav", "b.wav", "c.wav", "d.wav", "e.wav"):
            self.make(name)
        total = sum(self.unspoken._entry_bytes(sound) for sound in self.unspoken.sounds.values())
        self.assertLessEqual(total, 3 * ONE_MB)
        # 1 MB of float32 per sound is slightly more than a megabyte of buffer,
        # so three of them do not fit under a three megabyte cap.
        self.assertGreaterEqual(len(self.unspoken.sounds), 2)

    def test_the_newest_sound_is_never_evicted(self):
        self.unspoken.SOUNDS_CACHE_MAX_BYTES = 2 * ONE_MB
        for name in ("a.wav", "b.wav", "c.wav"):
            self.make(name)
        self.assertTrue(any(path.endswith("c.wav") for path in self.unspoken.sounds))

    def test_an_evicted_sound_is_decoded_again_from_its_file(self):
        self.unspoken.SOUNDS_CACHE_MAX_BYTES = ONE_MB
        self.make("a.wav")
        self.make("b.wav")  # evicts a.wav
        self.assertEqual(["a.wav", "b.wav"], self.decodes)
        self.make("a.wav")
        self.assertEqual(["a.wav", "b.wav", "a.wav"], self.decodes)

    def test_nothing_is_written_to_the_theme_folder(self):
        self.unspoken.SOUNDS_CACHE_MAX_BYTES = ONE_MB
        self.make("a.wav")
        self.make("b.wav")
        self.assertEqual(["a.wav", "b.wav"], self.files())


class TestPlayCache(CapCase):
    def test_processed_buffers_are_capped_by_bytes(self):
        cache = self.unspoken.OrderedDict()
        saved = self.unspoken.PLAY_CACHE_MAX_BYTES
        try:
            self.unspoken.PLAY_CACHE_MAX_BYTES = 2 * ONE_MB
            for index in range(5):
                cache[("key", index)] = array.array("f", [0.0] * (ONE_MB // 4))
                self.unspoken._trim_play_cache(cache)
            total = sum(self.unspoken._entry_bytes(v) for v in cache.values())
            self.assertLessEqual(total, 2 * ONE_MB)
            self.assertIn(("key", 4), cache)
        finally:
            self.unspoken.PLAY_CACHE_MAX_BYTES = saved

    def test_the_cache_never_empties_itself(self):
        cache = self.unspoken.OrderedDict()
        saved = self.unspoken.PLAY_CACHE_MAX_BYTES
        try:
            self.unspoken.PLAY_CACHE_MAX_BYTES = 1
            cache[("key", 0)] = array.array("f", [0.0] * 1024)
            self.unspoken._trim_play_cache(cache)
            self.assertEqual(1, len(cache))
        finally:
            self.unspoken.PLAY_CACHE_MAX_BYTES = saved


if __name__ == "__main__":
    unittest.main()
