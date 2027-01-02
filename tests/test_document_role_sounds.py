# -*- coding: UTF-8 -*-
"""The "Sound the element you land on inside documents and web pages" option.

Every test here pins a defect found by measuring the shipped code:

* the role-sound block sat inside the ``not isPhoneticPunctuationEnabled()``
  branch, so turning the rules engine on silenced the option completely;
* a role sound carried no ``name``, so the player's same-name dedupe dropped
  every one of them within 50 ms;
* the worker queue was 30 and refused the newest task, so a burst kept stale
  sounds and lost the current one;
* a role with no file stayed silent although a family sound exists;
* a state sound played *and* the role sound played on top of it, which the
  documentation says cannot happen;
* first/last detection rewrote a role sound into the "first item" sound;
* the throttle compared the attrs dict by identity, which NVDA never reuses;
* a task queued before unload played after the add-on was gone.
"""

import importlib
import os
import threading
import time
import unittest

import nvda_runtime as rt
import support


class FakePlugin:
    """Stands in for the global plugin the hook looks for."""

    def __init__(self, document_role_sounds=True, suppress_container=True):
        self.__module__ = "globalPlugins.audiothemes"
        self.played = []
        self.handler = type("H", (), {})()
        self.handler._cached_config = {
            "document_role_sounds": document_role_sounds,
            "suppress_container_role_sounds": suppress_container,
        }

    def _unspoken_play_role(self, role_val, states, heading_level=None, batch=None, first_or_last=None):
        self.played.append((role_val, heading_level))


class HookCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")
        cls.control = cls.h.runtime.modules["controlTypes"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.frenzy._last_role_sound = (None, None, None, 0.0)
        self.frenzy._last_role_sound_attrs = None
        importlib.import_module("globalPlugins.audiothemes.level_sounds").reset()
        self.engine_on = False
        self.frenzy.isPhoneticPunctuationEnabled = lambda: self.engine_on
        self.frenzy.original_getControlFieldSpeech = lambda *a, **k: []

    def attrs(self, role, name=None, index=None, level=None):
        attrs = {"role": role, "states": set()}
        if name is not None:
            attrs["name"] = name
        if index is not None:
            attrs["indexInGroup"] = index
        if level is not None:
            attrs["level"] = level
        return attrs

    def decision(self, attrs, plugin=None, field_type="start_addedToControlFieldStack"):
        return self.frenzy._control_field_role_sound(
            attrs, field_type, plugin or FakePlugin()
        )


class TestTheRulesEngineNoLongerSilencesTheOption(HookCase):
    def test_the_decision_helper_is_not_behind_the_engine(self):
        # The hook body itself is what moved; the decision helper was always
        # reachable.  This pins the ordering: the sound is requested before the
        # branch on isPhoneticPunctuationEnabled() is taken.
        source = support.read_text("globalPlugins/audiothemes/frenzy.py")
        body = source.split("def _new_getControlFieldSpeech_inner(", 1)[1]
        body = body.split("\n    if not isPhoneticPunctuationEnabled()", 1)[0]
        self.assertIn("_play_role_sound_for_field(attrs, fieldType", body)

    def test_a_button_plays_with_the_engine_on(self):
        plugin = FakePlugin()
        self.frenzy._role_sound_plugin = plugin
        self.engine_on = True
        self.frenzy._play_role_sound_for_field(
            self.attrs(self.control.Role.BUTTON), "start_addedToControlFieldStack"
        )
        self.assertEqual(1, len(plugin.played))

    def test_a_button_plays_with_the_engine_off(self):
        plugin = FakePlugin()
        self.frenzy._role_sound_plugin = plugin
        self.engine_on = False
        self.frenzy._play_role_sound_for_field(
            self.attrs(self.control.Role.BUTTON), "start_addedToControlFieldStack"
        )
        self.assertEqual(1, len(plugin.played))

    def test_a_heading_still_plays_with_the_engine_off(self):
        plugin = FakePlugin()
        self.frenzy._role_sound_plugin = plugin
        self.engine_on = False
        self.frenzy._play_role_sound_for_field(
            self.attrs(self.control.Role.HEADING, level=2),
            "start_addedToControlFieldStack",
        )
        self.assertEqual([(getattr(self.control.Role.HEADING, "value", None), 2)], plugin.played)


class TestOneSoundPerField(HookCase):
    def test_the_same_named_field_twice_plays_once(self):
        plugin = FakePlugin()
        self.frenzy._role_sound_plugin = plugin
        for _ in range(2):
            self.frenzy._play_role_sound_for_field(
                self.attrs(self.control.Role.LINK, name="Home"), "start_relative"
            )
        self.assertEqual(1, len(plugin.played))

    def test_two_different_named_fields_both_play(self):
        plugin = FakePlugin()
        self.frenzy._role_sound_plugin = plugin
        for name in ("Home", "About"):
            self.frenzy._play_role_sound_for_field(
                self.attrs(self.control.Role.LINK, name=name), "start_relative"
            )
        self.assertEqual(2, len(plugin.played))

    def test_a_repeat_after_the_window_plays_again(self):
        plugin = FakePlugin()
        self.frenzy._role_sound_plugin = plugin
        self.frenzy._play_role_sound_for_field(
            self.attrs(self.control.Role.LINK, name="Home"), "start_relative"
        )
        time.sleep(self.frenzy._ROLE_SOUND_THROTTLE_S + 0.02)
        self.frenzy._play_role_sound_for_field(
            self.attrs(self.control.Role.LINK, name="Home"), "start_relative"
        )
        self.assertEqual(2, len(plugin.played))


class TestContainersFollowTheOption(HookCase):
    def test_the_two_paths_share_one_list(self):
        addon = importlib.import_module("globalPlugins.audiothemes")
        self.assertIs(addon._CONTAINER_ROLES, self.frenzy._CONTAINER_ROLES)

    def test_a_document_is_silent_by_default(self):
        self.assertIsNone(
            self.decision(self.attrs(self.control.Role.DOCUMENT), FakePlugin(suppress_container=True))
        )

    def test_a_document_never_sounds_on_the_level_path(self):
        # A wrapper is structure, not a level the cursor stops on: on the level
        # path it is silent whatever the container option says.  The option
        # still decides on the focus path (see test_container_role_sound).
        self.assertIsNone(
            self.decision(self.attrs(self.control.Role.DOCUMENT), FakePlugin(suppress_container=False))
        )


class TestTheOneSwitch(unittest.TestCase):
    """One shipped option covers the whole path, and it is on by default."""

    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")
        self.control = self.h.runtime.modules["controlTypes"][0]

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def plugin(self, config):
        plugin = FakePlugin()
        plugin.handler._cached_config = config
        return plugin

    def decision(self, role, config, level=None):
        attrs = {"role": role, "states": set()}
        if level is not None:
            attrs["level"] = level
        return self.frenzy._control_field_role_sound(
            attrs, "start_addedToControlFieldStack", self.plugin(config)
        )

    def test_the_switch_is_on_when_nothing_is_saved(self):
        self.assertTrue(self.frenzy._document_role_sounds(self.plugin({})))

    def test_off_silences_the_element(self):
        self.assertIsNone(self.decision(self.control.Role.BUTTON, {"document_role_sounds": False}))

    def test_off_silences_the_heading_too(self):
        # "When it is off, nothing at all" - the heading is on this path as well.
        self.assertIsNone(
            self.decision(self.control.Role.HEADING, {"document_role_sounds": False}, level=2)
        )

    def test_on_keeps_the_heading_sound(self):
        self.assertIsNotNone(
            self.decision(self.control.Role.HEADING, {"document_role_sounds": True}, level=2)
        )

    def test_on_gives_the_element_its_sound(self):
        self.assertIsNotNone(
            self.decision(self.control.Role.BUTTON, {"document_role_sounds": True})
        )


class TestPluginPath(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        importlib.import_module("globalPlugins.audiothemes.level_sounds").reset()
        self.plugin = self.h.plugin
        self.handler = self.h.handler
        self.control = self.h.runtime.modules["controlTypes"][0]
        self.played = []
        self.handler.play = lambda obj_info, sound, _pre_resolved_theme=None: self.played.append(sound)
        self.theme = rt.FakeTheme()
        self.handler.get_theme_for_app = lambda app: self.theme
        self.handler._cached_config["document_role_sounds"] = True
        self.handler._cached_config["state_sounds_suppress_role"] = True
        self.handler._cached_config["suppress_container_role_sounds"] = True

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_each_role_sound_request_has_its_own_name(self):
        self.plugin._unspoken_play_role(self.control.Role.LISTITEM.value, set())
        self.plugin._unspoken_play_role(self.control.Role.LISTITEM.value, set())
        queued = [args[0] for _func, args, _kwargs in self.h.runtime.thread_tasks]
        self.assertEqual(2, len(queued))
        self.assertNotEqual(queued[0]["name"], queued[1]["name"])
        self.assertTrue(queued[0]["name"].startswith("role:"))
        self.assertTrue(queued[0]["from_role_sound"])

    def test_a_state_sound_replaces_the_role_sound(self):
        state_key = self.control.State.CHECKED.value + 10000
        role_key = self.control.Role.CHECKBOX.value
        self.theme.sounds = {state_key: "state", role_key: "role"}
        self.plugin.playObject({
            "role": role_key,
            "states": frozenset({self.control.State.CHECKED.value}),
            "foreground_app": "app",
            "from_role_sound": True,
        })
        self.assertEqual([state_key], self.played)

    def test_a_role_sound_is_never_rewritten_to_first_or_last(self):
        self.plugin.getOrder = lambda obj_info, parrole=None, chrole=None: 900
        self.plugin.playObject({
            "role": self.control.Role.LISTITEM.value,
            "states": frozenset(),
            "foreground_app": "app",
            "from_role_sound": True,
        })
        self.assertEqual([self.control.Role.LISTITEM.value], self.played)

    def test_a_queued_sound_does_not_play_after_terminate(self):
        self.plugin.playObject({
            "role": self.control.Role.BUTTON.value,
            "states": frozenset(),
            "foreground_app": "app",
            "from_role_sound": True,
        })
        self.assertEqual(1, len(self.played))
        self.plugin._terminated = True
        self.plugin.playObject({
            "role": self.control.Role.BUTTON.value,
            "states": frozenset(),
            "foreground_app": "app",
            "from_role_sound": True,
        })
        self.assertEqual(1, len(self.played))


class TestQueueKeepsTheNewest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        from globalPlugins.audiothemes import utils

        cls.utils = utils

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        utils = self.utils
        self.reported = []
        self._original_report = utils.report_dropped_task
        utils.report_dropped_task = lambda name, func, tasks: self.reported.append(func)

    def tearDown(self):
        self.utils.report_dropped_task = self._original_report

    def test_a_full_queue_drops_the_oldest_waiting_task(self):
        pool = self.utils.ThreadPool(1, queue_size=2)
        release = threading.Event()
        started = threading.Event()
        ran = []

        def blocker():
            started.set()
            release.wait(5)

        def job(tag):
            ran.append(tag)

        pool.add_task(blocker)
        self.assertTrue(started.wait(5))
        pool.add_task(job, 2)
        pool.add_task(job, 3)
        pool.add_task(job, 4)
        release.set()
        pool.tasks.join()
        pool.shutdown()
        self.assertEqual([3, 4], ran)
        self.assertEqual(1, len(self.reported))

    def test_the_queue_is_bigger_than_it_was(self):
        pool = self.utils.ThreadPool(1)
        self.assertEqual(128, pool.tasks.maxsize)
        pool.shutdown()

    def test_a_burst_of_a_hundred_loses_nothing(self):
        pool = self.utils.ThreadPool(1)
        ran = []
        for i in range(100):
            pool.add_task(ran.append, i)
        pool.tasks.join()
        pool.shutdown()
        self.assertEqual(list(range(100)), ran)


class TestFamilyFallback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        from globalPlugins.audiothemes import handler

        cls.handler = handler
        cls.control = cls.h.runtime.modules["controlTypes"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        # The role-name tables are built from NVDA's own enum at import; this
        # build of the runtime creates roles on demand, so pin the two names
        # these tests use and put the real tables back afterwards.
        self.button = self.control.Role.BUTTON.value
        self.toggle = self.control.Role.TOGGLEBUTTON.value
        self.static = self.control.Role.STATICTEXT.value
        self._names = dict(self.handler.role_int_to_name)
        self._values = dict(self.handler.role_name_to_int)
        self.handler.role_int_to_name.clear()
        self.handler.role_int_to_name.update(
            {self.button: "button", self.toggle: "togglebutton", self.static: "statictext"}
        )
        self.handler.role_name_to_int.clear()
        self.handler.role_name_to_int.update(
            {"button": self.button, "togglebutton": self.toggle, "statictext": self.static}
        )
        self.addCleanup(self._restore)

    def _restore(self):
        self.handler.role_int_to_name.clear()
        self.handler.role_int_to_name.update(self._names)
        self.handler.role_name_to_int.clear()
        self.handler.role_name_to_int.update(self._values)

    def test_every_family_points_at_a_sound_the_theme_ships(self):
        # A family that names a role the shipped theme has no file for would
        # silently never resolve, and the role would stay silent anyway.
        shipped = {
            os.path.splitext(name)[0].lower()
            for name in os.listdir(os.path.join(support.ROOT, "sounds", "roles"))
        }
        for member, family in self.handler.ROLE_FAMILIES.items():
            with self.subTest(member=member):
                self.assertIn(family, shipped)

    def test_a_family_member_borrows_when_its_own_sound_is_missing(self):
        self.assertEqual(
            "button-sound", self.handler.role_family_sound({self.button: "button-sound"}, self.toggle)
        )

    def test_a_role_without_a_family_stays_silent(self):
        self.assertIsNone(
            self.handler.role_family_sound({self.button: "button-sound"}, self.static)
        )

    def test_a_theme_without_the_family_sound_stays_silent(self):
        self.assertIsNone(self.handler.role_family_sound({}, self.toggle))


if __name__ == "__main__":
    unittest.main()
