# -*- coding: UTF-8 -*-
"""The thirty scripts on the global plugin itself.

A script is what runs when the user presses a shortcut. The failure mode that
matters is quiet: the key does nothing, or the setting it toggles is stored in
a way the add-on cannot read back, so the next NVDA restart silently undoes it.
Each test presses the script through the real function and asserts the effect
the user would notice: the spoken message, the stored config value, the sound.

Scripts whose whole body is a call into another subsystem (the navigation
engines) are tested where that subsystem lives; here the assertion is that the
right helper was called with the right arguments.
"""

import os
import types
import unittest
from typing import ClassVar

import nvda_runtime as rt

COVERS = [
    "globalPlugins.audiothemes:GlobalPlugin.script_audioThemesLayer",
    "globalPlugins.audiothemes:GlobalPlugin.script_error",
    "globalPlugins.audiothemes:GlobalPlugin.script_openHelp",
    "globalPlugins.audiothemes:GlobalPlugin.script_audioThemesHelp",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleAudioThemes",
    "globalPlugins.audiothemes:GlobalPlugin.script_nextAudioTheme",
    "globalPlugins.audiothemes:GlobalPlugin.script_previousAudioTheme",
    "globalPlugins.audiothemes:GlobalPlugin.script_cycleAudioThemes",
    "globalPlugins.audiothemes:GlobalPlugin.script_cycleTypingSounds",
    "globalPlugins.audiothemes:GlobalPlugin.script_increaseAudioThemesVolume",
    "globalPlugins.audiothemes:GlobalPlugin.script_decreaseAudioThemesVolume",
    "globalPlugins.audiothemes:GlobalPlugin.script_togglePp",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleStateVerbosity",
    "globalPlugins.audiothemes:GlobalPlugin.script_rotateSpeechOrder",
    "globalPlugins.audiothemes:GlobalPlugin.script_speakHeadingLevel",
    "globalPlugins.audiothemes:GlobalPlugin.script_speakObject",
    "globalPlugins.audiothemes:GlobalPlugin.script_openSettings",
    "globalPlugins.audiothemes:GlobalPlugin.script_openStudio",
    "globalPlugins.audiothemes:GlobalPlugin.script_reportSystemStatus",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggle3DAudio",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleAppProfiles",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleAudioDucking",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleClipboard",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleEmojiSounds",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleSpeakRoles",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleSystemStatus",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleTypingSounds",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleOutputMode",
    "globalPlugins.audiothemes:GlobalPlugin.script_toggleAudioBeacon",
    "globalPlugins.audiothemes:GlobalPlugin.script_audioSonar",
]

LAYER_GESTURES = {
    "kb:f1",
    "kb:h",
    "kb:t",
    "kb:p",
    "kb:n",
    "kb:b",
    "kb:uparrow",
    "kb:downarrow",
    "kb:s",
    "kb:c",
    "kb:o",
    "kb:y",
    "kb:i",
    "kb:u",
    "kb:a",
    "kb:r",
    "kb:w",
    "kb:d",
    "kb:e",
    "kb:f",
    "kb:g",
    "kb:j",
    "kb:k",
    "kb:l",
    "kb:m",
    "kb:q",
    "kb:v",
    "kb:x",
    "kb:z",
}


class InlineThread:
    def __init__(self, target=None, name=None, daemon=None, args=(), kwargs=None):
        self.target = target
        self.name = name
        self.daemon = daemon
        self.args = args
        self.kwargs = kwargs or {}

    def start(self):
        if self.target is not None:
            self.target(*self.args, **self.kwargs)


class ScriptTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.handler = self.h.handler
        self.addon = self.h.addon
        self.runtime = self.h.runtime
        self.wx = self.runtime.modules["wx"][0]
        # The repeat count is process-wide in NVDA; never inherit one.
        self.addon.scriptHandler.set_repeat_count(0)

    def tearDown(self):
        self.h.__exit__(None, None, None)

    # -- helpers ---------------------------------------------------------
    def press(self, name, *args):
        script = getattr(self.plugin, "script_" + name)
        return script(rt.Gesture(), *args)

    def section(self, key):
        return self.h.section("audiothemes")[key]

    def set(self, key, value):
        self.h.section("audiothemes")[key] = value

    def message(self):
        return self.runtime.last_message()

    def use_profiles(self):
        """A base profile and a separate active one, as NVDA hands them over.

        The theme choice belongs to the base profile; the flat section the
        other tests use cannot tell the two apart, so the shortcuts are checked
        here against a configuration that can.
        """
        self.base = {"audiothemes": {}}
        self.profile = {"audiothemes": {}}
        self.h.conf.profiles = [self.base, self.profile]
        self.h.conf["audiothemes"] = self.profile["audiothemes"]
        return self.base["audiothemes"], self.profile["audiothemes"]

    def no_startfile(self):
        """``os.startfile`` only exists on Windows; record calls instead."""
        calls = []
        original = getattr(os, "startfile", None)
        os.startfile = calls.append
        self.addCleanup(self._restore_startfile, original)
        return calls

    @staticmethod
    def _restore_startfile(original):
        if original is None:
            os.startfile = None
        else:
            os.startfile = original


class TestAudioThemesLayer(ScriptTestCase):
    def test_the_layer_binds_every_command_and_says_so(self):
        self.press("audioThemesLayer")
        self.assertTrue(self.plugin.toggling)
        self.assertEqual(LAYER_GESTURES, set(self.plugin._gesture_map) - set(
            {
                "kb:alt+downarrow",
                "kb:alt+uparrow",
                "kb:nvda+alt+s",
                "kb:alt+windows+downarrow",
                "kb:alt+windows+uparrow",
                "kb:alt+shift+downarrow",
                "kb:alt+shift+uparrow",
                "kb:nvda+windows+n",
                "kb:nvda+alt+b",
            }
        ))
        self.assertIn("Command layer", self.message())
        self.assertEqual(1, len(self.runtime.beeps))

    def test_pressing_the_layer_key_again_leaves_the_layer(self):
        self.press("audioThemesLayer")
        self.press("audioThemesLayer")
        self.assertFalse(self.plugin.toggling)
        self.assertNotIn("kb:h", self.plugin._gesture_map)

    def test_a_command_inside_the_layer_runs_and_ends_the_layer(self):
        self.press("audioThemesLayer")
        script = self.plugin.getScript(rt.Gesture("kb:t"))
        self.assertTrue(callable(script))
        script(rt.Gesture("kb:t"))
        self.assertFalse(self.plugin.toggling, "the layer must close after one command")
        self.assertFalse(self.section("enable_audio_themes"))

    def test_a_key_outside_the_layer_beeps_and_leaves_the_layer(self):
        self.press("audioThemesLayer")
        script = self.plugin.getScript(rt.Gesture("kb:space"))
        self.assertTrue(callable(script), "an unknown key must not fall through silently")
        beeps = len(self.runtime.beeps)
        script(rt.Gesture("kb:space"))
        self.assertEqual(beeps + 1, len(self.runtime.beeps))
        self.assertFalse(self.plugin.toggling)


class TestErrorBeep(ScriptTestCase):
    def test_the_error_beep_plays(self):
        self.press("error")
        self.assertEqual(1, len(self.runtime.beeps))
        self.assertEqual(420, self.runtime.beeps[0][0][0])

    def test_a_suppressed_app_gets_no_beep(self):
        self.handler.disabled_apps = ["firefox"]
        self.handler._current_app_name = "firefox"
        self.press("error")
        self.assertEqual([], self.runtime.beeps)


class TestOpenHelp(ScriptTestCase):
    def test_the_localised_help_file_is_opened(self):
        self.runtime.language = "en"
        calls = self.no_startfile()
        self.press("openHelp")
        self.assertEqual(1, len(calls))
        self.assertTrue(calls[0].endswith(os.path.join("doc", "en", "readme.html")))

    def test_an_unknown_language_falls_back_to_english(self):
        self.runtime.language = "xx"
        calls = self.no_startfile()
        self.press("openHelp")
        self.assertTrue(calls[0].endswith(os.path.join("doc", "en", "readme.html")))

    def test_a_missing_file_is_reported_instead_of_failing_silently(self):
        self.runtime.language = "xx"
        calls = self.no_startfile()
        original = os.path.isfile
        os.path.isfile = lambda path: False
        try:
            self.press("openHelp")
        finally:
            os.path.isfile = original
        self.assertEqual([], calls)
        self.assertIn("Help file not found", self.message())


class TestCommandHelpDialog(ScriptTestCase):
    def test_the_command_list_opens_once_and_runs_the_chosen_command(self):
        self.press("audioThemesHelp")
        self.assertTrue(self.plugin._helpPending)
        self.assertEqual([], self.runtime.messages, "the dialog is built on the main thread")
        self.runtime.flush_call_afters()
        self.assertFalse(self.plugin._helpPending)
        self.assertIsNone(self.plugin._helpDialog)

    def test_choosing_a_command_runs_it(self):
        opened = []
        original = self.wx.SingleChoiceDialog

        class RecordingDialog(original):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.result = self.wx_ok()
                self.selection = 1  # "t: Toggle Audio Themes"
                opened.append(self)

        def wx_ok():
            return self.wx.ID_OK

        RecordingDialog.wx_ok = staticmethod(wx_ok)
        self.wx.SingleChoiceDialog = RecordingDialog
        try:
            self.press("audioThemesHelp")
            self.runtime.flush_call_afters()
        finally:
            self.wx.SingleChoiceDialog = original
        self.assertEqual(1, len(opened))
        self.assertTrue(opened[0].destroyed)
        self.assertFalse(self.section("enable_audio_themes"))
        self.assertEqual(1, self.handler.configure_calls)

    def test_an_open_dialog_is_raised_instead_of_opened_twice(self):
        raised = []

        class Existing:
            def Raise(self):
                raised.append(True)

        self.plugin._helpDialog = Existing()
        pending = len(self.runtime.call_afters)
        self.press("audioThemesHelp")
        self.assertEqual([True], raised)
        self.assertEqual(pending, len(self.runtime.call_afters))


class TestToggleAudioThemes(ScriptTestCase):
    def test_the_first_press_toggles_audio_themes(self):
        self.assertTrue(self.section("enable_audio_themes"))
        self.press("toggleAudioThemes")
        self.assertFalse(self.section("enable_audio_themes"))
        self.assertIn("Disable audio themes", self.message())
        self.assertEqual(1, self.handler.configure_calls)

    def test_the_press_stores_the_flag_in_the_base_profile(self):
        base, profile = self.use_profiles()
        base["enable_audio_themes"] = True
        profile["enable_audio_themes"] = True
        self.press("toggleAudioThemes")
        self.assertIs(False, base["enable_audio_themes"])
        self.assertNotIn(
            "enable_audio_themes",
            profile,
            "the flag was left in the profile, where it shadows the base value",
        )
        self.assertIn("Disable audio themes", self.message())

    def test_the_second_press_toggles_typing_sounds(self):
        self.h.addon.scriptHandler.set_repeat_count(1)
        self.press("toggleAudioThemes")
        self.assertTrue(self.section("typing_sounds"))
        self.assertIn("Enable typing sounds", self.message())

    def test_the_tray_check_item_follows_the_state(self):
        checked = []

        class Item:
            def Check(self, value):
                checked.append(value)

        self.plugin._tray_toggle_item = Item()
        self.press("toggleAudioThemes")
        self.assertEqual([False], checked)


class TestThemeCycling(ScriptTestCase):
    def themes(self, *folders):
        self.handler.themes = [rt.FakeTheme(folder, folder.title()) for folder in folders]

    def test_next_moves_to_the_following_theme_and_saves_it(self):
        self.themes("Default", "Forest", "Ocean")
        self.set("active_theme", "Default")
        self.press("nextAudioTheme")
        self.assertEqual("Forest", self.section("active_theme"))
        self.assertEqual("Forest", self.message())
        self.assertEqual(1, self.handler.configure_calls)

    def test_next_saves_the_theme_in_the_base_profile(self):
        base, profile = self.use_profiles()
        base["active_theme"] = "Default"
        profile["active_theme"] = "Ocean"
        self.themes("Default", "Forest", "Ocean")
        self.press("nextAudioTheme")
        self.assertEqual("Forest", base["active_theme"])
        self.assertNotIn("active_theme", profile)
        self.assertEqual("Forest", self.message())

    def test_next_wraps_around_at_the_end(self):
        self.themes("Default", "Forest")
        self.set("active_theme", "Forest")
        self.press("nextAudioTheme")
        self.assertEqual("Default", self.section("active_theme"))

    def test_previous_wraps_backwards(self):
        self.themes("Default", "Forest", "Ocean")
        self.set("active_theme", "Default")
        self.press("previousAudioTheme")
        self.assertEqual("Ocean", self.section("active_theme"))

    def test_an_unknown_active_theme_starts_from_the_first(self):
        self.themes("Default", "Forest")
        self.set("active_theme", "Deleted")
        self.press("nextAudioTheme")
        self.assertEqual("Default", self.section("active_theme"))

    def test_no_themes_means_no_change(self):
        self.handler.themes = []
        self.press("nextAudioTheme")
        self.assertIsNone(self.message())

    def test_cycle_uses_the_theme_names(self):
        self.themes("Default", "Forest")
        self.set("active_theme", "Default")
        self.press("cycleAudioThemes")
        self.assertEqual("Forest", self.section("active_theme"))
        self.assertIn("Audio theme: Forest", self.message())

    def test_cycle_without_themes_says_so(self):
        self.handler.themes = []
        self.press("cycleAudioThemes")
        self.assertIn("No audio themes available", self.message())


class TestTypingSoundCycling(ScriptTestCase):
    def test_cycle_moves_to_the_next_pack(self):
        handler_module = self.h.addon.handler
        original = handler_module.get_typing_sound_packs
        handler_module.get_typing_sound_packs = lambda: ["1blueSwitch", "2brownSwitch"]
        try:
            self.set("typing_sound_pack", "1blueSwitch")
            self.press("cycleTypingSounds")
        finally:
            handler_module.get_typing_sound_packs = original
        self.assertEqual("2brownSwitch", self.section("typing_sound_pack"))
        self.assertIn("Typing sounds: 2brownSwitch", self.message())

    def test_no_packs_says_so(self):
        handler_module = self.h.addon.handler
        original = handler_module.get_typing_sound_packs
        handler_module.get_typing_sound_packs = lambda: []
        try:
            self.press("cycleTypingSounds")
        finally:
            handler_module.get_typing_sound_packs = original
        self.assertIn("No typing sound packs available", self.message())

    def test_toggle_turns_typing_sounds_on(self):
        self.press("toggleTypingSounds")
        self.assertTrue(self.section("typing_sounds"))
        self.assertIn("Typing sounds enabled", self.message())


class TestVolume(ScriptTestCase):
    def test_increase_adds_five(self):
        self.set("volume", 20)
        self.press("increaseAudioThemesVolume")
        self.assertEqual(25, self.section("volume"))
        self.assertIn("Volume 25", self.message())

    def test_increase_stops_at_one_hundred(self):
        self.set("volume", 98)
        self.press("increaseAudioThemesVolume")
        self.assertEqual(100, self.section("volume"))

    def test_decrease_subtracts_five(self):
        self.set("volume", 20)
        self.press("decreaseAudioThemesVolume")
        self.assertEqual(15, self.section("volume"))

    def test_decrease_stops_at_zero(self):
        self.set("volume", 3)
        self.press("decreaseAudioThemesVolume")
        self.assertEqual(0, self.section("volume"))

    def test_a_hand_edited_volume_falls_back_to_the_default(self):
        self.set("volume", "loud")
        self.press("increaseAudioThemesVolume")
        self.assertEqual(25, self.section("volume"), "20 is the documented default")


class TestEarconsAndSpeechRules(ScriptTestCase):
    def test_toggle_flips_the_rules_engine_and_says_which_way(self):
        utils = self.addon.utils
        utils.setConfig("enabled", False)
        self.press("togglePp")
        self.assertTrue(utils.getConfig("enabled"))
        self.assertIn("on", self.message())
        self.press("togglePp")
        self.assertFalse(utils.getConfig("enabled"))
        self.assertIn("off", self.message())

    def test_state_verbosity_flips_and_rebuilds_the_rules(self):
        utils = self.addon.utils
        utils.setConfig("stateVerbose", False)
        calls = []
        frenzy = self.addon.frenzy
        original = frenzy.updateRules
        frenzy.updateRules = lambda: calls.append(True)
        try:
            self.press("toggleStateVerbosity")
        finally:
            frenzy.updateRules = original
        self.assertTrue(utils.getConfig("stateVerbose"))
        self.assertEqual([True], calls)
        self.assertIn("Verbose", self.message())


class TestRotateSpeechOrder(ScriptTestCase):
    def test_the_three_orders_rotate_in_a_loop(self):
        self.set("announceFormat", "0")
        self.press("rotateSpeechOrder")
        self.assertEqual("rsc", self.section("announceFormat"))
        self.assertIn("Role, State, Name", self.message())
        self.press("rotateSpeechOrder")
        self.assertEqual("sc", self.section("announceFormat"))
        self.assertIn("State, Name", self.message())
        self.press("rotateSpeechOrder")
        self.assertEqual("0", self.section("announceFormat"))
        self.assertIn("Default", self.message())


class TestSpeakHeadingLevel(ScriptTestCase):
    def field(self, role, level):
        return self.runtime.modules["textInfos"][0].FieldCommand(
            command="controlStart", field={"role": role, "level": level}
        )

    def focus_with(self, fields):
        text_info = rt.FakeTextInfo(text="Title", fields=fields)
        obj = rt.FakeObject(
            name="Title", role=self.runtime.modules["controlTypes"][0].Role.HEADING,
            textInfo=text_info,
        )
        self.runtime.focused = obj
        return text_info

    def test_a_heading_reports_its_level(self):
        control = self.runtime.modules["controlTypes"][0]
        text_info = self.focus_with([self.field(control.Role.HEADING, 2)])
        self.press("speakHeadingLevel")
        self.assertIn("heading level 2", self.message())
        self.assertIn("character", text_info.expanded)

    def test_no_focus_object_is_reported(self):
        self.runtime.focused = None
        self.press("speakHeadingLevel")
        self.assertIn("No heading level information", self.message())

    def test_a_non_heading_control_is_not_reported_on_the_first_press(self):
        control = self.runtime.modules["controlTypes"][0]
        self.focus_with([self.field(control.Role.BUTTON, 0)])
        self.press("speakHeadingLevel")
        self.assertIn("No heading level information", self.message())

    def test_a_repeat_press_reports_the_enclosing_control_too(self):
        control = self.runtime.modules["controlTypes"][0]
        self.focus_with([self.field(control.Role.BUTTON, 0)])
        self.h.addon.scriptHandler.set_repeat_count(1)
        self.press("speakHeadingLevel")
        self.assertIn("button level 0", self.message())


class TestSpeakObject(ScriptTestCase):
    def test_the_first_press_plays_the_3d_sound_and_reports_the_focus(self):
        played = []
        self.plugin.playObject = played.append
        self.runtime.focused = rt.FakeObject(name="Desktop", role=None)
        self.press("speakObject")
        self.assertEqual(1, len(played))
        self.assertTrue(played[0]["force_3d"])
        self.assertEqual("reportCurrentFocus", self.message())

    def test_a_repeat_press_only_reports_the_focus(self):
        played = []
        self.plugin.playObject = played.append
        self.h.addon.scriptHandler.set_repeat_count(1)
        self.press("speakObject")
        self.assertEqual([], played)
        self.assertEqual("reportCurrentFocus", self.message())


class TestOpenSettingsAndStudio(ScriptTestCase):
    def test_settings_open_through_the_main_frame(self):
        self.press("openSettings")
        self.assertEqual([], self.runtime.settings_dialog_calls)
        self.runtime.flush_call_afters()
        self.assertEqual(1, len(self.runtime.settings_dialog_calls))
        self.assertIs(
            self.addon.AudioThemesSettingsPanel, self.runtime.settings_dialog_calls[0]
        )

    def test_a_failing_dialog_engine_tells_the_user_where_to_go(self):
        def explode(*args):
            raise RuntimeError("no settings dialog")

        self.runtime.modules["gui"][0].mainFrame.popupSettingsDialog = explode
        self.press("openSettings")
        self.runtime.flush_call_afters()
        self.assertIn("Failed to open settings", self.message())

    def test_the_studio_dialog_opens_and_closes(self):
        opened = []

        class Studio:
            def __init__(self, plugin, title):
                self.plugin = plugin
                self.title = title
                opened.append(self)

            def __enter__(self):
                return self

            def __exit__(self, *exc_info):
                return False

            def Raise(self):
                return True

            def ShowModal(self):
                return 1

        original = self.addon.studio.AudioThemesStudioStartupDialog
        self.addon.studio.AudioThemesStudioStartupDialog = Studio
        try:
            self.press("openStudio")
        finally:
            self.addon.studio.AudioThemesStudioStartupDialog = original
        self.assertEqual(1, len(opened))
        self.assertIs(self.plugin, opened[0].plugin)
        self.assertIsNone(self.plugin._studioDialog)

    def test_an_open_studio_window_is_raised_instead_of_reopened(self):
        raised = []

        class Existing:
            def Raise(self):
                raised.append(True)

        self.plugin._studioDialog = Existing()
        self.press("openStudio")
        self.assertEqual([True], raised)


class TestReportSystemStatus(ScriptTestCase):
    def setUp(self):
        super().setUp()
        import ctypes
        import ctypes.wintypes  # noqa: F401 - the script reads ctypes.wintypes

        self.ctypes = ctypes
        self.saved_windll = getattr(ctypes, "windll", None)

    def tearDown(self):
        if self.saved_windll is not None:
            self.ctypes.windll = self.saved_windll
        super().tearDown()

    def fake_power(self, ac, percent):
        def get_status(pointer):
            status = pointer._obj
            status.ACLineStatus = ac
            status.BatteryLifePercent = percent
            return 1

        self.ctypes.windll = types.SimpleNamespace(
            kernel32=types.SimpleNamespace(GetSystemPowerStatus=get_status)
        )

    def test_a_plugged_in_machine_reports_its_charge(self):
        self.fake_power(1, 80)
        self.press("reportSystemStatus")
        self.assertIn("Plugged in", self.message())
        self.assertIn("80", self.message())

    def test_a_battery_machine_reports_its_charge(self):
        self.fake_power(0, 42)
        self.press("reportSystemStatus")
        self.assertIn("On battery", self.message())

    def test_an_unknown_battery_level_is_not_reported_as_a_number(self):
        # Windows reports 255 in BatteryLifePercent when the level is unknown
        # (desktop machines, some VMs). The field has to be read unsigned: as a
        # signed byte 255 arrives as -1 and the user hears "battery -1%".
        self.fake_power(1, 255)
        self.press("reportSystemStatus")
        self.assertIn("unknown", self.message())
        self.assertNotIn("-1", self.message())

    def test_a_failing_win32_call_is_reported(self):
        self.ctypes.windll = types.SimpleNamespace(
            kernel32=types.SimpleNamespace(GetSystemPowerStatus=lambda pointer: 0)
        )
        self.press("reportSystemStatus")
        self.assertIn("Unable to retrieve", self.message())


class TestSimpleToggles(ScriptTestCase):
    CASES: ClassVar[list] = [
        ("toggle3DAudio", "audio3d", "3D audio"),
        ("toggleAppProfiles", "app_profiles_enabled", "App profiles"),
        ("toggleAudioDucking", "audio_ducking_enabled", "Audio ducking"),
        ("toggleClipboard", "clipboard_enabled", "Clipboard announcements"),
        ("toggleEmojiSounds", "emoji_enabled", "Emoji sounds"),
        ("toggleSpeakRoles", "speak_roles", "Speak roles"),
        ("toggleSystemStatus", "sys_status_enabled", "System status sounds"),
        ("toggleTypingSounds", "typing_sounds", "Typing sounds"),
    ]

    def test_each_toggle_flips_its_own_key_and_speaks(self):
        for script, key, label in self.CASES:
            with self.subTest(script=script):
                before = bool(self.section(key))
                self.press(script)
                self.assertEqual(not before, bool(self.section(key)))
                self.assertIn(label, self.message())

    def test_each_toggle_reconfigures_the_handler(self):
        for script, key, label in self.CASES:
            with self.subTest(script=script):
                calls = self.handler.configure_calls
                self.press(script)
                self.assertEqual(calls + 1, self.handler.configure_calls)


class TestOutputMode(ScriptTestCase):
    def test_the_mode_switches_both_ways(self):
        self.set("output_mode", "stereo")
        self.press("toggleOutputMode")
        self.assertEqual("mono", self.section("output_mode"))
        self.assertIn("mono", self.message())
        self.press("toggleOutputMode")
        self.assertEqual("stereo", self.section("output_mode"))


class TestAudioBeacon(ScriptTestCase):
    def test_the_first_press_drops_the_beacon(self):
        self.runtime.navigator = rt.FakeObject(location=(100, 200, 10, 10))
        self.runtime.desktop = rt.FakeObject(location=(0, 0, 1920, 1080))
        self.press("toggleAudioBeacon")
        self.assertEqual((100, 200, 10, 10), self.plugin._audio_beacon_location)
        self.assertEqual((0, 0, 1920, 1080), self.plugin._audio_beacon_desktop)
        self.assertIn("dropped", self.message())
        self.assertTrue(self.runtime.beeps)

    def test_the_second_press_removes_it(self):
        self.runtime.navigator = rt.FakeObject(location=(100, 200, 10, 10))
        self.press("toggleAudioBeacon")
        self.press("toggleAudioBeacon")
        self.assertIsNone(self.plugin._audio_beacon_location)
        self.assertIn("removed", self.message())

    def test_an_object_without_a_location_is_reported(self):
        self.runtime.navigator = rt.FakeObject(location=None)
        self.press("toggleAudioBeacon")
        self.assertIn("no location", self.message())
        self.assertIsNone(self.plugin._audio_beacon_location)


class TestAudioSonar(ScriptTestCase):
    def setUp(self):
        super().setUp()
        self.played = []
        self.plugin.playObject = self.played.append
        self.saved_threading = self.addon.threading
        self.addon.threading = types.SimpleNamespace(Thread=InlineThread)

    def tearDown(self):
        self.addon.threading = self.saved_threading
        super().tearDown()

    def window(self, *children):
        return rt.FakeObject(name="Window", children=list(children))

    def test_every_visible_child_is_played_left_to_right(self):
        left = rt.FakeObject(name="Left", location=(0, 0, 100, 100))
        right = rt.FakeObject(name="Right", location=(500, 0, 100, 100))
        self.runtime.foreground = self.window(right, left)
        self.runtime.desktop = rt.FakeObject(location=(0, 0, 1000, 800))
        self.press("audioSonar")
        self.assertEqual(["Left", "Right"], [info["name"] for info in self.played])
        self.assertFalse(self.plugin._sonar_sweep_active)

    def test_children_without_a_visible_area_are_skipped(self):
        hidden = rt.FakeObject(name="Hidden", location=(0, 0, 0, 0))
        shown = rt.FakeObject(name="Shown", location=(10, 10, 50, 50))
        self.runtime.foreground = self.window(hidden, shown)
        self.press("audioSonar")
        self.assertEqual(["Shown"], [info["name"] for info in self.played])

    def test_a_second_press_during_a_sweep_is_ignored(self):
        self.plugin._sonar_sweep_active = True
        self.runtime.foreground = self.window(rt.FakeObject(name="A", location=(0, 0, 1, 1)))
        self.press("audioSonar")
        self.assertEqual([], self.played)

    def test_no_foreground_window_does_nothing(self):
        self.runtime.foreground = None
        self.press("audioSonar")
        self.assertEqual([], self.played)
