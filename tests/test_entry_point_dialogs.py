# -*- coding: UTF-8 -*-
"""The four settings dialogs.

Each of these is a class NVDA constructs and shows. A failure inside
``makeSettings`` is not a crash in the log: NVDA reports "error opening
settings", the panel never appears, and every option behind it is unreachable
for a user who cannot see the screen to work around it.

The tests build the real classes against the fake ``SettingsPanel`` base,
which calls ``makeSettings`` the way NVDA does, and check that the widgets the
panel's own code depends on were created.

"Were created" is read from ``vars(window)`` and not from ``hasattr``: every
fake widget answers any attribute with a stand-in, so ``hasattr`` was true for
a name the panel never built, and deleting a control from the panel left these
tests green. Where a control is worth having, a test here also uses it.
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

    def built(self, window, name, kind=None):
        """The control the window built, or a failure naming what is missing.

        ``vars()`` and not ``hasattr``: the fake widgets answer any attribute
        with a stand-in, so ``hasattr`` was true for a name the window never
        built.
        """
        self.assertIn(name, vars(window), "the window never built %r" % name)
        control = vars(window)[name]
        if kind is not None:
            self.assertIsInstance(
                control,
                kind,
                "%r is a %s, not a %s" % (name, type(control).__name__, kind.__name__),
            )
        return control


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
            self.built(self.panel, attribute, rt.FakeWidget)

    def test_the_heavy_tabs_are_lazy(self):
        # Building the rules grid, the quick-search grid and the per-role
        # speech-order grid at open time froze the dialog for seconds.
        # The flag has to exist and be False: a missing attribute on a fake
        # widget reads as False, so a bare assertFalse passed for a flag that
        # was never set at all.
        for name in ("_rulesLoaded", "_quickJumpLoaded", "_speechOrderLoaded"):
            self.assertIs(
                False,
                vars(self.panel).get(name, "missing"),
                "%s is not False when the panel opens" % name,
            )

    def test_the_general_tab_has_its_controls(self):
        # "themesList" and "themeNameLabel" used to be listed here. The panel
        # builds neither of them, and the check passed anyway: a fake widget
        # answers any name with a stand-in. The controls below are the ones the
        # tab really has.
        for attribute in (
            "volumeSlider",
            "typingSoundsCheckbox",
            "firstlastFallbackChoice",
            "announceFormatChoice",
        ):
            self.built(self.panel, attribute, rt.FakeWidget)

    def test_the_basic_volume_slider_drives_the_advanced_one(self):
        # A control that exists is not a control that works: this drives the
        # two sliders through the handler the panel itself uses, so a slider
        # that was never built (a stand-in answers any call) fails here.
        basic = self.built(self.panel, "basicVolumeSlider", rt.FakeWidget)
        advanced = self.built(self.panel, "volumeSlider", rt.FakeWidget)
        basic.SetValue(64)
        self.panel._on_basic_volume_changed("volume", None)
        self.assertEqual(64, advanced.GetValue())

    def test_the_panel_exposes_the_save_and_discard_hooks_nvda_calls(self):
        for name in ("onSave", "onDiscard"):
            handler = getattr(self.panel, name)
            # A stand-in is callable too, so callable() alone proves nothing.
            self.assertNotIsInstance(handler, rt.Stub, "%s is not defined by the panel" % name)
            self.assertTrue(callable(handler))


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
            self.built(dialog, attribute, rt.FakeWidget)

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
        # The list is NVDA's own control (gui.nvdaControls), modelled now, so
        # what the dialog puts in it can be read.
        sites = self.built(dialog, "sitesList", rt.FakeWidget)
        self.assertEqual(
            ["Name", "Domain", "Type"],
            [heading for _index, heading, _width in sites.columns],
            "the site list lost its columns",
        )
        self.assertEqual(
            len(dialog.config.sites),
            sites.ItemCount,
            "the list does not show every site the dialog holds",
        )
        for attribute in (
            "addButton",
            "editButton",
            "removeButton",
            "moveUpButton",
            "moveDownButton",
            "importButton",
        ):
            # Built through guiHelper.ButtonHelper: a real fake button now.
            self.built(dialog, attribute, rt.FakeWidget)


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
        # frenzyCategory is the helper that holds the control; rulesList is
        # NVDA's own list control, modelled now.
        self.built(dialog, "frenzyCategory")
        rules = self.built(dialog, "rulesList", rt.FakeWidget)
        self.assertEqual(
            ["Pattern", "Status", "Type", "Effect"],
            [heading for _index, heading, _width in rules.columns],
            "the rules list lost its columns",
        )
        for attribute in ("ruleSearchEdit", "statsLabel"):
            self.built(dialog, attribute, rt.FakeWidget)
        # The category choice is built through LabeledControlHelper, so it is a
        # real control now: the categories the dialog offers are readable.
        category = self.built(dialog, "frenzyCategory")
        self.assertIsInstance(category.control, rt.FakeWidget)
        self.assertEqual(
            [module.FRENZY_NAMES[frenzy] for frenzy in module.FrenzyType],
            category.control.kwargs["choices"],
        )
        self.assertEqual(0, category.control.GetSelection())
        # The dialog opens on the text-rules category, so the visible list is
        # the text rules; the search box starts empty.
        self.assertIsInstance(dialog.frenzyRules, list)
        self.assertEqual("", dialog._searchQuery)


if __name__ == "__main__":
    unittest.main()
