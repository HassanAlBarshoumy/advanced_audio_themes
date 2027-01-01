# -*- coding: UTF-8 -*-
"""``_`` is the translation function: no scope may bind it and still call it.

``addonHandler.initTranslation()`` injects ``_`` into every module.  Using it
as a throwaway name (``_, stopped = ...``, ``for st, _ in ...``) makes it a
local for the whole function, so every ``_()`` call raises, the error handler
fails a second time, and the user is told nothing.  Two shipped defects came
from exactly this pattern, so the rule is checked across every shipped file and
the two repaired handlers are exercised directly.
"""

import __future__
import ast
import sys
import types
import unittest

import support

SETTINGS = "globalPlugins/audiothemes/settings.py"
PANEL = "AudioThemesSettingsPanel"
METHOD = "onReportMissingSounds"
PACKAGE = "aat_settings_under_test"

# buildVars.py never runs inside NVDA: it is the metadata table the packager and
# xgettext read, and its fake ``_`` exists so the strings stay extractable.
BUILD_TIME_ONLY = {"buildVars.py"}

SCOPE_NODES = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.Lambda,
    ast.ClassDef,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


def bound_underscore(scope):
    """Line numbers where this scope's own body binds the name ``_``."""
    lines = []

    def visit(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == "_":
                # A ``def _`` binds the name in *this* scope, so every ``_()``
                # call beside it resolves to the local fallback instead of the
                # translated builtin. That was the update_checker.py defect.
                lines.append(child.lineno)
                continue
            if isinstance(child, SCOPE_NODES):
                # A nested scope binds its own names; a comprehension is its own
                # scope in Python 3, so neither leaks into this one.
                continue
            if isinstance(child, ast.Name) and child.id == "_":
                if isinstance(child.ctx, ast.Store):
                    lines.append(child.lineno)
            elif isinstance(child, ast.arg) and child.arg == "_":
                lines.append(child.lineno)
            elif isinstance(child, ast.ExceptHandler) and child.name == "_":
                lines.append(child.lineno)
            elif isinstance(child, (ast.Import, ast.ImportFrom)):
                for alias in child.names:
                    if (alias.asname or alias.name.split(".")[0]) == "_":
                        lines.append(child.lineno)
            visit(child)

    visit(scope)
    return lines


def _guards_on_a_missing_builtin(test):
    """``not hasattr(builtins, "_")``: the fallback only runs without a real ``_``."""
    return (
        isinstance(test, ast.UnaryOp)
        and isinstance(test.op, ast.Not)
        and isinstance(test.operand, ast.Call)
        and isinstance(test.operand.func, ast.Name)
        and test.operand.func.id == "hasattr"
        and any(
            isinstance(argument, ast.Name) and argument.id == "builtins"
            for argument in test.operand.args
        )
    )


def _is_name_error(handler):
    test = handler.type
    if isinstance(test, ast.Name):
        return test.id == "NameError"
    return isinstance(test, ast.Tuple) and any(
        isinstance(item, ast.Name) and item.id == "NameError" for item in test.elts
    )


def guarded_fallback_lines(scope):
    """``def _`` lines that only exist when the translated builtin is missing."""
    lines = []
    for node in getattr(scope, "body", []):
        if isinstance(node, ast.If) and _guards_on_a_missing_builtin(node.test):
            candidates = node.body
        elif isinstance(node, ast.Try):
            candidates = [
                statement
                for handler in node.handlers
                if _is_name_error(handler)
                for statement in handler.body
            ]
        else:
            continue
        for statement in candidates:
            if (
                isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
                and statement.name == "_"
            ):
                lines.append(statement.lineno)
    return lines


def _is_attribute_error(handler):
    test = handler.type
    if isinstance(test, ast.Name):
        return test.id == "AttributeError"
    return isinstance(test, ast.Tuple) and any(
        isinstance(item, ast.Name) and item.id == "AttributeError" for item in test.elts
    )


def _is_init_translation(node):
    """``addonHandler.initTranslation()``: the translation function itself."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "initTranslation"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "addonHandler"
    )


def _is_the_installed_builtin(node):
    """``builtins._``, or ``getattr(builtins, "_")``: the catalogue just installed."""
    if (
        isinstance(node, ast.Attribute)
        and node.attr == "_"
        and isinstance(node.value, ast.Name)
        and node.value.id == "builtins"
    ):
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and len(node.args) == 2
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "builtins"
        and isinstance(node.args[1], ast.Constant)
        and node.args[1].value == "_"
    )


def sanctioned_bindings(scope):
    """The two ways a module may keep the translation function for itself.

    ``_ = builtins._`` right after ``addonHandler.initTranslation()`` takes the
    catalogue that call has just installed, so another add-on replacing the
    builtin later cannot take this module's strings away. That, and the
    ``except`` fallback beside it, are the only allowed bindings; ``_ =
    something else`` stays a defect.
    """
    lines = []
    for node in ast.walk(scope):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if (
                isinstance(target, ast.Name)
                and target.id == "_"
                and (
                    _is_init_translation(node.value)
                    or _is_the_installed_builtin(node.value)
                )
            ):
                lines.append(node.lineno)
        elif isinstance(node, ast.Try):
            for handler in node.handlers:
                if not _is_attribute_error(handler):
                    continue
                for statement in handler.body:
                    if (
                        isinstance(statement, ast.Assign)
                        and len(statement.targets) == 1
                        and isinstance(statement.targets[0], ast.Name)
                        and statement.targets[0].id == "_"
                    ):
                        lines.append(statement.lineno)
    return lines


def calls_underscore(scope):
    """Line numbers of ``_()`` calls anywhere inside this scope."""
    return [
        node.lineno
        for node in ast.walk(scope)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_"
    ]


def scopes_of(tree):
    found = [("module", tree)]
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            found.append(("class %s" % node.name, node))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.append(("def %s" % node.name, node))
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            found.append(("comprehension at line %d" % node.lineno, node))
    return found


class TestTranslationShadowing(unittest.TestCase):
    def test_no_scope_binds_the_translation_function(self):
        offenders = []
        for path in support.python_files():
            if path.relative_to(support.ROOT).as_posix() in BUILD_TIME_ONLY:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for label, node in scopes_of(tree):
                allowed = set(guarded_fallback_lines(node)) | set(
                    sanctioned_bindings(node)
                )
                bindings = [line for line in bound_underscore(node) if line not in allowed]
                if not bindings:
                    continue
                calls = calls_underscore(node)
                if calls:
                    offenders.append(
                        "%s: %s binds _ at %s and calls _() at %s"
                        % (
                            path.relative_to(support.ROOT),
                            label,
                            bindings,
                            calls,
                        )
                    )
        self.assertEqual(
            offenders,
            [],
            "a scope rebinds the translation function _:\n" + "\n".join(offenders),
        )


class TestModuleLevelFallbackIsCaught(unittest.TestCase):
    """The guard has to see a module-level ``def _``, not only a local rebind."""

    def offenders(self, source):
        tree = ast.parse(source)
        allowed = set(guarded_fallback_lines(tree))
        return [line for line in bound_underscore(tree) if line not in allowed]

    def test_an_unguarded_module_level_def_is_an_offender(self):
        source = (
            "try:\n"
            "    hook()\n"
            "except Exception:\n"
            "    pass\n"
            'if "_" not in globals():\n'
            "    def _(msg: str) -> str:\n"
            "        return msg\n"
            "def speak():\n"
            '    return _("Downloading Update")\n'
        )
        self.assertEqual([6], self.offenders(source))

    def test_a_guarded_fallback_is_not_an_offender(self):
        source = (
            "import builtins\n"
            'if not hasattr(builtins, "_"):\n'
            "    def _(msg: str) -> str:\n"
            "        return msg\n"
            "def speak():\n"
            '    return _("Downloading Update")\n'
        )
        self.assertEqual([], self.offenders(source))

    def test_a_fallback_after_a_name_error_probe_is_not_an_offender(self):
        source = (
            "try:\n"
            '    _("")\n'
            "except NameError:\n"
            "    def _(msg: str) -> str:\n"
            "        return msg\n"
            "def speak():\n"
            '    return _("Downloading Update")\n'
        )
        self.assertEqual([], self.offenders(source))


class FakeTheme:
    def __init__(self, name, sounds):
        self.name = name
        self.folder = name
        self.sounds = sounds
        self.loaded = 0

    def exists(self):
        return True

    def load(self, player):
        self.loaded += 1


class FakeHandler:
    def __init__(self, themes):
        self.themes = themes

    def get_installed_themes(self):
        return list(self.themes)


class FakeText:
    def __init__(self, value):
        self.value = value


class FakeSizer:
    def __init__(self, orientation=0):
        self.orientation = orientation

    def Add(self, *args, **kwargs):
        return None


class FakeDialog:
    def __init__(self, title=""):
        self.title = title
        self.texts = []
        self.shown = 0

    def SetSizer(self, sizer):
        self.sizer = sizer

    def SetSize(self, size):
        self.size = size

    def ShowModal(self):
        self.shown += 1
        return 5100

    def Destroy(self):
        self.destroyed = True


class FakeWx:
    DEFAULT_DIALOG_STYLE = 1
    RESIZE_BORDER = 2
    VERTICAL = 4
    EXPAND = 8
    ALL = 16
    ALIGN_CENTER = 32
    TE_MULTILINE = 64
    TE_READONLY = 128
    ID_OK = 5100
    OK = 4
    ICON_INFORMATION = 64
    ICON_ERROR = 128

    def __init__(self):
        self.messages = []
        self.dialogs = []

    def MessageBox(self, message, caption="", style=0, parent=None):
        self.messages.append((message, caption))
        return self.OK

    def Dialog(self, parent, title="", style=0):
        dialog = FakeDialog(title)
        self.dialogs.append(dialog)
        return dialog

    def TextCtrl(self, parent, value="", style=0):
        text = FakeText(value)
        parent.texts.append(text)
        return text

    def Button(self, parent, identifier=0, label=""):
        return FakeText(label)

    def BoxSizer(self, orientation=0):
        return FakeSizer(orientation)


def extract_method(relative, class_name, method_name, namespace):
    path = support.ROOT / relative
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name == method_name:
                        module = ast.Module(body=[item], type_ignores=[])
                        ast.fix_missing_locations(module)
                        # The module itself postpones annotation evaluation
                        # (``from __future__ import annotations``); a lone
                        # method node has to be compiled the same way, or its
                        # annotations would be evaluated against the stubs.
                        exec(
                            compile(
                                module,
                                str(path),
                                "exec",
                                flags=__future__.annotations.compiler_flag,
                            ),
                            namespace,
                        )
                        return namespace[method_name]
    raise AssertionError(
        "%s: %s.%s was not found" % (relative, class_name, method_name)
    )


class TestMissingSoundsReport(unittest.TestCase):
    """Defect 3: the report rebound ``_`` and then escaped on its own error."""

    def build(self, themes, state_names=None):
        handler_module = types.ModuleType(PACKAGE + ".handler")
        handler_module.AudioThemesHandler = FakeHandler(themes)
        handler_module.role_int_to_name = {1: "Role One", 2: "Role Two"}
        handler_module.theme_roles = {1: "Role One"}
        handler_module.SpecialProps = [types.SimpleNamespace(value=9001)]
        handler_module.STATE_OFFSET = 10000
        handler_module.state_int_to_name = (
            {0: "focused", 1: "selected"} if state_names is None else state_names
        )
        handler_module.QUICKNAV_PSEUDO_ROLES = []
        package = types.ModuleType(PACKAGE)
        package.__path__ = []
        sys.modules[PACKAGE] = package
        sys.modules[PACKAGE + ".handler"] = handler_module
        self.addCleanup(sys.modules.pop, PACKAGE, None)
        self.addCleanup(sys.modules.pop, PACKAGE + ".handler", None)

        wx_stub = FakeWx()
        namespace = {
            "__builtins__": __builtins__,
            "__file__": str(support.ROOT / SETTINGS),
            "__name__": "_extracted_settings",
            "__package__": PACKAGE,
            "wx": wx_stub,
            "config": types.SimpleNamespace(
                conf={"audiothemes": {"active_theme": "Default"}}
            ),
            "log": support.StubLog(),
            "_": lambda text: text,
        }
        method = extract_method(SETTINGS, PANEL, METHOD, namespace)
        return method, wx_stub

    def test_the_report_lists_the_missing_sounds(self):
        theme = FakeTheme("Default", {1: "a.wav", 10000: "b.wav"})
        method, wx_stub = self.build([theme])

        method(self, None)

        self.assertEqual(wx_stub.messages, [])
        self.assertEqual(len(wx_stub.dialogs), 1)
        dialog = wx_stub.dialogs[0]
        self.assertEqual(dialog.title, "Missing sounds")
        self.assertEqual(dialog.shown, 1)
        text = dialog.texts[0].value
        self.assertIn("2: Role Two", text)
        self.assertIn("10001: 10001", text)
        self.assertIn("9001: 9001", text)
        self.assertIn("\n", text)
        self.assertNotIn("\\n", text)

    def test_a_complete_theme_says_so(self):
        sounds = {1: "a", 2: "b", 10000: "c", 10001: "d", 9001: "e"}
        method, wx_stub = self.build([FakeTheme("Default", sounds)])

        method(self, None)

        self.assertEqual(len(wx_stub.messages), 1)
        self.assertEqual(wx_stub.messages[0][0], "All roles/states have a sound.")
        self.assertEqual(wx_stub.dialogs, [])

    def test_a_broken_report_reaches_the_user(self):
        # A state name that is not a number cannot be offset: the report must
        # show the error instead of escaping into the caller.
        method, wx_stub = self.build(
            [FakeTheme("Default", {1: "a"})],
            state_names={"not a number": "focused"},
        )

        method(self, None)

        self.assertEqual(len(wx_stub.messages), 1)
        self.assertEqual(wx_stub.messages[0][1], "Error")


if __name__ == "__main__":
    unittest.main()
