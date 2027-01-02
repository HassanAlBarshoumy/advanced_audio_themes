# -*- coding: UTF-8 -*-
"""The four settings dialogs.

Each of these is a class NVDA constructs and shows. A failure inside
``makeSettings`` is not a crash in the log: NVDA reports "error opening
settings", the panel never appears, and every option behind it is unreachable
for a user who cannot see the screen to work around it.

The tests build the real classes against the fake ``SettingsPanel`` base,
which calls ``makeSettings`` the way NVDA does, and check that the widgets the
panel's own code depends on were created.
"""

import importlib
import unittest

import nvda_runtime as rt

COVERS = [
    "globalPlugins.audiothemes.settings:AudioThemesSettingsPanel",
    "globalPlugins.audiothemes.browserNavEngine:SettingsDialog",
    "globalPlugins.audiothemes.browserNavEngine.quickJump:SettingsDialog",
    "globalPlugins.audiothemes.phoneticPunctuationGui:RulesDialog",
]

PACKAGE = "globalPlugins.audiothemes"


class DialogTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def panel(self, module_name, class_name):
        module = importlib.import_module(PACKAGE + "." + module_name)
        return module, getattr(module, class_name)


class TestAudioThemesSettingsPanel(DialogTestCase):
    def setUp(self):
        super().setUp()
        module, panel_class = self.panel("settings", "AudioThemesSettingsPanel")
        self.module = module
        self.panel_class = panel_class
        self.panel = panel_class(None)

    def test_panel_is_a_settings_panel_with_a_title(self):
        settings_panel = self.h.runtime.modules["gui.settingsDialogs"][0].SettingsPanel
        self.assertTrue(issubclass(self.panel_class, settings_panel))
        self.assertEqual("Advanced Audio Themes", self.panel_class.title)

    def test_makeSettings_builds_every_tab(self):
        for attribute in (
            "notebook",
            "generalPage",
            "audioEnginePage",
            "reverbPage",
            "audioFormatsPage",
            "rulesPage",
            "miscPage",
            "speechOrderPage",
            "appProfilesPage",
            "quickJumpPage",
            "firstLastPage",
            "sysStatusPage",
        ):
            self.assertTrue(hasattr(self.panel, attribute), "missing tab %s" % attribute)

    def test_the_heavy_tabs_are_lazy(self):
        # Building the rules grid, the quick-search grid and the per-role
        # speech-order grid at open time froze the dialog for seconds.
        self.assertFalse(self.panel._rulesLoaded)
        self.assertFalse(self.panel._quickJumpLoaded)
        self.assertFalse(self.panel._speechOrderLoaded)

    def test_the_general_tab_has_its_controls(self):
        for attribute in (
            "themesList",
            "themeNameLabel",
            "volumeSlider",
            "typingSoundsCheckbox",
            "firstlastFallbackChoice",
            "announceFormatChoice",
        ):
            self.assertTrue(hasattr(self.panel, attribute), "missing control %s" % attribute)

    def test_the_panel_exposes_the_save_and_discard_hooks_nvda_calls(self):
        self.assertTrue(callable(self.panel.onSave))
        self.assertTrue(callable(self.panel.onDiscard))


class TestBrowserNavSettingsDialog(DialogTestCase):
    def test_dialog_builds_its_volume_sliders_and_checkboxes(self):
        module, dialog_class = self.panel("browserNavEngine", "SettingsDialog")
        dialog = dialog_class(None)
        self.assertEqual("BrowserNav Settings", dialog_class.title)
        for attribute in (
            "crackleVolumeSlider",
            "beepVolumeSlider",
            "noNextTextChimeVolumeSlider",
            "skipChimeVolumeSlider",
            "noNextTextMessageCheckbox",
            "tableNavigateToCellCheckBox",
            "useBackgroundColorCheckBox",
            "useBoldItalicCheckBox",
        ):
            self.assertTrue(hasattr(dialog, attribute), "missing control %s" % attribute)

    def test_the_sliders_take_their_initial_value_from_the_config(self):
        module, dialog_class = self.panel("browserNavEngine", "SettingsDialog")
        module.setConfig("crackleVolume", 42)
        dialog = dialog_class(None)
        self.assertEqual(42, dialog.crackleVolumeSlider.GetValue())


class TestQuickJumpSettingsDialog(DialogTestCase):
    def test_dialog_copies_the_site_list_instead_of_editing_it(self):
        module, dialog_class = self.panel("browserNavEngine.quickJump", "SettingsDialog")
        dialog = dialog_class(None)
        self.assertIsNot(module.globalConfig, dialog.config, "the live config must not be edited in place")
        self.assertEqual(len(module.globalConfig.sites), len(dialog.config.sites))

    def test_dialog_builds_its_site_list_and_buttons(self):
        module, dialog_class = self.panel("browserNavEngine.quickJump", "SettingsDialog")
        dialog = dialog_class(None)
        for attribute in (
            "sitesList",
            "addButton",
            "editButton",
            "removeButton",
            "moveUpButton",
            "moveDownButton",
            "importButton",
        ):
            self.assertTrue(hasattr(dialog, attribute), "missing control %s" % attribute)


class TestRulesDialog(DialogTestCase):
    def test_dialog_flattens_the_rules_it_has_to_show(self):
        module, dialog_class = self.panel("phoneticPunctuationGui", "RulesDialog")
        dialog = dialog_class(None)
        expected = [
            rule
            for rules in module.pp.rulesByFrenzy.values()
            for rule in rules
        ]
        self.assertEqual(expected, dialog.allRules)

    def test_dialog_builds_its_rule_list_and_category_choice(self):
        module, dialog_class = self.panel("phoneticPunctuationGui", "RulesDialog")
        dialog = dialog_class(None)
        for attribute in ("frenzyCategory", "ruleSearchEdit", "rulesList", "statsLabel"):
            self.assertTrue(hasattr(dialog, attribute), "missing control %s" % attribute)
        # The dialog opens on the text-rules category, so the visible list is
        # the text rules; the search box starts empty.
        self.assertIsInstance(dialog.frenzyRules, list)
        self.assertEqual("", dialog._searchQuery)
