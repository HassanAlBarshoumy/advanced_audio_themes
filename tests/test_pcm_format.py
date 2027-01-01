# -*- coding: UTF-8 -*-
"""The PCM the players are fed is one format, and the gain ramp uses it.

apply_gain_with_fade() counted frames as ``len(samples) // 2`` and its fade as
``44100 * fade_ms / 1000``: correct only while every buffer really is 16-bit
interleaved stereo at 44.1 kHz.  That is true today - every player is opened
with those three values, every decoder is resampled to that rate, and the four
things that build a buffer (floats_to_pcm_bytes, _mono_to_stereo_bytes,
_downmix_to_mono_bytes and the Steam Audio DLL) all produce it - but nothing
said so, and a change of format anywhere would have mis-scaled the ramp in
silence (a mono buffer would ramp over half as many frames as it has, a buffer
at another rate would ramp for the wrong number of milliseconds).

The format now lives in PLAYER_SAMPLE_RATE, PLAYER_CHANNELS and
PLAYER_BYTES_PER_SAMPLE, the players are opened with them, the resampler
targets them, and the ramp counts frames from PLAYER_CHANNELS.
"""

import array
import os
import shutil
import unittest

import support
import nvda_runtime


class PcmFormatCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_pcm_format_tmp")
        os.makedirs(self.tmp, exist_ok=True)

    def tearDown(self):
        for _player in getattr(self, "_players", []):
            try:
                _player.terminate()
            except Exception:
                pass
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
        player._cached_config = {"enable_audio_themes": True, "AudioCache": True}
        self._players = getattr(self, "_players", []) + [player]
        return player

    # -- the format the players are opened with --------------------------
    def test_every_player_is_opened_with_the_declared_format(self):
        player = self.make_player()
        players = [player.wave_player] + list(player.typing_players) + list(player._lane_players)
        for opened in players:
            self.assertEqual(self.unspoken.PLAYER_CHANNELS, opened.channels)
            self.assertEqual(self.unspoken.PLAYER_SAMPLE_RATE, opened.samplesPerSec)
            self.assertEqual(self.unspoken.PLAYER_BYTES_PER_SAMPLE * 8, opened.bitsPerSample)

    def test_the_declared_format_is_the_one_the_engine_resamples_to(self):
        player = self.make_player()
        # A 22.05 kHz mono sound comes out at the playback rate, in the
        # playback channel layout, as 16-bit bytes.
        samples = array.array("f", [0.25, -0.25] * 100)
        sound = {
            "raw_data": samples,
            "sample_rate": 22050,
            "channels": 1,
            "path": os.path.join(self.tmp, "x.wav"),
            "_processed": False,
        }
        processed = player._ensure_processed(sound)
        self.assertEqual(self.unspoken.PLAYER_SAMPLE_RATE, processed["sample_rate"])
        pcm = self.unspoken._mono_to_stereo_bytes(processed["data"])
        self.assertEqual(0, len(pcm) % self.unspoken.PLAYER_CHANNELS * self.unspoken.PLAYER_BYTES_PER_SAMPLE)

    # -- the ramp -------------------------------------------------------
    def buffer(self, frames, value=20000):
        out = array.array("h")
        for frame in range(frames):
            for _channel in range(self.unspoken.PLAYER_CHANNELS):
                out.append(value if frame % 2 == 0 else -value)
        return out.tobytes()

    def frames_of(self, pcm):
        samples = array.array("h")
        samples.frombytes(pcm)
        channels = self.unspoken.PLAYER_CHANNELS
        return [
            samples[index * channels:(index + 1) * channels]
            for index in range(len(samples) // channels)
        ]

    def test_the_ramp_spans_the_declared_fade_time(self):
        fade_frames = int(
            self.unspoken.PLAYER_SAMPLE_RATE * self.unspoken._DUCK_FADE_MS / 1000.0
        )
        pcm = self.buffer(fade_frames * 3)
        out = self.frames_of(self.unspoken.apply_gain_with_fade(pcm, 0.5))
        self.assertEqual(20000, abs(out[0][0]), "the first frame did not start at full level")
        self.assertAlmostEqual(
            0.5, abs(out[fade_frames][0]) / 20000.0, places=2,
            msg="the ramp did not reach the ducked level at the fade time",
        )
        self.assertAlmostEqual(
            0.5, abs(out[fade_frames * 2][0]) / 20000.0, places=2,
            msg="the level after the ramp is not the ducked level",
        )

    def test_the_ramp_uses_one_gain_for_every_channel_of_a_frame(self):
        """Both channels of a frame take the same ramp value (frame, not sample)."""
        pcm = self.buffer(int(self.unspoken.PLAYER_SAMPLE_RATE * self.unspoken._DUCK_FADE_MS / 1000.0) * 2)
        out = self.frames_of(self.unspoken.apply_gain_with_fade(pcm, 0.5))
        for index in (1, 50, 100):
            left, right = out[index]
            self.assertEqual(abs(left), abs(right), "the channels of frame %d differ" % index)

    def test_a_buffer_that_is_not_the_playback_format_is_left_alone(self):
        odd = b"\x01\x02\x03"
        self.assertEqual(odd, self.unspoken.apply_gain_with_fade(odd, 0.5))

    def test_a_full_scale_gain_changes_nothing(self):
        pcm = self.buffer(100)
        self.assertEqual(pcm, self.unspoken.apply_gain_with_fade(pcm, 1.0))


if __name__ == "__main__":
    unittest.main()
