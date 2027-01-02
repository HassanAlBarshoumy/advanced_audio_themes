# -*- coding: UTF-8 -*-
"""One arrow press, one sound: the level the press landed on.

A movement is one utterance, and NVDA calls the control-field hook for every
level it enters, from the outer wrapper inwards.  Every level is recorded, and
only the innermost of them is heard - the element the cursor landed on.  A link
inside a list item is one element with two roles, so that press sounds the link
and nothing else; the list sounds on the press that lands on the list itself.
"""

import importlib
import queue
import unittest

import nvda_runtime as rt


class MovementCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.levels = importlib.import_module("globalPlugins.audiothemes.level_sounds")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.levels._current = None
        self.played = []

    def play(self, tag):
        def _play(batch):
            self.played.append((tag, batch))
        return _play


class TestTheMovement(MovementCase):
    def test_only_the_innermost_level_of_a_movement_sounds(self):
        movement = self.levels.begin()
        self.assertTrue(self.levels.add("list", self.play("list")))
        self.assertTrue(self.levels.add("item", self.play("item")))
        self.assertTrue(self.levels.add("link", self.play("link")))
        self.assertEqual([], self.played, "a level played before the movement ended")
        self.levels.close(movement)
        self.assertEqual(["link"], [tag for tag, _batch in self.played])

    def test_the_innermost_level_is_the_one_the_cursor_landed_on(self):
        # The wrapper comes first, the real element last: the element sounds.
        movement = self.levels.begin()
        self.levels.add("document", self.play("document"))
        self.levels.add("list", self.play("list"))
        self.levels.close(movement)
        self.assertEqual(["list"], [tag for tag, _batch in self.played])

    def test_a_level_is_recorded_once(self):
        movement = self.levels.begin()
        self.assertTrue(self.levels.add("link", self.play("first")))
        self.assertFalse(self.levels.add("link", self.play("second")))
        self.levels.close(movement)
        self.assertEqual(["first"], [tag for tag, _batch in self.played])

    def test_the_sound_carries_the_movement_id(self):
        movement = self.levels.begin()
        self.levels.add("list", self.play("list"))
        self.levels.close(movement)
        self.assertEqual(1, len(self.played))
        self.assertTrue(self.played[0][1])

    def test_two_movements_get_two_batch_ids(self):
        first = self.levels.begin()
        self.levels.add("list", self.play("a"))
        self.levels.close(first)
        second = self.levels.begin()
        self.levels.add("item", self.play("b"))
        self.levels.close(second)
        self.assertEqual(["a", "b"], [tag for tag, _batch in self.played])
        self.assertNotEqual(self.played[0][1], self.played[1][1])

    def test_the_next_press_sounds_the_next_level(self):
        # The sequence the user described: list on one press, item on the next,
        # link on the one after.
        for tag in ("list", "item", "link"):
            movement = self.levels.begin()
            self.levels.add(tag, self.play(tag))
            self.levels.close(movement)
        self.assertEqual(["list", "item", "link"], [tag for tag, _batch in self.played])

    def test_a_sound_recorded_with_no_movement_is_refused(self):
        self.assertFalse(self.levels.add("item", self.play("item")))
        self.assertEqual([], self.played)

    def test_an_unfinished_movement_is_released_by_the_next_one(self):
        self.levels.begin()
        self.levels.add("stale", self.play("stale"))
        self.levels.begin()
        self.assertEqual(["stale"], [tag for tag, _batch in self.played])


class TestOneSoundPerPress(unittest.TestCase):
    """The two paths that sound an element never sound it twice.

    The speech levels collect the element the press landed on, and the
    arrow-navigation dispatch plays the object under the virtual caret.  Both
    are the same element, wrapped differently, so the guard is the element
    itself - role and name - over a window far shorter than the gap between two
    presses.  Every sound reaches the player as one queued task, so the tasks
    queued for a press are the sounds the user hears.
    """

    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.frenzy = importlib.import_module("globalPlugins.audiothemes.frenzy")
        self.levels = importlib.import_module("globalPlugins.audiothemes.level_sounds")
        self.control = self.h.runtime.modules["controlTypes"][0]
        self.levels.reset()
        self.frenzy._last_role_sound = (None, None, None, 0.0)
        self.frenzy.set_role_sound_plugin(self.plugin)
        self.h.handler._cached_config.update(
            {
                "enable_audio_themes": True,
                "arrow_nav_sounds": True,
                "document_role_sounds": True,
                "suppress_container_role_sounds": True,
                "suppress_sounds_while_selecting": True,
                "dedupe_same_object_ms": 0,
            }
        )
        # The plugin throttles navigation sounds to one per 80 ms, and a press
        # in a test happens right after the plugin is built.
        self.plugin._last_play_time = 0
        self.h.runtime.thread_tasks = []

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def sounds(self):
        """What the press handed to the player, one task per sound."""
        return [args[0] for _func, args, _kwargs in self.h.runtime.thread_tasks]

    def tree_interceptor(self):
        class Selection:
            isCollapsed = True

        class TreeInterceptor:
            passThrough = False

            def makeTextInfo(self, position):
                return Selection()

        return TreeInterceptor()

    def landed(self, role, name):
        return rt.FakeObject(name=name, role=role)

    def speech_sound(self, role, name, level=None):
        movement = self.levels.begin()
        attrs = {"role": role, "states": set(), "name": name}
        if level is not None:
            attrs["level"] = level
        self.frenzy._play_role_sound_for_field(attrs, "start_addedToControlFieldStack")
        self.levels.close(movement)

    def navigation_sound(self, role, name):
        self.plugin._dispatch_browse_nav(
            self.landed(role, name),
            self.tree_interceptor(),
            dedupe_mode="browse",
            require_browse=True,
        )

    def press(self, role, name):
        """One press: the speech level path, then the navigation dispatch."""
        self.speech_sound(role, name)
        self.navigation_sound(role, name)

    def test_a_link_sounds_once_in_one_press(self):
        self.press(self.control.Role.LINK, "Home")
        self.assertEqual(1, len(self.sounds()), self.sounds())

    def test_a_button_sounds_once_in_one_press(self):
        self.press(self.control.Role.BUTTON, "Send")
        self.assertEqual(1, len(self.sounds()), self.sounds())

    def test_two_different_elements_both_sound(self):
        self.press(self.control.Role.LINK, "Home")
        self.h.runtime.thread_tasks = []
        self.plugin._last_play_time = 0
        self.press(self.control.Role.BUTTON, "Send")
        self.assertEqual(1, len(self.sounds()), self.sounds())
        self.assertEqual(
            getattr(self.control.Role.BUTTON, "value", self.control.Role.BUTTON),
            self.sounds()[0].get("role"),
        )

    def test_the_same_element_sounds_again_after_the_window(self):
        self.press(self.control.Role.LINK, "Home")
        # A press a moment later: the guard's window is behind us.
        self.levels._last_claim = None
        self.plugin._last_play_time = 0
        self.plugin._last_dedup_obj = None
        self.frenzy._last_role_sound = (None, None, None, 0.0)
        self.h.runtime.thread_tasks = []
        self.press(self.control.Role.LINK, "Home")
        self.assertEqual(1, len(self.sounds()), self.sounds())

    def test_the_switch_off_silences_the_navigation_path(self):
        self.h.handler._cached_config["document_role_sounds"] = False
        self.navigation_sound(self.control.Role.LINK, "Home")
        self.assertEqual([], self.sounds())

    def test_the_switch_off_silences_the_speech_path(self):
        self.h.handler._cached_config["document_role_sounds"] = False
        self.speech_sound(self.control.Role.HEADING, "Title", level=2)
        self.assertEqual([], self.sounds())


class TestTheQueue(unittest.TestCase):
    """The player's queue keeps the newest sound and never writes a warning."""

    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.player = object.__new__(unspoken.UnspokenPlayer)
        self.player._audio_queue = queue.Queue(maxsize=2)
        self.player.wave_player = object()
        self.player._generation = 0
        import threading

        self.player._generation_lock = threading.Lock()
        self.player._last_queue_time = 0.0

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_a_full_queue_drops_the_oldest(self):
        for index in range(4):
            self.player._play_audio_data(b"sound%d" % index)
        self.assertEqual(2, self.player._audio_queue.qsize())
        self.assertEqual(b"sound2", self.player._audio_queue.get_nowait()[1])
        self.assertEqual(b"sound3", self.player._audio_queue.get_nowait()[1])


if __name__ == "__main__":
    unittest.main()
