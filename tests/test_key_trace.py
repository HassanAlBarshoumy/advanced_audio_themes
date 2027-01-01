# -*- coding: UTF-8 -*-
"""The optional key trace: off by default, cheap in the hook, gone after five minutes.

The keyboard hook cannot be argued about from here: it returns NVDA's own
verdict by construction, and the harness cannot reproduce a real Windows
keyboard. So the add-on records what actually happened, on the user's machine,
but only when he starts it himself.
"""

import unittest

import nvda_runtime


class TraceCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness()
        self.h.__enter__()
        self.addCleanup(self.h.__exit__, None, None, None)
        from globalPlugins.audiothemes import diagnostics

        self.diagnostics = diagnostics
        self.diagnostics.reset()
        self.diagnostics._winuser[0] = None
        self.addCleanup(self.diagnostics.reset)

    def trace(self):
        return self.diagnostics.key_trace_entries()


class TestItIsOffUntilTheUserStartsIt(TraceCase):
    def test_nothing_is_recorded_by_default(self):
        self.assertFalse(self.diagnostics.key_trace_active())
        self.diagnostics.record_key(9, True, True)
        self.assertEqual([], self.trace())

    def test_the_menu_command_starts_and_stops_it(self):
        self.h.plugin.on_start_key_trace()
        self.assertTrue(self.diagnostics.key_trace_active())
        self.assertIn("Key trace started", self.h.runtime.messages)
        self.h.plugin.on_stop_key_trace()
        self.assertFalse(self.diagnostics.key_trace_active())
        self.assertIn("Key trace stopped", self.h.runtime.messages)

    def test_the_report_says_it_was_not_recorded_when_it_was_not(self):
        state = self.h.plugin._diagnostic_state()
        self.assertEqual("not recorded", state["key trace"])


class TestWhatIsRecorded(TraceCase):
    def setUp(self):
        super().setUp()
        self.diagnostics.start_key_trace()

    def test_a_passed_key_and_a_blocked_key_are_recorded_with_their_verdict(self):
        self.diagnostics.record_key(9, True, True, window=1234)
        self.diagnostics.record_key(9, False, True, window=1234)
        entries = self.trace()
        self.assertEqual(2, len(entries))
        self.assertTrue(entries[0][2])
        self.assertFalse(entries[1][2], "a blocked key must be recorded as blocked")
        self.assertTrue(entries[0][3])

    def test_a_key_with_no_original_is_recorded_as_such(self):
        self.diagnostics.record_key(27, True, False, window=1)
        self.assertFalse(self.trace()[0][3])

    def test_the_ring_wraps_at_the_limit(self):
        for index in range(self.diagnostics.KEY_TRACE_LIMIT + 25):
            self.diagnostics.record_key(index % 256, True, True, window=1)
        entries = self.trace()
        self.assertEqual(self.diagnostics.KEY_TRACE_LIMIT, len(entries))
        self.assertEqual(25 % 256, entries[0][1], "the oldest events were not dropped")

    def test_the_trace_stops_itself_after_its_window(self):
        self.diagnostics._key_trace_until[0] = self.diagnostics.now_ms() - 1
        self.assertFalse(self.diagnostics.key_trace_active())
        self.diagnostics.record_key(9, True, True, window=1)
        self.assertEqual([], self.trace(), "a stopped trace kept recording")


class TestTheHookRecordsWhatItDid(TraceCase):
    def test_a_passed_key_is_recorded_as_passed(self):
        self.diagnostics.start_key_trace()
        self.h.plugin._original_keyDownEvent = lambda *args: True
        self.assertTrue(self.h.plugin._new_keyDownEvent(9, 15, False, False))
        entry = self.trace()[0]
        self.assertEqual(9, entry[1])
        self.assertTrue(entry[2])
        self.assertTrue(entry[3])

    def test_a_blocked_key_is_recorded_as_blocked_and_still_returns_false(self):
        self.diagnostics.start_key_trace()
        self.h.plugin._original_keyDownEvent = lambda *args: False
        self.assertFalse(self.h.plugin._new_keyDownEvent(9, 15, False, False))
        self.assertFalse(self.trace()[0][2])

    def test_nothing_is_recorded_while_the_trace_is_off(self):
        self.h.plugin._original_keyDownEvent = lambda *args: True
        self.h.plugin._new_keyDownEvent(9, 15, False, False)
        self.assertEqual([], self.trace())


class TestTheWindowIsNamedAtRecordTime(TraceCase):
    def setUp(self):
        super().setUp()
        calls = []

        class WinUser:
            def getForegroundWindow(self):
                return 4242

            def getWindowText(self, handle):
                calls.append(handle)
                return "Add-on Installation"

        self.calls = calls
        self.diagnostics._winuser[0] = WinUser()
        self.diagnostics.start_key_trace()

    def test_the_title_is_stored_with_the_key(self):
        self.diagnostics.record_key(9, True, True)
        entry = self.trace()[0]
        self.assertEqual("Add-on Installation", entry[5])

    def test_the_title_is_looked_up_once_per_window(self):
        for _press in range(10):
            self.diagnostics.record_key(9, True, True)
        self.assertEqual(1, len(self.calls), "the title was looked up per key")

    def test_the_report_shows_the_window_name(self):
        self.diagnostics.record_key(9, True, True)
        self.assertIn("Add-on Installation", self.diagnostics.build_report())


class TestTheReportCarriesTheTrace(TraceCase):
    def test_the_section_appears_only_when_something_was_recorded(self):
        self.assertNotIn("Key trace", self.diagnostics.build_report())
        self.diagnostics.start_key_trace()
        self.diagnostics.record_key(9, True, True, window=1)
        report = self.diagnostics.build_report()
        self.assertIn("Key trace (last 200)", report)
        self.assertIn("pass", report)

    def test_a_blocked_key_says_so_in_the_report(self):
        self.diagnostics.start_key_trace()
        self.diagnostics.record_key(9, False, True, window=1)
        report = self.diagnostics.build_report()
        self.assertIn("BLOCK", report)

    def test_the_menu_command_copies_a_report_that_contains_the_trace(self):
        self.h.plugin.on_start_key_trace()
        self.diagnostics.record_key(9, True, True, window=1)
        self.h.plugin.on_diagnostic_report_clicked()
        self.assertIn("Key trace (last 200)", self.h.runtime.copied[0])


if __name__ == "__main__":
    unittest.main()
