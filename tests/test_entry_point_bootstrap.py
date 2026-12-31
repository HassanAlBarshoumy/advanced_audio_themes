# -*- coding: UTF-8 -*-
"""The five entry points that decide whether the add-on exists at all.

NVDA loads a global plugin by constructing ``GlobalPlugin()`` once and calling
``terminate()`` on unload. If the constructor raises, the add-on does not
appear in the user's add-on list; if the keyboard hook is installed but never
removed, a reloaded add-on double-processes every key. Neither failure is
visible to the user as an error message, which is why these five are the
highest-risk entry points in the map.

These tests build the real ``GlobalPlugin`` against ``nvda_runtime``'s fakes,
so the code under test is the shipped ``__init__``/``terminate``/hook code, not
a copy of it.
"""

import unittest

import nvda_runtime as rt

COVERS = [
    "globalPlugins.audiothemes:GlobalPlugin",
    "globalPlugins.audiothemes:GlobalPlugin.__init__",
    "globalPlugins.audiothemes:GlobalPlugin.terminate",
    "globalPlugins.audiothemes:GlobalPlugin._hook_keyboard",
    "globalPlugins.audiothemes:GlobalPlugin._unhook_keyboard",
]

# The gestures __init__ must bind: the SentenceNav/TextNav set plus the
# navigation layer. A missing binding is a shortcut that silently does nothing.
EXPECTED_GESTURES = {
    "kb:alt+downarrow": "nextSentence",
    "kb:alt+uparrow": "previousSentence",
    "kb:nvda+alt+s": "currentSentence",
    "kb:alt+windows+downarrow": "nextPhrase",
    "kb:alt+windows+uparrow": "previousPhrase",
    "kb:alt+shift+downarrow": "nextText",
    "kb:alt+shift+uparrow": "previousText",
    "kb:nvda+windows+n": "navigationLayer",
}


def same_callable(first, second):
    """True when two references are the same function, bound or not."""
    return (
        getattr(first, "__func__", first) is getattr(second, "__func__", second)
        and getattr(first, "__self__", None) is getattr(second, "__self__", None)
    )


class BootstrapTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.runtime = self.h.runtime

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def conf(self, key):
        return self.h.section("audiothemes")[key]


class TestGlobalPluginLoads(BootstrapTestCase):
    def test_plugin_is_a_global_plugin_with_scripts(self):
        plugin_handler = self.runtime.modules["globalPluginHandler"][0]
        self.assertTrue(issubclass(self.plugin.__class__, plugin_handler.GlobalPlugin))
        self.assertEqual("Advanced Audio Themes", self.plugin.scriptCategory)
        # The @script decorator must keep the function. A stand-in here means
        # every shortcut in the add-on is dead, which is exactly the state the
        # old test suite could not see.
        self.assertTrue(callable(self.plugin.script_openSettings))
        self.assertTrue(getattr(self.plugin.script_openSettings, "_is_script", False))

    def test_constructor_registers_the_settings_panel(self):
        from globalPlugins.audiothemes.settings import AudioThemesSettingsPanel

        self.assertIn(AudioThemesSettingsPanel, self.runtime.settings_categories)

    def test_constructor_binds_every_navigation_gesture(self):
        for identifier, script_name in EXPECTED_GESTURES.items():
            self.assertEqual(
                script_name,
                self.plugin._gesture_map.get(identifier),
                "gesture %s is not bound" % identifier,
            )

    def test_constructor_defers_browsernav_and_the_update_check(self):
        scheduled = {later.milliseconds for later in self.runtime.call_laters}
        self.assertIn(1000, scheduled, "BrowserNav wiring must be deferred, not run at startup")
        self.assertIn(15000, scheduled, "the automatic update check must be deferred")

    def test_constructor_defers_the_tray_menu(self):
        names = [getattr(func, "__name__", "") for func, _, _ in self.runtime.call_afters]
        self.assertIn("_add_tray_menu_items", names)

    def test_constructor_leaves_the_handler_configured_and_reachable(self):
        self.assertIs(self.h.handler, self.plugin.handler)
        self.assertIs(self.h.handler, self.plugin.__class__._instance_handler)
        self.assertIs(self.h.handler, self.h.addon.utils._handler_ref)


class TestKeyboardHook(BootstrapTestCase):
    def test_hook_replaces_the_low_level_handler_and_registers_callbacks(self):
        keyboard = self.runtime.modules["keyboardHandler"][0]
        self.assertTrue(self.plugin._keyboard_hooked)
        self.assertTrue(same_callable(self.plugin._new_keyDownEvent, keyboard.internal_keyDownEvent))
        self.assertEqual(1, len(self.runtime.hook_calls))
        callbacks = self.runtime.hook_calls[0]
        self.assertTrue(same_callable(self.plugin._new_keyDownEvent, callbacks["keyDown"]))
        self.assertTrue(same_callable(keyboard.internal_keyUpEvent, callbacks["keyUp"]))

    def test_hook_keeps_the_previous_handler_for_restore(self):
        self.assertFalse(same_callable(self.plugin._new_keyDownEvent, self.plugin._original_keyDownEvent))
        self.assertTrue(callable(self.plugin._original_keyDownEvent))

    def test_hooking_twice_does_not_chain_the_previous_handler(self):
        original = self.plugin._original_keyDownEvent
        self.plugin._hook_keyboard()
        self.assertTrue(same_callable(original, self.plugin._original_keyDownEvent))
        self.assertEqual(1, len(self.runtime.hook_calls))

    def test_unhook_restores_the_handler_and_the_callbacks(self):
        keyboard = self.runtime.modules["keyboardHandler"][0]
        original = self.plugin._original_keyDownEvent
        self.plugin._unhook_keyboard()
        self.assertFalse(self.plugin._keyboard_hooked)
        self.assertTrue(same_callable(original, keyboard.internal_keyDownEvent))
        self.assertEqual(2, len(self.runtime.hook_calls))
        self.assertTrue(same_callable(original, self.runtime.hook_calls[1]["keyDown"]))

    def test_unhook_without_a_hook_does_nothing(self):
        self.plugin._unhook_keyboard()
        calls = len(self.runtime.hook_calls)
        self.plugin._unhook_keyboard()
        self.assertEqual(calls, len(self.runtime.hook_calls))


class TestTerminate(BootstrapTestCase):
    def test_terminate_removes_the_panel_closes_the_handler_and_unhooks(self):
        keyboard = self.runtime.modules["keyboardHandler"][0]
        original = self.plugin._original_keyDownEvent
        self.plugin.terminate()
        self.assertTrue(self.plugin._terminated)
        self.assertEqual([], self.runtime.settings_categories)
        self.assertTrue(self.h.handler.closed)
        self.assertFalse(self.plugin._keyboard_hooked)
        self.assertTrue(same_callable(original, keyboard.internal_keyDownEvent))
        self.assertIsNone(self.plugin.__class__._instance_handler)

    def test_terminate_stops_the_timers_it_started(self):
        navigation_timer = self.plugin._navigation_timer
        update_timer = self.plugin._update_check_timer
        self.plugin.terminate()
        self.assertFalse(navigation_timer.running)
        self.assertTrue(update_timer.stopped)

    def test_terminate_twice_is_safe(self):
        self.plugin.terminate()
        self.plugin.terminate()
        self.assertTrue(self.plugin._terminated)

    def test_terminate_cancels_a_pending_mouse_hover_timer(self):
        from globalPlugins.audiothemes import handler as handler_module

        self.plugin._mouse_hover_timer = self.runtime.modules["wx"][0].CallLater(
            100, lambda: None
        )
        self.plugin.terminate()
        self.assertIsNone(self.plugin._mouse_hover_timer)
        self.assertIsNone(self.plugin._mouse_hover_obj)
        self.assertTrue(handler_module is not None)


class TestHandlerFailureIsNotSilent(unittest.TestCase):
    """A handler that cannot start must not leave a half-built plugin behind."""

    def test_a_raising_handler_aborts_construction(self):
        with rt.harness(build_plugin=False) as h:
            class Boom(Exception):
                pass

            def explode(*args, **kwargs):
                raise Boom("handler failed")

            h.addon.AudioThemesHandler = explode
            with self.assertRaises(Boom):
                h.addon.GlobalPlugin()
