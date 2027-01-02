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
