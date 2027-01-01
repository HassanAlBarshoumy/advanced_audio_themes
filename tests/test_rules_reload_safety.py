# -*- coding: UTF-8 -*-
"""A damaged rules file is reported, not raised out of the add-on.

reloadRules() parsed the file with json.loads and let JSONDecodeError escape.
The settings panel builds itself by calling it, so a damaged file meant the
panel could not be opened at all, and at start-up the rules stayed empty for
the rest of the session with nothing said to the user.

The file is now reported once, the rules already in memory are kept, and the
panel builds with whatever is loaded (nothing) instead of failing.
"""

import importlib
import os
import shutil
import tempfile
import unittest

import nvda_runtime as rt

PACKAGE = "globalPlugins.audiothemes"


class RulesCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness()
        cls.h.__enter__()
        cls.phonetic = importlib.import_module(PACKAGE + ".phoneticPunctuation")
        cls.gui_module = importlib.import_module(PACKAGE + ".phoneticPunctuationGui")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rules = os.path.join(self.tmp.name, "earconsAndSpeechRules.json")
        self.saved_rules_name = self.phonetic.rulesFileName
        self.saved_pp_rules_name = self.phonetic.ppRulesFileName
        self.phonetic.rulesFileName = self.rules
        self.phonetic.ppRulesFileName = os.path.join(self.tmp.name, "old-rules.json")
        self.phonetic._rules_error_reported = False
        self.saved_rules_by_frenzy = self.phonetic.rulesByFrenzy
        # Run whatever an earlier test left queued before counting messages.
        self.h.runtime.flush_call_afters()
        self.h.runtime.message_boxes = []

    def tearDown(self):
        self.phonetic.rulesFileName = self.saved_rules_name
        self.phonetic.ppRulesFileName = self.saved_pp_rules_name
        self.phonetic.rulesByFrenzy = self.saved_rules_by_frenzy
        self.phonetic._rules_error_reported = False
        self.tmp.cleanup()

    def write(self, text):
        with open(self.rules, "w", encoding="utf-8") as handle:
            handle.write(text)

    def load_the_shipped_rules(self):
        shutil.copy(self.phonetic.defaultRulesFileName, self.rules)
        self.phonetic.reloadRules()
        self.assertTrue(self.phonetic.rulesByFrenzy)

    def messages(self):
        self.h.runtime.flush_call_afters()
        return [entry[0] for entry in self.h.runtime.message_boxes]


class TestDamagedRulesFile(RulesCase):
    def test_a_damaged_file_does_not_raise_and_keeps_the_loaded_rules(self):
        self.load_the_shipped_rules()
        before = dict(self.phonetic.rulesByFrenzy)
        self.write('[{"type": "text", ')
        self.assertFalse(self.phonetic.reloadRules())
        self.assertEqual(before, self.phonetic.rulesByFrenzy)

    def test_a_damaged_file_is_reported_once(self):
        self.load_the_shipped_rules()
        self.write('[{"type": "text", ')
        self.phonetic.reloadRules()
        self.phonetic.reloadRules()
        messages = self.messages()
        self.assertEqual(1, len(messages), messages)
        self.assertIn("valid rules list", messages[0])

    def test_a_file_that_is_not_a_list_is_reported_not_raised(self):
        self.load_the_shipped_rules()
        self.write('{"rules": []}')
        self.assertFalse(self.phonetic.reloadRules())
        self.assertIn("valid rules list", self.messages()[0])

    def test_an_unreadable_path_is_reported_not_raised(self):
        # A directory where the file belongs: exists() is true, open() fails
        # with an OSError on every platform, which is what a locked file does.
        os.makedirs(self.rules)
        self.assertFalse(self.phonetic.reloadRules())
        self.assertIn("valid rules list", self.messages()[0])

    def test_a_missing_file_is_still_created_from_the_defaults(self):
        self.phonetic.reloadRules()
        self.assertTrue(os.path.isfile(self.rules))
        self.assertTrue(self.phonetic.rulesByFrenzy)


class TestRulesPanel(RulesCase):
    def test_the_panel_builds_when_no_rules_are_loaded(self):
        """The damaged file that used to stop the panel from opening."""
        self.write('[{"type": "text", ')
        self.phonetic.rulesByFrenzy = None
        panel = self.gui_module.RulesDialog(None)
        self.assertIsNotNone(panel)
        self.assertEqual([], panel.allRules)


if __name__ == "__main__":
    unittest.main()
