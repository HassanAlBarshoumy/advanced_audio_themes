# -*- coding: UTF-8 -*-
"""The add-on must stay light on a weak machine.

Four costs were measured on the 10.2 tree and are pinned here:

* a theme load decoded every file (86 for the shipped theme) on NVDA's main
  thread, at startup and again on every volume step;
* the volume was part of the signature that decides whether decoded audio is
  reused, so one volume step re-decoded the whole theme;
* the folder watch read and stat'ed every file in the theme folder on each
  check, four times a second in the worst case;
* the 250 ms navigation timer read the navigator object even while the
  browse-mode event source was dispatching, so the read was pure waste.

Nothing here asserts a timing: each test pins the *work* that was being done
(decodes, listings, navigator reads), which is what the measurements were about.
"""

import importlib
import os
import tempfile
import threading
import time
import types
import unittest

import nvda_runtime as rt

# Filled from NVDA's own roles when a test starts: the numbers used to be made
# up (10 and 11), which only worked while the harness invented role values.
BUTTON = None
LINK = None


class FakePlayer:
    """Records what was decoded and what was processed."""

    def __init__(self, fail=False):
        self.decoded = []
        self.prepared = []
        self.fail = fail
        self._play_cache = {}
        self._play_cache_lock = threading.Lock()
        self._play_file_cache = {}
        self._cache_lock = threading.Lock()

    def make_sound_object(self, path):
        self.decoded.append(os.path.basename(path))
        if self.fail:
            return None
        return {"path": path, "raw_data": [], "sample_rate": 44100, "channels": 1}

    def prepare_sound(self, sound):
        self.prepared.append(sound.get("path"))


class ThemeCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.hm = importlib.import_module("globalPlugins.audiothemes.handler")
        global BUTTON, LINK
        BUTTON = self.h.runtime.modules["controlTypes"][0].Role.BUTTON.value
        LINK = self.h.runtime.modules["controlTypes"][0].Role.LINK.value
        self.hm.role_name_to_int.setdefault("button", BUTTON)
        self.hm.role_name_to_int.setdefault("link", LINK)
        self.hm.role_int_to_name.setdefault(BUTTON, "button")
        self.hm.role_int_to_name.setdefault(LINK, "link")
        self.player = FakePlayer()
        self._tmp = tempfile.TemporaryDirectory()
        self.directory = self._tmp.name
        self.theme = self.hm.AudioTheme("Test", self.directory, "me", "")

    def tearDown(self):
        self._tmp.cleanup()
        self.h.__exit__(None, None, None)

    def write(self, name):
        path = os.path.join(self.directory, name)
        with open(path, "wb") as handle:
            handle.write(b"sound")
        return path

    def count_threads(self):
        """Every thread the prefetch asks for, and the thread itself.

        ``threading.active_count()`` answered "does the process have one more
        thread right now", which another test's leftover thread can move either
        way, and which also passes when the thread was started and finished
        between the two reads. The counter answers the question the test is
        really asking: was a thread asked for at all.
        """
        created = []
        real = self.hm._new_thread

        def factory(*args, **kwargs):
            thread = real(*args, **kwargs)
            created.append((kwargs.get("name"), thread))
            return thread

        self.hm._new_thread = factory
        self.addCleanup(setattr, self.hm, "_new_thread", real)
        return created

    @staticmethod
    def join_all(created):
        for _name, thread in created:
            thread.join(10)


class TestLazyThemeLoad(ThemeCase):
    def test_a_lazy_load_decodes_nothing(self):
        self.write("button.ogg")
        self.write("link.ogg")
        self.theme.load(self.player, lazy=True)
        self.assertEqual([], self.player.decoded)
        self.assertEqual(2, len(self.theme.sounds))
        self.assertIn(BUTTON, self.theme.sounds)

    def test_the_first_read_decodes_only_that_sound(self):
        self.write("button.ogg")
        self.write("link.ogg")
        self.theme.load(self.player, lazy=True)
        self.assertTrue(self.theme.sounds[BUTTON].get("path").endswith("button.ogg"))
        self.assertEqual(["button.ogg"], self.player.decoded)

    def test_a_lazy_sound_reads_like_an_ordinary_sound_dict(self):
        self.write("button.ogg")
        self.theme.load(self.player, lazy=True)
        sound = self.theme.sounds[BUTTON]
        self.assertIsInstance(sound, dict)
        self.assertEqual(44100, sound["sample_rate"])
        self.assertEqual([], sound.get("raw_data"))
        # Second read: already decoded, nothing more is opened.
        self.assertEqual("button.ogg", os.path.basename(sound["path"]))
        self.assertEqual(["button.ogg"], self.player.decoded)

    def test_a_sound_that_will_not_decode_does_not_crash_the_read(self):
        self.write("button.ogg")
        self.player.fail = True
        self.theme.load(self.player, lazy=True)
        sound = self.theme.sounds[BUTTON]
        self.assertEqual(None, sound.get("raw_data"))
        self.assertTrue(sound.get("path").endswith("button.ogg"))

    def test_an_eager_load_still_decodes_everything(self):
        self.write("button.ogg")
        self.write("link.ogg")
        self.theme.load(self.player)
        self.assertEqual(["button.ogg", "link.ogg"], self.player.decoded)


class TestThemePrefetch(ThemeCase):
    def handler_for(self, player):
        """The real prefetch method on the test harness's handler."""
        handler = self.h.handler
        handler.player = player
        handler._cached_config = dict(handler._cached_config)
        handler._cached_config["theme_prefetch"] = True
        handler._closed = False
        handler.active_theme = self.theme
        handler._start_theme_prefetch = types.MethodType(
            self.hm.AudioThemesHandler._start_theme_prefetch, handler
        )
        return handler

    def wait_for(self, predicate, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.005)
        return predicate()

    def test_the_prefetch_decodes_and_processes_every_sound(self):
        for name in ("button.ogg", "link.ogg"):
            self.write(name)
        self.theme.load(self.player, lazy=True)
        handler = self.handler_for(self.player)
        created = self.count_threads()
        handler._start_theme_prefetch(self.theme)
        self.assertEqual(1, len(created), "the prefetch never asked for a thread")
        self.join_all(created)
        self.assertEqual(2, len(self.player.prepared))
        self.assertEqual(2, len(self.player.decoded))

    def test_a_theme_that_is_not_lazy_starts_no_thread(self):
        self.write("button.ogg")
        self.theme.load(self.player)
        created = self.count_threads()
        handler = self.handler_for(self.player)
        handler._start_theme_prefetch(self.theme)
        self.assertEqual([], created, "an already decoded theme started a prefetch thread")
        self.assertEqual(["button.ogg"], self.player.decoded)

    def test_closing_the_handler_stops_the_prefetch(self):
        for name in ("button.ogg", "link.ogg"):
            self.write(name)
        self.theme.load(self.player, lazy=True)
        handler = self.handler_for(self.player)
        generation = getattr(handler, "_prefetch_generation", 0)
        handler.close = types.MethodType(self.hm.AudioThemesHandler.close, handler)
        # The fake handler lacks the rest of the handler state close() tidies up.
        handler._system_monitor_timer = None
        handler._system_monitor = None
        handler._frenzy_mod = None
        handler._utils_mod_cache = None
        handler._NVDA_getPropertiesSpeech = None
        handler._registered_actions = ()
        handler._config_lock = threading.RLock()
        handler._theme_cache = {}
        handler._app_profiles_cache = {}
        handler.close()
        self.assertGreater(handler._prefetch_generation, generation)
        created = self.count_threads()
        handler._start_theme_prefetch(self.theme)
        self.join_all(created)
        self.assertEqual([], self.player.decoded)


class TestAudioSignatures(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.hm = importlib.import_module("globalPlugins.audiothemes.handler")

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def signatures(self, user=None, unspoken=None):
        user_config = {"volume": 20, "use_synth_volume": False, "audio3d": False,
                       "output_mode": "stereo"}
        unspoken_cfg = {"TrimSilence": False, "BassBoost": False, "RoomSize": 100,
                        "Reverb": False}
        user_config.update(user or {})
        unspoken_cfg.update(unspoken or {})
        return self.hm.audio_signatures(user_config, unspoken_cfg)

    def test_a_volume_step_does_not_change_the_decode_signature(self):
        before, _ = self.signatures()
        after, _ = self.signatures({"volume": 60})
        self.assertEqual(before, after)

    def test_the_synth_volume_setting_does_not_change_it_either(self):
        before, _ = self.signatures()
        after, _ = self.signatures({"use_synth_volume": True})
        self.assertEqual(before, after)

    def test_a_processing_change_does_change_the_decode_signature(self):
        before, _ = self.signatures()
        after, _ = self.signatures(unspoken={"BassBoost": True})
        self.assertNotEqual(before, after)

    def test_reverb_geometry_only_changes_the_play_signature(self):
        decode_before, play_before = self.signatures()
        decode_after, play_after = self.signatures(unspoken={"RoomSize": 40})
        self.assertEqual(decode_before, decode_after)
        self.assertNotEqual(play_before, play_after)

    def test_3d_only_changes_the_play_signature(self):
        decode_before, play_before = self.signatures()
        decode_after, play_after = self.signatures({"audio3d": True})
        self.assertEqual(decode_before, decode_after)
        self.assertNotEqual(play_before, play_after)


class TestFolderWatchIsCheap(ThemeCase):
    def handler_for(self, listings):
        handler = self.h.handler
        handler.active_theme = self.theme
        handler._cached_config = dict(handler._cached_config)
        handler._cached_config["theme_folder_watch"] = True
        handler._closed = False

        def counted():
            # A fresh value each time, so "listed" and "changed" are the same
            # question here: the point of the test is how often it is listed.
            listings.append(1)
            return "listing-%d" % len(listings)

        self.theme.folder_signature_now = counted
        handler.theme_folder_changed = types.MethodType(
            self.hm.AudioThemesHandler.theme_folder_changed, handler
        )
        return handler

    def setUp(self):
        super().setUp()
        self.hm._last_theme_folder_stat = None
        self.hm._last_theme_full_check = 0.0

    def test_an_unchanged_folder_is_not_listed_again(self):
        self.write("button.ogg")
        self.theme.folder_signature = "same"
        listings = []
        handler = self.handler_for(listings)
        self.assertTrue(handler.theme_folder_changed())  # first: full listing
        self.assertEqual(1, len(listings))
        self.assertFalse(handler.theme_folder_changed())  # cheap: folder unchanged
        self.assertEqual(1, len(listings))

    def test_an_added_file_is_noticed_on_the_next_check(self):
        self.write("button.ogg")
        self.theme.folder_signature = "same"
        listings = []
        handler = self.handler_for(listings)
        handler.theme_folder_changed()
        self.assertEqual(1, len(listings))
        self.write("link.ogg")  # the folder's own timestamp changes
        self.assertTrue(handler.theme_folder_changed())
        self.assertEqual(2, len(listings))

    def test_the_full_listing_still_runs_when_the_slow_stage_is_due(self):
        self.write("button.ogg")
        self.theme.folder_signature = "same"
        listings = []
        handler = self.handler_for(listings)
        handler.theme_folder_changed()
        self.assertEqual(1, len(listings))
        self.hm._last_theme_full_check = 0.0  # the 15 s slow stage is due
        handler.theme_folder_changed()
        self.assertEqual(2, len(listings))


class TestNavigationTimerSkipsTheRead(ThemeCase):
    def setUp(self):
        super().setUp()
        self.h2 = rt.harness()
        self.h2.__enter__()
        self.plugin = self.h2.plugin
        self.handler = self.h2.handler
        self.handler.active_theme = self.theme
        self.handler._cached_config = dict(self.handler._cached_config)
        self.handler._cached_config["enable_audio_themes"] = True
        self.handler._cached_config["browse_nav_engine"] = "auto"
        self.handler._cached_config["arrow_nav_sounds"] = True
        api = self.h2.runtime.modules["api"][0]
        self.reads = []
        real = api.getNavigatorObject

        def counted(*args, **kwargs):
            self.reads.append(1)
            return real(*args, **kwargs)

        api.getNavigatorObject = counted

    def tearDown(self):
        self.h2.__exit__(None, None, None)
        super().tearDown()

    def test_the_navigator_is_not_read_while_the_event_owns_dispatch(self):
        self.plugin._has_browse_move_ep = True
        self.plugin._last_browse_move_event = time.monotonic()
        self.plugin._onNavigationTimer(None)
        self.assertEqual([], self.reads)
        self.assertTrue(self.plugin._nav_timer_resync)

    def test_the_first_quiet_tick_re_seeds_without_playing(self):
        self.plugin._has_browse_move_ep = True
        self.plugin._last_browse_move_event = time.monotonic()
        self.plugin._onNavigationTimer(None)
        # The event source goes quiet: the timer takes over again.
        self.plugin._last_browse_move_event = 0.0
        self.plugin._onNavigationTimer(None)
        self.assertEqual(1, len(self.reads))
        self.assertFalse(self.plugin._nav_timer_resync)
        self.assertIs(self.plugin._last_navigator_object,
                      self.h2.runtime.modules["api"][0].getNavigatorObject())
        self.assertEqual([], self.handler.theme_sounds)

    def test_without_the_event_source_the_timer_reads_and_dispatches(self):
        self.plugin._has_browse_move_ep = False
        self.plugin._onNavigationTimer(None)
        self.assertEqual(1, len(self.reads))


if __name__ == "__main__":
    unittest.main()
