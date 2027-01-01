# -*- coding: UTF-8 -*-
"""A lane is busy from when its sound starts, not from when it was queued.

play() marked the lane busy for the buffer's length, counted from the moment it
ran.  The buffer is fed later by the single audio worker, so whenever that
worker was behind by one sound the mark had already expired when the sound
actually began: the lane looked free, the next sound took it and stopped the
sound that had just started.
"""

import array
import os
import shutil
import struct
import threading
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


class SlowPlayer:
    """A wave player whose feed() blocks, like a device with a small buffer."""

    def __init__(self, seconds=0.0, owner=None, index=None):
        self.seconds = seconds
        self.owner = owner
        self.index = index
        self.fed = []
        self.stops = 0
        self.closed = False
        self.starts = []

    def feed(self, data):
        busy = list(getattr(self.owner, "_lane_busy_until", []) or [])
        self.starts.append((time.monotonic(), busy))
        if self.seconds:
            time.sleep(self.seconds)
        self.fed.append(len(data))

    def stop(self):
        self.stops += 1

    def close(self):
        self.closed = True

    def enableTrimmingLeadingSilence(self, value):
        return None


class LaneTimingCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_lane_timing_tmp")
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
        player.wave_player = SlowPlayer(0.30, owner=player, index=0)
        player._lane_players = [SlowPlayer(0.30, owner=player, index=1)]
        player._lane_busy_until = [0.0, 0.0]
        player._lane_lock = threading.Lock()
        return player

    def wav(self, name, seconds=0.1):
        path = os.path.join(self.tmp, name)
        write_wav(path, [0, 4000, -4000, 0] * int(44100 * seconds / 4))
        return path

    def players(self, player):
        return [player.wave_player] + list(player._lane_players)

    def wait_for(self, condition, timeout=3.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.005)
        return condition()

    def test_a_lane_is_marked_busy_when_its_sound_really_starts(self):
        """The second sound waits 300 ms for the worker: its lane is still busy."""
        player = self.make_player()
        first = player.make_sound_object(self.wav("first.wav"))
        second = player.make_sound_object(self.wav("second.wav"))

        player.play({"name": "one", "role": 9, "location": None}, first)
        player.play({"name": "two", "role": 9, "location": None}, second)
        self.assertTrue(
            self.wait_for(
                lambda: sum(len(p.fed) for p in self.players(player)) >= 2
            ),
            "the second sound never reached a player",
        )

        checked = 0
        for lane in self.players(player):
            for started_at, busy in lane.starts:
                if lane.index is None:
                    continue
                checked += 1
                self.assertGreaterEqual(
                    busy[lane.index],
                    started_at,
                    "lane %d was already marked free when its sound started: "
                    "the next sound will stop it halfway" % lane.index,
                )
        self.assertEqual(2, checked)

    def test_the_mark_covers_the_buffer_that_is_fed(self):
        """A reverb tail the DLL appends extends the mark (it is the fed buffer)."""
        player = self.make_player()

        class TailSteam:
            initialized = True

            def initialize(self, **kwargs):
                return True

            def cleanup(self):
                pass

            def set_reverb_settings(self, **kwargs):
                return True

            def process_sound(self, buffer, angle_x, angle_y):
                return b"\x00\x00" * (len(buffer) * 2)

            def apply_reverb(self, buffer):
                # Twice the input: a tail longer than the sound itself.
                return buffer + buffer

        player.steam_audio = TailSteam()
        player.steam_audio_active = True
        player._cached_config["UnspokenReverb"] = True
        sound = player.make_sound_object(self.wav("tail.wav"))
        player.play({"name": "tail", "role": 9, "location": None}, sound)
        self.assertTrue(self.wait_for(lambda: sum(len(p.fed) for p in self.players(player)) >= 1))
        # The fed buffer is the reverbed one, so the lane's mark must cover it.
        for lane in self.players(player):
            for started_at, busy in lane.starts:
                self.assertGreaterEqual(busy[lane.index], started_at)
                self.assertGreater(
                    busy[lane.index] - started_at,
                    0.15,
                    "the mark did not cover the reverbed buffer",
                )


if __name__ == "__main__":
    unittest.main()
