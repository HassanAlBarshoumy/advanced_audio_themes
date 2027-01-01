# -*- coding: UTF-8 -*-
"""A small fake NVDA runtime, enough to *run* the add-on's entry points.

``nvda_stubs`` replaces every NVDA module with a stand-in that answers any
attribute access. That is enough to import a module, and it is why the suite
can already catch a load-time failure. It is not enough to call anything: the
stand-in ``scriptHandler.script`` returns another stand-in, so every
``@script(...)`` function in the add-on becomes a stand-in instead of a
function, and nothing that needs a real value back (a config section, the
focused object, the settings dialog list) can work.

This module keeps the permissive stand-ins for everything the tests do not
care about, and replaces the handful of NVDA modules the entry points really
talk to with small honest fakes:

* ``scriptHandler`` -- the ``@script`` decorator keeps the function and records
  its metadata, plus the repeat count NVDA keeps for a held key.
* ``globalPluginHandler`` -- a ``GlobalPlugin`` base with a real gesture map,
  so ``bindGesture``/``removeGestureBinding``/``getScript`` behave.
* ``config`` -- a config object with sections, a ``spec`` and the default from
  the spec, so ``conf_bool``/``conf_toggle`` see the same values NVDA would
  give them.
* ``controlTypes`` -- real role and state members with stable identity and a
  ``displayString``.
* ``wx`` -- timers, ``CallAfter``/``CallLater`` and the dialogs, all recorded
  instead of shown, with explicit ``flush_*`` helpers so a test can run the
  deferred work when it wants to.
* ``api``, ``ui``, ``tones``, ``speech``, ``gui``, ``keyboardHandler``,
  ``winInputHook`` -- the objects the scripts read and the effects they
  produce, recorded in lists a test can assert on.

Nothing here tries to emulate Windows, COM or audio. A test that needs one of
those supplies its own fake for that call.
"""

from __future__ import annotations

import builtins
import contextlib
import ctypes
import os
import re
import sys
import threading
import types
from enum import Enum, auto
from typing import ClassVar

import entry_point_trace
import nvda_constants
import nvda_control_types
import nvda_wx_constants
import nvda_stubs

Stub = nvda_stubs.Stub


# --------------------------------------------------------------------------
# script layer
# --------------------------------------------------------------------------


class Gesture:
    """What ``inputCore.InputGesture`` looks like to a script."""

    def __init__(self, name="kb:a"):
        self.name = name
        self.normalizedIdentifiers = [normalize(name)]
        self.scriptableObject = None
        self.sent = 0
        self.sent_count = 0

    @classmethod
    def fromName(cls, name):
        return cls(name)

    def send(self):
        self.sent += 1

    def __repr__(self):
        return "<gesture %s>" % self.name


def normalize(identifier):
    """Same normalisation NVDA applies: the identifier is case-insensitive."""
    return str(identifier).strip().lower()


_repeat_count = 0


def set_repeat_count(value):
    """Set what ``scriptHandler.getLastScriptRepeatCount`` returns."""
    global _repeat_count
    _repeat_count = int(value)


def get_repeat_count():
    return _repeat_count


def script(*args, **kwargs):
    """NVDA's ``@script`` decorator: keep the function, record the metadata."""
    def decorate(func):
        func._gestures = list(kwargs.get("gestures") or [])
        func._description = kwargs.get("description")
        func._category = kwargs.get("category")
        func._is_script = True
        return entry_point_trace.record_script(func)

    if len(args) == 1 and callable(args[0]) and not kwargs:
        return decorate(args[0])
    return decorate


class GlobalPluginBase:
    """``globalPluginHandler.GlobalPlugin`` with a working gesture map."""

    scriptCategory = None

    def __init__(self, *args, **kwargs):
        self._gesture_map = {}

    def bindGesture(self, gestureIdentifier, scriptName):
        self._gesture_map[normalize(gestureIdentifier)] = scriptName

    def bindGestures(self, gestures):
        for identifier, scriptName in dict(gestures).items():
            self.bindGesture(identifier, scriptName)

    def removeGestureBinding(self, gestureIdentifier):
        key = normalize(gestureIdentifier)
        if key not in self._gesture_map:
            raise LookupError(gestureIdentifier)
        del self._gesture_map[key]

    def clearGestureBindings(self):
        self._gesture_map.clear()

    def getScript(self, gesture):
        name = self._gesture_map.get(normalize(getattr(gesture, "name", "")))
        if name is None:
            return None
        return getattr(self, "script_" + name, None)

    def terminate(self):
        self.clearGestureBindings()


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------

_SPEC_RE = re.compile(r"^(?P<type>[a-zA-Z]+)\s*\(\s*(?P<body>.*)\)\s*$", re.S)
_DEFAULT_RE = re.compile(r"default\s*=\s*(?P<value>.*?)(?:,\s*\w+\s*=|$)", re.S)


def spec_default(spec):
    """Return the default from one configobj spec string, or None."""
    match = _SPEC_RE.match(spec.strip())
    if match is None:
        return None
    kind = match.group("type").lower()
    body = match.group("body")
    found = _DEFAULT_RE.search(body)
    if found is None:
        return None
    raw = found.group("value").strip().rstrip(",")
    if kind == "boolean":
        return raw.strip().lower() in ("true", "1", "yes", "on")
    if kind == "integer":
        try:
            return int(raw)
        except ValueError:
            return 0
    if kind == "float":
        try:
            return float(raw)
        except ValueError:
            return 0.0
    # string / string_list / anything else
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


# The NVDA core sections the add-on reads. Defaults mirror NVDA's own
# confspec, so a script sees the same values it would see in NVDA.
CORE_SPEC = {
    "audio": {"outputDevice": 'string(default="")'},
    "speech": {
        "outputDevice": 'string(default="")',
        "symbolLevel": "integer(default=100)",
    },
    "virtualBuffers": {
        "autoFocusFocusableElements": "boolean(default=True)",
        "autoPassThroughOnFocusChange": "boolean(default=False)",
    },
    "documentFormatting": {
        "reportFontName": "boolean(default=False)",
        "reportFontSize": "boolean(default=False)",
        "reportFontAttributes": "boolean(default=False)",
        "reportColor": "boolean(default=False)",
        "reportRevisions": "boolean(default=False)",
        "reportEmphasis": "boolean(default=False)",
        "reportStyle": "boolean(default=False)",
        "reportAlignment": "boolean(default=False)",
    },
}


class Section(dict):
    """One ``[section]`` of nvda.ini."""

    def __init__(self, name, spec=None):
        super().__init__()
        self.name = name
        self.spec = spec

    def __missing__(self, key):
        if self.spec and key in self.spec:
            value = spec_default(self.spec[key])
            self[key] = value
            return value
        raise KeyError(key)


class Conf:
    """``config.conf`` with sections created from the registered spec."""

    def __init__(self):
        self.spec = {}
        self._sections = {}
        self.saved = 0

    def __getitem__(self, name):
        if name not in self._sections:
            self._sections[name] = Section(name, self.spec.get(name))
        return self._sections[name]

    def __setitem__(self, name, value):
        self._sections[name] = value

    def __contains__(self, name):
        return name in self._sections or name in self.spec

    def get(self, name, default=None):
        try:
            return self[name]
        except KeyError:
            return default

    def save(self):
        self.saved += 1

    def reset(self):
        self._sections.clear()


# --------------------------------------------------------------------------
# controlTypes
# --------------------------------------------------------------------------


class Member(int):
    """One ``controlTypes.Role``/``State`` member: its value and its label.

    An int, because NVDA's enums are ``IntEnum``: the add-on does arithmetic on
    them (``state + STATE_OFFSET``) and uses them as dict keys.
    """

    def __new__(cls, group, name=None, value=None, label=None):
        if value is None:
            # copy.copy and pickle rebuild a member from its value alone; the
            # copy only has to be the same int, so the name can be the number.
            value = int(group)
            group, name = "?", None
        self = super().__new__(cls, value)
        self.group = group
        self.name = name if name is not None else str(value)
        self.value = value
        self.displayString = label if label is not None else self.name.lower()
        return self

    def __repr__(self):
        return "%s.%s" % (self.group, self.name)


class MemberSet:
    """A ``controlTypes`` enum, from the names NVDA really has.

    It used to invent a member the moment a name was read, so
    ``controlTypes.Role.BUTTONN`` was a working member with a made-up value and
    a made-up label: a typo in the add-on could never fail a test. The names now
    come from ``nvda_control_types``, which is copied from NVDA's source, and a
    name that is not there raises the way the real enum does.
    """

    def __init__(self, group, table):
        self.group = group
        self._table = dict(table)
        self._members = {
            name: Member(group, name, value, label)
            for name, (value, label) in self._table.items()
        }

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self._members[name]
        except KeyError:
            raise AttributeError(
                "%s has no member %r (NVDA's own names are in nvda_control_types)"
                % (self.group, name)
            ) from None

    def __iter__(self):
        return iter(sorted(self._members.values(), key=lambda member: member.value))

    def __contains__(self, member):
        return member in self._members.values()

    def labels(self):
        """``{member: label}``, the way NVDA publishes ``roleLabels``."""
        return {member: member.displayString for member in self._members.values()}


# --------------------------------------------------------------------------
# wx
# --------------------------------------------------------------------------


class FakeCallLater:
    def __init__(self, owner, milliseconds, func, *args, **kwargs):
        self.owner = owner
        self.milliseconds = milliseconds
        self.func = func
        self.args = args
        self.kwargs = kwargs
        self.stopped = False
        self.fired = 0
        owner.call_laters.append(self)

    def Stop(self):
        self.stopped = True

    def Start(self, milliseconds=None, oneShot=False):
        self.stopped = False

    def IsRunning(self):
        return not self.stopped

    def fire(self):
        if self.stopped:
            return
        self.fired += 1
        self.func(*self.args, **self.kwargs)


class FakeTimer:
    def __init__(self, *args, **kwargs):
        self.running = False
        self.bound = []
        self.interval = None

    def Bind(self, event, handler):
        self.bound.append((event, handler))

    def Start(self, interval=None, oneShot=False):
        self.running = True
        self.interval = interval

    def Stop(self):
        self.running = False

    def IsRunning(self):
        return self.running


class FakeMenuItem:
    """A menu item the add-on can remove again, so a test can see it go."""

    def __init__(self, menu, item_id, label, help_text=""):
        self.menu = menu
        self.id = item_id
        self.label = label
        self.help = help_text
        self.checked = False
        self.checkable = False

    def Check(self, check=True):
        self.checked = bool(check)
        return None

    def IsChecked(self):
        return self.checked

    def __repr__(self):
        return "FakeMenuItem(%r)" % (self.label,)


class FakeMenu:
    """``gui.mainFrame.sysTrayIcon.menu``: records what was appended and removed."""

    def __init__(self):
        self.items = []

    def Append(self, item_id, label, help_text=""):
        item = FakeMenuItem(self, item_id, label, help_text)
        self.items.append(item)
        return item

    def AppendCheckItem(self, item_id, label, help_text=""):
        item = self.Append(item_id, label, help_text)
        item.checkable = True
        return item

    def Remove(self, item):
        if item in self.items:
            self.items.remove(item)
        return True

    def GetMenuItemCount(self):
        return len(self.items)

    def labels(self):
        return [item.label for item in self.items]


class FakeEventType:
    """A wx event type: wx makes these objects, so the harness makes one too.

    Two different event names must never compare equal, which a shared
    stand-in or an invented integer would let them do.
    """

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return "wx.%s" % self.name

    def __eq__(self, other):
        return self is other

    def __hash__(self):
        return id(self)


class FakeWidget:
    """Base for the widgets a test may ``isinstance`` against."""

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        # wx passes the parent first; GetParent() has to answer with it, or a
        # handler that lays the parent out after a change gets None.
        self.parent = args[0] if args else kwargs.get("parent")
        self.shown = False
        self.destroyed = False

    def Show(self, show=True):
        self.shown = show
        return True

    def Hide(self):
        self.shown = False

    def Destroy(self):
        self.destroyed = True
        return True

    def Bind(self, *args, **kwargs):
        return None

    def SetSizer(self, sizer):
        self.sizer = sizer

    def SetSizerAndFit(self, sizer):
        self.sizer = sizer
        return (0, 0)

    def GetSizer(self):
        return getattr(self, "sizer", None)

    def Layout(self):
        return None

    def Fit(self, *args, **kwargs):
        return None

    def FitInside(self, *args, **kwargs):
        return None

    def Add(self, *args, **kwargs):
        return None

    def AddStretchSpacer(self, *args, **kwargs):
        return None

    def AddSpacer(self, *args, **kwargs):
        return None

    def Freeze(self):
        return None

    def Thaw(self):
        return None

    def SetFocus(self):
        return None

    def GetParent(self):
        return getattr(self, "parent", None)

    def SetName(self, name):
        self.name = name

    def ShowModal(self):
        return 0

    def __getattr__(self, name):
        # A widget answers the members wx documents, and nothing else. It used
        # to answer any name with a stand-in, so a call to a method the real
        # control does not have passed every test that touched it (that is how a
        # radio box rebuilt with Set() shipped).
        if name.startswith("__"):
            raise AttributeError(name)
        raise AttributeError(
            "%s has no attribute %r: the fake widgets answer only what wx "
            "documents, and a name missing here is a name wx does not have"
            % (type(self).__name__, name)
        )

    # -- the rest of the surface wx documents ------------------------------
    def Enable(self, enable=True):
        self.enabled = enable
        return True

    def Disable(self):
        return self.Enable(False)

    def SetLabel(self, label):
        self.label = label

    def GetLabel(self):
        return getattr(self, "label", "")

    def SetMinSize(self, size):
        self.min_size = tuple(size)

    def SetMaxSize(self, size):
        self.max_size = tuple(size)

    def GetMaxSize(self):
        return getattr(self, "max_size", (-1, -1))

    def SetScrollRate(self, xstep, ystep):
        self.scroll_rate = (xstep, ystep)

    def GetScrollRate(self):
        return getattr(self, "scroll_rate", (0, 0))

    def Pulse(self):
        self.pulses = getattr(self, "pulses", 0) + 1
        return True

    def Raise(self):
        self.raised = getattr(self, "raised", 0) + 1
        return True

    def Center(self, direction=0):
        return True

    def CentreOnParent(self):
        return True

    def CentreOnScreen(self):
        return True

    def CenterOnScreen(self, direction=0):
        return True

    def SetToolTip(self, tip):
        self.tooltip = tip

    def SetDefault(self):
        self.is_default = True

    def SetStringSelection(self, text):
        self.selection_text = text

    def Append(self, item, data=None):
        self.items = getattr(self, "items", [])
        self.items.append(item)
        self.item_data = getattr(self, "item_data", {})
        self.item_data[len(self.items) - 1] = data
        return len(self.items) - 1

    def InsertItem(self, index, label):
        self.items = getattr(self, "items", [])
        self.items.insert(index, label)
        return index

    def InsertColumn(self, index, heading, width=-1):
        self.columns = getattr(self, "columns", [])
        self.columns.append((index, heading, width))
        return index

    def DeleteAllItems(self):
        self.items = []

    def GetItemCount(self):
        return len(getattr(self, "items", []))

    def GetClientData(self, index):
        return getattr(self, "item_data", {}).get(index)

    def SetItem(self, index, column, label=None):
        # wx.ListCtrl.SetItem(row, column, label); the plain item setter takes
        # only the label, so a call with two arguments sets the whole row.
        if label is None:
            self.items = getattr(self, "items", [])
            self.items[index] = column
            return True
        self.cells = getattr(self, "cells", {})
        self.cells[(index, column)] = label
        return True

    def SetItemData(self, index, data):
        self.item_data = getattr(self, "item_data", {})
        self.item_data[index] = data

    def Clear(self):
        self.items = []
        self.value = ""

    def Set(self, value):
        self.value = value

    def AppendColumn(self, heading, format=0, width=-1):
        self.columns = getattr(self, "columns", [])
        self.columns.append((len(self.columns), heading, width))
        return len(self.columns) - 1

    def SetColumnWidth(self, column, width):
        self.column_widths = getattr(self, "column_widths", {})
        self.column_widths[column] = width

    def GetColumnWidth(self, column):
        return getattr(self, "column_widths", {}).get(column, -1)

    def SetInsertionPoint(self, position):
        self.insertion_point = position

    def GetInsertionPoint(self):
        return getattr(self, "insertion_point", 0)

    def GetLineText(self, line):
        return getattr(self, "lines", [""])[line] if getattr(self, "lines", []) else ""

    def WriteText(self, text):
        self.value = getattr(self, "value", "") + text

    def SetEditable(self, editable=True):
        self.editable = editable

    def SetForegroundColour(self, colour):
        self.foreground = colour
        return True

    def SetBackgroundColour(self, colour):
        self.background = colour
        return True

    def SetFont(self, font):
        self.font = font
        return True

    def GetFont(self):
        return getattr(self, "font", None)

    def SetHelpText(self, text):
        self.help_text = text

    def SetWindowStyle(self, style):
        self.style = style

    def GetWindowStyleFlag(self):
        return getattr(self, "style", 0)

    def SetDoubleBuffered(self, buffered):
        return True

    def GetTextExtent(self, text):
        return (len(text) * 7, 14)

    def ClientToScreen(self, point):
        return point

    def ScreenToClient(self, point):
        return point

    def Refresh(self, *args, **kwargs):
        return None

    def Update(self):
        return None

    def InvalidateBestSize(self):
        return None

    def IsEnabled(self):
        return getattr(self, "enabled", True)

    def GetId(self):
        return getattr(self, "id", -1)

    def DestroyChildren(self):
        return True

    def AddMany(self, items):
        self.sizer_items = getattr(self, "sizer_items", [])
        self.sizer_items.extend(items)
        return None

    def Detach(self, window):
        items = getattr(self, "sizer_items", [])
        if window in [entry[0] if isinstance(entry, tuple) else entry for entry in items]:
            return True
        return False

    def AddPage(self, page, text, select=False, imageId=-1):
        self.pages = getattr(self, "pages", [])
        self.pages.append((page, text))
        return len(self.pages) - 1

    def GetPageCount(self):
        return len(getattr(self, "pages", []))

    def GetPageText(self, index):
        return getattr(self, "pages", [])[index][1]

    def SetCheckedItems(self, indexes):
        self.checked = list(indexes)

    def GetCheckedItems(self):
        return list(getattr(self, "checked", []))

    def SetValue(self, value):
        self.value = value

    def GetValue(self):
        return self.__dict__.get("value", 0)

    def GetSelection(self):
        return self.__dict__.get("selection", 0)

    def SetSelection(self, index):
        self.selection = index

    def GetStringSelection(self):
        return self.__dict__.get("selection_text", "")

    def IsChecked(self):
        return bool(self.__dict__.get("value", False))

    def GetText(self):
        return self.__dict__.get("text", "")


class FakeNotebook(FakeWidget):
    """``wx.Notebook`` with pages: the settings dialog builds one and three of
    its tabs replace an empty page with a real one after the switch, so the
    fake has to answer with the page it holds."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.pages = []
        self.selection = 0

    def AddPage(self, page, text="", select=False):
        self.pages.append((page, text))
        return True

    def InsertPage(self, index, page, text=""):
        self.pages.insert(index, (page, text))
        return True

    def DeletePage(self, index):
        del self.pages[index]
        return True

    def GetPage(self, index):
        return self.pages[index][0]

    def GetPageText(self, index):
        return self.pages[index][1]

    def GetPageCount(self):
        return len(self.pages)

    def SetSelection(self, index):
        self.selection = index

    def GetSelection(self):
        return self.selection


class FakeTrayIcon(FakeWidget):
    """NVDA's tray icon: a menu the add-on appends to and a Bind per item."""

    def __init__(self, *args, **kwargs):
        FakeWidget.__init__(self, *args, **kwargs)
        self.menu = FakeMenu()
        self.bound = []

    def Bind(self, event, handler, item=None):
        self.bound.append((event, handler, item))
        return None


class FakeMainFrame(FakeWidget):
    """``gui.mainFrame``: the tray icon, the settings dialog and the popup pairs.

    It used to be a stand-in, so ``mainFrame.sysTrayIcon.menu.Append`` returned
    another stand-in and every tray assertion passed without an item existing.
    """

    def __init__(self, *args, **kwargs):
        FakeWidget.__init__(self, *args, **kwargs)
        self.sysTrayIcon = FakeTrayIcon()
        self.Handle = 0
        self.pre_popups = 0
        self.post_popups = 0
        self.settings_dialog_calls = []
        self.windll_calls = []
        self.played_wave_files = []

    def popupSettingsDialog(self, panel):
        self.settings_dialog_calls.append(panel)
        return None

    def _popupSettingsDialog(self, panel):
        self.settings_dialog_calls.append(panel)
        return None

    def prePopup(self):
        self.pre_popups += 1

    def postPopup(self):
        self.post_popups += 1


class FakeWavePlayer:
    """``nvwave.WavePlayer``: records what was fed and how it was stopped."""

    def __init__(
        self,
        channels=1,
        samplesPerSec=44100,
        bitsPerSample=16,
        outputDevice=None,
        wantDucking=True,
        purpose=None,
        **kwargs
    ):
        self.channels = channels
        self.samplesPerSec = samplesPerSec
        self.bitsPerSample = bitsPerSample
        self.outputDevice = outputDevice
        self.wantDucking = wantDucking
        self.purpose = purpose
        self.extra = kwargs
        self.fed = []
        self.volume = None
        self.idles = 0
        self.stops = 0
        self.pauses = 0
        self.closed = False
        self.lastBuffer = None

    def feed(self, data, onDone=None):
        self.fed.append(len(data) if hasattr(data, "__len__") else data)
        self.lastBuffer = data
        if onDone is not None:
            onDone()
        return None

    def idle(self):
        self.idles += 1

    def stop(self):
        self.stops += 1

    def pause(self, switch):
        self.pauses += 1

    def unpause(self):
        self.pauses += 1

    def setVolume(self, volume):
        self.volume = volume

    def close(self):
        self.closed = True


def windll_functions():
    """Every ``windll.<dll>.<function>`` the add-on calls, read from its source.

    A list typed by hand is a list that goes stale the moment the add-on calls
    one more Windows function; this one is what the code actually does.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    plugins = os.path.join(root, "globalPlugins")
    pairs = set()
    for directory, _, filenames in os.walk(plugins):
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            path = os.path.join(directory, filename)
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            aliases = {}
            for dll, alias in re.findall(
                r"^[ \t]*(\w+)[ \t]*=[ \t]*ctypes\.windll\.(\w+)[ \t]*(?:#[^\n]*)?$", text, re.M
            ):
                aliases[alias] = dll
            for dll, function in re.findall(r"ctypes\.windll\.(\w+)\.(\w+)", text):
                pairs.add((dll, function))
            for alias, function in re.findall(
                r"\b(%s)\.(\w+)" % "|".join(sorted(aliases)) if aliases else r"(?!x)x", text
            ):
                pairs.add((aliases[alias], function))
    return pairs


class FakeWinDLL:
    """``ctypes.windll``: the Windows calls the add-on makes, and nothing else.

    A stand-in answered every DLL and every function with a stand-in, so a
    battery status read from a function that does not exist looked like a
    working call. The functions here are the ones the add-on calls, and each
    call is recorded.
    """

    # (dll, function) -> what Windows answers in a test. The pairs are read from
    # the add-on's own source (see windll_functions below); this map only says
    # what a few of those calls answer, because a test reads the answer.
    ANSWERS: ClassVar[dict] = {
        ("kernel32", "GetSystemPowerStatus"): 1,
        ("kernel32", "GetTickCount"): 1000,
        ("wininet", "InternetGetConnectedState"): 1,
        ("user32", "RegisterClipboardFormatW"): 0xC000,
        ("user32", "SetClipboardData"): 1,
        ("user32", "GetWindowThreadProcessId"): 4242,
        ("user32", "GetForegroundWindow"): 1,
        ("user32", "GetKeyboardLayout"): 0x0409,
        ("user32", "VkKeyScanExW"): 0x41,
        ("user32", "GetKeyboardLayoutNameW"): 1,
        ("user32", "OpenClipboard"): 1,
        ("user32", "CloseClipboard"): 1,
    }

    def __init__(self, calls=None):
        self.calls = calls if calls is not None else []

    @staticmethod
    def FUNCTIONS():
        return windll_functions()

    def __getattr__(self, dll):
        if dll.startswith("_"):
            raise AttributeError(dll)
        known = {name for (known_dll, name) in windll_functions() if known_dll == dll}
        if not known:
            raise AttributeError(
                "the harness knows no functions in %r; the ones the add-on calls "
                "are in FakeWinDLL.FUNCTIONS" % (dll,)
            )
        return _FakeDLL(self, dll, known)


class _FakeDLL:
    def __init__(self, windll, name, functions):
        self._windll = windll
        self._name = name
        self._functions = functions

    def __getattr__(self, function):
        if function not in self._functions:
            raise AttributeError(
                "%s.%s is not a function the add-on calls (see FakeWinDLL.FUNCTIONS)"
                % (self._name, function)
            )
        def call(*args, **kwargs):
            self._windll.calls.append((self._name, function, args, kwargs))
            return FakeWinDLL.ANSWERS.get((self._name, function), 1)
        call.__name__ = function
        return call


class FakeClipboard:
    def __init__(self):
        self.opened = False
        self.data = None

    def Open(self):
        self.opened = True
        return True

    def SetData(self, data):
        self.data = data
        return True

    def GetData(self):
        return self.data

    def Close(self):
        self.opened = False

    def Flush(self):
        self.data = None


class FakeTextDataObject:
    def __init__(self, text=""):
        self.text = text

    def GetText(self):
        return self.text


class FakeSingleChoiceDialog(FakeWidget):
    def __init__(self, parent=None, message="", caption="", choices=()):
        super().__init__(parent, message, caption, choices)
        self.choices = list(choices)
        self.selection = 0
        self.result = None
        self.raised = 0
        self.modal = 0

    def Raise(self):
        self.raised += 1
        return True

    def SetSelection(self, index):
        self.selection = index

    def GetSelection(self):
        return self.selection

    def ShowModal(self):
        self.modal += 1
        return self.result

    def GetStringSelection(self):
        if 0 <= self.selection < len(self.choices):
            return self.choices[self.selection]
        return ""


# --------------------------------------------------------------------------
# strict widgets: the documented wx surface, and the keyboard
# --------------------------------------------------------------------------

# The two radio-box layout flags, with the values wx gives them. They are kept
# here as well as on the fake wx module so the layout model below reads the
# same numbers the code passes.
_RA_SPECIFY_ROWS = 0x0200
_RA_SPECIFY_COLS = 0x0400


class KeyEvent:
    """What a key handler sees: the key code, and whether it was skipped."""

    def __init__(self, code):
        self.code = code
        self.skipped = False

    def GetKeyCode(self):
        return self.code

    def Skip(self):
        self.skipped = True


class CommandEvent:
    """What a button or radio-box handler sees."""

    def __init__(self, source=None, selection=-1):
        self.source = source
        self.selection = selection
        self.skipped = False

    def GetEventObject(self):
        return self.source

    def GetSelection(self):
        return self.selection

    def Skip(self):
        self.skipped = True


class DocumentedWidget:
    """A widget with the members wx documents, and no catch-all for the rest.

    ``FakeWidget`` answers any attribute with a stand-in, so a call to a method
    the real control does not have passes every test that touches it.  That is
    how a radio box rebuilt with ``Set()`` shipped: ``wx.RadioBox`` has no such
    method, and pressing Next on the first step of the guide raised
    ``AttributeError`` for every user while the whole suite stayed green.

    These classes define the documented members explicitly, so an undocumented
    call raises ``AttributeError`` here the way it does in NVDA, and they model
    the keyboard: focus, Tab, Enter, Escape and the arrow keys.
    """

    FOCUSABLE = True
    runtime = None

    def __init__(self, parent=None, id=-1, label="", *args, **kwargs):
        self.parent = parent
        self.id = id
        self.label = label
        self.name = kwargs.get("name", "")
        self.args = args
        self.kwargs = kwargs
        self.shown = True
        self.enabled = True
        self.destroyed = False
        self.handlers = {}
        self.sizer = None
        self.runtime = type(self).runtime
        if isinstance(parent, DocumentedWidget):
            parent.adopt(self)

    # -- membership -------------------------------------------------------
    def adopt(self, child):
        if not hasattr(self, "children"):
            self.children = []
        self.children.append(child)

    # -- what every window has -------------------------------------------
    def Show(self, show=True):
        self.shown = show
        return True

    def Hide(self):
        self.shown = False

    def Enable(self, enable=True):
        self.enabled = enable
        return True

    def IsShown(self):
        return self.shown

    def IsEnabled(self):
        return self.enabled

    def SetFocus(self):
        if self.runtime is not None:
            self.runtime.focused_widget = self
            self.runtime.focus_history.append(self)
        return True

    def SetName(self, name):
        self.name = name

    def GetName(self):
        return self.name

    def SetLabel(self, label):
        self.label = label

    def GetLabel(self):
        return self.label

    def SetSize(self, size):
        self.size = tuple(size)
        return True

    def GetSize(self):
        return getattr(self, "size", (0, 0))

    def SetMinSize(self, size):
        self.min_size = tuple(size)

    def SetMaxSize(self, size):
        self.max_size = tuple(size)

    def GetMaxSize(self):
        return getattr(self, "max_size", (-1, -1))

    def GetBestSize(self):
        """The size the sizer would like: what a test can check a cap against."""
        return getattr(self, "best_size", (400, 300))

    def GetId(self):
        return self.id

    def GetParent(self):
        return self.parent

    def Bind(self, event, handler, source=None):
        """``Bind(event, handler, source)`` fires only for that source, and
        wx lets the event travel up to the parent window, so a dialog binding
        a button's event is called when the button is pressed."""
        self.handlers.setdefault(event, []).append((source, handler))

    def Unbind(self, event, handler=None):
        if handler is None:
            self.handlers.pop(event, None)
            return
        self.handlers[event] = [
            entry for entry in self.handlers.get(event, []) if entry[1] != handler
        ]

    def fire(self, event, argument=None):
        origin = self
        target = self
        count = 0
        # the event travels up through the widgets that record their handlers;
        # a plain fake parent (gui.mainFrame) ends the walk, and reading
        # ``handlers`` off it raised only once mainFrame stopped being a
        # stand-in that answered every name
        while isinstance(target, DocumentedWidget):
            for source, handler in list(target.handlers.get(event, [])):
                if source is None or source is origin:
                    handler(argument if argument is not None else CommandEvent(origin))
                    count += 1
            target = target.parent
        return count

    def Destroy(self):
        self.destroyed = True
        if self.runtime is not None and self.runtime.focused_widget is self:
            self.runtime.focused_widget = None
        return True

    def SetSizer(self, sizer):
        self.sizer = sizer

    def SetSizerAndFit(self, sizer):
        self.sizer = sizer
        return (0, 0)

    def GetSizer(self):
        return self.sizer

    def Layout(self):
        return None

    def Fit(self):
        """wx sizes a window to its best size here."""
        self.size = self.GetBestSize()
        return None

    def Freeze(self):
        return None

    def Thaw(self):
        return None

    def Close(self, force=False):
        self.fire(self.runtime.wx_close_event if self.runtime else "close")
        return True


class DocumentedSizer:
    """A box sizer: it holds windows, and it can let one go."""

    def __init__(self, orientation=0):
        self.orientation = orientation
        self.items = []

    def Add(self, window, proportion=0, flag=0, border=0):
        self.items.append(window)
        return None

    def AddStretchSpacer(self, *args, **kwargs):
        return None

    def AddSpacer(self, *args, **kwargs):
        return None

    def Detach(self, window):
        if window in self.items:
            self.items.remove(window)
            return True
        return False

    def Clear(self, delete_windows=False):
        removed = list(self.items)
        self.items = []
        if delete_windows:
            for window in removed:
                window.Destroy()
        return None

    def GetItemCount(self):
        return len(self.items)

    def GetChildren(self):
        return list(self.items)

    def Layout(self):
        return None

    def SetSizeHints(self, window):
        return None


class DocumentedStaticText(DocumentedWidget):
    FOCUSABLE = False

    def __init__(self, parent=None, id=-1, label="", *args, **kwargs):
        super().__init__(parent, id, label, *args, **kwargs)


class DocumentedButton(DocumentedWidget):
    def __init__(self, parent=None, id=-1, label="", *args, **kwargs):
        super().__init__(parent, id, label, *args, **kwargs)
        self.is_default = False

    def SetDefault(self):
        self.is_default = True
        if isinstance(self.parent, DocumentedDialog):
            self.parent.default_button = self
        return True

    def click(self):
        """Press the button the way a keyboard user does."""
        if not (self.shown and self.enabled):
            return False
        if self.runtime is not None:
            self.runtime.button_clicks.append(self)
        self.fire(self.runtime.wx_button_event if self.runtime else "button")
        return True


class DocumentedRadioBox(DocumentedWidget):
    """The documented surface of wx.RadioBox: immutable, with a selection.

    There is no ``Set``, ``Append``, ``Clear`` or ``Delete``: the control is
    built with its items, so a step with different answers needs a new one.
    """

    def __init__(
        self,
        parent=None,
        id=-1,
        label="",
        choices=(),
        majorDimension=0,
        style=0,
        name="",
    ):
        super().__init__(parent, id, label, name=name)
        self.style = style
        self.major_dimension = majorDimension
        self.items = list(choices)
        self.selection = 0 if self.items else -1

    # the documented members
    def Create(self, *args, **kwargs):
        return True

    def EnableItem(self, index, enable=True):
        return True

    def FindString(self, text):
        return self.items.index(text) if text in self.items else -1

    def GetClassDefaultAttributes(self, *args, **kwargs):
        return None

    def GetColumnCount(self):
        return 1

    def GetCount(self):
        return len(self.items)

    def GetItemFromPoint(self, point):
        return -1

    def GetItemHelpText(self, index):
        return ""

    def GetItemLabel(self, index):
        return self.items[index]

    def GetItemToolTip(self, index):
        return None

    def GetRowCount(self):
        return len(self.items)

    def GetSelection(self):
        return self.selection

    def GetString(self, index):
        return self.items[index]

    def IsItemEnabled(self, index):
        return True

    def IsItemShown(self, index):
        return True

    def SetItemHelpText(self, index, text):
        return None

    def SetItemLabel(self, index, text):
        self.items[index] = text

    def SetItemToolTip(self, index, text):
        return None

    def SetSelection(self, index):
        self.selection = index
        return None

    def SetString(self, index, text):
        self.items[index] = text

    def ShowItem(self, index, show=True):
        return None

    # the keyboard
    def step_size(self, vertical=True):
        """How far one arrow key moves, from the layout the style asks for.

        The group is built with ``majorDimension`` and either
        ``wx.RA_SPECIFY_COLS`` (that many columns) or ``wx.RA_SPECIFY_ROWS``
        (that many rows). A group in a single row answers Up and Down with
        nothing, which is the defect the guide's answers had: the second answer
        sat beside the first and the arrows never reached it.
        """
        count = len(self.items)
        if not count:
            return 0
        if self.style & _RA_SPECIFY_ROWS:
            rows = max(1, min(self.major_dimension or 1, count))
            columns = max(1, -(-count // rows))
            vertical_step, horizontal_step = 1, columns
            can_go_down, can_go_across = rows > 1, columns > 1
        else:
            columns = max(1, min(self.major_dimension or count, count))
            rows = max(1, -(-count // columns))
            vertical_step, horizontal_step = columns, 1
            can_go_down, can_go_across = rows > 1, columns > 1
        if vertical:
            return vertical_step if can_go_down else 0
        return horizontal_step if can_go_across else 0

    def move_selection(self, delta, vertical=True):
        """An arrow key inside the group: it moves the selection and fires."""
        step = self.step_size(vertical)
        if not self.items or not step:
            return False
        index = (self.selection + delta * step) % len(self.items)
        self.selection = index
        self.fire(self.runtime.wx_radiobox_event if self.runtime else "radiobox",
                  CommandEvent(self, index))
        return True


class DocumentedScrolledWindow(DocumentedWidget):
    """The documented surface of wx.ScrolledWindow: a view over a larger area."""

    def __init__(self, parent=None, id=-1, *args, **kwargs):
        super().__init__(parent, id, "", *args, **kwargs)
        self.scroll_rate = (0, 0)
        self.fitted_inside = 0

    def DisableFocusFromKeyboard(self):
        """Keep the pane out of the tab order; the mouse wheel still scrolls."""
        self.FOCUSABLE = False

    def SetScrollRate(self, xstep, ystep):
        self.scroll_rate = (xstep, ystep)

    def GetScrollRate(self):
        return self.scroll_rate

    def FitInside(self):
        self.fitted_inside += 1
        return True

    def SetVirtualSize(self, size):
        self.virtual_size = tuple(size)

    def GetVirtualSize(self):
        return getattr(self, "virtual_size", (0, 0))


class DocumentedDialog(DocumentedWidget):
    """A dialog that knows its default button and answers the keyboard."""

    def __init__(self, parent=None, title="", *args, **kwargs):
        super().__init__(parent, -1, title, *args, **kwargs)
        self.title = title
        self.children = []
        self.default_button = None
        self.modal_result = None
        self.modal_shown = 0
        self.modal_ended = 0
        if self.runtime is not None:
            self.runtime.dialogs.append(self)

    def adopt(self, child):
        self.children.append(child)

    def SetDefault(self, button=None):
        self.default_button = button
        return True

    def SetAffirmativeId(self, id):
        self.affirmative_id = id

    def SetEscapeId(self, id):
        self.escape_id = id

    def ShowModal(self):
        self.modal_shown += 1
        return self.modal_result

    def EndModal(self, result=0):
        self.modal_result = result
        self.modal_ended += 1
        return True

    # -- the keyboard -----------------------------------------------------
    def focusables(self):
        return [
            child
            for child in self.children
            if getattr(child, "FOCUSABLE", False) and child.shown and child.enabled
        ]

    def press_tab(self, shift=False):
        targets = self.focusables()
        if not targets:
            return None
        current = self.runtime.focused_widget if self.runtime else None
        if current not in targets:
            target = targets[-1] if shift else targets[0]
        else:
            step = -1 if shift else 1
            target = targets[(targets.index(current) + step) % len(targets)]
        target.SetFocus()
        return target

    def press_enter(self):
        """Enter activates the focused button, or the default button."""
        focused = self.runtime.focused_widget if self.runtime else None
        if isinstance(focused, DocumentedButton) and focused.shown and focused.enabled:
            focused.click()
            return focused
        if self.default_button is not None and self.default_button.shown and self.default_button.enabled:
            self.default_button.click()
            return self.default_button
        return None

    def press_escape(self):
        if self.runtime is None:
            return None
        handlers = self.handlers.get(self.runtime.wx_char_hook_event, [])
        if handlers:
            self.fire(self.runtime.wx_char_hook_event, KeyEvent(self.runtime.wx_escape_key))
            return "char-hook"
        self.EndModal(self.runtime.wx_cancel_id)
        return "modal"

    def press_arrow(self, delta):
        focused = self.runtime.focused_widget if self.runtime else None
        if isinstance(focused, DocumentedRadioBox):
            return focused.move_selection(delta)
        return False

    def close(self):
        """The window's X: wx closes a modal dialog without a cancel event."""
        return self.fire(self.runtime.wx_close_event, CommandEvent(self)) if self.runtime else 0


class DocumentedListBox(DocumentedWidget):
    """A list: it takes the focus, and the arrows walk its items."""

    def __init__(self, parent=None, id=-1, label="", *args, **kwargs):
        super().__init__(parent, id, label, *args, **kwargs)
        self.items = label.split("\n") if label else []
        self.selection = 0 if self.items else -1


class NvdaConfirmDialog(DocumentedDialog):
    """NVDA's own add-on install confirmation: a list, then "Yes" and "No".

    ``gui.addonGui.ConfirmAddonInstallDialog`` is NVDA's, not ours: it lists
    the add-ons about to be installed, gives the Yes button the focus, and Tab
    walks the list, Yes, No and back to the list. The add-on's low-level
    keyboard hook runs on every one of those Tabs, so the user-reported
    "second Tab never reaches No" lives exactly here, and the harness had no
    dialog with a real focus to show it in: the hook tests answered with a
    function that returned a constant.

    ``confirmed`` counts the times a user actually said Yes. A test that walks
    to "No" and presses Enter must leave it at zero.
    """

    def __init__(self, parent=None, addons=("Advanced Audio Themes 10.17",)):
        super().__init__(parent, "Install Add-on")
        self.addons = list(addons)
        self.addonList = DocumentedListBox(self, -1, "\n".join(self.addons))
        self.yesButton = DocumentedButton(self, 5103, "&Yes")
        self.noButton = DocumentedButton(self, 5104, "&No")
        self.yesButton.SetDefault()
        self.confirmed = 0
        self.cancelled = 0
        if self.runtime is not None:
            self.Bind(self.runtime.wx_button_event, self._on_button)
            # The list of add-ons takes the focus first; that is why the user's
            # first Tab landed on Yes and the second was the one that had to
            # reach No.
            self.addonList.SetFocus()

    def _on_button(self, event):
        source = event.GetEventObject()
        if source is self.yesButton:
            self.confirmed += 1
            self.EndModal(5103)
        elif source is self.noButton:
            self.cancelled += 1
            self.EndModal(5104)
        return True


# --------------------------------------------------------------------------
# the runtime
# --------------------------------------------------------------------------


class RecordedLog:
    """NVDA's ``log``: it records instead of writing to a file.

    The add-on reports the version it loaded at start-up, and that line used to
    disagree with manifest.ini (9.37 against 9.43) with nothing to catch it,
    because the log was a stand-in that swallowed every call.
    """

    def __init__(self):
        self.messages = []

    def _record(self, level, message, *args, **kwargs):
        try:
            rendered = message % args if args else message
        except Exception:
            rendered = str(message)
        self.messages.append((level, rendered))

    def debug(self, message, *args, **kwargs):
        self._record("debug", message, *args, **kwargs)

    def debugWarning(self, message, *args, **kwargs):
        self._record("debugWarning", message, *args, **kwargs)

    def info(self, message, *args, **kwargs):
        self._record("info", message, *args, **kwargs)

    def warning(self, message, *args, **kwargs):
        self._record("warning", message, *args, **kwargs)

    def error(self, message, *args, **kwargs):
        self._record("error", message, *args, **kwargs)

    def critical(self, message, *args, **kwargs):
        self._record("critical", message, *args, **kwargs)

    def exception(self, message, *args, **kwargs):
        self._record("error", message, *args, **kwargs)

    def __getattr__(self, name):
        def _noop(*args, **kwargs):
            return None

        return _noop

    def texts(self):
        return [text for _level, text in self.messages]


class Runtime:
    """The installed fakes, and the state a test asserts on."""

    def __init__(self, strict_widgets=False):
        self.strict_widgets = strict_widgets
        self.display_size = (1024, 768)
        self.focused_widget = None
        self.focus_history = []
        self.button_clicks = []
        self.dialogs = []
        self.messages = []
        self.beeps = []
        self.spoken = []
        self.copied = []
        self.clipboard = FakeClipboard()
        self.call_afters = []
        self.call_laters = []
        self.timers = []
        self.message_boxes = []
        self.settings_dialog_calls = []
        self.windll_calls = []
        self.addons = []
        self.synth = None
        self.played_wave_files = []
        self.settings_categories = []
        self.queue = []
        self.hooks = []
        self.hook_calls = []
        self.thread_tasks = []
        self.thread_pool_shutdown = 0
        self.focused = None
        self.navigator = None
        self.foreground = None
        self.desktop = None
        self._url = None
        self.message_box_result = None
        # When True, a message box answers the way Enter would: with the
        # default button its style names. ``message_box_result`` alone let a
        # test hand the code the answer it wanted, so a confirmation that
        # defaulted to "Yes" (Enter deletes the user's theme) stayed green.
        self.message_box_answers_with_the_default_button = False
        self.language = "en"
        self.modules = {}
        self.log = None
        self._installed = None

    # -- state -----------------------------------------------------------
    @property
    def url(self):
        return self._url

    @url.setter
    def url(self, value):
        self._url = value
        # BrowserNav replaces api.getCurrentURL with a read of
        # globalVars.currentURL, which is the real source at runtime.
        entry = self.modules.get("globalVars")
        if entry is not None:
            entry[0].currentURL = value

    # -- effects ---------------------------------------------------------
    def message_texts(self):
        return [m for m in self.messages]

    def last_message(self):
        return self.messages[-1] if self.messages else None

    def flush_call_afters(self):
        pending, self.call_afters = self.call_afters, []
        for func, args, kwargs in pending:
            func(*args, **kwargs)
        return len(pending)

    def flush_call_laters(self, only=None):
        pending, self.call_laters = self.call_laters, []
        ran = 0
        for later in pending:
            if only is not None and later.milliseconds > only:
                self.call_laters.append(later)
                continue
            later.fire()
            ran += 1
        return ran

    def run_tasks(self):
        """Run the tasks queued on the fake thread pool, in order."""
        pending, self.thread_tasks = self.thread_tasks, []
        for func, args, kwargs in pending:
            func(*args, **kwargs)
        return len(pending)

    # -- install ---------------------------------------------------------
    def install(self):
        self._installed = nvda_stubs.install()
        for module in self._build_modules():
            self._put(module)
        return self

    def _put(self, module):
        name = module.__name__
        previous = sys.modules.get(name)
        sys.modules[name] = module
        self.modules[name] = (module, previous)
        parent, _, child = name.rpartition(".")
        if parent and parent in sys.modules:
            setattr(sys.modules[parent], child, module)

    def uninstall(self):
        for name, (module, previous) in reversed(list(self.modules.items())):
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous
                parent, _, child = name.rpartition(".")
                if parent and parent in sys.modules:
                    setattr(sys.modules[parent], child, previous)
        if self._installed is not None:
            nvda_stubs.uninstall(self._installed)
            self._installed = None

    def _build_modules(self):
        runtime = self

        class FakeModule(types.ModuleType):
            def __getattr__(self, name):
                if name.startswith("__"):
                    raise AttributeError(name)
                value = Stub(self.__name__ + "." + name)
                setattr(self, name, value)
                return value

        def module(name):
            mod = FakeModule(name)
            mod.__path__ = []
            return mod

        # -- scriptHandler ------------------------------------------------
        script_handler = module("scriptHandler")
        script_handler.script = script
        script_handler.getLastScriptRepeatCount = get_repeat_count
        script_handler.set_repeat_count = set_repeat_count
        script_handler.ScriptableObject = GlobalPluginBase

        # -- globalPluginHandler -----------------------------------------
        plugin_handler = module("globalPluginHandler")
        plugin_handler.GlobalPlugin = GlobalPluginBase

        # -- config -------------------------------------------------------
        config = module("config")
        config.conf = Conf()
        config.conf.spec.update(CORE_SPEC)
        config.post_configSave = FakeAction()
        config.post_configReset = FakeAction()
        config.post_configProfileSwitch = FakeAction()
        config.isInstalled = True
        config._runtime = self

        # -- controlTypes --------------------------------------------------
        control_types = module("controlTypes")
        control_types.Role = MemberSet("Role", nvda_control_types.ROLES)
        control_types.State = MemberSet("State", nvda_control_types.STATES)
        # NVDA publishes both spellings: the labels at the top level and, in the
        # newer package, on the module that owns the enum.
        control_types.roleLabels = control_types.Role.labels()
        control_types.stateLabels = control_types.State.labels()
        role_module = module("controlTypes.role")
        role_module.Role = control_types.Role
        role_module._roleLabels = control_types.roleLabels
        state_module = module("controlTypes.state")
        state_module.State = control_types.State
        state_module._stateLabels = control_types.stateLabels
        control_types.role = role_module
        control_types.state = state_module
        control_types.OutputReason = MemberSet(
            "OutputReason", nvda_control_types.OUTPUT_REASONS
        )
        control_types.DescriptionFrom = MemberSet(
            "DescriptionFrom", nvda_control_types.DESCRIPTION_FROM
        )

        # -- wx -------------------------------------------------------------
        class WxModule(FakeModule):
            """Style constants are ints, but only the ones wx really defines.

            ``wx.LC_REPORT | wx.LC_SINGLE_SEL`` has to evaluate, so a constant
            cannot be a stand-in. It used to be invented on demand, which made
            a misspelt name a working constant with a made-up value. The names
            now come from ``nvda_wx_constants``, checked against wxWidgets'
            headers; anything else raises. Any other unknown attribute stays a
            stand-in, which is what a widget or a helper needs to be.
            """

            _constants: ClassVar[dict] = dict(nvda_wx_constants.CONSTANTS)
            _events: ClassVar[dict] = {}

            def __getattr__(self, name):
                if re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
                    try:
                        return self._constants[name]
                    except KeyError:
                        pass
                    if name in nvda_wx_constants.EVENT_TYPES:
                        # wx declares event types as objects, so there is no
                        # number to copy; one stable token per name is all a
                        # Bind and a comparison need.
                        return self._events.setdefault(name, FakeEventType(name))
                    raise AttributeError(
                        "wx has no constant %r (the real ones are in "
                        "nvda_wx_constants)" % name
                    )
                return super().__getattr__(name)

        wx = WxModule("wx")
        wx.__path__ = []
        wx.CallAfter = lambda func, *a, **k: runtime.call_afters.append((func, a, k))
        wx.CallLater = lambda ms, func, *a, **k: FakeCallLater(runtime, ms, func, *a, **k)
        wx.Timer = lambda *a, **k: runtime._new_timer(*a, **k)
        wx.TheClipboard = self.clipboard
        wx.TextDataObject = FakeTextDataObject
        wx.SingleChoiceDialog = FakeSingleChoiceDialog
        wx.MessageBox = self._message_box
        wx.MessageDialog = FakeWidget
        wx.ProgressDialog = FakeWidget
        for widget_name in (
            "Panel",
            "ScrolledWindow",
            "ScrolledPanel",
            "Notebook",
            "Dialog",
            "Frame",
            "Slider",
            "SpinCtrl",
            "SpinCtrlDouble",
            "CheckBox",
            "RadioButton",
            "RadioBox",
            "ToggleButton",
            "Choice",
            "ComboBox",
            "ListBox",
            "CheckListBox",
            "TextCtrl",
            "Button",
            "StaticText",
            "StaticBox",
            "StaticLine",
            "StaticBoxSizer",
            "GridSizer",
            "FlexGridSizer",
            "TreeCtrl",
            "ListCtrl",
            "HtmlWindow",
            "CollapsiblePane",
            "SplitterWindow",
            "FilePickerCtrl",
            "DirPickerCtrl",
            "Simplebook",
            "ToolBar",
        ):
            setattr(wx, widget_name, type(widget_name, (FakeWidget,), {}))
        wx.Notebook = FakeNotebook
        # Dialog ids, button flags and icon flags are numbers the add-on ors
        # together and reads back. They come from the table with the rest of
        # the constants; a hand-written copy of them was wrong in four places
        # (ICON_INFORMATION, ICON_QUESTION, PD_APP_MODAL, CANCEL_DEFAULT), and
        # a test comparing against a wrong number proves nothing.
        wx.Gauge = type("Gauge", (FakeWidget,), {
            "SetValue": lambda self, value: setattr(self, "value", value),
            "GetValue": lambda self: getattr(self, "value", 0),
            "SetRange": lambda self, maximum: setattr(self, "range", maximum),
            "Pulse": lambda self: setattr(self, "pulsed", getattr(self, "pulsed", 0) + 1),
        })
        wx.ListView = type("ListView", (FakeWidget,), {
            "EnableCheckBoxes": lambda self, enable=True: setattr(self, "checkboxes", enable),
            "InsertColumn": lambda self, *a, **k: None,
            "InsertItem": lambda self, *a, **k: None,
            "GetItemCount": lambda self: 0,
            "SetItem": lambda self, *a, **k: None,
        })
        _ids = [5000]
        def _new_id():
            _ids[0] += 1
            return _ids[0]
        wx.NewId = _new_id
        wx.YieldIfNeeded = lambda: None
        wx.GetActiveWindow = lambda: None

        # The events and keys the strict widgets compare against.
        runtime.wx_button_event = wx.EVT_BUTTON
        runtime.wx_radiobox_event = wx.EVT_RADIOBOX
        runtime.wx_char_hook_event = wx.EVT_CHAR_HOOK
        runtime.wx_close_event = wx.EVT_CLOSE
        runtime.wx_escape_key = wx.WXK_ESCAPE
        runtime.wx_cancel_id = wx.ID_CANCEL

        if runtime.strict_widgets:
            # A dialog the guide's tests drive with keys: the controls it
            # builds answer only the members wx documents, so a method the
            # real control does not have raises here too.
            DocumentedWidget.runtime = runtime
            wx.Dialog = DocumentedDialog
            wx.RadioBox = DocumentedRadioBox
            wx.Button = DocumentedButton
            wx.StaticText = DocumentedStaticText
            wx.ScrolledWindow = DocumentedScrolledWindow
            wx.BoxSizer = DocumentedSizer
            wx.DisplaySize = lambda: runtime.display_size

        # -- ui --------------------------------------------------------------
        ui = module("ui")
        ui.message = self._message
        ui.browseableMessage = self._browseable_message
        ui.messageBox = self._message_box

        # -- tones ------------------------------------------------------------
        tones = module("tones")
        # NVDA's tones.py: SAMPLE_RATE = 44100
        tones.SAMPLE_RATE = 44100
        tones.beep = self._beep

        # -- api --------------------------------------------------------------
        api = module("api")
        api.getFocusObject = lambda: runtime.focused
        api.getNavigatorObject = lambda: runtime.navigator
        api.getForegroundObject = lambda: runtime.foreground
        api.getDesktopObject = lambda: runtime.desktop
        api.getCurrentURL = lambda: runtime.url
        api.copyToClip = lambda text, **kwargs: runtime.copied.append(text)
        api.getClipData = lambda: ""
        api.processPendingEvents = lambda **kwargs: None
        api.setFocusObject = lambda obj: None
        api.textInfos = None  # filled in below

        # -- speech ------------------------------------------------------------
        speech = module("speech")
        speech.speak = lambda item, *a, **k: runtime.spoken.append(item)
        speech.speakText = lambda text, *a, **k: runtime.spoken.append(text)
        speech.speakSpelling = lambda text, *a, **k: runtime.spoken.append(text)
        speech.speakTextInfo = lambda info, *a, **k: runtime.spoken.append(info)
        speech.cancelSpeech = lambda *a, **k: None
        speech.getCurrentLanguage = lambda: runtime.language
        speech.speech = module("speech.speech")
        speech.speech.getControlFieldSpeech = lambda *a, **k: []
        # NVDA's base pitch: Beeper derives every beep frequency from it.
        # 220, from NVDA's own speech/speech.py, not the 440 this harness used
        # to carry.
        speech.IDT_BASE_FREQUENCY = nvda_constants.IDT_BASE_FREQUENCY
        say_all = module("speech.sayAll")
        say_all.SayAllHandler = Stub("speech.sayAll.SayAllHandler")
        speech.sayAll = say_all

        # -- speech.manager / synthDriverHandler --------------------------------
        speech_manager = module("speech.manager")
        speech_manager.pre_synthSpeak = FakeExtensionPoint("pre_synthSpeak")
        speech.manager = speech_manager
        synth_driver = module("synthDriverHandler")
        synth_driver.synthChanged = FakeExtensionPoint("synthChanged")
        synth_driver.getSynth = lambda: runtime.synth

        # -- keyboardHandler ----------------------------------------------------
        keyboard = module("keyboardHandler")
        keyboard.KeyboardInputGesture = Gesture
        keyboard.internal_keyDownEvent = lambda vkCode, scanCode, extended, pressed: True
        keyboard.internal_keyUpEvent = lambda vkCode, scanCode, extended, pressed: True
        keyboard.ignoreInjection = lambda: contextlib.nullcontext()
        keyboard.currentModifiers = set()

        # -- winInputHook --------------------------------------------------------
        hook = module("winInputHook")
        hook.setCallbacks = self._set_callbacks

        # -- gui ------------------------------------------------------------------
        gui = module("gui")
        main_frame = FakeMainFrame()
        # tests read the calls off the runtime, so the frame records into its list
        main_frame.settings_dialog_calls = runtime.settings_dialog_calls
        gui.mainFrame = main_frame
        gui.messageBox = self._message_box
        settings_dialogs = module("gui.settingsDialogs")

        class NVDASettingsDialog:
            categoryClasses = self.settings_categories

        class SettingsPanel(FakeWidget):
            """NVDA's settings panel base: build the sizer, call makeSettings."""

            title = ""

            def __init__(self, parent=None):
                FakeWidget.__init__(self, parent)
                self.parent = parent
                self.sizer = wx.BoxSizer(wx.VERTICAL)
                self.makeSettings(self.sizer)

            def makeSettings(self, settingsSizer):
                return None

            def scaleSize(self, size):
                return size

            def scaleSizeX(self, size):
                return size

            def scaleSizeY(self, size):
                return size

            def postInit(self):
                return None

            def onSave(self):
                return None

            def onDiscard(self):
                return None

        settings_dialogs.NVDASettingsDialog = NVDASettingsDialog
        settings_dialogs.SettingsPanel = SettingsPanel
        settings_dialogs.SettingsDialog = SettingsPanel
        gui.settingsDialogs = settings_dialogs
        gui.guiHelper = _build_gui_helper(wx, module)
        gui.nvdaControls = _build_nvda_controls(wx, module)

        # -- languageHandler ---------------------------------------------------------
        language = module("languageHandler")
        language.getLanguage = lambda: runtime.language
        language.getAvailableLanguages = lambda: []

        # -- globalCommands ------------------------------------------------------------
        global_commands = module("globalCommands")
        commands = Stub("globalCommands.commands")
        commands.script_reportCurrentFocus = self._report_focus
        global_commands.commands = commands

        # -- inputCore -------------------------------------------------------------------
        input_core = module("inputCore")
        input_core.normalizeGestureIdentifier = normalize
        input_core.InputGesture = Gesture
        input_core.GlobalGestureMap = Stub("inputCore.GlobalGestureMap")

        class InputManager:
            """NVDA's input manager: a class, so the patch on it can be checked.

            It used to be a stand-in that answers any attribute, and a test
            asserted ``executeGesture`` was not None after ``terminate()``.
            That assertion could never fail, so a terminate() that left the
            method replaced by None would have passed it.
            """

            def executeGesture(self, gesture):
                return None

        input_core.InputManager = InputManager

        # -- extensionPoints ----------------------------------------------------------------
        extension_points = module("extensionPoints")

        class Action:
            """NVDA's extension point: it really keeps and calls its handlers.

            It used to be a stand-in, so ``register`` did nothing and the
            deferred start-up work the add-on registers there could never run:
            the handler was never called and no test could tell.
            """

            def __init__(self):
                self.handlers = []

            def register(self, handler):
                if handler not in self.handlers:
                    self.handlers.append(handler)
                return handler

            def unregister(self, handler):
                if handler in self.handlers:
                    self.handlers.remove(handler)

            def notify(self, *args, **kwargs):
                for handler in list(self.handlers):
                    handler(*args, **kwargs)

        class Filter(Action):
            """An extension point whose handlers pass a value along."""

            def notify(self, value):
                for handler in list(self.handlers):
                    value = handler(value)
                return value

        extension_points.Action = Action
        extension_points.Filter = Filter
        extension_points.Decider = Filter

        # -- vision -------------------------------------------------------------------------
        # NVDA's vision handler publishes the extension points the add-on hooks
        # to hear about browse-mode and caret moves. They used to be stand-ins,
        # so the registration did nothing and 302 tests never saw the path run.
        vision_module = module("vision")

        class VisionExtensionPoints:
            def __init__(self):
                self.post_browseModeMove = Action()
                self.post_caretMove = Action()
                self.pre_visionProviderChange = Action()

        class VisionHandler:
            """The single vision handler NVDA rebuilds when a provider changes."""

            def __init__(self):
                self.extensionPoints = VisionExtensionPoints()

        vision_module.handler = VisionHandler()
        vision_module.extensionPoints = vision_module.handler.extensionPoints

        # -- core --------------------------------------------------------------------------
        core = module("core")
        core.postNvdaStartup = Action()
        runtime.post_startup = core.postNvdaStartup
        core.callLater = lambda ms, func, *a, **k: runtime.call_laters.append(
            FakeCallLater(runtime, ms, func, *a, **k)
        )
        core.callAsync = lambda func, *a, **k: func(*a, **k)

        # -- queueHandler --------------------------------------------------------------------
        queue_handler = module("queueHandler")
        queue_handler.queueFunction = lambda func, *a, **k: runtime.queue.append((func, a, k))

        # -- eventHandler ---------------------------------------------------------------------
        event_handler = module("eventHandler")
        event_handler.requestEvents = lambda *a, **k: None
        event_handler.executeEvent = lambda *a, **k: None
        event_handler.isPendingEvents = lambda *a, **k: False

        # -- browseMode ---------------------------------------------------------------------
        browse_mode = module("browseMode")

        class BrowseModeTreeInterceptor:
            """NVDA's browse mode, with the quick-nav script the add-on wraps.

            It was a stand-in, so ``_quickNavScript`` was a stand-in too: the
            add-on's patch could be installed, called or lost and no test could
            tell. This one records the calls and moves its caret, which is what
            the wrapper looks at.
            """

            # NVDA keeps its browse-mode gesture table here, and the add-on
            # adds and removes its own scripts from it.
            __gestures: ClassVar[dict] = {}

            def __init__(self):
                self.quick_nav_calls = []
                self.selection = FakeTextInfo("first line")
                self.focused = 0

            def _quickNavScript(self, gesture, *args, **kwargs):
                self.quick_nav_calls.append((gesture, args, kwargs))
                self.selection = FakeTextInfo("second line")
                return True

            def getAlternativeScript(self, gesture, scriptName):
                return None

            def shouldPassThrough(self, obj=None):
                return False

            def makeTextInfo(self, position):
                return self.selection

            def event_gainFocus(self):
                self.focused += 1

            def event_treeInterceptor_gainFocus(self):
                self.focused += 1

        browse_mode.BrowseModeTreeInterceptor = BrowseModeTreeInterceptor
        browse_mode.BrowseModeDocumentTreeInterceptor = BrowseModeTreeInterceptor

        # The other three classes the BrowserNav patch touches.
        cursor_manager = module("cursorManager")

        class CursorManager:
            def __init__(self):
                self.caret_moves = []
                self.selections = []

            def _caretMovementScriptHelper(self, gesture, unit=None, direction=None, *args, **kwargs):
                self.caret_moves.append((unit, direction))
                return True

            def _set_selection(self, info):
                self.selections.append(info)

        cursor_manager.CursorManager = CursorManager

        document_base = module("documentBase")

        class DocumentWithTableNavigation:
            def __init__(self):
                self.table_moves = []

            def _tableMovementScriptHelper(self, gesture, *args, **kwargs):
                self.table_moves.append((gesture, args))
                return True

        document_base.DocumentWithTableNavigation = DocumentWithTableNavigation

        editable_text = module("editableText")

        class EditableText:
            __gestures: ClassVar[dict] = {}

            def __init__(self):
                self.edited = 0

            def script_editInBrowserNav(self, gesture):
                self.edited += 1

        editable_text.EditableText = EditableText

        # -- textInfos -------------------------------------------------------------------------
        text_infos = module("textInfos")
        # NVDA's own units (textInfos/__init__.py). UNIT_ALL used to be set
        # here too; NVDA has no such name and nothing read it.
        for name, value in nvda_constants.UNITS.items():
            setattr(text_infos, name, value)
        # NVDA's own values: these are strings ("caret", "first", ...), not
        # numbers. The harness used to number them 1 to 4, so a test asking
        # which position the code requested read a value NVDA never passes.
        for name, value in nvda_constants.POSITIONS.items():
            setattr(text_infos, name, value)

        class FieldCommand:
            def __init__(self, command="", field=None):
                self.command = command
                self.field = field or {}

        text_infos.FieldCommand = FieldCommand
        api.textInfos = text_infos

        # -- addonHandler -----------------------------------------------------------------------
        addon_handler = module("addonHandler")
        class CodeAddon:
            """What ``addonHandler.getCodeAddon()`` returns: this add-on.

            It used to be a stand-in, so ``.manifest.get("version")`` handed the
            add-on another stand-in: the version it logged was the stand-in's
            path, and no test could tell. The manifest is the real one.
            """

            def __init__(self, path, manifest):
                self.path = path
                self.manifest = manifest

        def _real_addon():
            import support

            return CodeAddon(str(support.ROOT), support.parse_manifest())

        addon_handler.getCodeAddon = _real_addon
        addon_handler.getAvailableAddons = lambda *a, **k: list(runtime.addons)
        def _fake_init_translation():
            """What NVDA does: install the catalogue in ``builtins``, return None.

            Returning the function instead hid a crash that reached a real
            user: ``_ = addonHandler.initTranslation()`` set ``_`` to None, and
            the Basic tab raised TypeError the moment it asked for a string,
            while every test here passed.
            """
            builtins._ = nvda_stubs._translate
            return None

        addon_handler.initTranslation = _fake_init_translation

        # -- globalVars --------------------------------------------------------------------------
        global_vars = module("globalVars")
        global_vars.currentURL = None
        global_vars.appArgs = Stub("globalVars.appArgs")
        global_vars.isRemote = False

        # -- NVDAHelper --------------------------------------------------------------------------
        nvda_helper = module("NVDAHelper")
        nvda_helper.localLib = Stub("NVDAHelper.localLib")
        nvda_helper.localLib.generateBeep = lambda *a, **k: 8

        # -- logHandler --------------------------------------------------------------------------
        log_handler = module("logHandler")
        self.log = RecordedLog()
        log_handler.log = self.log

        # -- nvwave ------------------------------------------------------------------------------
        nvwave = module("nvwave")

        class AudioPurpose(Enum):
            """NVDA's own two purposes (nvwave.py): a stream is speech or it is sound."""

            SPEECH = auto()
            SOUNDS = auto()

        nvwave.AudioPurpose = AudioPurpose
        nvwave.WavePlayer = FakeWavePlayer
        nvwave.playWaveFile = lambda fileName, asynchronous=True, isSpeechWaveFileCommand=False: (
            runtime.played_wave_files.append(fileName)
        )

        # -- NVDAObjects ---------------------------------------------------------------
        nvda_objects = sys.modules.get("NVDAObjects") or module("NVDAObjects")
        nvda_objects_api = module("NVDAObjects.api")
        nvda_objects_api.getDesktopObject = lambda: runtime.desktop
        nvda_objects_api.getForegroundObject = lambda: runtime.foreground
        nvda_objects_api.getFocusObject = lambda: runtime.foreground
        nvda_objects.api = nvda_objects_api

        # -- ctypes.windll -------------------------------------------------------------
        ctypes.windll = FakeWinDLL(self.windll_calls)

        return [
            script_handler,
            plugin_handler,
            config,
            control_types,
            role_module,
            state_module,
            wx,
            ui,
            tones,
            api,
            speech,
            say_all,
            keyboard,
            hook,
            gui,
            settings_dialogs,
            gui.guiHelper,
            gui.nvdaControls,
            language,
            global_commands,
            input_core,
            core,
            extension_points,
            vision_module,
            browse_mode,
            cursor_manager,
            document_base,
            editable_text,
            queue_handler,
            event_handler,
            text_infos,
            addon_handler,
            global_vars,
            nvda_helper,
            log_handler,
            nvwave,
            nvda_objects,
            nvda_objects_api,
        ]

    # -- recorded effects ---------------------------------------------------
    def _message(self, text, *args, **kwargs):
        self.messages.append(text)

    def _new_timer(self, *args, **kwargs):
        timer = FakeTimer(*args, **kwargs)
        self.timers.append(timer)
        return timer

    def _browseable_message(self, text, *args, **kwargs):
        self.messages.append(text)

    def _beep(self, *args, **kwargs):
        self.beeps.append((args, kwargs))

    def _message_box(self, message, caption="", style=0, parent=None):
        self.message_boxes.append((message, caption, style))
        if self.message_box_answers_with_the_default_button:
            return self._default_button_answer(style)
        return self.message_box_result

    def _default_button_answer(self, style):
        """What a real message box returns when the user presses Enter.

        Enter activates the default button, and the style is what names it.
        ``wx.NO_DEFAULT`` is the only flag that can be read back (``YES_DEFAULT``
        is 0 in wx), so a dialog with no default flag answers Yes.
        """
        wx = self.modules["wx"][0]
        if style & wx.NO_DEFAULT:
            return wx.NO
        return wx.YES

    def _report_focus(self, gesture):
        self.messages.append("reportCurrentFocus")

    def _set_callbacks(self, **kwargs):
        self.hook_calls.append(kwargs)


class FakeExtensionPoint:
    """An NVDA extension point: handlers register, unregister, and get notified.

    A stand-in answered ``register`` with another stand-in, so a handler the
    add-on registers was never stored and no test could fire it.
    """

    def __init__(self, name="extensionPoint"):
        self.name = name
        self.handlers = []

    def register(self, handler):
        self.handlers.append(handler)
        return handler

    def unregister(self, handler):
        if handler in self.handlers:
            self.handlers.remove(handler)
        return None

    def notify(self, **kwargs):
        results = []
        for handler in list(self.handlers):
            results.append(handler(**kwargs))
        return results


class PitchCommand:
    """NVDA's speech.commands.PitchCommand, with its real rules.

    Either an offset or a multiplier, never both, and the comparison is on the
    values: a test that asks "did the code ask for a higher pitch" reads these.
    """

    settingName = "pitch"

    def __init__(self, offset=0, multiplier=1):
        if offset != 0 and multiplier != 1:
            raise ValueError("offset and multiplier both specified")
        self._offset = offset
        self._multiplier = multiplier
        self.isDefault = offset == 0 and multiplier == 1

    @property
    def offset(self):
        return self._offset

    @property
    def multiplier(self):
        return self._multiplier

    def __eq__(self, other):
        return (
            isinstance(other, PitchCommand)
            and self._offset == other._offset
            and self._multiplier == other._multiplier
        )

    def __hash__(self):
        return hash((self._offset, self._multiplier))

    def __repr__(self):
        return "PitchCommand(offset=%r, multiplier=%r)" % (self._offset, self._multiplier)


class FakeAction:
    """``config.post_configSave`` and friends."""

    def __init__(self):
        self.handlers = []

    def register(self, handler):
        self.handlers.append(handler)

    def unregister(self, handler):
        if handler in self.handlers:
            self.handlers.remove(handler)

    def notify(self, *args, **kwargs):
        for handler in list(self.handlers):
            handler(*args, **kwargs)


class FakeThreadPool:
    def __init__(self, runtime):
        self.runtime = runtime

    def add_task(self, func, *args, **kwargs):
        self.runtime.thread_tasks.append((func, args, kwargs))
        return True

    def shutdown(self, wait=True):
        self.runtime.thread_pool_shutdown += 1

    def restart(self):
        return None


class FakeTheme:
    def __init__(self, folder="Default", name="Default"):
        self.folder = folder
        self.name = name
        self.sounds = {}
        self.available_files = set()
        # The quick-nav path reads the theme's lock while it plays.
        self._lock = threading.Lock()

    def __repr__(self):
        return "<theme %s>" % self.folder


class FakeAppModule:
    def __init__(self, appName="app"):
        self.appName = appName


class FakeObject:
    """The parts of an ``NVDAObject`` the entry points read."""

    def __init__(
        self,
        name="",
        role=None,
        states=(),
        app="app",
        location=None,
        value=None,
        description=None,
        windowClassName="",
        children=(),
        parent=None,
        previous=None,
        next=None,
        positionInfo=None,
        treeInterceptor=None,
        UIAElement=None,
        appModule=True,
        textInfo=None,
        IA2UniqueID=None,
    ):
        self.name = name
        self.role = role
        self.states = set(states)
        self.appModule = FakeAppModule(app) if appModule else None
        self.location = location
        self.value = value
        self.description = description
        self.windowClassName = windowClassName
        self.children = list(children)
        self.parent = parent
        self.previous = previous
        self.next = next
        self.positionInfo = positionInfo
        self.treeInterceptor = treeInterceptor
        self.UIAElement = UIAElement
        self.IA2UniqueID = IA2UniqueID
        self._textInfo = textInfo

    def makeTextInfo(self, position):
        if self._textInfo is None:
            raise RuntimeError("no text info")
        return self._textInfo

    def __repr__(self):
        return "<object %r>" % (self.name,)


class FakeTextInfo:
    """A text info that answers what the navigation scripts ask."""

    def __init__(self, text="", fields=None):
        self.text = text
        self.fields = list(fields or [])
        self.expanded = []
        self.moved = []
        self.collapsed = 0

    def copy(self):
        clone = FakeTextInfo(self.text, self.fields)
        clone.expanded = list(self.expanded)
        return clone

    def expand(self, unit):
        self.expanded.append(unit)

    def collapse(self, start=True):
        self.collapsed += 1

    def move(self, unit, direction, *args, **kwargs):
        self.moved.append((unit, direction))
        return 0

    def getTextWithFields(self, *args, **kwargs):
        return list(self.fields)

    def compareEndPoints(self, other, which=None):
        """0 when both point at the same text, like NVDA's text infos."""
        return 0 if getattr(other, "text", None) == self.text else -1

    @property
    def isCollapsed(self):
        return True


class FakeHandler:
    """What the entry points use from ``AudioThemesHandler``."""

    def __init__(self, runtime, config_defaults=None):
        self.runtime = runtime
        self._cached_config = dict(config_defaults or {})
        self.active_theme = FakeTheme()
        self.configure_calls = 0
        self.typing_sounds = []
        self.theme_sounds = []
        self.closed = False
        self._closed = False
        self._current_app_name = None
        self._current_url = None
        self._current_window_title = None
        self.disabled_apps = []
        self.themes = [FakeTheme("Default", "Default")]
        self.installed_packs = ["1blueSwitch"]

    def configure(self):
        self.configure_calls += 1

    def close(self):
        self.closed = True
        self._closed = True

    def get_installed_themes(self):
        return list(self.themes)

    def play_typing_sound(self, **kwargs):
        self.typing_sounds.append(kwargs)
        return True

    def play_theme_sound(self, name, *args, **kwargs):
        self.theme_sounds.append(name)
        return True

    def play_clipboard_sound(self, *args, **kwargs):
        return True

    def ensure_themes_dir(self):
        return None


def _build_nvda_controls(wx, module):
    """NVDA's own controls (``gui.nvdaControls``), the three the add-on builds.

    They were one stand-in module, so a list built with
    ``AutoWidthColumnListCtrl`` had no type and no columns: the dialogs that
    show rules and sites could not be checked beyond the attribute existing.
    """

    controls_module = module("gui.nvdaControls")

    class AutoWidthColumnListCtrl(wx.ListCtrl):
        """NVDA's list control: it records the columns the dialog adds."""

        def __init__(self, parent=None, autoSizeColumn=None, itemTextCallable=None, **kwargs):
            super().__init__(parent, **kwargs)
            self.auto_size_column = autoSizeColumn
            self.item_text_callable = itemTextCallable
            self.columns = []
            self.item_count = 0

        def InsertColumn(self, index, heading, width=-1):
            self.columns.append((index, heading, width))
            return index

        def OnGetItemText(self, item, column):
            if self.item_text_callable is None:
                return ""
            return self.item_text_callable(item, column)

        def SetItemCount(self, count):
            self.item_count = count

    class SelectOnFocusSpinCtrl(wx.SpinCtrl):
        """A spin control that selects its text when it takes the focus."""

        def __init__(self, parent=None, *args, **kwargs):
            super().__init__(parent, *args, **kwargs)
            self.focused = 0

        def SetFocus(self):
            self.focused += 1
            return super().SetFocus()

    class CustomCheckListBox(wx.CheckListBox):
        """A check list that keeps its checked items."""

        def __init__(self, parent=None, *args, **kwargs):
            super().__init__(parent, *args, **kwargs)
            self.checked = []

        def Check(self, index, check=True):
            if check and index not in self.checked:
                self.checked.append(index)
            elif not check and index in self.checked:
                self.checked.remove(index)

        def GetCheckedItems(self):
            return list(self.checked)

    controls_module.AutoWidthColumnListCtrl = AutoWidthColumnListCtrl
    controls_module.SelectOnFocusSpinCtrl = SelectOnFocusSpinCtrl
    controls_module.CustomCheckListBox = CustomCheckListBox
    return controls_module


def _build_gui_helper(wx, module):
    """NVDA's ``gui.guiHelper``: the three helpers the add-on builds controls with.

    These used to be one stand-in module, so every control created through
    ``BoxSizerHelper.addLabeledControl``, ``LabeledControlHelper(...).control``
    or ``ButtonHelper.addButton`` was a stand-in too. A dialog built that way
    could not be checked at all: the control had no type, no value and no name,
    and a panel that stopped building one still passed "is it there".

    The controls these helpers return are the same fake widgets ``wx`` gives
    out, so a test can read what the code built and what it did with it. The
    helper surface is larger than what the add-on uses; an attribute nobody
    models stays a stand-in, which is honest about the part that is not covered.
    """

    helper_module = module("gui.guiHelper")

    def make_control(parent, control_class, kwargs):
        control = control_class(parent, **kwargs)
        return control

    class _HelperBase:
        def __init__(self, parent=None, **kwargs):
            self.parent = parent
            self.sizer = kwargs.get("sizer") or wx.BoxSizer(kwargs.get("orientation", 0))

        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)
            value = Stub("gui.guiHelper." + name)
            setattr(self, name, value)
            return value

    class BoxSizerHelper(_HelperBase):
        def addItem(self, item, **kwargs):
            self.sizer.Add(item)
            return item

        def addLabeledControl(self, label, controlClass, **kwargs):
            return self.addItem(make_control(self.parent, controlClass, kwargs))

        def addLabel(self, label, **kwargs):
            control = wx.StaticText(self.parent, -1, label)
            self.sizer.Add(control)
            return control

        def addDialogDismissButtons(self, buttons):
            return buttons

    class LabeledControlHelper(_HelperBase):
        def __init__(self, parent, label, controlClass, **kwargs):
            super().__init__(parent)
            self.label = label
            self.control = make_control(parent, controlClass, kwargs)
            self.sizer.Add(self.control)

    class ButtonHelper(_HelperBase):
        def addButton(self, parent=None, label="", id=-1, callback=None, **kwargs):
            button = wx.Button(parent or self.parent, id, label)
            self.sizer.Add(button)
            return button

        def addToggleButton(self, parent=None, label="", id=-1, callback=None, **kwargs):
            button = wx.ToggleButton(parent or self.parent, id, label)
            self.sizer.Add(button)
            return button

    helper_module.BoxSizerHelper = BoxSizerHelper
    helper_module.LabeledControlHelper = LabeledControlHelper
    helper_module.ButtonHelper = ButtonHelper
    return helper_module


class Harness:
    """One test's runtime, config, handler and plugin.

    ``with harness() as h`` gives a real ``GlobalPlugin`` built by its own
    ``__init__`` against the fakes, plus the fakes to assert on.
    """

    def __init__(self, build_plugin=True, strict_widgets=False):
        self.runtime = Runtime(strict_widgets=strict_widgets)
        self.build_plugin = build_plugin
        self.addon = None
        self.plugin = None
        self.handler = None
        self.config_defaults = {}
        self._saved_modules = {}

    def __enter__(self):
        self.runtime.install()
        self._purge_addon_modules()
        self.addon = self._import_addon()
        entry_point_trace.watch_loaded_addon()
        self._wire()
        if self.build_plugin:
            self.plugin = self.addon.GlobalPlugin()
        return self

    def __exit__(self, *exc_info):
        try:
            if self.plugin is not None:
                self.plugin.terminate()
        except Exception:
            pass
        self._purge_addon_modules()
        self.runtime.uninstall()
        return False

    # -- setup ------------------------------------------------------------
    def _purge_addon_modules(self):
        for name in list(sys.modules):
            if name == "globalPlugins" or name.startswith("globalPlugins."):
                del sys.modules[name]

    def _import_addon(self):
        import importlib

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        return importlib.import_module("globalPlugins.audiothemes")

    def _wire(self):
        addon = self.addon
        runtime = self.runtime
        from globalPlugins.audiothemes import handler as handler_module
        from globalPlugins.audiothemes import utils as utils_module

        self.config_defaults = {
            key: spec_default(spec)
            for key, spec in handler_module.audiothemes_config_defaults.items()
        }
        # Register the spec the way the real handler does in __init__.
        runtime.modules["config"][0].conf.spec["audiothemes"] = (
            handler_module.audiothemes_config_defaults
        )
        self.handler = FakeHandler(runtime, self.config_defaults)
        addon.AudioThemesHandler = lambda *a, **k: self.handler
        # The plugin's events read the module-level handler reference.
        utils_module._handler_ref = self.handler
        utils_module.threadPool = FakeThreadPool(runtime)
        # Never start real threads from the harness.
        addon.check_for_updates_auto = lambda *a, **k: runtime.messages.append(
            ("auto-update-check",)
        )

    # -- helpers -----------------------------------------------------------
    @property
    def conf(self):
        return self.runtime.modules["config"][0].conf

    def section(self, name="audiothemes"):
        return self.conf[name]

    def messages(self):
        return self.runtime.messages

    def last_message(self):
        return self.runtime.last_message()

    def gesture(self, name="kb:a"):
        return Gesture(name)


def harness(build_plugin=True, strict_widgets=False):
    return Harness(build_plugin=build_plugin, strict_widgets=strict_widgets)


# Installed when this module is imported, which is before a test module binds a
# function of the add-on to a name of its own: a wrapper installed later is
# never reached by that binding.
entry_point_trace.install()
