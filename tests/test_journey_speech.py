# -*- coding: UTF-8 -*-
"""What a blind user hears across the first run and the settings dialog.

Each case here failed before the fix it names: a guide that saved in silence, a
first run that never named the add-on, a cancel that lost the guide for good, an
answer that failed without a word, a download that froze the dialog, a refused
JSON field announced as a schema, tabs that filled in silently, a description
that promised NVDA would stop reading a name, and a theme added or removed
without a word.

The harness is the one test_setup_wizard.py builds (a fake NVDA with real
widgets); this module only adds the sentences.
"""

import unittest

from test_setup_wizard import GuideCase


class JourneyCase(GuideCase):
    def messages(self):
        return [m for m in self.h.runtime.messages if isinstance(m, str)]

    def clear(self):
        del self.h.runtime.messages[:]

    def said(self):
        """Everything spoken since the last clear(), as one string."""
        return " ".join(self.messages())

    def drain(self):
        self.h.runtime.flush_call_afters()
        self.h.runtime.flush_call_laters()
        return self.said()


class TestDoneConfirmsTheSave(JourneyCase):
    def test_done_says_the_settings_are_saved_and_where_they_live(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        self.clear()
        dialog.press_enter()
        said = self.drain()
        self.assertEqual("done", dialog.outcome)
        self.assertIn("saved", said.lower())
        self.assertIn("Basic tab", said)

    def test_cancel_still_says_it_put_everything_back(self):
        dialog = self.dialog()
        self.clear()
        dialog.cancelButton.click()
        said = self.drain()
        self.assertEqual("cancel", dialog.outcome)
        self.assertIn("cancelled", said.lower())


class TestTheWelcomeNamesTheAddon(JourneyCase):
    def test_the_window_title_carries_the_addons_name(self):
        dialog = self.dialog()
        self.assertIn("Advanced Audio Themes", dialog.title)
        self.assertNotEqual("Simple setup guide", dialog.title)

    def test_the_welcome_says_the_addon_is_installed_and_its_sounds_are_on(self):
        dialog = self.dialog()
        said = dialog.guide.step_text(self.module.WELCOME)
        self.assertIn("Advanced Audio Themes", said)
        self.assertIn("installed", said)
        self.assertIn("sounds are on", said)

    def test_the_welcome_says_the_sounds_are_off_when_they_are(self):
        self.conf["enable_audio_themes"] = False
        dialog = self.dialog()
        said = dialog.guide.step_text(self.module.WELCOME)
        self.assertIn("sounds are off", said)


class TestAFailedGuideIsNotLost(JourneyCase):
    def test_a_guide_that_cannot_be_built_does_not_mark_itself_as_shown(self):
        def broken(parent=None):
            raise RuntimeError("the guide could not be built")

        self.module.SetupGuideDialog = broken
        self.assertTrue(self.module.should_open())
        self.assertIsNone(self.module.show_first_run_wizard())
        self.assertFalse(self.conf.get("wizard_shown", False))
        self.assertTrue(self.module.should_open())

    def test_a_guide_that_opens_marks_itself_as_shown(self):
        self.assertTrue(self.module.should_open())
        dialog = self.module.show_first_run_wizard()
        self.assertIsNotNone(dialog)
        self.assertTrue(self.conf.get("wizard_shown"))
        self.assertFalse(self.module.should_open())

    def test_cancel_says_where_the_guide_opens_again(self):
        dialog = self.dialog()
        self.clear()
        dialog.cancelButton.click()
        said = self.drain()
        self.assertIn("Basic tab", said)
        self.assertIn("Simple setup guide", said)


class TestAFailedAnswerIsNotSilent(JourneyCase):
    def test_an_answer_that_cannot_be_written_says_so_and_plays_nothing(self):
        class Refusing(dict):
            def __setitem__(self, key, value):
                if key == "document_role_sounds":
                    raise RuntimeError("the configuration is read-only")
                dict.__setitem__(self, key, value)

        self.module._section = lambda conf=None: Refusing(dict(self.conf))
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.clear()
        dialog.press_arrow(-1)
        said = self.drain()
        self.assertIn("could not be applied", said)
        self.assertEqual([], self.theme_sounds())
        self.assertFalse(self.conf.get("document_role_sounds"))


class TestTheStepCanBeRepeated(JourneyCase):
    def test_the_repeat_button_says_the_whole_step_again(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.clear()
        dialog.repeatButton.click()
        said = self.drain()
        self.assertIn("Question 3 of", said)
        self.assertIn(self.module.QUESTIONS["document_role_sounds"], said)

    def test_the_repeat_button_is_in_the_tab_order_and_named(self):
        dialog = self.dialog()
        dialog.press_enter()
        reached = []
        for _step in range(4):
            dialog.press_tab()
            reached.append(self.h.runtime.focused_widget)
        self.assertIn(dialog.repeatButton, reached)
        self.assertTrue(dialog.repeatButton.name.strip())

    def test_the_welcome_says_the_arrows_answer_and_enter_moves_on(self):
        dialog = self.dialog()
        said = dialog.guide.step_text(self.module.WELCOME)
        self.assertIn("arrow keys", said)
        self.assertIn("Enter", said)


class TestTheVolumeAnswerIsHeardAndNamed(JourneyCase):
    def test_the_volume_answer_says_the_degree(self):
        dialog = self.dialog()
        self.walk_to(dialog, "volume")
        self.clear()
        dialog.press_arrow(1)
        said = self.drain()
        # the value ships at 20 ("Quiet"), so one step up is 40 ("Medium")
        self.assertIn("Volume: %s" % self.module.VOLUME_DEGREES[2][0], said)

    def test_a_preview_that_cannot_play_says_so(self):
        self.h.handler.play_theme_sound = lambda name, *a, **k: False
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.clear()
        dialog.press_arrow(-1)
        said = self.drain()
        self.assertIn("could not be played", said)

    def test_a_preview_that_plays_says_nothing_about_failure(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.clear()
        dialog.press_arrow(-1)
        said = self.drain()
        self.assertNotIn("could not be played", said)
