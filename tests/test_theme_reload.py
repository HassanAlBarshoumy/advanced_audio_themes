# -*- coding: UTF-8 -*-
"""A theme sound that was deleted or replaced must stop being the old one.

The report: a sound file removed or replaced in the theme folder kept playing.
Three separate causes, all covered here:

* the theme was scanned only on a settings save or a theme switch, so a file
  deleted in Explorer stayed in memory until NVDA restarted;
* the player's processed-audio caches are keyed by file path, so a replaced
  file kept being served from them even after a rescan;
* when a role had two files (a replacement saved with another extension), the
  last name in alphabetical order won instead of the newest file.

Nothing here deletes or renames a theme file: the older file of a pair is
reported and ignored.
"""

import os
import tempfile
import threading
import unittest

import importlib
import types

import nvda_runtime as rt

# Filled from NVDA's own roles when a test starts: the numbers used to be made
# up (10 and 11), which only worked while the harness invented role values.
BUTTON = None
LINK = None
EDITABLETEXT = 15
# Two fixed timestamps, so "newest" never depends on how fast the test ran.
OLDER = 1_600_000_000_000_000_000
NEWER = 1_700_000_000_000_000_000


class FakePlayer:
    """Stands in for the audio player: records what it decoded."""

    def __init__(self):
        self.decoded = []
        self._play_cache = {}
        self._play_cache_lock = threading.Lock()
        self._play_file_cache = {}
        self._cache_lock = threading.Lock()

    def make_sound_object(self, path):
        self.decoded.append(os.path.basename(path))
        return {"path": path}


class ThemeCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        # Imported here: the add-on imports NVDA modules that only exist once
        # the test runtime is installed.
        self.hm = importlib.import_module("globalPlugins.audiothemes.handler")
        self.handler = self.h.handler
        # The fake controlTypes builds role members on first use, so the
        # add-on's name maps are empty at import while NVDA's are complete.
        global BUTTON, LINK
        BUTTON = self.h.runtime.modules["controlTypes"][0].Role.BUTTON.value
        LINK = self.h.runtime.modules["controlTypes"][0].Role.LINK.value
        self.hm.role_name_to_int.setdefault("button", BUTTON)
        self.hm.role_name_to_int.setdefault("link", LINK)
        self.hm.role_name_to_int.setdefault("editabletext", EDITABLETEXT)
        self.hm.role_int_to_name.setdefault(BUTTON, "button")
        self.hm.role_int_to_name.setdefault(LINK, "link")
        self.player = FakePlayer()
        self.handler.player = self.player
        self._tmp = tempfile.TemporaryDirectory()
        self.directory = self._tmp.name
        self.theme = self.hm.AudioTheme("Test", self.directory, "me", "")
        self.handler.active_theme = self.theme
        self.handler._audio_settings_signature = None
        # The harness replaces the handler with a fake; the reload code under
        # test is the real one, bound to it.
        for name in ("reload_active_theme", "theme_folder_changed", "_clear_player_caches"):
            setattr(
                self.handler,
                name,
                types.MethodType(getattr(self.hm.AudioThemesHandler, name), self.handler),
            )

    def tearDown(self):
        self._tmp.cleanup()
        self.h.__exit__(None, None, None)

    def write(self, name, content="sound", mtime=OLDER):
        path = os.path.join(self.directory, name)
        with open(path, "wb") as handle:
            handle.write(content.encode("utf-8"))
        os.utime(path, ns=(mtime, mtime))
        return path

    def load(self, reuse=False):
        self.theme.load(self.player, reuse=reuse, audio_sig=None)


class TestNewestFileWins(ThemeCase):
    def scan(self):
        return self.hm.scan_theme_sounds(
            self.directory, self.player, supported=self.hm.get_active_file_types()
        )

    def test_a_replacement_saved_with_another_extension_wins(self):
        # button.wav is the old sound, button.ogg replaced it. Alphabetically
        # the old code picked the wav and the old sound kept playing.
        self.write("button.wav", "old", OLDER)
        self.write("button.ogg", "new", NEWER)
        result = self.scan()
        self.assertTrue(result["sounds"][BUTTON]["path"].endswith("button.ogg"))
        self.assertEqual([("button.wav", "button.ogg")], result["shadowed"])

    def test_the_newest_wins_in_the_other_direction_too(self):
        self.write("button.ogg", "old", OLDER)
        self.write("button.wav", "new", NEWER)
        result = self.scan()
        self.assertTrue(result["sounds"][BUTTON]["path"].endswith("button.wav"))
        self.assertEqual([("button.ogg", "button.wav")], result["shadowed"])

    def test_only_the_file_that_plays_is_decoded(self):
        self.write("button.wav", "old", OLDER)
        self.write("button.ogg", "new", NEWER)
        self.scan()
        self.assertEqual(["button.ogg"], self.player.decoded)

    def test_the_official_name_still_beats_an_alias_whatever_the_dates(self):
        # An alias is the same sound under a misspelled name; it must not take
        # the role away from the official file even when it is newer.
        self.write("editabletext.ogg", "official", OLDER)
        self.write("edit_text.ogg", "alias", NEWER)
        result = self.scan()
        self.assertTrue(result["sounds"][self.hm.role_name_to_int["editabletext"]]["path"].endswith("editabletext.ogg"))
        self.assertEqual([], result["shadowed"])

    def test_a_single_file_is_still_loaded(self):
        self.write("button.ogg")
        result = self.scan()
        self.assertTrue(result["sounds"][BUTTON]["path"].endswith("button.ogg"))
        self.assertEqual([], result["shadowed"])


class TestThemeReload(ThemeCase):
    def test_a_deleted_file_stops_playing_after_a_reload(self):
        self.write("button.ogg")
        self.load()
        self.assertIn(BUTTON, self.theme.sounds)

        os.remove(os.path.join(self.directory, "button.ogg"))
        self.load(reuse=True)
        self.assertNotIn(BUTTON, self.theme.sounds)
        self.assertTrue(self.theme.last_load_changed)

    def test_a_replaced_file_is_decoded_again(self):
        self.write("button.ogg", "old")
        self.load()
        self.assertEqual(["button.ogg"], self.player.decoded)

        self.write("button.ogg", "new content", mtime=NEWER)
        self.load(reuse=True)
        self.assertEqual(["button.ogg", "button.ogg"], self.player.decoded)
        self.assertTrue(self.theme.last_load_changed)

    def test_a_settings_save_does_not_decode_anything_again(self):
        self.write("button.ogg")
        self.write("link.ogg")
        self.load()
        self.assertEqual(2, len(self.player.decoded))

        self.load(reuse=True)
        self.assertEqual(2, len(self.player.decoded))
        self.assertFalse(self.theme.last_load_changed)

    def test_a_deleted_theme_folder_stops_its_sounds(self):
        self.write("button.ogg")
        self.load()
        self.assertIn(BUTTON, self.theme.sounds)

        self._tmp.cleanup()
        self._tmp = tempfile.TemporaryDirectory()  # so tearDown has one
        self.theme.load(self.player, reuse=True, audio_sig=None)
        self.assertEqual({}, self.theme.sounds)
        self.assertTrue(self.theme.last_load_changed)

    def test_the_folder_signature_notices_an_added_file(self):
        self.write("button.ogg")
        self.load()
        self.assertEqual(self.theme.folder_signature_now(), self.theme.folder_signature)

        self.write("link.ogg")
        self.assertNotEqual(self.theme.folder_signature_now(), self.theme.folder_signature)

    def test_the_folder_signature_notices_a_replaced_file(self):
        self.write("button.ogg", "old")
        self.load()
        self.write("button.ogg", "a longer replacement", mtime=NEWER)
        self.assertNotEqual(self.theme.folder_signature_now(), self.theme.folder_signature)


class TestHandlerReload(ThemeCase):
    def test_a_changed_folder_clears_the_processed_audio_caches(self):
        self.write("button.ogg")
        self.load()
        self.player._play_cache[("x",)] = b"old audio"
        self.player._play_file_cache[("x",)] = b"old audio"

        self.write("button.ogg", "new content", mtime=NEWER)
        self.assertTrue(self.handler.reload_active_theme())
        self.assertEqual({}, self.player._play_cache)
        self.assertEqual({}, self.player._play_file_cache)

    def test_an_unchanged_folder_keeps_the_processed_audio_caches(self):
        self.write("button.ogg")
        self.load()
        self.player._play_cache[("x",)] = b"audio"

        self.assertFalse(self.handler.reload_active_theme())
        self.assertEqual({("x",): b"audio"}, self.player._play_cache)

    def test_theme_folder_changed_answers_what_the_folder_says(self):
        self.write("button.ogg")
        self.load()
        self.assertFalse(self.handler.theme_folder_changed())
        self.write("link.ogg")
        self.assertTrue(self.handler.theme_folder_changed())


class TestFolderWatch(ThemeCase):
    def watch(self):
        self.plugin_watch()
        return self.handler.active_theme

    def plugin_watch(self):
        # The plugin method, with the throttle window opened.
        self.h.plugin._last_theme_watch = 0.0
        self.h.plugin._watch_theme_folder()

    def test_a_deleted_sound_stops_without_a_settings_save(self):
        self.write("button.ogg")
        self.load()
        os.remove(os.path.join(self.directory, "button.ogg"))
        self.plugin_watch()
        self.assertNotIn(BUTTON, self.handler.active_theme.sounds)

    def test_the_watch_is_throttled(self):
        self.write("button.ogg")
        self.load()
        self.h.plugin._last_theme_watch = 0.0
        self.h.plugin._watch_theme_folder()
        self.write("link.ogg")
        # Inside the interval: the folder is not read again.
        self.h.plugin._watch_theme_folder()
        self.assertNotIn(LINK, self.handler.active_theme.sounds)
        # Past it: the new sound arrives.
        self.h.plugin._last_theme_watch = 0.0
        self.h.plugin._watch_theme_folder()
        self.assertIn(LINK, self.handler.active_theme.sounds)

    def test_the_watch_can_be_switched_off(self):
        self.h.handler._cached_config["theme_folder_watch"] = False
        self.write("button.ogg")
        self.load()
        os.remove(os.path.join(self.directory, "button.ogg"))
        self.plugin_watch()
        self.assertIn(BUTTON, self.handler.active_theme.sounds)

    def test_the_watch_costs_nothing_when_the_folder_did_not_change(self):
        self.write("button.ogg")
        self.load()
        self.assertEqual(1, len(self.player.decoded))
        self.plugin_watch()
        self.assertEqual(1, len(self.player.decoded))


if __name__ == "__main__":
    unittest.main()
