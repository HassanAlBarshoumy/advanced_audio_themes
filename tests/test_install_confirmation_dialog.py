# -*- coding: UTF-8 -*-
"""NVDA's install confirmation dialog: real focus, two buttons, Tab between them.

The harness had no model of NVDA's own Yes/No dialog, so nothing tested what
happens between "Yes" and "No" on a real screen reader. The model itself lives
in ``nvda_dialogs.py`` and is grounded in NVDA's source; these are the
behavioural tests over it.
"""

import unittest

from nvda_dialogs import (
    ID_NO,
    ID_YES,
    NO,
    YES,
    RadioGroup,
    install_confirmation,
    removal_confirmation,
)


class TestTheDialogIsModelledAfterNvda(unittest.TestCase):
    def test_yes_and_no_are_two_separate_controls(self):
        dialog = install_confirmation()
        labels = [button.label for button in dialog.buttons]
        self.assertIn("&Yes", labels)
        self.assertIn("&No", labels)
        ids = {button.label: button.id for button in dialog.buttons}
        self.assertEqual(ID_YES, ids["&Yes"])
        self.assertEqual(ID_NO, ids["&No"])

    def test_the_install_dialog_defaults_to_yes(self):
        dialog = install_confirmation()
        self.assertEqual("&Yes", dialog.default_button.label)

    def test_the_removal_dialog_defaults_to_no(self):
        dialog = removal_confirmation()
        self.assertEqual("&No", dialog.default_button.label)


class TestTabReachesNo(unittest.TestCase):
    """The user's report: Tab lands on Yes and then stops."""

    def test_tab_from_yes_lands_on_no(self):
        dialog = install_confirmation()
        dialog.focused = [b for b in dialog.buttons if b.label == "&Yes"][0]
        dialog.tab()
        self.assertEqual("&No", dialog.focused.label)

    def test_tab_walks_the_whole_dialog_and_comes_back(self):
        dialog = install_confirmation()
        seen = [dialog.focused.label]
        for _step in range(len(dialog.focusables) - 1):
            dialog.tab()
            seen.append(dialog.focused.label)
        self.assertEqual(["&About add-on...", "&Yes", "&No"], seen)
        dialog.tab()
        self.assertEqual("&About add-on...", dialog.focused.label)

    def test_shift_tab_goes_back_the_other_way(self):
        dialog = install_confirmation()
        dialog.shift_tab()
        self.assertEqual("&No", dialog.focused.label)
        dialog.shift_tab()
        self.assertEqual("&Yes", dialog.focused.label)


class TestNoTakesFocusAndEnterRespectsTheDefault(unittest.TestCase):
    def test_no_can_take_focus_and_returns_no(self):
        dialog = install_confirmation()
        dialog.focused = [b for b in dialog.buttons if b.label == "&No"][0]
        self.assertEqual("&No", dialog.focused.label)
        self.assertEqual(NO, dialog.press(dialog.focused))

    def test_enter_on_the_install_dialog_confirms_the_install(self):
        # Grounded in NVDA: ConfirmAddonInstallDialog puts SetDefault on Yes.
        dialog = install_confirmation()
        dialog.enter()
        self.assertEqual(YES, dialog.result)

    def test_enter_on_the_removal_dialog_does_not_confirm_the_removal(self):
        # Grounded in NVDA: the safety warning puts SetDefault on No.
        dialog = removal_confirmation()
        dialog.enter()
        self.assertEqual(NO, dialog.result)
        self.assertNotEqual(YES, dialog.result)

    def test_enter_after_tabbing_to_no_still_presses_the_default(self):
        # wx presses the default wherever the focus is; this is why a user who
        # Tabbed to No and pressed Enter would still install.
        dialog = install_confirmation()
        dialog.tab()
        dialog.tab()
        self.assertEqual("&No", dialog.focused.label)
        dialog.enter()
        self.assertEqual(YES, dialog.result)

    def test_escape_is_no(self):
        dialog = install_confirmation()
        self.assertEqual(NO, dialog.escape())


class TestTheArrowsStayInsideAGroup(unittest.TestCase):
    def test_down_moves_within_the_group_and_tab_leaves_it(self):
        dialog = install_confirmation(group_options=["First", "Second"])
        self.assertIsInstance(dialog.focused, RadioGroup)
        dialog.arrow(1)
        self.assertEqual("Second", dialog.focused.label())
        dialog.tab()
        self.assertEqual("&About add-on...", dialog.focused.label)
        self.assertFalse(dialog.arrow(1))

    def test_up_wraps_inside_the_group(self):
        dialog = install_confirmation(group_options=["First", "Second"])
        dialog.arrow(-1)
        self.assertEqual("Second", dialog.focused.label())


class TestTheResultValuesAreTheOnesNvdaCompares(unittest.TestCase):
    """A dialog ends with wx.YES (2); a message box returns wx.YES (2) too.

    wx.ID_YES (5103) is the *button id*, not the dialog result. Comparing a
    result to the button id is the defect this file exists to make impossible
    to hide.
    """

    def test_the_two_number_pairs_are_different(self):
        self.assertEqual(2, YES)
        self.assertEqual(8, NO)
        self.assertEqual(5103, ID_YES)
        self.assertEqual(5104, ID_NO)
        self.assertNotEqual(YES, ID_YES)
        self.assertNotEqual(NO, ID_NO)

    def test_the_modelled_dialog_returns_the_value_nvda_compares(self):
        dialog = install_confirmation()
        dialog.enter()
        self.assertEqual(YES, dialog.result)
        self.assertNotEqual(ID_YES, dialog.result)


if __name__ == "__main__":
    unittest.main()
