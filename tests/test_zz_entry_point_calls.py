# -*- coding: UTF-8 -*-
"""Every entry point the registry claims was really called by the suite.

This module sorts last, so it runs after the tests that call the entry points.
Its import installs the recorder, which happens during discovery, before any
test runs. A claim whose test was deleted never gets a call, and this fails.
"""

import unittest

import entry_point_registry
import entry_point_trace

entry_point_trace.install()


class TestEveryClaimedEntryPointWasCalled(unittest.TestCase):
    def test_every_entry_point_ran_at_least_once(self):
        missing = sorted(set(entry_point_registry.ENTRY_POINTS) - entry_point_trace.CALLED)
        self.assertEqual(
            [],
            missing,
            "entry points the suite claims but never called:\n" + "\n".join(missing),
        )


if __name__ == "__main__":
    unittest.main()
