# -*- coding: UTF-8 -*-
"""Record every stand-in the suite creates and every one whose value it uses.

Run it directly (``python tests/stub_audit.py``) to get a JSON report. It is not
imported by the suite: the recording costs time and the suite does not need it.

The question it answers: which names in the harness still hand back a stand-in,
and which of those a test then reads a value out of. A stand-in whose value is
never read cannot mislead anyone; one that is compared, counted or turned into
a string can pass a test while the real object would have failed it.
"""

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (HERE, ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)

import nvda_runtime  # noqa: E402  (installs the harness fakes)
import nvda_stubs  # noqa: E402

CURRENT = None
CREATED = {}
USED = {}

OPERATIONS = (
    "__bool__",
    "__len__",
    "__eq__",
    "__ne__",
    "__str__",
    "__int__",
    "__float__",
    "__getitem__",
    "__iter__",
    "__contains__",
    "__call__",
    "__add__",
    "__hash__",
)


def note(table, kind, name):
    if CURRENT is None or not name:
        return
    table.setdefault((kind, name), set()).add(CURRENT)


def install():
    original_init = nvda_stubs.Stub.__init__

    def init(self, name="stub", *args, **kwargs):
        note(CREATED, "stub", name)
        original_init(self, name, *args, **kwargs)

    nvda_stubs.Stub.__init__ = init

    for operation in OPERATIONS:
        original = getattr(nvda_stubs.Stub, operation)

        def make(operation, original):
            def method(self, *args, **kwargs):
                note(USED, "stub", getattr(self, "_stub_name", "?"))
                return original(self, *args, **kwargs)

            return method

        setattr(nvda_stubs.Stub, operation, make(operation, original))

    # A role or a state NVDA does not have is invented here too.
    original_member = nvda_runtime.MemberSet.__getattr__

    def member_getattr(self, name):
        if not name.startswith("_"):
            note(CREATED, "controlTypes", "%s.%s" % (self.group, name))
        return original_member(self, name)

    nvda_runtime.MemberSet.__getattr__ = member_getattr

    # And so is a wx style constant nobody defined.
    original_run = unittest.TestCase.run

    def run(self, result=None):
        global CURRENT
        previous = CURRENT
        CURRENT = "%s.%s" % (type(self).__module__, self._testMethodName)
        try:
            return original_run(self, result)
        finally:
            CURRENT = previous

    unittest.TestCase.run = run


def main():
    install()
    suite = unittest.TestLoader().discover(HERE)
    unittest.TextTestRunner(verbosity=0).run(suite)
    report = {
        "used": {"%s|%s" % key: sorted(tests) for key, tests in USED.items()},
        "created_only": {
            "%s|%s" % key: sorted(tests)
            for key, tests in CREATED.items()
            if key not in USED
        },
    }
    with open(os.path.join("/tmp", "stub-audit.json"), "w") as handle:
        json.dump(report, handle, indent=1, sort_keys=True)
    print("used:", len(report["used"]), "created-only:", len(report["created_only"]))


if __name__ == "__main__":
    main()
