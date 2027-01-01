# -*- coding: UTF-8 -*-
"""A dialog result must be compared with the number that dialog actually returns.

wx has two pairs that look alike and are not interchangeable:

* ``wx.MessageBox`` and ``gui.messageBox`` return ``wx.YES`` (2) or ``wx.NO``
  (8).
* ``ShowModal()`` returns the value the dialog passed to ``EndModal``, which
  NVDA's own Yes/No dialogs pass as ``wx.YES``/``wx.NO`` as well, while the
  *button ids* are ``wx.ID_YES`` (5103) and ``wx.ID_NO`` (5104).

So comparing a message-box result to ``wx.ID_YES`` never matches, and comparing
a ``ShowModal`` result to ``wx.YES`` only works while the dialog ends with
``wx.YES`` rather than its button id. This test reads the source and reports
every comparison whose two sides come from different pairs.
"""

import ast
import unittest
from pathlib import Path

import support

ROOT = Path(support.ROOT)
SOURCES = [ROOT / "installTasks.py"] + sorted(
    (ROOT / "globalPlugins" / "audiothemes").rglob("*.py")
)

#: Result constants, by the pair they belong to.
MESSAGE_BOX_RESULTS = frozenset({"YES", "NO"})
BUTTON_IDS = frozenset({"ID_YES", "ID_NO"})

#: Calls that produce a message-box result.
MESSAGE_BOX_CALLS = frozenset({"messageBox", "MessageBox"})

#: Calls that produce a ShowModal result.
MODAL_CALLS = frozenset({"ShowModal"})


def _attr_name(node):
    return getattr(node, "attr", None)


def _is_wx_constant(node, names):
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "wx"
        and node.attr in names
    )


def _assigned_from(call, names):
    func = call.func
    return (_attr_name(func) in names) or (
        isinstance(func, ast.Name) and func.id in names
    )


def problems_in(path):
    """Comparisons in *path* whose sides come from different pairs."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for scope in ast.walk(tree):
        if not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        message_box_names = set()
        modal_names = set()
        for node in ast.walk(scope):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
                if _assigned_from(node.value, MESSAGE_BOX_CALLS):
                    message_box_names.update(targets)
                elif _assigned_from(node.value, MODAL_CALLS):
                    modal_names.update(targets)
        for node in ast.walk(scope):
            if not isinstance(node, ast.Compare):
                continue
            left, right = node.left, node.comparators[0]
            for name_node, constant_node in ((left, right), (right, left)):
                if not isinstance(name_node, ast.Name):
                    continue
                if name_node.id in message_box_names and _is_wx_constant(
                    constant_node, BUTTON_IDS
                ):
                    found.append(
                        (
                            node.lineno,
                            name_node.id,
                            "message box result compared with a button id",
                        )
                    )
                if name_node.id in modal_names and _is_wx_constant(
                    constant_node, MESSAGE_BOX_RESULTS
                ):
                    found.append(
                        (
                            node.lineno,
                            name_node.id,
                            "ShowModal result compared with a message box constant",
                        )
                    )
    return found


def survey():
    """How many comparisons of each kind the code has, for the report."""
    counts = {"message box == wx.YES/NO": 0, "modal == wx.ID_YES/ID_NO": 0}
    for path in SOURCES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            left, right = node.left, node.comparators[0]
            if _is_wx_constant(right, MESSAGE_BOX_RESULTS) or _is_wx_constant(
                left, MESSAGE_BOX_RESULTS
            ):
                counts["message box == wx.YES/NO"] += 1
            if _is_wx_constant(right, BUTTON_IDS) or _is_wx_constant(left, BUTTON_IDS):
                counts["modal == wx.ID_YES/ID_NO"] += 1
    return counts


class TestNoComparisonMixesTheTwoPairs(unittest.TestCase):
    def test_every_dialog_result_is_compared_with_its_own_kind(self):
        problems = []
        for path in SOURCES:
            if not path.is_file():
                continue
            for line, name, reason in problems_in(path):
                problems.append(
                    "%s:%d %s (%s)"
                    % (path.relative_to(ROOT).as_posix(), line, name, reason)
                )
        self.assertEqual([], problems, "mixed dialog result comparisons:\n" + "\n".join(problems))

    def test_the_check_would_catch_a_planted_mistake(self):
        import tempfile

        source = (
            "import wx\n"
            "def go(gui, dialog):\n"
            "    answer = gui.messageBox('x', 'y', wx.YES_NO)\n"
            "    if answer == wx.ID_YES:\n"
            "        return 1\n"
            "    result = dialog.ShowModal()\n"
            "    if result == wx.YES:\n"
            "        return 2\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "planted.py"
            path.write_text(source, encoding="utf-8")
            self.assertEqual(2, len(problems_in(path)))

    def test_the_survey_finds_the_comparisons_that_exist(self):
        counts = survey()
        # Both kinds exist and are compared with their own constant: the audit
        # is meaningful, not a scan of an empty code base.
        self.assertGreaterEqual(counts["message box == wx.YES/NO"], 5)
        self.assertGreaterEqual(counts["modal == wx.ID_YES/ID_NO"], 1)


if __name__ == "__main__":
    unittest.main()
