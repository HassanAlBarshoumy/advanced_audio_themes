# -*- coding: UTF-8 -*-
"""Record which entry points the suite really calls.

``COVERS`` was a declaration: a test module listed the entry point it covered
and the registry test checked the name was written down in both places, so
deleting the test that exercised a script left its claim behind and everything
stayed green.

Recording from outside the add-on does not work: a test that takes the function
at import time keeps the original, and the wrapper is never reached. So the
record happens where the add-on itself is wired:

* the fake ``@script`` decorator records every decorated script as the add-on
  module is imported, which is before any test can hold a reference to it;
* the harness records the plugin's other entry points (its events, its
  ``__init__`` and ``terminate``, the keyboard hook wiring) when it builds the
  plugin, and every module the add-on loads is recorded as it is imported.

``test_zz_entry_point_calls`` is the guard: it runs last and fails when a claim
in the registry was never reached.
"""

import functools
import importlib
import sys

import entry_point_registry

CALLED = set()
_INSTALLED = False

# ``support.load_module`` gives installTasks a name of its own.
ALIASES = {"installTasks": ("audiothemes_install_tasks",)}


def record(fid):
    CALLED.add(fid)


def record_script(func):
    """Wrap a script so calling it records the entry point.

    Done from the ``@script`` decorator, at the add-on's own import time: a
    wrapper installed later is never reached by a test that took the function
    earlier. Recording the declaration instead of the call would have said
    nothing: every decorated script is "recorded" the moment it is imported,
    whether or not a test ever presses it.
    """
    fid = "%s:%s" % (func.__module__, func.__qualname__)

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        CALLED.add(fid)
        return func(*args, **kwargs)

    wrapper._aat_fids = {fid}
    return wrapper


def _already_records(function, fid):
    return fid in getattr(function, "_aat_fids", ())


def _watch_function(fid, function):
    """Wrap ``function`` so calling it records ``fid``, without stacking."""
    if _already_records(function, fid):
        return function

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        CALLED.add(fid)
        return function(*args, **kwargs)

    wrapper._aat_fids = set(getattr(function, "_aat_fids", ())) | {fid}
    return wrapper


def _watch_class(fid, cls):
    original = cls.__init__
    if _already_records(original, fid):
        return

    @functools.wraps(original)
    def __init__(self, *args, **kwargs):
        CALLED.add(fid)
        original(self, *args, **kwargs)

    __init__._aat_fids = set(getattr(original, "_aat_fids", ())) | {fid}
    cls.__init__ = __init__


def watch_module(module):
    """Record every entry point this module holds."""
    name = getattr(module, "__name__", "")
    for fid in entry_point_registry.ENTRY_POINTS:
        module_name, _, qualname = fid.partition(":")
        if name not in (module_name,) + ALIASES.get(module_name, ()):
            continue
        parts = qualname.split(".")
        owner = module
        for part in parts[:-1]:
            owner = getattr(owner, part, None)
            if owner is None:
                break
        else:
            target = getattr(owner, parts[-1], None)
            if target is None:
                continue
            if isinstance(target, type):
                _watch_class(fid, target)
            elif not getattr(target, "_is_script", False):
                # A decorated script is already recorded by the decorator.
                setattr(owner, parts[-1], _watch_function(fid, target))


def watch_loaded_addon():
    """Watch the add-on's submodules that are already imported.

    The package imports its own submodules with a plain ``from . import x``,
    which does not pass through ``importlib.import_module``, so the hook never
    sees them.
    """
    for name, module in list(sys.modules.items()):
        if name == "globalPlugins" or name.startswith("globalPlugins."):
            try:
                watch_module(module)
            except Exception:
                continue


def install():
    """Watch every add-on module, now and as it is imported."""
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True

    original_import = importlib.import_module

    def import_and_watch(name, package=None):
        module = original_import(name, package)
        watch_module(module)
        return module

    importlib.import_module = import_and_watch

    try:
        import support
    except ImportError:  # pragma: no cover - the guard imports it itself
        return
    original_load = support.load_module

    def load_and_watch(*args, **kwargs):
        module = original_load(*args, **kwargs)
        watch_module(module)
        return module

    support.load_module = load_and_watch

    for module in list(sys.modules.values()):
        try:
            watch_module(module)
        except Exception:
            continue
