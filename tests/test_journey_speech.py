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
