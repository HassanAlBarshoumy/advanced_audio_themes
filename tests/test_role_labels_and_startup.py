# -*- coding: UTF-8 -*-
"""NVDA's role labels are real, and the deferred start-up path really runs.

Two things the suite used to take on trust. The role and state labels were
stand-ins, so every role name the add-on builds came out of a stand-in, and
``core.postNvdaStartup`` was a stand-in too, so ``register`` stored nothing and
the work the add-on defers to it never ran in a test.
"""

import importlib
import unittest

import nvda_control_types
import nvda_runtime as rt


class RoleLabelCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.control = cls.h.runtime.modules["controlTypes"][0]
        cls.pp = importlib.import_module("globalPlugins.audiothemes.phoneticPunctuation")
        cls.handler_module = importlib.import_module("globalPlugins.audiothemes.handler")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_the_labels_are_nvdas_words_not_the_enum_names(self):
        # "edit", not "editabletext": a table built from the names would pass a
        # check that only asked for a string.
        self.assertEqual("edit", self.control.roleLabels[self.control.Role.EDITABLETEXT])
        self.assertEqual("check box", self.control.roleLabels[self.control.Role.CHECKBOX])
        self.assertEqual("heading", self.control.roleLabels[self.control.Role.HEADING])
        self.assertEqual("focused", self.control.stateLabels[self.control.State.FOCUSED])

    def test_the_values_are_nvdas_values(self):
        self.assertEqual(40, self.control.Role.HEADING.value)
        self.assertEqual(9, self.control.Role.BUTTON.value)
        self.assertEqual(1 << 1, self.control.State.FOCUSED.value)

    def test_every_role_and_state_has_a_label(self):
        for member in self.control.Role:
            self.assertIsInstance(member.displayString, str, member.name)
        for member in self.control.State:
            self.assertIsInstance(member.displayString, str, member.name)

    def test_the_table_is_nvdas_own(self):
        # The harness's table and the copy in nvda_control_types must be the
        # same list: a hand-written extra role would show up here.
        self.assertEqual(set(nvda_control_types.ROLES), {m.name for m in self.control.Role})
        self.assertEqual(set(nvda_control_types.STATES), {m.name for m in self.control.State})

    def test_a_role_nvda_does_not_have_does_not_exist(self):
        # The two names are deliberately misspelled: they must not exist.
        with self.assertRaises(AttributeError):
            _ = self.control.Role.BUTTONN
        with self.assertRaises(AttributeError):
            _ = self.control.State.FOCUSEDD

    def test_the_add_on_builds_its_role_names_from_the_real_labels(self):
        theme_roles = self.handler_module.theme_roles
        self.assertEqual("button", theme_roles[self.control.Role.BUTTON])
        self.assertEqual("heading", theme_roles[self.control.Role.HEADING])


class DeferredStartupCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.pp = importlib.import_module("globalPlugins.audiothemes.phoneticPunctuation")
        cls.core = cls.h.runtime.modules["core"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_the_handler_is_registered_on_nvdas_own_extension_point(self):
        self.assertIn(self.pp.onPostNvdaStartup, self.core.postNvdaStartup.handlers)

    def test_notifying_it_loads_the_speech_rules(self):
        # The path a user gets when NVDA starts: the event fires, the rules are
        # read and the feature works. With a stand-in this never ran.
        self.pp._rules_loaded_once = False
        self.pp.rulesByFrenzy = None
        self.core.postNvdaStartup.notify()
        self.assertTrue(self.pp._rules_loaded_once, "the deferred start-up work never ran")
        self.assertTrue(self.pp.rulesByFrenzy, "no speech rules were loaded")

    def test_unregistering_stops_it(self):
        self.core.postNvdaStartup.unregister(self.pp.onPostNvdaStartup)
        self.assertNotIn(self.pp.onPostNvdaStartup, self.core.postNvdaStartup.handlers)
        self.core.postNvdaStartup.register(self.pp.onPostNvdaStartup)


if __name__ == "__main__":
    unittest.main()
