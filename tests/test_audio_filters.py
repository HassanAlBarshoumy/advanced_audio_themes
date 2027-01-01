# -*- coding: UTF-8 -*-
"""Offline audio filters: per-channel bass boost and peak protection.

``audio_filters`` is pure standard library, but the 16-bit conversion helpers
live in ``unspoken/__init__.py`` (which imports NVDA modules), so those are
compiled one function at a time with ``support.load_parts``.
"""

import array
import math
import unittest

import support

UNSPOKEN = "globalPlugins/audiothemes/unspoken"
RATE = 44100


class TestBassBoost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.filters = support.load_module(
            UNSPOKEN + "/audio_filters.py", "ataudio.audio_filters"
        )

    def _response(self, freq, channels):
        """Return the boost in dB for one tone, per channel plus the R/L ratio."""
        frames = RATE // 2
        data = []
        for frame in range(frames):
            value = math.sin(2.0 * math.pi * freq * frame / RATE)
            if channels == 2:
                data.append(0.5 * value)
                data.append(0.25 * value)
            else:
                data.append(0.5 * value)
        out = self.filters.apply_bass_boost(
            data, gain_db=6.0, cutoff_hz=200, sample_rate=RATE, channels=channels
        )
        self.assertEqual(len(out), len(data))
        # Skip the filter's start-up transient.
        start = frames // 5

        def rms(values):
            return math.sqrt(sum(value * value for value in values) / len(values))

        if channels == 1:
            original = data[start:]
            filtered = out[start:]
            return 20.0 * math.log10(rms(filtered) / rms(original))

        left_in = [data[2 * i] for i in range(start, frames)]
        right_in = [data[2 * i + 1] for i in range(start, frames)]
        left_out = [out[2 * i] for i in range(start, frames)]
        right_out = [out[2 * i + 1] for i in range(start, frames)]
        return (
            20.0 * math.log10(rms(left_out) / rms(left_in)),
            20.0 * math.log10(rms(right_out) / rms(right_in)),
            rms(right_out) / rms(left_out),
        )

    def test_mono_follows_the_shelf_curve(self):
        # 6 dB at 200 Hz: about +3 dB at the cutoff and about +0.4 dB an
        # octave above it (the expected low-shelf shape).
        self.assertAlmostEqual(self._response(200, channels=1), 2.99, delta=0.2)
        self.assertAlmostEqual(self._response(400, channels=1), 0.38, delta=0.2)

    def test_stereo_is_filtered_per_channel(self):
        # Regression: one shared state over interleaved L/R doubled the
        # effective cutoff (+5.6 dB at 200 Hz, +3.0 dB at 400 Hz).
        mono_200 = self._response(200, channels=1)
        mono_400 = self._response(400, channels=1)
        left_200, right_200, _ = self._response(200, channels=2)
        left_400, right_400, _ = self._response(400, channels=2)
        self.assertAlmostEqual(left_200, mono_200, delta=0.05)
        self.assertAlmostEqual(right_200, mono_200, delta=0.05)
        self.assertAlmostEqual(left_400, mono_400, delta=0.05)
        self.assertAlmostEqual(right_400, mono_400, delta=0.05)

    def test_stereo_channels_never_leak_into_each_other(self):
        _left, _right, ratio = self._response(200, channels=2)
        # The right channel was fed at half the amplitude; if the channels
        # mixed, this ratio would drift away from exactly 0.5.
        self.assertAlmostEqual(ratio, 0.5, delta=0.005)

    def test_interleaved_tail_and_odd_lengths_are_safe(self):
        data = [0.1, -0.1, 0.2, -0.2, 0.3]
        out = self.filters.apply_bass_boost(
            data, gain_db=6.0, cutoff_hz=200, sample_rate=RATE, channels=2
        )
        self.assertEqual(len(out), len(data))
        self.assertTrue(all(math.isfinite(value) for value in out))

    def test_a_cutoff_above_nyquist_bypasses_the_filter(self):
        data = [0.25, -0.25, 0.5]
        out = self.filters.apply_bass_boost(
            data, gain_db=6.0, cutoff_hz=30000, sample_rate=RATE, channels=1
        )
        self.assertEqual(out, data)


class TestPcmConversion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.namespace = support.load_parts(
            "globalPlugins/audiothemes/unspoken/__init__.py",
            functions=(
                "floats_to_pcm_bytes",
                "_mono_to_stereo_bytes",
                "_limit_peak",
                "_pcm16",
            ),
            extra_globals={"array": array.array},
        )
        cls.to_pcm = staticmethod(cls.namespace["floats_to_pcm_bytes"])
        cls.mono_to_stereo = staticmethod(cls.namespace["_mono_to_stereo_bytes"])

    @staticmethod
    def _ints(raw):
        values = array.array("h")
        values.frombytes(raw)
        return list(values)

    def test_in_range_buffers_use_the_whole_16_bit_range(self):
        # Codes are rounded against the full 32768 scale, so a sample that came
        # from a 16-bit file (k / 32768) comes back as exactly k.  The old
        # conversion truncated towards zero against 32767 and returned k - 1 for
        # every non-zero sample, which made a WAV -> FLAC null test read
        # -90.3 dBFS instead of -inf.
        samples = array.array("f", [0.0, 0.5, -0.5, 0.25, -1.0, 1.0])
        self.assertEqual(
            self._ints(self.to_pcm(samples)),
            [0, 16384, -16384, 8192, -32768, 32767],
        )

    def test_a_16_bit_source_round_trips_exactly(self):
        codes = [0, 1, -1, 32767, -32768, 12345, -12345]
        samples = array.array("f", (code / 32768.0 for code in codes))
        self.assertEqual(self._ints(self.to_pcm(samples)), codes)

    def test_oversized_peaks_are_scaled_instead_of_clipped(self):
        samples = array.array("f", [0.0, 1.6, -1.6, 0.8, -0.8])
        values = self._ints(self.to_pcm(samples))
        # Everything is scaled by 1/1.6, so the waveform keeps its shape
        # (+0.5 stays at exactly half of the full-scale peak).
        self.assertEqual(values, [0, 32767, -32768, 16384, -16384])

    def test_a_clipped_sine_loses_no_samples(self):
        peak = 2.0
        samples = array.array(
            "f", (peak * math.sin(2.0 * math.pi * i / 64) for i in range(64))
        )
        values = self._ints(self.to_pcm(samples))
        self.assertEqual(len(values), 64)
        self.assertEqual(max(values), 32767)
        # A hard clip would pin several neighbouring samples at full scale.
        self.assertEqual(values.count(32767), 1)

    def test_mono_duplication_also_scales_first(self):
        samples = array.array("f", [1.5, -1.5])
        self.assertEqual(
            self._ints(self.mono_to_stereo(samples)),
            [32767, 32767, -32768, -32768],
        )

    def test_empty_input_produces_empty_bytes(self):
        self.assertEqual(self.to_pcm(array.array("f")), b"")


if __name__ == "__main__":
    unittest.main()
