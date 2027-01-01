# -*- coding: UTF-8 -*-
"""configure() must not reload the theme for a configuration that did not change.

A real user's NVDA log showed fifteen configure() calls in four seconds,
alternating between "enabled, theme Default" and "disabled, no theme", each one
rescanning the theme folder on the main thread for 357-476 ms, with six
main-thread freezes in the same window and a watchdog "Recovered from freeze
after 0.89 seconds". The keys were not lost at one button: the thread was busy.

These tests replay that sequence and require one theme load, not fifteen.
"""

import unittest

import nvda_runtime
import support


class ConfigureCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        from globalPlugins.audiothemes import diagnostics
        from globalPlugins.audiothemes.handler import AudioThemesHandler

        self.diagnostics = diagnostics
        self.diagnostics.reset()
        self.handler = AudioThemesHandler()
        # A real handler owns a real player (seven wave players and an audio
        # worker thread) and a prefetch thread.  Left open, those threads outlive
        # the harness's purge of globalPlugins between tests and re-import the
        # package from a thread, which is the deadlock Round 96 removed from the
        # other handler tests.  Cleanups run last-in-first-out, so this closes
        # before the harness unloads the package.
        self.addCleanup(self.handler.close)

    def loads(self):
        return self.diagnostics._stats.get("theme load", {}).get("count", 0)

    def configure_times(self, times):
        for _call in range(times):
            self.handler.configure()


class TestTheLoopIsClosed(ConfigureCase):
    def test_fifteen_configures_load_the_theme_once(self):
        first = self.loads()
        self.configure_times(14)
        self.assertEqual(
            first,
            self.loads(),
            "the theme was reloaded for a configuration that did not change",
        )
        self.assertEqual(15, self.handler._configure_calls)

    def test_a_nested_configure_does_not_load_the_theme_again(self):
        real = self.handler._apply_config
        nested = []

        def apply_then_reenter(*args, **kwargs):
            real(*args, **kwargs)
            if not nested:
                nested.append(True)
                self.handler.configure()

        self.handler._apply_config = apply_then_reenter
        self.handler.configure()
        self.assertEqual(1, self.handler._configure_reentrant)
        self.assertEqual(1, self.loads())

    def test_a_real_theme_change_still_loads(self):
        self.configure_times(3)
        before = self.loads()
        self.h.section()["active_theme"] = "SomeOtherTheme"
        self.handler.configure()
        self.assertGreater(
            self.loads(), before, "a real theme change did not load the theme"
        )

    def test_disabling_and_enabling_does_not_start_a_loop(self):
        self.h.section()["enable_audio_themes"] = False
        self.handler.configure()
        after_disable = self.loads()
        self.h.section()["enable_audio_themes"] = True
        self.handler.configure()
        after_enable = self.loads()
        self.assertEqual(after_disable + 1, after_enable)
        self.configure_times(6)
        self.assertEqual(after_enable, self.loads())


class TestTheGapReportIsLoggedOnce(ConfigureCase):
    def result(self, missing=27):
        return {
            "unmatched": ["a.ogg"],
            "unreadable": ["b.ogg"],
            "shadowed": [("old.ogg", "new.ogg")],
            "missing": list(range(missing)),
            "unsupported": [],
            "missing_core": [],
        }

    def setUp(self):
        super().setUp()
        from globalPlugins.audiothemes import handler as handler_module

        # report_theme_sound_gaps belongs to AudioTheme, whose folder is a
        # read-only property, so the method is borrowed onto a stand-in.
        class Theme:
            folder = "Default"
            name = "Default"
            _gap_fingerprint = None
            gap_message = ""
            report_theme_sound_gaps = handler_module.AudioTheme.report_theme_sound_gaps

        self.theme = Theme()
        self.log = support.StubLog()
        self._real_log = handler_module.log
        handler_module.log = self.log
        self.addCleanup(setattr, handler_module, "log", self._real_log)

    def warnings(self):
        return [text for level, text in self.log.messages if level == "warning"]

    def test_the_same_gap_is_logged_once_however_often_the_theme_loads(self):
        for _load in range(15):
            self.theme.report_theme_sound_gaps(self.result())
        self.assertLessEqual(len(self.warnings()), 4, self.warnings())

    def test_a_changed_gap_is_logged_again(self):
        self.theme.report_theme_sound_gaps(self.result())
        first = len(self.warnings())
        changed = self.result()
        changed["missing"] = [1, 2, 3]
        self.theme.report_theme_sound_gaps(changed)
        self.assertGreater(len(self.warnings()), first)

    def test_the_missing_roles_line_is_a_summary_not_a_list_of_27(self):
        self.theme.report_theme_sound_gaps(self.result())
        lines = [text for text in self.warnings() if "has no sound for 27 roles" in text]
        self.assertEqual(1, len(lines), self.warnings())
        self.assertIn("and 22 more", lines[0])
        self.assertLess(len(lines[0]), 200, lines[0])


if __name__ == "__main__":
    unittest.main()
