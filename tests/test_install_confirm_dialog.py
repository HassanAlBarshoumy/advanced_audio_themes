# -*- coding: UTF-8 -*-
"""The add-on must not disturb NVDA's own install confirmation.

The dialog is NVDA's, not ours: ``gui.addonGui.ConfirmAddonInstallDialog`` lists
the add-on about to be installed and offers "Yes" and "No", and NVDA puts the
focus on Yes when it opens. A user reported that the first Tab reached Yes and
the second never reached No. The add-on installs a low-level keyboard hook, so
every one of those Tabs passes through our code.

The old tests could not see it: they answered with a function that returned a
constant, and there was no dialog with a focus to move. Here the keys go
through the real hook and land in a dialog that models NVDA's, so a Tab that is
swallowed leaves the focus where it was and the test says so.
"""

import unittest

import nvda_runtime as rt

TAB = 0x09
ENTER = 0x0D


class ConfirmDialogCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness(build_plugin=True, strict_widgets=True)
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.plugin._original_keyDownEvent = self.nvda_original
        self.passed = []
        self.dialog = rt.NvdaConfirmDialog()
        # NVDA opens the dialog with the focus on the list of add-ons.

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def nvda_original(self, vkCode, scanCode, extended, injected):
        """NVDA's own hook: it never swallows a key that is not a hotkey."""
        return True

    def press(self, vkCode):
        """One key press: through the add-on's hook, then into the dialog."""
        passed_on = self.plugin._new_keyDownEvent(vkCode, 0, False, False)
        # A key the hook swallows never reaches the dialog, which is the whole
        # point: the focus has to move only when the key was passed on.
        if passed_on:
            if vkCode == TAB:
                self.dialog.press_tab()
            elif vkCode == ENTER:
                self.dialog.press_enter()
        self.passed.append(passed_on)
        return passed_on

    def focused(self):
        return self.h.runtime.focused_widget


class TestTheFocusWalksTheDialog(ConfirmDialogCase):
    def test_the_dialog_starts_on_the_add_on_list(self):
        self.assertIs(self.dialog.addonList, self.focused())

    def test_the_second_tab_reaches_the_no_button(self):
        # The reported symptom, on a dialog that really moves its focus.
        self.press(TAB)
        self.assertIs(self.dialog.yesButton, self.focused(), "the first Tab must stay on Yes")
        self.press(TAB)
        self.assertIs(
            self.dialog.noButton,
            self.focused(),
            "the second Tab must reach No",
        )

    def test_enter_on_no_installs_nothing(self):
        self.press(TAB)
        self.press(TAB)
        self.assertIs(self.dialog.noButton, self.focused())
        self.press(ENTER)
        self.assertEqual(0, self.dialog.confirmed, "Enter on No must not confirm the install")
        self.assertEqual(1, self.dialog.cancelled)
        self.assertEqual(5104, self.dialog.modal_result)

    def test_enter_on_yes_confirms(self):
        # The other half: without this, the test above would pass for a dialog
        # that never confirms anything at all.
        self.press(ENTER)
        self.assertEqual(1, self.dialog.confirmed)
        self.assertEqual(5103, self.dialog.modal_result)


class TestTheHookKeepsItsHandsOff(ConfirmDialogCase):
    def test_every_tab_is_passed_on(self):
        for _press in range(3):
            self.press(TAB)
        self.assertEqual([True, True, True], self.passed)

    def test_the_addon_opens_no_dialog_of_its_own(self):
        self.press(TAB)
        self.press(TAB)
        self.assertEqual(
            [self.dialog],
            self.h.runtime.dialogs,
            "the add-on must not open a dialog while NVDA's confirmation is up",
        )

    def test_typing_sounds_do_not_eat_the_tab(self):
        # A hook that plays a sound inside itself is slow enough for Windows to
        # drop it; the sound has to be queued. The key must still pass on, and
        # the focus must still reach No.
        config = self.h.handler._cached_config
        config["typing_sounds"] = True
        config["typing_sounds_edit_only"] = False
        self.press(TAB)
        self.press(TAB)
        self.assertIs(self.dialog.noButton, self.focused())
        # Enter is one of the keys that carries a typing sound. It goes through
        # the hook only, so the dialog is not asked to press a button here.
        self.assertTrue(self.plugin._new_keyDownEvent(ENTER, 0, False, False))
        self.assertEqual([True, True], self.passed)
        self.assertEqual([], self.h.handler.typing_sounds, "the sound played inside the hook")
        self.h.runtime.flush_call_afters()
        self.assertEqual(1, len(self.h.handler.typing_sounds), "the sound was never queued")


if __name__ == "__main__":
    unittest.main()
