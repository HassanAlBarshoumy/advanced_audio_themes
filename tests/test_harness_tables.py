# -*- coding: UTF-8 -*-
"""The harness's tables are NVDA's and wx's, not invented.

Two kinds of invented value used to make a broken test pass: a role or a state
the harness made up on demand, and a wx constant it made up as an integer. Both
tables are real now, and these tests hold them there.
"""

import ast
import os
import re
import unittest

import nvda_runtime as rt
import nvda_wx_constants
import support


def addon_wx_constants():
    """Every ``wx.NAME`` the add-on reads, comments left out."""
    names = {}
    for path in support.python_files():
        if "globalPlugins" not in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "wx"
                and node.attr.isupper()
            ):
                names.setdefault(node.attr, set()).add(str(path.relative_to(support.ROOT)))
    return names


class WxConstantCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.wx = cls.h.runtime.modules["wx"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_every_constant_the_add_on_reads_is_one_wx_has(self):
        unknown = {
            name: sorted(files)
            for name, files in addon_wx_constants().items()
            if name not in nvda_wx_constants.CONSTANTS
        }
        self.assertEqual(
            {},
            unknown,
            "wx names the add-on reads that wx does not define:\n"
            + "\n".join("%s (%s)" % (name, ", ".join(files)) for name, files in unknown.items()),
        )

    def test_a_constant_wx_does_not_have_raises(self):
        with self.assertRaises(AttributeError):
            _ = self.wx.LC_REPORTT

    def test_the_values_come_from_the_headers(self):
        # 0x0080 in wxWidgets' defs.h: a value the harness used to make up.
        self.assertEqual(0x0080, self.wx.NO_DEFAULT)
        # A radio-box layout flag is a number the code can or into a style.
        self.assertIsInstance(self.wx.RA_SPECIFY_COLS, int)
        self.assertNotEqual(0, self.wx.RA_SPECIFY_COLS)


class RoleValueCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = rt.harness(build_plugin=False)
        cls.h.__enter__()
        cls.handler_module = __import__(
            "importlib"
        ).import_module("globalPlugins.audiothemes.handler")
        cls.control = cls.h.runtime.modules["controlTypes"][0]

    @classmethod
    def tearDownClass(cls):
        cls.h.__exit__(None, None, None)

    def test_the_add_on_indexes_its_sounds_by_nvdas_role_values(self):
        for name in ("button", "heading", "link", "listitem", "editabletext"):
            member = getattr(self.control.Role, name.upper())
            self.assertEqual(name, self.handler_module.role_int_to_name[member.value])
            self.assertEqual(member.value, self.handler_module.role_name_to_int[name])

    def test_no_test_writes_a_role_number_by_hand(self):
        # A number in a test is a role the harness invented, and it goes stale
        # the moment the table is real. This looks for the shape that was
        # there: role_int_to_name[10] = ...
        offenders = []
        for name in os.listdir(support.ROOT / "tests"):
            if not (name.startswith("test_") and name.endswith(".py")):
                continue
            if name == os.path.basename(__file__):
                continue
            text = (support.ROOT / "tests" / name).read_text(encoding="utf-8")
            for match in re.finditer(r"role_(?:int_to_name|name_to_int)\[\s*(\d+)\s*\]", text):
                offenders.append("%s: %s" % (name, match.group(0)))
        self.assertEqual([], offenders, "role numbers written by hand:\n" + "\n".join(offenders))


if __name__ == "__main__":
    unittest.main()
