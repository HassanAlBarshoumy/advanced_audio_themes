# -*- coding: UTF-8 -*-
"""Native audio engine: WAV decoding, conversion, and theme sound lookup.

The decoders live inside the add-on package and import NVDA's ``logHandler``,
so they are loaded with a stub and a namespace package (see ``support.load_module``).
Everything here is standard library plus, for FLAC only, the bundled Windows DLL;
those tests skip themselves on any other platform.
"""

import array
import os
import struct
import sys
import tempfile
import unittest

import support

UNSPOKEN = "globalPlugins/audiothemes/unspoken"
PACKAGE = (("ataudio", UNSPOKEN),)


def _pcm16(values):
    return struct.pack("<%dh" % len(values), *values)


def _pcm24(values):
    out = bytearray()
    for value in values:
        out += (value & 0xFFFFFF).to_bytes(3, "little")
    return bytes(out)


def write_wav(
    path,
    frames,
    sample_rate=8000,
    channels=1,
    bits=16,
    fmt_tag=1,
    subformat=None,
):
    """Write a minimal RIFF/WAVE file with the given encoded frames."""
    block_align = channels * bits // 8
    byte_rate = sample_rate * block_align
    if subformat is not None:
        fmt = struct.pack(
            "<HHIIHH", 0xFFFE, channels, sample_rate, byte_rate, block_align, bits
        )
        guid_tail = b"\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"
        fmt += struct.pack("<HHI", 22, bits, 0) + struct.pack("<I", subformat) + guid_tail
    else:
        fmt = struct.pack(
            "<HHIIHH", fmt_tag, channels, sample_rate, byte_rate, block_align, bits
        )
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


class AudioEngineCase(unittest.TestCase):
    """Loads the add-on's audio modules once, with NVDA stubbed out."""

    @classmethod
    def setUpClass(cls):
        cls.log = support.StubLog()
        stubs = {"logHandler": {"log": cls.log}}
        cls.wav_decode = support.load_module(
            UNSPOKEN + "/wav_decode.py",
            "ataudio.wav_decode",
            namespace_packages=PACKAGE,
            stubs=stubs,
        )
        cls.audio = support.load_module(
            UNSPOKEN + "/audio_converter.py",
            "ataudio.audio_converter",
            namespace_packages=PACKAGE,
            stubs=stubs,
        )
        cls.flac_decode = support.load_module(
            UNSPOKEN + "/flac_decode.py",
            "ataudio.flac_decode",
            namespace_packages=PACKAGE,
            stubs=stubs,
        )

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = self._dir.name
        self.addCleanup(self._dir.cleanup)

    def path(self, name):
        return os.path.join(self.root, name)

    def decode(self, name, **kwargs):
        target = self.path(name)
        write_wav(target, **kwargs)
        return self.wav_decode.decode_wav_to_float(target)

    def assertSamples(self, decoded, expected, tolerance=1e-3):
        samples, _rate, _channels = decoded
        self.assertEqual(len(samples), len(expected))
        for index, value in enumerate(expected):
            self.assertAlmostEqual(samples[index], value, delta=tolerance)


class TestWavDecoding(AudioEngineCase):
    def test_pcm_16_bit(self):
        decoded = self.decode("a.wav", frames=_pcm16([0, 16384, -32768, 32767]))
        self.assertSamples(decoded, [0.0, 0.5, -1.0, 32767 / 32768.0])
        self.assertEqual(decoded[1], 8000)
        self.assertEqual(decoded[2], 1)

    def test_pcm_8_bit_is_unsigned(self):
        decoded = self.decode(
            "a.wav", frames=bytes([128, 192, 0, 255]), bits=8
        )
        self.assertSamples(decoded, [0.0, 0.5, -1.0, 127 / 128.0])

    def test_pcm_24_bit(self):
        decoded = self.decode(
            "a.wav", frames=_pcm24([0, 4194304, -8388608, 8388607]), bits=24
        )
        self.assertSamples(decoded, [0.0, 0.5, -1.0, 8388607 / 8388608.0])

    def test_pcm_32_bit(self):
        decoded = self.decode(
            "a.wav",
            frames=struct.pack("<4i", 0, 1073741824, -2147483648, 2147483647),
            bits=32,
        )
        self.assertSamples(decoded, [0.0, 0.5, -1.0, 2147483647 / 2147483648.0])

    def test_ieee_float_32_bit(self):
        decoded = self.decode(
            "a.wav", frames=struct.pack("<4f", 0.0, 0.5, -0.25, 1.0), bits=32, fmt_tag=3
        )
        self.assertSamples(decoded, [0.0, 0.5, -0.25, 1.0], tolerance=1e-6)

    def test_ieee_float_64_bit(self):
        decoded = self.decode(
            "a.wav", frames=struct.pack("<4d", 0.0, 0.5, -0.25, 1.0), bits=64, fmt_tag=3
        )
        self.assertSamples(decoded, [0.0, 0.5, -0.25, 1.0], tolerance=1e-6)

    def test_extensible_header_maps_to_its_subformat(self):
        decoded = self.decode(
            "a.wav", frames=_pcm16([0, 16384]), bits=16, subformat=1
        )
        self.assertSamples(decoded, [0.0, 0.5])

    def test_stereo_is_preserved(self):
        decoded = self.decode(
            "a.wav", frames=_pcm16([16384, -16384]), channels=2
        )
        self.assertEqual(decoded[2], 2)
        self.assertSamples(decoded, [0.5, -0.5])

    def test_more_than_two_channels_are_mixed_to_mono(self):
        decoded = self.decode(
            "a.wav", frames=_pcm16([16384, 16384, 16384]), channels=3
        )
        self.assertEqual(decoded[2], 1)
        self.assertSamples(decoded, [0.5])

    def test_alaw_and_ulaw_cover_every_byte_value(self):
        for tag in (6, 7):
            with self.subTest(fmt_tag=tag):
                decoded = self.decode(
                    "law.wav", frames=bytes(range(256)), bits=8, fmt_tag=tag
                )
                samples = decoded[0]
                self.assertEqual(len(samples), 256)
                for value in samples:
                    self.assertGreaterEqual(value, -1.0)
                    self.assertLessEqual(value, 1.0)
                # The sign bit is the most significant one in both companders.
                for index in range(128):
                    self.assertAlmostEqual(
                        samples[index + 128], -samples[index], delta=1e-6
                    )
                self.assertGreater(max(samples), 0.9)
                self.assertLess(min(samples), -0.9)

    def test_unknown_format_tag_is_refused(self):
        self.assertIsNone(
            self.decode("a.wav", frames=_pcm16([0, 1]), bits=16, fmt_tag=9)
        )

    def test_invalid_inputs_return_none(self):
        with self.subTest(case="missing file"):
            self.assertIsNone(self.wav_decode.decode_wav_to_float(self.path("nope.wav")))
        with self.subTest(case="too short"):
            target = self.path("short.wav")
            with open(target, "wb") as handle:
                handle.write(b"RIFF")
            self.assertIsNone(self.wav_decode.decode_wav_to_float(target))
        with self.subTest(case="not a wave file"):
            target = self.path("text.wav")
            with open(target, "wb") as handle:
                handle.write(b"X" * 100)
            self.assertIsNone(self.wav_decode.decode_wav_to_float(target))
        with self.subTest(case="no format chunk"):
            target = self.path("nofmt.wav")
            body = b"WAVE" + b"data" + struct.pack("<I", 4) + b"\x00\x00\x00\x00"
            with open(target, "wb") as handle:
                handle.write(b"RIFF" + struct.pack("<I", len(body)) + body)
            self.assertIsNone(self.wav_decode.decode_wav_to_float(target))

    def test_write_wav_round_trips(self):
        samples = array.array("f", [0.0, 0.5, -0.5, 0.25])
        target = self.path("written.wav")
        self.audio._write_wav(target, samples, 16000, 2)
        decoded = self.wav_decode.decode_wav_to_float(target)
        self.assertEqual(decoded[1], 16000)
        self.assertEqual(decoded[2], 2)
        self.assertEqual(len(decoded[0]), len(samples))
        for index, value in enumerate(samples):
            self.assertAlmostEqual(decoded[0][index], value, delta=1e-4)

    def test_verify_file_accepts_real_output(self):
        target = self.path("ok.wav")
        write_wav(target, _pcm16([0, 1000]))
        self.assertTrue(self.audio._verify_file(target, ".wav"))
        # A WAV file is not a valid FLAC file, so the target format matters.
        self.assertFalse(self.audio._verify_file(target, ".flac"))

    def test_verify_file_rejects_empty_and_garbage(self):
        empty = self.path("empty.wav")
        write_wav(empty, b"")
        self.assertFalse(self.audio._verify_file(empty, ".wav"))
        garbage = self.path("garbage.wav")
        with open(garbage, "wb") as handle:
            handle.write(b"not audio at all")
        self.assertFalse(self.audio._verify_file(garbage, ".wav"))
        self.assertFalse(self.audio._verify_file(self.path("absent.wav"), ".wav"))


class TestConvertFile(AudioEngineCase):
    def test_same_extension_is_skipped(self):
        target = self.path("same.wav")
        write_wav(target, _pcm16([0, 1000]))
        self.assertEqual(
            self.audio.convert_file(target, ".wav"), (True, "skipped (already target)")
        )
        self.assertTrue(os.path.isfile(target))

    def test_missing_source_is_reported(self):
        self.assertEqual(
            self.audio.convert_file(self.path("gone.wav"), ".flac"),
            (False, "source not found"),
        )

    def test_unsupported_target_is_refused_and_source_kept(self):
        source = self.path("keep.wav")
        write_wav(source, _pcm16([0, 1000]))
        ok, message = self.audio.convert_file(source, ".ogg")
        self.assertFalse(ok)
        self.assertTrue(message.startswith("unsupported target"))
        self.assertTrue(os.path.isfile(source))

    def test_empty_audio_is_refused(self):
        source = self.path("silent.wav")
        write_wav(source, b"")
        self.assertEqual(self.audio.convert_file(source, ".flac"), (False, "empty audio"))
        self.assertTrue(os.path.isfile(source))

    def test_existing_but_invalid_target_leaves_the_source_alone(self):
        source = self.path("pair.wav")
        write_wav(source, _pcm16([0, 1000]))
        target = self.path("pair.flac")
        with open(target, "wb") as handle:
            handle.write(b"broken")
        self.assertEqual(
            self.audio.convert_file(source, ".flac"),
            (True, "skipped (target already exists)"),
        )
        self.assertTrue(os.path.isfile(source))
        with open(target, "rb") as handle:
            self.assertEqual(handle.read(), b"broken")

    def _flac_available(self):
        if sys.platform != "win32":
            self.skipTest("the bundled libFLAC.dll is Windows-only")
        if self.audio._get_flac_encoder_lib() is None:
            self.skipTest("libFLAC.dll could not be loaded")

    def test_flac_round_trip(self):
        self._flac_available()
        source = self.path("tone.wav")
        samples = [int(12000 * ((index % 40) / 40.0 - 0.5)) for index in range(800)]
        write_wav(source, _pcm16(samples))
        # convert_file never deletes a user's file on its own: delete_original
        # defaults to False, and the add-on's own callers pass False on purpose
        # (handler.py keeps the source a conversion was made from). The removal
        # this test checks is the explicit "convert and drop the source" path,
        # so it has to ask for it - without the flag the file is meant to stay.
        self.assertEqual(
            self.audio.convert_file(source, ".flac", delete_original=True),
            (True, "converted"),
        )
        flac_path = self.path("tone.flac")
        self.assertTrue(os.path.isfile(flac_path))
        self.assertFalse(os.path.exists(source))
        decoded = self.wav_decode.decode_wav_to_float(source)
        self.assertIsNone(decoded)
        flac_samples, rate, channels = self.flac_decode.decode_flac_to_float(flac_path)
        self.assertEqual(rate, 8000)
        self.assertEqual(channels, 1)
        self.assertEqual(len(flac_samples), len(samples))

        self.assertEqual(
            self.audio.convert_file(flac_path, ".wav", delete_original=True),
            (True, "converted"),
        )
        self.assertTrue(os.path.isfile(source))
        self.assertFalse(os.path.exists(flac_path))
        back, _rate, _channels = self.wav_decode.decode_wav_to_float(source)
        self.assertEqual(len(back), len(samples))
        for index in (0, 100, 400, 799):
            self.assertAlmostEqual(back[index], samples[index] / 32768.0, delta=2e-3)

    def test_existing_valid_target_wins_and_source_is_removed(self):
        self._flac_available()
        first = self.path("dup.wav")
        write_wav(first, _pcm16([0, 4000]))
        # delete_original=True for the same reason as in test_flac_round_trip:
        # the source is only removed when the caller asks, and the duplicate-stem
        # report "converted (target already existed)" is exactly the asked-for
        # case (see AGENTS-HISTORY, the duplicate-stem round).
        self.assertEqual(
            self.audio.convert_file(first, ".flac", delete_original=True),
            (True, "converted"),
        )
        second = self.path("dup.wav")
        write_wav(second, _pcm16([0, 4000]))
        self.assertEqual(
            self.audio.convert_file(second, ".flac", delete_original=True),
            (True, "converted (target already existed)"),
        )
        self.assertFalse(os.path.exists(second))
        self.assertTrue(os.path.isfile(self.path("dup.flac")))

    def test_broken_flac_input_is_reported_not_raised(self):
        source = self.path("broken.flac")
        with open(source, "wb") as handle:
            handle.write(b"fLaC" + b"\x00" * 20)
        self.assertIsNone(self.flac_decode.decode_flac_to_float(source))
        self.assertEqual(self.audio.convert_file(source, ".wav"), (False, "decode failed"))

    def test_garbage_ogg_and_mp3_are_refused(self):
        ogg = support.load_module(
            UNSPOKEN + "/ogg_vorbis.py",
            "ataudio.ogg_vorbis",
            namespace_packages=PACKAGE,
            stubs={"logHandler": {"log": self.log}},
        )
        mp3 = support.load_module(
            UNSPOKEN + "/mp3_decode.py",
            "ataudio.mp3_decode",
            namespace_packages=PACKAGE,
            stubs={"logHandler": {"log": self.log}},
        )
        broken = self.path("broken.bin")
        with open(broken, "wb") as handle:
            handle.write(b"OggS" + b"\x00" * 16)
        self.assertIsNone(ogg.decode_ogg_to_float(broken))
        self.assertIsNone(mp3.decode_mp3_to_float(broken))
        self.assertIsNone(ogg.decode_ogg_to_float(self.path("absent.ogg")))
        self.assertIsNone(mp3.decode_mp3_to_float(self.path("absent.mp3")))


class TestThemeSoundResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        supported = {"wav", "ogg", "mp3", "flac"}
        cls.namespace = support.load_parts(
            "globalPlugins/audiothemes/handler.py",
            functions=("resolve_theme_sound_name",),
            extra_globals={"os": os, "SUPPORTED_FILE_TYPES": supported},
        )
        cls.resolve = staticmethod(cls.namespace["resolve_theme_sound_name"])

    def test_exact_name_is_returned(self):
        self.assertEqual(
            self.resolve({"button.wav"}, "button.wav"), "button.wav"
        )

    def test_missing_extension_defaults_to_wav(self):
        self.assertEqual(self.resolve({"button.wav"}, "button"), "button.wav")

    def test_converted_extension_is_found_by_stem(self):
        self.assertEqual(self.resolve({"button.flac"}, "button"), "button.flac")
        self.assertEqual(self.resolve({"button.ogg"}, "button.wav"), "button.ogg")

    def test_lookup_is_case_insensitive(self):
        self.assertEqual(self.resolve({"button.wav"}, "Button"), "button.wav")

    def test_unknown_sound_is_not_resolved(self):
        self.assertIsNone(self.resolve({"button.wav"}, "window.wav"))
        self.assertIsNone(self.resolve({"button.wav"}, "button.txt"))
        self.assertIsNone(self.resolve(set(), "button"))
        self.assertIsNone(self.resolve(None, "button"))

    def test_empty_request_is_not_resolved(self):
        self.assertIsNone(self.resolve({"button.wav"}, ""))
        self.assertIsNone(self.resolve({"button.wav"}, None))


if __name__ == "__main__":
    unittest.main()
