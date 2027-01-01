# -*- coding: UTF-8 -*-
"""The keyboard hook must pass keys on, and must not work inside the hook.

A user reported a dialog where the first Tab reached the "Yes" button and the
second never reached "No". The add-on installs a low-level keyboard hook
(``winInputHook.setCallbacks``), so it was the first suspect.

``winInputHook`` swallows a key only when the callback returns False
(``keyboardHook`` returns 1 for a falsy callback). The add-on's callback must
therefore return NVDA's own verdict, and nothing else - and it must return
quickly, because Windows drops a low-level hook that runs long, and a dropped
hook is a keyboard that stops answering.
"""

import unittest

import nvda_runtime as rt

TAB = 0x09
ENTER = 0x0D


class HookCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness(build_plugin=True, strict_widgets=True)
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.calls = []

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def install_original(self, verdict=True):
        """NVDA's own callback: records the key, answers ``verdict``."""

        def original(vkCode, scanCode, extended, injected):
            self.calls.append(vkCode)
            return verdict

        self.plugin._original_keyDownEvent = original
        return original

    def hook(self):
        return self.plugin._new_keyDownEvent


class TestTheHookPassesKeysOn(HookCase):
    def test_the_same_key_pressed_three_times_arrives_three_times(self):
        # The reported symptom: the second Tab never reached the dialog.
        self.install_original(True)
        results = [self.hook()(TAB, 0, False, False) for _ in range(3)]
        self.assertEqual([True, True, True], results)
        self.assertEqual([TAB, TAB, TAB], self.calls)

    def test_the_hooks_answer_is_nvdas_answer(self):
        self.install_original(True)
        self.assertTrue(self.hook()(TAB, 0, False, False))
        self.install_original(False)
        self.assertFalse(self.hook()(TAB, 0, False, False))

    def test_no_original_means_the_key_goes_on(self):
        self.plugin._original_keyDownEvent = None
        self.assertTrue(self.hook()(TAB, 0, False, False))

    def test_a_broken_handler_never_swallows_the_key(self):
        self.install_original(True)

        class Boom:
            @property
            def _cached_config(self):
                raise RuntimeError("no config")

        self.plugin.handler = Boom()
        self.assertTrue(self.hook()(TAB, 0, False, False))
        self.assertEqual([TAB], self.calls)

    def test_a_failing_nvda_handler_still_lets_the_key_through(self):
        def original(*args):
            raise RuntimeError("NVDA broke")

        self.plugin._original_keyDownEvent = original
        self.assertTrue(self.hook()(TAB, 0, False, False))


class TestTheHookDoesNoWorkInsideItself(HookCase):
    def test_the_typing_sound_is_queued_not_played_in_the_hook(self):
        self.install_original(True)
        self.h.handler._cached_config["typing_sounds"] = True
        self.h.handler._cached_config["typing_sounds_edit_only"] = False
        self.hook()(ENTER, 0, False, False)
        self.assertEqual([], self.h.handler.typing_sounds)
        self.h.runtime.flush_call_afters()
        self.assertEqual([{"vkCode": ENTER, "extended": False}],
                         self.h.handler.typing_sounds)

    def test_nothing_is_queued_when_every_option_is_off(self):
        self.install_original(True)
        cfg = self.h.handler._cached_config
        cfg["typing_sounds"] = False
        cfg["clipboard_enabled"] = False
        cfg["save_sound_enabled"] = False
        before = len(self.h.runtime.call_afters)
        self.hook()(TAB, 0, False, False)
        self.assertEqual(before, len(self.h.runtime.call_afters))

    def test_an_injected_key_queues_nothing(self):
        self.install_original(True)
        self.h.handler._cached_config["typing_sounds"] = True
        before = len(self.h.runtime.call_afters)
        self.hook()(ENTER, 0, False, True)
        self.assertEqual(before, len(self.h.runtime.call_afters))


class TestTheGesturePatchCannotEatAKey(unittest.TestCase):
    """A plain return from executeGesture consumes the key."""

    def test_the_original_is_recovered_instead_of_returning_early(self):
        import importlib

        with rt.harness(build_plugin=True, strict_widgets=True) as h:
            engine = importlib.import_module("globalPlugins.audiothemes.browserNavEngine")
            called = []
            engine.originalExecuteGesture = None
            engine.preExecuteGesture._aat_replaced = lambda *a, **k: called.append(1)
            engine.preExecuteGesture(object(), object())
            self.assertEqual([1], called, "the key was consumed without reaching NVDA")


if __name__ == "__main__":
    unittest.main()
