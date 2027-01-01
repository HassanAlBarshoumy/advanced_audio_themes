# -*- coding: UTF-8 -*-
"""Every configure() call says who made it.

A user's report showed the enable flag flipping ten times in seven seconds,
half a second apart, right after the settings dialog opened. The call count
said "a loop"; it could not say who was driving it. Each registration now
carries a label, and the label reaches the diagnostic report.
"""

import unittest

import nvda_runtime


class SourcesCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        from globalPlugins.audiothemes.handler import AudioThemesHandler

        self.handler = AudioThemesHandler()
        # Its prefetch thread must be stopped before the harness unloads the
        # package: a thread importing a submodule while the package is being
        # reloaded is exactly the deadlock this round is about.
        self.addCleanup(self.handler.close)

    def sources(self):
        return dict(self.handler._configure_sources)


class TestEachRegistrationIsLabelled(SourcesCase):
    def test_the_startup_call_is_labelled(self):
        self.assertEqual({"direct": 1}, self.sources())

    def test_the_registered_actions_are_labelled_not_bare(self):
        # Four registrations, four labels, and none of them is the bare
        # configure() that could not say where it came from.
        handlers = list(getattr(self.handler, "_configure_handlers", ()))
        self.assertEqual(4, len(handlers))
        self.assertNotIn(self.handler.configure, handlers)

    def test_closing_unregisters_the_labelled_handlers(self):
        from globalPlugins.audiothemes import handler as handler_module

        self.handler.close()
        before = self.handler._configure_calls
        handler_module.post_configSave.notify()
        self.assertEqual(
            before,
            self.handler._configure_calls,
            "a closed handler still applied a change",
        )

    def test_the_report_carries_the_sources_line(self):
        self.h.addon.AudioThemesHandler = lambda *args, **kwargs: self.handler
        self.h.plugin = self.h.addon.GlobalPlugin()
        expected = "direct=%d" % self.sources().get("direct", 0)
        state = self.h.plugin._diagnostic_state()
        self.assertIn("configure sources", state)
        self.assertIn(expected, state["configure sources"])


if __name__ == "__main__":
    unittest.main()
