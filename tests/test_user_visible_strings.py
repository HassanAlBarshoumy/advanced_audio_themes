# -*- coding: UTF-8 -*-
"""A string a user reads or hears must pass through ``_()``.

The catalogue builder reads ``_("literal")`` and nothing else, so a message
written straight into ``ui.message`` or into a button label never reaches a
translator. That is how "Copied to clipboard" was spoken in English on every
copy in an Arabic NVDA, and how a "Cancel" button sat in an otherwise Arabic
dialog.
"""

import ast
import unittest
from pathlib import Path

import support

ROOT = Path(support.ROOT) / "globalPlugins" / "audiothemes"

#: Calls whose first string argument a user ends up reading or hearing.
SINKS = frozenset(
    {
        "message",
        "messageBox",
        "browseableMessage",
        "SetLabel",
        "SetName",
        "SetToolTip",
        "SetTitle",
        "SetItemLabel",
        "SetString",
        "announce",
    }
)

#: Constructors whose label/title is on screen.
WIDGETS = frozenset(
    {
        "Button", "CheckBox", "StaticText", "RadioButton", "RadioBox", "Choice",
        "ComboBox", "MenuItem", "Dialog", "Frame",
    }
)

#: Not user text: action ids, field placeholders, test scaffolding.
ALLOWED = frozenset(
    {
        "copy", "cut", "paste", "selectall", "undo", "redo", "pasteplain", "redo2",
        "A-Z", "a-z", "Mr Ms Mrs Dr St e.g", "{}", "Fake popup frame",
    }
)

#: Calls that take a format string, not a sentence.
NOT_TEXT = frozenset({"format", "join", "replace", "split", "strip", "append", "get"})


def underscore(node):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_"
    )


def text_of(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def offenders_in(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        if name in NOT_TEXT:
            continue
        if name in SINKS:
            for argument in node.args[:1]:
                text = text_of(argument)
                if text and text.strip() and text.strip() not in ALLOWED:
                    found.append((node.lineno, name, text))
        if name in WIDGETS:
            for keyword in node.keywords:
                if keyword.arg not in ("label", "title", "name"):
                    continue
                text = text_of(keyword.value)
                if text and text.strip() and text.strip() not in ALLOWED:
                    found.append((node.lineno, "%s(%s=)" % (name, keyword.arg), text))
    return found


class TestEveryUserVisibleStringIsTranslatable(unittest.TestCase):
    def test_no_message_or_label_is_written_without_the_translation_call(self):
        problems = []
        for path in sorted(ROOT.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            for line, sink, text in offenders_in(path):
                problems.append(
                    "%s:%d %s %r"
                    % (path.relative_to(support.ROOT).as_posix(), line, sink, text[:60])
                )
        self.assertEqual([], problems, "untranslated user text:\n" + "\n".join(problems))

    def test_the_check_would_catch_a_new_one(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                'ui.message("Something the user reads")\n'
                'wx.Button(self, label="Press me")\n',
                encoding="utf-8",
            )
            self.assertEqual(2, len(offenders_in(path)))

    def test_the_clipboard_messages_are_in_the_catalogue(self):
        # The eight spoken clipboard messages were English literals in a dict.
        strings = [
            "Copied to clipboard",
            "Cut to clipboard",
            "Pasted from clipboard",
            "All selected",
            "Undone",
            "Redone",
            "Pasted as plain text",
        ]
        for locale in ("ar", "de", "es", "it", "ru", "uk", "zh_CN"):
            translations = support.read_mo(
                Path(support.ROOT) / "locale" / locale / "LC_MESSAGES" / "nvda.mo"
            )
            for text in strings:
                self.assertIn(text, translations, "%s: %s" % (locale, text))
                self.assertTrue(translations[text].strip(), "%s: %s" % (locale, text))


if __name__ == "__main__":
    unittest.main()
