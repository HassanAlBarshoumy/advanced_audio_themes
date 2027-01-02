# -*- coding: UTF-8 -*-
"""The theme choice is one value for the whole of NVDA, not one per profile.

``enable_audio_themes`` and ``active_theme`` have no per-profile switch in the
settings panel, but NVDA's aggregated config writes a changed key into the most
recently activated profile that carries the section.  With an app profile or a
spelling-errors profile active, both keys were stored there, and every profile
switch handed back that profile's own copy: the enable flag and the active theme
flipped on their own.

The reads below are the ones that decide what the add-on does at load, so the
value they return is the value the user hears.
"""

import importlib
import types
import unittest

import nvda_runtime
import support


def section(**values):
    return {"audiothemes": dict(values)}


class FakeConf:
    """``config.conf``: the base profile first, then the active ones."""

    def __init__(self, profiles):
        self.profiles = profiles

    def __getitem__(self, key):
        return self.profiles[-1][key]

    def __contains__(self, key):
        return key in self.profiles[-1]


class ThemeChoiceCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.utils = importlib.import_module("globalPlugins.audiothemes.utils")
        self.log = support.StubLog()
        self.utils.log = self.log
        self.saved_config = self.utils.config
        self.addCleanup(setattr, self.utils, "config", self.saved_config)

    def with_profiles(self, base, *others):
        """The configuration NVDA hands the add-on: base first, then profiles."""
        conf = FakeConf([base] + list(others))
        self.utils.config = types.SimpleNamespace(conf=conf)
        return conf

    def test_a_profile_saying_false_does_not_turn_the_add_on_off(self):
        self.with_profiles(
            section(enable_audio_themes=True),
            section(enable_audio_themes=False),
        )
        self.assertIs(True, self.utils.read_theme_choice("enable_audio_themes"))

    def test_a_profile_saying_true_does_not_turn_the_add_on_on(self):
        self.with_profiles(
            section(enable_audio_themes=False),
            section(enable_audio_themes=True),
        )
        self.assertIs(False, self.utils.read_theme_choice("enable_audio_themes"))

    def test_the_active_theme_is_the_base_one_not_the_profile_one(self):
        self.with_profiles(
            section(active_theme="Studio"),
            section(active_theme="Rain"),
        )
        self.assertEqual("Studio", self.utils.read_theme_choice("active_theme"))

    def test_a_value_left_in_a_profile_by_an_older_version_is_still_read(self):
        # Nothing in the base profile: the aggregate read keeps a fresh install
        # working, and the source is logged so a report can be followed.
        self.with_profiles(section(), section(enable_audio_themes=True))
        self.assertIs(True, self.utils.read_theme_choice("enable_audio_themes"))
        self.assertTrue(
            any("aggregate" in text for _level, text in self.log.messages),
            "the read did not say where the value came from",
        )

    def test_a_missing_key_keeps_its_default(self):
        self.with_profiles(section(), section())
        self.assertEqual("None-theme", self.utils.read_theme_choice("active_theme", "None-theme"))


if __name__ == "__main__":
    unittest.main()
