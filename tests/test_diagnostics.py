# -*- coding: UTF-8 -*-
"""The measurements that answer "who is holding NVDA's main thread?".

The user's report was that a dialog stopped taking keys after the first Tab.
Nothing in this add-on swallows keys, so the remaining explanation is a busy
main thread. These tests pin the two measurements that make that visible, and
the one command that gets the result off the user's machine without a dialog:
they plant a delay of their own and require the report to show it.
"""

import unittest

import nvda_runtime


def addon_diagnostics(h):
    import globalPlugins.audiothemes.diagnostics as diagnostics

    return diagnostics


class DiagnosticsCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        self.diagnostics = addon_diagnostics(self.h)
        self.diagnostics.reset()
        self._real_now = self.diagnostics.now_ms
        self.clock = [1000.0]

    def tearDown(self):
        self.diagnostics.now_ms = self._real_now
        self.diagnostics.reset()

    def use_fake_clock(self):
        """A clock the test advances itself, so a delay costs no real time."""

        def fake_now():
            return self.clock[0]

        self.diagnostics.now_ms = fake_now

    def advance(self, milliseconds):
        self.clock[0] += milliseconds


class TestASlowOperationIsRecorded(DiagnosticsCase):
    def test_a_fast_operation_is_counted_but_not_reported_as_slow(self):
        self.use_fake_clock()
        with self.diagnostics.measure("quick thing"):
            self.advance(5)
        stats = self.diagnostics._stats["quick thing"]
        self.assertEqual(1, stats["count"])
        self.assertEqual(5.0, stats["max"])
        self.assertEqual([], list(self.diagnostics._slow))

    def test_an_operation_over_the_limit_is_recorded_with_its_name_and_duration(self):
        self.use_fake_clock()
        with self.diagnostics.measure("theme load"):
            self.advance(120)
        recorded = list(self.diagnostics._slow)
        self.assertEqual(1, len(recorded))
        self.assertEqual("theme load", recorded[0]["name"])
        self.assertEqual(120.0, recorded[0]["ms"])

    def test_the_planted_delay_reaches_the_report(self):
        self.use_fake_clock()
        with self.diagnostics.measure("audio player init"):
            self.advance(340)
        report = self.diagnostics.build_report()
        self.assertIn("audio player init", report)
        self.assertIn("340 ms", report)

    def test_the_operation_being_measured_is_named_while_it_runs(self):
        seen = []
        with self.diagnostics.measure("handler.configure"):
            seen.append(self.diagnostics.current_operation())
        self.assertEqual(["handler.configure"], seen)
        self.assertIsNone(self.diagnostics.current_operation())


class TestAMainLoopStallIsRecorded(DiagnosticsCase):
    def test_a_late_beat_is_a_stall_and_names_what_was_running(self):
        self.diagnostics.heartbeat_tick(now=0)
        with self.diagnostics.measure("theme reload"):
            self.diagnostics.heartbeat_tick(now=600)
        stalls = list(self.diagnostics._stalls)
        self.assertEqual(1, len(stalls))
        # 600 ms between beats, 200 of which are the beat itself: 400 ms late.
        self.assertEqual(400.0, stalls[0]["ms"])
        self.assertEqual("theme reload", stalls[0]["during"])

    def test_an_on_time_beat_records_nothing(self):
        self.diagnostics.heartbeat_tick(now=0)
        self.diagnostics.heartbeat_tick(now=210)
        self.assertEqual([], list(self.diagnostics._stalls))

    def test_the_stall_reaches_the_report(self):
        self.diagnostics.heartbeat_tick(now=0)
        self.diagnostics.heartbeat_tick(now=900)
        report = self.diagnostics.build_report()
        self.assertIn("Main-loop stalls", report)
        self.assertIn("700 ms late", report)

    def test_starting_the_heartbeat_twice_keeps_one_timer(self):
        first = self.diagnostics.start_heartbeat()
        second = self.diagnostics.start_heartbeat()
        self.assertIs(first, second)
        self.diagnostics.stop_heartbeat()
        self.assertIsNone(self.diagnostics._timer[0])


class TestTheReport(DiagnosticsCase):
    def test_it_carries_the_version_the_environment_and_the_state(self):
        report = self.diagnostics.build_report(
            extra={"keyboard hook": "registered", "add-on enabled": "yes"}
        )
        self.assertIn("diagnostic report", report)
        self.assertIn("Environment:", report)
        self.assertIn("keyboard hook: registered", report)
        self.assertIn("add-on enabled: yes", report)
        self.assertIn("Startup phases", report)

    def test_a_startup_phase_is_kept_even_when_it_is_fast(self):
        self.diagnostics.phase("handler build", 12)
        self.assertIn("handler build", self.diagnostics.build_report())

    def point_the_log_at(self, name):
        """Point NVDA's log at *name*, or at nothing when it is None."""
        import types

        import logHandler

        missing = object()
        previous = getattr(logHandler, "logFile", missing)

        def restore():
            if previous is missing:
                if hasattr(logHandler, "logFile"):
                    del logHandler.logFile
            else:
                logHandler.logFile = previous

        self.addCleanup(restore)
        if name is None:
            if hasattr(logHandler, "logFile"):
                del logHandler.logFile
        else:
            logHandler.logFile = types.SimpleNamespace(name=name)

    def test_it_says_so_when_the_log_cannot_be_read(self):
        self.point_the_log_at("/nonexistent/nvda.log")
        report = self.diagnostics.build_report(log_lines=5)
        self.assertIn("NVDA log: could not be read", report)

    def test_it_says_so_when_no_log_is_open(self):
        self.point_the_log_at(None)
        report = self.diagnostics.build_report(log_lines=5)
        self.assertIn("NVDA log: not available", report)

    def test_it_copies_the_end_of_a_real_log(self):
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False, encoding="utf-8") as handle:
            handle.write("line one\nline two\nAUDIO_THEMES: startup v10.17 hook=registered\n")
            name = handle.name
        self.addCleanup(lambda: __import__("os").unlink(name))
        self.point_the_log_at(name)
        report = self.diagnostics.build_report(log_lines=10)
        self.assertIn("AUDIO_THEMES: startup v10.17 hook=registered", report)


class TestTheMenuCommand(DiagnosticsCase):
    def test_it_copies_the_report_and_says_so(self):
        plugin = self.h.plugin
        plugin.on_diagnostic_report_clicked()
        copied = self.h.runtime.copied
        self.assertEqual(1, len(copied))
        self.assertIn("Advanced Audio Themes", copied[0])
        self.assertIn("Diagnostic report copied", self.h.runtime.messages)

    def test_the_copied_report_names_the_hook_and_the_guide_decision(self):
        self.h.plugin.on_diagnostic_report_clicked()
        report = self.h.runtime.copied[0]
        self.assertIn("keyboard hook:", report)
        self.assertIn("setup guide opens on this start:", report)

    def test_it_also_writes_the_report_beside_the_user_configuration(self):
        import os

        import globalVars

        self.h.plugin.on_diagnostic_report_clicked()
        path = os.path.join(
            globalVars.appArgs.configPath, "audio-themes", "diagnostic-report.txt"
        )
        self.assertTrue(os.path.isfile(path), path)
        with open(path, encoding="utf-8") as handle:
            written = handle.read()
        self.assertIn("Advanced Audio Themes", written)
        self.assertEqual(self.h.runtime.copied[0], written)

    def test_it_copies_even_when_the_report_builder_fails(self):
        diagnostics = self.diagnostics
        real = diagnostics.build_report

        def broken(*args, **kwargs):
            raise RuntimeError("no report for you")

        diagnostics.build_report = broken
        try:
            text = self.h.plugin.on_diagnostic_report_clicked()
        finally:
            diagnostics.build_report = real
        self.assertIsInstance(text, str)
        self.assertIn("could not be built", text)
        self.assertEqual(1, len(self.h.runtime.copied))
        self.assertIn("Diagnostic report copied", self.h.runtime.messages)


class TestThePluginDefersTheHandlerWork(unittest.TestCase):
    def test_the_plugin_asks_the_handler_to_defer_its_configure(self):
        h = nvda_runtime.harness(build_plugin=False)
        with h:
            calls = []

            def factory(*args, **kwargs):
                calls.append(kwargs)
                return h.handler

            h.addon.AudioThemesHandler = factory
            h.plugin = h.addon.GlobalPlugin()
            self.assertEqual([{"defer_configure": True}], calls)


class TestTheGuideDoesNotReopenAfterAnUpdate(DiagnosticsCase):
    """The parent's hypothesis: a guide that reopens after every update would
    put a modal dialog over NVDA's own installer confirmation."""

    def wizard(self):
        import globalPlugins.audiothemes.wizard as wizard

        return wizard

    def test_a_config_from_an_earlier_version_does_not_open_the_guide(self):
        wizard = self.wizard()
        section = self.h.section()
        # A user who has changed one setting: that is what an update leaves behind.
        section["volume"] = 40
        self.assertTrue(wizard.has_used_the_addon_before())
        self.assertFalse(wizard.should_open())

    def test_a_clean_install_opens_it_once_and_never_again(self):
        wizard = self.wizard()
        self.assertFalse(wizard.has_used_the_addon_before())
        self.assertTrue(wizard.should_open())
        wizard.mark_shown()
        self.assertFalse(wizard.should_open())

    def test_the_decision_is_recorded_for_the_report(self):
        wizard = self.wizard()
        wizard.mark_shown()
        self.h.plugin._show_first_run_guide()
        self.assertEqual(
            "no",
            self.diagnostics._notes.get("setup guide opens on this start"),
        )

    def test_a_first_install_records_that_the_guide_opens(self):
        self.h.plugin._show_first_run_guide()
        self.assertEqual(
            "yes",
            self.diagnostics._notes.get("setup guide opens on this start"),
        )


if __name__ == "__main__":
    unittest.main()
