# -*- coding: UTF-8 -*-
"""Deleting a theme must not change the active theme.

Removing any theme used to switch the active theme to the first remaining one,
even when the deleted theme was not the active one.
"""

import unittest

import support

HANDLER = "globalPlugins/audiothemes/handler.py"
SETTINGS = "globalPlugins/audiothemes/settings.py"


class TestActiveThemeAfterRemoval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.after = staticmethod(
            support.load_parts(
                HANDLER, functions=("active_theme_after_removal",)
            )["active_theme_after_removal"]
        )

    def test_deleting_another_theme_keeps_the_active_one(self):
        self.assertEqual(
            self.after("Forest", "Ocean", ["Default", "Forest", "Ocean"]),
            "Forest",
        )

    def test_deleting_the_active_theme_prefers_the_default_theme(self):
        self.assertEqual(
            self.after("Forest", "Forest", ["Default", "Ocean"]),
            "Default",
        )

    def test_deleting_the_active_theme_without_default_picks_the_first(self):
        self.assertEqual(self.after("Forest", "Forest", ["Ocean", "Metal"]), "Ocean")

    def test_deleting_the_last_theme_leaves_no_active_theme(self):
        self.assertEqual(self.after("Forest", "Forest", []), "")
        self.assertEqual(self.after("Forest", "Forest", ["Forest"]), "")

    def test_an_unset_active_theme_does_not_stay_unset(self):
        self.assertEqual(self.after("", "Ocean", ["Default", "Forest"]), "Default")

    def test_the_removed_folder_is_never_chosen(self):
        self.assertEqual(self.after("Ocean", "Ocean", ["Ocean", "Forest"]), "Forest")


class TestSettingsRemoval(unittest.TestCase):
    def test_the_dialog_no_longer_switches_the_theme_unconditionally(self):
        text = support.read_text(SETTINGS)
        remove = text.split(
            "    def onRemove(self, event: wx.CommandEvent) -> None:", 1
        )[1].split("    def onAdd(self, event: wx.CommandEvent) -> None:", 1)[0]
        self.assertIn("active_theme_after_removal(", remove)
        self.assertNotIn(
            'config.conf["audiothemes"]["active_theme"] = remaining[0].folder', remove
        )


if __name__ == "__main__":
    unittest.main()
