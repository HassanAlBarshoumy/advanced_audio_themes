# -*- coding: UTF-8 -*-
"""The conflict dialog names only an add-on whose code is inside this package.

A user's instruction after 10.23: no other installed add-on is mentioned at all,
and the ones that are named are the engines this package carries - proven from
the files, not from a list of names.  The dialog also has to be dismissable:
"Don't show this dialog again" is read whatever closed it.
"""

import importlib
import sys
import types
import unittest

import nvda_runtime
import support


class FakeAddon:
    def __init__(self, name):
        self.name = name
        self.removed = 0

    def requestRemove(self):
        self.removed += 1


class FakeWidget:
    def __init__(self, parent=None, *args, **kwargs):
        self.parent = parent
        self.args = args
        self.kwargs = kwargs
        self.destroyed = False

    def Destroy(self):
        self.destroyed = True
        return True


class FakeSizer:
    def __init__(self, orientation=None):
        self.orientation = orientation
        self.items = []

    def Add(self, *args, **kwargs):
        self.items.append((args, kwargs))
        return True


class FakeStaticText(FakeWidget):
    def __init__(self, parent=None, label="", **kwargs):
        super().__init__(parent, label=label, **kwargs)
        self.label = label


class FakeCheckBox(FakeWidget):
    def __init__(self, parent=None, label="", checked=False, **kwargs):
        super().__init__(parent, label=label, **kwargs)
        self.label = label
        self.checked = checked

    def IsChecked(self):
        return self.checked


class FakeButton(FakeWidget):
    def __init__(self, parent=None, identifier=None, label="", **kwargs):
        super().__init__(parent, identifier, label, **kwargs)
        self.identifier = identifier
        self.label = label


class FakeListView(FakeWidget):
    def __init__(self, parent=None, auto_check=False, **kwargs):
        super().__init__(parent, **kwargs)
        self.items = []
        self.checkboxes = False
        self.auto_check = auto_check

    def EnableCheckBoxes(self, enable=True):
        self.checkboxes = enable

    def InsertColumn(self, *args, **kwargs):
        return None

    def InsertItem(self, index, label):
        self.items.append(label)

    def GetItemCount(self):
        return len(self.items)

    def IsItemChecked(self, index):
        return bool(self.auto_check)


class FakeDialog(FakeWidget):
    def __init__(self, wx_module, parent=None, title="", **kwargs):
        super().__init__(parent, title=title, **kwargs)
        self.wx_module = wx_module
        self.title = title
        self.children = []
        self.shown = 0

    def SetSizer(self, sizer):
        self.sizer = sizer

    def SetSize(self, size):
        self.size = size

    def CenterOnScreen(self):
        return None

    def Raise(self):
        return None

    def ShowModal(self):
        self.shown += 1
        return self.wx_module.result

    def buttons(self):
        return [child for child in self.children if isinstance(child, FakeButton)]

    def checkboxes(self):
        return [child for child in self.children if isinstance(child, FakeCheckBox)]

    def lists(self):
        return [child for child in self.children if isinstance(child, FakeListView)]


class FakeWx(types.ModuleType):
    """The part of ``wx`` this dialog uses, and nothing that guesses."""

    VERTICAL = "vertical"
    HORIZONTAL = "horizontal"
    ALL = 1
    EXPAND = 2
    ALIGN_CENTER = 4
    LC_REPORT = 8
    LC_NO_HEADER = 16
    ID_OK = 5100
    ID_CANCEL = 5101
    OK = 4
    ICON_INFORMATION = 32

    def __init__(self):
        super().__init__("wx")
        self.dialogs = []
        self.message_boxes = []
        self.result = self.ID_CANCEL
        self.tick_dont_show = False
        self.check_items = False

    def BoxSizer(self, orientation=None):
        return FakeSizer(orientation)

    def Dialog(self, parent=None, title="", **kwargs):
        dialog = FakeDialog(self, parent, title, **kwargs)
        self.dialogs.append(dialog)
        return dialog

    def StaticText(self, parent=None, label="", **kwargs):
        widget = FakeStaticText(parent, label, **kwargs)
        parent.children.append(widget)
        return widget

    def CheckBox(self, parent=None, label="", **kwargs):
        widget = FakeCheckBox(parent, label, checked=self.tick_dont_show, **kwargs)
        parent.children.append(widget)
        return widget

    def Button(self, parent=None, identifier=None, label="", **kwargs):
        widget = FakeButton(parent, identifier, label, **kwargs)
        parent.children.append(widget)
        return widget

    def ListView(self, parent=None, **kwargs):
        widget = FakeListView(parent, auto_check=self.check_items, **kwargs)
        parent.children.append(widget)
        return widget

    def MessageBox(self, *args, **kwargs):
        self.message_boxes.append((args, kwargs))
        return self.OK


class ConflictDialogCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.handler = importlib.import_module("globalPlugins.audiothemes.handler")
        self.wx = FakeWx()
        self.gui = types.ModuleType("gui")
        self.gui.mainFrame = types.SimpleNamespace(
            prePopup=lambda: None, postPopup=lambda: None
        )
        for name, module in (("wx", self.wx), ("gui", self.gui)):
            saved = sys.modules.get(name)
            sys.modules[name] = module
            self.addCleanup(self._restore, name, saved)
        # The handler logs through its own module-level ``log``; the runtime's
        # logHandler stub never sees those calls, so a test that asserts "the
        # log says nothing about this add-on" has to read the handler's log.
        self.log = support.StubLog()
        self.handler.log = self.log

    def _restore(self, name, saved):
        if saved is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = saved

    def installed(self, *names):
        # The 10.3 runtime hands the add-on list out through the stubbed
        # addonHandler module, so it is patched there and put back afterwards.
        addons = [FakeAddon(name) for name in names]
        saved = self.handler.addonHandler.getAvailableAddons
        self.handler.addonHandler.getAvailableAddons = lambda: addons
        self.addCleanup(setattr, self.handler.addonHandler, "getAvailableAddons", saved)
        return addons

    def conf(self):
        return self.h.section()

    def dialog(self):
        self.assertEqual(1, len(self.wx.dialogs), "the dialog was not built")
        return self.wx.dialogs[0]

    def labels(self, dialog):
        return [button.label for button in dialog.buttons()]

    def test_a_bundled_add_on_is_offered_for_removal(self):
        addons = self.installed("browserNav")
        self.wx.result = self.wx.ID_OK
        self.wx.check_items = True
        self.handler.showPendingConflicts()
        self.assertIn("Remove selected", self.labels(self.dialog()))
        self.assertEqual(1, addons[0].removed)

    def test_an_add_on_this_package_does_not_carry_is_not_mentioned_at_all(self):
        for name in (
            "NVDAExtensionGlobalPlugin",
            "translate",
            "WorldVoice",
            "navSounds",
            "audiothemes",
            "audio_themes_NG",
            "instantTranslate",
        ):
            self.installed(name)
            self.handler.showPendingConflicts()
            self.assertEqual([], self.wx.dialogs, "%s was announced" % name)
            self.assertEqual([], self.wx.message_boxes, "%s was announced" % name)

    def test_nothing_is_written_to_the_log_about_an_add_on_we_do_not_carry(self):
        self.installed("NVDAExtensionGlobalPlugin", "translate", "WorldVoice")
        self.handler.showPendingConflicts()
        messages = [
            text
            for _level, text in self.log.messages
            if any(name in text for name in ("NVDAExtensionGlobalPlugin", "translate", "WorldVoice"))
        ]
        self.assertEqual([], messages, "the log named an add-on this package does not carry")

    def test_the_log_check_would_notice_a_named_add_on(self):
        # Without this, the assertion above passes on a log nobody writes to.
        self.log.warning("AudioThemes: Translate shares the speech functions")
        named = [text for _level, text in self.log.messages if "Translate" in text]
        self.assertEqual(1, len(named), "the log stub is not being written to")

    def test_the_gate_is_the_code_and_not_the_name(self):
        # The same installed name, with the engine taken out of the package:
        # nothing is announced.  This is what makes the list a proof.
        self.installed("browserNav")
        self.handler.bundled.carries = lambda *args, **kwargs: False
        self.handler.showPendingConflicts()
        self.assertEqual([], self.wx.dialogs)

    def test_dont_show_again_is_honoured_on_skip(self):
        self.installed("browserNav")
        self.wx.result = self.wx.ID_CANCEL
        self.wx.tick_dont_show = True
        self.handler.showPendingConflicts()
        dialog = self.dialog()
        self.assertTrue(
            [box for box in dialog.checkboxes() if box.checked],
            "the box was never ticked by the test",
        )
        self.assertIs(True, self.conf()["dont_show_conflicts"])

    def test_an_untouched_box_does_not_silence_the_dialog(self):
        self.installed("browserNav")
        self.wx.result = self.wx.ID_CANCEL
        self.handler.showPendingConflicts()
        self.assertNotIn("dont_show_conflicts", self.conf())

    def test_a_remembered_choice_keeps_the_dialog_away(self):
        self.installed("browserNav")
        self.conf()["dont_show_conflicts"] = True
        self.handler.showPendingConflicts()
        self.assertEqual([], self.wx.dialogs)

    def test_a_bundled_add_on_is_removed_and_a_kept_one_is_not(self):
        addons = self.installed("browserNav", "NVDAExtensionGlobalPlugin")
        self.wx.result = self.wx.ID_OK
        self.wx.check_items = True
        self.handler.showPendingConflicts()
        self.assertEqual(1, addons[0].removed)
        self.assertEqual(0, addons[1].removed, "an add-on we do not carry was offered for removal")

    def test_nothing_is_removed_when_the_user_skips(self):
        addons = self.installed("browserNav")
        self.wx.result = self.wx.ID_CANCEL
        self.wx.check_items = True
        self.handler.showPendingConflicts()
        self.assertEqual(0, addons[0].removed)


if __name__ == "__main__":
    unittest.main()
