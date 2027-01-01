# -*- coding: UTF-8 -*-
"""The settings-dialog defects, one test each.

Every case here failed before the fix it names: the per-category emoji volume
that silenced a whole category, the two nested dialogs that wrote the
configuration past the settings dialog's Cancel button, the unlabelled
clipboard checkboxes, the quality preset that wrote keys nothing reads, the
battery thresholds that could be set in the wrong order, and the empty
first/last role selection that came back as four roles.
"""

import importlib
import json
import unittest

import nvda_runtime as rt

PACKAGE = "globalPlugins.audiothemes"

# The harness has no real controlTypes, so the role tables the panel builds its
# choices from have to be small and honest.
ROLES = {1: "Button", 2: "Link", 3: "List item"}
ROLE_NAMES = {1: "button", 2: "link", 3: "listitem"}

HEAVY_UNSPOKEN = ("SmartVolume", "SmoothEnvelope", "NoiseGate", "BassBoost",
                  "TrimSilence", "Reverb")


def settings_module():
    module = importlib.import_module(PACKAGE + ".settings")
    module.theme_roles = dict(ROLES)
    module.role_int_to_name = dict(ROLE_NAMES)
    return module


class PanelCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.conf = self.h.conf["audiothemes"]
        self.unspoken = self.h.conf["unspoken"]
        self.module = settings_module()
        # The panel's SentenceNav block writes through setSNConfig, which cannot
        # round-trip the stand-in text controls; it is not what these tests are
        # about.
        sentence_nav = importlib.import_module(PACKAGE + ".sentenceNavEngine")
        self._set_sn_config = sentence_nav.setSNConfig
        sentence_nav.setSNConfig = lambda *args, **kwargs: None

    def tearDown(self):
        importlib.import_module(PACKAGE + ".sentenceNavEngine").setSNConfig = self._set_sn_config
        self.h.__exit__(None, None, None)

    def panel(self):
        return self.module.AudioThemesSettingsPanel(None)

    def messages(self):
        return [m for m in self.h.runtime.messages if isinstance(m, str)]


class TestEmojiPerCategoryVolume(PanelCase):
    """A stored volume silenced the category instead of changing its level."""

    def sound_command(self, stored):
        emoji_handler = importlib.import_module(PACKAGE + ".emoji_handler")
        phonetic = importlib.import_module(PACKAGE + ".phoneticPunctuation")
        handler_module = importlib.import_module(PACKAGE + ".handler")
        utils = importlib.import_module(PACKAGE + ".utils")
        self.conf["emoji_volume"] = 20
        self.conf["emoji_volume_per_category"] = json.dumps(stored)
        emoji_handler.refreshCachedConfig()
        played = []

        class Theme:
            _lock = __import__("threading").Lock()

        Theme.sounds = {
            emoji_handler.get_special_prop_for_category(0): {"path": "a.wav"},
            handler_module.SpecialProps.emoji: {"path": "a.wav"},
        }

        class Handler:
            enabled = True
            active_theme = Theme()

            def play(self, *args, **kwargs):
                played.append((args, kwargs))

        utils._handler_ref = Handler()
        phonetic.EmojiSoundCommand(category=0).run()
        return played

    def test_a_volume_saved_as_text_no_longer_silences_the_category(self):
        """Older builds stored "40"; dividing it by 100 raised and the sound was dropped."""
        played = self.sound_command({"smileys": "40"})
        self.assertEqual(1, len(played))
        self.assertEqual(0.4, played[0][0][0]["volume_override"])

    def test_a_zero_volume_mutes_the_category(self):
        played = self.sound_command({"smileys": 0})
        self.assertEqual(1, len(played))
        self.assertEqual(0.0, played[0][0][0]["volume_override"])

    def test_a_category_without_a_volume_follows_the_global_one(self):
        played = self.sound_command({})
        self.assertEqual(1, len(played))
        self.assertEqual(0.2, played[0][0][0]["volume_override"])


class TestEmojiPerCategoryDialog(PanelCase):
    """The dialog dropped 0 and could not give a category back to the global volume."""

    def setUp(self):
        super().setUp()
        self.emoji_handler = importlib.import_module(PACKAGE + ".emoji_handler")
        self.categories = self.emoji_handler.CATEGORY_NAMES
        self.ids = sorted(self.categories)
        self.smiley = self.categories[self.ids[0]]
        self.people = self.categories[self.ids[1]]

    def open_dialog(self, shown, edited):
        """Build the real dialog with fakes, then press OK.

        ``shown`` is {category name: stored volume}, the state the panel opens
        with, and ``edited`` is {category name: value} for the rows the user
        changes.  Nothing is saved until the panel's onSave.
        """
        wx = self.module.wx
        panel = self.panel()
        self.conf["emoji_volume"] = 20
        self.conf["emoji_volume_per_category"] = json.dumps(
            {name: str(value) for name, value in shown.items()}
        )
        panel._emojiCatVolTouched = set()

        class Control:
            def __init__(self, *args, **kwargs):
                self.value = kwargs.get("initial", args[4] if len(args) > 4 else "")
                self.selection = 0
                self.bound = []

            def GetValue(self):
                return self.value

            def SetValue(self, value):
                self.value = value

            def GetSelection(self):
                return self.selection

            def SetSelection(self, index):
                self.selection = index

            def Bind(self, event, handler):
                self.bound.append((event, handler))

            def Add(self, *args, **kwargs):
                return None

        class Dialog:
            def __init__(self, *args, **kwargs):
                pass

            def ShowModal(dialog):
                for name, control in panel._emojiCatVolCtrls.items():
                    if self.categories[name] in edited:
                        control.value = edited[self.categories[name]]
                        for _event, handler in control.bound:
                            handler(None)
                return wx.ID_OK

            def SetSizer(dialog, sizer):
                return None

            def Fit(dialog):
                return None

            def SetMinSize(dialog, size):
                return None

            def CenterOnParent(dialog):
                return None

            def CreateButtonSizer(dialog, flags):
                return Control()

            def Destroy(dialog):
                return None

        original = (wx.Dialog, wx.TextCtrl, wx.Choice, wx.SpinCtrl)
        wx.Dialog = Dialog
        wx.TextCtrl = Control
        wx.Choice = Control
        wx.SpinCtrl = Control
        try:
            panel.onEmojiPerCategory(None)
        finally:
            wx.Dialog, wx.TextCtrl, wx.Choice, wx.SpinCtrl = original
        return panel

    def stored(self):
        return json.loads(self.conf["emoji_volume_per_category"])

    def save(self, panel):
        panel.onSave()
        return json.loads(self.conf["emoji_volume_per_category"])

    def test_a_changed_row_keeps_zero_as_a_real_volume(self):
        panel = self.open_dialog({self.smiley: 20}, {self.smiley: 0})
        self.assertEqual({self.smiley: 0}, self.save(panel))

    def test_a_changed_row_keeps_its_number(self):
        panel = self.open_dialog({self.people: 55}, {self.people: 35})
        self.assertEqual({self.people: 35}, self.save(panel))

    def test_a_row_set_to_the_global_volume_follows_it_again(self):
        panel = self.open_dialog(
            {self.smiley: 40, self.people: 20}, {self.smiley: 20, self.people: 20}
        )
        self.assertEqual({}, self.save(panel))

    def test_an_untouched_row_keeps_what_it_had(self):
        panel = self.open_dialog({self.smiley: 0, self.people: 55}, {})
        self.assertEqual({self.smiley: 0, self.people: 55}, self.save(panel))

    def test_the_values_are_only_staged_until_the_panel_is_saved(self):
        panel = self.open_dialog({self.smiley: 20}, {self.smiley: 0})
        self.assertEqual({"smileys": "20"}, self.stored())
        panel.onDiscard()
        self.assertEqual({"smileys": "20"}, self.stored())
        self.assertEqual({self.smiley: 0}, self.save(panel))


class TestClipboardDialogs(PanelCase):
    """Both nested dialogs wrote the configuration straight past Cancel."""

    def open_per_action(self, uncheck):
        wx = self.module.wx
        panel = self.panel()
        original = wx.Dialog
        holder = {}

        class Dialog:
            def __init__(dialog, *args, **kwargs):
                pass

            def ShowModal(dialog):
                for key, boxes in panel._clipboard_action_cbs.items():
                    if key == uncheck:
                        boxes[0].SetValue(False)
                return wx.ID_OK

            def SetSizer(dialog, sizer):
                return None

            def Fit(dialog):
                return None

            def CreateButtonSizer(dialog, flags):
                return None

            def Destroy(dialog):
                return None

        wx.Dialog = Dialog
        try:
            panel._on_clipboard_per_action(None)
        finally:
            wx.Dialog = original
        holder["panel"] = panel
        return panel

    def test_every_box_names_its_action_and_its_column(self):
        panel = self.open_per_action(None)
        for key, boxes in panel._clipboard_action_cbs.items():
            for box, column in zip(boxes, ("Enabled", "Play Sound", "Speak Message")):
                name = box.kwargs.get("name", "")
                self.assertTrue(name.endswith(": " + column), (key, name))
                self.assertGreater(len(name), len(column) + 2, (key, name))

    def test_a_change_survives_ok_and_not_cancel(self):
        panel = self.open_per_action("clipboard_copy")
        self.assertNotIn("clipboard_copy", self.conf)
        panel.onDiscard()
        self.assertNotIn("clipboard_copy", self.conf)
        panel.onSave()
        self.assertIs(False, self.conf["clipboard_copy"])
        self.assertIs(True, self.conf["clipboard_copy_sound"])

    def test_the_custom_text_dialog_is_staged_too(self):
        wx = self.module.wx
        panel = self.panel()
        original = wx.Dialog

        class Dialog:
            def __init__(dialog, *args, **kwargs):
                pass

            def ShowModal(dialog):
                for _action, ctrl in panel._clipboard_text_ctrls.items():
                    ctrl.SetValue("spoken")
                return wx.ID_OK

            def SetSizer(dialog, sizer):
                return None

            def Fit(dialog):
                return None

            def SetMinSize(dialog, size):
                return None

            def CreateButtonSizer(dialog, flags):
                return None

            def Destroy(dialog):
                return None

        wx.Dialog = Dialog
        try:
            panel._on_clipboard_custom_text(None)
        finally:
            wx.Dialog = original
        self.assertNotIn("clipboard_custom_texts", self.conf)
        panel.onSave()
        self.assertIn("spoken", json.loads(self.conf["clipboard_custom_texts"]).values())


class TestQualityLevel(PanelCase):
    """The preset wrote keys the panel overwrote a few lines later."""

    def apply(self, index):
        panel = self.panel()
        panel.qualityLevelChoice.SetSelection(index)
        panel.onSave()
        return panel

    def test_full_turns_every_heavy_switch_on(self):
        for key in HEAVY_UNSPOKEN:
            self.unspoken[key] = False
        self.conf["audio3d"] = False
        self.apply(2)
        self.assertIs(True, self.conf["audio3d"])
        for key in HEAVY_UNSPOKEN:
            self.assertIs(True, self.unspoken[key], key)

    def test_light_turns_every_heavy_switch_off(self):
        for key in HEAVY_UNSPOKEN:
            self.unspoken[key] = True
        self.conf["audio3d"] = True
        self.conf["quality_level"] = "full"
        self.apply(0)
        self.assertIs(False, self.conf["audio3d"])
        for key in HEAVY_UNSPOKEN:
            self.assertIs(False, self.unspoken[key], key)

    def test_the_change_is_spoken(self):
        panel = self.panel()
        panel.qualityLevelChoice.SetSelection(2)
        panel.qualityLevelChoice.selection_text = "Full"
        panel.onSave()
        spoken = [m for m in self.messages() if "Full" in m]
        self.assertEqual(1, len(spoken), self.messages())
        self.assertTrue(spoken[0].startswith("Audio quality:"), spoken)

    def test_picking_the_same_level_again_says_nothing(self):
        self.apply(2)
        before = len(self.messages())
        self.apply(2)
        self.assertEqual(before, len(self.messages()))


class TestBatteryThresholds(PanelCase):
    def test_critical_is_kept_below_low(self):
        panel = self.panel()
        panel.sysBatteryLowSpin.SetValue(20)
        panel.sysBatteryCriticalSpin.SetValue(30)
        panel.onSave()
        self.assertEqual(20, self.conf["sys_battery_low_threshold"])
        self.assertEqual(19, self.conf["sys_battery_critical_threshold"])
        self.assertEqual(19, panel.sysBatteryCriticalSpin.GetValue())
        self.assertTrue([m for m in self.messages() if "19" in m], self.messages())

    def test_a_valid_pair_is_left_alone(self):
        panel = self.panel()
        panel.sysBatteryLowSpin.SetValue(20)
        panel.sysBatteryCriticalSpin.SetValue(10)
        before = len(self.messages())
        panel.onSave()
        self.assertEqual((20, 10), (
            self.conf["sys_battery_low_threshold"],
            self.conf["sys_battery_critical_threshold"],
        ))
        self.assertEqual(before, len(self.messages()))


class TestInvalidJson(PanelCase):
    """An invalid JSON field kept the old value and said nothing about it."""

    def test_the_user_hears_which_field_was_refused(self):
        self.conf["app_sound_overrides"] = "{}"
        panel = self.panel()
        panel.appSoundOverridesEdit.SetValue("{not valid json")
        panel.onSave()
        self.assertEqual("{}", self.conf["app_sound_overrides"])
        spoken = [m for m in self.messages() if "Error" in m]
        self.assertEqual(1, len(spoken), self.messages())
        self.assertIn("Per-app sound overrides", spoken[0])

    def test_valid_json_is_saved_without_a_message(self):
        panel = self.panel()
        panel.appSoundOverridesEdit.SetValue('{"app.exe": {"button": "link"}}')
        before = len(self.messages())
        panel.onSave()
        self.assertIn("button", self.conf["app_sound_overrides"])
        self.assertEqual(before, len(self.messages()))


class TestFirstLastRoles(PanelCase):
    def test_an_empty_selection_stays_empty(self):
        panel = self.panel()
        panel.flScopeAll.SetValue(False)
        panel.flScopeSelected.SetValue(True)
        panel._fl_enabled_roles_list = []
        panel.onSave()
        self.assertEqual([], json.loads(self.conf["fl_enabled_roles"]))

    def test_a_panel_that_never_loaded_the_list_uses_the_defaults(self):
        panel = self.panel()
        panel.flScopeAll.SetValue(False)
        panel.flScopeSelected.SetValue(True)
        panel._fl_enabled_roles_list = None
        panel.onSave()
        self.assertEqual(
            ["listitem", "treeviewitem", "menuitem", "tab"],
            json.loads(self.conf["fl_enabled_roles"]),
        )


class TestDeadKeysAreGone(unittest.TestCase):
    """Keys nothing read were written to nvda.ini by every settings save."""

    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.handler = importlib.import_module(PACKAGE + ".handler")

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_the_spec_no_longer_declares_them(self):
        for key in ("emoji_repeat",) + tuple(
            "emoji_sound_cat_" + name for name in (
                "smileys", "people", "animals", "food", "travel",
                "activities", "objects", "symbols", "flags",
            )
        ):
            self.assertNotIn(key, self.handler.audiothemes_config_defaults)


if __name__ == "__main__":
    unittest.main()
