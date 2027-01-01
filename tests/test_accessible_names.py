# -*- coding: UTF-8 -*-
"""Every control a screen reader lands on has to say what it is.

The audit found two dialogs where the main navigation surface was announced as
"list", "edit" or "combo box" with no name: the Themes Store and the two JSON
fields on the App Profiles tab.  These tests pin the names, the list's own
count, and the staging of the optional-pack quality, so the settings dialog's
Cancel can undo it.
"""

import importlib
import unittest

import nvda_runtime as rt

PACKAGE = "globalPlugins.audiothemes"
ROLES = {1: "Button", 2: "Link", 3: "List item"}
ROLE_NAMES = {1: "button", 2: "link", 3: "listitem"}


def name_of(control):
    return control.kwargs.get("name", "") if hasattr(control, "kwargs") else ""


class StoreDialogCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.module = importlib.import_module(PACKAGE + ".studio.themes_store")
        # The dialog fetches the store from __init__; the fetch must never run
        # here, so the thread object is replaced before the dialog is built.
        self._real_thread = self.module.threading.Thread

        class Thread:
            started = 0

            def __init__(self, *args, **kwargs):
                self.target = kwargs.get("target")

            def start(self):
                Thread.started += 1

        self.thread = Thread
        self.module.threading.Thread = Thread

        class TextCtrl(rt.FakeWidget):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.value = kwargs.get("value", "")

            def GetValue(self):
                return self.value

            def SetValue(self, value):
                self.value = value

            def Clear(self):
                self.value = ""

        class ListBox(rt.FakeWidget):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.items = list(kwargs.get("choices") or [])
                self.selection = -1

            def Append(self, item):
                self.items.append(item)
                return len(self.items) - 1

            def Clear(self):
                self.items = []

            def GetCount(self):
                return len(self.items)

            def Set(self, items):
                self.items = list(items)

            def GetName(self):
                return self.name

            def GetSelection(self):
                return self.selection

            def SetSelection(self, index):
                self.selection = index

        self._real_widgets = (self.module.wx.TextCtrl, self.module.wx.ListBox)
        self.module.wx.TextCtrl = TextCtrl
        self.module.wx.ListBox = ListBox
        self.dialog = self.module.ThemesStoreDialog(None)

    def tearDown(self):
        self.module.threading.Thread = self._real_thread
        self.module.wx.TextCtrl, self.module.wx.ListBox = self._real_widgets
        self.h.__exit__(None, None, None)


class TestStoreDialogNames(StoreDialogCase):
    def test_every_input_control_has_a_name(self):
        for attribute in ("urlEdit", "searchEdit", "themesList", "descText"):
            control = getattr(self.dialog, attribute)
            self.assertTrue(name_of(control).strip(), attribute)

    def test_the_list_name_says_what_it_holds_and_how_many(self):
        self.dialog.filtered_themes = [{"name": "One"}, {"name": "Two"}]
        self.dialog.UpdateThemesList()
        self.assertEqual("Audio themes (2)", self.dialog.themesList.GetName())
        self.dialog.filtered_themes = [{"name": "One"}]
        self.dialog.UpdateThemesList()
        self.assertEqual("Audio themes (1)", self.dialog.themesList.GetName())

    def test_an_empty_list_says_zero(self):
        self.dialog.filtered_themes = []
        self.dialog.UpdateThemesList()
        self.assertEqual("Audio themes (0)", self.dialog.themesList.GetName())

    def test_opening_the_dialog_writes_no_configuration(self):
        self.assertNotIn("store_url", self.h.conf["audiothemes"])
        self.assertEqual(1, self.thread.started)

    def test_a_new_address_is_remembered(self):
        self.dialog.urlEdit.SetValue("https://example.invalid/store.json")
        self.dialog.OnRefresh(None)
        self.assertEqual(
            "https://example.invalid/store.json",
            self.h.conf["audiothemes"]["store_url"],
        )


class TestSettingsPanelNames(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.module = importlib.import_module(PACKAGE + ".settings")
        self.module.theme_roles = dict(ROLES)
        self.module.role_int_to_name = dict(ROLE_NAMES)
        sentence_nav = importlib.import_module(PACKAGE + ".sentenceNavEngine")
        self._set_sn = sentence_nav.setSNConfig
        sentence_nav.setSNConfig = lambda *args, **kwargs: None
        self.panel = self.module.AudioThemesSettingsPanel(None)

    def tearDown(self):
        importlib.import_module(PACKAGE + ".sentenceNavEngine").setSNConfig = self._set_sn
        self.h.__exit__(None, None, None)

    def test_the_audio_format_target_is_named(self):
        self.assertEqual("Target format:", name_of(self.panel.convertTargetChoice))

    def test_the_two_json_fields_carry_their_own_label(self):
        overrides = name_of(self.panel.appSoundOverridesEdit)
        save_apps = name_of(self.panel.saveSoundAppsEdit)
        self.assertIn("JSON", overrides)
        self.assertIn("sound_key", overrides)
        self.assertIn("JSON", save_apps)
        self.assertIn("Ctrl+S", save_apps)
        self.assertNotEqual(overrides, save_apps)

    def test_the_per_role_list_and_its_format_choice_are_named(self):
        self.panel._loadSpeechOrderPage()
        self.assertTrue(name_of(self.panel.roleListCtrl).strip())
        self.assertTrue(name_of(self.panel.roleFormatChoice).strip())
        self.assertNotEqual(
            name_of(self.panel.roleListCtrl), name_of(self.panel.roleFormatChoice)
        )


class TestOptionalQualityIsStaged(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.conf = self.h.conf["audiothemes"]
        self.gui = importlib.import_module(PACKAGE + ".optional_packs_gui")
        self.packs = importlib.import_module(PACKAGE + ".optional_packs")
        self.conf["optional_quality"] = "small"

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def pick_another_quality(self, dialog):
        current = self.packs.QUALITIES.index(dialog._selected_quality())
        dialog.qualityChoice.SetSelection((current + 1) % len(self.packs.QUALITIES))
        dialog.onQualityChanged(None)
        return dialog._selected_quality()

    def test_changing_the_choice_writes_nothing(self):
        dialog = self.gui.OptionalPacksDialog(None, defer_quality_save=True)
        chosen = self.pick_another_quality(dialog)
        self.assertNotEqual("small", chosen)
        self.assertEqual("small", self.conf["optional_quality"])

    def test_a_deferred_dialog_does_not_save_on_close(self):
        dialog = self.gui.OptionalPacksDialog(None, defer_quality_save=True)
        chosen = self.pick_another_quality(dialog)
        dialog.onClose(None)
        self.assertEqual("small", self.conf["optional_quality"])
        self.assertEqual(chosen, dialog.chosen_quality)

    def test_a_standalone_dialog_saves_on_close(self):
        dialog = self.gui.OptionalPacksDialog(None)
        chosen = self.pick_another_quality(dialog)
        dialog.onClose(None)
        self.assertEqual(chosen, self.conf["optional_quality"])

    def test_the_settings_dialog_saves_the_staged_quality(self):
        module = importlib.import_module(PACKAGE + ".settings")
        module.theme_roles = dict(ROLES)
        module.role_int_to_name = dict(ROLE_NAMES)
        sentence_nav = importlib.import_module(PACKAGE + ".sentenceNavEngine")
        sentence_nav.setSNConfig = lambda *args, **kwargs: None
        panel = module.AudioThemesSettingsPanel(None)
        panel._pending_optional_quality = "lossless"
        panel.onSave()
        self.assertEqual("lossless", self.conf["optional_quality"])


if __name__ == "__main__":
    unittest.main()
