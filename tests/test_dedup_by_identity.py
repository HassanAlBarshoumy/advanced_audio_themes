# -*- coding: UTF-8 -*-
"""Two elements are two sounds, however they are named.

The player's 50 ms duplicate guard compared accessible names, so a second,
different element that happened to share a name with the one before it lost its
sound: two "OK" buttons, two table cells reading "0", a column of identical
links.  The guard now compares the element's identity (``obj_id`` from the
snapshot) and its role.

The shared marker between the event path and the speech path had the same
problem from the other side: it only took part for named elements, so an
element with no accessible name (an icon-only button is the common case in web
apps) got its role sound from both paths.  It now matches an unnamed element by
its identity, which the event path has and the speech path reaches through the
element whose marker was set last.
"""

import os
import shutil
import struct
import time
import unittest

import support
import nvda_runtime


def write_wav(path, frames, sample_rate=44100, channels=1, bits=16):
    block_align = channels * bits // 8
    byte_rate = sample_rate * block_align
    payload = struct.pack("<%dh" % len(frames), *frames)
    fmt = struct.pack("<HHIIHH", 1, channels, sample_rate, byte_rate, block_align, bits)
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", len(payload))
        + payload
    )
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", len(body)) + body)


class PlayerDedupCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_dedup_tmp")
        os.makedirs(self.tmp, exist_ok=True)
        self.path = os.path.join(self.tmp, "item.wav")
        write_wav(self.path, [0, 4000, -4000, 0] * 300)
        self.player = self.make_player()
        self.sound = self.player.make_sound_object(self.path)

    def tearDown(self):
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_player(self):
        unspoken = self.unspoken
        original = unspoken.steam_audio.get_steam_audio
        unspoken.steam_audio.get_steam_audio = lambda: None
        try:
            player = unspoken.UnspokenPlayer()
        finally:
            unspoken.steam_audio.get_steam_audio = original
        player._cached_config = {
            "enable_audio_themes": True,
            "noSounds": False,
            "HRTF": True,
            "output_mode": "stereo",
            "UnspokenReverb": False,
            "AudioCache": True,
        }
        player.use_synth_volume = False
        player.volume = 100
        self._players = getattr(self, "_players", []) + [player]
        return player

    def feeds(self):
        players = [self.player.wave_player] + list(self.player._lane_players)
        return sum(len(p.fed) for p in players)

    def settle(self, expected, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.feeds() >= expected:
                break
            time.sleep(0.005)
        time.sleep(0.05)
        return self.feeds()

    def play(self, name, role, obj_id):
        info = {"name": name, "role": role, "location": None}
        if obj_id is not None:
            info["obj_id"] = obj_id
        self.player.play(info, self.sound)

    def test_two_elements_with_the_same_name_are_two_sounds(self):
        self.play("OK", 9, 1001)
        self.play("OK", 9, 1002)
        self.assertEqual(2, self.settle(2))

    def test_the_same_element_twice_is_one_sound(self):
        self.play("OK", 9, 1001)
        self.play("OK", 9, 1001)
        self.assertEqual(1, self.settle(1))

    def test_a_request_without_an_identity_still_uses_its_name(self):
        """Hand-built requests (system sounds) keep the old rule."""
        self.play("sys_ac_plug", 0, None)
        self.play("sys_ac_plug", 0, None)
        self.assertEqual(1, self.settle(1))

    def test_two_roles_for_one_element_are_two_sounds(self):
        self.play("field", 9, 1001)
        self.play("field", 43, 1001)
        self.assertEqual(2, self.settle(2))

    def test_the_same_element_with_two_names_is_still_one_sound(self):
        """The key is the element and its role; the name is not part of it."""
        self.play("first", 9, 1001)
        self.play("second", 9, 1001)
        self.assertEqual(1, self.settle(1))


class SharedMarkerCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=True)
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.runtime = self.h.runtime

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_an_unnamed_element_is_matched_by_identity(self):
        self.assertFalse(self.plugin._role_sound_seen(9, "", 7001))
        self.assertTrue(
            self.plugin._role_sound_seen(9, "", 7001),
            "the same unnamed element was not recognised the second time",
        )
        self.assertFalse(
            self.plugin._role_sound_seen(9, "", 7002),
            "a different unnamed element was swallowed",
        )

    def test_an_unnamed_element_without_an_identity_still_plays(self):
        self.assertFalse(self.plugin._role_sound_seen(9, ""))
        self.assertFalse(self.plugin._role_sound_seen(9, ""))

    def test_the_speech_path_matches_the_element_the_event_path_marked(self):
        class Element:
            pass

        element = Element()
        # What event_gainFocus does for an unnamed element.
        self.assertFalse(self.plugin._role_sound_seen(9, "", id(element)))
        before = len(self.runtime.thread_tasks)
        # What the speech path does for the same element.
        self.plugin._unspoken_play_role(9, set(), name="")
        self.assertEqual(
            before,
            len(self.runtime.thread_tasks),
            "the element's role sound played twice",
        )

    def test_each_unnamed_element_sounds_once(self):
        """Two unnamed elements: one sound each, from the event path."""

        class Element:
            pass

        first, second = Element(), Element()
        before = len(self.runtime.thread_tasks)
        for element in (first, second):
            # The event path plays for the element and marks it...
            self.assertFalse(self.plugin._role_sound_seen(9, "", id(element)))
            self.runtime.thread_tasks.append((self.plugin.playObject, ({"role": 9},), {}))
            # ...and the speech path must not play for it again.
            self.plugin._unspoken_play_role(9, set(), name="")
        self.assertEqual(
            before + 2,
            len(self.runtime.thread_tasks),
            "an unnamed element sounded twice, or one of them lost its sound",
        )


if __name__ == "__main__":
    unittest.main()
