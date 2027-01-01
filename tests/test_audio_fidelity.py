# -*- coding: UTF-8 -*-
"""Signal fidelity of the audio paths: resampling, 16-bit conversion, pitch.

Every other test in this suite checks behaviour (which file, which message).
None of them looked at the waveform, which is how three audible defects survived
a green suite: linear interpolation with no anti-alias filter (3 dB down at
8 kHz on a 22.05 kHz source, images back at 0 dB, a 30 kHz tone folded to
14.1 kHz only 8.9 dB down), nearest-neighbour pitch shifting (THD+N -28 dB), and
int(s * 32767) instead of round(s * 32768) in every 16-bit conversion (one code
low on every sample).  These tests measure the signal itself with nothing but
the standard library: a least-squares tone fit for THD+N, a windowed single-bin
DFT for the level at one frequency, and plain RMS for levels and nulls.
"""

import array
import math
import unittest

import support
import nvda_runtime as rt

UNSPOKEN = "globalPlugins/audiothemes/unspoken/__init__.py"
RATE = 44100


# --------------------------------------------------------------------------
# measurement helpers (standard library only)
# --------------------------------------------------------------------------
def tone(freq, rate, seconds, level_db=-6.0):
    amplitude = 10.0 ** (level_db / 20.0)
    count = int(rate * seconds)
    return array.array(
        "f", (amplitude * math.sin(2.0 * math.pi * freq * i / rate) for i in range(count))
    )


def rms(samples):
    if not len(samples):
        return 0.0
    return math.sqrt(sum(float(s) * float(s) for s in samples) / len(samples))


def peak(samples):
    return max((abs(float(s)) for s in samples), default=0.0)


def dbfs(value):
    return -200.0 if value <= 0.0 else 20.0 * math.log10(value)


def amplitude_at(samples, rate, freq):
    """Amplitude of one frequency, Hann window, single DFT bin."""
    count = len(samples)
    if count < 16:
        return 0.0
    window = [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (count - 1)) for i in range(count)]
    total = sum(window)
    step = 2.0 * math.pi * freq / rate
    real = 0.0
    imaginary = 0.0
    for i in range(count):
        value = window[i] * float(samples[i])
        real += value * math.cos(step * i)
        imaginary += value * math.sin(step * i)
    return 2.0 * math.hypot(real, imaginary) / total


def _solve3(matrix, vector):
    """Solve a 3x3 linear system by Gaussian elimination."""
    rows = [list(matrix[i]) + [vector[i]] for i in range(3)]
    for column in range(3):
        pivot = max(range(column, 3), key=lambda r: abs(rows[r][column]))
        rows[column], rows[pivot] = rows[pivot], rows[column]
        divisor = rows[column][column]
        if divisor == 0.0:
            raise ZeroDivisionError("singular tone fit")
        for i in range(column, 4):
            rows[column][i] /= divisor
        for r in range(3):
            if r == column:
                continue
            factor = rows[r][column]
            for i in range(column, 4):
                rows[r][i] -= factor * rows[column][i]
    return [rows[i][3] for i in range(3)]


def thd_plus_noise(samples, rate, freq):
    """Everything that is not the fundamental, relative to the fundamental."""
    count = len(samples)
    step = 2.0 * math.pi * freq / rate
    ss = cc = sc = sx = cx = x1 = 0.0
    for i in range(count):
        value = float(samples[i])
        s = math.sin(step * i)
        c = math.cos(step * i)
        ss += s * s
        cc += c * c
        sc += s * c
        sx += s * value
        cx += c * value
        x1 += value
    a, b, offset = _solve3(
        [[ss, sc, math.sin(step * 0) * 0 + sum(math.sin(step * i) for i in range(count))],
         [sc, cc, sum(math.cos(step * i) for i in range(count))],
         [sum(math.sin(step * i) for i in range(count)),
          sum(math.cos(step * i) for i in range(count)), float(count)]],
        [sx, cx, x1],
    )
    residual = []
    fundamental = []
    for i in range(count):
        fitted = a * math.sin(step * i) + b * math.cos(step * i) + offset
        fundamental.append(fitted)
        residual.append(float(samples[i]) - fitted)
    level = rms(fundamental)
    if level <= 0.0:
        return -200.0
    return dbfs(rms(residual) / level)


EXTRA_GLOBALS = {
    "array": array.array,
    "math": math,
    "mul": __import__("operator").mul,
}


def load_parts(functions, constants=()):
    """Load the named parts, tolerating a tree that does not define them all.

    The helpers (the kernel table, _pcm16) are new; on a tree without them the
    public function is loaded on its own and the measurements below decide the
    outcome, so the failure is a number and not a missing name.
    """
    try:
        return support.load_parts(
            UNSPOKEN,
            functions=functions,
            constants=constants,
            extra_globals=EXTRA_GLOBALS,
        )
    except AssertionError:
        available = []
        for name in functions:
            try:
                support.load_parts(UNSPOKEN, functions=(name,), extra_globals=EXTRA_GLOBALS)
            except AssertionError:
                continue
            available.append(name)
        return support.load_parts(
            UNSPOKEN, functions=tuple(available), extra_globals=EXTRA_GLOBALS
        )


class ResamplerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts = load_parts(
            (
                "resample_audio",
                "_resample_table",
                "_bessel_i0",
                "_limit_peak",
                "_pcm16",
                "floats_to_pcm_bytes",
                "_mono_to_stereo_bytes",
                "pitch_shift",
            ),
            constants=(
                "_RESAMPLE_TAPS",
                "_RESAMPLE_PHASES",
                "_RESAMPLE_BETA",
                "_RESAMPLE_TABLE_LIMIT",
                "_resample_tables",
            ),
        )
        cls.resample = staticmethod(cls.parts["resample_audio"])

    def resample_from(self, rate, freq=1000.0, seconds=0.2, level_db=-6.0):
        source = tone(freq, rate, seconds, level_db)
        return self.resample(source, rate, RATE, 1)

    def test_passband_is_flat_where_a_22k_source_keeps_its_content(self):
        # Linear interpolation lost 3 dB at 8 kHz and 6 dB at 11 kHz here.
        for freq in (1000.0, 5000.0, 8000.0):
            output = self.resample_from(22050, freq)
            gain = dbfs(amplitude_at(output, RATE, freq) / (10.0 ** (-6.0 / 20.0)))
            self.assertGreater(gain, -0.3, "gain %.2f dB at %.0f Hz" % (gain, freq))

    def test_the_mirror_image_is_suppressed(self):
        # A 1 kHz tone in a 22.05 kHz file used to come back with an image at
        # 21.05 kHz only 45.9 dB down, and an 8 kHz tone with one 7.7 dB down.
        for freq in (1000.0, 5000.0, 8000.0):
            output = self.resample_from(22050, freq)
            image = dbfs(amplitude_at(output, RATE, 22050.0 - freq))
            self.assertLess(image, -60.0, "image %.1f dBFS at %.0f Hz" % (image, freq))

    def test_content_above_the_output_nyquist_is_filtered_out(self):
        # A 30 kHz tone in a 96 kHz file used to land at 14.1 kHz, 8.9 dB down.
        output = self.resample_from(96000, 30000.0)
        folded = dbfs(amplitude_at(output, RATE, 14100.0))
        self.assertLess(folded, -60.0, "folded tone %.1f dBFS" % folded)

    def test_a_tone_survives_resampling(self):
        # THD+N of a 1 kHz tone: -45.8 dB (22.05k), -63.9 (48k), -76.0 (96k)
        # before; the table kernel puts all of them under -60 dB.
        for rate, limit in ((22050, -55.0), (48000, -75.0), (96000, -70.0)):
            output = self.resample_from(rate, seconds=0.1)
            window = output[1000:4000]
            value = thd_plus_noise(window, RATE, 1000.0)
            self.assertLess(value, limit, "THD+N %.1f dB at %d Hz" % (value, rate))

    def test_duration_is_preserved(self):
        for rate in (11025, 22050, 32000, 48000, 96000):
            source = tone(1000.0, rate, 0.1)
            output = self.resample(source, rate, RATE, 1)
            self.assertEqual(len(output), int(len(source) * RATE / rate))

    def test_silence_stays_exactly_silent(self):
        source = array.array("f", [0.0]) * 4000
        output = self.resample(source, 48000, RATE, 1)
        self.assertEqual(max(abs(s) for s in output), 0.0)

    def test_dc_is_preserved(self):
        source = array.array("f", [0.25]) * 4000
        output = self.resample(source, 48000, RATE, 1)
        middle = output[500:3500]
        self.assertAlmostEqual(sum(middle) / len(middle), 0.25, places=4)

    def test_stereo_channels_stay_separate(self):
        left = tone(1000.0, 48000, 0.1)
        right = array.array("f", [0.0]) * len(left)
        interleaved = array.array("f")
        for i in range(len(left)):
            interleaved.append(left[i])
            interleaved.append(right[i])
        output = self.resample(interleaved, 48000, RATE, 2)
        left_out = output[0::2]
        right_out = output[1::2]
        self.assertGreater(amplitude_at(left_out[500:3500], RATE, 1000.0), 0.4)
        self.assertLess(amplitude_at(right_out[500:3500], RATE, 1000.0), 1e-4)

    def test_no_resampling_leaves_the_buffer_alone(self):
        source = tone(1000.0, RATE, 0.05)
        self.assertIs(self.resample(source, RATE, RATE, 1), source)


class PitchShiftCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts = load_parts(("pitch_shift",))
        cls.pitch_shift = staticmethod(cls.parts["pitch_shift"])

    def test_a_shifted_tone_stays_a_tone(self):
        # Nearest neighbour measured THD+N -28 dB at a 0.75/1.25/1.5 factor.
        source = tone(1000.0, RATE, 0.2)
        for factor in (0.75, 1.25, 1.5):
            shifted = self.pitch_shift(source, factor)
            window = shifted[1000:6000]
            value = thd_plus_noise(window, RATE, 1000.0 * factor)
            self.assertLess(value, -45.0, "THD+N %.1f dB at factor %.2f" % (value, factor))

    def test_the_length_follows_the_factor(self):
        source = tone(1000.0, RATE, 0.1)
        for factor in (0.5, 1.5, 2.0):
            self.assertEqual(len(self.pitch_shift(source, factor)), int(len(source) / factor))


class Pcm16Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts = load_parts(
            ("floats_to_pcm_bytes", "_mono_to_stereo_bytes", "_limit_peak", "_pcm16")
        )
        cls.to_pcm = staticmethod(cls.parts["floats_to_pcm_bytes"])

    @staticmethod
    def codes(raw):
        values = array.array("h")
        values.frombytes(raw)
        return list(values)

    def test_a_16_bit_source_round_trips_exactly(self):
        # Every sample used to come back one code low (a null test read
        # -90.3 dBFS where a lossless path must read -inf).
        original = [0, 1, -1, 7, -7, 32767, -32768, 12345, -12345]
        samples = array.array("f", (code / 32768.0 for code in original))
        self.assertEqual(self.codes(self.to_pcm(samples)), original)

    def test_full_scale_never_leaves_the_range(self):
        samples = array.array("f", [1.0, -1.0, 0.5, -0.5])
        self.assertEqual(self.codes(self.to_pcm(samples)), [32767, -32768, 16384, -16384])

    def test_an_over_full_scale_buffer_is_scaled_not_clipped(self):
        samples = array.array("f", [0.0, 1.6, -1.6, 0.8, -0.8])
        self.assertEqual(self.codes(self.to_pcm(samples)), [0, 32767, -32768, 16384, -16384])

    def test_silence_produces_no_noise(self):
        self.assertEqual(set(self.codes(self.to_pcm(array.array("f", [0.0]) * 512))), {0})


if __name__ == "__main__":
    unittest.main()


class FoldDownCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.filters = support.load_module(
            "globalPlugins/audiothemes/unspoken/audio_filters.py",
            "ataudio.audio_filters",
            namespace_packages=(("ataudio", "globalPlugins/audiothemes/unspoken"),),
        )

    @staticmethod
    def six_channels(only=None):
        samples = array.array("f")
        for _frame in range(2000):
            for channel in range(6):
                if only is None or only == channel:
                    samples.append(0.5)
                else:
                    samples.append(0.0)
        return samples

    def test_every_channel_keeps_its_level(self):
        mixed, channels = self.filters.fold_down_to_mono(self.six_channels(), 6)
        self.assertEqual(channels, 1)
        self.assertAlmostEqual(rms(mixed), 0.5, places=3)

    def test_a_channel_that_carries_the_sound_is_not_buried(self):
        # A flat 1/6 average put a 5.1 centre channel 15.6 dB down; the weighted
        # fold-down puts it 12.7 dB down, and the other channels stay silent.
        mixed, _channels = self.filters.fold_down_to_mono(self.six_channels(only=2), 6)
        level = dbfs(rms(mixed))
        self.assertGreater(level, -19.5, "centre channel came out at %.1f dBFS" % level)
        self.assertAlmostEqual(level, 20.0 * math.log10(0.5 / 4.3284), places=2)

    def test_the_other_channels_do_not_leak_into_a_centre_only_file(self):
        mixed, _channels = self.filters.fold_down_to_mono(self.six_channels(only=2), 6)
        self.assertAlmostEqual(peak(mixed), 0.5 / 4.3284, places=4)


class ConverterCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = support.StubLog()
        stubs = {"logHandler": {"log": cls.log}}
        cls.converter = support.load_module(
            "globalPlugins/audiothemes/unspoken/audio_converter.py",
            "ataudio.audio_converter",
            namespace_packages=(("ataudio", "globalPlugins/audiothemes/unspoken"),),
            stubs=stubs,
        )

    def setUp(self):
        import tempfile
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = self._dir.name

    def path(self, name):
        return self.root + "/" + name

    def test_a_native_decoder_that_gives_up_still_reaches_ffmpeg(self):
        # The FFmpeg fallback used to be unreachable: the native branch returned
        # straight out of _decode_any, so a file the bundled decoder cannot read
        # (an IMA ADPCM WAV, an Ogg Opus stream) was reported as "decode failed"
        # even with FFmpeg installed.
        import sys
        import types

        calls = []
        fake = types.ModuleType("ataudio.ffmpeg_utils")
        fake.decode_with_ffmpeg = lambda path: (calls.append(path), (array.array("f", [0.5]), 44100, 1))[1]
        package = sys.modules[self.converter.__package__]
        saved_module = sys.modules.get("ataudio.ffmpeg_utils")
        saved_attribute = getattr(package, "ffmpeg_utils", None)
        sys.modules["ataudio.ffmpeg_utils"] = fake
        package.ffmpeg_utils = fake
        try:
            decoded = self.converter._decode_any(self.path("thing.wav"), allow_ffmpeg=True)
        finally:
            if saved_module is not None:
                sys.modules["ataudio.ffmpeg_utils"] = saved_module
            else:
                sys.modules.pop("ataudio.ffmpeg_utils", None)
            if saved_attribute is not None:
                package.ffmpeg_utils = saved_attribute
            else:
                del package.ffmpeg_utils
        self.assertEqual(calls, [self.path("thing.wav")])
        self.assertIsNotNone(decoded)

    def test_the_fallback_is_not_used_when_it_is_switched_off(self):
        decoded = self.converter._decode_any(self.path("thing.wav"), allow_ffmpeg=False)
        self.assertIsNone(decoded)

    def test_a_failed_flac_encode_leaves_no_part_file(self):
        source = self.path("tone.wav")
        samples = array.array("f", (0.5 * math.sin(2.0 * math.pi * i / 100.0) for i in range(400)))
        self.converter._write_wav(source, samples, 44100, 1)
        saved = self.converter._encode_flac
        self.converter._encode_flac = lambda *a, **k: False
        try:
            ok, message = self.converter.convert_file(source, ".flac")
        finally:
            self.converter._encode_flac = saved
        self.assertFalse(ok)
        self.assertEqual(message, "FLAC encode failed")
        import os
        self.assertEqual([n for n in os.listdir(self.root) if n.endswith(".part")], [])

    def test_strict_verification_rejects_a_file_that_is_not_what_was_written(self):
        target = self.path("out.wav")
        samples = array.array("f", [0.5] * 300)
        self.converter._write_wav(target, samples, 44100, 1)
        self.assertTrue(self.converter._verify_file(target, ".wav"))
        self.assertTrue(self.converter._verify_file(target, ".wav", expected_frames=300, strict=True))
        self.assertFalse(self.converter._verify_file(target, ".wav", expected_frames=299, strict=True))

    def test_strict_verification_rejects_a_truncated_file(self):
        target = self.path("cut.wav")
        self.converter._write_wav(target, array.array("f", [0.25] * 300), 44100, 1)
        self.assertTrue(self.converter._verify_file(target, ".wav", expected_frames=300, strict=True))
        with open(target, "rb") as handle:
            data = handle.read()
        with open(target, "wb") as handle:
            handle.write(data[: len(data) - 200])
        self.assertFalse(self.converter._verify_file(target, ".wav", expected_frames=300, strict=True))


class FfmpegCommandCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = support.StubLog()
        cls.ffmpeg_utils = support.load_module(
            "globalPlugins/audiothemes/unspoken/ffmpeg_utils.py",
            "ataudio.ffmpeg_utils",
            namespace_packages=(("ataudio", "globalPlugins/audiothemes/unspoken"),),
            stubs={"logHandler": {"log": cls.log}},
        )

    def test_the_container_duration_is_read_from_ffmpeg_output(self):
        seconds = self.ffmpeg_utils._declared_seconds(
            b"Input #0, wma, from 'x.wma':\n  Duration: 00:00:01.50, start: 0.000000, bitrate: 128 kb/s\n"
        )
        self.assertAlmostEqual(seconds, 1.5, places=3)
        self.assertIsNone(self.ffmpeg_utils._declared_seconds(b"  Duration: N/A, start: 0.000000\n"))
        self.assertIsNone(self.ffmpeg_utils._declared_seconds(b""))

    def test_encoder_padding_is_trimmed_to_the_declared_length(self):
        fit = self.ffmpeg_utils._fit_declared_duration
        samples = array.array("f", [0.5] * 10000 + [0.0] * 200)
        fitted = fit(samples, 1, 10000, 1.0)
        self.assertEqual(len(fitted), 10000)

    def test_a_loud_tail_is_never_trimmed(self):
        fit = self.ffmpeg_utils._fit_declared_duration
        samples = array.array("f", [0.5] * 10000 + [0.5] * 200)
        self.assertEqual(len(fit(samples, 1, 10000, 1.0)), 10200)

    def test_a_short_decode_is_padded_to_the_declared_length(self):
        fit = self.ffmpeg_utils._fit_declared_duration
        samples = array.array("f", [0.5] * 9800)
        fitted = fit(samples, 1, 10000, 1.0)
        self.assertEqual(len(fitted), 10000)
        self.assertEqual(fitted[-1], 0.0)

    def test_a_difference_bigger_than_padding_is_left_alone(self):
        fit = self.ffmpeg_utils._fit_declared_duration
        samples = array.array("f", [0.0] * 5000)
        self.assertEqual(len(fit(samples, 1, 1000, 1.0)), 5000)
        self.assertEqual(len(fit(samples, 1, 1000, None)), 5000)

    def test_padding_respects_the_channel_count(self):
        fit = self.ffmpeg_utils._fit_declared_duration
        samples = array.array("f", [0.5] * 19800)
        fitted = fit(samples, 2, 10000, 1.0)
        self.assertEqual(len(fitted), 20000)
        self.assertEqual(len(fitted) % 2, 0)

    def test_decoding_uses_a_pipe_and_keeps_the_native_format(self):
        # It used to write a temp WAV under %TEMP% and force 44100 Hz / 16 bits.
        commands = []
        created = []

        class FakeProc:
            returncode = 0
            stdout = None
            stderr = None

            def __init__(self, cmd, **kwargs):
                commands.append(cmd)

            def poll(self):
                return 0

            def communicate(self):
                return (b"", b"")

            def wait(self):
                return 0

            def kill(self):
                return None

        import tempfile
        saved_popen = self.ffmpeg_utils.subprocess.Popen
        saved_mkstemp = tempfile.mkstemp
        saved_which = self.ffmpeg_utils.get_ffmpeg_path
        self.ffmpeg_utils.subprocess.Popen = FakeProc
        tempfile.mkstemp = lambda *a, **k: created.append(a) or (0, "")
        self.ffmpeg_utils.get_ffmpeg_path = lambda: "ffmpeg"
        try:
            self.ffmpeg_utils.decode_with_ffmpeg("thing.m4a")
        finally:
            self.ffmpeg_utils.subprocess.Popen = saved_popen
            tempfile.mkstemp = saved_mkstemp
            self.ffmpeg_utils.get_ffmpeg_path = saved_which
        self.assertEqual(created, [], "a temp file was created")
        self.assertEqual(len(commands), 1)
        command = commands[0]
        self.assertIn("pcm_f32le", command)
        self.assertEqual(command[-1], "-")
        self.assertNotIn("44100", command)
        self.assertNotIn("pcm_s16le", command)


class ResampleTableCacheCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.module = importlib.import_module("globalPlugins.audiothemes.unspoken")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.module._resample_tables.clear()

    def tearDown(self):
        self.module._resample_tables.clear()

    def test_importing_the_module_builds_no_tables(self):
        self.assertEqual(len(self.module._resample_tables), 0)

    def test_the_table_cache_stays_inside_its_limit(self):
        tables = self.module._resample_tables
        limit = self.module._RESAMPLE_TABLE_LIMIT
        for index in range(limit + 4):
            self.module._resample_table(33, 0.2 + index / 100.0)
            self.assertLessEqual(len(tables), limit)
        self.assertEqual(len(tables), limit)
        self.assertIn((33, round(0.2 + (limit + 3) / 100.0, 6)), tables)

    def test_a_hit_does_not_rebuild_the_table(self):
        tables = self.module._resample_tables
        first = self.module._resample_table(33, 0.33)
        again = self.module._resample_table(33, 0.33)
        self.assertIs(first, again)
        self.assertEqual(len(tables), 1)

    def test_a_table_stays_small(self):
        import sys

        rows = self.module._resample_table(33, 0.33)
        size = sys.getsizeof(rows) + sum(sys.getsizeof(row) for row in rows)
        self.assertLess(size, 240 * 1024, "one table is %d bytes" % size)
        self.assertLess(size * self.module._RESAMPLE_TABLE_LIMIT, 2 * 1024 * 1024)
