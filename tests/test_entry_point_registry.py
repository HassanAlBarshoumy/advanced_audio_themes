# -*- coding: UTF-8 -*-
"""Every entry point in the map is still there, and still has a test.

The map counted 81 entry points in v9.53 and the coverage run showed three of
them executed by the suite. The tests in this group brought that to 81, and the
two snapshot-cache event handlers added since make 83. This
module is the guard on that claim: it resolves every entry point against the
real code, and it cross-checks the claim in each test module's ``COVERS`` list
in both directions.

A rename, a deletion, a new script, or a test module that drops a claim fails
here rather than silently shrinking what the suite covers.
"""

import importlib
import unittest
from collections import Counter

import entry_point_registry
import nvda_runtime as rt

PACKAGE = "globalPlugins"

# Modules that claim entry points through a COVERS list.
CLAIMING_MODULES = (
    "test_entry_point_bootstrap",
    "test_entry_point_events",
    "test_entry_point_dialogs",
    "test_entry_point_updates",
    "test_entry_point_scripts_core",
    "test_entry_point_scripts_engines",
)

# Scripts that NVDA never binds a gesture to directly, so they carry no
# @script decorator. Each one is dispatched by the add-on's own table:
# BrowserNav replaces the browse-mode script table and calls these by name,
# and the command layer calls script_error when a key is not a command.
EXEMPT_FROM_DECORATOR = {
    "globalPlugins.audiothemes:GlobalPlugin.script_error": "called by the command layer's getScript wrapper",
}
for _name in (
    "script_copyJupyterText",
    "script_editJupyter",
    "script_goBack",
    "script_moveToChild",
    "script_moveToNextParent",
    "script_moveToNextSibling",
    "script_moveToParent",
    "script_moveToPreviousChild",
    "script_moveToPreviousSibling",
    "script_rotor",
    "script_toggleOption",
):
    EXEMPT_FROM_DECORATOR[
        "globalPlugins.audiothemes.browserNavEngine:BrowserNavMixin." + _name
    ] = "dispatched by BrowserNav's own browse-mode script table"

EXPECTED_BY_KIND = {
    "global-plugin": 1,
    "install-task": 2,
    "keyboard-hook-wiring": 2,
    "nvda-event": 9,
    "nvda-script": 58,
    "settings-panel": 4,
    "settings-panel-wiring": 2,
    "update-checker": 5,
}


def resolve(fid):
    """Return the object an entry-point id points at, or raise AttributeError."""
    module_name, _, qualname = fid.partition(":")
    module = importlib.import_module(module_name)
    target = module
    for part in qualname.split("."):
        target = getattr(target, part)
    return target


class TestEntryPointRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_the_inventory_matches_the_documented_distribution(self):
        counts = Counter(kind for kind, _ in entry_point_registry.ENTRY_POINTS.values())
        self.assertEqual(EXPECTED_BY_KIND, dict(counts))
        self.assertEqual(83, len(entry_point_registry.ENTRY_POINTS))

    def test_every_entry_point_still_exists_in_the_code(self):
        missing = []
        for fid in entry_point_registry.ENTRY_POINTS:
            try:
                target = resolve(fid)
            except (ImportError, AttributeError) as error:
                missing.append("%s (%s)" % (fid, error))
                continue
            if not callable(target):
                missing.append("%s is not callable" % fid)
        self.assertEqual([], missing, "entry points that no longer resolve:\n" + "\n".join(missing))

    def test_every_script_is_either_decorated_or_reached_by_its_own_table(self):
        # A script NVDA binds needs @script; one the add-on dispatches itself
        # is reached through its own table, and is listed in EXEMPT with the
        # reason. An unlisted undecorated script would be dead code.
        undecorated = []
        for fid, (kind, _) in entry_point_registry.ENTRY_POINTS.items():
            if kind != "nvda-script":
                continue
            if fid in EXEMPT_FROM_DECORATOR:
                continue
            target = resolve(fid)
            if not getattr(target, "_is_script", False):
                undecorated.append(fid)
        self.assertEqual([], undecorated, "scripts without @script:\n" + "\n".join(undecorated))

    def test_the_decorator_exemptions_are_still_needed(self):
        stale = []
        for fid in EXEMPT_FROM_DECORATOR:
            if getattr(resolve(fid), "_is_script", False):
                stale.append(fid)
        self.assertEqual([], stale, "scripts that are decorated now:\n" + "\n".join(stale))

    def test_every_claim_names_a_test_module_that_claims_it_back(self):
        problems = []
        for fid, (kind, owner) in entry_point_registry.ENTRY_POINTS.items():
            module = importlib.import_module(owner)
            covers = getattr(module, "COVERS", None)
            if covers is None:
                if owner not in ("test_install_tasks",):
                    problems.append("%s: %s has no COVERS list" % (fid, owner))
                continue
            if fid not in covers:
                problems.append("%s is claimed by %s but missing from its COVERS" % (fid, owner))
        self.assertEqual([], problems, "\n".join(problems))

    def test_no_test_module_claims_something_outside_the_registry(self):
        problems = []
        for name in CLAIMING_MODULES:
            module = importlib.import_module(name)
            for fid in module.COVERS:
                if fid not in entry_point_registry.ENTRY_POINTS:
                    problems.append("%s claims %s, which is not an entry point" % (name, fid))
        self.assertEqual([], problems, "\n".join(problems))

    def test_the_claiming_modules_cover_the_whole_registry(self):
        claimed = set()
        for name in CLAIMING_MODULES:
            module = importlib.import_module(name)
            claimed.update(module.COVERS)
        unclaimed = sorted(set(entry_point_registry.ENTRY_POINTS) - claimed)
        # The two install tasks are covered by the existing install-tasks test.
        self.assertEqual(
            ["installTasks:onInstall", "installTasks:onUninstall"], unclaimed
        )
