# -*- coding: UTF-8 -*-
"""The two hooks the add-on puts into NVDA: vision's events and browse mode.

Both used to run against stand-ins: ``vision.handler.extensionPoints`` answered
every attribute with one, so registering there stored nothing, and
``BrowseModeTreeInterceptor._quickNavScript`` was a stand-in, so the patch could
be installed, called or lost with no test able to tell. These tests use models
that keep a real list of handlers and a real class attribute.
"""

import importlib
import unittest

import nvda_runtime as rt


class VisionCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.plugin = self.h.plugin
        self.vision = self.h.runtime.modules["vision"][0]

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_the_browse_mode_move_handler_is_registered(self):
        handlers = self.vision.handler.extensionPoints.post_browseModeMove.handlers
        self.assertIn(self.plugin._on_post_browseModeMove, handlers)

    def test_the_caret_move_handler_is_registered(self):
        handlers = self.vision.handler.extensionPoints.post_caretMove.handlers
        self.assertIn(self.plugin._on_post_caretMove, handlers)

    def test_the_registered_handler_really_runs(self):
        # The handler stamps the move before any of its gates, so a stamp means
        # the event reached the add-on and not just the extension point's list.
        self.plugin._last_browse_move_event = 0.0
        self.vision.handler.extensionPoints.post_browseModeMove.notify(None)
        self.assertGreater(
            self.plugin._last_browse_move_event, 0.0, "the vision event never reached the add-on"
        )

    def test_a_rebuilt_vision_handler_is_registered_again(self):
        # NVDA rebuilds vision.handler when a provider goes away, and that
        # drops every registration. The add-on re-checks and re-registers.
        import vision

        old = vision.handler
        vision.handler = type(old)()
        self.plugin._last_ep_check = 0.0
        self.plugin._registered_ep = old.extensionPoints
        self.plugin._ensure_nav_event_registration()
        handlers = vision.handler.extensionPoints.post_browseModeMove.handlers
        self.assertIn(self.plugin._on_post_browseModeMove, handlers)


class BrowseModeCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness()
        self.h.__enter__()
        self.browse = self.h.runtime.modules["browseMode"][0]
        self.quicknav = importlib.import_module("globalPlugins.audiothemes.quicknav")
        self.original = self.browse.BrowseModeTreeInterceptor._quickNavScript

    def tearDown(self):
        self.h.__exit__(None, None, None)

    def test_the_patch_wraps_the_real_script(self):
        interceptor = self.quicknav.BrowseModeQuickNavInterceptor(self.h.handler)
        interceptor.patch()
        self.addCleanup(interceptor.terminate)
        self.assertIsNot(
            self.original, self.browse.BrowseModeTreeInterceptor._quickNavScript
        )

    def test_the_original_script_still_runs_through_the_patch(self):
        interceptor = self.quicknav.BrowseModeQuickNavInterceptor(self.h.handler)
        interceptor.patch()
        self.addCleanup(interceptor.terminate)
        instance = self.browse.BrowseModeTreeInterceptor()
        self.browse.BrowseModeTreeInterceptor._quickNavScript(instance, object(), "heading")
        self.assertEqual(1, len(instance.quick_nav_calls), "the original script was not called")
        self.assertEqual(("heading",), instance.quick_nav_calls[0][1])

    def test_terminate_puts_the_original_back(self):
        interceptor = self.quicknav.BrowseModeQuickNavInterceptor(self.h.handler)
        interceptor.patch()
        interceptor.terminate()
        self.assertIs(self.original, self.browse.BrowseModeTreeInterceptor._quickNavScript)

    def test_a_patch_installed_after_ours_survives_our_terminate(self):
        interceptor = self.quicknav.BrowseModeQuickNavInterceptor(self.h.handler)
        interceptor.patch()
        foreign = lambda instance, gesture, *a, **k: None
        self.browse.BrowseModeTreeInterceptor._quickNavScript = foreign
        interceptor.terminate()
        self.assertIs(
            foreign,
            self.browse.BrowseModeTreeInterceptor._quickNavScript,
            "terminate() took another add-on's patch down with ours",
        )
        self.browse.BrowseModeTreeInterceptor._quickNavScript = self.original

    def test_the_browser_nav_patch_is_restored(self):
        before = self.browse.BrowseModeTreeInterceptor._quickNavScript
        self.h.plugin.initBrowserNav()
        self.assertIsNot(before, self.browse.BrowseModeTreeInterceptor._quickNavScript)
        self.h.plugin.terminateBrowserNav()
        self.assertIs(before, self.browse.BrowseModeTreeInterceptor._quickNavScript)


if __name__ == "__main__":
    unittest.main()
