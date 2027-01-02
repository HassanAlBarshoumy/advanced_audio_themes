# -*- coding: UTF-8 -*-
"""Confirming the settings dialog must not re-apply a configuration that did not change.

A user's report showed the configuration applied eight times in three seconds
while the settings window was open, alternating between enabled and disabled.
NVDA calls the panel's postSave on every confirmation; it must cost nothing when
the user changed nothing.
"""

import unittest

import nvda_runtime


class PostSaveCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        from globalPlugins.audiothemes import settings as settings_module

        self.settings = settings_module
        self.notifies = []
        self._real_notify = settings_module.notify_theme_changed
        settings_module.notify_theme_changed = lambda reason: self.notifies.append(reason)
        self.addCleanup(
            setattr, settings_module, "notify_theme_changed", self._real_notify
        )
        self.panel = object.__new__(settings_module.AudioThemesSettingsPanel)
        self.panel._settings_signature = self.panel._settings_signature_now()

    def test_a_save_that_changed_nothing_does_not_re_apply(self):
        for _save in range(8):
            self.panel.postSave()
        self.assertEqual([], self.notifies)

    def test_a_real_change_is_applied_once(self):
        self.h.section()["volume"] = 55
        self.panel.postSave()
        self.panel.postSave()
        self.assertEqual(1, len(self.notifies))

    def test_the_panel_remembers_the_new_values_after_applying_them(self):
        self.h.section()["volume"] = 55
        self.panel.postSave()
        self.assertEqual(self.panel._settings_signature_now(), self.panel._settings_signature)

    def test_a_missing_section_still_applies(self):
        self.panel._settings_signature = None
        self.panel.postSave()
        self.assertEqual(1, len(self.notifies))

    def test_an_unreadable_signature_does_not_announce_a_save(self):
        # Nothing can be compared when the section cannot be read, and
        # re-applying on every confirmation (with "settings saved" spoken each
        # time) is what a report after 10.23 showed.
        self.panel._settings_signature_now = lambda: None
        for _save in range(3):
            self.panel.postSave()
        self.assertEqual([], self.notifies)

    def test_the_save_names_the_source_that_caused_it(self):
        self.h.section()["volume"] = 55
        self.panel.postSave()
        self.assertEqual(["settings: panel saved"], self.notifies)


if __name__ == "__main__":
    unittest.main()
