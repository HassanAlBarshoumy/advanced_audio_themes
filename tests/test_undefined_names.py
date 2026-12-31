# -*- coding: UTF-8 -*-
"""No add-on module may reference a name it never binds.

NVDA loads the add-on at startup, so a name that is used but never imported
raises ``NameError`` for every user and the add-on never appears. The suite
could not see it because nothing imported those modules: the tests read files
with ``ast`` instead of running them.

The check is static on purpose: importing the modules needs a running NVDA.
"""

import ast
import builtins
import symtable
import unittest

import support


def _module_files():
    return [
        path
        for path in support.python_files()
        if "globalPlugins" in path.parts or path.name in {"installTasks.py", "buildVars.py"}
    ]


def _star_imported_modules(tree):
    """Module names a ``from X import *`` imports from, as the last segment."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names):
            if node.module:
                names.add(node.module.rsplit(".", 1)[-1])
    return names


def _module_top_level_names(path, seen=None):
    """أسماء المستوى الأعلى في موديول، ومعاها اللي بيجيبها هو نفسه بـ``import *``."""
    if seen is None:
        seen = set()
    path = path.resolve()
    if path in seen:
        return set()
    seen.add(path)
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
    except (OSError, SyntaxError):
        return set()
    table = symtable.symtable(text, str(path), "exec")
    names = {symbol.get_name() for symbol in table.get_symbols()}
    names |= _star_exported_names(tree, path, seen)
    return names


def _star_exported_names(tree, path, seen=None):
    """الأسماء اللي بتيجي من ``from X import *``: نقرا الموديول نفسه."""
    names = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if not any(alias.name == "*" for alias in node.names):
            continue
        if not node.module or node.level == 0:
            continue
        base = path.parent
        for _ in range(max(0, node.level - 1)):
            base = base.parent
        candidate = base / (node.module.rsplit(".", 1)[-1] + ".py")
        if candidate.is_file():
            names |= _module_top_level_names(candidate, seen)
    return names


def _undefined_names(path):
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(path))
    stars = _star_imported_modules(tree)
    table = symtable.symtable(text, str(path), "exec")
    defined = set()
    for symbol in table.get_symbols():
        if symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace():
            defined.add(symbol.get_name())
    # الأسماء المستخدمة جوه الدوال بتظهر في جداول فرعية، مش في جدول الموديول.
    used = set()
    pending = [table]
    while pending:
        current = pending.pop()
        for symbol in current.get_symbols():
            if symbol.is_referenced() and symbol.is_global() and not symbol.is_declared_global():
                used.add(symbol.get_name())
        pending.extend(current.get_children())
    # ``_`` هو اسم الترجمة اللي ``initTranslation`` بيحقنه وقت التشغيل.
    allowed = set(dir(builtins)) | {
        "__file__", "__name__", "__package__", "__doc__", "__builtins__", "_",
        # أسماء موجودة على ويندوز بس (Linux مش بيعرفها).
        "WindowsError",
    }
    defined |= _star_exported_names(tree, path)
    missing = set()
    for name in used:
        if name in defined or name in allowed:
            continue
        # نجم من ``from X import *`` بيجيب الأسماء لا اسم الموديول نفسه: لو
        # الكود بيستخدم ``common.TextFormat`` فـ``common`` نفسه مش معرّف.
        if name in stars:
            missing.add(name + " (star import does not bind the module name)")
            continue
        missing.add(name)
    return missing


class TestUndefinedNames(unittest.TestCase):
    def test_every_module_only_uses_names_it_binds(self):
        problems = []
        for path in _module_files():
            for name in sorted(_undefined_names(path)):
                problems.append("%s: %s" % (path.relative_to(support.ROOT), name))
        self.assertEqual(problems, [], "names used but never bound:\n" + "\n".join(problems))

    def test_no_module_imports_the_package_init_attribute(self):
        """``from . import __init__`` بيرجّع خاصية الحزمة لا الموديول."""
        problems = []
        for path in _module_files():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                for alias in node.names:
                    if alias.name == "__init__":
                        problems.append("%s:%d" % (path.relative_to(support.ROOT), node.lineno))
        self.assertEqual(problems, [], "package __init__ imported as a module:\n" + "\n".join(problems))
