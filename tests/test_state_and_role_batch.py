# -*- coding: UTF-8 -*-
"""The state sound and the role sound of one element are heard, in order.

``playObject`` sends every sound of an element to the player with the same
``obj_info``, so they all carried the same name: the player's "same name inside
50 ms" guard dropped the second one, and when the first one's processing took
longer than 50 ms the second one played and then stopped the first mid-way.
The result was one sound where the documentation promises several.

One ``playObject`` call is now one batch: each request carries a name of its
own, the player does not stop the wave player inside a batch, and the guard that
stops a repeated element inside 50 ms still works because it compares the
element's own name, not the per-request one.
"""

import importlib
import os
import shutil
import struct
import time
import unittest

import nvda_runtime as rt
import support

from test_playback_defects import FakePlayer, write_wav


class FakeTheme:
    def __init__(self, sounds):
        self.sounds = sounds
        self.folder = "theme"


class BatchShapeCase(unittest.TestCase):
    """What playObject asks the player for, without the player in the way."""

    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.handler = self.h.handler
        self.control = self.h.runtime.modules["controlTypes"][0]
        self.requests = []
        self.handler.play = lambda obj_info, sound, _pre_resolved_theme=None: self.requests.append(
            (dict(obj_info), sound)
        )
        self.handler._cached_config["suppress_container_role_sounds"] = False

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def two_states_and_a_role(self, suppress_role):
        self.handler._cached_config["state_sounds_suppress_role"] = suppress_role
        state_a = self.control.State.CHECKED.value + 10000
        state_b = self.control.State.FOCUSED.value + 10000
        role_key = self.control.Role.CHECKBOX.value
        self.handler.get_theme_for_app = lambda app: FakeTheme(
            {state_a: "checked", state_b: "focused", role_key: "checkbox"}
        )
        self.plugin.playObject(
            {
                "role": role_key,
                "states": frozenset(
                    {self.control.State.CHECKED.value, self.control.State.FOCUSED.value}
                ),
                "foreground_app": "app",
                "name": "check box",
            }
        )
        return state_a, state_b, role_key

    def test_suppressing_the_role_sound_plays_one_state_sound_only(self):
        state_a, state_b, _role = self.two_states_and_a_role(True)
        self.assertEqual(1, len(self.requests), self.requests)
        self.assertIn(self.requests[0][1], (state_a, state_b))

    def test_the_role_sound_plays_after_every_state_sound(self):
        state_a, state_b, role_key = self.two_states_and_a_role(False)
        played = [sound for _info, sound in self.requests]
        self.assertEqual([state_a, state_b, role_key], played)

    def test_every_request_in_a_batch_has_a_name_of_its_own(self):
        self.two_states_and_a_role(False)
        names = [info["name"] for info, _sound in self.requests]
        self.assertEqual(len(names), len(set(names)), names)
        self.assertEqual("check box", self.requests[0][0]["dedupe_name"])

    def test_the_sounds_of_one_element_share_one_batch(self):
        self.two_states_and_a_role(False)
        batches = {info["batch"] for info, _sound in self.requests}
        self.assertEqual(1, len(batches), batches)

    def test_a_second_element_is_a_second_batch(self):
        self.two_states_and_a_role(False)
        first = self.requests[0][0]["batch"]
        self.requests.clear()
        self.two_states_and_a_role(False)
        self.assertNotEqual(first, self.requests[0][0]["batch"])

    def test_the_role_sound_keeps_its_slot_when_the_states_fill_the_batch(self):
        states = [
            self.control.State.CHECKED.value,
            self.control.State.FOCUSED.value,
            self.control.State.SELECTED.value,
            self.control.State.UNAVAILABLE.value,
            self.control.State.PRESSED.value,
            self.control.State.EXPANDED.value,
            self.control.State.COLLAPSED.value,
            self.control.State.HALFCHECKED.value,
            self.control.State.READONLY.value,
        ]
        sounds = {state + 10000: "s%d" % state for state in states}
        role_key = self.control.Role.CHECKBOX.value
        sounds[role_key] = "role"
        self.handler._cached_config["state_sounds_suppress_role"] = False
        self.handler.get_theme_for_app = lambda app: FakeTheme(sounds)
        addon = importlib.import_module("globalPlugins.audiothemes")
        self.plugin.playObject(
            {
                "role": role_key,
                "states": frozenset(states),
                "foreground_app": "app",
                "name": "busy",
            }
        )
        played = [sound for _info, sound in self.requests]
        self.assertLessEqual(len(played), addon._MAX_SOUNDS_PER_BATCH)
        self.assertIn(
            role_key,
            played,
            "the states used the whole batch and the role sound was cut",
        )
        self.assertEqual(role_key, played[-1], "the role sound must come last")

    def test_the_cap_still_stops_a_long_batch(self):
        states = [
            self.control.State.CHECKED.value,
            self.control.State.FOCUSED.value,
            self.control.State.SELECTED.value,
            self.control.State.UNAVAILABLE.value,
            self.control.State.PRESSED.value,
            self.control.State.EXPANDED.value,
            self.control.State.COLLAPSED.value,
            self.control.State.HALFCHECKED.value,
            self.control.State.READONLY.value,
        ]
        sounds = {state + 10000: "s%d" % state for state in states}
        role_key = self.control.Role.CHECKBOX.value
        sounds[role_key] = "role"
        self.handler._cached_config["state_sounds_suppress_role"] = False
        self.handler.get_theme_for_app = lambda app: FakeTheme(sounds)
        addon = importlib.import_module("globalPlugins.audiothemes")
        self.plugin.playObject(
            {
                "role": role_key,
                "states": frozenset(states),
                "foreground_app": "app",
                "name": "busy",
            }
        )
        self.assertLessEqual(len(self.requests), addon._MAX_SOUNDS_PER_BATCH)
        self.assertGreater(len(self.requests), 1)


class PlayerBatchCase(unittest.TestCase):
    """The real player: what reaches the wave player, and what gets stopped."""

    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_batch_tmp")
        os.makedirs(self.tmp, exist_ok=True)
        self.player = unspoken.UnspokenPlayer()
        self.player._cached_config = {
            "enable_audio_themes": True,
            "noSounds": False,
            "HRTF": False,
            "output_mode": "stereo",
            "UnspokenReverb": False,
            "AudioCache": True,
            "enable_ffmpeg": False,
        }
        self.player.use_synth_volume = False
        self.player.volume = 100
        self.player.wave_player = FakePlayer()
        self.sound = self.player.make_sound_object(self.wav("tone.wav"))

    def tearDown(self):
        try:
            self.player.terminate()
        except Exception:
            pass
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def wav(self, name, seconds=0.05):
        path = os.path.join(self.tmp, name)
        frames = bytearray()
        for i in range(int(44100 * seconds)):
            value = int(0.6 * 32767 * (1 if i % 2 == 0 else -1))
            frames += struct.pack("<h", value)
        write_wav(path, bytes(frames), channels=1)
        return path

    def fed(self, count, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if len(self.player.wave_player.feeds) >= count:
                return True
            time.sleep(0.005)
        return len(self.player.wave_player.feeds) >= count

    def test_both_sounds_of_a_batch_reach_the_device(self):
        self.player.play({"name": "check box|state:8", "dedupe_name": "check box", "batch": "b1"}, self.sound)
        self.player.play({"name": "check box|role", "dedupe_name": "check box", "batch": "b1"}, self.sound)
        self.assertTrue(self.fed(2), "the second sound of the batch never reached the player")

    def test_a_batch_does_not_stop_what_is_already_playing(self):
        self.player.play({"name": "check box|state:8", "dedupe_name": "check box", "batch": "b1"}, self.sound)
        self.player.play({"name": "check box|role", "dedupe_name": "check box", "batch": "b1"}, self.sound)
        self.assertTrue(self.fed(2))
        self.assertEqual(1, self.player.wave_player.stops)

    def test_a_new_element_still_stops_the_previous_sound(self):
        self.player.play({"name": "check box|role", "dedupe_name": "check box", "batch": "b1"}, self.sound)
        self.player.play({"name": "list item|role", "dedupe_name": "list item", "batch": "b2"}, self.sound)
        self.assertTrue(self.fed(2))
        self.assertEqual(2, self.player.wave_player.stops)

    def test_the_same_element_again_inside_50ms_is_still_dropped(self):
        self.player.play({"name": "check box|role", "dedupe_name": "check box", "batch": "b1"}, self.sound)
        self.player.play({"name": "check box|role", "dedupe_name": "check box", "batch": "b2"}, self.sound)
        self.assertTrue(self.fed(1))
        time.sleep(0.02)
        self.assertEqual(1, len(self.player.wave_player.feeds), "the repeat was not dropped")
        self.assertEqual(1, self.player.wave_player.stops)

    def test_the_same_element_plays_again_after_the_window(self):
        self.player.play({"name": "check box|role", "dedupe_name": "check box", "batch": "b1"}, self.sound)
        self.assertTrue(self.fed(1))
        time.sleep(0.08)
        self.player.play({"name": "check box|role", "dedupe_name": "check box", "batch": "b2"}, self.sound)
        self.assertTrue(self.fed(2), "the sound was dropped after the 50 ms window")


if __name__ == "__main__":
    unittest.main()
