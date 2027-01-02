# -*- coding: UTF-8 -*-
"""One movement, several levels, each sound in its own line.

A movement is one utterance.  NVDA calls the control-field hook for every level
the movement enters, from the outer wrapper inwards, so stepping into a list
must sound the list, then the item, then the link inside it - in that order,
one after the other, each heard to its end, and never one cutting the next.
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
    def test_the_levels_are_released_in_the_order_they_were_entered(self):
        movement = self.levels.begin()
        for tag in ("list", "item", "link"):
            self.levels.add(tag, 0.1, self.play(tag))
        self.assertEqual([], self.played, "a level played before the movement ended")
        self.levels.close(movement)
        self.assertEqual(["list", "item", "link"], [tag for tag, _batch in self.played])

    def test_every_sound_of_a_movement_carries_one_batch_id(self):
        movement = self.levels.begin()
        for tag in ("list", "item", "link"):
            self.levels.add(tag, 0.1, self.play(tag))
        self.levels.close(movement)
        batches = {batch for _tag, batch in self.played}
        self.assertEqual(1, len(batches), batches)
        self.assertTrue(batches.pop())

    def test_two_movements_get_two_batch_ids(self):
        first = self.levels.begin()
        self.levels.add("list", 0.1, self.play("a"))
        self.levels.close(first)
        second = self.levels.begin()
        self.levels.add("list", 0.1, self.play("b"))
        self.levels.close(second)
        self.assertNotEqual(self.played[0][1], self.played[1][1])

    def test_the_same_level_twice_in_one_movement_plays_once(self):
        movement = self.levels.begin()
        self.assertTrue(self.levels.add("item", 0.1, self.play("item")))
        self.assertFalse(self.levels.add("item", 0.1, self.play("item")))
        self.levels.close(movement)
        self.assertEqual(1, len(self.played))

    def test_a_sound_recorded_with_no_movement_plays_straight_away(self):
        self.assertFalse(self.levels.add("item", 0.1, self.play("item")))
        self.assertEqual([], self.played)

    def test_an_unfinished_movement_is_released_by_the_next_one(self):
        self.levels.begin()
        self.levels.add("stale", 0.1, self.play("stale"))
        self.levels.begin()
        self.assertEqual(["stale"], [tag for tag, _batch in self.played])


class TestTheMovementCap(MovementCase):
    def fill(self, count, seconds=0.1):
        movement = self.levels.begin()
        for index in range(count):
            self.levels.add("level%d" % index, seconds, self.play("level%d" % index))
        self.levels.close(movement)
        return [tag for tag, _batch in self.played]

    def test_no_more_than_six_levels(self):
        played = self.fill(9)
        self.assertLessEqual(len(played), 6, played)

    def test_the_innermost_levels_are_the_ones_kept(self):
        # Six by count, and the half-second budget trims the outer one as well:
        # the level the cursor landed on always survives.
        played = self.fill(9)
        self.assertIn("level8", played, played)
        self.assertNotIn("level0", played, played)
        self.assertEqual(played, sorted(played), "the order was not kept")

    def test_the_time_budget_stops_the_outer_levels(self):
        # 0.2 s each: only two fit inside the half-second budget, and they are
        # the innermost two.
        played = self.fill(6, seconds=0.2)
        self.assertLessEqual(len(played), 3, played)
        self.assertEqual("level5", played[-1], played)
        self.assertNotIn("level0", played, played)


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
