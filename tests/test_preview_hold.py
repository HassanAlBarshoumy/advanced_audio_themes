# -*- coding: UTF-8 -*-
"""A sound preview in the theme editor is not cut off by navigation sounds.

Both the preview and the theme sounds play through the same wave player, and
starting a theme sound stops whatever that player is playing.  So moving the
selection in the theme editor's sound list played the list item's own sound on
top of the preview: the preview started and then went quiet halfway.

While a preview plays, the theme sounds are now held back (``PreviewHold``),
and they come back when the preview's audio is over or when the user leaves the
dialog.  These tests drive the real player and the real dialog method.
"""

import queue
import threading
import unittest

import array as array_module
import importlib

import nvda_runtime as rt


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class FakeWavePlayer:
    def __init__(self):
        self.stops = 0
        self.played = []

    def stop(self):
        self.stops += 1

    def feed(self, data):
        self.played.append(data)


class TestPreviewHold(unittest.TestCase):
    """The holder on its own: it must expire, and it must never shrink."""

    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.clock = FakeClock()
        self.hold = importlib.import_module("globalPlugins.audiothemes.unspoken").PreviewHold(self.clock)

    def test_nothing_is_held_by_default(self):
        self.assertFalse(self.hold.active())

    def test_a_hold_blocks_until_its_time_is_up(self):
        self.hold.hold(1.0)
        self.assertTrue(self.hold.active())
        self.clock.advance(0.9)
        self.assertTrue(self.hold.active())
        self.clock.advance(0.2)
        self.assertFalse(self.hold.active())

    def test_a_second_hold_can_extend_but_never_shorten(self):
        self.hold.hold(2.0)
        self.clock.advance(0.5)
        self.hold.hold(0.1)  # a shorter preview must not cut the first one short
        self.clock.advance(1.0)
        self.assertTrue(self.hold.active())
        self.hold.hold(3.0)
        self.clock.advance(2.0)
        self.assertTrue(self.hold.active())

    def test_release_lets_sounds_through_at_once(self):
        self.hold.hold(30.0)
        self.assertTrue(self.hold.active())
        self.hold.release()
        self.assertFalse(self.hold.active())

    def test_a_nonsense_duration_is_ignored(self):
        self.hold.hold("soon")
        self.assertFalse(self.hold.active())

    def test_the_hold_length_comes_from_the_audio_length(self):
        unspoken = importlib.import_module("globalPlugins.audiothemes.unspoken")
        # 176400 bytes is exactly one second of 44100 Hz stereo 16 bit.
        self.assertAlmostEqual(1.25, unspoken._preview_seconds(b"\0" * 176400), places=3)
        self.assertAlmostEqual(0.25, unspoken._preview_seconds(b""), places=3)


class PlayerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.unspoken = importlib.import_module("globalPlugins.audiothemes.unspoken")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.clock = FakeClock()
        self.player = object.__new__(self.unspoken.UnspokenPlayer)
        self.player._cached_config = {"enable_audio_themes": True}
        self.player._last_gate = ""
        self.player._preview_hold = self.unspoken.PreviewHold(self.clock)
        self.player.wave_player = FakeWavePlayer()
        self.player._audio_queue = queue.Queue()
        self.player._generation_lock = threading.Lock()
        self.player._generation = 0
        self.player._last_queue_time = 0.0
        self.player._last_played_lock = threading.Lock()
        self.player._last_played_object = None
        self.player._last_played_time = 0.0
        self.player.audio3d = False
        self.player.volume = 100
        self.player.use_synth_volume = False

    def navigation_sound(self):
        # An empty sound stops play() right after the gates, which is where the
        # preview hold lives.
        return self.player.play({"name": "list item", "role": 0}, {})


class TestNavigationSoundWhilePreviewing(PlayerCase):
    def test_a_theme_sound_is_dropped_while_a_preview_plays(self):
        self.player.hold_for_preview(2.0)
        self.navigation_sound()
        self.assertEqual("preview", self.player._last_gate)
        self.assertEqual(0, self.player.wave_player.stops)
        self.assertTrue(self.player._audio_queue.empty())

    def test_the_same_sound_plays_again_when_the_preview_is_over(self):
        self.player.hold_for_preview(1.0)
        self.clock.advance(1.1)
        self.navigation_sound()
        self.assertNotEqual("preview", self.player._last_gate)

    def test_leaving_the_preview_lets_navigation_through_again(self):
        self.player.hold_for_preview(30.0)
        self.player.release_preview_hold()
        self.navigation_sound()
        self.assertNotEqual("preview", self.player._last_gate)

    def test_a_player_without_the_holder_still_works(self):
        # Older code paths build the player with ``object.__new__`` too.
        fresh = object.__new__(self.unspoken.UnspokenPlayer)
        fresh._cached_config = {"enable_audio_themes": True}
        fresh._last_gate = ""
        self.assertFalse(fresh._preview_hold_active())
        fresh.release_preview_hold()


class TestPreviewPlayback(PlayerCase):
    def setUp(self):
        super().setUp()
        self.player.volume = 100
        self.player.use_synth_volume = False
        self.player.audio3d = False
        self.player.steam_audio_active = False
        self.player._play_file_cache = {}
        self.player._cache_lock = threading.Lock()
        self.player._last_typing_time = 0.0
        self.player._typing_player_lock = threading.Lock()
        self.player.typing_players = [FakeWavePlayer()]
        self.player._typing_player_index = 0
        self.player._repair_player_if_needed = lambda: None
        self.sound = {
            "raw_data": None,
            "data": array_module.array("f", [0.0] * 44100),
            "sample_rate": 44100,
            "channels": 1,
            "path": "role.wav",
            "_processed": True,
        }
        self.player.make_sound_object = lambda path: dict(self.sound)
        self.player._ensure_processed = lambda sound: sound

    def test_a_preview_plays_and_holds_the_navigation_sounds(self):
        self.player.play_file("role.wav", preview=True)
        self.assertNotEqual("preview", self.player._last_gate)
        self.assertEqual(1, self.player.wave_player.stops)
        self.assertFalse(self.player._audio_queue.empty())
        self.assertTrue(self.player._preview_hold_active())

    def test_a_navigation_sound_is_not_allowed_to_start_a_preview_hold(self):
        self.player.play_file("role.wav")
        self.assertFalse(self.player._preview_hold_active())


class TestThemeEditorWiring(unittest.TestCase):
    """The dialog asks for a preview, and hands navigation back on the way out."""

    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.module = importlib.import_module("globalPlugins.audiothemes.studio.themes_blender")

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def dialog(self):
        class Button:
            def Enable(self, value):
                self.enabled = value

        class Entry:
            def __init__(self):
                self.src = "role.wav"
                self.role_label = "Button"

        class ListBox:
            def GetSelection(self):
                return 0

            def GetClientData(self, index):
                return Entry()

        class Player:
            def __init__(self):
                self.calls = []
                self.released = 0

            def play_file(self, path, **kwargs):
                self.calls.append((path, kwargs))

            def release_preview_hold(self):
                self.released += 1

        dialog = object.__new__(self.module.ThemeBlenderDialog)
        dialog.themeEntriesList = ListBox()
        dialog.player = Player()
        dialog.editButton = Button()
        dialog.removeButton = Button()
        return dialog

    def test_the_selection_change_asks_for_a_preview(self):
        dialog = self.dialog()
        dialog.onEntriesListSelectionChanged(None)
        self.assertEqual([("role.wav", {"preview": True})], dialog.player.calls)

    def test_closing_the_dialog_gives_navigation_back(self):
        dialog = self.dialog()
        dialog.is_dirty = lambda: False
        dialog.EndModal = lambda code: None
        dialog.onClose(None)
        self.assertEqual(1, dialog.player.released)

    def test_a_player_without_the_holder_does_not_break_closing(self):
        # The point is that closing still works, so the assertion is on the
        # close, not on the absence of an exception: a test with no assertion
        # passes when the method stops doing anything at all.
        dialog = self.dialog()
        dialog.player = object()
        dialog.is_dirty = lambda: False
        ended = []
        dialog.EndModal = ended.append
        dialog.onClose(None)
        self.assertEqual(1, len(ended), "the dialog never closed")


if __name__ == "__main__":
    unittest.main()
