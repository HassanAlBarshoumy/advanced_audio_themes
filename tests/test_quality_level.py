# -*- coding: UTF-8 -*-
"""One quality level above the detailed switches, and no idle monitor.

The default must be the lightest thing that still works, on every machine: the
heavy audio processing (3D, reverb, smart volume, envelope smoothing, noise
gate, bass boost, silence trimming) is off, and the strong settings stay
available - a level is a preset, not a lock, and the individual options keep
working after it.

The system status monitor is a Win32 window with a message loop and two timers.
It used to start on every startup whatever the setting, keeping a thread alive
for sounds the user had switched off.
"""

import types
import unittest
from typing import ClassVar

import nvda_runtime as rt

# The preset writes configuration keys, so the reverb switch is "Reverb" - the
# name the [unspoken] section uses and the one the handler reads.  The player's
# own cached config calls it UnspokenReverb (handler.py, "UnspokenReverb":
# unspoken_cfg.get("Reverb", False)), which is a different dict.
HEAVY_KEYS = ("audio3d", "Reverb", "SmartVolume", "SmoothEnvelope",
              "NoiseGate", "BassBoost", "TrimSilence")


class FakeMonitor:
    instances: ClassVar[list] = []

    def __init__(self, *args, **kwargs):
        self.stopped = False
        FakeMonitor.instances.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class QualityCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        import importlib

        cls.handler_module = importlib.import_module("globalPlugins.audiothemes.handler")
        cls.system_status = importlib.import_module("globalPlugins.audiothemes.systemStatus")

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def setUp(self):
        self.audio = {}
        self.unspoken = {}
        FakeMonitor.instances = []
        self.saved_monitor = self.system_status.SystemStatusMonitor
        self.system_status.SystemStatusMonitor = FakeMonitor

    def tearDown(self):
        self.system_status.SystemStatusMonitor = self.saved_monitor

    def apply(self, level):
        return self.handler_module.apply_quality_level(level, self.audio, self.unspoken)

    def value(self, key):
        return self.unspoken.get(key, self.audio.get(key))


class TestQualityPresets(QualityCase):
    def test_the_shipped_default_is_light(self):
        self.assertEqual("light", rt.spec_default(self.h.config_defaults and
                                                  self.handler_module.audiothemes_config_defaults["quality_level"]))

    def test_light_turns_every_heavy_switch_off(self):
        self.audio.update({"audio3d": True})
        self.unspoken.update({key: True for key in HEAVY_KEYS if key != "audio3d"})
        self.apply("light")
        for key in HEAVY_KEYS:
            self.assertIs(False, self.value(key), key)

    def test_full_turns_every_heavy_switch_on(self):
        self.apply("full")
        for key in HEAVY_KEYS:
            self.assertIs(True, self.value(key), key)

    def test_medium_keeps_3d_off_and_the_processing_on(self):
        self.apply("medium")
        self.assertIs(False, self.value("audio3d"))
        self.assertIs(True, self.value("SmartVolume"))
        self.assertIs(True, self.value("TrimSilence"))
        self.assertIs(False, self.value("NoiseGate"))

    def test_3d_belongs_to_the_audio_section_and_the_rest_to_unspoken(self):
        self.apply("full")
        self.assertIs(True, self.audio["audio3d"])
        self.assertIs(True, self.unspoken["Reverb"])

    def test_only_the_preset_keys_are_touched(self):
        self.audio["volume"] = 55
        self.unspoken["RoomSize"] = 70
        self.apply("full")
        self.assertEqual(55, self.audio["volume"])
        self.assertEqual(70, self.unspoken["RoomSize"])

    def test_an_unknown_level_changes_nothing(self):
        self.assertEqual([], self.apply("turbo"))
        self.assertEqual({}, self.audio)
        self.assertEqual({}, self.unspoken)

    def test_the_changed_keys_are_reported(self):
        changed = self.apply("full")
        self.assertIn("audio3d", changed)
        self.assertEqual([], self.apply("full"))


class TestSystemMonitor(QualityCase):
    def handler(self, enabled):
        handler = self.h.handler
        handler._cached_config = dict(self.h.config_defaults)
        handler._cached_config["sys_status_enabled"] = enabled
        handler._system_monitor = None
        handler._closed = False
        handler._play_system_sound = lambda *args, **kwargs: None
        for name in ("_sync_system_status_monitor", "_start_system_status_monitoring"):
            setattr(handler, name, types.MethodType(
                getattr(self.handler_module.AudioThemesHandler, name), handler))
        return handler

    def test_nothing_starts_while_system_sounds_are_off(self):
        handler = self.handler(enabled=False)
        handler._sync_system_status_monitor()
        self.assertEqual([], FakeMonitor.instances)

    def test_the_monitor_starts_when_system_sounds_are_on(self):
        handler = self.handler(enabled=True)
        handler._sync_system_status_monitor()
        self.assertEqual(1, len(FakeMonitor.instances))

    def test_turning_system_sounds_off_stops_the_monitor(self):
        handler = self.handler(enabled=True)
        handler._sync_system_status_monitor()
        monitor = handler._system_monitor
        handler._cached_config["sys_status_enabled"] = False
        handler._sync_system_status_monitor()
        self.assertTrue(monitor.stopped)
        self.assertIsNone(handler._system_monitor)

    def test_a_second_sync_does_not_start_a_second_monitor(self):
        handler = self.handler(enabled=True)
        handler._sync_system_status_monitor()
        handler._sync_system_status_monitor()
        self.assertEqual(1, len(FakeMonitor.instances))


class TestTimerHotPath(unittest.TestCase):
    """The 250 ms tick must cost almost nothing, and the health check must not
    ride on it."""

    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_the_extension_point_check_is_throttled(self):
        self.plugin._last_ep_check = 0.0
        self.plugin._ensure_nav_event_registration()
        first = self.plugin._last_ep_check
        self.assertNotEqual(0.0, first)
        self.plugin._ensure_nav_event_registration()
        self.assertEqual(first, self.plugin._last_ep_check)

    def test_the_check_runs_again_after_the_window(self):
        self.plugin._last_ep_check = 0.0
        self.plugin._ensure_nav_event_registration()
        first = self.plugin._last_ep_check
        self.plugin._last_ep_check = first - self.plugin.NAV_EP_RECHECK_S - 1.0
        self.plugin._ensure_nav_event_registration()
        self.assertNotEqual(self.plugin._last_ep_check, first - self.plugin.NAV_EP_RECHECK_S - 1.0)

    def test_the_health_check_has_its_own_chain(self):
        self.plugin._health_check_timer = None
        self.plugin._schedule_health_check()
        timer = self.plugin._health_check_timer
        self.assertIsNotNone(timer)
        self.assertEqual(self.plugin.HEALTH_CHECK_INTERVAL_MS, timer.milliseconds)
        # It calls the player's check and reschedules itself.
        checked = []
        self.h.handler.player = types.SimpleNamespace(
            check_playback_health=lambda: checked.append(1)
        )
        timer.fire()
        self.assertEqual([1], checked)
        self.assertIsNot(timer, self.plugin._health_check_timer)

    def test_a_finished_plugin_stops_the_chain(self):
        self.plugin._schedule_health_check()
        timer = self.plugin._health_check_timer
        self.plugin.terminate()
        self.assertTrue(timer.stopped)

    def test_the_timer_dispatch_counter_starts_at_zero(self):
        self.assertEqual(0, self.plugin._timer_dispatch_count)


class TestOnlyTheGateStartsTheMonitor(unittest.TestCase):
    """Every start goes through the setting, including the startup fallback."""

    def test_no_direct_start_call_is_left_in_the_handler(self):
        import importlib
        import pathlib

        h = rt.harness(build_plugin=False)
        h.__enter__()
        try:
            module = importlib.import_module("globalPlugins.audiothemes.handler")
            source = pathlib.Path(module.__file__).read_text(encoding="utf-8")
        finally:
            h.__exit__(None, None, None)
        direct = [
            line.strip()
            for line in source.splitlines()
            if "_start_system_status_monitoring()" in line and not line.strip().startswith("def ")
        ]
        self.assertEqual(1, len(direct), direct)


class TestMonitorStopRace(unittest.TestCase):
    """stop() must not block for three seconds on a thread with no window yet."""

    def setUp(self):
        import importlib

        h = rt.harness(build_plugin=False)
        h.__enter__()
        self.h = h
        self.module = importlib.import_module("globalPlugins.audiothemes.systemStatus")
        self.monitor = self.module.SystemStatusMonitor.__new__(self.module.SystemStatusMonitor)
        self.monitor._running = True
        self.monitor._hwnd = None
        self.joins = []

        class FakeThread:
            def join(self, timeout=None):
                self_timeouts.append(timeout)

        self_timeouts = self.joins
        self.monitor._thread = FakeThread()
        self.saved_user32 = self.module.user32
        self.posted = []
        self.module.user32 = types.SimpleNamespace(
            PostMessageW=lambda *args: self.posted.append(args)
        )

    def tearDown(self):
        self.module.user32 = self.saved_user32
        self.h.__exit__(None, None, None)

    def test_a_thread_without_a_window_does_not_block_the_stop(self):
        self.monitor.stop()
        self.assertEqual([0.2], self.joins)
        self.assertEqual([], self.posted)

    def test_a_live_window_is_asked_to_quit(self):
        self.monitor._hwnd = 4242
        self.monitor.stop()
        self.assertEqual([3], self.joins)
        self.assertEqual(1, len(self.posted))
        self.assertFalse(self.monitor._running)


if __name__ == "__main__":
    unittest.main()


class FakeTimer:
    def __init__(self):
        self.running = False
        self.starts = []

    def IsRunning(self):
        return self.running

    def Start(self, milliseconds):
        self.starts.append(milliseconds)
        self.running = True

    def Stop(self):
        self.running = False


class TestNavigationTimer(QualityCase):
    """The 250 ms timer must not wake for sounds that are switched off."""

    def plugin(self, enabled):
        # The real method, bound to a stand-in for the plugin.
        class Fake:
            pass

        plugin = Fake()
        plugin.handler = self.h.handler
        plugin._navigation_timer = FakeTimer()
        plugin.NAV_TIMER_MS = self.h.addon.GlobalPlugin.NAV_TIMER_MS
        plugin._sync_navigation_timer = types.MethodType(
            self.h.addon.GlobalPlugin._sync_navigation_timer, plugin
        )
        self.h.handler._cached_config = dict(self.h.config_defaults)
        self.h.handler._cached_config["enable_audio_themes"] = enabled
        return plugin

    def test_it_runs_while_theme_sounds_are_on(self):
        plugin = self.plugin(enabled=True)
        plugin._sync_navigation_timer()
        self.assertTrue(plugin._navigation_timer.running)
        self.assertEqual([250], plugin._navigation_timer.starts)

    def test_it_stops_when_theme_sounds_are_off(self):
        plugin = self.plugin(enabled=False)
        plugin._navigation_timer.Start(250)
        plugin._sync_navigation_timer()
        self.assertFalse(plugin._navigation_timer.running)

    def test_switching_the_sounds_back_on_restarts_it(self):
        plugin = self.plugin(enabled=False)
        plugin._sync_navigation_timer()
        self.h.handler._cached_config["enable_audio_themes"] = True
        plugin._sync_navigation_timer()
        self.assertTrue(plugin._navigation_timer.running)

    def test_it_is_not_restarted_when_already_running(self):
        plugin = self.plugin(enabled=True)
        plugin._sync_navigation_timer()
        plugin._sync_navigation_timer()
        self.assertEqual([250], plugin._navigation_timer.starts)
