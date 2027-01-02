# -*- coding: UTF-8 -*-
"""A decoder whose library did not load is one problem, not one per file.

If libvorbisfile cannot be loaded (an antivirus quarantine, a damaged DLL, a
half-extracted package) every Ogg file fails the same way.  The user used to
hear one sentence per file - "83 sound files could not be decoded and are
skipped (alert.ogg, application.ogg, ...)" - which says the files are broken
when in fact the decoder is missing.  FFmpeg was only tried when the user had
already enabled it, so a machine with FFmpeg installed still went silent.

Now: the scan records which decoders are missing, the report says so once with
the format and the number of files, and the files of that format are tried
through FFmpeg even when the FFmpeg option is off.
"""

import array
import os
import shutil
import unittest

import support
import nvda_runtime


class MissingDecoderCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import handler, unspoken

        self.handler = handler
        self.unspoken = unspoken
        self.ogg = unspoken.ogg_vorbis
        self.tmp = os.path.join(support.ROOT, "tests", "_missing_decoder_tmp")
        os.makedirs(self.tmp, exist_ok=True)
        # A theme that is all Ogg, which is what the shipped Default theme is.
        for name in ("button.ogg", "listitem.ogg", "heading.ogg"):
            with open(os.path.join(self.tmp, name), "wb") as handle:
                handle.write(b"OggS not really")
        self._saved = (self.ogg._ogg_lib, self.ogg._vorbis_lib, self.ogg._vorbisfile_lib)
        self.ogg._ogg_lib = None
        self.ogg._vorbis_lib = None
        self.ogg._vorbisfile_lib = None

    def tearDown(self):
        for _player in getattr(self, "_players", []):
            try:
                _player.terminate()
            except Exception:
                pass
        self.ogg._ogg_lib, self.ogg._vorbis_lib, self.ogg._vorbisfile_lib = self._saved
        self.unspoken._reported_missing_decoders.clear()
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

    def test_the_decoder_knows_it_is_missing(self):
        self.assertFalse(self.unspoken.native_decoder_available("ogg"))
        self.assertTrue(self.unspoken.native_decoder_available("wav"))

    def test_the_scan_groups_the_files_by_decoder(self):
        player = self.make_player()
        result = self.handler.scan_theme_sounds(
            self.tmp, player, supported=self.handler.get_active_file_types()
        )
        self.assertEqual([("ogg", 3)], result["missing_decoders"])

    def test_the_report_says_it_once_instead_of_once_per_file(self):
        theme = self.handler.AudioTheme(
            name="Default", directory=self.tmp, author="tester", summary=""
        )
        theme.load(self.make_player())
        message = theme.gap_message
        self.assertIn("Ogg Vorbis", message)
        self.assertIn("3", message)
        for name in ("button.ogg", "listitem.ogg", "heading.ogg"):
            self.assertNotIn(
                name, message, "the report still lists the files one by one"
            )

    def test_a_working_theme_says_nothing_about_decoders(self):
        player = self.make_player()
        with open(os.path.join(self.tmp, "ok.wav"), "wb") as handle:
            handle.write(b"RIFF")
        # The decoder is back (on this machine the DLLs never load, so the
        # availability check itself is what gets replaced).
        original = self.handler.native_decoder_available
        self.handler.native_decoder_available = lambda ext: True
        try:
            result = self.handler.scan_theme_sounds(
                self.tmp, player, supported=self.handler.get_active_file_types()
            )
        finally:
            self.handler.native_decoder_available = original
        self.assertEqual([], result["missing_decoders"])
        self.assertEqual("", self.handler.missing_decoders_message("Default", []))

    def test_ffmpeg_is_tried_for_a_missing_decoder(self):
        """The FFmpeg option is off, and the sound still decodes."""
        player = self.make_player()
        player._cached_config["enable_ffmpeg"] = False
        calls = []

        def fake_decode(path):
            calls.append(path)
            return (array.array("f", [0.0, 0.5, -0.5, 0.0]), 44100, 1)

        original = self.unspoken.ffmpeg_utils.decode_with_ffmpeg
        self.unspoken.ffmpeg_utils.decode_with_ffmpeg = fake_decode
        try:
            sound = player.make_sound_object(os.path.join(self.tmp, "button.ogg"))
        finally:
            self.unspoken.ffmpeg_utils.decode_with_ffmpeg = original
        self.assertEqual(1, len(calls), "FFmpeg was not tried for the missing decoder")
        self.assertIsNotNone(sound)
        self.assertEqual(44100, sound["sample_rate"])

    def test_without_ffmpeg_the_sound_is_simply_absent(self):
        player = self.make_player()
        player._cached_config["enable_ffmpeg"] = False
        original = self.unspoken.ffmpeg_utils.decode_with_ffmpeg
        self.unspoken.ffmpeg_utils.decode_with_ffmpeg = lambda path: None
        try:
            sound = player.make_sound_object(os.path.join(self.tmp, "button.ogg"))
        finally:
            self.unspoken.ffmpeg_utils.decode_with_ffmpeg = original
        self.assertIsNone(sound)


if __name__ == "__main__":
    unittest.main()
