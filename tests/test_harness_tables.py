# -*- coding: UTF-8 -*-
"""The harness's tables are NVDA's and wx's, not invented.

Two kinds of invented value used to make a broken test pass: a role or a state
the harness made up on demand, and a wx constant it made up as an integer. Both
tables are real now, and these tests hold them there.
"""

import ast
import os
import re
import unittest

import nvda_constants
import nvda_runtime as rt
import nvda_wx_constants
import support


def addon_wx_constants():
    """Every ``wx.NAME`` the add-on reads, comments left out."""
    names = {}
    for path in support.python_files():
        if "globalPlugins" not in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "wx"
                and node.attr.isupper()
            ):
                names.setdefault(node.attr, set()).add(str(path.relative_to(support.ROOT)))
    return names


class WxConstantCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.wx = cls.h.runtime.modules["wx"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_every_constant_the_add_on_reads_is_one_wx_has(self):
        unknown = {
            name: sorted(files)
            for name, files in addon_wx_constants().items()
            if name not in nvda_wx_constants.CONSTANTS
            and name not in nvda_wx_constants.EVENT_TYPES
        }
        self.assertEqual(
            {},
            unknown,
            "wx names the add-on reads that wx does not define:\n"
            + "\n".join("%s (%s)" % (name, ", ".join(files)) for name, files in unknown.items()),
        )

    def test_event_types_are_distinct_tokens(self):
        button = self.wx.EVT_BUTTON
        self.assertIs(button, self.wx.EVT_BUTTON)
        self.assertIsNot(button, self.wx.EVT_MENU)
        self.assertIn("EVT_BUTTON", nvda_wx_constants.EVENT_TYPES)

    def test_an_event_wx_does_not_have_raises(self):
        with self.assertRaises(AttributeError):
            _ = self.wx.EVT_NOT_A_REAL_EVENT

    def test_a_constant_wx_does_not_have_raises(self):
        with self.assertRaises(AttributeError):
            _ = self.wx.LC_REPORTT

    def test_the_values_the_harness_used_to_invent(self):
        # Four constants were written by hand and four of them were wrong.
        # Each number below is the line in the wxWidgets header that defines it.
        self.assertEqual(0x800, self.wx.ICON_INFORMATION)   # defs.h
        self.assertEqual(0x400, self.wx.ICON_QUESTION)      # defs.h
        self.assertEqual(0x2, self.wx.PD_APP_MODAL)         # progressdlg.h
        self.assertEqual(0x80000000, self.wx.CANCEL_DEFAULT)  # defs.h
        self.assertEqual(0x10, self.wx.CANCEL)              # defs.h

    def test_the_values_come_from_the_headers(self):
        # 0x0080 in wxWidgets' defs.h: a value the harness used to make up.
        self.assertEqual(0x0080, self.wx.NO_DEFAULT)
        # A radio-box layout flag is a number the code can or into a style.
        self.assertIsInstance(self.wx.RA_SPECIFY_COLS, int)
        self.assertNotEqual(0, self.wx.RA_SPECIFY_COLS)


class WidgetStrictnessCase(unittest.TestCase):
    """A fake widget answers wx's members and nothing else.

    It used to answer every name with a stand-in, which made a call to a method
    the real control does not have pass, and a radio box rebuilt with ``Set()``
    shipped that way. Without this test, putting the catch-all back changes no
    result anywhere in the suite.
    """

    def test_an_undocumented_member_raises(self):
        widget = rt.FakeWidget()
        with self.assertRaises(AttributeError):
            widget.NoSuchMethod()
        with self.assertRaises(AttributeError):
            widget.EnableTheThing()

    def test_the_documented_members_answer(self):
        widget = rt.FakeWidget()
        self.assertTrue(widget.Enable(False))
        self.assertFalse(widget.enabled)
        widget.SetSizer("sizer")
        self.assertEqual("sizer", widget.GetSizer())

    def test_the_parent_is_the_first_argument(self):
        parent = rt.FakeWidget()
        child = rt.FakeWidget(parent)
        self.assertIs(parent, child.GetParent())


class StandInCase(unittest.TestCase):
    """The four stand-ins that answered every name now answer their own.

    ``gui.mainFrame``, ``nvwave.WavePlayer``, ``ctypes.windll`` and
    ``NVDAObjects.api`` each hid a real call behind a stand-in: a tray item that
    was never appended, a wave that was never fed, a Windows function that does
    not exist.
    """

    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.runtime = cls.h.runtime
        cls.gui = cls.runtime.modules["gui"][0]
        cls.nvwave = cls.runtime.modules["nvwave"][0]
        cls.nvda_objects = cls.runtime.modules["NVDAObjects"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_the_tray_menu_records_what_is_appended_and_removed(self):
        tray = self.gui.mainFrame.sysTrayIcon
        item = tray.menu.Append(1, "Audio Themes Studio")
        checked = tray.menu.AppendCheckItem(2, "Enable Audio Themes")
        checked.Check(True)
        self.assertEqual(["Audio Themes Studio", "Enable Audio Themes"], tray.menu.labels())
        self.assertTrue(checked.IsChecked())
        tray.menu.Remove(item)
        self.assertEqual(["Enable Audio Themes"], tray.menu.labels())

    def test_the_main_frame_records_its_popups_and_its_dialog(self):
        frame = self.gui.mainFrame
        before = len(self.runtime.settings_dialog_calls)
        frame.popupSettingsDialog("panel")
        frame.prePopup()
        frame.postPopup()
        self.assertEqual(before + 1, len(self.runtime.settings_dialog_calls))
        self.assertEqual(1, frame.pre_popups)
        self.assertEqual(1, frame.post_popups)
        self.assertIsInstance(frame.Handle, int)

    def test_the_wave_player_records_what_it_was_fed(self):
        player = self.nvwave.WavePlayer(
            channels=2,
            samplesPerSec=44100,
            bitsPerSample=16,
            purpose=self.nvwave.AudioPurpose.SOUNDS,
        )
        player.feed(b"12345")
        player.idle()
        player.stop()
        self.assertEqual([5], player.fed)
        self.assertEqual(1, player.idles)
        self.assertEqual(1, player.stops)
        self.assertIsNot(
            self.nvwave.AudioPurpose.SPEECH, self.nvwave.AudioPurpose.SOUNDS
        )

    def test_a_windows_call_the_add_on_makes_is_recorded(self):
        import ctypes

        ctypes.windll.kernel32.GetSystemPowerStatus(None)
        self.assertIn(
            ("kernel32", "GetSystemPowerStatus"),
            [(dll, name) for dll, name, _args, _kwargs in self.runtime.windll_calls],
        )

    def test_a_windows_function_the_add_on_never_calls_raises(self):
        import ctypes

        with self.assertRaises(AttributeError):
            _ = ctypes.windll.kernel32.FormatHardDrive
        with self.assertRaises(AttributeError):
            _ = ctypes.windll.no_such_dll

    def test_the_desktop_object_is_the_one_the_test_set(self):
        self.assertIs(self.runtime.desktop, self.nvda_objects.api.getDesktopObject())


class TextPositionCase(unittest.TestCase):
    """The text positions are NVDA's strings, not numbers the harness chose."""

    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.text_infos = cls.h.runtime.modules["textInfos"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_the_installed_module_carries_nvdas_values(self):
        # the harness has to install these, not just own a table of them
        self.assertEqual("caret", self.text_infos.POSITION_CARET)
        self.assertEqual("first", self.text_infos.POSITION_FIRST)
        self.assertEqual("last", self.text_infos.POSITION_LAST)
        self.assertEqual("selection", self.text_infos.POSITION_SELECTION)

    def test_the_indent_tone_pitch_is_nvdas(self):
        # 220, from NVDA's speech/speech.py. The harness carried 440, which is
        # an octave above what NVDA plays.
        self.assertEqual(220, self.text_infos.__class__ and nvda_constants.IDT_BASE_FREQUENCY)
        speech = self.h.runtime.modules["speech"][0]
        self.assertEqual(220, speech.IDT_BASE_FREQUENCY)

    def test_the_units_are_nvdas_and_nothing_else(self):
        self.assertEqual("line", self.text_infos.UNIT_LINE)
        self.assertEqual("paragraph", self.text_infos.UNIT_PARAGRAPH)
        self.assertEqual(
            {"UNIT_CHARACTER", "UNIT_WORD", "UNIT_LINE", "UNIT_SENTENCE", "UNIT_PARAGRAPH"},
            set(nvda_constants.UNITS),
        )
        # the module answers any name (it is a stand-in), so look at what the
        # harness actually set rather than at hasattr
        self.assertNotIn("UNIT_ALL", vars(self.text_infos))

    def test_the_positions_are_nvdas_strings(self):
        self.assertEqual("caret", nvda_constants.POSITIONS["POSITION_CARET"])
        self.assertEqual("first", nvda_constants.POSITIONS["POSITION_FIRST"])
        self.assertEqual("last", nvda_constants.POSITIONS["POSITION_LAST"])
        self.assertEqual(
            "selection", nvda_constants.POSITIONS["POSITION_SELECTION"]
        )
        for value in nvda_constants.POSITIONS.values():
            self.assertIsInstance(value, str)


class RealApiCase(unittest.TestCase):
    """The NVDA and wx APIs the add-on leans on are objects, not stand-ins."""

    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.runtime = cls.h.runtime
        cls.speech = cls.runtime.modules["speech"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_a_speech_extension_point_keeps_and_fires_its_handlers(self):
        point = self.speech.manager.pre_synthSpeak
        seen = []
        def handler(**kwargs):
            seen.append(kwargs)
        point.register(handler)
        self.assertEqual([handler], point.handlers)
        point.notify(what="text")
        self.assertEqual([{"what": "text"}], seen)
        point.unregister(handler)
        self.assertEqual([], point.handlers)

    def test_the_current_language_is_a_function(self):
        self.runtime.language = "ar"
        self.assertEqual("ar", self.speech.getCurrentLanguage())
        self.runtime.language = "en"

    def test_the_pitch_command_has_nvdas_rules(self):
        command = rt.PitchCommand(multiplier=1.5)
        self.assertEqual(1.5, command.multiplier)
        self.assertFalse(command.isDefault)
        self.assertEqual(rt.PitchCommand(offset=10), rt.PitchCommand(offset=10))
        self.assertNotEqual(rt.PitchCommand(offset=10), rt.PitchCommand(offset=20))
        with self.assertRaises(ValueError):
            rt.PitchCommand(offset=10, multiplier=2)

    def test_the_gauge_and_the_list_view_record_their_state(self):
        wx = self.runtime.modules["wx"][0]
        gauge = wx.Gauge(None, -1)
        gauge.SetRange(100)
        gauge.SetValue(42)
        gauge.Pulse()
        self.assertEqual(42, gauge.GetValue())
        self.assertEqual(100, gauge.range)
        self.assertEqual(1, gauge.pulsed)
        view = wx.ListView(None, -1)
        view.EnableCheckBoxes(True)
        self.assertTrue(view.checkboxes)
        self.assertEqual(0, view.GetItemCount())

    def test_new_id_hands_out_different_ids(self):
        wx = self.runtime.modules["wx"][0]
        first = wx.NewId()
        second = wx.NewId()
        self.assertNotEqual(first, second)


class RoleValueCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.handler_module = __import__(
            "importlib"
        ).import_module("globalPlugins.audiothemes.handler")
        cls.control = cls.h.runtime.modules["controlTypes"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_the_add_on_indexes_its_sounds_by_nvdas_role_values(self):
        for name in ("button", "heading", "link", "listitem", "editabletext"):
            member = getattr(self.control.Role, name.upper())
            self.assertEqual(name, self.handler_module.role_int_to_name[member.value])
            self.assertEqual(member.value, self.handler_module.role_name_to_int[name])

    def test_no_test_writes_a_role_number_by_hand(self):
        # A number in a test is a role the harness invented, and it goes stale
        # the moment the table is real. This looks for the shape that was
        # there: role_int_to_name[10] = ...
        offenders = []
        for name in os.listdir(support.ROOT / "tests"):
            if not (name.startswith("test_") and name.endswith(".py")):
                continue
            if name == os.path.basename(__file__):
                continue
            text = (support.ROOT / "tests" / name).read_text(encoding="utf-8")
            for match in re.finditer(r"role_(?:int_to_name|name_to_int)\[\s*(\d+)\s*\]", text):
                offenders.append("%s: %s" % (name, match.group(0)))
        self.assertEqual([], offenders, "role numbers written by hand:\n" + "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
