# -*- coding: UTF-8 -*-
"""Round-2 regressions: a theme sound that will not decode, the per-sound
processing lock, the prefetch's hold on the GIL, and the peak-scaling cost.

These drive the real handler scan, the real UnspokenPlayer and the real
prefetch helpers against the fake NVDA runtime in ``nvda_runtime``.
"""

import array
import os
import shutil
import struct
import sys
import threading
import time
import unittest

import support
import nvda_runtime

BUTTON = 10
LINK = 11


def write_wav(path, frames, sample_rate=44100, channels=1, bits=16):
    block_align = channels * bits // 8
    byte_rate = sample_rate * block_align
    fmt = struct.pack("<HHIIHH", 1, channels, sample_rate, byte_rate, block_align, bits)
    body = (
        b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
        + b"data" + struct.pack("<I", len(frames)) + frames
    )
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", len(body)) + body)


class FakeSteam:
    def __init__(self):
        self.initialized = True
        self.calls = []

    def initialize(self, sample_rate=44100, frame_size=1024):
        return True

    def cleanup(self):
        self.initialized = False

    def set_reverb_settings(self, **kwargs):
        return True

    def process_sound(self, buf, ax, ay):
        self.calls.append(("process", buf, ax, ay))
        return b"\x00\x00" * (len(buf) * 2)

    def apply_reverb(self, buf):
        return buf

    def peaks(self):
        return [max(abs(s) for s in c[1]) for c in self.calls if c[0] == "process"]


class FakePlayer:
    def __init__(self):
        self.closed = False
        self.feeds = []

    def feed(self, data):
        self.feeds.append(len(data))

    def stop(self):
        return None

    def close(self):
        self.closed = True

    def enableTrimmingLeadingSilence(self, value):
        return None


class Base(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken
        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_probe2_tmp")
        os.makedirs(self.tmp, exist_ok=True)

    def tearDown(self):
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_player(self, steam=None):
        unspoken = self.unspoken
        steam = steam if steam is not None else FakeSteam()
        original = unspoken.steam_audio.get_steam_audio
        unspoken.steam_audio.get_steam_audio = lambda: steam
        try:
            player = unspoken.UnspokenPlayer()
        finally:
            unspoken.steam_audio.get_steam_audio = original
        player._cached_config = {
            "enable_audio_themes": True, "noSounds": False, "HRTF": True,
            "output_mode": "stereo", "UnspokenReverb": False, "AudioCache": True,
            "enable_ffmpeg": False,
        }
        player.use_synth_volume = False
        player.volume = 100
        player.wave_player = FakePlayer()
        player.typing_players = [FakePlayer() for _ in range(2)]
        return player

    def wav(self, name, seconds=0.05, peak=0.9):
        path = os.path.join(self.tmp, name)
        frames = bytearray()
        for i in range(int(44100 * seconds)):
            frames += struct.pack("<h", int(peak * 32767) * (1 if i % 2 == 0 else -1))
        write_wav(path, bytes(frames))
        return path

    def wait_for(self, cond, timeout=2.0):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.005)
        return cond()


class CorruptThemeSoundTests(Base):
    """A theme file the decoder refuses must not break playback."""

    def build(self):
        from globalPlugins.audiothemes import handler as hm
        theme = os.path.join(self.tmp, "theme")
        os.makedirs(theme, exist_ok=True)
        with open(os.path.join(theme, "10.wav"), "wb") as handle:
            handle.write(b"not a wav file" * 40)
        self.wav(os.path.join("theme", "11.wav"))
        player = self.make_player()
        result = hm.scan_theme_sounds(theme, player, supported=("wav",), lazy=True)
        return hm, theme, player, result

    def test_play_does_not_raise_on_an_undecodable_sound(self):
        hm, theme, player, result = self.build()
        sound = result["sounds"][BUTTON]
        self.assertIsInstance(sound, hm._LazySound)
        # Used to raise KeyError("raw_data") out of every navigation event.
        player.play({"name": "10"}, sound)
        self.assertTrue(sound.failed)
        self.assertEqual([], player.wave_player.feeds)

    def test_the_role_is_cleared_so_the_fallback_chain_still_runs(self):
        hm, theme, player, result = self.build()
        result["sounds"][BUTTON].materialise()
        self.assertIsNone(result["sounds"].get(BUTTON))
        self.assertIsNone(result["sounds"][BUTTON])
        self.assertEqual(["10.wav"], result["unreadable"])
        staple = next(iter(hm.STAPLE_ROLES))
        self.assertIn(staple, hm.missing_staple_roles({staple: None}))
        self.assertNotIn(staple, hm.missing_staple_roles({staple: {"path": "x"}}))
        # The theme's own fallback still finds a playable sound: the handler's
        # "first available" step skips the cleared role.
        playable = next((s for s in result["sounds"].values() if s is not None), None)
        self.assertIsNotNone(playable)

    def test_a_working_sound_is_unaffected(self):
        hm, theme, player, result = self.build()
        sound = result["sounds"][LINK]
        sound.materialise()
        self.assertFalse(sound.failed)
        self.assertIs(result["sounds"].get(LINK), sound)
        self.assertEqual([], result["unreadable"])


class SpokenGapReportTests(Base):
    """The blind user has to hear that a theme sound could not be decoded."""

    def theme_with(self, files):
        from globalPlugins.audiothemes import handler as hm
        folder = os.path.join(self.tmp, "spoken")
        os.makedirs(folder, exist_ok=True)
        for name, payload in files.items():
            target = os.path.join(folder, name)
            if payload is None:
                frames = bytearray()
                for i in range(441):
                    frames += struct.pack("<h", int(0.5 * 32767) * (1 if i % 2 == 0 else -1))
                write_wav(target, bytes(frames))
            else:
                with open(target, "wb") as handle:
                    handle.write(payload)
        player = self.make_player()
        theme = hm.AudioTheme(name="Forest", directory=folder, author="", summary="")
        theme.load(player, lazy=True)
        return hm, theme, player

    def test_a_clean_theme_says_nothing_about_unreadable_files(self):
        hm, theme, player = self.theme_with({"11.wav": None})
        self.assertEqual([], theme.unreadable_files)
        self.assertNotIn("could not be decoded", theme.gap_message)

    def test_the_existing_message_is_unchanged_without_unreadable_files(self):
        hm, theme, player = self.theme_with({"11.wav": None})
        # With no unreadable file the new sentence contributes nothing, so the
        # spoken report is exactly what it was before.
        self.assertEqual("", hm.unreadable_files_message("Forest", []))
        self.assertNotIn("could not be decoded", theme.gap_message)
        self.assertIn("roles have no sound", theme.gap_message)

    def test_an_undecodable_file_is_spoken_once(self):
        hm, theme, player = self.theme_with({"10.wav": b"not a wav at all" * 40})
        # Nothing is decoded at load time, so the report is silent so far.
        self.assertEqual([], self.h.messages())
        theme.sounds[BUTTON].materialise()
        hm.announce_theme_sound_gaps(theme)
        self.h.runtime.flush_call_afters()
        spoken = self.h.messages()
        self.assertEqual(1, len(spoken), spoken)
        self.assertIn("10.wav", spoken[0])
        self.assertIn("Forest", spoken[0])
        # A second announce does not repeat it.
        hm.announce_theme_sound_gaps(theme)
        self.h.runtime.flush_call_afters()
        self.assertEqual(1, len(self.h.messages()))

    def test_the_missing_roles_sentence_survives(self):
        hm, theme, player = self.theme_with({"10.wav": b"not a wav at all" * 40})
        theme.sounds[BUTTON].materialise()
        message = hm.unreadable_files_message("Forest", theme.unreadable_files)
        self.assertIn("10.wav", message)
        self.assertIn("1", message)
        roles = hm.missing_roles_message("Forest", [1, 2])
        self.assertIn("roles have no sound", roles)


class ProcessingLockTests(Base):
    def test_the_lock_exists_before_anyone_needs_it(self):
        player = self.make_player()
        sound = player.make_sound_object(self.wav("lock.wav"))
        self.assertIsInstance(sound.get("_lock"), type(threading.Lock()))

    def test_two_threads_process_a_sound_once(self):
        player = self.make_player()
        sound = player.make_sound_object(self.wav("lock2.wav"))
        sound["_processed"] = False
        sound.pop("data", None)
        calls = {"n": 0}
        original = player._process_sound_locked

        def counted(sd):
            calls["n"] += 1
            time.sleep(0.03)  # keep the window open for the second caller
            return original(sd)

        player._process_sound_locked = counted
        errors = []

        def run():
            try:
                player._ensure_processed(sound)
            except Exception as exc:  # pragma: no cover - the failure we look for
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        self.assertEqual([], errors)
        self.assertEqual(1, calls["n"])


class PeakCachingTests(Base):
    def test_the_peak_is_measured_once_and_reused(self):
        steam = FakeSteam()
        player = self.make_player(steam)
        player.volume = 150
        sound = player.make_sound_object(self.wav("peak.wav", peak=0.99))
        player.play({"name": "a", "location": (0, 0, 100, 100)}, sound)
        first = sound.get("_peak")
        self.assertIsNotNone(first)
        player.play({"name": "b", "location": (300, 300, 100, 100)}, sound)
        self.assertEqual(first, sound.get("_peak"))
        self.assertEqual([1.0, 1.0], [round(p, 6) for p in steam.peaks()])

    def test_scaling_from_the_cached_peak_is_the_same_buffer(self):
        player = self.make_player()
        scaled = array.array("f", [s * 1.5 for s in [0.1, -0.99, 0.5, 0.0, 0.98, -0.2]])
        expected = self.unspoken._limit_peak(scaled)
        got = player._limit_with_peak(scaled, 0.99 * 1.5)
        self.assertEqual(len(expected), len(got))
        for a, b in zip(expected, got):
            self.assertAlmostEqual(a, b, places=6)

    def test_a_sound_under_full_scale_is_not_touched(self):
        player = self.make_player()
        buffer = array.array("f", [0.1, -0.5, 0.5])
        self.assertIs(player._limit_with_peak(buffer, 0.5), buffer)


class PrefetchSwitchIntervalTests(Base):
    def test_the_interval_is_lowered_and_put_back(self):
        from globalPlugins.audiothemes import handler as hm
        before = sys.getswitchinterval()
        hm._lower_switch_interval()
        try:
            self.assertEqual(hm.PREFETCH_SWITCH_INTERVAL, sys.getswitchinterval())
        finally:
            hm._restore_switch_interval()
        self.assertEqual(before, sys.getswitchinterval())

    def test_overlapping_prefetches_restore_once(self):
        from globalPlugins.audiothemes import handler as hm
        before = sys.getswitchinterval()
        hm._lower_switch_interval()
        hm._lower_switch_interval()
        hm._restore_switch_interval()
        self.assertEqual(hm.PREFETCH_SWITCH_INTERVAL, sys.getswitchinterval())
        hm._restore_switch_interval()
        self.assertEqual(before, sys.getswitchinterval())
        self.assertEqual(0, hm._switch_depth)


if __name__ == "__main__":
    unittest.main()
