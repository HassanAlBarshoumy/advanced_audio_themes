# -*- coding: UTF-8 -*-
"""The focus snapshot must read only what the sound path actually uses.

``_snapshot_obj`` builds a plain dict on the main thread because the worker
thread that plays the sound cannot touch COM. Every property it reads is a COM
call paid on every focus event, so the snapshot reads:

* name, role and states always (the duplicate guard and the state sounds need
  them);
* the location only when the caller asks with ``want_location``: the callers
  that force 3D set ``force_3d`` *after* the snapshot, so the function cannot
  decide that itself;
* the first/last data (parent, previous, next, position info) only when
  first/last detection is on for that role - and the roles it reads for must be
  exactly the roles ``get_order()`` looks at, or a role with prev/next of None
  sounds "first item" on every element;
* the heading level only for a heading.

The key ``location`` is always present, empty when it was not read, because the
sonar and the beacon read it out of the dict.

The last group of tests drives every consumer of the location, because a
snapshot that quietly lost it is a sound that quietly changed.
"""

import time
import types
import unittest

import nvda_runtime as rt

# The properties whose read is a COM call on Windows.
READ_PROPS = frozenset({
    "name",
    "role",
    "states",
    "location",
    "value",
    "description",
    "parent",
    "previous",
    "next",
    "positionInfo",
    "windowClassName",
})


class CountingObject(rt.FakeObject):
    """A fake NVDAObject that records which COM-style properties were read."""

    def __init__(self, *args, **kwargs):
        object.__setattr__(self, "reads", [])
        super().__init__(*args, **kwargs)

    def __getattribute__(self, name):
        if name in READ_PROPS:
            object.__getattribute__(self, "reads").append(name)
        return object.__getattribute__(self, name)

    def read_set(self):
        return set(self.reads)


class NextHandler:
    def __init__(self):
        self.calls = 0

    def __call__(self):
        self.calls += 1


class InlineThread:
    """A thread that runs its target at once, so the sonar sweep is testable."""

    def __init__(self, target=None, name=None, daemon=None):
        self.target = target

    def start(self):
        if self.target is not None:
            self.target()


class SnapshotTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.runtime = self.h.runtime
        self.addon = self.h.addon
        self.control = self.runtime.modules["controlTypes"][0]
        self.special = self.addon.SpecialProps
        self.conf = self.h.handler._cached_config
        # The fake controlTypes builds a role member the first time it is
        # asked for, so the add-on's int -> role-name map is empty at import
        # here, while NVDA's own is complete. Register the roles these tests
        # use so the snapshot sees the names it sees in a real NVDA.
        for name in (
            "BUTTON",
            "LISTITEM",
            "CHECKBOX",
            "HEADING",
            "PROGRESSBAR",
            "TREEVIEWITEM",
            "MENUITEM",
            "TAB",
            "EDITABLETEXT",
        ):
            self.name_role(getattr(self.control.Role, name))
        # The add-on's shipped default for first/last detection: these four
        # roles only (handler.audiothemes_config_defaults["fl_enabled_roles"]).
        self.conf["fl_enabled_roles_set"] = {"listitem", "treeviewitem", "menuitem", "tab"}
        self.conf["universal_fl_enabled"] = True
        self.conf["fl_detection_mode"] = "strict"
        self.conf["audio3d"] = False
        self.conf["progress_pan_mode"] = "progress"
        self.conf["enable_audio_themes"] = True

    def name_role(self, role):
        """Teach the add-on the name of a role, as NVDA's controlTypes does."""
        self.addon.role_int_to_name[role.value] = role.name.lower()
        return role

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def object(self, **kwargs):
        kwargs.setdefault("role", self.control.Role.BUTTON)
        return CountingObject(**kwargs)

    def snapshot(self, obj, **kwargs):
        return self.plugin._snapshot_obj(obj, **kwargs)

    def played(self):
        return [
            task[1][0]
            for task in self.runtime.thread_tasks
            if task[0].__name__ == "playObject"
        ]


class TestSnapshotReads(SnapshotTestCase):
    def test_default_focus_reads_only_name_role_and_states(self):
        obj = self.object(name="OK", location=(10, 20, 30, 40))
        info = self.snapshot(obj, foreground_app="firefox")
        self.assertEqual({"name", "role", "states"}, obj.read_set())
        self.assertEqual("OK", info["name"])
        # The key is there and empty: nothing may see a missing key.
        self.assertIn("location", info)
        self.assertIsNone(info["location"])

    def test_window_class_name_is_never_read(self):
        # Nothing consumed it: it was a COM read on every focus for nothing.
        obj = self.object(windowClassName="Button")
        self.snapshot(obj, foreground_app="app")
        self.assertNotIn("windowClassName", obj.reads)

    def test_the_caller_that_asks_for_the_location_gets_it(self):
        obj = self.object(location=(1, 2, 3, 4))
        info = self.snapshot(obj, foreground_app="app", want_location=True)
        self.assertIn("location", obj.reads)
        self.assertEqual((1, 2, 3, 4), info["location"])

    def test_the_snapshot_never_decides_on_the_configuration_by_itself(self):
        # 3D on, but this caller did not ask: the location is not read. The
        # caller knows whether its sound is 3D before the snapshot exists.
        self.conf["audio3d"] = True
        obj = self.object(location=(1, 2, 3, 4))
        info = self.snapshot(obj, foreground_app="app")
        self.assertNotIn("location", obj.reads)
        self.assertIsNone(info["location"])

    def test_heading_level_is_read_for_a_heading_only(self):
        heading = self.object(role=self.control.Role.HEADING, value="2")
        self.snapshot(heading, foreground_app="app")
        self.assertIn("value", heading.reads)

        button = self.object(role=self.control.Role.BUTTON)
        self.snapshot(button, foreground_app="app")
        self.assertNotIn("value", button.reads)
        self.assertNotIn("description", button.reads)

    def test_a_heading_level_still_maps_to_its_own_sound(self):
        heading = self.object(role=self.control.Role.HEADING, value="2")
        info = self.snapshot(heading, foreground_app="app")
        self.assertEqual(self.special.heading2.value, info["role"])


class TestFirstLastGate(SnapshotTestCase):
    def test_universal_mode_reads_for_a_role_the_user_enabled(self):
        obj = self.object(role=self.control.Role.LISTITEM)
        self.snapshot(obj, foreground_app="app")
        self.assertIn("parent", obj.reads)
        self.assertIn("previous", obj.reads)
        self.assertIn("next", obj.reads)

    def test_universal_mode_skips_a_role_the_user_did_not_enable(self):
        obj = self.object(role=self.control.Role.BUTTON)
        info = self.snapshot(obj, foreground_app="app")
        self.assertNotIn("parent", obj.reads)
        self.assertNotIn("previous", obj.reads)
        self.assertIsNone(info["parent_role"])

    def test_universal_mode_reads_for_every_role_when_the_set_is_all(self):
        self.conf["fl_enabled_roles_set"] = None
        obj = self.object(role=self.control.Role.BUTTON)
        self.snapshot(obj, foreground_app="app")
        self.assertIn("parent", obj.reads)

    def test_legacy_mode_reads_for_a_list_item_even_when_the_filter_excludes_it(self):
        # The regression the reviewer found: legacy detection ignores
        # fl_enabled_roles entirely and only handles listitem/treeviewitem, so
        # gating on the user's filter would leave prev/next None and make
        # every list item sound like the first one.
        self.conf["universal_fl_enabled"] = False
        self.conf["fl_enabled_roles_set"] = {"button"}
        obj = self.object(role=self.control.Role.LISTITEM)
        self.snapshot(obj, foreground_app="app")
        self.assertIn("previous", obj.reads)
        self.assertIn("next", obj.reads)

    def test_legacy_mode_skips_a_role_it_never_handles(self):
        self.conf["universal_fl_enabled"] = False
        obj = self.object(role=self.control.Role.BUTTON)
        self.snapshot(obj, foreground_app="app")
        self.assertNotIn("previous", obj.reads)

    def test_nothing_is_read_when_first_last_detection_is_off(self):
        self.conf["fl_detection_mode"] = "off"
        obj = self.object(role=self.control.Role.LISTITEM)
        self.snapshot(obj, foreground_app="app")
        self.assertNotIn("previous", obj.reads)

    def test_nothing_is_read_when_the_add_on_is_disabled(self):
        self.conf["enable_audio_themes"] = False
        obj = self.object(role=self.control.Role.LISTITEM)
        self.snapshot(obj, foreground_app="app")
        self.assertNotIn("previous", obj.reads)


class TestSnapshotCache(SnapshotTestCase):
    def test_an_unchanged_object_is_not_read_again(self):
        obj = self.object(name="OK")
        first = self.snapshot(obj, foreground_app="app")
        obj.reads.clear()
        second = self.snapshot(obj, foreground_app="app")
        self.assertEqual([], obj.reads)
        self.assertEqual(first["name"], second["name"])

    def test_the_same_object_twice_with_different_flags_is_read_twice(self):
        # A plain focus, then a forced-3D sound on the same object: the second
        # call must not be served the snapshot that has no location.
        obj = self.object(name="OK", location=(1, 2, 3, 4))
        plain = self.snapshot(obj, foreground_app="app")
        self.assertIsNone(plain["location"])

        obj.reads.clear()
        forced = self.snapshot(obj, foreground_app="app", want_location=True)
        self.assertIn("location", obj.reads)
        self.assertEqual((1, 2, 3, 4), forced["location"])

    def test_a_state_change_refreshes_the_snapshot(self):
        # A checkbox that gets ticked must sound the new state, not the state
        # it had the first time it was snapshotted.
        obj = self.object(name="Subscribe", role=self.control.Role.CHECKBOX)
        first = self.snapshot(obj, foreground_app="app")
        self.assertNotIn(self.control.State.CHECKED, first["states"])

        obj.states.add(self.control.State.CHECKED)
        next_handler = NextHandler()
        self.plugin.event_stateChange(obj, next_handler)
        self.assertEqual(1, next_handler.calls)

        second = self.snapshot(obj, foreground_app="app")
        self.assertIn(self.control.State.CHECKED, second["states"])

    def test_a_name_change_refreshes_the_snapshot(self):
        obj = self.object(name="Loading")
        self.snapshot(obj, foreground_app="app")
        obj.name = "Done"
        self.plugin.event_nameChange(obj, NextHandler())
        self.assertEqual("Done", self.snapshot(obj, foreground_app="app")["name"])

    def test_a_value_change_refreshes_the_snapshot(self):
        obj = self.object(role=self.control.Role.HEADING, value="1")
        self.snapshot(obj, foreground_app="app")
        obj.value = "3"
        self.plugin.event_valueChange(obj, NextHandler())
        info = self.snapshot(obj, foreground_app="app")
        self.assertEqual(self.special.heading3.value, info["role"])

    def test_a_snapshot_taken_before_3d_was_enabled_is_not_reused(self):
        # The cache is keyed by the object: a snapshot taken while 3D was off
        # must not answer for the forced-3D sound that follows.
        obj = self.object(name="OK", location=(1, 2, 3, 4))
        self.assertIsNone(self.snapshot(obj, foreground_app="app")["location"])
        self.conf["audio3d"] = True
        self.plugin._on_config_saved()
        info = self.snapshot(
            obj, foreground_app="app", want_location=self.plugin._wants_location()
        )
        self.assertEqual((1, 2, 3, 4), info["location"])

    def test_a_snapshot_taken_before_the_beacon_was_placed_is_not_reused(self):
        obj = self.object(name="OK", location=(1, 2, 3, 4))
        self.assertIsNone(self.snapshot(obj, foreground_app="app")["location"])
        self.runtime.navigator = obj
        self.plugin.script_toggleAudioBeacon(None)
        self.assertTrue(self.plugin._wants_location())
        info = self.snapshot(
            obj, foreground_app="app", want_location=self.plugin._wants_location()
        )
        self.assertEqual((1, 2, 3, 4), info["location"])

    def test_saving_the_configuration_refreshes_the_snapshot(self):
        obj = self.object(location=(7, 8, 9, 10))
        self.snapshot(obj, foreground_app="app")
        self.conf["audio3d"] = True
        self.plugin._on_config_saved()
        self.assertTrue(self.plugin._wants_location())


class TestLocationConsumers(SnapshotTestCase):
    """Every consumer of the location must still receive it."""

    def focus(self, obj):
        self.plugin.event_gainFocus(obj, NextHandler())
        return self.played()

    def test_a_3d_focus_still_carries_the_location(self):
        self.conf["audio3d"] = True
        info = self.focus(self.object(name="OK", location=(10, 20, 30, 40)))[0]
        self.assertEqual((10, 20, 30, 40), info["location"])

    def test_a_plain_focus_does_not_pay_for_the_location(self):
        obj = self.object(name="OK", location=(10, 20, 30, 40))
        info = self.focus(obj)[0]
        self.assertIsNone(info["location"])
        self.assertNotIn("location", obj.reads)

    def test_a_placed_beacon_still_gets_the_location(self):
        self.plugin._audio_beacon_location = (0, 0, 100, 100)
        info = self.focus(self.object(name="OK", location=(10, 20, 30, 40)))[0]
        self.assertEqual((10, 20, 30, 40), info["location"])

    def test_the_beacon_sonar_reads_the_location_out_of_the_dict(self):
        # _play_beacon_sonar reads obj_info["location"]: a missing key would
        # raise inside the worker and the beacon would go silent.
        self.plugin._audio_beacon_location = (0, 0, 100, 100)
        self.plugin._audio_beacon_desktop = (0, 0, 100, 100)
        self.focus(self.object(name="OK", location=(90, 90, 10, 10)))
        beacon_tasks = [
            task for task in self.runtime.thread_tasks if task[0].__name__ == "_play_beacon_sonar"
        ]
        self.assertEqual(1, len(beacon_tasks))
        self.assertEqual((90, 90, 10, 10), beacon_tasks[0][1][0]["location"])

    def test_speak_object_forces_3d_and_carries_the_location(self):
        played = []
        self.plugin.playObject = played.append
        self.runtime.focused = self.object(name="OK", location=(10, 20, 30, 40))
        self.plugin.script_speakObject(None)
        self.assertEqual(1, len(played))
        self.assertTrue(played[0]["force_3d"])
        self.assertEqual((10, 20, 30, 40), played[0]["location"])

    def test_audio_sonar_children_carry_their_location(self):
        played = []
        self.plugin.playObject = played.append
        saved_threading = self.addon.threading
        self.addon.threading = types.SimpleNamespace(Thread=InlineThread)
        try:
            left = self.object(name="Left", location=(0, 0, 100, 100))
            right = self.object(name="Right", location=(500, 0, 100, 100))
            self.runtime.foreground = self.object(name="Window", children=[right, left])
            self.runtime.desktop = self.object(location=(0, 0, 1000, 800))
            self.plugin.script_audioSonar(None)
        finally:
            self.addon.threading = saved_threading
        self.assertEqual(["Left", "Right"], [info["name"] for info in played])
        for info in played:
            self.assertIsNotNone(info["location"])
            self.assertTrue(info["force_3d"])

    def test_a_progress_bar_in_screen_pan_mode_gets_the_location(self):
        self.conf["progress_pan_mode"] = "screen"
        bar = self.object(name="50%", role=self.control.Role.PROGRESSBAR,
                          value="50", location=(100, 10, 200, 20))
        bar.minimum = 0
        bar.maximum = 100
        self.plugin.event_valueChange(bar, NextHandler())
        info = self.played()[0]
        self.assertEqual((100, 10, 200, 20), info["location"])

    def test_a_progress_bar_in_normal_pan_mode_does_not_pay_for_it(self):
        self.conf["progress_pan_mode"] = "progress"
        bar = self.object(name="50%", role=self.control.Role.PROGRESSBAR,
                          value="50", location=(100, 10, 200, 20))
        bar.minimum = 0
        bar.maximum = 100
        self.plugin.event_valueChange(bar, NextHandler())
        info = self.played()[0]
        self.assertIsNone(info["location"])

    def test_the_3d_angles_are_computed_from_the_location(self):
        self.conf["audio3d"] = True
        self.addon._cached_desktop_location = (0, 0, 1000, 800)
        self.addon._cached_desktop_location_time = time.monotonic()
        info = self.snapshot(
            self.object(location=(900, 100, 50, 50)), foreground_app="app", want_location=True
        )
        self.assertNotEqual(0.0, info["earcon_angle_x"])
        self.assertNotEqual(0.0, info["earcon_angle_y"])

    def test_the_3d_angles_stay_zero_without_a_location(self):
        self.conf["audio3d"] = True
        info = self.snapshot(self.object(location=None), foreground_app="app")
        self.assertEqual(0.0, info["earcon_angle_x"])
        self.assertEqual(0.0, info["earcon_angle_y"])


if __name__ == "__main__":
    unittest.main()
