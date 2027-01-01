# -*- coding: UTF-8 -*-
"""The focus snapshot must read only what the sound path actually uses.

``_snapshot_obj`` builds a plain dict on the main thread because the worker
thread that plays the sound cannot touch COM. Every property it reads is a COM
call paid on every focus event, so the snapshot reads:

* name, role and states always (the duplicate guard and the state sounds need
  them);
* the location only when something consumes it: 3D audio, a placed beacon, a
  forced 3D sound, or a progress bar in screen pan mode;
* the first/last data (parent, previous, next, position info) only when
  first/last detection is on and the user enabled it for that role;
* the heading level only for a heading.

The cache below the snapshot must never serve an object that has changed: the
tests at the bottom drive the state, name and value change events.
"""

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


class SnapshotTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.runtime = self.h.runtime
        self.control = self.runtime.modules["controlTypes"][0]
        self.special = self.h.addon.SpecialProps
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

    def name_role(self, role):
        """Teach the add-on the name of a role, as NVDA's controlTypes does."""
        self.h.addon.role_int_to_name[role.value] = role.name.lower()
        return role

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def object(self, **kwargs):
        kwargs.setdefault("role", self.control.Role.BUTTON)
        return CountingObject(**kwargs)

    def snapshot(self, obj, **kwargs):
        return self.plugin._snapshot_obj(obj, **kwargs)


class TestSnapshotReads(SnapshotTestCase):
    def test_default_focus_reads_only_name_role_and_states(self):
        obj = self.object(name="OK", location=(10, 20, 30, 40))
        info = self.snapshot(obj, foreground_app="firefox")
        self.assertEqual({"name", "role", "states"}, obj.read_set())
        self.assertEqual("OK", info["name"])
        self.assertIsNone(info["location"])

    def test_window_class_name_is_never_read(self):
        # Nothing consumed it: it was a COM read on every focus for nothing.
        obj = self.object(windowClassName="Button")
        self.snapshot(obj, foreground_app="app")
        self.assertNotIn("windowClassName", obj.reads)

    def test_location_is_read_for_3d_audio(self):
        self.conf["audio3d"] = True
        obj = self.object(location=(10, 20, 30, 40))
        info = self.snapshot(obj, foreground_app="app")
        self.assertIn("location", obj.reads)
        self.assertEqual((10, 20, 30, 40), info["location"])

    def test_location_is_read_when_a_beacon_is_placed(self):
        self.plugin._audio_beacon_location = (0, 0, 100, 100)
        obj = self.object(location=(10, 20, 30, 40))
        info = self.snapshot(obj, foreground_app="app")
        self.assertIn("location", obj.reads)
        self.assertEqual((10, 20, 30, 40), info["location"])

    def test_location_is_read_for_a_progress_bar_in_screen_pan_mode(self):
        self.conf["progress_pan_mode"] = "screen"
        obj = self.object(role=self.control.Role.PROGRESSBAR, location=(0, 0, 5, 5))
        self.snapshot(obj, foreground_app="app")
        self.assertIn("location", obj.reads)

    def test_progress_bar_in_normal_pan_mode_does_not_read_location(self):
        self.conf["progress_pan_mode"] = "progress"
        obj = self.object(role=self.control.Role.PROGRESSBAR, location=(0, 0, 5, 5))
        self.snapshot(obj, foreground_app="app")
        self.assertNotIn("location", obj.reads)

    def test_a_caller_that_needs_the_location_gets_it(self):
        # speakObject and audio sonar force 3D on the sound they play.
        obj = self.object(location=(1, 2, 3, 4))
        info = self.snapshot(obj, foreground_app="app", need_location=True)
        self.assertIn("location", obj.reads)
        self.assertEqual((1, 2, 3, 4), info["location"])

    def test_first_last_data_is_read_for_an_enabled_role(self):
        self.conf["fl_detection_mode"] = "strict"
        self.conf["fl_enabled_roles_set"] = {"listitem"}
        obj = self.object(role=self.control.Role.LISTITEM)
        self.snapshot(obj, foreground_app="app")
        self.assertIn("parent", obj.reads)
        self.assertIn("previous", obj.reads)
        self.assertIn("next", obj.reads)

    def test_first_last_data_is_not_read_for_a_role_the_user_did_not_enable(self):
        self.conf["fl_detection_mode"] = "strict"
        self.conf["fl_enabled_roles_set"] = {"listitem"}
        obj = self.object(role=self.control.Role.BUTTON)
        info = self.snapshot(obj, foreground_app="app")
        self.assertNotIn("parent", obj.reads)
        self.assertNotIn("previous", obj.reads)
        self.assertIsNone(info["parent_role"])

    def test_first_last_data_is_not_read_when_detection_is_off(self):
        self.conf["fl_detection_mode"] = "off"
        self.conf["fl_enabled_roles_set"] = {"listitem"}
        obj = self.object(role=self.control.Role.LISTITEM)
        self.snapshot(obj, foreground_app="app")
        self.assertNotIn("parent", obj.reads)
        self.assertNotIn("previous", obj.reads)

    def test_first_last_data_is_read_for_every_role_when_the_set_is_all(self):
        self.conf["fl_detection_mode"] = "strict"
        self.conf["fl_enabled_roles_set"] = None
        obj = self.object(role=self.control.Role.BUTTON)
        self.snapshot(obj, foreground_app="app")
        self.assertIn("parent", obj.reads)

    def test_heading_level_is_read_for_a_heading_only(self):
        heading = self.object(role=self.control.Role.HEADING, value="2")
        self.snapshot(heading, foreground_app="app")
        self.assertIn("value", heading.reads)

        button = self.object(role=self.control.Role.BUTTON)
        self.snapshot(button, foreground_app="app")
        self.assertNotIn("value", button.reads)
        self.assertNotIn("description", button.reads)

    def test_a_heading_level_still_maps_to_its_own_sound(self):
        # The level still reaches the player: the sound of heading 2 plays,
        # not the generic heading sound.
        heading = self.object(role=self.control.Role.HEADING, value="2")
        info = self.snapshot(heading, foreground_app="app")
        self.assertEqual(self.special.heading2.value, info["role"])


class TestSnapshotCache(SnapshotTestCase):
    def test_an_unchanged_object_is_not_read_again(self):
        obj = self.object(name="OK")
        first = self.snapshot(obj, foreground_app="app")
        obj.reads.clear()
        second = self.snapshot(obj, foreground_app="app")
        self.assertEqual([], obj.reads)
        self.assertEqual(first["name"], second["name"])

    def test_a_different_caller_does_not_reuse_the_other_callers_snapshot(self):
        obj = self.object(location=(1, 2, 3, 4))
        self.snapshot(obj, foreground_app="app")
        obj.reads.clear()
        info = self.snapshot(obj, foreground_app="app", need_location=True)
        self.assertIn("location", obj.reads)
        self.assertEqual((1, 2, 3, 4), info["location"])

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

    def test_saving_the_configuration_refreshes_the_snapshot(self):
        obj = self.object(location=(7, 8, 9, 10))
        self.assertIsNone(self.snapshot(obj, foreground_app="app")["location"])
        self.conf["audio3d"] = True
        self.plugin._on_config_saved()
        self.assertEqual((7, 8, 9, 10), self.snapshot(obj, foreground_app="app")["location"])

    def test_a_state_change_still_runs_the_next_handler_once(self):
        obj = self.object(role=self.control.Role.CHECKBOX)
        next_handler = NextHandler()
        self.plugin.event_stateChange(obj, next_handler)
        self.plugin.event_nameChange(obj, next_handler)
        self.assertEqual(2, next_handler.calls)


if __name__ == "__main__":
    unittest.main()
