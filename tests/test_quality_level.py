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

HEAVY_KEYS = ("audio3d", "UnspokenReverb", "SmartVolume", "SmoothEnvelope",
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
        self.assertIs(True, self.unspoken["UnspokenReverb"])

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


if __name__ == "__main__":
    unittest.main()
