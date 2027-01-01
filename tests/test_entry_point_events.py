# -*- coding: UTF-8 -*-
"""The nine NVDA event handlers.

NVDA calls these on every focus change, every caret move, every progress-bar
tick and every typed character. They are the add-on's hot path: a wrong branch
here is a sound that plays at the wrong moment (or never), and an exception
here reaches NVDA's event queue rather than the user, so it is logged once and
then invisible.

Each test drives the real handler with a fake NVDA object and asserts both the
observable effect (a sound queued, a speech message) and the state the next
event depends on (the dedupe pointers, the cached app name).
"""

import time
import unittest

import nvda_runtime as rt

COVERS = [
    "globalPlugins.audiothemes:GlobalPlugin.event_gainFocus",
    "globalPlugins.audiothemes:GlobalPlugin.event_becomeNavigatorObject",
    "globalPlugins.audiothemes:GlobalPlugin.event_documentLoadComplete",
    "globalPlugins.audiothemes:GlobalPlugin.event_mouseMove",
    "globalPlugins.audiothemes:GlobalPlugin.event_show",
    "globalPlugins.audiothemes:GlobalPlugin.event_typedCharacter",
    "globalPlugins.audiothemes:GlobalPlugin.event_valueChange",
    "globalPlugins.audiothemes:GlobalPlugin.event_stateChange",
    "globalPlugins.audiothemes:GlobalPlugin.event_nameChange",
]


class NextHandler:
    """NVDA's ``nextHandler``: the next add-on's handler for the same event."""

    def __init__(self, raises=None):
        self.calls = 0
        self.raises = raises

    def __call__(self):
        self.calls += 1
        if self.raises is not None:
            raise self.raises


class EventTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.runtime = self.h.runtime
        self.control = self.runtime.modules["controlTypes"][0]
        self.special = self.h.addon.SpecialProps

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def conf(self, key, value):
        self.h.handler._cached_config[key] = value

    def object(self, **kwargs):
        kwargs.setdefault("role", self.control.Role.BUTTON)
        return rt.FakeObject(**kwargs)

    def tasks(self):
        return self.runtime.thread_tasks

    def sound_tasks(self):
        return [task for task in self.runtime.thread_tasks if task[0].__name__ == "playObject"]

    def assert_plays_one_sound(self, message=""):
        sounds = self.sound_tasks()
        self.assertEqual(1, len(sounds), message)
        return sounds[0][1][0]


class TestGainFocus(EventTestCase):
    def test_focus_queues_one_sound_and_runs_the_next_handler(self):
        obj = self.object(name="OK", location=(10, 20, 30, 40), app="firefox")
        next_handler = NextHandler()
        self.plugin.event_gainFocus(obj, next_handler)
        self.assertEqual(1, next_handler.calls)
        info = self.assert_plays_one_sound()
        self.assertEqual("OK", info["name"])
        self.assertEqual("firefox", info["foreground_app"])
        # The location is only read when something consumes it (3D audio, a
        # placed beacon, screen pan). Nothing does in this configuration, so
        # the key is present but empty; tests/test_snapshot_reads.py covers
        # every caller that does need it.
        self.assertIn("location", info)
        self.assertIsNone(info["location"])

    def test_focus_caches_the_app_name_for_the_keyboard_hook(self):
        self.plugin.event_gainFocus(self.object(app="notepad"), NextHandler())
        self.assertEqual("notepad", self.h.handler._current_app_name)

    def test_focus_with_themes_off_plays_nothing_but_still_tracks_editability(self):
        self.conf("enable_audio_themes", False)
        editable = self.object(role=self.control.Role.EDITABLETEXT, app="word")
        self.plugin.event_gainFocus(editable, NextHandler())
        self.assertEqual([], self.sound_tasks())
        self.assertTrue(self.plugin._last_focus_is_editable)

    def test_readonly_edit_field_is_not_marked_editable(self):
        self.conf("enable_audio_themes", False)
        obj = self.object(
            role=self.control.Role.EDITABLETEXT, states=[self.control.State.READONLY]
        )
        self.plugin.event_gainFocus(obj, NextHandler())
        self.assertFalse(self.plugin._last_focus_is_editable)

    def test_the_same_object_inside_the_dedupe_window_plays_once(self):
        obj = self.object(name="Repeated")
        self.plugin.event_gainFocus(obj, NextHandler())
        self.plugin.event_gainFocus(obj, NextHandler())
        self.assertEqual(1, len(self.sound_tasks()))

    def test_dedupe_can_be_switched_off(self):
        self.conf("dedupe_same_object_ms", 0)
        obj = self.object(name="Repeated")
        self.plugin.event_gainFocus(obj, NextHandler())
        self.plugin.event_gainFocus(obj, NextHandler())
        self.assertEqual(2, len(self.sound_tasks()))

    def test_a_stalled_main_thread_defers_the_sound_instead_of_playing_it(self):
        self.plugin._freeze_suppress_until = time.monotonic() + 5
        obj = self.object(name="Deferred")
        self.plugin.event_gainFocus(obj, NextHandler())
        self.assertEqual([], self.sound_tasks())
        self.assertIs(obj, self.plugin._pending_dispatch_obj)
        self.assertEqual(300, self.runtime.call_laters[-1].milliseconds)

    def test_next_handler_stop_iteration_is_not_swallowed(self):
        with self.assertRaises(StopIteration):
            self.plugin.event_gainFocus(self.object(), NextHandler(raises=StopIteration))

    def test_a_broken_object_does_not_escape_the_handler(self):
        class Broken:
            appModule = None

            @property
            def name(self):
                raise RuntimeError("COM is gone")

            role = 0
            states = ()
            location = None
            windowClassName = ""
            parent = None
            previous = None
            next = None
            positionInfo = None
            UIAElement = None
            treeInterceptor = None

        next_handler = NextHandler()
        self.plugin.event_gainFocus(Broken(), next_handler)
        self.assertEqual(1, next_handler.calls)


class TestBecomeNavigatorObject(EventTestCase):
    def test_navigator_change_queues_a_sound(self):
        obj = self.object(name="Heading", app="edge")
        next_handler = NextHandler()
        self.plugin.event_becomeNavigatorObject(obj, next_handler)
        self.assertEqual(1, next_handler.calls)
        self.assertEqual("edge", self.assert_plays_one_sound()["foreground_app"])

    def test_a_focus_driven_navigator_change_plays_nothing_extra(self):
        obj = self.object(name="Same")
        next_handler = NextHandler()
        self.plugin.event_becomeNavigatorObject(obj, next_handler, isFocus=True)
        self.assertEqual(1, next_handler.calls)
        self.assertEqual([], self.sound_tasks())

    def test_an_object_that_just_gained_focus_is_not_played_twice(self):
        obj = self.object(name="Tabbed")
        self.plugin.event_gainFocus(obj, NextHandler())
        next_handler = NextHandler()
        self.plugin.event_becomeNavigatorObject(obj, next_handler)
        self.assertEqual(1, next_handler.calls, "the navigator handler must still run")
        self.assertEqual(1, len(self.sound_tasks()), "only the focus sound may play")

    def test_the_window_title_is_only_read_when_a_rule_needs_it(self):
        utils = self.h.addon.utils
        original = utils.needs_window_title
        try:
            utils.needs_window_title = lambda: False
            self.plugin.event_becomeNavigatorObject(
                self.object(name="Title", app="chrome"), NextHandler()
            )
            self.assertIsNone(self.h.handler._current_window_title)
            utils.needs_window_title = lambda: True
            self.plugin.event_becomeNavigatorObject(
                self.object(name="Title", app="chrome"), NextHandler()
            )
            self.assertEqual("Title", self.h.handler._current_window_title)
        finally:
            utils.needs_window_title = original

    def test_themes_off_means_no_sound(self):
        self.conf("enable_audio_themes", False)
        self.plugin.event_becomeNavigatorObject(self.object(), NextHandler())
        self.assertEqual([], self.sound_tasks())


class TestDocumentLoadComplete(EventTestCase):
    def test_a_loaded_document_plays_the_loaded_sound(self):
        obj = self.object(name="Page", app="firefox")
        next_handler = NextHandler()
        self.plugin.event_documentLoadComplete(obj, next_handler)
        self.assertEqual(1, next_handler.calls)
        info = self.assert_plays_one_sound()
        self.assertEqual(self.special.loaded, info["snd"])

    def test_themes_off_means_no_sound_but_the_event_still_propagates(self):
        self.conf("enable_audio_themes", False)
        next_handler = NextHandler()
        self.plugin.event_documentLoadComplete(self.object(), next_handler)
        self.assertEqual([], self.sound_tasks())
        self.assertEqual(1, next_handler.calls)


class TestMouseMove(EventTestCase):
    def test_hovering_a_new_object_plays_its_sound(self):
        next_handler = NextHandler()
        self.plugin.event_mouseMove(self.object(name="Link"), next_handler, 10, 10)
        self.assertEqual(1, next_handler.calls)
        self.assertEqual("Link", self.assert_plays_one_sound()["name"])

    def test_moving_within_the_same_object_plays_nothing_more(self):
        obj = self.object(name="Link")
        self.plugin.event_mouseMove(obj, NextHandler(), 10, 10)
        self.plugin.event_mouseMove(obj, NextHandler(), 11, 12)
        self.assertEqual(1, len(self.sound_tasks()))

    def test_a_hover_delay_defers_the_sound_until_the_pointer_rests(self):
        self.conf("mouse_hover_delay", 300)
        obj = self.object(name="Delayed")
        self.plugin.event_mouseMove(obj, NextHandler(), 10, 10)
        self.assertEqual([], self.sound_tasks())
        self.assertEqual(300, self.runtime.call_laters[-1].milliseconds)
        self.assertIs(obj, self.plugin._mouse_hover_obj)

    def test_a_new_object_cancels_the_previous_hover_timer(self):
        self.conf("mouse_hover_delay", 300)
        first = self.object(name="First")
        self.plugin.event_mouseMove(first, NextHandler(), 1, 1)
        pending = self.plugin._mouse_hover_timer
        self.plugin.event_mouseMove(self.object(name="Second"), NextHandler(), 2, 2)
        self.assertTrue(pending.stopped)
        self.assertEqual(2, len([l for l in self.runtime.call_laters if l.milliseconds == 300]))

    def test_mouse_sounds_can_be_switched_off(self):
        self.conf("mouse_sounds_enabled", False)
        self.plugin.event_mouseMove(self.object(name="Quiet"), NextHandler(), 1, 1)
        self.assertEqual([], self.sound_tasks())

    def test_next_handler_stop_iteration_is_not_swallowed(self):
        with self.assertRaises(StopIteration):
            self.plugin.event_mouseMove(self.object(), NextHandler(raises=StopIteration), 0, 0)


class TestShow(EventTestCase):
    def test_a_help_balloon_plays_the_notify_sound(self):
        obj = self.object(role=self.control.Role.HELPBALLOON)
        next_handler = NextHandler()
        self.plugin.event_show(obj, next_handler)
        self.assertEqual(1, next_handler.calls)
        self.assertEqual(self.special.notify, self.assert_plays_one_sound()["snd"])

    def test_an_ordinary_window_plays_nothing(self):
        next_handler = NextHandler()
        self.plugin.event_show(self.object(role=self.control.Role.DIALOG), next_handler)
        self.assertEqual([], self.sound_tasks())
        self.assertEqual(1, next_handler.calls)


class TestTypedCharacter(EventTestCase):
    def test_typing_sounds_play_in_an_edit_field(self):
        self.conf("typing_sounds", True)
        self.plugin._last_focus_is_editable = True
        self.plugin._last_vkCode = 65
        self.plugin._last_extended = False
        next_handler = NextHandler()
        self.plugin.event_typedCharacter(self.object(), next_handler, "a")
        self.assertEqual(1, next_handler.calls)
        self.assertEqual(
            [{"ch": "a", "vkCode": 65, "extended": False}], self.h.handler.typing_sounds
        )

    def test_edit_only_typing_sounds_stay_silent_outside_an_edit_field(self):
        self.conf("typing_sounds", True)
        self.plugin._last_focus_is_editable = False
        self.plugin.event_typedCharacter(self.object(), NextHandler(), "a")
        self.assertEqual([], self.h.handler.typing_sounds)

    def test_edit_only_can_be_switched_off(self):
        self.conf("typing_sounds", True)
        self.conf("typing_sounds_edit_only", False)
        self.plugin._last_focus_is_editable = False
        self.plugin.event_typedCharacter(self.object(), NextHandler(), "a")
        self.assertEqual(1, len(self.h.handler.typing_sounds))

    def test_typing_sounds_off_plays_nothing(self):
        self.conf("typing_sounds", False)
        self.plugin._last_focus_is_editable = True
        self.plugin.event_typedCharacter(self.object(), NextHandler(), "a")
        self.assertEqual([], self.h.handler.typing_sounds)

    def test_a_broken_handler_does_not_stop_the_event(self):
        self.conf("typing_sounds", True)
        self.plugin._last_focus_is_editable = True

        def explode(**kwargs):
            raise RuntimeError("audio device gone")

        self.h.handler.play_typing_sound = explode
        next_handler = NextHandler()
        self.plugin.event_typedCharacter(self.object(), next_handler, "a")
        self.assertEqual(1, next_handler.calls)


class TestStateAndNameChange(EventTestCase):
    """The two handlers that keep the snapshot cache honest.

    NVDA runs a plugin's handler before the object's own, so a handler that
    forgot ``nextHandler`` would silence everything downstream for that event.
    The cache work is invisible to the user; the forwarded event is not.
    """

    def test_state_change_forwards_to_the_next_handler(self):
        next_handler = NextHandler()
        self.plugin.event_stateChange(self.object(), next_handler)
        self.assertEqual(1, next_handler.calls)

    def test_name_change_forwards_to_the_next_handler(self):
        next_handler = NextHandler()
        self.plugin.event_nameChange(self.object(), next_handler)
        self.assertEqual(1, next_handler.calls)

    def test_state_change_forgets_the_cached_snapshot(self):
        # A checkbox the user ticks must sound its new state, not the state it
        # had the first time the add-on looked at it.
        obj = self.object(name="Subscribe", role=self.control.Role.CHECKBOX)
        self.plugin._snapshot_obj(obj, foreground_app="app")
        obj.states.add(self.control.State.CHECKED)
        self.plugin.event_stateChange(obj, NextHandler())
        info = self.plugin._snapshot_obj(obj, foreground_app="app")
        self.assertIn(self.control.State.CHECKED, info["states"])

    def test_name_change_forgets_the_cached_snapshot(self):
        obj = self.object(name="Loading")
        self.plugin._snapshot_obj(obj, foreground_app="app")
        obj.name = "Done"
        self.plugin.event_nameChange(obj, NextHandler())
        info = self.plugin._snapshot_obj(obj, foreground_app="app")
        self.assertEqual("Done", info["name"])


class TestValueChange(EventTestCase):
    def progress_bar(self, value=50, minimum=0, maximum=100):
        obj = self.object(role=self.control.Role.PROGRESSBAR, location=(0, 0, 200, 20))
        obj.value = value
        obj.minimum = minimum
        obj.maximum = maximum
        return obj

    def test_a_progress_bar_tick_plays_a_sound_positioned_by_percentage(self):
        next_handler = NextHandler()
        self.plugin.event_valueChange(self.progress_bar(50), next_handler)
        self.assertEqual(1, next_handler.calls)
        info = self.assert_plays_one_sound()
        self.assertAlmostEqual(0.5, info["progress_percent"])
        self.assertAlmostEqual(0.0, info["progress_angle"])

    def test_the_progress_percentage_is_clamped(self):
        obj = self.progress_bar(value=150)
        self.plugin.event_valueChange(obj, NextHandler())
        info = self.sound_tasks()[0][1][0]
        self.assertEqual(1.0, info["progress_percent"])

    def test_a_percent_string_is_understood(self):
        self.plugin.event_valueChange(self.progress_bar(value="25%"), NextHandler())
        info = self.sound_tasks()[0][1][0]
        self.assertAlmostEqual(0.25, info["progress_percent"])

    def test_ticks_inside_the_debounce_window_are_dropped(self):
        obj = self.progress_bar()
        self.plugin.event_valueChange(obj, NextHandler())
        obj.value = 60
        self.plugin.event_valueChange(obj, NextHandler())
        self.assertEqual(1, len(self.sound_tasks()))

    def test_a_non_progress_object_is_ignored(self):
        next_handler = NextHandler()
        self.plugin.event_valueChange(self.object(role=self.control.Role.SLIDER), next_handler)
        self.assertEqual([], self.sound_tasks())
        self.assertEqual(1, next_handler.calls)

    def test_the_debounce_table_does_not_grow_without_bound(self):
        for index in range(80):
            obj = self.progress_bar()
            obj.value = index
            self.plugin.event_valueChange(obj, NextHandler())
        self.assertLessEqual(len(self.plugin._last_progress_times), 64)
