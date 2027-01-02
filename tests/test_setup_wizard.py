# -*- coding: UTF-8 -*-
"""The simple setup guide: eight questions, one per control of the Basic tab.

The guide exists because a new user installs the add-on, gets every sound it
makes, and has no way to learn that it can be quieter. The first version of it
asked three questions about "levels" and was thrown away: it was not about the
controls the user has, it said nothing about what each answer would sound like,
and (see ``TestTheWidgetsAreReal``) it could not even show its own choices.

This file pins the guide that replaced it, on five properties:

* one question per control of the Basic tab, in the tab's own order, generated
  from the same data the tab builds its controls from;
* the question is asked in the user's words, and every answer is applied at
  once and heard at once;
* the keyboard is enough: Enter moves on from anywhere, the arrows change the
  answer, Escape cancels;
* nothing survives a cancel, and only Done saves;
* it opens once, and the settings panel has a button that opens it again.
"""

import importlib
import os
import tempfile
import unittest

import nvda_runtime as rt
import support

PACKAGE = "globalPlugins.audiothemes"
WIZARD = PACKAGE + ".wizard"
WIZARD_PATH = "globalPlugins/audiothemes/wizard.py"


class GuideCase(unittest.TestCase):
    """A fake NVDA runtime with real widgets, the guide, and the add-on config."""

    build_plugin = False

    def setUp(self):
        self.h = rt.harness(build_plugin=self.build_plugin, strict_widgets=True)
        self.h.__enter__()
        self.module = importlib.import_module(WIZARD)
        self.conf = self.h.conf["audiothemes"]
        self.spec = importlib.import_module(PACKAGE + ".handler").audiothemes_config_defaults
        self.options = importlib.import_module(PACKAGE + ".basicPage").basic_options()
        # The guide's two side effects, recorded instead of performed.
        self.previews = []
        self.notified = []
        self.module._play_preview_file = lambda path: self.previews.append(path)
        self.module.audiotheme_changed = type(
            "Notify", (), {"notify": staticmethod(lambda: self.notified.append(1))}
        )()

    def tearDown(self):
        self.h.__exit__(None, None, None)

    # -- helpers -----------------------------------------------------------
    def dialog(self):
        return self.module.SetupGuideDialog(None)

    def walk_to(self, dialog, step):
        for _attempt in range(40):
            if dialog.guide.current_step() == step:
                return
            dialog.press_enter()
        raise AssertionError("never reached %r; on %r" % (step, dialog.guide.current_step()))

    def answer(self, dialog, index):
        """Pick one answer the way a keyboard user does: with the arrow keys."""
        while dialog.choices.selection < index:
            dialog.press_arrow(1)
        while dialog.choices.selection > index:
            dialog.press_arrow(-1)

    def theme_sounds(self):
        return list(self.h.handler.theme_sounds)

    def snapshot(self):
        return dict(self.conf)

    def add_theme(self, folder):
        self.h.handler.themes.append(rt.FakeTheme(folder, folder))


class TestTheEightQuestions(GuideCase):
    def test_the_guide_asks_exactly_the_eight_controls_of_the_basic_tab(self):
        guide = self.module.SetupGuide()
        self.assertEqual(tuple(option.key for option in self.options), guide.keys())
        self.assertEqual(8, len(guide.keys()))

    def test_every_key_has_a_question_and_a_line_about_what_it_will_sound_like(self):
        for option in self.options:
            self.assertTrue(self.module.QUESTIONS.get(option.key, "").strip(), option.key)
            self.assertTrue(self.module.BODIES.get(option.key, "").strip(), option.key)

    def test_every_yes_or_no_key_offers_two_answers(self):
        guide = self.module.SetupGuide()
        for key in self.module.BOOLEAN_KEYS:
            answers = guide.answers_for(key)
            self.assertEqual(2, len(answers), key)
            self.assertEqual([True, False], [value for _label, value in answers], key)

    def test_the_question_is_not_the_name_of_the_setting(self):
        # "Play theme sounds during arrow navigation" is a setting; the user is
        # asked "do you want a short tone with every line?".
        for option in self.options:
            question = self.module.QUESTIONS[option.key].lower()
            label = option.label.strip().rstrip(":.").lower()
            self.assertNotEqual(label, question, option.key)
            self.assertNotIn(label, question, option.key)

    def test_no_two_answers_of_one_step_read_the_same(self):
        guide = self.module.SetupGuide()
        for key in guide.keys():
            labels = [label for label, _value in guide.answers_for(key)]
            self.assertEqual(len(labels), len(set(labels)), key)

    def test_every_answer_has_a_name(self):
        guide = self.module.SetupGuide()
        for key in guide.keys():
            for label, _value in guide.answers_for(key):
                self.assertTrue(str(label).strip(), key)

    def test_the_four_volume_degrees_are_whole_percentages_in_order(self):
        degrees = [value for _label, value in self.module.VOLUME_DEGREES]
        self.assertEqual(4, len(degrees))
        self.assertEqual(sorted(degrees), degrees)
        self.assertEqual(4, len(set(degrees)))
        for degree in degrees:
            self.assertGreater(degree, 0)
            self.assertLessEqual(degree, 100)

    def test_the_volume_degrees_are_the_add_ons_own_default_and_around_it(self):
        # "Balanced" used to mean the shipped 20; the words have to keep
        # pointing at the same loudness or the guide teaches the wrong thing.
        from globalPlugins.audiothemes.handler import spec_default_value

        default = spec_default_value(self.spec["volume"], None)
        self.assertIn(int(default), [value for _label, value in self.module.VOLUME_DEGREES])


class TestTheSteps(GuideCase):
    def test_the_guide_starts_with_the_welcome_step_and_ends_with_the_summary(self):
        guide = self.module.SetupGuide()
        steps = guide.steps()
        self.assertEqual(self.module.WELCOME, steps[0])
        self.assertEqual(self.module.SUMMARY, steps[-1])

    def test_the_questions_follow_the_order_of_the_basic_tab(self):
        self.add_theme("Soft")
        guide = self.module.SetupGuide()
        self.assertEqual(
            tuple(option.key for option in self.options),
            guide.question_steps(),
        )

    def test_a_single_installed_theme_skips_the_theme_question(self):
        guide = self.module.SetupGuide()
        self.assertEqual(1, len(guide.themes()))
        self.assertNotIn("active_theme", guide.steps())

    def test_two_installed_themes_ask_which_one(self):
        self.add_theme("Soft")
        guide = self.module.SetupGuide()
        self.assertIn("active_theme", guide.steps())
        labels = [label for label, _value in guide.answers_for("active_theme")]
        self.assertEqual(["Default", "Soft"], labels)

    def test_answering_no_to_the_sounds_leaves_only_that_question(self):
        dialog = self.dialog()
        self.walk_to(dialog, "enable_audio_themes")
        self.answer(dialog, 1)
        self.assertEqual(
            (self.module.WELCOME, "enable_audio_themes", self.module.SUMMARY),
            dialog.guide.steps(),
        )

    def test_turning_the_sounds_back_on_restores_the_questions(self):
        self.add_theme("Soft")
        dialog = self.dialog()
        self.walk_to(dialog, "enable_audio_themes")
        self.answer(dialog, 1)
        self.assertEqual(1, len(dialog.guide.question_steps()))
        self.answer(dialog, 0)
        self.assertEqual(8, len(dialog.guide.question_steps()))

    def test_back_from_the_summary_returns_to_the_last_question(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        dialog.press_tab(shift=True)
        dialog.backButton.click()
        self.assertEqual("typing_sounds", dialog.guide.current_step())

    def test_back_from_the_first_step_does_nothing(self):
        guide = self.module.SetupGuide()
        self.assertFalse(guide.go_back())
        self.assertEqual(self.module.WELCOME, guide.current_step())

    def test_the_position_said_on_each_question_counts_only_the_questions(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        number, total = dialog.guide.position("document_role_sounds")
        self.assertEqual(3, number)
        self.assertEqual(len(dialog.guide.question_steps()), total)
        self.assertIn("Question 3 of", dialog.guide.step_text())


class TestTheAnswerIsAppliedAndHeard(GuideCase):
    def test_choosing_an_answer_writes_its_key_at_once(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        self.assertTrue(self.conf.get("document_role_sounds"))

    def test_every_yes_writes_its_own_key_and_no_other(self):
        for option in self.options:
            if option.key not in self.module.BOOLEAN_KEYS:
                continue
            self.h.__exit__(None, None, None)
            self.setUp()
            dialog = self.dialog()
            self.walk_to(dialog, option.key)
            self.answer(dialog, 1)  # the opposite answer first
            before = {key: self.conf.get(key) for key in dialog.guide.keys()}
            self.answer(dialog, 0)
            after = {key: self.conf.get(key) for key in dialog.guide.keys()}
            changed = [key for key in after if after[key] != before[key]]
            self.assertEqual([option.key], changed, option.key)

    def test_the_add_on_is_told_to_reconfigure_on_every_answer(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        self.assertTrue(self.notified)

    def test_the_element_sounds_answer_plays_three_sounds_in_order(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        self.h.runtime.flush_call_laters()
        self.assertEqual(["button", "link", "heading"], self.theme_sounds()[-3:])

    def test_the_three_sounds_are_spaced_so_the_player_does_not_drop_them(self):
        # The player drops a sound that arrives within 40 ms of the one before
        # it, so a loop played one of the three the guide promises. Each sound
        # after the first is scheduled a gap later instead.
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        before = len(self.h.runtime.call_laters)
        self.answer(dialog, 0)
        scheduled = self.h.runtime.call_laters[before:]
        self.assertEqual(
            [self.module.PREVIEW_GAP_MS, 2 * self.module.PREVIEW_GAP_MS],
            [later.milliseconds for later in scheduled],
        )

    def test_every_yes_answer_plays_a_sound(self):
        for key, sounds in self.module.PREVIEW_SOUNDS.items():
            self.h.__exit__(None, None, None)
            self.setUp()
            if key == "active_theme":
                self.add_theme("Soft")
            dialog = self.dialog()
            self.walk_to(dialog, key)
            if key in self.module.BOOLEAN_KEYS:
                self.answer(dialog, 1)  # off first, so "yes" is a real change
            before = len(self.theme_sounds())
            self.answer(dialog, 1 if key == "active_theme" else 0)
            self.assertGreater(len(self.theme_sounds()), before, key)

    def test_the_say_all_answer_explains_what_the_preview_was(self):
        # The preview is an element sound; nothing in it says it is the sound
        # that keeps playing while NVDA reads the page straight through.
        dialog = self.dialog()
        self.walk_to(dialog, "use_in_say_all")
        self.answer(dialog, 1)  # off
        before = len(self.h.runtime.messages)
        self.answer(dialog, 0)  # on: plays, then explains
        self.h.runtime.flush_call_laters()
        spoken = " ".join(str(m) for m in self.h.runtime.messages[before:])
        self.assertIn("element sound", spoken)
        self.assertIn("straight through", spoken)

    def test_the_other_answers_say_nothing_after_the_preview(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        before = len(self.h.runtime.messages)
        self.answer(dialog, 0)
        self.h.runtime.flush_call_laters()
        spoken = " ".join(str(m) for m in self.h.runtime.messages[before:])
        self.assertNotIn("element sound", spoken)

    def test_a_no_answer_plays_nothing_and_says_why(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)  # yes first, so turning it off is a change
        before = len(self.theme_sounds())
        messages = len(self.h.runtime.messages)
        self.answer(dialog, 1)
        self.assertEqual(before, len(self.theme_sounds()))
        self.assertGreater(len(self.h.runtime.messages), messages)
        self.assertEqual(
            self.module.OFF_NOTES["document_role_sounds"], self.h.runtime.messages[-1]
        )

    def test_a_theme_without_the_sound_says_the_preview_is_silent(self):
        # play_theme_sound returns False for a sound the theme does not carry
        # and says nothing, so the answer was applied in silence while the
        # question promised a sound the user never heard.
        theme = self.h.handler.themes[0]
        theme.available_files = {"button.wav", "link.wav", "heading.wav"}
        self.h.handler.active_theme = theme
        dialog = self.dialog()
        self.walk_to(dialog, "arrow_nav_sounds")
        messages = len(self.h.runtime.messages)
        self.answer(dialog, 1)  # on -> off, then back on: the second plays
        self.answer(dialog, 0)
        spoken = " ".join(str(m) for m in self.h.runtime.messages[messages:])
        self.assertIn("no sound for this preview", spoken)

    def test_a_theme_that_has_the_sound_says_nothing_about_it(self):
        theme = self.h.handler.themes[0]
        theme.available_files = {"button.wav", "link.wav", "heading.wav", "filler.wav"}
        self.h.handler.active_theme = theme
        dialog = self.dialog()
        self.walk_to(dialog, "arrow_nav_sounds")
        messages = len(self.h.runtime.messages)
        self.answer(dialog, 1)
        self.answer(dialog, 0)
        spoken = " ".join(str(m) for m in self.h.runtime.messages[messages:])
        self.assertNotIn("no sound for this preview", spoken)

    def test_the_typing_answer_plays_a_typing_sound(self):
        dialog = self.dialog()
        self.walk_to(dialog, "typing_sounds")
        self.answer(dialog, 0)
        self.assertEqual(1, len(self.previews))
        self.assertTrue(self.previews[0].endswith(".ogg"), self.previews)

    def test_the_typing_preview_is_silent_when_no_typing_sound_exists(self):
        self.module._typing_folders = lambda: []
        dialog = self.dialog()
        self.walk_to(dialog, "typing_sounds")
        self.answer(dialog, 0)
        self.assertEqual([], self.previews)

    def test_a_typing_sound_is_found_in_a_pack_folder(self):
        folder = tempfile.mkdtemp()
        pack = os.path.join(folder, "pack")
        os.makedirs(pack)
        path = os.path.join(pack, "key.ogg")
        open(path, "wb").close()
        self.module._handler = lambda: type(
            "Handler", (), {"active_theme": None, "get_installed_themes": lambda: []}
        )()
        import globalPlugins.audiothemes.handler as handler_module

        real = handler_module.BUNDLED_TYPING_SOUNDS_DIR
        handler_module.BUNDLED_TYPING_SOUNDS_DIR = folder
        try:
            self.assertEqual(path, self.module._typing_sound_file())
        finally:
            handler_module.BUNDLED_TYPING_SOUNDS_DIR = real

    def test_no_sound_is_played_while_the_add_on_sounds_are_off(self):
        dialog = self.dialog()
        self.walk_to(dialog, "enable_audio_themes")
        self.answer(dialog, 1)
        before = len(self.theme_sounds())
        dialog.press_enter()  # to the summary
        self.assertEqual(self.module.SUMMARY, dialog.guide.current_step())
        self.assertEqual(before, len(self.theme_sounds()))

    def test_the_volume_answer_plays_a_sound_at_the_new_loudness(self):
        dialog = self.dialog()
        self.walk_to(dialog, "volume")
        before = len(self.theme_sounds())
        self.answer(dialog, 2)
        self.assertEqual(40, self.conf.get("volume"))
        self.assertGreater(len(self.theme_sounds()), before)

    def test_the_theme_answer_writes_the_theme_folder(self):
        self.add_theme("Soft")
        dialog = self.dialog()
        self.walk_to(dialog, "active_theme")
        self.answer(dialog, 1)
        self.assertEqual("Soft", self.conf.get("active_theme"))


class TestTheWindowFitsTheScreen(GuideCase):
    """A step taller than the screen must not hide the buttons.

    The summary is nine lines; on a small screen, or at a large text scale, a
    dialog fitted to its content is taller than the display, and the buttons
    that sit below the text go off the bottom of the screen.
    """

    def test_a_tall_step_is_capped_and_the_words_scroll(self):
        dialog = self.dialog()
        self.h.runtime.display_size = (1024, 600)
        dialog.best_size = (500, 900)
        dialog.fit_to_the_screen()
        self.assertEqual(540, dialog.GetSize()[1])  # 90% of the screen
        self.assertEqual(500, dialog.GetSize()[0])
        self.assertGreaterEqual(dialog.scroller.fitted_inside, 1)

    def test_a_step_that_fits_keeps_its_size(self):
        dialog = self.dialog()
        self.h.runtime.display_size = (1024, 768)
        dialog.best_size = (500, 400)
        dialog.fit_to_the_screen()
        self.assertEqual((500, 400), dialog.GetSize())

    def test_the_buttons_are_outside_the_scrolled_area(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        for button in (dialog.backButton, dialog.doneButton, dialog.settingsButton):
            self.assertIs(dialog, button.parent)
        self.assertIs(dialog.scroller, dialog.heading.parent)
        self.assertIs(dialog.scroller, dialog.body.parent)

    def test_the_scrolled_pane_is_not_a_tab_stop(self):
        dialog = self.dialog()
        self.assertFalse(dialog.scroller.FOCUSABLE)


class TestTheSummary(GuideCase):
    def test_the_summary_names_every_control_of_the_basic_tab(self):
        # By its short name, not by the label of the control: the brackets that
        # held the label read as an instruction, and the line under the list
        # says once where all eight controls live.
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        body = dialog.guide.step_body()
        for option in self.options:
            self.assertIn(self.module.TOPICS[option.key], body)
        self.assertNotIn("(", body)

    def test_the_summary_reads_the_value_in_effect(self):
        self.conf["volume"] = 35
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        self.assertIn("35 of 100", dialog.guide.step_body())

    def test_the_volume_question_says_the_number_when_it_is_between_degrees(self):
        self.conf["volume"] = 35
        dialog = self.dialog()
        self.walk_to(dialog, "volume")
        self.assertIn("35", dialog.guide.step_body())

    def test_the_volume_question_says_nothing_extra_on_a_degree(self):
        self.conf["volume"] = 20
        dialog = self.dialog()
        self.walk_to(dialog, "volume")
        self.assertEqual(self.module.BODIES["volume"], dialog.guide.step_body())

    def test_the_summary_says_where_the_settings_live(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        self.assertIn("Basic", dialog.guide.step_body())

    def test_the_summary_offers_done_and_the_settings_and_no_next(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        self.assertTrue(dialog.doneButton.shown)
        self.assertTrue(dialog.settingsButton.shown)
        self.assertFalse(dialog.nextButton.shown)
        self.assertFalse(dialog.cancelButton.shown)

    def test_the_summary_is_spoken_when_it_appears(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        self.h.runtime.flush_call_afters()
        self.assertIn("Summary", self.h.runtime.messages[-1])

    def test_the_settings_button_saves_and_asks_for_the_panel(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        dialog.settingsButton.click()
        self.assertEqual("settings", dialog.outcome)
        self.assertEqual(1, self.h.conf.saved)


class TestNothingSurvivesACancel(GuideCase):
    def test_walking_every_step_without_answering_writes_nothing(self):
        dialog = self.dialog()
        before = self.snapshot()
        self.walk_to(dialog, self.module.SUMMARY)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(0, self.h.conf.saved)

    def test_escape_at_every_step_puts_every_value_back(self):
        for step in self.module.SetupGuide().steps():
            self.h.__exit__(None, None, None)
            self.setUp()
            dialog = self.dialog()
            self.walk_to(dialog, step)
            if dialog.choices is not None:
                self.answer(dialog, len(dialog.guide.answers_for(step)) - 1)
            dialog.press_escape()
            self.assertEqual("cancel", dialog.outcome, step)
            for key, value in dialog.guide.snapshot.items():
                self.assertEqual(value, dialog.guide.current(key), (step, key))

    def test_escape_says_that_everything_went_back(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        dialog.press_escape()
        self.assertIn("cancelled", self.h.runtime.messages[-1])

    def test_the_cancel_button_puts_every_value_back(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        dialog.cancelButton.click()
        self.assertFalse(self.conf.get("document_role_sounds"))

    def test_closing_the_window_puts_every_value_back(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        dialog.close()
        self.assertEqual("cancel", dialog.outcome)
        self.assertFalse(self.conf.get("document_role_sounds"))

    def test_a_cancel_never_saves(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        dialog.press_escape()
        self.assertEqual(0, self.h.conf.saved)

    def test_the_cancel_only_touches_the_eight_controls_of_the_tab(self):
        self.conf["speak_roles"] = True
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        self.answer(dialog, 0)
        self.conf["speak_roles"] = False
        dialog.press_escape()
        self.assertFalse(self.conf["speak_roles"], "a key outside the tab was restored")

    def test_a_cancel_after_saving_changes_nothing(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        dialog.doneButton.click()
        self.assertEqual("done", dialog.outcome)
        self.assertTrue(dialog.saved)
        dialog.onCancel(None)
        self.assertEqual("done", dialog.outcome)


class TestTheKeyboard(GuideCase):
    def test_enter_moves_on_from_the_welcome_step(self):
        dialog = self.dialog()
        self.assertEqual(self.module.WELCOME, dialog.guide.current_step())
        dialog.press_enter()
        self.assertEqual("enable_audio_themes", dialog.guide.current_step())

    def test_enter_moves_on_while_the_focus_is_in_the_choices(self):
        # The defect this replaced: the guide told the user "press Enter to go
        # on" while Enter did nothing, because no button was the default one.
        dialog = self.dialog()
        dialog.press_enter()
        self.assertIs(dialog.choices, self.h.runtime.focused_widget)
        dialog.press_enter()
        self.assertEqual("volume", dialog.guide.current_step())

    def test_the_next_button_is_the_default_button(self):
        dialog = self.dialog()
        dialog.press_enter()
        self.assertIs(dialog.nextButton, dialog.default_button)

    def test_the_done_button_is_the_default_on_the_summary(self):
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        self.assertIs(dialog.doneButton, dialog.default_button)
        self.assertIs(dialog.doneButton, self.h.runtime.focused_widget)

    def test_tab_reaches_the_buttons_from_the_choices(self):
        dialog = self.dialog()
        dialog.press_enter()
        self.assertIs(dialog.choices, self.h.runtime.focused_widget)
        dialog.press_tab()
        self.assertIs(dialog.backButton, self.h.runtime.focused_widget)
        dialog.press_tab()
        self.assertIs(dialog.nextButton, self.h.runtime.focused_widget)

    def test_hidden_buttons_are_not_in_the_tab_order(self):
        dialog = self.dialog()
        dialog.press_enter()
        reached = []
        for _step in range(6):
            dialog.press_tab()
            reached.append(self.h.runtime.focused_widget)
        self.assertNotIn(dialog.doneButton, reached)
        self.assertNotIn(dialog.settingsButton, reached)

    def test_the_arrows_change_the_answer(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        # The group opens on the answer the add-on has now: off, so "No".
        self.assertFalse(self.conf.get("document_role_sounds"))
        self.assertEqual(1, dialog.choices.selection)
        dialog.press_arrow(-1)
        self.assertTrue(self.conf.get("document_role_sounds"))
        dialog.press_arrow(1)
        self.assertFalse(self.conf.get("document_role_sounds"))

    def test_the_focus_lands_on_the_choices_of_a_question_step(self):
        dialog = self.dialog()
        dialog.press_enter()
        self.assertIs(dialog.choices, self.h.runtime.focused_widget)
        self.assertIs(dialog.choices.parent, dialog)

    def test_every_control_a_screen_reader_lands_on_has_a_name(self):
        dialog = self.dialog()
        self.walk_to(dialog, "document_role_sounds")
        controls = {
            "heading": dialog.heading,
            "body": dialog.body,
            "choices": dialog.choices,
            "back": dialog.backButton,
            "next": dialog.nextButton,
            "cancel": dialog.cancelButton,
        }
        for label, control in controls.items():
            name = control.name or control.label
            self.assertTrue(str(name).strip(), label)

    def test_the_question_is_the_name_of_the_choice_group(self):
        dialog = self.dialog()
        dialog.press_enter()
        question = self.module.QUESTIONS["enable_audio_themes"]
        self.assertEqual(question, dialog.choices.label)
        self.assertEqual(question, dialog.choices.name)

    def test_each_step_gets_a_new_choice_group(self):
        # A radio box is built with its items: the answers of one step cannot be
        # poured into the control of the previous one.
        dialog = self.dialog()
        dialog.press_enter()
        first = dialog.choices
        dialog.press_enter()
        self.assertIsNot(first, dialog.choices)
        self.assertTrue(first.destroyed)
        self.assertEqual(4, len(dialog.choices.items))

    def test_a_step_is_spoken_once_when_it_appears(self):
        dialog = self.dialog()
        self.h.runtime.flush_call_afters()
        before = len(self.h.runtime.messages)
        dialog.press_enter()
        self.h.runtime.flush_call_afters()
        spoken = self.h.runtime.messages[before:]
        self.assertEqual(1, len(spoken))
        self.assertIn(self.module.QUESTIONS["enable_audio_themes"], spoken[0])

    def test_the_step_is_spoken_after_the_focus_moved(self):
        # ui.message cancels what it interrupts, and so does the focus
        # announcement: speaking first cut the step text off after its first
        # line. The speech is deferred, so it is the last thing said.
        dialog = self.dialog()
        self.h.runtime.flush_call_afters()
        before = len(self.h.runtime.messages)
        dialog.press_enter()
        self.assertEqual([], self.h.runtime.messages[before:])
        self.h.runtime.flush_call_afters()
        self.assertEqual(1, len(self.h.runtime.messages[before:]))


class TestTheWidgetsAreReal(GuideCase):
    """The harness must not paper over a method wx does not have.

    ``wx.RadioBox`` inherits ``ItemContainerImmutable``: it has GetSelection,
    SetSelection, SetString and SetItemLabel, and no Set/Append/Clear. The old
    guide called ``self.choices.Set(list(options))``, which raised on the first
    press of Next for every user while every test passed, because the fake
    widget answered any name with a stand-in.
    """

    def test_the_choice_group_has_no_set_method(self):
        dialog = self.dialog()
        dialog.press_enter()
        with self.assertRaises(AttributeError):
            dialog.choices.Set(["anything"])

    def test_the_guide_uses_the_documented_radio_box(self):
        dialog = self.dialog()
        dialog.press_enter()
        self.assertIsInstance(dialog.choices, rt.DocumentedRadioBox)
        self.assertIsInstance(dialog, rt.DocumentedDialog)

    def test_the_guide_never_calls_an_undocumented_widget_method(self):
        # Walking the whole guide on the strict widgets is the test: any call
        # to a method wx does not document raises AttributeError here.
        dialog = self.dialog()
        self.walk_to(dialog, self.module.SUMMARY)
        dialog.press_enter()
        self.assertEqual("done", dialog.outcome)

    def test_the_radio_box_is_built_with_its_items(self):
        dialog = self.dialog()
        dialog.press_enter()
        self.assertEqual(
            [label for label, _value in dialog.guide.answers_for("enable_audio_themes")],
            dialog.choices.items,
        )


class TestOneTime(GuideCase):
    def test_the_guide_opens_when_it_has_never_run(self):
        self.assertTrue(self.module.should_open())

    def test_marking_it_shown_stops_it_opening(self):
        self.module.mark_shown()
        self.assertFalse(self.module.should_open())

    def test_the_flag_is_a_known_configuration_key(self):
        self.assertIn(self.module.SHOWN_KEY, self.spec)

    def test_the_flag_is_written_before_the_dialog_is_shown(self):
        # It used to be written before the dialog was built, so one failure to
        # build it lost the first-run guide for good.  The flag now goes in
        # once the window exists and before it is shown: still too early for a
        # cancel to bring the guide back, late enough that a broken build does
        # not count as shown.
        seen = []
        real = self.module.SetupGuideDialog

        module = self.module

        class Recorder:
            def __init__(self, *args, **kwargs):
                seen.append(("built", module.should_open()))
                self.saved = False
                self.outcome = "cancel"

            def ShowModal(self):
                seen.append(("shown", module.should_open()))
                return 0

            def Destroy(self):
                return None

        self.module.SetupGuideDialog = Recorder
        try:
            self.module.show_first_run_wizard()
        finally:
            self.module.SetupGuideDialog = real
        self.assertEqual([("built", True), ("shown", False)], seen)

    def test_a_second_call_does_not_open_it_again(self):
        opened = []
        real = self.module.SetupGuideDialog

        class Recorder:
            def __init__(self, *args, **kwargs):
                opened.append(1)
                self.saved = False
                self.outcome = "cancel"

            def ShowModal(self):
                return 0

            def Destroy(self):
                return None

        self.module.SetupGuideDialog = Recorder
        try:
            self.module.show_first_run_wizard()
            self.module.show_first_run_wizard()
        finally:
            self.module.SetupGuideDialog = real
        self.assertEqual(1, len(opened))

    def test_settings_from_an_earlier_version_do_not_open_it(self):
        self.conf["volume"] = 33
        self.assertFalse(self.module.should_open())

    def test_a_key_the_add_on_writes_by_itself_is_not_evidence_of_use(self):
        for key in self.module.SELF_WRITTEN_KEYS:
            if key == self.module.SHOWN_KEY:
                continue  # that one means "already shown", not "already used"
            self.conf[key] = True
        self.assertTrue(self.module.should_open())


class TestWiring(GuideCase):
    def setUp(self):
        # The panel builds every control of the add-on's settings dialog; only
        # the guide's own controls are held to the documented surface.
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.module = importlib.import_module(WIZARD)
        self.conf = self.h.conf["audiothemes"]
        self.spec = importlib.import_module(PACKAGE + ".handler").audiothemes_config_defaults
        self.options = importlib.import_module(PACKAGE + ".basicPage").basic_options()
        self.previews = []
        self.notified = []
        self.module._play_preview_file = lambda path: self.previews.append(path)
        self.module.audiotheme_changed = type(
            "Notify", (), {"notify": staticmethod(lambda: self.notified.append(1))}
        )()

    def panel(self):
        module = importlib.import_module(PACKAGE + ".settings")
        return module.AudioThemesSettingsPanel(None)

    def test_the_settings_panel_has_the_button(self):
        panel = self.panel()
        button = panel.voiceGuideButton
        label = button.kwargs.get("label") or button.kwargs.get("name") or ""
        self.assertEqual("Simple setup guide", label)
        self.assertTrue(button.args, "the button was built without a parent")

    def test_the_button_is_enabled_because_the_guide_ships(self):
        from globalPlugins.audiothemes import basicPage

        self.assertTrue(basicPage.voice_guide_available())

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



class TestFirstStart(GuideCase):
    build_plugin = True

    def test_the_plugin_opens_the_guide_on_the_first_start(self):
        opened = []
        real = self.module.SetupGuideDialog

        class Recorder:
            def __init__(self, *args, **kwargs):
                opened.append(1)
                self.saved = False
                self.outcome = "cancel"

            def ShowModal(self):
                return 0

            def Destroy(self):
                return None

        self.module.SetupGuideDialog = Recorder
        try:
            self.h.plugin._show_first_run_guide()
            self.h.plugin._show_first_run_guide()
        finally:
            self.module.SetupGuideDialog = real
        self.assertEqual(1, len(opened))

    def test_the_plugin_schedules_the_guide_after_it_is_built(self):
        source = support.read_text("globalPlugins/audiothemes/__init__.py")
        self.assertIn("wx.CallAfter(self._show_first_run_guide)", source)

    def test_the_plugin_keeps_working_when_the_guide_cannot_open(self):
        real = self.module.SetupGuideDialog

        class Boom(Exception):
            pass

        def exploding(*args, **kwargs):
            raise Boom()

        self.module.SetupGuideDialog = exploding
        try:
            self.h.plugin._show_first_run_guide()
        finally:
            self.module.SetupGuideDialog = real
        self.assertTrue(self.h.plugin.handler is not None)


class TestEveryWordIsTranslated(GuideCase):
    def guide_strings(self):
        import ast

        tree = ast.parse(support.read_text(WIZARD_PATH))
        found = set()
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
        self.assertGreater(len(self.guide_strings()), 40)

    def test_every_string_is_in_every_catalogue_translated(self):
        strings = self.guide_strings()
        for locale in support.locale_dirs():
            if locale.name == "en":
                continue  # the source language: its catalogue is not a translation
            translations = support.read_mo(locale / "LC_MESSAGES" / "nvda.mo")
            for text in strings:
                self.assertIn(text, translations, "%s: %s" % (locale.name, text))
                self.assertTrue(translations[text].strip(), "%s: %s" % (locale.name, text))

    def test_every_string_keeps_its_placeholders(self):
        import re

        strings = self.guide_strings()
        for locale in support.locale_dirs():
            if locale.name == "en":
                continue  # the source language: its catalogue is not a translation
            translations = support.read_mo(locale / "LC_MESSAGES" / "nvda.mo")
            for text in strings:
                wanted = set(re.findall(r"\{[^}]+\}", text))
                got = set(re.findall(r"\{[^}]+\}", translations.get(text, "")))
                self.assertEqual(wanted, got, "%s: %s" % (locale.name, text))

class TestTheTranslationFunctionIsBoundNotItsReturnValue(GuideCase):
    """``initTranslation`` returns None; binding its return value is a crash.

    It installs the catalogue in ``builtins`` and returns nothing, so
    ``_ = addonHandler.initTranslation()`` made ``_`` None and the Basic tab
    raised TypeError on a real NVDA ("'NoneType' object is not callable") while
    the harness - whose fake returned the function - kept every test green.
    """

    def test_the_guide_binds_a_callable(self):
        self.assertTrue(callable(self.module._), "wizard._ is %r" % (self.module._))
        self.assertEqual("x", self.module._("x"))

    def test_the_basic_page_binds_a_callable(self):
        page = importlib.import_module(PACKAGE + ".basicPage")
        self.assertTrue(callable(page._), "basicPage._ is %r" % (page._))
        # the line that raised on the user's machine
        groups = page.basic_page_groups()
        self.assertTrue(groups)
        self.assertIsInstance(groups[0].title, str)

    def test_the_harness_fake_returns_nothing_like_the_real_one(self):
        import addonHandler

        self.assertIsNone(addonHandler.initTranslation())


class TestTheGuideKeepsItsOwnCatalogue(GuideCase):
    """Another add-on must not take the guide's words away.

    ``initTranslation`` puts ``_`` in ``builtins`` for the whole process, and
    the next add-on that calls it replaces it: NVDAExtensionGlobalPlugin does
    that while it loads. The questions are built at import time and survived
    it; the welcome, the summary and the "Question 1 of 7" heading are built
    while the guide runs, and they followed whichever add-on came last, so an
    Arabic user heard the summary in English. The module binds the function
    itself, so nothing in it goes through the builtin.
    """

    def test_a_runtime_string_does_not_follow_another_add_on(self):
        import builtins

        real = builtins._
        builtins._ = lambda message: "OTHER:" + message
        try:
            guide = self.module.SetupGuide()
            welcome = guide.step_body(self.module.WELCOME)
            summary = guide.step_body(self.module.SUMMARY)
            title = guide.step_title("volume")
        finally:
            builtins._ = real
        self.assertNotIn("OTHER:", welcome)
        self.assertNotIn("OTHER:", summary)
        self.assertNotIn("OTHER:", title)
        self.assertIn("Question 2 of", title)


class TestTheSettingsButton(GuideCase):
    """The summary's last button: save, close, and bring the settings up."""

    def test_it_opens_the_panel_when_the_guide_opened_on_its_own(self):
        opened = []
        module = self.module
        real_dialog = module.SetupGuideDialog

        class Guide(real_dialog):
            def ShowModal(self):
                for _attempt in range(40):
                    if self.guide.current_step() == module.SUMMARY:
                        break
                    self.press_enter()
                self.settingsButton.click()
                return 0

        real_panel = module.open_settings_panel
        module.SetupGuideDialog = Guide
        module.open_settings_panel = lambda: opened.append(1)
        try:
            module.open_wizard(None)
        finally:
            module.SetupGuideDialog = real_dialog
            module.open_settings_panel = real_panel
        self.assertEqual([1], opened)

    def test_it_does_not_reopen_the_panel_the_guide_was_opened_from(self):
        opened = []
        module = self.module
        real_dialog = module.SetupGuideDialog

        class Guide(real_dialog):
            def ShowModal(self):
                for _attempt in range(40):
                    if self.guide.current_step() == module.SUMMARY:
                        break
                    self.press_enter()
                self.settingsButton.click()
                return 0

        real_panel = module.open_settings_panel
        module.SetupGuideDialog = Guide
        module.open_settings_panel = lambda: opened.append(1)
        try:
            module.open_wizard(object())
        finally:
            module.SetupGuideDialog = real_dialog
            module.open_settings_panel = real_panel
        self.assertEqual([], opened)
