# -*- coding: UTF-8 -*-
"""Stand-in modules so the add-on sources can be imported outside NVDA.

The suite reads the sources with ``ast`` and never runs them, which is how a
name that is used but never imported (``NameError`` on load, for every user)
survived to a release. Importing the real modules needs NVDA, ``wx`` and the
Windows-only pieces, so this module puts a permissive stand-in in
``sys.modules`` for each of them.

The stand-ins are deliberately dumb: any attribute exists, calling it returns
another stand-in, and any stand-in can be used as a base class. That is enough
for module-level code (constants, decorators, class bodies) to run, which is
where a load-time failure lives. It is not enough to make the add-on work, and
it is not meant to be: nothing here runs a script.
"""

import builtins
import ctypes
import os
import sys
import types

# Every external module the add-on imports at load time. Keep it explicit: a
# missing entry shows up as an ImportError in the test, never as a silent pass.
STUBBED_MODULES = (
    "addonHandler",
    "baseObject",
    "vkCodes",
    "cursorManager",
    "vision",
    "virtualBuffers.gecko_ia2",
    "globalPluginHandler",
    "extensionPoints",
    "synthDriverHandler",
    "speech.sayAll",
    "appModules",
    "editableText",
    "documentBase",
    "IAccessibleHandler",
    "winKernel",
    "winVersion",
    "winConsole",
    "versionInfo",
    "virtualBuffers",
    "textInfos.offsets",
    "speech.types",
    "speech.extensions",
    "speechXml",
    "comInterfaces",
    "comInterfaces.tom",
    "sayAllHandler",
    "touchHandler",
    "updateCheck",
    "bdDetect",
    "displayModel",
    "hwIo",
    "mouseHandler",
    "power",
    "utils",
    "utils.security",
    "zip_utils",
    "unpackLib",
    "screenBitmap",
    "aria",
    "documentBase",
    "browseMode",
    "NVDAHelper",
    "nvdaHelper",
    "addonStore",
    "addonStore.models",
    "addonStore.dataManager",
    "speechDictHandler",
    "speechDictHandler.speechDictVars",
    "speechDictHandler.dictFormatUpgrade",
    "config.configFlags",
    "keyboardHandler",
    "api",
    "appModuleHandler",
    "audioDucking",
    "braille",
    "characterProcessing",
    "config",
    "controlTypes",
    "core",
    "eventHandler",
    "globalCommands",
    "globalVars",
    "gui",
    "gui.guiHelper",
    "gui.nvdaControls",
    "gui.settingsDialogs",
    "inputCore",
    "keyboardHandler",
    "languageHandler",
    "logHandler",
    "mathPres",
    "nvdaControls",
    "nvdaObjects",
    "NVDAObjects",
    "NVDAObjects.IAccessible",
    "NVDAObjects.window",
    "NVDAObjects.behaviors",
    "NVDAObjects.UIA",
    "NVDAObjects.JAB",
    "nvdaObjects.IAccessible",
    "nvdaObjects.window",
    "nvwave",
    "oleTypes",
    "queueHandler",
    "review",
    "scriptHandler",
    "speech",
    "speech.commands",
    "speech.manager",
    "speechDicts",
    "textInfos",
    "tones",
    "ui",
    "UIAHandler",
    "watchdog",
    "winAPI",
    "winUser",
    "wx",
    "wx.lib",
    "wx.lib.newevent",
    "wx.adv",
    "wx.html",
    "wx.lib.scrolledpanel",
    "pywintypes",
    "win32api",
    "win32con",
    "win32gui",
    "win32process",
    "comtypes",
    "comtypes.client",
    "comtypes.gen",
    "sounddevice",
    "requests",
)


_STUB_PATH = "/tmp/nvda-stub-addon"


class StubMeta(type):
    """Metaclass so a stand-in object can also be used as a base class."""

    def __getattr__(cls, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return Stub(cls.__name__ + "." + name)


class Stub(metaclass=StubMeta):
    """Any attribute, any call, any subclassing."""

    def __init__(self, name="stub", *args, **kwargs):
        self._stub_name = name

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return Stub(self._stub_name + "." + name)

    def __call__(self, *args, **kwargs):
        return Stub(self._stub_name + "()")

    def __mro_entries__(self, bases):
        return (StubMeta(self._stub_name.split(".")[-1], (object,), {}),)

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def __bool__(self):
        return False

    # Module-level code often builds paths from what a stub returned
    # (``addonHandler.getCodeAddon().path``); a real directory keeps
    # ``os.path.join`` and the file helpers working.
    def __str__(self):
        return _STUB_PATH

    def __fspath__(self):
        return _STUB_PATH

    def __int__(self):
        return 0

    def __float__(self):
        return 0.0

    def __getitem__(self, key):
        return Stub(self._stub_name + "[]")

    def __setitem__(self, key, value):
        pass

    def __delitem__(self, key):
        pass

    def __contains__(self, item):
        return False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def __add__(self, other):
        return Stub(self._stub_name + "+")

    def __radd__(self, other):
        return Stub(self._stub_name + "+")

    def __hash__(self):
        return id(self)

    def __repr__(self):
        return "<stub %s>" % self._stub_name


class StubModule(types.ModuleType):
    """A module whose every attribute is a stand-in."""

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        value = Stub(self.__name__ + "." + name)
        setattr(self, name, value)
        return value


def _translate(message):
    """What ``addonHandler.initTranslation`` installs as ``builtins._``."""
    return message


class _EnumMember(int):
    """One role or state: an int, with its name and NVDA's label."""

    def __new__(cls, group, name, value, label=None):
        self = super().__new__(cls, value)
        self.group = group
        self.name = name
        self.value = value
        self.displayString = label if label is not None else name.lower()
        return self

    def __repr__(self):
        return "%s.%s" % (self.group, self.name)


class _Enum:
    """``controlTypes.Role``/``State`` from NVDA's own table, and nothing else.

    Without this, a module imported outside the harness (a test that reads the
    add-on's sources rather than building the plugin) got a stand-in for
    ``controlTypes``: every role name existed and every label was a stand-in.
    """

    def __init__(self, group, table):
        self.group = group
        self._members = {
            name: _EnumMember(group, name, value, label)
            for name, (value, label) in table.items()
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
        return {member: member.displayString for member in self._members.values()}


def _control_types_module():
    """A ``controlTypes`` that answers with NVDA's real roles and states."""
    import nvda_control_types

    module = types.ModuleType("controlTypes")
    module.Role = _Enum("Role", nvda_control_types.ROLES)
    module.State = _Enum("State", nvda_control_types.STATES)
    module.roleLabels = module.Role.labels()
    module.stateLabels = module.State.labels()
    role_module = types.ModuleType("controlTypes.role")
    role_module.Role = module.Role
    role_module._roleLabels = module.roleLabels
    state_module = types.ModuleType("controlTypes.state")
    state_module.State = module.State
    state_module._stateLabels = module.stateLabels
    module.role = role_module
    module.state = state_module
    module.OutputReason = _Enum("OutputReason", nvda_control_types.OUTPUT_REASONS)
    module.DescriptionFrom = _Enum("DescriptionFrom", nvda_control_types.DESCRIPTION_FROM)
    return module


def install():
    """Put the stand-ins in ``sys.modules``. Returns what to hand back to ``uninstall``."""
    os.makedirs(_STUB_PATH, exist_ok=True)
    # Every name is replaced, not just the missing ones: another test may have
    # imported a module with the same name, and the add-on must see the stand-in.
    previous_modules = {}
    for name in STUBBED_MODULES:
        previous_modules[name] = sys.modules.get(name)
        if name == "controlTypes":
            # Roles and states are data, not an interface: a stand-in here
            # makes every role name exist and every label a stand-in.
            sys.modules[name] = _control_types_module()
            continue
        module = StubModule(name)
        module.__path__ = []
        sys.modules[name] = module
        parent, _, child = name.rpartition(".")
        if parent and parent in sys.modules:
            setattr(sys.modules[parent], child, module)
    previous_attributes = {}
    # ``WINFUNCTYPE`` is ``CFUNCTYPE`` on Windows and produces a real C type,
    # which ``_fields_`` needs; the DLL loaders only ever get attribute access.
    windows_names = {
        "WINFUNCTYPE": ctypes.CFUNCTYPE,
        "HRESULT": ctypes.c_long,
        "windll": Stub("ctypes.windll"),
        "WinDLL": Stub("ctypes.WinDLL"),
        "oledll": Stub("ctypes.oledll"),
    }
    for name, value in windows_names.items():
        if not hasattr(ctypes, name):
            setattr(ctypes, name, value)
            previous_attributes["ctypes." + name] = None
    # ``initTranslation`` puts ``_`` into builtins inside NVDA; every module
    # calls it at load time, so the stand-in has to do the same.
    if "_" not in builtins.__dict__:
        builtins._ = _translate
        previous_attributes["builtins._"] = None
    return {"modules": previous_modules, "attributes": previous_attributes}


def uninstall(previous):
    """Put back exactly what was there before ``install``."""
    for name, module in previous["modules"].items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module
            parent, _, child = name.rpartition(".")
            if parent and parent in sys.modules:
                setattr(sys.modules[parent], child, module)
    for name in previous["attributes"]:
        owner, _, attribute = name.partition(".")
        target = builtins if owner == "builtins" else ctypes
        target.__dict__.pop(attribute, None)
