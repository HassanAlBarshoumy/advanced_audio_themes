# -*- coding: UTF-8 -*-
"""Shared helpers for the repository test suite.

The tests run against the source tree, never against a running NVDA, so the
add-on modules (which import ``wx``, ``addonHandler``, ``config`` ...) cannot be
imported directly.  Everything the tests need is either pure standard-library
code or a single function/constant extracted from a file with ``ast``.
"""

import __future__
import ast
import importlib.util
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    ".git",
    ".gitnexus",
    ".claude",
    "__pycache__",
    "build",
    "dist",
    "tests",
    "pywinsdk",
}


def source_path(relative):
    return ROOT / relative


def read_text(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def python_files():
    """Every Python source file the add-on ships, as absolute paths."""
    found = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                found.append(Path(dirpath) / filename)
    return found


def load_parts(relative, functions=(), constants=(), extra_globals=None):
    """Execute selected module-level functions and constants of a file.

    Only the requested nodes are compiled, so a module that imports ``wx`` or
    NVDA internals can still be unit-tested one function at a time.
    """
    path = ROOT / relative
    tree = ast.parse(path.read_text(encoding="utf-8"))
    wanted_functions = set(functions)
    wanted_constants = set(constants)
    body = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in wanted_functions:
            body.append(node)
        elif isinstance(node, ast.Assign):
            names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if names & wanted_constants:
                body.append(node)
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id in wanted_constants:
                body.append(node)

    missing = (wanted_functions | wanted_constants) - {
        getattr(node, "name", None)
        or next(
            (t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)),
            getattr(getattr(node, "target", None), "id", None),
        )
        for node in body
    }
    if missing:
        raise AssertionError(
            "%s: could not find %s" % (relative, ", ".join(sorted(missing)))
        )

    module = ast.Module(body=body, type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {
        "__file__": str(path),
        "__name__": "_extracted_%s" % path.stem,
        "__builtins__": __builtins__,
    }
    if extra_globals:
        namespace.update(extra_globals)
    # The extracted part does not carry the module's own imports, so evaluate
    # annotations the way the module itself does (as strings) instead of
    # failing on names the extraction left behind.
    exec(
        compile(
            module,
            str(path),
            "exec",
            flags=__future__.annotations.compiler_flag,
            dont_inherit=True,
        ),
        namespace,
    )
    return namespace


class StubLog:
    """Stand-in for NVDA's ``log`` object: records calls, never raises."""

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

    def __getattr__(self, name):
        def _noop(*args, **kwargs):
            return None

        return _noop


def install_stub(name, force=False, **attributes):
    """Register a fake module in ``sys.modules`` and return it.

    By default an existing entry wins, which keeps two test files that stub the
    same module from fighting over it. That default is also a trap: when an
    earlier file leaves its stand-in behind (a setUpClass that raised, a file
    that installs at import time and never restores), the requested stub is
    silently skipped and the module under test binds *that* module instead. The
    failure then shows up somewhere else, in whichever file reads a value from
    it, and only when the suite runs in a particular order.

    ``force=True`` replaces whatever is there. A test that loads a module whose
    correctness depends on the stub it passes -- install tasks, which reads its
    paths from ``globalVars.appArgs.configPath`` -- must use it.
    """
    if name in sys.modules and not force:
        return sys.modules[name]
    module = types.ModuleType(name)
    for key, value in attributes.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def install_namespace_package(name, relative_dir):
    """Register ``relative_dir`` as ``name`` without running its ``__init__.py``.

    NVDA packages carry heavy ``__init__`` modules (``wx``, ``globalPluginHandler``),
    so the real source tree cannot be imported in a test.  A namespace package
    keeps ``from . import sibling`` working for the modules that are loaded.
    """
    module = types.ModuleType(name)
    module.__path__ = [str(ROOT / relative_dir)]
    module.__package__ = name
    sys.modules[name] = module
    return module


def load_module(relative, module_name, namespace_packages=(), stubs=None, force_stubs=False):
    """Import one module file, with optional stubs and namespace packages.

    ``stubs`` maps a module name to the attributes it should expose, and
    ``namespace_packages`` lists ``(package_name, relative_dir)`` pairs that let
    relative imports inside the module resolve to the real source files.

    ``force_stubs`` replaces any module already in ``sys.modules`` under those
    names instead of reusing it, so the loaded module is wired to the stubs
    passed here whatever another test file left behind. See ``install_stub``.
    """
    for name, attributes in (stubs or {}).items():
        install_stub(name, force=force_stubs, **attributes)
    for name, directory in namespace_packages:
        if name not in sys.modules:
            install_namespace_package(name, directory)
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def parse_manifest(relative="manifest.ini"):
    """Return the top-level ``key = value`` pairs of an NVDA manifest."""
    text = read_text(relative)
    values = {}
    lines = text.splitlines()
    index = 0
    assignment = None
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if assignment is None:
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key, value = stripped.split("=", 1)
                assignment = (key.strip(), value.strip())
        if assignment is not None:
            key, value = assignment
            if value.startswith('"""'):
                chunk = value[3:]
                collected = []
                while True:
                    if '"""' in chunk:
                        collected.append(chunk.split('"""', 1)[0])
                        value = "\n".join(collected)
                        break
                    collected.append(chunk)
                    index += 1
                    if index >= len(lines):
                        raise AssertionError("unterminated triple quote in %s" % key)
                    chunk = lines[index]
                values[key] = value
                assignment = None
            else:
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values[key] = value
                assignment = None
        index += 1
    return values


def load_build_vars():
    """Evaluate buildVars.py without importing NVDA (it is standalone)."""
    path = ROOT / "buildVars.py"
    namespace = {"__file__": str(path), "__name__": "buildVars"}
    exec(
        compile(
            path.read_text(encoding="utf-8"),
            str(path),
            "exec",
            flags=__future__.annotations.compiler_flag,
            dont_inherit=True,
        ),
        namespace,
    )
    return namespace


def parse_po(relative_or_path):
    """Return ``[{"msgid": ..., "msgstr": ...}]`` in file order.

    ``msgctxt`` and plural forms are parsed as well, and an entry carries them
    under ``msgctxt``, ``msgid_plural`` and ``msgstr_plural``.  A test that
    only looked at ``msgid``/``msgstr`` would silently skip a contextual or
    plural entry, so the extra fields are read here and every caller can check
    ``po_forms(entry)`` instead of the bare ``msgstr``.
    """
    path = Path(relative_or_path)
    if not path.is_absolute():
        path = ROOT / path
    entries = []
    current = None
    field = None
    plural_index = None

    def new_entry():
        return {"msgid": "", "msgstr": ""}

    def flush():
        nonlocal current, field, plural_index
        if current is not None:
            entries.append(current)
            current = None
            field = None
            plural_index = None

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            flush()
            continue
        if line.startswith("#"):
            continue
        if line.startswith("msgctxt "):
            flush()
            current = new_entry()
            current["msgctxt"] = ast.literal_eval(line[len("msgctxt "):])
            field = "msgctxt"
        elif line.startswith("msgid_plural "):
            if current is None:
                current = new_entry()
            current["msgid_plural"] = ast.literal_eval(line[len("msgid_plural "):])
            field = "msgid_plural"
        elif line.startswith("msgid "):
            if current is None:
                current = new_entry()
            current["msgid"] = ast.literal_eval(line[len("msgid "):])
            field = "msgid"
        elif line.startswith("msgstr["):
            if current is None:
                current = new_entry()
            head, _, rest = line.partition("]")
            plural_index = int(head[len("msgstr["):])
            forms = current.setdefault("msgstr_plural", {})
            forms[plural_index] = ast.literal_eval(rest.strip())
            if plural_index == 0:
                current["msgstr"] = forms[0]
            field = "msgstr_plural"
        elif line.startswith("msgstr "):
            if current is None:
                current = new_entry()
            current["msgstr"] = ast.literal_eval(line[len("msgstr "):])
            field = "msgstr"
        elif line.startswith('"'):
            if current is None:
                continue
            fragment = ast.literal_eval(line)
            if field == "msgstr_plural":
                current["msgstr_plural"][plural_index] += fragment
                if plural_index == 0:
                    current["msgstr"] = current["msgstr_plural"][0]
            elif field in ("msgid", "msgstr", "msgctxt", "msgid_plural"):
                current[field] = current[field] + fragment
    flush()
    return entries


def po_forms(entry):
    """Every translated string of one entry: the singular one and all plurals."""
    forms = [entry.get("msgstr", "")]
    for index in sorted(entry.get("msgstr_plural", {})):
        text = entry["msgstr_plural"][index]
        if text not in forms:
            forms.append(text)
    return forms


def read_mo(relative_or_path):
    """Read a compiled .mo file into ``{msgid: msgstr}``."""
    import struct

    path = Path(relative_or_path)
    if not path.is_absolute():
        path = ROOT / path
    data = path.read_bytes()
    magic, _revision, count, orig_off, trans_off, _hash_size, _hash_off = struct.unpack(
        "<7I", data[:28]
    )
    if magic != 0x950412DE:
        raise AssertionError("%s is not a little-endian .mo file" % path)
    result = {}
    for index in range(count):
        o_len, o_off = struct.unpack("<2I", data[orig_off + index * 8: orig_off + index * 8 + 8])
        t_len, t_off = struct.unpack("<2I", data[trans_off + index * 8: trans_off + index * 8 + 8])
        key = data[o_off: o_off + o_len].decode("utf-8")
        value = data[t_off: t_off + t_len].decode("utf-8")
        result[key] = value
    return result


def source_strings():
    """Every literal passed to ``_()`` anywhere in the shipped sources."""
    strings = set()
    for path in python_files():
        if path.name == "buildVars.py":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "_"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                strings.add(node.args[0].value)
    strings.discard("")
    return strings


def locale_dirs():
    base = ROOT / "locale"
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if (p / "LC_MESSAGES" / "nvda.po").is_file())
