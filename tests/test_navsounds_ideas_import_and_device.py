# -*- coding: UTF-8 -*-
"""Ideas 3 and 4 from the NavigationSounds study.

3. A corrupt file in a pack is dropped on its own and counted, and the
   operating system's leftovers are not counted as theme files at all.
4. Changing NVDA's output device mid-session rebuilds the players, instead of
   keeping the sounds on the old device until NVDA restarts.
"""

import os
import tempfile
import unittest
import zipfile

import nvda_runtime


class JunkCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        import sys

        self.handler = sys.modules["globalPlugins.audiothemes.handler"]

    def test_os_leftovers_are_recognised(self):
        for name in (
            "__MACOSX/._button.ogg",
            "theme/.DS_Store",
            "theme/Thumbs.db",
            "theme/desktop.ini",
            ".git/config",
        ):
            self.assertTrue(self.handler.is_archive_junk(name), name)

    def test_a_real_sound_is_not_junk(self):
        for name in ("theme/button.ogg", "theme/typingSounds/a.wav"):
            self.assertFalse(self.handler.is_archive_junk(name), name)

    def test_extraction_skips_them(self):
        with tempfile.TemporaryDirectory() as folder:
            pack_path = os.path.join(folder, "pack.zip")
            with zipfile.ZipFile(pack_path, "w") as pack:
                pack.writestr("theme/button.ogg", b"x")
                pack.writestr("__MACOSX/._button.ogg", b"x")
                pack.writestr("theme/.DS_Store", b"x")
            dest = os.path.join(folder, "out")
            os.makedirs(dest)
            with zipfile.ZipFile(pack_path) as pack:
                written = self.handler.safe_extract_archive(pack, dest)
        self.assertEqual(1, written, "the operating system's leftovers were extracted")


class DropCase(JunkCase):
    def decode(self, path):
        if path.endswith("bad.wav"):
            raise OSError("corrupt")
        return ([0.0], 44100, 1)

    def test_an_unreadable_file_is_moved_aside_not_deleted(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("good.ogg", "bad.wav", "notes.txt"):
                with open(os.path.join(folder, name), "wb") as handle:
                    handle.write(b"x")
            dropped = self.handler.drop_unreadable_audio(folder, decoder=self.decode)
            remaining = sorted(os.listdir(folder))
            moved = os.path.join(folder, self.handler.DROPPED_FOLDER_NAME, "bad.wav")
            kept = os.path.isfile(moved)
        self.assertEqual(["bad.wav"], dropped)
        self.assertEqual(["dropped", "good.ogg", "notes.txt"], remaining)
        self.assertTrue(kept, "the user's file was deleted instead of moved aside")

    def test_a_file_in_a_sub_folder_keeps_its_place(self):
        with tempfile.TemporaryDirectory() as folder:
            sub = os.path.join(folder, "typingSounds")
            os.makedirs(sub)
            with open(os.path.join(sub, "bad.wav"), "wb") as handle:
                handle.write(b"x")
            self.handler.drop_unreadable_audio(folder, decoder=self.decode)
            moved = os.path.join(folder, "dropped", "typingSounds", "bad.wav")
            self.assertTrue(os.path.isfile(moved), moved)

    def test_a_pack_with_nothing_wrong_drops_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "good.ogg"), "wb") as handle:
                handle.write(b"x")
            self.assertEqual([], self.handler.drop_unreadable_audio(folder, decoder=self.decode))


class FakePlayer:
    """A wave player that records how it was retired."""

    def __init__(self, name, journal):
        self.name = name
        self.journal = journal
        self.stopped = 0
        self.closed = 0

    def stop(self):
        self.stopped += 1
        self.journal.append(("stop", self.name))

    def close(self):
        self.closed += 1
        self.journal.append(("close", self.name))

    def feed(self, data):
        pass


class DeviceCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        import sys

        self.module = sys.modules["globalPlugins.audiothemes.unspoken"]

    def player(self, feeding=False):
        """A stand-in carrying the real playback state and the real methods."""
        import threading

        journal = []
        module = self.module

        class Stands:
            _output_device = "Speakers"
            _last_device_check = 0.0
            _last_repair_time = 0.0
            _feed_failed = False
            _repairing = False
            rebuilds = 0

            def __init__(self):
                self.journal = journal
                self._feeding = feeding
                self._terminated = False
                self._playback_guard = threading.Lock()
                self._generation_lock = threading.Lock()
                self._generation = 0
                self.wave_player = FakePlayer("wave", journal)
                self.typing_players = [FakePlayer("typing", journal)]
                self._lane_players = [FakePlayer("lane", journal)]

            def _configured_output_device(self):
                return "Headphones"

            def create_wave_player(self):
                Stands.rebuilds += 1
                self.wave_player = FakePlayer("wave-new", journal)
                self.typing_players = [FakePlayer("typing-new", journal)]
                self._lane_players = [FakePlayer("lane-new", journal)]
                self._output_device = "Headphones"

        stands = Stands()
        for name in ("check_output_device", "_repair_player_if_needed", "_retire_players"):
            setattr(stands, name, getattr(module.UnspokenPlayer, name).__get__(stands))
        return stands

    def test_a_device_change_rebuilds_the_players(self):
        stands = self.player()
        self.assertTrue(stands.check_output_device())
        self.assertEqual(1, stands.rebuilds)

    def test_the_same_device_does_not_rebuild(self):
        stands = self.player()
        stands._configured_output_device = lambda: "Speakers"
        self.assertFalse(stands.check_output_device())
        self.assertEqual(0, stands.rebuilds)

    def test_a_burst_of_changes_rebuilds_once(self):
        stands = self.player()
        self.assertTrue(stands.check_output_device())
        stands._configured_output_device = lambda: "Headset"
        self.assertFalse(stands.check_output_device(), "rebuilt again inside the same second")
        self.assertEqual(1, stands.rebuilds)

    def test_the_old_players_are_stopped_then_closed_once_each(self):
        stands = self.player()
        stands.check_output_device()
        stops = [n for kind, n in stands.journal if kind == "stop"]
        closes = [n for kind, n in stands.journal if kind == "close"]
        self.assertEqual(["wave", "typing", "lane"], stops)
        self.assertEqual(["wave", "typing", "lane"], closes)
        self.assertEqual(len(stops), len(set(stops)), "a player was stopped more than once")
        self.assertEqual(len(closes), len(set(closes)), "a player was closed more than once")

    def test_every_stop_comes_before_every_close(self):
        stands = self.player()
        stands.check_output_device()
        kinds = [kind for kind, _n in stands.journal]
        last_stop = max(i for i, k in enumerate(kinds) if k == "stop")
        first_close = min(i for i, k in enumerate(kinds) if k == "close")
        self.assertLess(
            last_stop,
            first_close,
            "a player was closed while another was still playing",
        )

    def test_a_change_during_playback_does_not_close_the_player_in_use(self):
        stands = self.player(feeding=True)
        old = stands.wave_player
        self.assertTrue(stands.check_output_device(), "the change is still detected")
        self.assertEqual(0, stands.rebuilds, "rebuilt while a feed was in flight")
        self.assertEqual(0, old.stopped)
        self.assertEqual(0, old.closed)

        # The feed finishes; the next sound performs the deferred rebuild.
        stands._feeding = False
        stands._last_repair_time = 0.0
        stands._repair_player_if_needed()
        self.assertEqual(1, stands.rebuilds)
        self.assertEqual(1, old.stopped)
        self.assertEqual(1, old.closed)

    def test_a_change_during_playback_drops_the_sound_queued_for_the_old_device(self):
        stands = self.player(feeding=True)
        # What the audio worker does with an item it dequeued before the change.
        with stands._playback_guard:
            generation = stands._generation
        stands.check_output_device()
        with stands._playback_guard:
            still_current = generation == stands._generation
        self.assertFalse(
            still_current,
            "the queued sound would have been fed to the replaced player",
        )


if __name__ == "__main__":
    unittest.main()
