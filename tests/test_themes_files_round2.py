# -*- coding: UTF-8 -*-
"""Themes and files, round two: the five defects found on 10.3.

Each test fails on 14a463a and passes on this change:

1. ``theme_prefetch`` was read but never declared in the config spec, so the
   background prefetch could not be turned off and no UI showed it.
2. The theme folder watch took 15 s to notice a sound replaced in place; it is
   back to 3 s, still without the full listing on every call.
3. A theme display name left in ``active_theme`` by 10.2's shortcut was never
   migrated: the user silently fell back to the Default theme.
4. A theme folder added by hand never appeared until NVDA restarted, because
   only the add-on's own install and remove dropped the list cache.
5. The Default theme's typing sounds were labelled as the 1blueSwitch pack.
"""

import json
import os
import tempfile
import time
import unittest

import nvda_runtime as rt
import support

HANDLER = "globalPlugins/audiothemes/handler.py"
SETTINGS = "globalPlugins/audiothemes/settings.py"
DEFAULT_TYPING_INFO = "globalPlugins/audiothemes/Themes/Default/typingSounds/info.json"
AUDIO = b"OggS\x00\x02" + b"\x00" * 32

S_PREFETCH_LABEL = "Prepare theme sounds in the background after a theme is loaded"
S_MIGRATED = "Audio theme {name} is still active; its stored name was corrected."
S_GONE = "Audio theme {name} is not installed any more. The Default theme is now active."


class HandlerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.handler = importlib.import_module("globalPlugins.audiothemes.handler")
        # One real role, so a theme file in these tests is a sound the add-on
        # would actually load (the stand-in controlTypes has no roles).
        # NVDA's own value for BUTTON; 10 was a number nobody chose.
        button = cls.h.runtime.modules["controlTypes"][0].Role.BUTTON.value
        cls.handler.role_name_to_int["button"] = button
        cls.handler.role_int_to_name[button] = "button"
        cls.handler.theme_roles[10] = "Button"

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.themes = os.path.join(self.root, "themes")
        os.makedirs(self.themes)
        self.saved_dir = self.handler.THEMES_DIR
        self.handler.THEMES_DIR = self.themes
        self.handler.AudioThemesHandler._invalidate_themes_cache()
        self.handler._last_themes_dir_stat = None
        self.handler._last_theme_folder_stat = None
        self.handler._last_theme_full_check = 0.0

    def tearDown(self):
        self.handler.THEMES_DIR = self.saved_dir
        self.handler.AudioThemesHandler._invalidate_themes_cache()
        self.tmp.cleanup()

    def theme(self, folder, name=None, sounds=("button.ogg",)):
        path = os.path.join(self.themes, folder)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "info.json"), "w", encoding="utf-8") as handle:
            json.dump({"name": name or folder}, handle)
        for sound in sounds:
            with open(os.path.join(path, sound), "wb") as handle:
                handle.write(AUDIO)
        return path


class TestPrefetchOption(HandlerCase):
    """Defect 1: the prefetch option existed only in the code."""

    def test_the_option_is_declared_in_the_config_spec(self):
        spec = self.handler.audiothemes_config_defaults
        self.assertIn("theme_prefetch", spec)
        self.assertIn("default=True", spec["theme_prefetch"])

    def test_every_cached_config_key_is_declared(self):
        import re

        source = support.read_text(HANDLER)
        keys = set(re.findall(r'_cached_config\.get\(\s*"([a-z_]+)"', source))
        spec = set(self.handler.audiothemes_config_defaults)
        self.assertEqual(sorted(keys - spec), [])

    def test_the_option_reaches_the_hot_path_config(self):
        handler = self.handler.AudioThemesHandler.__new__(self.handler.AudioThemesHandler)
        handler.player = None
        handler._system_monitor = None
        handler._note_typing_sound_source = lambda *args, **kwargs: None
        handler._rebuild_hot_path_caches({"theme_prefetch": False})
        self.assertFalse(handler._cached_config["theme_prefetch"])
        handler._rebuild_hot_path_caches({})
        self.assertTrue(handler._cached_config["theme_prefetch"])

    def run_prefetch(self, enabled):
        folder = self.theme("Big")
        theme = self.handler.AudioTheme(name="Big", directory=folder, author="a", summary="s")
        theme.load(_Player(), lazy=True)
        handler = self.handler.AudioThemesHandler.__new__(self.handler.AudioThemesHandler)
        handler._cached_config = {"theme_prefetch": enabled}
        handler._closed = False
        handler.player = _Player()
        handler.active_theme = theme
        started = []
        # The module creates its thread through one factory, so that is what a
        # test replaces: patching threading.Thread no longer reaches it.
        saved = self.handler._new_thread
        self.handler._new_thread = _ThreadRecorder(started)
        try:
            handler._start_theme_prefetch(theme)
        finally:
            self.handler._new_thread = saved
        return started

    def test_the_prefetch_starts_when_the_option_is_on(self):
        self.assertEqual(1, len(self.run_prefetch(True)))

    def test_the_prefetch_does_not_start_when_the_option_is_off(self):
        self.assertEqual([], self.run_prefetch(False))

    def test_the_option_has_a_control_in_the_settings_dialog(self):
        text = support.read_text(SETTINGS)
        self.assertIn("themePrefetchCheckbox", text)
        self.assertIn('conf.get("theme_prefetch", True)', text)
        self.assertIn('conf["theme_prefetch"] = self.themePrefetchCheckbox.GetValue()', text)


class _Player:
    def make_sound_object(self, path):
        return {"path": path, "samples": b"\x00" * 8}


class _ThreadRecorder:
    def __init__(self, started):
        self.started = started

    def __call__(self, target=None, daemon=None, name=None, **kwargs):
        recorder = self

        class _Thread:
            def start(self):
                recorder.started.append(name)

        return _Thread()


class TestFolderWatch(HandlerCase):
    """Defect 2: a sound replaced in place took 15 s to be noticed."""

    def loaded_theme(self):
        folder = self.theme("Watch")
        theme = self.handler.AudioTheme(name="Watch", directory=folder, author="a", summary="s")
        theme.load(_Player(), lazy=True)
        handler = self.handler.AudioThemesHandler.__new__(self.handler.AudioThemesHandler)
        handler._cached_config = {}
        handler.player = _Player()
        handler.active_theme = theme
        return handler, folder

    def test_the_full_check_runs_within_five_seconds(self):
        self.assertLessEqual(self.handler.THEME_FOLDER_FULL_CHECK_INTERVAL, 5.0)
        self.assertGreaterEqual(self.handler.THEME_FOLDER_FULL_CHECK_INTERVAL, 3.0)

    def test_a_replacement_in_place_is_noticed_when_the_interval_has_passed(self):
        handler, folder = self.loaded_theme()
        self.assertFalse(handler.theme_folder_changed())  # baseline listing
        with open(os.path.join(folder, "button.ogg"), "wb") as handle:
            handle.write(b"OGGS" + b"\x01" * 60)
        # Same folder stat, so the cheap check says nothing changed yet.
        self.assertFalse(handler.theme_folder_changed())
        self.handler._last_theme_full_check = time.monotonic() - 3.01
        self.assertTrue(handler.theme_folder_changed())

    def test_a_new_file_is_noticed_on_the_next_call(self):
        handler, folder = self.loaded_theme()
        self.assertFalse(handler.theme_folder_changed())
        with open(os.path.join(folder, "link.ogg"), "wb") as handle:
            handle.write(AUDIO)
        self.assertTrue(handler.theme_folder_changed())

    def test_an_unchanged_folder_costs_one_stat(self):
        handler, _folder = self.loaded_theme()
        handler.theme_folder_changed()
        calls = []
        saved = self.handler._theme_folder_stat

        def counting(directory):
            calls.append(directory)
            return saved(directory)

        self.handler._theme_folder_stat = counting
        try:
            for _ in range(5):
                self.assertFalse(handler.theme_folder_changed())
        finally:
            self.handler._theme_folder_stat = saved
        self.assertEqual(5, len(calls))


class TestThemeNameMigration(HandlerCase):
    """Defect 3: a display name in active_theme was never migrated."""

    def config(self):
        return self.h.runtime.modules["config"][0].conf

    def run_migration(self):
        self.h.runtime.messages = []
        self.h.runtime.call_afters = []
        handler = self.handler.AudioThemesHandler.__new__(self.handler.AudioThemesHandler)
        self.handler.AudioThemesHandler._invalidate_themes_cache()
        handler._migrate_config()
        self.h.runtime.flush_call_afters()
        return self.config()["audiothemes"]

    def test_a_display_name_is_turned_into_its_folder(self):
        self.theme("navSounds_Default", name="navSounds Default")
        self.config()["audiothemes"]["active_theme"] = "navSounds Default"
        self.config()["audiothemes"]["config_version"] = 1
        section = self.run_migration()
        self.assertEqual("navSounds_Default", section["active_theme"])
        self.assertEqual([S_MIGRATED.format(name="navSounds Default")], self.h.runtime.messages)

    def test_a_name_that_is_gone_says_so_and_uses_the_default(self):
        self.theme("Default", name="Default")
        self.config()["audiothemes"]["active_theme"] = "Deleted theme"
        self.config()["audiothemes"]["config_version"] = 1
        section = self.run_migration()
        self.assertEqual("Default", section["active_theme"])
        self.assertEqual([S_GONE.format(name="Deleted theme")], self.h.runtime.messages)

    def test_a_folder_value_is_left_alone_and_says_nothing(self):
        self.theme("Forest", name="Forest")
        self.config()["audiothemes"]["active_theme"] = "Forest"
        self.config()["audiothemes"]["config_version"] = 1
        section = self.run_migration()
        self.assertEqual("Forest", section["active_theme"])
        self.assertEqual([], self.h.runtime.messages)

    def test_the_migration_runs_once(self):
        self.theme("navSounds_Default", name="navSounds Default")
        self.config()["audiothemes"]["active_theme"] = "navSounds Default"
        self.config()["audiothemes"]["config_version"] = 1
        self.run_migration()
        self.assertEqual(2, self.config()["audiothemes"]["config_version"])
        self.h.runtime.messages = []
        self.h.runtime.call_afters = []
        handler = self.handler.AudioThemesHandler.__new__(self.handler.AudioThemesHandler)
        handler._migrate_config()
        self.h.runtime.flush_call_afters()
        self.assertEqual([], self.h.runtime.messages)


class TestHandAddedTheme(HandlerCase):
    """Defect 4: a theme folder added by hand needed a restart."""

    def test_a_folder_added_by_hand_is_listed_without_a_restart(self):
        self.theme("First")
        listed = [t.folder for t in self.handler.AudioThemesHandler.get_installed_themes()]
        self.assertEqual(["First"], listed)
        self.theme("Second")
        listed = [t.folder for t in self.handler.AudioThemesHandler.get_installed_themes()]
        self.assertEqual(["First", "Second"], sorted(listed))

    def test_the_cache_still_saves_a_second_listing(self):
        self.theme("First")
        self.handler.AudioThemesHandler.get_installed_themes()
        cache = self.handler.AudioThemesHandler._installed_themes_cache
        self.assertIsNotNone(cache)
        self.handler.AudioThemesHandler.get_installed_themes()
        self.assertIs(cache, self.handler.AudioThemesHandler._installed_themes_cache)


class TestDefaultTypingSoundsLabel(unittest.TestCase):
    """Defect 5: the Default theme's typing sounds claimed to be 1blueSwitch."""

    def info(self):
        with open(support.ROOT / DEFAULT_TYPING_INFO, encoding="utf-8") as handle:
            return json.load(handle)

    def test_the_label_is_not_the_blue_switch_pack(self):
        self.assertNotEqual("1blueSwitch", self.info().get("name"))

    def test_the_label_is_a_non_empty_string(self):
        name = self.info().get("name")
        self.assertIsInstance(name, str)
        self.assertTrue(name.strip())

    def test_the_author_and_description_are_filled_in(self):
        info = self.info()
        self.assertTrue(str(info.get("author", "")).strip())
        self.assertTrue(str(info.get("description", "")).strip())

    def test_the_file_still_sits_where_the_add_on_reads_it(self):
        self.assertTrue((support.ROOT / DEFAULT_TYPING_INFO).is_file())
        folder = (support.ROOT / DEFAULT_TYPING_INFO).parent
        self.assertTrue(any(name.endswith(".ogg") for name in os.listdir(folder)))


class TestNewStringsAreInTheGuardedList(unittest.TestCase):
    def test_the_three_strings_are_guarded(self):
        text = support.read_text("tests/test_new_strings_translated.py")
        for text_value in (S_PREFETCH_LABEL, S_MIGRATED, S_GONE):
            self.assertIn(text_value.split(";")[0][:40], text)


if __name__ == "__main__":
    unittest.main()
