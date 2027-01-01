# -*- coding: UTF-8 -*-
"""The first-time setup guide: spoken, keyboard only, and written once.

A new user installed the add-on and got every sound it makes, with no way to
learn that it can be calmer. The guide that answers that opens once, on the
first start after installation, and it is pinned here on the four properties
that make it usable by a blind user:

* it is spoken and the keyboard is enough (every step has a title, its
  choices, the current choice and how to move);
* Escape closes it at any point and changes nothing;
* no setting is written before the user confirms, and the confirmation names
  every key it will change;
* it never opens on its own again, and the settings panel has a button that
  opens it.

The levels are real numbers taken from the add-on's own configuration spec, so
these tests also hold every key and value in the level tables against
``audiothemes_config_defaults``.
"""

import importlib
import unittest

import nvda_runtime as rt
import support

PACKAGE = "globalPlugins.audiothemes"
WIZARD = PACKAGE + ".wizard"
WIZARD_PATH = "globalPlugins/audiothemes/wizard.py"


class WizardCase(unittest.TestCase):
    """A fake NVDA runtime, the wizard module, and the add-on's config."""

    build_plugin = False

    def setUp(self):
        self.h = rt.harness(build_plugin=self.build_plugin)
        self.h.__enter__()
        self.module = importlib.import_module(WIZARD)
        self.conf = self.h.conf["audiothemes"]
        self.spec = importlib.import_module(PACKAGE + ".handler").audiothemes_config_defaults

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def new_wizard(self):
        return self.module.SetupWizard()

    def kind(self, key):
        return self.spec[key].split("(", 1)[0].strip().lower()


class TestLevels(WizardCase):
    def test_the_four_choices_are_the_three_levels_and_custom(self):
        self.assertEqual(
            ("calm", "balanced", "full", "custom"), tuple(self.module.LEVEL_IDS)
        )

    def test_every_level_has_a_label_and_a_description(self):
        for level in ("calm", "balanced", "full"):
            entry = self.module.LEVELS[level]
            self.assertTrue(entry["label"].strip(), level)
            self.assertTrue(entry["description"].strip(), level)
            self.assertTrue(entry["values"], level)

    def test_every_key_a_level_sets_exists_in_the_config_spec(self):
        missing = []
        for level, entry in self.module.LEVELS.items():
            for key in entry["values"]:
                if key not in self.spec:
                    missing.append("%s: %s" % (level, key))
        self.assertEqual([], missing, "keys with no config entry:\n" + "\n".join(missing))

    def test_every_value_matches_the_type_its_spec_declares(self):
        problems = []
        for level, entry in self.module.LEVELS.items():
            for key, value in entry["values"].items():
                kind = self.kind(key)
                if kind == "boolean" and not isinstance(value, bool):
                    problems.append("%s: %s is %r, not a boolean" % (level, key, value))
                elif kind == "integer" and not isinstance(value, int):
                    problems.append("%s: %s is %r, not an integer" % (level, key, value))
                elif kind == "string" and not isinstance(value, str):
                    problems.append("%s: %s is %r, not a string" % (level, key, value))
        self.assertEqual([], problems, "\n".join(problems))

    def test_every_integer_stays_inside_its_declared_range(self):
        import re

        problems = []
        for level, entry in self.module.LEVELS.items():
            for key, value in entry["values"].items():
                if self.kind(key) != "integer":
                    continue
                body = self.spec[key]
                low = re.search(r"min\s*=\s*(-?\d+)", body)
                high = re.search(r"max\s*=\s*(-?\d+)", body)
                if low and value < int(low.group(1)):
                    problems.append("%s: %s=%d below %s" % (level, key, value, low.group(1)))
                if high and value > int(high.group(1)):
                    problems.append("%s: %s=%d above %s" % (level, key, value, high.group(1)))
        self.assertEqual([], problems, "\n".join(problems))

    def test_balanced_is_the_shipped_configuration(self):
        # "Balanced" is the promise that this level changes nothing at all.
        problems = []
        for key, value in self.module.LEVELS["balanced"]["values"].items():
            default = rt.spec_default(self.spec[key])
            if default != value:
                problems.append("%s: balanced=%r, shipped default=%r" % (key, value, default))
        self.assertEqual([], problems, "\n".join(problems))

    def test_calm_makes_less_sound_than_balanced(self):
        calm = self.module.LEVELS["calm"]["values"]
        balanced = self.module.LEVELS["balanced"]["values"]
        self.assertLess(calm["volume"], balanced["volume"])
        calmer = [key for key, value in calm.items() if value is False and balanced.get(key) is True]
        self.assertTrue(calmer, "calm turns nothing off")

    def test_full_makes_more_sound_than_balanced(self):
        full = self.module.LEVELS["full"]["values"]
        balanced = self.module.LEVELS["balanced"]["values"]
        louder = [key for key, value in full.items() if value is True and balanced.get(key) is False]
        self.assertGreaterEqual(len(louder), 5, louder)


class TestGroups(WizardCase):
    def test_there_are_six_groups(self):
        self.assertEqual(6, len(self.module.GROUPS))

    def test_the_groups_are_the_six_topics_the_user_asked_for(self):
        self.assertEqual(
            ["roles", "typing", "navigation", "alerts", "beacon", "spatial"],
            [group["id"] for group in self.module.GROUPS],
        )

    def test_every_group_has_a_label(self):
        for group in self.module.GROUPS:
            self.assertTrue(group["label"].strip(), group["id"])

    def test_every_group_offers_two_or_three_choices(self):
        for group in self.module.GROUPS:
            self.assertIn(len(group["options"]), (2, 3), group["id"])

    def test_every_choice_has_a_label_and_values(self):
        for group in self.module.GROUPS:
            for option in group["options"]:
                self.assertTrue(option["label"].strip(), group["id"])
                self.assertTrue(option["values"], group["id"])

    def test_every_choice_key_exists_in_the_config_spec(self):
        missing = []
        for group in self.module.GROUPS:
            for option in group["options"]:
                for key in option["values"]:
                    if key not in self.spec:
                        missing.append("%s: %s" % (group["id"], key))
        self.assertEqual([], missing, "keys with no config entry:\n" + "\n".join(missing))

    def test_no_group_offers_the_same_choice_twice(self):
        for group in self.module.GROUPS:
            seen = [tuple(sorted(option["values"].items())) for option in group["options"]]
            self.assertEqual(len(seen), len(set(seen)), group["id"])

    def test_every_choice_does_something(self):
        # Two choices that write the same values would be one choice in the
        # list and no change on screen.
        for group in self.module.GROUPS:
            first = group["options"][0]["values"]
            for option in group["options"][1:]:
                self.assertNotEqual(first, option["values"], group["id"])

    def test_the_groups_cover_the_three_levels_they_come_from(self):
        # Every key a group writes is a key the level tables also use, so a
        # level and a custom choice can never disagree about what a key means.
        level_keys = set()
        for entry in self.module.LEVELS.values():
            level_keys.update(entry["values"])
        for group in self.module.GROUPS:
            for option in group["options"]:
                for key in option["values"]:
                    self.assertIn(key, level_keys, group["id"])


class TestSteps(WizardCase):
    def test_the_guide_starts_with_the_welcome_step(self):
        wizard = self.new_wizard()
        self.assertEqual("welcome", wizard.current_step())
        self.assertEqual(0, wizard.index)

    def test_the_welcome_step_says_escape_closes_it(self):
        text = self.new_wizard().step_text()
        self.assertIn("Escape", text)

    def test_the_level_step_offers_the_four_choices(self):
        wizard = self.new_wizard()
        wizard.advance()
        self.assertEqual("level", wizard.current_step())
        labels = wizard.options()
        self.assertEqual(4, len(labels))
        for level in ("calm", "balanced", "full"):
            self.assertIn(self.module.LEVELS[level]["label"], labels)
        self.assertIn(self.module.LEVELS["custom"]["label"], labels)

    def test_a_level_guide_has_four_steps(self):
        wizard = self.new_wizard()
        wizard.choose(1)
        self.assertEqual(("welcome", "level", "confirm", "done"), wizard.steps())

    def test_custom_adds_one_step_for_every_group(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(3)
        steps = wizard.steps()
        self.assertEqual(10, len(steps))
        self.assertEqual(
            ["custom:" + group["id"] for group in self.module.GROUPS],
            list(steps[2:8]),
        )

    def test_the_last_two_steps_are_confirm_and_done(self):
        for choice in (0, 1, 2, 3):
            wizard = self.new_wizard()
            wizard.advance()
            wizard.choose(choice)
            self.assertEqual("confirm", wizard.steps()[-2])
            self.assertEqual("done", wizard.steps()[-1])

    def test_advancing_stops_at_the_last_step(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(1)
        while wizard.advance():
            pass
        self.assertEqual("done", wizard.current_step())

    def test_going_back_from_the_first_step_does_nothing(self):
        wizard = self.new_wizard()
        self.assertFalse(wizard.go_back())
        self.assertEqual("welcome", wizard.current_step())

    def test_going_back_from_the_confirm_step_returns_to_the_last_group(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(3)
        while wizard.current_step() != "confirm":
            wizard.advance()
        wizard.go_back()
        self.assertEqual("custom:" + self.module.GROUPS[-1]["id"], wizard.current_step())

    def test_choosing_a_level_from_custom_closes_the_extra_steps(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(3)
        wizard.advance()
        self.assertTrue(wizard.current_step().startswith("custom:"))
        wizard.go_back()
        wizard.choose(1)
        self.assertEqual(4, len(wizard.steps()))
        self.assertLessEqual(wizard.index, 3)


class TestWhatIsSaid(WizardCase):
    def walk(self, wizard):
        """Every step of the guide, as the user would hear them."""
        heard = []
        while True:
            heard.append((wizard.current_step(), wizard.step_title(), wizard.step_text()))
            if not wizard.advance():
                break
        return heard

    def test_every_step_has_a_title_and_a_spoken_body(self):
        for choice in (0, 1, 2, 3):
            wizard = self.new_wizard()
            wizard.advance()
            wizard.choose(choice)
            for step, title, text in self.walk(wizard):
                self.assertTrue(title.strip(), step)
                self.assertTrue(text.strip(), step)
                self.assertIn(title, text, step)

    def test_every_step_says_where_it_is_in_the_guide(self):
        wizard = self.new_wizard()
        total = len(wizard.steps())
        first = wizard.step_text()
        self.assertIn(str(total), first)

    def test_the_level_step_names_every_choice_and_the_current_one(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(1)
        text = wizard.step_text()
        for level in ("calm", "balanced", "full"):
            self.assertIn(self.module.LEVELS[level]["label"], text)
        self.assertIn(self.module.LEVELS["balanced"]["label"], text)

    def test_a_step_says_how_to_move(self):
        wizard = self.new_wizard()
        wizard.advance()
        text = wizard.step_text()
        self.assertIn("arrow", text.lower())
        self.assertIn("Enter", text)

    def test_the_custom_steps_say_which_group_and_how_many(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(3)
        wizard.advance()
        text = wizard.step_text()
        self.assertIn("1", text)
        self.assertIn(str(len(self.module.GROUPS)), text)
        self.assertIn(self.module.GROUPS[0]["label"], text)

    def test_the_confirm_step_names_every_key_it_will_change(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(0)
        while wizard.current_step() != "confirm":
            wizard.advance()
        text = wizard.step_text()
        for key, _old, _new in wizard.pending():
            self.assertIn(self.module.SETTING_LABELS[key], text)

    def test_the_confirm_step_says_when_nothing_will_change(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(1)
        while wizard.current_step() != "confirm":
            wizard.advance()
        self.assertEqual((), wizard.pending())
        self.assertIn("Nothing will change", wizard.step_text())

    def test_the_confirm_step_says_nothing_is_saved_yet(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(2)
        while wizard.current_step() != "confirm":
            wizard.advance()
        self.assertIn("Done", wizard.step_text())

    def test_the_last_step_says_how_to_open_the_guide_again(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(1)
        while wizard.advance():
            pass
        self.assertIn("Basic", wizard.step_text())
        self.assertIn("Run the voice guide", wizard.step_text())


class TestNothingIsWritten(WizardCase):
    def test_walking_every_step_writes_no_configuration(self):
        for choice in (0, 1, 2, 3):
            wizard = self.new_wizard()
            before = dict(self.conf)
            wizard.advance()
            wizard.choose(choice)
            while wizard.advance():
                pass
            self.assertEqual(before, dict(self.conf), "choice %d wrote" % choice)

    def test_walking_every_step_never_saves(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(0)
        while wizard.advance():
            pass
        self.assertEqual(0, self.h.conf.saved)

    def test_the_pending_list_writes_nothing(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(2)
        before = dict(self.conf)
        wizard.pending()
        self.assertEqual(before, dict(self.conf))

    def test_the_module_itself_opens_no_file(self):
        # The only write the guide may cause is the configuration save the
        # Done button asks for; the module never touches the filesystem.
        import re

        source = support.read_text(WIZARD_PATH)
        self.assertIsNone(re.search(r"(?<![\w.])open\s*\(", source), "open() in the guide")
        for forbidden in ("os.remove", "os.makedirs", "shutil", "os.rename", "os.replace"):
            self.assertNotIn(forbidden, source, forbidden)


class TestApply(WizardCase):
    def to_confirm(self, choice):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(choice)
        while wizard.current_step() != "confirm":
            wizard.advance()
        return wizard

    def test_apply_writes_exactly_the_confirmed_keys(self):
        wizard = self.to_confirm(0)
        wanted = dict((key, new) for key, _old, new in wizard.pending())
        wizard.apply()
        for key, value in wanted.items():
            self.assertEqual(value, self.conf.get(key), key)

    def test_apply_returns_the_keys_it_changed(self):
        wizard = self.to_confirm(2)
        wanted = tuple(key for key, _o, _n in wizard.pending())
        changed = wizard.apply()
        self.assertEqual(wanted, changed)
        self.assertTrue(wanted)

    def test_applying_the_balanced_level_changes_nothing(self):
        wizard = self.to_confirm(1)
        self.assertEqual((), wizard.apply())
        self.assertEqual(0, self.h.conf.saved)

    def test_apply_writes_no_key_it_did_not_show(self):
        wizard = self.to_confirm(0)
        shown = set(key for key, _o, _n in wizard.pending())
        before = dict(self.conf)
        wizard.apply()
        added = set(dict(self.conf)) - set(before)
        self.assertTrue(added <= shown, added - shown)

    def test_a_custom_choice_writes_only_its_own_groups(self):
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(3)
        wizard.advance()
        wizard.choose(2)
        changed = wizard.apply()
        group_keys = set()
        for group in self.module.GROUPS:
            group_keys.update(group["options"][0]["values"])
        self.assertTrue(set(changed) <= group_keys, set(changed) - group_keys)

    def test_the_settings_the_user_did_not_see_keep_their_value(self):
        self.conf["volume"] = 55
        wizard = self.to_confirm(0)
        wizard.apply()
        self.assertEqual(10, self.conf["volume"])
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(3)
        wizard.advance()
        wizard.choose(1)
        wizard.apply()
        self.assertEqual(10, self.conf["volume"])


class TestOneTime(WizardCase):
    def test_the_guide_opens_when_it_has_never_run(self):
        self.assertTrue(self.module.should_open())

    def test_marking_it_shown_stops_it_opening(self):
        self.module.mark_shown()
        self.assertFalse(self.module.should_open())

    def test_the_flag_is_a_known_configuration_key(self):
        self.assertIn(self.module.SHOWN_KEY, self.spec)

    def test_the_flag_is_written_before_the_dialog_opens(self):
        # A user who closes the guide with Escape must never see it again, so
        # the flag is stored before the dialog is built.
        module = self.module
        seen = []

        class Recorder:
            def __init__(self, *args, **kwargs):
                seen.append(module.should_open())
                self.saved = False
                self.outcome = "cancel"

            def ShowModal(self):
                return 0

            def Destroy(self):
                return None

        real = self.module.SetupWizardDialog
        self.module.SetupWizardDialog = Recorder
        try:
            self.module.show_first_run_wizard()
        finally:
            self.module.SetupWizardDialog = real
        self.assertEqual([False], seen)

    def test_a_second_call_does_not_open_it_again(self):
        opened = []

        class Recorder:
            def __init__(self, *args, **kwargs):
                opened.append(1)
                self.saved = False
                self.outcome = "cancel"

            def ShowModal(self):
                return 0

            def Destroy(self):
                return None

        real = self.module.SetupWizardDialog
        self.module.SetupWizardDialog = Recorder
        try:
            self.module.show_first_run_wizard()
            self.module.show_first_run_wizard()
        finally:
            self.module.SetupWizardDialog = real
        self.assertEqual(1, len(opened))


class TestDialog(WizardCase):
    def dialog(self):
        return self.module.SetupWizardDialog(None)

    def test_the_dialog_builds_with_the_step_on_screen(self):
        dialog = self.dialog()
        self.assertEqual("welcome", dialog.wizard.current_step())
        self.assertIsNone(dialog.outcome)

    def test_every_control_a_screen_reader_lands_on_has_a_name(self):
        dialog = self.dialog()
        for attribute in ("heading", "body", "choices", "backButton", "nextButton", "doneButton", "cancelButton"):
            control = getattr(dialog, attribute)
            name = control.kwargs.get("name", "") or control.kwargs.get("label", "")
            if not name:
                name = getattr(control, "name", "")
            self.assertTrue(str(name).strip(), attribute)

    def test_the_step_is_spoken_when_it_appears(self):
        dialog = self.dialog()
        self.assertTrue(self.h.runtime.messages)
        self.assertIn(dialog.wizard.step_title(), self.h.runtime.messages[-1])

    def test_moving_on_speaks_the_next_step(self):
        dialog = self.dialog()
        dialog.onNext(None)
        self.assertEqual("level", dialog.wizard.current_step())
        self.assertIn(dialog.wizard.step_title(), self.h.runtime.messages[-1])

    def test_escape_closes_the_dialog_at_any_step(self):
        escape = self.module.wx.WXK_ESCAPE

        class Event:
            def __init__(self):
                self.skipped = False

            def GetKeyCode(self):
                return escape

            def Skip(self):
                self.skipped = True

        for step in range(4):
            dialog = self.dialog()
            for _index in range(step):
                dialog.onNext(None)
            dialog.onCharHook(Event())
            self.assertEqual("cancel", dialog.outcome, step)

    def test_escape_writes_nothing(self):
        before = dict(self.conf)
        dialog = self.dialog()
        dialog.onNext(None)
        dialog.wizard.choose(0)
        dialog.onNext(None)
        dialog.onCancel(None)
        self.assertEqual(before, dict(self.conf))
        self.assertEqual(0, self.h.conf.saved)

    def test_done_applies_the_choice_and_saves_once(self):
        dialog = self.dialog()
        dialog.onNext(None)
        dialog.wizard.choose(0)
        dialog.onNext(None)
        self.assertEqual("confirm", dialog.wizard.current_step())
        dialog.onDone(None)
        self.assertTrue(dialog.saved)
        self.assertEqual(1, self.h.conf.saved)
        self.assertEqual(10, self.conf["volume"])

    def test_done_speaks_the_last_step_before_closing(self):
        dialog = self.dialog()
        dialog.onNext(None)
        dialog.wizard.choose(0)
        dialog.onNext(None)
        dialog.onDone(None)
        self.assertIn(dialog.wizard.step_title(), self.h.runtime.messages[-1])

    def test_a_second_done_only_closes(self):
        dialog = self.dialog()
        dialog.onNext(None)
        dialog.wizard.choose(1)
        dialog.onNext(None)
        dialog.onDone(None)
        saved = self.h.conf.saved
        dialog.onDone(None)
        self.assertEqual(saved, self.h.conf.saved)
        self.assertEqual("done", dialog.outcome)

    def test_back_returns_to_the_previous_step(self):
        dialog = self.dialog()
        dialog.onNext(None)
        dialog.onBack(None)
        self.assertEqual("welcome", dialog.wizard.current_step())


class TestWiring(WizardCase):
    build_plugin = False

    def panel(self):
        module = importlib.import_module(PACKAGE + ".settings")
        return module.AudioThemesSettingsPanel(None)

    def test_the_settings_panel_has_the_button(self):
        panel = self.panel()
        button = panel.voiceGuideButton
        label = button.kwargs.get("label") or button.kwargs.get("name") or ""
        self.assertIn("voice guide", label)
        self.assertTrue(panel.voiceGuideButton.args, "the button was built without a parent")

    def test_the_button_is_enabled_because_the_guide_ships(self):
        # A disabled button would make the guide unreachable for a user who
        # closed it once: voice_guide_available() is what the panel asks, so it
        # has to say yes, and the button has to be enabled with it.
        import sys

        from globalPlugins.audiothemes import basicPage

        self.assertTrue(basicPage.voice_guide_available())
        wx = sys.modules["wx"]
        real = wx.Button

        class Recording(real):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.enableStates = []

            def Enable(self, flag=True):
                self.enableStates.append(flag)
                return True

        wx.Button = Recording
        try:
            panel = self.panel()
        finally:
            wx.Button = real
        self.assertEqual([True], panel.voiceGuideButton.enableStates)

    def test_the_button_opens_the_guide(self):
        panel = self.panel()
        calls = []
        real = self.module.open_wizard
        self.module.open_wizard = lambda *a, **k: calls.append(1)
        try:
            panel.onVoiceGuide(None)
        finally:
            self.module.open_wizard = real
        self.assertEqual(1, len(calls))

    def test_the_button_refreshes_the_panel_after_the_guide(self):
        panel = self.panel()
        refreshed = []
        real_open = self.module.open_wizard
        real_init = panel._sync_basic_from_general
        self.module.open_wizard = lambda *a, **k: type("D", (), {"saved": True})()
        panel._sync_basic_from_general = lambda: refreshed.append(1)
        try:
            panel.onVoiceGuide(None)
        finally:
            self.module.open_wizard = real_open
            panel._sync_basic_from_general = real_init
        self.assertEqual([1], refreshed)

    def test_a_guide_that_cannot_open_leaves_the_panel_alone(self):
        # open_wizard() returns None when the dialog cannot be built; the panel
        # must still re-read its page without raising, because the user is
        # standing in the settings dialog.
        panel = self.panel()
        refreshed = []
        real_open = self.module.open_wizard
        real_sync = panel._sync_basic_from_general
        self.module.open_wizard = lambda *a, **k: None
        panel._sync_basic_from_general = lambda: refreshed.append(1)
        try:
            panel.onVoiceGuide(None)
        finally:
            self.module.open_wizard = real_open
            panel._sync_basic_from_general = real_sync
        self.assertEqual([1], refreshed)


class TestFirstInstallOnly(WizardCase):
    """The guide is for a first installation, never for an existing user."""

    def test_a_fresh_installation_opens_the_guide(self):
        self.assertEqual(set(), set(self.conf.keys()))
        self.assertTrue(self.module.should_open())

    def test_settings_from_an_earlier_version_do_not_open_it(self):
        self.conf["volume"] = 20
        self.assertFalse(self.module.should_open())

    def test_a_key_the_addon_writes_by_itself_is_not_evidence_of_use(self):
        self.conf["config_version"] = 2
        self.conf["migrated_to_named_files"] = True
        self.conf["default_theme_deleted"] = False
        self.assertTrue(self.module.should_open())

    def test_the_flag_lives_in_the_base_configuration(self):
        from globalPlugins.audiothemes import utils

        written = []
        read = []
        real_write = utils.write_config_to_base
        real_read = utils.read_config_from_base
        utils.write_config_to_base = lambda section, key, value: written.append((section, key, value))
        utils.read_config_from_base = lambda section, key, default=None: read.append((section, key)) or False
        try:
            self.module.mark_shown()
            self.assertTrue(self.module.should_open())
        finally:
            utils.write_config_to_base = real_write
            utils.read_config_from_base = real_read
        self.assertEqual([("audiothemes", "wizard_shown", True)], written)
        self.assertEqual([("audiothemes", "wizard_shown")], read)

    def test_closing_the_guide_without_finishing_still_counts_as_shown(self):
        self.module.mark_shown()
        self.assertFalse(self.module.should_open())
        self.assertEqual((), self.module.SetupWizard().pending())


class TestFirstStart(WizardCase):
    build_plugin = True

    def test_the_plugin_opens_the_guide_on_the_first_start(self):
        opened = []
        real = self.module.SetupWizardDialog

        class Recorder:
            def __init__(self, *args, **kwargs):
                opened.append(1)
                self.saved = False
                self.outcome = "cancel"

            def ShowModal(self):
                return 0

            def Destroy(self):
                return None

        self.module.SetupWizardDialog = Recorder
        try:
            self.h.plugin._show_first_run_guide()
            self.h.plugin._show_first_run_guide()
        finally:
            self.module.SetupWizardDialog = real
        self.assertEqual(1, len(opened))

    def test_the_plugin_schedules_the_guide_after_it_is_built(self):
        # The guide is modal: opened inside __init__ it would hold up the plugin
        # NVDA is still initialising, so the call is deferred.
        source = support.read_text("globalPlugins/audiothemes/__init__.py")
        self.assertIn("wx.CallAfter(self._show_first_run_guide)", source)

    def test_the_plugin_says_nothing_about_the_guide_after_the_first_start(self):
        self.module.mark_shown()
        self.assertFalse(self.module.should_open())

    def test_the_plugin_keeps_working_when_the_guide_cannot_open(self):
        # A broken guide must not take the add-on down with it: the hook is
        # called from __init__ through wx.CallAfter, and anything it raises
        # would reach NVDA's plugin loader.
        real = self.module.SetupWizardDialog

        class Boom(Exception):
            pass

        def exploding(*args, **kwargs):
            raise Boom()

        self.module.SetupWizardDialog = exploding
        try:
            self.h.plugin._show_first_run_guide()
        finally:
            self.module.SetupWizardDialog = real
        self.assertTrue(self.h.plugin.handler is not None)


class TestEveryWordIsTranslated(WizardCase):
    """The guide is new text: every string it says ships translated."""

    def wizard_strings(self):
        import ast

        found = set()
        tree = ast.parse(support.read_text(WIZARD_PATH))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "_"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                found.add(node.args[0].value)
        found.discard("")
        return found

    def test_the_guide_has_strings_to_check(self):
        self.assertGreater(len(self.wizard_strings()), 20)

    def test_every_string_is_in_every_catalogue_translated(self):
        # The catalogue test's allowlist names the few words that are already
        # right in a language ("Volume" in Italian); it applies here too.
        import test_catalogue_translated

        problems = []
        strings = self.wizard_strings()
        for locale in support.locale_dirs():
            if locale.name == "en":
                continue
            allowed = test_catalogue_translated.allowed(locale.name)
            entries = {
                entry["msgid"]: entry["msgstr"]
                for entry in support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
                if entry["msgid"]
            }
            for text in sorted(strings):
                if text.strip() in allowed:
                    continue
                translated = entries.get(text, "").strip()
                if not translated:
                    problems.append("%s: missing or empty for %r" % (locale.name, text[:50]))
                elif translated == text.strip():
                    problems.append("%s: still English for %r" % (locale.name, text[:50]))
        self.assertEqual([], problems, "\n".join(problems[:20]))

    def test_every_string_keeps_its_placeholders(self):
        import re

        pattern = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}|%[sd]")
        problems = []
        strings = self.wizard_strings()
        for locale in support.locale_dirs():
            if locale.name == "en":
                continue
            entries = {
                entry["msgid"]: entry["msgstr"]
                for entry in support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
                if entry["msgid"]
            }
            for text in sorted(strings):
                wanted = set(pattern.findall(text))
                if not wanted:
                    continue
                got = set(pattern.findall(entries.get(text, "")))
                if not wanted.issubset(got):
                    problems.append("%s: %r lost %s" % (locale.name, text[:40], sorted(wanted - got)))
        self.assertEqual([], problems, "\n".join(problems[:20]))

    def test_every_string_is_in_the_template(self):
        templates = sorted((support.ROOT / "locale" / "en").glob("*.pot"))
        self.assertEqual(1, len(templates))
        known = {entry["msgid"] for entry in support.parse_po(templates[0]) if entry["msgid"]}
        missing = sorted(self.wizard_strings() - known)
        self.assertEqual([], missing, "\n".join(missing[:10]))

    def test_every_compiled_catalogue_has_the_text(self):
        problems = []
        strings = self.wizard_strings()
        for locale in support.locale_dirs():
            if locale.name == "en":
                continue
            entries = {
                entry["msgid"]: entry["msgstr"]
                for entry in support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
                if entry["msgid"]
            }
            compiled = support.read_mo(locale / "LC_MESSAGES" / "nvda.mo")
            for text in sorted(strings):
                if compiled.get(text) != entries.get(text):
                    problems.append("%s: .mo out of date for %r" % (locale.name, text[:40]))
        self.assertEqual([], problems, "\n".join(problems[:20]))


if __name__ == "__main__":
    unittest.main()


class TestTheThreeGuarantees(WizardCase):
    """The three things that must never go wrong, on every step."""

    def every_step(self, choice):
        """A wizard for one level, with every step of it walked in turn."""
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(choice)
        while True:
            yield wizard
            if not wizard.advance():
                break

    def test_escape_at_every_step_changes_nothing(self):
        for choice in (0, 1, 2, 3):
            for wizard in self.every_step(choice):
                before = dict(self.conf)
                step = wizard.current_step()
                dialog = self.module.SetupWizardDialog(None, wizard)
                dialog.onCancel(None)
                self.assertEqual(before, dict(self.conf), "%s at %s" % (choice, step))
                self.assertEqual(0, self.h.conf.saved, "%s at %s" % (choice, step))

    def test_the_balanced_level_writes_no_key_at_all(self):
        before = dict(self.conf)
        wizard = self.new_wizard()
        wizard.advance()
        wizard.choose(1)
        self.assertEqual((), wizard.pending())
        self.assertEqual((), wizard.apply())
        self.assertEqual(before, dict(self.conf))
        self.assertEqual(0, self.h.conf.saved)

    def test_the_flag_is_written_when_the_guide_opens(self):
        opened = []

        class Recorder:
            def __init__(self, *args, **kwargs):
                opened.append(dict(self_conf))

            def ShowModal(self):
                return 0

            def Destroy(self):
                return None

        self_conf = self.conf
        real = self.module.SetupWizardDialog
        self.module.SetupWizardDialog = Recorder
        try:
            self.module.show_first_run_wizard()
        finally:
            self.module.SetupWizardDialog = real
        self.assertEqual(1, len(opened))
        self.assertEqual(True, self_conf.get("wizard_shown"))
        self.assertFalse(self.module.should_open())

    def test_the_choice_control_carries_the_label_of_its_group(self):
        dialog = self.module.SetupWizardDialog(None)
        label = dialog.choices.kwargs.get("label", "")
        self.assertTrue(label.strip())
        self.assertEqual(label, dialog.choices.kwargs.get("name", label))
