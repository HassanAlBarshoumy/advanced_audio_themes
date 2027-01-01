# -*- coding: UTF-8 -*-
"""The audio beacon shortcut must not shadow an NVDA command by default.

NVDA resolves a gesture against the global plugins before its own global
commands (scriptHandler._yieldObjectsForFindScript yields
globalPluginHandler.runningPlugins, and globalCommands.commands comes last), so
a plugin script on NVDA+Shift+B takes "report battery status" away from the
user. The beacon therefore lives on NVDA+Alt+B, the old shortcut is an option,
and the command layer always keeps it.
"""

import unittest

import nvda_runtime as rt

# Every keyboard gesture NVDA's own global commands use, from
# source/globalCommands.py of the NVDA release this add-on targets. Refresh this
# snapshot when a new NVDA release adds a shortcut: the gate below then tells us
# whether the add-on started shadowing it.
NVDA_BUILTIN_GESTURES = frozenset({
    "kb:numpad1",
    "kb:numpad2",
    "kb:numpad3",
    "kb:numpad4",
    "kb:numpad5",
    "kb:numpad6",
    "kb:numpad7",
    "kb:numpad8",
    "kb:numpad9",
    "kb:numpaddivide",
    "kb:numpadmultiply",
    "kb:numpadplus",
    "kb:nvda+1",
    "kb:nvda+2",
    "kb:nvda+3",
    "kb:nvda+4",
    "kb:nvda+5",
    "kb:nvda+6",
    "kb:nvda+7",
    "kb:nvda+alt+downarrow",
    "kb:nvda+alt+end",
    "kb:nvda+alt+home",
    "kb:nvda+alt+j",
    "kb:nvda+alt+k",
    "kb:nvda+alt+l",
    "kb:nvda+alt+leftarrow",
    "kb:nvda+alt+m",
    "kb:nvda+alt+r",
    "kb:nvda+alt+rightarrow",
    "kb:nvda+alt+s",
    "kb:nvda+alt+t",
    "kb:nvda+alt+tab",
    "kb:nvda+alt+uparrow",
    "kb:nvda+b",
    "kb:nvda+c",
    "kb:nvda+control+a",
    "kb:nvda+control+alt+t",
    "kb:nvda+control+b",
    "kb:nvda+control+c",
    "kb:nvda+control+d",
    "kb:nvda+control+escape",
    "kb:nvda+control+f1",
    "kb:nvda+control+f3",
    "kb:nvda+control+g",
    "kb:nvda+control+k",
    "kb:nvda+control+m",
    "kb:nvda+control+o",
    "kb:nvda+control+p",
    "kb:nvda+control+r",
    "kb:nvda+control+s",
    "kb:nvda+control+shift+f1",
    "kb:nvda+control+space",
    "kb:nvda+control+t",
    "kb:nvda+control+u",
    "kb:nvda+control+v",
    "kb:nvda+control+w",
    "kb:nvda+control+x",
    "kb:nvda+control+z",
    "kb:nvda+d",
    "kb:nvda+f",
    "kb:nvda+f1",
    "kb:nvda+f10",
    "kb:nvda+f12",
    "kb:nvda+f2",
    "kb:nvda+f9",
    "kb:nvda+k",
    "kb:nvda+m",
    "kb:nvda+n",
    "kb:nvda+numpad1",
    "kb:nvda+numpad2",
    "kb:nvda+numpad3",
    "kb:nvda+numpad4",
    "kb:nvda+numpad5",
    "kb:nvda+numpad6",
    "kb:nvda+numpad7",
    "kb:nvda+numpad8",
    "kb:nvda+numpad9",
    "kb:nvda+numpaddelete",
    "kb:nvda+numpaddivide",
    "kb:nvda+numpadenter",
    "kb:nvda+numpadminus",
    "kb:nvda+numpadmultiply",
    "kb:nvda+p",
    "kb:nvda+pagedown",
    "kb:nvda+pageup",
    "kb:nvda+q",
    "kb:nvda+r",
    "kb:nvda+s",
    "kb:nvda+shift+alt+downarrow",
    "kb:nvda+shift+alt+leftarrow",
    "kb:nvda+shift+alt+rightarrow",
    "kb:nvda+shift+alt+uparrow",
    "kb:nvda+shift+b",
    "kb:nvda+shift+d",
    "kb:nvda+shift+f",
    "kb:nvda+shift+f9",
    "kb:nvda+shift+i",
    "kb:nvda+shift+l",
    "kb:nvda+shift+numpaddelete",
    "kb:nvda+shift+numpadminus",
    "kb:nvda+shift+w",
    "kb:nvda+space",
    "kb:nvda+t",
    "kb:nvda+tab",
    "kb:nvda+u",
    "kb:nvda+x",
    "kb:shift+numpad1",
    "kb:shift+numpad2",
    "kb:shift+numpad3",
    "kb:shift+numpad7",
    "kb:shift+numpad9",
    "kb:shift+numpaddivide",
    "kb:shift+numpadmultiply",
})

# Gestures the add-on's own script map shares with an NVDA built-in on purpose.
# Each entry is a deliberate trade the user can see: NVDA's Input Gestures dialog
# lets them rebind any of them.
#
# Not covered here, because it is a different mechanism: BrowserNav injects
# NVDA+Alt+Arrow and NVDA+O into NVDA's browse-mode tree interceptor class
# (browserNavEngine.injectBrowseModeKeystrokes), so they never appear in the
# plugin's own map. They are part of the navigation engine and are unchanged by
# this fix.
ALLOWED_SHADOWS = {
    # NVDA's report-current-focus; the script calls NVDA's own command first,
    # so nothing is lost, the add-on only adds a 3D sound.
    "kb:nvda+tab": "delegates to NVDA's report focus",
    # Existing shortcuts that predate this fix; they are listed so a NEW
    # shadow fails the gate instead of slipping in.
    "kb:nvda+alt+k": "typing sounds toggle",
    "kb:nvda+alt+t": "cycle audio themes",
    "kb:nvda+alt+r": "audio sonar",
    "kb:nvda+alt+s": "current sentence",
    "kb:nvda+shift+l": "spoken URL",
}


class BeaconGestureCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.plugin = self.h.plugin
        self.runtime = self.h.runtime

    def section(self):
        return self.h.section("audiothemes")

    def effective_gestures(self):
        gestures = dict(self.plugin._gesture_map)
        for name in dir(self.plugin):
            if not name.startswith("script_"):
                continue
            for gesture in getattr(getattr(self.plugin, name, None), "_gestures", []) or []:
                gestures.setdefault(rt.normalize(gesture), name)
        return gestures

    def bindings_for(self, gesture):
        return [name for key, name in self.effective_gestures().items() if key == rt.normalize(gesture)]

    def set_beacon_gesture(self, value):
        self.section()["beacon_gesture"] = value
        return self.plugin._apply_beacon_gesture()

    def drop_beacon(self):
        self.runtime.navigator = rt.FakeObject(name="Target", location=(10, 20, 30, 40))
        self.runtime.desktop = rt.FakeObject(name="Desktop", location=(0, 0, 1000, 1000))


class TestTheDefaultDoesNotShadowTheBatteryCommand(BeaconGestureCase):
    def test_the_beacon_is_on_nvda_alt_b_by_default(self):
        self.assertEqual(self.bindings_for("kb:NVDA+Alt+B"), ["toggleAudioBeacon"])

    def test_nvda_shift_b_is_left_to_nvda(self):
        self.assertEqual(self.bindings_for("kb:NVDA+Shift+B"), [])

    def test_the_default_value_of_the_option_is_the_safe_one(self):
        self.assertEqual(self.h.config_defaults["beacon_gesture"], "nvda+alt+b")

    def test_an_unknown_value_falls_back_to_the_safe_shortcut(self):
        self.set_beacon_gesture("something-else")
        self.assertEqual(self.bindings_for("kb:NVDA+Alt+B"), ["toggleAudioBeacon"])
        self.assertEqual(self.bindings_for("kb:NVDA+Shift+B"), [])


class TestTheOldShortcutIsStillAvailable(BeaconGestureCase):
    def test_the_option_brings_the_old_shortcut_back(self):
        self.set_beacon_gesture("nvda+shift+b")
        self.assertEqual(self.bindings_for("kb:NVDA+Shift+B"), ["toggleAudioBeacon"])

    def test_switching_back_removes_the_previous_binding(self):
        self.set_beacon_gesture("nvda+shift+b")
        self.set_beacon_gesture("nvda+alt+b")
        self.assertEqual(self.bindings_for("kb:NVDA+Shift+B"), [])
        self.assertEqual(self.bindings_for("kb:NVDA+Alt+B"), ["toggleAudioBeacon"])

    def test_none_leaves_the_shortcut_to_the_layer_only(self):
        self.set_beacon_gesture("none")
        self.assertEqual(self.bindings_for("kb:NVDA+Alt+B"), [])
        self.assertEqual(self.bindings_for("kb:NVDA+Shift+B"), [])

    def test_the_option_can_be_set_to_none_with_a_word(self):
        self.assertEqual(self.set_beacon_gesture("off"), None)


class TestTheBeaconStillWorks(BeaconGestureCase):
    def test_the_new_shortcut_sets_a_beacon(self):
        self.drop_beacon()
        script = self.plugin.getScript(rt.Gesture("kb:NVDA+Alt+B"))
        self.assertIsNotNone(script)
        script(rt.Gesture("kb:NVDA+Alt+B"))
        self.assertEqual(self.plugin._audio_beacon_location, (10, 20, 30, 40))
        self.assertIn("dropped", self.runtime.last_message())

    def test_the_new_shortcut_removes_it_again(self):
        self.drop_beacon()
        script = self.plugin.getScript(rt.Gesture("kb:NVDA+Alt+B"))
        script(rt.Gesture("kb:NVDA+Alt+B"))
        script(rt.Gesture("kb:NVDA+Alt+B"))
        self.assertIsNone(self.plugin._audio_beacon_location)
        self.assertIn("removed", self.runtime.last_message())

    def test_the_command_layer_still_reaches_the_beacon(self):
        self.drop_beacon()
        self.plugin.script_audioThemesLayer(rt.Gesture("kb:NVDA+Shift+A"))
        self.assertEqual(self.plugin._gesture_map["kb:a"], "toggleAudioBeacon")
        script = self.plugin.getScript(rt.Gesture("kb:a"))
        self.assertIsNotNone(script)
        script(rt.Gesture("kb:a"))
        self.assertEqual(self.plugin._audio_beacon_location, (10, 20, 30, 40))

    def test_the_layer_binds_it_even_when_the_direct_shortcut_is_off(self):
        self.set_beacon_gesture("none")
        self.drop_beacon()
        self.plugin.script_audioThemesLayer(rt.Gesture("kb:NVDA+Shift+A"))
        self.plugin.getScript(rt.Gesture("kb:a"))(rt.Gesture("kb:a"))
        self.assertEqual(self.plugin._audio_beacon_location, (10, 20, 30, 40))


class TestNoNewShortcutShadowing(BeaconGestureCase):
    def test_only_the_documented_gestures_are_shared_with_nvda(self):
        shared = {g for g in self.effective_gestures() if g in NVDA_BUILTIN_GESTURES}
        self.assertEqual(
            shared,
            set(ALLOWED_SHADOWS),
            "the add-on started shadowing an NVDA shortcut (or stopped shadowing "
            "one): update ALLOWED_SHADOWS with a reason, or move the add-on script",
        )

    def test_the_battery_command_is_not_in_the_allowed_list(self):
        self.assertNotIn("kb:nvda+shift+b", ALLOWED_SHADOWS)


if __name__ == "__main__":
    unittest.main()
