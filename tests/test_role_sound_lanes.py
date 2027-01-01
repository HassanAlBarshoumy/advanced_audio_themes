# -*- coding: UTF-8 -*-
"""Two theme sounds may sound together, and one element sounds once.

The user reported a stutter and a cut: two sounds that belong together came out
as one clipped sound, because every play stopped the player first. He also
reported the same element sounding twice, because the focus path and the speech
path each played its role sound.

These tests pin both, and the corrupt-file report that used to be swallowed.
"""

import os
import tempfile
import threading
import time
import unittest

import nvda_runtime
import support


class FakePlayer:
    """A wave player that only records what was asked of it."""

    def __init__(self, name):
        self.name = name
        self.stops = 0
        self.feeds = []

    def stop(self):
        self.stops += 1

    def feed(self, data, *args, **kwargs):
        self.feeds.append(data)


class Lanes:
    """Borrows the player's lane chooser onto a stand-in with two fake lanes."""

    def __init__(self, module, lanes=2):
        self.wave_player = FakePlayer("lane0")
        self._lane_players = [FakePlayer("lane%d" % index) for index in range(1, lanes)]
        self._lane_busy_until = [0.0] * lanes
        self._lane_lock = threading.Lock()
        self._choose_lane = module.UnspokenPlayer._choose_lane.__get__(self)

    def players(self):
        return [self.wave_player] + self._lane_players


class LaneCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        from globalPlugins.audiothemes import unspoken

        self.module = unspoken

    def audio(self, milliseconds):
        # 16-bit stereo at 44.1 kHz: 176.4 bytes per millisecond.
        return b"\0" * int(44100 * 4 * (milliseconds / 1000.0))


class TestTwoSoundsPlayTogether(LaneCase):
    def test_the_second_sound_does_not_stop_the_first(self):
        lanes = Lanes(self.module)
        first = lanes._choose_lane(self.audio(400))[1]
        second = lanes._choose_lane(self.audio(400))[1]
        self.assertIsNot(first, second)
        self.assertEqual(0, first.stops, "the first sound was cut by the second")
        self.assertEqual(0, second.stops)

    def test_a_third_sound_stops_the_oldest_and_uses_its_lane(self):
        lanes = Lanes(self.module)
        first = lanes._choose_lane(self.audio(400))[1]
        lanes._choose_lane(self.audio(400))
        third = lanes._choose_lane(self.audio(400))[1]
        self.assertIs(first, third)
        self.assertEqual(1, first.stops, "the oldest sound was not replaced")

    def test_a_lane_is_reused_once_its_sound_is_over(self):
        lanes = Lanes(self.module)
        lanes._choose_lane(self.audio(10))
        time.sleep(0.05)
        again = lanes._choose_lane(self.audio(10))[1]
        self.assertIs(lanes.players()[0], again)
        self.assertEqual(0, again.stops)

    def test_the_lane_choice_carries_its_index_and_length(self):
        """The audio worker needs both to mark the lane when the sound starts."""
        lanes = Lanes(self.module)
        index, player, seconds = lanes._choose_lane(self.audio(400))
        self.assertEqual(0, index)
        self.assertIs(lanes.players()[0], player)
        self.assertAlmostEqual(0.4, seconds, places=2)

    def test_a_single_player_falls_back_to_the_old_behaviour(self):
        lanes = Lanes(self.module)
        lanes._lane_players = []
        lanes._lane_busy_until = [0.0]
        self.assertIsNone(lanes._choose_lane(self.audio(400)))


class TestOneElementSoundsOnce(LaneCase):
    def seen(self, role, name):
        return self.h.plugin._role_sound_seen(role, name)

    def test_the_same_element_is_blocked_once_and_then_allowed_again(self):
        from globalPlugins.audiothemes import controlTypes

        role = controlTypes.Role.BUTTON
        self.assertFalse(self.seen(role, "Save"))
        self.assertTrue(self.seen(role, "Save"), "the second path played it again")
        self.assertFalse(
            self.seen(role, "Save"),
            "the marker was not consumed: a real repeat would be swallowed",
        )

    def test_an_unnamed_element_is_never_swallowed(self):
        # Two unnamed elements cannot be told apart, so the marker stays out of
        # their way: a lost sound is worse than a duplicate one.  (The archived
        # 10.8 line shared one key between unnamed elements; this code does not,
        # and the existing test for it is kept.)
        from globalPlugins.audiothemes import controlTypes

        role = controlTypes.Role.BUTTON
        self.assertFalse(self.seen(role, ""))
        self.assertFalse(self.seen(role, ""))

    def test_a_heading_is_one_element_whatever_its_level(self):
        from globalPlugins.audiothemes import controlTypes

        heading = controlTypes.Role.HEADING
        self.assertFalse(self.seen(heading, "Title"))
        # The other path carries the integer the speech hook sees.
        self.assertTrue(
            self.seen(getattr(heading, "value", heading), "Title"),
            "the two paths described the same heading at different levels",
        )


class TestACorruptFileIsReported(LaneCase):
    def test_a_file_the_decoder_refuses_is_unreadable_not_silent(self):
        from globalPlugins.audiothemes import handler as handler_module

        class Refusing:
            def make_sound_object(self, path):
                raise OSError("corrupt header")

        real = handler_module._theme_file_role_detail
        handler_module._theme_file_role_detail = lambda path, supported=None: (1, None)
        try:
            with tempfile.TemporaryDirectory() as folder:
                with open(os.path.join(folder, "button.wav"), "wb") as handle:
                    handle.write(b"not a wave file at all")
                result = handler_module.scan_theme_sounds(folder, Refusing())
        finally:
            handler_module._theme_file_role_detail = real
        self.assertIn("button.wav", result["unreadable"])

    def test_a_file_that_raises_while_its_name_is_read_is_reported(self):
        from globalPlugins.audiothemes import handler as handler_module

        class Player:
            def make_sound_object(self, path):
                raise OSError("unused")

        real = handler_module._theme_file_role_detail

        def explode(path, supported=None):
            raise ValueError("decoder exploded")

        handler_module._theme_file_role_detail = explode
        try:
            with tempfile.TemporaryDirectory() as folder:
                with open(os.path.join(folder, "broken.ogg"), "wb") as handle:
                    handle.write(b"\0" * 32)
                result = handler_module.scan_theme_sounds(folder, Player())
        finally:
            handler_module._theme_file_role_detail = real
        self.assertIn("broken.ogg", result["unreadable"])

    def test_the_gap_report_says_it_once(self):
        from globalPlugins.audiothemes import handler as handler_module

        log = support.StubLog()
        real_log = handler_module.log
        handler_module.log = log
        try:
            class Theme:
                folder = "Default"
                name = "Default"
                _gap_fingerprint = None
                gap_message = ""
                report_theme_sound_gaps = handler_module.AudioTheme.report_theme_sound_gaps

            theme = Theme()
            result = {
                "unmatched": [],
                "unreadable": ["broken.ogg"],
                "shadowed": [],
                "missing": [],
                "unsupported": [],
                "missing_core": [],
            }
            for _load in range(15):
                theme.report_theme_sound_gaps(result)
        finally:
            handler_module.log = real_log
        warnings = [text for level, text in log.messages if level == "warning"]
        self.assertEqual(1, len(warnings), warnings)
        self.assertIn("could not be decoded", warnings[0])
        self.assertIn("broken.ogg", theme.gap_message)


if __name__ == "__main__":
    unittest.main()
