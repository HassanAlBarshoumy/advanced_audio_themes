# -*- coding: UTF-8 -*-
"""NVDA's own Yes/No confirmation dialog, as NVDA actually builds it.

The harness had no model of this dialog at all, so every test that could have
touched the add-on install confirmation was testing nothing. What is modelled
here is taken from NVDA's own source, not from what a dialog usually does:

* ``gui/addonGui.py``, ``ConfirmAddonInstallDialog``: the buttons are
  "&About add-on...", "&Yes" (id ``wx.ID_YES``, ``SetDefault()``) and "&No"
  (id ``wx.ID_NO``, no default). Yes ends the dialog with ``wx.YES`` and No with
  ``wx.NO``, which is what the caller compares against.
* ``gui/addonStoreGui/controls/messageDialogs.py``,
  ``ErrorAddonInstallDialogWithYesNoButtons``: same two buttons, but **No**
  carries the default, so Enter dismisses instead of confirming. That is the
  shape used where the action would be destructive (removing or disabling an
  add-on).

Two things follow, and both are tested: "No" is a real, focusable control that
Tab reaches, and Enter presses the button that carries the default, which is
sometimes No.
"""


#: The four values NVDA compares against. Duplicated here on purpose: a test
#: that reads them from the code under test cannot catch the code comparing the
#: wrong pair.
YES = 2
NO = 8
ID_YES = 5103
ID_NO = 5104
ID_ABOUT = -1


class Button:
    """A focusable button in a dialog."""

    def __init__(self, label, identifier=None, default=False, result=None):
        self.label = label
        self.id = identifier
        self.default = default
        self.result = result

    def __repr__(self):
        return "Button(%r, id=%r, default=%r)" % (self.label, self.id, self.default)


class RadioGroup:
    """A radio group: the arrows move inside it, Tab moves out of it."""

    def __init__(self, options):
        self.options = list(options)
        self.selection = 0

    def label(self):
        return self.options[self.selection]

    def move(self, direction):
        if not self.options:
            return
        self.selection = (self.selection + direction) % len(self.options)


class ConfirmationDialog:
    """A modal Yes/No dialog with a real focus ring.

    ``default`` is the label of the button that carries ``SetDefault()``; Enter
    presses that one wherever the focus is, exactly as wx does.
    """

    def __init__(self, buttons, default_label, group=None):
        self.buttons = list(buttons)
        self.group = group
        self.focusables = ([group] if group is not None else []) + self.buttons
        default = [b for b in self.buttons if b.label == default_label]
        if len(default) != 1:
            raise ValueError("exactly one button must carry the default")
        self.default_button = default[0]
        self.focused = self.focusables[0]
        self.result = None
        self.modal = False

    # -- what a user can do ------------------------------------------------
    def show_modal(self):
        self.modal = True
        return self.result

    def tab(self):
        self._move(1)

    def shift_tab(self):
        self._move(-1)

    def _move(self, direction):
        index = self.focusables.index(self.focused)
        self.focused = self.focusables[(index + direction) % len(self.focusables)]

    def arrow(self, direction):
        """Up/Down inside a group; outside a group an arrow does nothing."""
        if isinstance(self.focused, RadioGroup):
            self.focused.move(direction)
            return True
        return False

    def enter(self):
        """Enter presses the default button, wherever the focus happens to be."""
        self.focused = self.default_button
        self.press(self.default_button)

    def press(self, button):
        self.result = button.result
        self.modal = False
        return self.result

    def escape(self):
        """Escape is "No" in both shapes: the dialog's dismiss result."""
        self.result = NO
        self.modal = False
        return self.result


def install_confirmation(group_options=None):
    """The add-on install confirmation, as gui/addonGui.py builds it."""
    buttons = [
        Button("&About add-on...", ID_ABOUT, result=None),
        Button("&Yes", ID_YES, default=True, result=YES),
        Button("&No", ID_NO, result=NO),
    ]
    group = RadioGroup(group_options) if group_options else None
    return ConfirmationDialog(buttons, default_label="&Yes", group=group)


def removal_confirmation(group_options=None):
    """The safety warning used before removing or disabling, where No is default."""
    buttons = [
        Button("&Yes", ID_YES, result=YES),
        Button("&No", ID_NO, default=True, result=NO),
    ]
    group = RadioGroup(group_options) if group_options else None
    return ConfirmationDialog(buttons, default_label="&No", group=group)
