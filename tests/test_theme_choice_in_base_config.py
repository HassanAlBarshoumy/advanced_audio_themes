# -*- coding: UTF-8 -*-
"""The enable flag and the chosen theme belong to the base profile.

NVDA's ``config.AggregatedSection._getUpdateSection()`` writes into the most
recently activated profile that contains the section, so with a triggered app
profile active both keys were stored in that profile - and every switch of the
profile handed back the profile's own copy.  That is the enable flag and the
theme flipping on their own, which a user reported after 10.23.
"""

import importlib
import sys
import types
import unittest

import nvda_runtime
import support


class ThemeChoiceCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.utils = importlib.import_module("globalPlugins.audiothemes.utils")
        self.conf = self.h.conf
        # The base profile (nvda.ini) first, then a triggered app profile that
        # already carries the section, as the reported machine's did.
        self.conf.profiles = [
            {},
            {
                "audiothemes": {
                    "enable_audio_themes": True,
                    "active_theme": "Default",
                    "volume": 40,
                }
            },
        ]
        self.conf.rootSection = types.SimpleNamespace(_cache={})

    def stored(self, profile, key):
        return profile.get("audiothemes", {}).get(key, "<absent>")

    def test_the_two_keys_go_into_the_base_profile(self):
        self.utils.write_theme_choice_to_base("enable_audio_themes", False)
        self.utils.write_theme_choice_to_base("active_theme", "Forest")
        self.assertIs(False, self.stored(self.conf.profiles[0], "enable_audio_themes"))
        self.assertEqual("Forest", self.stored(self.conf.profiles[0], "active_theme"))

    def test_a_copy_an_older_version_left_in_a_profile_is_removed(self):
        self.utils.write_theme_choice_to_base("enable_audio_themes", False)
        self.utils.write_theme_choice_to_base("active_theme", "Forest")
        self.assertEqual("<absent>", self.stored(self.conf.profiles[1], "enable_audio_themes"))
        self.assertEqual("<absent>", self.stored(self.conf.profiles[1], "active_theme"))

    def test_the_rest_of_the_profile_section_is_untouched(self):
        self.utils.write_theme_choice_to_base("active_theme", "Forest")
        self.assertEqual(40, self.stored(self.conf.profiles[1], "volume"))

    def test_the_aggregate_section_does_not_keep_the_value_either(self):
        # The aggregate write is what landed in the active profile in the first
        # place; the helper must not fall back to it.
        self.utils.write_theme_choice_to_base("enable_audio_themes", False)
        self.assertNotIn("enable_audio_themes", self.h.section())

    def test_no_module_writes_the_two_keys_through_the_active_profile(self):
        """Any assignment to either key, on any object, not just the literal shape.

        ``conf = config.conf["audiothemes"]; conf["active_theme"] = ...`` is the
        same write as the long form and a text search for the long form misses
        it, so this reads the code instead.  installTasks is the one exception:
        it runs during installation, when no configuration profile is active.
        """
        import ast

        keys = {"enable_audio_themes", "active_theme"}
        found = []
        for name in ("settings.py", "__init__.py", "handler.py"):
            relative = "globalPlugins/audiothemes/" + name
            tree = ast.parse(support.read_text(relative))
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    targets = node.targets
                elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
                    targets = [node.target]
                else:
                    continue
                for target in targets:
                    if not isinstance(target, ast.Subscript):
                        continue
                    index = target.slice
                    if isinstance(index, ast.Constant) and index.value in keys:
                        found.append("%s:%d" % (relative, node.lineno))
        self.assertEqual([], found, "these writes land in whichever profile is active: %r" % (found,))

    def test_a_base_that_refuses_the_write_keeps_the_profile_copies(self):
        class Refuses(dict):
            def __setitem__(self, key, value):
                raise RuntimeError("this profile is read-only")

        self.conf.profiles[0] = Refuses()
        self.assertFalse(self.utils.write_theme_choice_to_base("active_theme", "Forest"))
        self.assertEqual(
            "Default",
            self.stored(self.conf.profiles[1], "active_theme"),
            "the only copy of the value was removed after the base write failed",
        )
        warnings = [
            text
            for level, text in sys.modules["logHandler"].log.messages
            if level == "warning"
        ]
        self.assertTrue(
            [text for text in warnings if "could not write active_theme" in text],
            "the user was not told that the protection is not in place: %r" % (warnings,),
        )


if __name__ == "__main__":
    unittest.main()
