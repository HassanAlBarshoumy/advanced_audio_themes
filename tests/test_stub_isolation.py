# -*- coding: UTF-8 -*-
"""Stubbing must not depend on what another test file left behind.

``support.install_stub`` used to keep whatever module was already in
``sys.modules``. One test file installing the NVDA stand-ins at import time and
never restoring them was enough to break ``test_install_tasks``: its
``installTasks`` module bound the stand-in's ``configPath``
(``/tmp/nvda-stub-addon``) instead of the test's own folder, and eight tests
failed -- but only when the suite ran in one order, and never when the file ran
alone.

These tests pin the two halves of the fix: the default still lets an existing
module win (so two files stubbing the same name do not fight), and
``force_stubs`` really replaces it, with the module under test wired to the
stubs it was given.
"""

import os
import sys
import tempfile
import types
import unittest

import support


class ForeignModules:
    """Put a stand-in in ``sys.modules`` the way a leaking test file would."""

    def __init__(self, names, config_path):
        self.names = list(names)
        self.config_path = config_path
        self.saved = {}

    def __enter__(self):
        os.makedirs(self.config_path, exist_ok=True)
        foreign = types.ModuleType("globalVars")
        foreign.appArgs = types.SimpleNamespace(configPath=self.config_path)
        conf = types.ModuleType("config")
        conf.conf = object()
        addon_handler = types.ModuleType("addonHandler")
        addon_handler.initTranslation = lambda: None
        addon_handler.getAvailableAddons = lambda: []
        log_handler = types.ModuleType("logHandler")
        log_handler.log = support.StubLog()
        for name, module in (
            ("globalVars", foreign),
            ("config", conf),
            ("addonHandler", addon_handler),
            ("logHandler", log_handler),
        ):
            self.saved[name] = sys.modules.get(name)
            sys.modules[name] = module
        return self

    def __exit__(self, *exc_info):
        for name, previous in self.saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous
        return False


class StubIsolationCase(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.probe_modules = []
        self.addCleanup(self._drop_probe_modules)

    def _drop_probe_modules(self):
        for name in self.probe_modules:
            sys.modules.pop(name, None)

    def load_install_tasks(self, name, config_path, force):
        tasks = support.load_module(
            "installTasks.py",
            name,
            stubs={
                "globalVars": {"appArgs": types.SimpleNamespace(configPath=config_path)},
                "addonHandler": {
                    "initTranslation": lambda: None,
                    "getAvailableAddons": lambda: [],
                },
                "config": {"conf": types.SimpleNamespace()},
                "logHandler": {"log": support.StubLog()},
            },
            force_stubs=force,
        )
        self.probe_modules.append(name)
        return tasks


class TestInstallStub(StubIsolationCase):
    def test_an_existing_module_wins_by_default(self):
        name = "aat_probe_shared"
        existing = types.ModuleType(name)
        sys.modules[name] = existing
        self.addCleanup(sys.modules.pop, name, None)
        self.assertIs(existing, support.install_stub(name, value=1))

    def test_force_replaces_an_existing_module(self):
        name = "aat_probe_forced"
        existing = types.ModuleType(name)
        sys.modules[name] = existing
        self.addCleanup(sys.modules.pop, name, None)
        installed = support.install_stub(name, force=True, value=1)
        self.assertIsNot(existing, installed)
        self.assertIs(installed, sys.modules[name])
        self.assertEqual(1, installed.value)

    def test_force_installs_when_nothing_is_there(self):
        name = "aat_probe_fresh"
        installed = support.install_stub(name, force=True, value=2)
        self.addCleanup(sys.modules.pop, name, None)
        self.assertIs(installed, sys.modules[name])
        self.assertEqual(2, installed.value)


class TestLoadModuleIsolation(StubIsolationCase):
    def test_force_stubs_wire_the_module_to_the_stubs_it_was_given(self):
        wanted = os.path.join(self.root.name, "wanted")
        left_behind = os.path.join(self.root.name, "left-behind")
        with ForeignModules(("globalVars", "config", "addonHandler", "logHandler"), left_behind):
            tasks = self.load_install_tasks("aat_probe_tasks_forced", wanted, force=True)
        self.assertEqual(os.path.join(wanted, "audio-themes"), tasks.THEMES_DIR)
        self.assertEqual(
            os.path.join(wanted, "audio-themes-typing-sounds"), tasks.TYPING_SOUNDS_DIR
        )
        self.assertNotIn(left_behind, tasks.THEMES_DIR)

    def test_without_force_a_left_behind_module_is_reused(self):
        # The old behaviour, kept on purpose and documented here: without the
        # flag the module under test binds whatever was already installed. This
        # is the failure the flag exists to avoid.
        wanted = os.path.join(self.root.name, "wanted2")
        left_behind = os.path.join(self.root.name, "left-behind2")
        with ForeignModules(("globalVars", "config", "addonHandler", "logHandler"), left_behind):
            tasks = self.load_install_tasks("aat_probe_tasks_reused", wanted, force=False)
        self.assertEqual(os.path.join(left_behind, "audio-themes"), tasks.THEMES_DIR)

    def test_the_real_install_tasks_module_is_wired_to_its_own_folder(self):
        # The file itself must use force_stubs: this is the assertion that
        # fails if that argument is ever dropped from test_install_tasks.
        import test_install_tasks

        self.assertEqual(
            os.path.join(test_install_tasks.CONFIG_PATH, "audio-themes"),
            test_install_tasks.TASKS.THEMES_DIR,
        )
