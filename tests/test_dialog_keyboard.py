# -*- coding: UTF-8 -*-
"""Every control of the guide must be reachable from the keyboard alone.

A user could not reach the second answer of a question with the arrow keys: the
group was laid out as one row, so the natural Down key did nothing. These tests
walk every step of the guide and every control in it, the way a keyboard-only
user does.
"""

import unittest

import test_setup_wizard as guide_case


class TestEveryControlIsReachable(guide_case.GuideCase):
    def steps(self):
        return self.module.SetupGuide().steps()

    def walk_to(self, dialog, step):
        """Advance with the Next button: Enter would press whatever has focus."""
        for _attempt in range(40):
            if dialog.guide.current_step() == step:
                return
            dialog.nextButton.click()
        raise AssertionError("never reached %r" % (step,))

    def test_tabbing_visits_every_focusable_control_of_every_step(self):
        dialog = self.dialog()
        for step in self.steps():
            self.walk_to(dialog, step)
            focusable = set(dialog.focusables())
            seen = set()
            for _attempt in range(len(focusable) + 1):
                seen.add(self.h.runtime.focused_widget)
                dialog.press_tab()
            self.assertEqual(
                focusable,
                seen & focusable,
                "unreachable controls on %r: %r"
                % (step, [type(c).__name__ for c in focusable - seen]),
            )

    def test_the_arrows_reach_every_answer_of_every_question(self):
        dialog = self.dialog()
        for step in self.steps():
            if step in (self.module.WELCOME, self.module.SUMMARY):
                continue
            self.walk_to(dialog, step)
            count = len(dialog.guide.answers_for(step))
            for direction in (1, -1):
                reached = {dialog.choices.selection}
                for _attempt in range(count):
                    dialog.press_arrow(direction)
                    reached.add(dialog.choices.selection)
                self.assertEqual(
                    set(range(count)), reached,
                    "%r: %s arrow reached %r of %d answers"
                    % (step, "down" if direction == 1 else "up", reached, count),
                )

    def test_the_answers_are_one_per_line(self):
        # A single row put the answers side by side, where Up and Down do
        # nothing and the second one is easy to miss. The layout is what makes
        # that true, so the assertion is on the layout and on the key that
        # depends on it, not only on the constant the code passed: a group laid
        # out as one row answers Down with nothing.
        dialog = self.dialog()
        self.walk_to(dialog, "enable_audio_themes")
        import wx

        self.assertEqual(1, dialog.choices.major_dimension)
        self.assertTrue(
            dialog.choices.style & wx.RA_SPECIFY_COLS,
            "the answers must be laid out as one column",
        )
        self.assertEqual(
            1,
            dialog.choices.step_size(vertical=True),
            "one Down has to reach the answer below the current one",
        )
        before = dialog.choices.selection
        self.assertTrue(dialog.press_arrow(1), "Down did nothing inside the group")
        self.assertNotEqual(before, dialog.choices.selection, "Down did not move to the next answer")

    def test_every_button_on_a_step_is_shown_and_focusable(self):
        dialog = self.dialog()
        for step in self.steps():
            self.walk_to(dialog, step)
            for name in ("backButton", "nextButton", "doneButton",
                         "settingsButton", "cancelButton"):
                button = getattr(dialog, name)
                if button.shown:
                    self.assertTrue(button.FOCUSABLE, "%s on %r" % (name, step))


if __name__ == "__main__":
    unittest.main()
