# -*- coding: UTF-8 -*-
"""Playback-engine regressions: Steam Audio absence and failure, the audio
worker's close/feed invariant, HRTF peak limiting and block padding, the MP3
read loop bounds, and the shutdown path.

Everything here drives the real ``UnspokenPlayer`` and the real ``SteamAudio``
wrapper against the fake NVDA runtime in ``nvda_runtime``; only the native
Steam Audio DLL is replaced, because it cannot be loaded off Windows.
"""

import array
import os
import shutil
import struct
import threading
import time
import types
import unittest

import support
import nvda_runtime


def write_wav(path, frames, sample_rate=44100, channels=1, bits=16):
    block_align = channels * bits // 8
    byte_rate = sample_rate * block_align
    fmt = struct.pack("<HHIIHH", 1, channels, sample_rate, byte_rate, block_align, bits)
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", len(frames))
        + frames
    )
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", len(body)) + body)


_UNSET = object()


class FakeSteam:
    """Records what the player asks Steam Audio to do."""

    def __init__(self, process_result=_UNSET):
        self.initialized = True
        self.calls = []
        self._process_result = process_result

    def initialize(self, sample_rate=44100, frame_size=1024):
        return True

    def cleanup(self):
        self.initialized = False

    def set_reverb_settings(self, **kwargs):
        return True

    def process_sound(self, input_buffer, angle_x, angle_y):
        self.calls.append(("process", input_buffer, angle_x, angle_y))
        if self._process_result is not _UNSET:
            return self._process_result
        return b"\x00\x00" * (len(input_buffer) * 2)

    def apply_reverb(self, input_buffer):
        self.calls.append(("reverb", input_buffer))
        return input_buffer

    def process_lengths(self):
        return [len(c[1]) for c in self.calls if c[0] == "process"]


class FakePlayer:
    def __init__(self, feed_seconds=0.0, gate=None, record=None):
        self.closed = False
        self.stops = 0
        self.feeds = []
        self.feed_seconds = feed_seconds
        self._gate = gate
        self._record = record if record is not None else {}

    def feed(self, data):
        self._record["feed_entered"] = True
        if self._gate is not None:
            self._gate.wait(5.0)
        elif self.feed_seconds:
            time.sleep(self.feed_seconds)
        self._record["feed_left"] = True
        self.feeds.append(len(data))

    def stop(self):
        self.stops += 1

    def close(self):
        self.closed = True
        self._record["closed_while_feeding"] = bool(
            self._record.get("feed_entered") and not self._record.get("feed_left")
        )

    def enableTrimmingLeadingSilence(self, value):
        return None


class PlaybackCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_playback_tmp")
        os.makedirs(self.tmp, exist_ok=True)

    def tearDown(self):
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def make_player(self, steam=None, config=None, steam_raises=False):
        unspoken = self.unspoken
        original = unspoken.steam_audio.get_steam_audio
        if steam_raises:
            def boom():
                raise FileNotFoundError(
                    "Steam Audio DLL not found in any of the attempted paths"
                )
            unspoken.steam_audio.get_steam_audio = boom
        else:
            unspoken.steam_audio.get_steam_audio = lambda: steam
        try:
            player = unspoken.UnspokenPlayer()
        finally:
            unspoken.steam_audio.get_steam_audio = original
        cfg = {
            "enable_audio_themes": True,
            "noSounds": False,
            "HRTF": True,
            "output_mode": "stereo",
            "UnspokenReverb": False,
            "AudioCache": True,
            "enable_ffmpeg": False,
        }
        cfg.update(config or {})
        player._cached_config = cfg
        player.use_synth_volume = False
        player.volume = 100
        player.wave_player = FakePlayer()
        player.typing_players = [FakePlayer() for _ in range(2)]
        return player

    def wait_for(self, condition, timeout=2.0):
        """The audio worker feeds on its own thread; give it a bounded wait."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.005)
        return condition()

    def fed(self, player, count=1):
        return self.wait_for(lambda: len(player.wave_player.feeds) >= count)

    def wav(self, name, seconds=0.0523, peak=0.9, channels=1):
        path = os.path.join(self.tmp, name)
        frames = bytearray()
        for i in range(int(44100 * seconds)):
            value = int(peak * 32767 * (1 if i % 2 == 0 else -1))
            for _ in range(channels):
                frames += struct.pack("<h", value)
        write_wav(path, bytes(frames), channels=channels)
        return path


class MissingSteamAudioTests(PlaybackCase):
    def test_player_is_built_without_the_dll(self):
        """A missing steam_audio.dll must cost 3D, not every theme sound."""
        player = self.make_player(steam_raises=True)
        self.assertIsNone(player.steam_audio)
        self.assertFalse(player.steam_audio_active)

    def test_sounds_still_play_in_stereo_without_the_dll(self):
        player = self.make_player(steam_raises=True)
        path = self.wav("no-dll.wav", seconds=0.05)
        sound = player.make_sound_object(path)
        self.assertIsNotNone(sound)
        player.play({"name": "obj", "location": (0, 0, 100, 100)}, sound)
        self.assertTrue(self.fed(player), "the sound never reached the player")
        self.assertGreater(player.wave_player.feeds[0], 0)

    def test_terminate_survives_a_missing_dll(self):
        player = self.make_player(steam_raises=True)
        player.terminate()
        self.assertTrue(player._terminated)


class SteamFailureTests(PlaybackCase):
    def test_refused_sound_falls_back_to_stereo(self):
        steam = FakeSteam(process_result=None)
        player = self.make_player(steam)
        path = self.wav("refused.wav", seconds=0.05)
        sound = player.make_sound_object(path)
        player.play({"name": "obj", "location": (0, 0, 100, 100)}, sound)
        self.assertTrue(
            self.fed(player),
            "a refused HRTF call dropped the sound instead of playing it",
        )

    def test_refused_typing_sound_falls_back_to_stereo(self):
        steam = FakeSteam(process_result=None)
        player = self.make_player(steam)
        player._cached_config["typing_sounds_spatial"] = True
        path = self.wav("refused-typing.wav", seconds=0.05)
        player.play_file(path, volume=50, ch="a", vkCode=65)
        self.assertTrue(
            self.wait_for(
                lambda: sum(len(p.feeds) for p in player.typing_players) >= 1
            ),
            "a refused typing sound was dropped",
        )


class HrtfBufferTests(PlaybackCase):
    def test_hrtf_buffer_is_peak_limited(self):
        steam = FakeSteam()
        player = self.make_player(steam)
        player.volume = 150  # clamped to 1.5 by _compute_volume
        path = self.wav("loud.wav", seconds=0.05, peak=0.99)
        sound = player.make_sound_object(path)
        player.play({"name": "obj", "location": (0, 0, 100, 100)}, sound)
        lengths = steam.process_lengths()
        self.assertTrue(lengths)
        handed = [c[1] for c in steam.calls if c[0] == "process"][0]
        self.assertLessEqual(
            max(abs(s) for s in handed), 1.0,
            "the HRTF path handed the DLL a sample past full scale",
        )

    def test_typing_sound_is_padded_to_a_1024_block(self):
        steam = FakeSteam()
        player = self.make_player(steam)
        player._cached_config["typing_sounds_spatial"] = True
        path = self.wav("typing.wav", seconds=0.0523)
        player.play_file(path, volume=50, ch="a", vkCode=65)
        lengths = steam.process_lengths()
        self.assertTrue(lengths, "the typing path never reached the DLL")
        self.assertEqual(lengths[0] % 1024, 0)

    def test_theme_path_still_pads_to_1024(self):
        steam = FakeSteam()
        player = self.make_player(steam)
        path = self.wav("theme.wav", seconds=0.0523)
        sound = player.make_sound_object(path)
        player.play({"name": "obj", "location": (0, 0, 100, 100)}, sound)
        self.assertEqual(steam.process_lengths()[0] % 1024, 0)

    def test_centered_sound_without_steam_audio_is_untouched(self):
        """The majority path: no DLL, no spatial typing - plain stereo."""
        player = self.make_player(steam_raises=True)
        path = self.wav("plain.wav", seconds=0.05, channels=1)
        sound = player.make_sound_object(path)
        player.play({"name": "obj"}, sound)
        self.assertTrue(self.fed(player))
        fed = player.wave_player.feeds[0]
        self.assertEqual(fed, len(sound["data"]) * 4)  # mono float -> stereo 16 bit


class SynthChangeTests(PlaybackCase):
    def test_close_waits_for_an_in_flight_feed(self):
        player = self.make_player(FakeSteam())
        record = {}
        slow = FakePlayer(feed_seconds=0.03, record=record)
        player.wave_player = slow
        player._audio_queue.put_nowait(
            (slow, b"\x00\x00" * 10, player._generation, None, 0.0, None)
        )
        deadline = time.time() + 3.0
        while not record.get("feed_entered") and time.time() < deadline:
            time.sleep(0.001)
        self.assertTrue(record.get("feed_entered"), "the worker never entered feed")
        player.on_synthChanged()
        self.assertFalse(
            record.get("closed_while_feeding"),
            "the wave player was closed while feed() was still running",
        )

    def test_idle_synth_change_does_not_wait(self):
        player = self.make_player(FakeSteam())
        player.wave_player = FakePlayer()
        started = time.perf_counter()
        player.on_synthChanged()
        self.assertLess(time.perf_counter() - started, 0.02)


class ShutdownTests(PlaybackCase):
    def test_terminate_does_not_block_on_a_full_queue(self):
        player = self.make_player(FakeSteam())
        gate = threading.Event()
        record = {}
        stuck = FakePlayer(gate=gate, record=record)
        player.wave_player = stuck
        queue = player._audio_queue
        queue.put_nowait((stuck, b"\x00\x00" * 10, player._generation, None, 0.0, None))
        deadline = time.time() + 3.0
        while not record.get("feed_entered") and time.time() < deadline:
            time.sleep(0.001)
        self.assertTrue(record.get("feed_entered"))
        while not queue.full():
            queue.put_nowait((stuck, b"a" * 4, player._generation, None, 0.0, None))
        done = threading.Event()

        def run():
            player.terminate()
            done.set()

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        finished = done.wait(2.0)
        gate.set()
        worker.join(2.0)
        self.assertTrue(finished, "terminate() hung on a full audio queue")


class Mp3LoopTests(PlaybackCase):
    def test_done_without_data_stops_instead_of_spinning(self):
        from globalPlugins.audiothemes.unspoken import mp3_decode

        reads = {"n": 0}

        class FakeMpg:
            def mpg123_new(self, a, b):
                return 1

            def mpg123_open(self, mh, path):
                return 0

            def mpg123_getformat(self, mh, rate, channels, encoding):
                rate._obj.value = 44100
                channels._obj.value = 1
                encoding._obj.value = 0
                return 0

            def mpg123_read(self, mh, buf, size, done):
                reads["n"] += 1
                if reads["n"] > 5000:
                    raise AssertionError("decode_mp3_to_float is still spinning")
                done._obj.value = 0
                return mp3_decode.MPG123_DONE

            def mpg123_close(self, mh):
                return 0

            def mpg123_delete(self, mh):
                return None

        original = mp3_decode._mpg123
        mp3_decode._mpg123 = FakeMpg()
        try:
            started = time.perf_counter()
            result = mp3_decode.decode_mp3_to_float("truncated.mp3")
            elapsed = time.perf_counter() - started
        finally:
            mp3_decode._mpg123 = original
        self.assertIsNone(result)
        self.assertLessEqual(reads["n"], mp3_decode.MPG123_MAX_IDLE_READS + 1)
        self.assertLess(elapsed, 2.0)

    def test_progress_is_not_counted_as_idle(self):
        from globalPlugins.audiothemes.unspoken import mp3_decode

        reads = {"n": 0}

        class FakeMpg:
            def mpg123_new(self, a, b):
                return 1

            def mpg123_open(self, mh, path):
                return 0

            def mpg123_getformat(self, mh, rate, channels, encoding):
                rate._obj.value = 44100
                channels._obj.value = 1
                encoding._obj.value = 0
                return 0

            def mpg123_read(self, mh, buf, size, done):
                reads["n"] += 1
                if reads["n"] > 5000:
                    raise AssertionError("the decode never stopped")
                if reads["n"] <= 200:
                    for i in range(4):
                        buf[i] = 0
                    done._obj.value = 4
                    return mp3_decode.MPG123_OK
                done._obj.value = 0
                return mp3_decode.MPG123_DONE

            def mpg123_close(self, mh):
                return 0

            def mpg123_delete(self, mh):
                return None

        original = mp3_decode._mpg123
        mp3_decode._mpg123 = FakeMpg()
        try:
            result = mp3_decode.decode_mp3_to_float("ok.mp3")
        finally:
            mp3_decode._mpg123 = original
        self.assertIsNotNone(result)
        samples, rate, channels = result
        self.assertEqual(len(samples), 400)
        self.assertEqual(rate, 44100)
        self.assertEqual(channels, 1)


class SteamBufferTests(PlaybackCase):
    def test_zero_length_output_is_still_freed(self):
        from globalPlugins.audiothemes.unspoken import steam_audio

        freed = []

        class Dll:
            def process_sound(self, buf, length, ax, ay, out_ptr, out_len):
                import ctypes as _c

                buf_obj = _c.create_string_buffer(8)
                _c.cast(out_ptr, _c.POINTER(_c.POINTER(_c.c_int16)))[0] = _c.cast(
                    buf_obj, _c.POINTER(_c.c_int16)
                )
                _c.cast(out_len, _c.POINTER(_c.c_int))[0] = 0
                return True

            def free_output_sound(self, ptr):
                freed.append(ptr)

            def cleanup_steam_audio(self):
                return None

        sa = object.__new__(steam_audio.SteamAudio)
        sa.dll = Dll()
        sa.initialized = True
        result = sa.process_sound(array.array("f", [0.0] * 16), 0.0, 0.0)
        self.assertEqual(result, b"")
        self.assertEqual(len(freed), 1, "the DLL output buffer was leaked")


class TestTheHealthWarningTellsTwoKindsOfSilenceApart(unittest.TestCase):
    """A role with no sound is designed silence; a lost device is not.

    The shipped Default theme has no file for 27 roles.  Every time the user
    landed on one of them the health check reported, as a WARNING, that sounds
    were requested and none reached the audio device - a lie.  Suppressing that
    gate outright then hid the real thing the check exists for: a missing player
    or a failed feed is reported even when the last sound asked for had no file
    in the theme.
    """

    def setUp(self):
        import importlib
        import nvda_runtime as rt

        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.unspoken = importlib.import_module("globalPlugins.audiothemes.unspoken")
        self.log = support.StubLog()
        self.unspoken.log = self.log

    def player(self, gate, device=True, feed_failed=False, requested=True):
        """A player holding the state one check_playback_health() call reads."""
        player = object.__new__(self.unspoken.UnspokenPlayer)
        player._terminated = False
        player._last_gate = gate
        player._last_request_time = (
            time.monotonic() if requested else time.monotonic() - 30.0
        )
        player._last_queue_time = 0.0
        player._last_health_warn = 0.0
        player._playback_guard = threading.Lock()
        player._feeding = False
        player._feed_failed = feed_failed
        player._repairing = False
        player._audio_queue = types.SimpleNamespace(qsize=lambda: 0)
        player.wave_player = object() if device else None
        return player

    def warnings(self):
        return [text for level, text in self.log.messages if level == "warning"]

    def test_a_role_with_no_sound_does_not_report_a_stall(self):
        self.player("missing-sound").check_playback_health()
        self.assertEqual([], self.log.messages)

    def test_a_role_with_no_sound_still_reports_a_lost_device(self):
        self.player("missing-sound", device=False).check_playback_health()
        self.assertEqual(1, len(self.warnings()), self.log.messages)
        self.assertIn("none reached the audio device", self.warnings()[0])

    def test_a_failed_feed_is_reported_even_after_a_role_with_no_sound(self):
        self.player("missing-sound", feed_failed=True).check_playback_health()
        self.assertEqual(1, len(self.warnings()), self.log.messages)

    def test_a_real_stall_still_reports(self):
        self.player("").check_playback_health()
        self.assertEqual(1, len(self.warnings()), self.log.messages)
        self.assertIn("none reached the audio device", self.warnings()[0])

    def test_a_lost_device_with_nothing_requested_says_nothing(self):
        # Nothing was asked for, so the silence says nothing about the device.
        self.player("missing-sound", device=False, requested=False).check_playback_health()
        self.assertEqual([], self.log.messages)

    def test_a_healthy_device_with_a_sound_just_queued_says_nothing(self):
        player = self.player("")
        player._last_queue_time = time.monotonic()
        player.check_playback_health()
        self.assertEqual([], self.log.messages)

    def test_the_other_design_gates_are_still_quiet(self):
        for gate in ("themes-disabled", "no-sounds", "say-all", "app-disabled", "typing-fast", "preview"):
            self.log.messages.clear()
            self.player(gate, device=False).check_playback_health()
            self.assertEqual([], self.log.messages, gate)


if __name__ == "__main__":
    unittest.main()
