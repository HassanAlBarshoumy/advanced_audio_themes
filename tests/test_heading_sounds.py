# -*- coding: UTF-8 -*-
"""Heading sounds must reach their own level, and only headings are new sound.

The report: the custom heading 1-6 sounds never play, the generic heading sound
plays instead. The level-specific sound is chosen in the control-field speech
hook, and that hook was gated on ``fieldType == "start"``. NVDA does not pass a
plain "start" for a control field: it passes "start_addedToControlFieldStack",
"start_relative" and "start_inControlFieldStack" (source/speech/speech.py,
quoted in nvaccess/nvda#17862), so the branch never ran.

Every sound on this path - the heading's own level sound and every other
element's sound - sits behind the one shipped "document_role_sounds" option.
It is on by default; off means the path is silent, headings included.
"""

import importlib
import unittest

import nvda_runtime as rt


class FakePlugin:
    """Stands in for the global plugin the hook looks for."""

    def __init__(self, document_role_sounds=True):
        self.__module__ = "globalPlugins.audiothemes"
        self.played = []
        self.handler = type("H", (), {})()
        self.handler._cached_config = {"document_role_sounds": document_role_sounds}

    def _unspoken_play_role(self, role_val, states, heading_level=None, batch=None, first_or_last=None):
        self.played.append((role_val, heading_level))


class HeadingSoundCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")
        cls.control = cls.h.runtime.modules["controlTypes"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.frenzy._last_role_sound = (None, None, None, 0.0)

    def attrs(self, role, level=None):
        attrs = {"role": role, "states": set()}
        if level is not None:
            attrs["level"] = level
        return attrs

    def decision(self, attrs, field_type, plugin=None):
        return self.frenzy._control_field_role_sound(
            attrs, field_type, plugin or FakePlugin()
        )


class TestStartFieldTypes(HeadingSoundCase):
    def test_every_start_type_plays_a_heading(self):
        heading = self.control.Role.HEADING
        for field_type in ("start", "start_addedToControlFieldStack", "start_relative"):
            with self.subTest(field_type=field_type):
                self.frenzy._last_role_sound = (None, None, None, 0.0)
                self.assertEqual(
                    (getattr(heading, "value", heading), 2, None),
                    self.decision(self.attrs(heading, 2), field_type),
                )

    def test_an_ancestor_field_does_not_play_again(self):
        # start_inControlFieldStack is a field already in the stack: playing it
        # would double every heading in the document.
        self.assertIsNone(
            self.decision(self.attrs(self.control.Role.HEADING, 2), "start_inControlFieldStack")
        )

    def test_an_end_type_does_not_play(self):
        self.assertIsNone(self.decision(self.attrs(self.control.Role.HEADING, 2), "end"))

    def test_a_field_without_a_role_does_not_play(self):
        self.assertIsNone(self.decision({}, "start_addedToControlFieldStack"))


class TestHeadingLevels(HeadingSoundCase):
    def test_the_level_travels_with_the_heading(self):
        heading = self.control.Role.HEADING
        self.assertEqual(
            (getattr(heading, "value", heading), 4, None),
            self.decision(self.attrs(heading, 4), "start_addedToControlFieldStack"),
        )

    def test_a_heading_without_a_level_still_plays(self):
        heading = self.control.Role.HEADING
        role, level, _edge = self.decision(self.attrs(heading), "start_addedToControlFieldStack")
        self.assertEqual(getattr(heading, "value", heading), role)
        self.assertIsNone(level)

    def test_the_heading_role_follows_the_option(self):
        # One switch for the whole path: off means silent, the heading too.
        heading = self.control.Role.HEADING
        self.assertIsNone(
            self.decision(self.attrs(heading, 3), "start_relative", FakePlugin(document_role_sounds=False))
        )
        self.assertIsNotNone(
            self.decision(self.attrs(heading, 3), "start_relative", FakePlugin(document_role_sounds=True))
        )


class TestOtherRoles(HeadingSoundCase):
    def test_a_button_in_a_document_is_silent_when_the_option_is_off(self):
        plugin = FakePlugin(document_role_sounds=False)
        self.assertIsNone(
            self.decision(self.attrs(self.control.Role.BUTTON), "start_addedToControlFieldStack", plugin)
        )

    def test_a_button_in_a_document_plays_when_the_option_is_on(self):
        plugin = FakePlugin(document_role_sounds=True)
        decision = self.decision(
            self.attrs(self.control.Role.BUTTON), "start_addedToControlFieldStack", plugin
        )
        self.assertEqual(
            (getattr(self.control.Role.BUTTON, "value", self.control.Role.BUTTON), None, None),
            decision,
        )

    def test_an_ignored_role_stays_silent_even_with_the_option_on(self):
        plugin = FakePlugin(document_role_sounds=True)
        self.assertIsNone(self.decision(self.attrs(self.control.Role.DOCUMENT), "start", plugin))


class TestOneSoundPerField(HeadingSoundCase):
    def test_the_same_field_announced_twice_plays_once(self):
        attrs = self.attrs(self.control.Role.HEADING, 2)
        plugin = FakePlugin()
        self.assertIsNotNone(self.decision(attrs, "start_addedToControlFieldStack", plugin))
        self.assertIsNone(self.decision(attrs, "start_relative", plugin))

    def test_a_different_field_plays(self):
        plugin = FakePlugin()
        self.assertIsNotNone(
            self.decision(self.attrs(self.control.Role.HEADING, 2), "start", plugin)
        )
        self.assertIsNotNone(
            self.decision(self.attrs(self.control.Role.HEADING, 2), "start", plugin)
        )


class TestHookWiring(unittest.TestCase):
    """The hook must reach the real plugin, not only the decision helper."""

    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        import importlib

        self.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")
        self.plugin = self.h.plugin
        self.control = self.h.runtime.modules["controlTypes"][0]
        self.frenzy._last_role_sound = (None, None, None, 0.0)
        self.frenzy.original_getControlFieldSpeech = lambda *a, **k: []
        self.frenzy.isPhoneticPunctuationEnabled = lambda: False
        self.played = []
        self.plugin._unspoken_play_role = (
            lambda role, states, heading_level=None, batch=None, first_or_last=None:
            self.played.append((role, heading_level))
        )

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_the_plugin_registers_itself_with_the_hook(self):
        self.assertIs(self.plugin, self.frenzy._role_sound_plugin)

    def test_a_control_field_reaches_the_plugin(self):
        heading = self.control.Role.HEADING
        self.frenzy._new_getControlFieldSpeech_inner(
            {"role": heading, "level": 3, "states": set()},
            [],
            "start_addedToControlFieldStack",
        )
        self.assertEqual(1, len(self.played))
        self.assertEqual(3, self.played[0][1])

    def test_an_ignored_field_never_reaches_the_plugin(self):
        self.frenzy._new_getControlFieldSpeech_inner(
            {"role": self.control.Role.DOCUMENT, "states": set()}, [], "start"
        )
        self.assertEqual([], self.played)

    def test_a_finished_plugin_is_forgotten(self):
        self.plugin.terminate()
        self.assertIsNone(self.frenzy._role_sound_plugin)


if __name__ == "__main__":
    unittest.main()
