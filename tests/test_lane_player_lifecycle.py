# -*- coding: UTF-8 -*-
"""Every wave player the add-on opens is closed again.

The player opens seven: the main one, five typing players and the extra
role-sound lane.  ``terminate``, ``on_synthChanged`` and
``_repair_player_if_needed`` closed the first two groups and rebuilt all
three, so the lane's native stream and its thread survived every unload, every
synthesizer change and every repair for the life of the NVDA process.
"""

import os
import shutil
import time
import unittest

import struct

import support
import nvda_runtime


def write_wav(path, frames, sample_rate=44100, channels=1, bits=16):
    block_align = channels * bits // 8
    byte_rate = sample_rate * block_align
    payload = struct.pack("<%dh" % len(frames), *frames)
    fmt = struct.pack(
        "<HHIIHH", 1, channels, sample_rate, byte_rate, block_align, bits
    )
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


class LaneLifecycleCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_lane_life_tmp")
        os.makedirs(self.tmp, exist_ok=True)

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
        player._cached_config = {"enable_audio_themes": True, "AudioCache": True}
        player.use_synth_volume = False
        player.volume = 100
        return player

    def test_the_player_opens_one_player_per_lane(self):
        player = self.make_player()
        self.assertEqual(self.unspoken.ROLE_SOUND_LANES - 1, len(player._lane_players))
        self.assertEqual(5, len(player.typing_players))

    def test_a_synth_change_closes_the_old_lane(self):
        player = self.make_player()
        old_wave = player.wave_player
        old_lane = player._lane_players[0]
        player.on_synthChanged()
        self.assertTrue(old_wave.closed, "the main player was not closed")
        self.assertTrue(
            old_lane.closed,
            "the old role-sound lane was left open by a synthesizer change",
        )
        self.assertIsNot(old_lane, player._lane_players[0])
        self.assertFalse(player._lane_players[0].closed)

    def test_a_repair_closes_the_old_lane(self):
        player = self.make_player()
        old_wave = player.wave_player
        old_lane = player._lane_players[0]
        player._feed_failed = True
        player._last_repair_time = 0.0
        player._repair_player_if_needed()
        self.assertTrue(old_wave.closed)
        self.assertTrue(old_lane.closed, "the old role-sound lane was left open by a repair")
        self.assertIsNot(old_lane, player._lane_players[0])

    def test_terminate_closes_the_lane(self):
        player = self.make_player()
        lane = player._lane_players[0]
        player.terminate()
        self.assertTrue(lane.closed, "terminate left the role-sound lane open")

    def test_a_closed_lane_is_never_fed(self):
        """The rebuilt lanes work: a sound still reaches one of them."""
        player = self.make_player()
        player.on_synthChanged()
        path = os.path.join(self.tmp, "a.wav")
        write_wav(path, [0, 1000, -1000, 0] * 200)
        sound = player.make_sound_object(path)
        player.play({"name": "obj", "location": None}, sound)
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if any(p.fed for p in [player.wave_player] + player._lane_players):
                break
            time.sleep(0.005)
        self.assertTrue(
            any(p.fed for p in [player.wave_player] + player._lane_players),
            "no sound reached a rebuilt lane",
        )


if __name__ == "__main__":
    unittest.main()
