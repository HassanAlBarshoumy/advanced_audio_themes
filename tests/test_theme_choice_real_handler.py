# -*- coding: UTF-8 -*-
"""The theme choice is the base profile's, proved through the real code.

Four defects survived the whole suite because no test ever ran the add-on with
a configuration that has a base profile *and* a separate active profile: the
harness had one flat section, so a read of the base and a read of the aggregate
returned the same thing.  NVDA does not work that way - an app profile or a
spelling-errors profile carries its own copy of the section - and with a
profile active the add-on loaded that profile's theme, wrote the shortcut's
choice into the profile, and announced the opposite of what it had stored.

Here the configuration has both: ``base`` (profiles[0]) and ``profile`` (the
active one), and the aggregate section is the profile's, exactly as NVDA's
aggregation hands it over.
"""

import importlib
import unittest

import nvda_runtime as rt


class Theme:
    def __init__(self, folder, name=None):
        self.folder = folder
        self.name = name or folder.title()
        self.sounds = {}
        self.is_active = False
        self.loaded = 0

    def exists(self):
        return True

    def load(self, player, **kwargs):
        self.loaded += 1

    def __repr__(self):
        return "<theme %s>" % self.folder


class BaseAndProfileCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.handler = self.h.handler
        self.runtime = self.h.runtime
        self.addon = self.h.addon
        self.addon.scriptHandler.set_repeat_count(0)

        self.base = {"audiothemes": {}}
        self.profile = {"audiothemes": {}}
        # NVDA hands the add-on an aggregated section: with a profile active,
        # the profile's copy is what a plain config.conf[...] read returns.
        self.conf = self.h.conf
        self.conf.profiles = [self.base, self.profile]
        self.conf["audiothemes"] = self.profile["audiothemes"]

    def tearDown(self):
        self.h.__exit__(None, None, None)

    # -- helpers ---------------------------------------------------------
    def set_base(self, **values):
        self.base["audiothemes"].update(values)

    def set_profile(self, **values):
        self.profile["audiothemes"].update(values)

    def press(self, name):
        return getattr(self.plugin, "script_" + name)(rt.Gesture())

    def message(self):
        return self.runtime.last_message()


class TestWhichThemeLoads(BaseAndProfileCase):
    """get_active_theme runs for real; only its collaborators are stubbed."""

    def real_handler(self, *folders):
        handler_module = importlib.import_module("globalPlugins.audiothemes.handler")
        handler = object.__new__(handler_module.AudioThemesHandler)
        themes = {folder: Theme(folder) for folder in folders}
        handler.get_theme_from_folder = lambda folder: themes.get(folder)
        handler._ensure_player = lambda: None
        handler._audio_settings_signature = None
        handler._start_theme_prefetch = lambda theme: None
        handler.themes = themes
        return handler

    def test_the_base_theme_loads_while_a_profile_names_another(self):
        self.set_base(enable_audio_themes=True, active_theme="Default")
        self.set_profile(enable_audio_themes=True, active_theme="Rain")
        handler = self.real_handler("Default", "Rain")
        theme = handler.get_active_theme()
        self.assertIsNotNone(theme, "no theme loaded")
        self.assertEqual("Default", theme.folder)
        self.assertEqual(0, handler.themes["Rain"].loaded)

    def test_a_profile_cannot_turn_the_sounds_on_when_the_base_turned_them_off(self):
        self.set_base(enable_audio_themes=False, active_theme="Default")
        self.set_profile(enable_audio_themes=True, active_theme="Rain")
        handler = self.real_handler("Default", "Rain")
        self.assertIsNone(handler.get_active_theme())

    def test_a_string_false_in_the_base_keeps_the_sounds_off(self):
        # nvda.ini hands over the raw string; bool("False") is True, which would
        # have run the sounds for a user who turned them off.
        self.set_base(enable_audio_themes="False", active_theme="Default")
        self.set_profile(enable_audio_themes="True", active_theme="Rain")
        handler = self.real_handler("Default", "Rain")
        self.assertIsNone(handler.get_active_theme())

    def test_a_missing_base_theme_falls_back_to_default_in_the_base(self):
        self.set_base(enable_audio_themes=True, active_theme="Gone")
        self.set_profile(enable_audio_themes=True, active_theme="Rain")
        handler = self.real_handler("Default", "Rain")
        theme = handler.get_active_theme()
        self.assertEqual("Default", theme.folder)
        self.assertEqual("Default", self.base["audiothemes"]["active_theme"])
        self.assertNotIn("active_theme", self.profile["audiothemes"])


class TestShortcuts(BaseAndProfileCase):
    def installed(self, *folders):
        self.handler.themes = [Theme(folder) for folder in folders]

    def test_next_theme_writes_the_base_and_leaves_the_profile_alone(self):
        self.installed("Default", "Forest", "Ocean")
        self.set_base(active_theme="Default")
        self.set_profile(active_theme="Ocean")
        self.press("nextAudioTheme")
        self.assertEqual("Forest", self.base["audiothemes"]["active_theme"])
        # The copy the profile carried is dropped, so it can never shadow the
        # base value on the next profile switch.
        self.assertNotIn("active_theme", self.profile["audiothemes"])
        self.assertEqual("Forest", self.message())

    def test_next_theme_reads_the_base_not_the_profile(self):
        # Base is on Default and the profile says Ocean: the next theme after
        # Default is Forest.  Reading the profile would have moved to Default.
        self.installed("Default", "Forest", "Ocean")
        self.set_base(active_theme="Default")
        self.set_profile(active_theme="Ocean")
        self.press("nextAudioTheme")
        self.assertEqual("Forest", self.message())

    def test_previous_theme_writes_the_base(self):
        self.installed("Default", "Forest", "Ocean")
        self.set_base(active_theme="Ocean")
        self.set_profile(active_theme="Default")
        self.press("previousAudioTheme")
        self.assertEqual("Forest", self.base["audiothemes"]["active_theme"])
        self.assertNotIn("active_theme", self.profile["audiothemes"])

    def test_the_cycle_shortcut_writes_the_base(self):
        self.installed("Default", "Forest")
        self.set_base(active_theme="Default")
        self.set_profile(active_theme="Forest")
        self.press("cycleAudioThemes")
        self.assertEqual("Forest", self.base["audiothemes"]["active_theme"])

    def test_the_toggle_shortcut_flips_the_base_value(self):
        self.set_base(enable_audio_themes=True)
        self.set_profile(enable_audio_themes=True)
        self.press("toggleAudioThemes")
        self.assertIs(False, self.base["audiothemes"]["enable_audio_themes"])
        self.assertNotIn("enable_audio_themes", self.profile["audiothemes"])
        self.assertIn("Disable audio themes", self.message())

    def test_the_toggle_says_what_it_did_when_the_base_is_a_string(self):
        # The message used to follow the profile, so it said "enabled" while the
        # add-on kept reading a base value of "False" and stayed silent.
        self.set_base(enable_audio_themes="False")
        self.set_profile(enable_audio_themes="False")
        self.press("toggleAudioThemes")
        self.assertIs(True, self.base["audiothemes"]["enable_audio_themes"])
        self.assertIn("Enable audio themes", self.message())

    def test_the_tray_toggle_flips_the_base_value(self):
        self.set_base(enable_audio_themes=True)
        self.set_profile(enable_audio_themes=True)
        self.plugin.on_toggle_item_clicked(None)
        self.assertIs(False, self.base["audiothemes"]["enable_audio_themes"])
        self.assertIn("Audio themes disabled", self.message())


class TestProfilePurge(unittest.TestCase):
    """The two keys are removed from every profile file on disk, once."""

    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.utils = importlib.import_module("globalPlugins.audiothemes.utils")
        self.tmp = __import__("tempfile").TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = self.h.runtime.modules["globalVars"][0].appArgs.configPath
        self.h.runtime.modules["globalVars"][0].appArgs.configPath = self.tmp.name

    def tearDown(self):
        self.h.runtime.modules["globalVars"][0].appArgs.configPath = self.saved
        self.h.__exit__(None, None, None)

    def write_profile(self, name, body):
        import os

        profiles = os.path.join(self.tmp.name, "profiles")
        os.makedirs(profiles, exist_ok=True)
        path = os.path.join(profiles, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)
        return path

    def read(self, path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def test_both_keys_leave_the_profile_file(self):
        path = self.write_profile(
            "app.ini",
            "[audiothemes]\nenable_audio_themes = False\nactive_theme = Rain\nvolume = 40\n",
        )
        removed = self.utils.purge_theme_choices_from_disk()
        self.assertEqual(2, removed)
        text = self.read(path)
        self.assertNotIn("enable_audio_themes", text)
        self.assertNotIn("active_theme", text)
        self.assertIn("volume = 40", text, "an unrelated setting was removed")

    def test_a_profile_without_the_keys_is_left_untouched(self):
        body = "[audiothemes]\nvolume = 40\n"
        path = self.write_profile("clean.ini", body)
        self.assertEqual(0, self.utils.purge_theme_choices_from_disk())
        self.assertEqual(body, self.read(path))

    def test_another_section_keeps_its_own_keys(self):
        body = "[speech]\nactive_theme = keep me\n[audiothemes]\nactive_theme = Rain\n"
        path = self.write_profile("other.ini", body)
        self.utils.purge_theme_choices_from_disk()
        text = self.read(path)
        self.assertIn("[speech]\nactive_theme = keep me", text)
        self.assertNotIn("active_theme = Rain", text)

    def test_no_profiles_folder_is_not_an_error(self):
        self.assertEqual(0, self.utils.purge_theme_choices_from_disk())


if __name__ == "__main__":
    unittest.main()
