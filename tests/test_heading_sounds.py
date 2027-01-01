# -*- coding: UTF-8 -*-
"""Heading sounds must reach their own level, and only headings are new sound.

The report: the custom heading 1-6 sounds never play, the generic heading sound
plays instead. The level-specific sound is chosen in the control-field speech
hook, and that hook was gated on ``fieldType == "start"``. NVDA does not pass a
plain "start" for a control field: it passes "start_addedToControlFieldStack",
"start_relative" and "start_inControlFieldStack" (source/speech/speech.py,
quoted in nvaccess/nvda#17862), so the branch never ran.

Every other role inside a document is new sound - it never played before - so
it is behind the "document_role_sounds" option, off by default.
"""

import importlib
import unittest

import nvda_runtime as rt


class FakePlugin:
    """Stands in for the global plugin the hook looks for."""

    def __init__(self, document_role_sounds=False):
        self.__module__ = "globalPlugins.audiothemes"
        self.played = []
        self.handler = type("H", (), {})()
        self.handler._cached_config = {"document_role_sounds": document_role_sounds}

    def _unspoken_play_role(self, role_val, states, heading_level=None):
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
                    (getattr(heading, "value", heading), 2),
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
            (getattr(heading, "value", heading), 4),
            self.decision(self.attrs(heading, 4), "start_addedToControlFieldStack"),
        )

    def test_a_heading_without_a_level_still_plays(self):
        heading = self.control.Role.HEADING
        role, level = self.decision(self.attrs(heading), "start_addedToControlFieldStack")
        self.assertEqual(getattr(heading, "value", heading), role)
        self.assertIsNone(level)

    def test_the_heading_role_is_never_behind_the_option(self):
        heading = self.control.Role.HEADING
        plugin = FakePlugin(document_role_sounds=False)
        self.assertIsNotNone(
            self.decision(self.attrs(heading, 3), "start_relative", plugin)
        )


class TestOtherRoles(HeadingSoundCase):
    def test_a_button_in_a_document_is_silent_by_default(self):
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
            (getattr(self.control.Role.BUTTON, "value", self.control.Role.BUTTON), None),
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


if __name__ == "__main__":
    unittest.main()
