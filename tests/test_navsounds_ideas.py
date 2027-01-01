# -*- coding: UTF-8 -*-
"""Two habits borrowed from NavigationSounds, pinned so they cannot regress.

1. Suppressing the role or the state in speech is only right while the user is
   moving (focus, caret, quick navigation).  On a query the user asked for the
   description on purpose, so the words stay.
2. A wrapped function is put back only when the value in place is still ours;
   otherwise another add-on's wrapper would be dropped silently.
"""

import sys
import unittest

import nvda_runtime


def output_reason():
    return sys.modules["NVDAObjects"].controlTypes.OutputReason


class ReasonCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        handler_module = sys.modules["globalPlugins.audiothemes.handler"]
        self.handler_module = handler_module
        # The real handler: the harness's stand-in has no speech hook.
        self.handler = handler_module.AudioThemesHandler()
        self.addCleanup(self.handler.close)

    def suppress(self, reason):
        return self.handler_module._reason_suppresses_speech(reason)


class TestOnlyMovingSuppressesSpeech(ReasonCase):
    def test_focus_caret_and_quick_navigation_suppress(self):
        for name in ("FOCUS", "CARET", "QUICKNAV"):
            self.assertTrue(self.suppress(getattr(output_reason(), name)), name)

    def test_a_query_does_not_suppress(self):
        for name in ("QUERY", "SAYALL", "CHANGE", "ONLYCACHE"):
            reason = getattr(output_reason(), name, None)
            if reason is None:
                continue
            self.assertFalse(self.suppress(reason), name)

    def test_the_reason_is_matched_by_name_not_by_value(self):
        class Renumbered:
            # Same name, different value: a numeric match would get this wrong.
            name = "QUERY"
            value = 999

        self.assertFalse(self.suppress(Renumbered()))
        self.assertTrue(
            self.suppress(type("R", (), {"name": "FOCUS", "value": 999})())
        )


class TestTheQueryKeepsTheRole(ReasonCase):
    def test_a_query_is_not_stripped_of_its_role(self):
        calls = []
        real = self.handler._NVDA_getPropertiesSpeech

        def capture(reason=None, **kwargs):
            calls.append(dict(kwargs))
            return []

        self.handler._NVDA_getPropertiesSpeech = capture
        self.handler.player = None  # no player: the role would normally be cut
        try:
            self.handler._hook_getSpeechTextForProperties(
                output_reason().QUERY, role=1, states=set()
            )
            self.handler._hook_getSpeechTextForProperties(
                output_reason().FOCUS, role=1, states=set()
            )
        finally:
            self.handler._NVDA_getPropertiesSpeech = real
        self.assertIn("role", calls[0], "a query lost its role")
        self.assertNotIn("role", calls[1], "a focus event kept its role")


class TestTheWrapperIsPutBackOnlyWhenItIsStillOurs(unittest.TestCase):
    def test_our_wrapper_is_restored(self):
        with nvda_runtime.harness():
            speech = sys.modules["speech"]
            handler = sys.modules["globalPlugins.audiothemes.handler"].AudioThemesHandler()
            hook = handler._hook_getSpeechTextForProperties
            speech.speech.getPropertiesSpeech = hook
            handler.close()
            self.assertIsNot(hook, speech.speech.getPropertiesSpeech)

    def test_someone_elses_wrapper_is_left_in_place(self):
        with nvda_runtime.harness():
            speech = sys.modules["speech"]
            handler = sys.modules["globalPlugins.audiothemes.handler"].AudioThemesHandler()

            def other(**kwargs):
                return []

            speech.speech.getPropertiesSpeech = other
            handler.close()
            self.assertIs(other, speech.speech.getPropertiesSpeech)


if __name__ == "__main__":
    unittest.main()
