# -*- coding: UTF-8 -*-
"""The ducking level is applied when the sound plays, not when it is cached.

_compute_volume() multiplied the volume by the ducking factor and that value
went into the processed buffer and its cache key.  So the level was fixed at the
moment a sound was first played: a sound that started just before NVDA spoke was
never ducked, a sound that started during speech stayed at 30% for its whole
length, a sound already playing never changed, and every ducking state added
another full copy of every sound to the cache.

The ducking gain is now applied by the audio worker to the buffer it is about to
feed, with a 5 ms ramp at the start so the level does not step.
"""

import array
import os
import shutil
import struct
import time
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


#: The ramp covers the first 5 ms (220 stereo frames) on purpose, so the level
#: is measured after it.
RAMP_FRAMES = 400


def peak(pcm_bytes, skip_frames=RAMP_FRAMES):
    samples = array.array("h")
    samples.frombytes(pcm_bytes)
    return max((abs(value) for value in samples[skip_frames * 2:]), default=0)


class DuckingCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import frenzy, unspoken

        self.unspoken = unspoken
        self.frenzy = frenzy
        self.tmp = os.path.join(support.ROOT, "tests", "_ducking_tmp")
        os.makedirs(self.tmp, exist_ok=True)
        self.path = os.path.join(self.tmp, "sound.wav")
        # A constant full-scale square wave: the ramp is visible in the first
        # samples, and the peak is unambiguous.
        write_wav(self.path, [30000, -30000] * 2205)
        self.player = self.make_player()
        self.player._cached_config["audio_ducking_enabled"] = True
        self.player._cached_config["audio_ducking_volume"] = 30
        self.player._cached_config["ducking_categories"] = (
            '{"theme_sounds": true, "typing_sounds": true}'
        )

    def tearDown(self):
        self.frenzy.last_speech_time = 0.0
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_player(self):
        unspoken = self.unspoken
        original = unspoken.steam_audio.get_steam_audio
        unspoken.steam_audio.get_steam_audio = lambda: None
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
            "use_synth_volume": False,
        }
        player.use_synth_volume = False
        player.volume = 100
        self._players = getattr(self, "_players", []) + [player]
        return player

    def wait_for(self, condition, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.005)
        return condition()

    def players(self):
        return [self.player.wave_player] + list(self.player._lane_players)

    def last_buffer(self):
        for lane in self.players():
            if lane.fed:
                return lane.lastBuffer
        return None

    def play_once(self, name="sound"):
        for lane in self.players():
            lane.fed.clear()
        sound = self.player.make_sound_object(self.path)
        self.player.play({"name": name, "role": 9, "location": None}, sound)
        self.assertTrue(
            self.wait_for(lambda: any(lane.fed for lane in self.players())),
            "the sound never reached a player",
        )
        return sound

    def test_the_cached_buffer_is_not_ducked(self):
        """Ducking is not baked into what the cache keeps."""
        self.frenzy.last_speech_time = time.time()
        sound = self.play_once()
        cached = list(self.player._play_cache.values())[0]
        self.assertEqual(30000, peak(cached), "the cached buffer was ducked")

    def test_the_fed_buffer_is_ducked(self):
        """A sound played while NVDA is speaking comes out at the ducked level."""
        self.frenzy.last_speech_time = time.time()
        self.play_once()
        fed = self.last_buffer()
        self.assertLessEqual(peak(fed), int(30000 * 0.35))
        self.assertGreaterEqual(peak(fed), int(30000 * 0.25))

    def test_the_ducked_sound_ramps_in(self):
        self.frenzy.last_speech_time = time.time()
        self.play_once()
        samples = array.array("h")
        samples.frombytes(self.last_buffer())
        first = abs(samples[0])
        after_fade = abs(samples[2 * 1000])
        self.assertGreater(
            first, after_fade * 2, "the ducking level started with a step, not a ramp"
        )

    def test_a_sound_played_without_speech_is_untouched(self):
        self.frenzy.last_speech_time = 0.0
        self.play_once()
        self.assertEqual(30000, peak(self.last_buffer()))

    def test_the_cache_no_longer_depends_on_the_ducking_state(self):
        self.frenzy.last_speech_time = time.time()
        self.play_once("one")
        entries_ducked = len(self.player._play_cache)
        self.frenzy.last_speech_time = 0.0
        self.play_once("two")
        self.assertEqual(
            entries_ducked,
            len(self.player._play_cache),
            "the ducking state created a second copy of the processed sound",
        )


if __name__ == "__main__":
    unittest.main()
