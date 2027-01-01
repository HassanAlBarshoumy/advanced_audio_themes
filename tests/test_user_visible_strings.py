# -*- coding: UTF-8 -*-
"""A string a user reads or hears must pass through ``_()``.

The catalogue builder reads ``_("literal")`` and nothing else, so a message
written straight into ``ui.message`` or into a button label never reaches a
translator. That is how "Copied to clipboard" was spoken in English on every
copy in an Arabic NVDA, and how a "Cancel" button sat in an otherwise Arabic
dialog.

The first version of this check looked at ten display functions and at the
``label``, ``title`` and ``name`` keywords of ten widget classes. Five ways of
saying the same thing walked straight past it, and every one of them shipped
English text inside an Arabic NVDA:

* a label passed to a widget by position (``wx.TextEntryDialog(self, "Please
  enter a new name:", "Enter New Name")``),
* ``wx.FileDialog(message="...")``, which takes a message the user reads,
* a ``choices=[...]`` list of literals,
* ``@script(description="...")``, which NVDA shows in the Input Gestures dialog,
* and ``_("...") if "_" in globals() else "..."``, a guard that is always false
  at run time because ``initTranslation`` installs ``_`` in ``builtins``, not in
  the module's globals.

Two more checks were added for the same reason: an f-string inside ``_()`` is
invisible to the catalogue builder (it reads constants only), so it is never
translated in any language, and ``installTasks.py`` is a shipped module whose
strings reach the user during installation, so it is scanned like the rest.
"""

import ast
import re
import tempfile
import unittest
from pathlib import Path

import support

ROOT = Path(support.ROOT) / "globalPlugins" / "audiothemes"

#: Every file a user-facing string can live in. ``installTasks.py`` runs during
#: installation and shows its own messages; ``buildVars.py`` feeds the add-on
#: manager and is read by xgettext, so a literal there is just as untranslated.
SOURCES = ("globalPlugins/audiothemes", "installTasks.py", "buildVars.py")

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

#: Widgets whose third positional argument is the label the user reads.
WIDGET_POSITIONAL_LABEL = frozenset(
    {"Button", "CheckBox", "StaticText", "RadioButton", "MenuItem", "Dialog", "Frame"}
)

#: Dialogs that take a message and a caption, positionally or by keyword.
MESSAGE_DIALOGS = frozenset(
    {"MessageBox", "MessageDialog", "TextEntryDialog", "FileDialog", "SingleChoiceDialog", "HtmlDialog"}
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


def _usable(text):
    """Whether this literal is text a user reads, not a number or a placeholder."""
    if not text or not text.strip() or text.strip() in ALLOWED:
        return False
    # "20%", "%d°" and "|" carry no words: they read the same in every language.
    return bool(re.search(r"[A-Za-z\u0600-\u06FF]", text))


def _call_name(node):
    return getattr(node.func, "attr", None) or getattr(node.func, "id", None)


def offenders_in(path):
    """Every literal a user reads that is not wrapped in ``_()``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node)
        if name in NOT_TEXT:
            continue
        if name in SINKS:
            for argument in node.args[:1]:
                text = text_of(argument)
                if _usable(text):
                    found.append((node.lineno, name, text))
        if name in WIDGETS:
            for keyword in node.keywords:
                if keyword.arg not in ("label", "title", "name"):
                    continue
                text = text_of(keyword.value)
                if _usable(text):
                    found.append((node.lineno, "%s(%s=)" % (name, keyword.arg), text))
        if name in WIDGET_POSITIONAL_LABEL:
            # wx.CheckBox(parent, id, label): the label is the third argument,
            # and a literal there is read exactly like a ``label=`` keyword.
            if len(node.args) >= 3:
                text = text_of(node.args[2])
                if _usable(text):
                    found.append((node.lineno, "%s(positional)" % name, text))
        if name in MESSAGE_DIALOGS:
            for argument in node.args:
                text = text_of(argument)
                if _usable(text):
                    found.append((node.lineno, "%s(positional)" % name, text))
            for keyword in node.keywords:
                if keyword.arg not in ("message", "caption", "title", "label"):
                    continue
                text = text_of(keyword.value)
                if _usable(text):
                    found.append((node.lineno, "%s(%s=)" % (name, keyword.arg), text))
        for keyword in node.keywords:
            if keyword.arg != "choices":
                continue
            if not isinstance(keyword.value, (ast.List, ast.Tuple)):
                continue
            for element in keyword.value.elts:
                text = text_of(element)
                if _usable(text):
                    found.append((node.lineno, "%s(choices=)" % name, text))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                if _call_name(decorator) != "script":
                    continue
                for keyword in decorator.keywords:
                    if keyword.arg != "description":
                        continue
                    text = text_of(keyword.value)
                    if _usable(text):
                        found.append(
                            (decorator.lineno, "script(description=)", text)
                        )
    return found


def ternary_guards_in(path):
    """``_("...") if "_" in globals() else "..."``: always the English branch.

    ``addonHandler.initTranslation()`` installs the catalogue function in
    ``builtins`` (``gettext.NullTranslations.install()``), so the name is never
    in a module's ``globals()`` and the guard always takes the fallback.  The
    translated text exists in every catalogue and is never reached.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        left = node.left
        if not (isinstance(left, ast.Constant) and left.value == "_"):
            continue
        for comparator in node.comparators:
            if (
                isinstance(comparator, ast.Call)
                and isinstance(comparator.func, ast.Name)
                and comparator.func.id == "globals"
            ):
                found.append((node.lineno, "_ in globals()"))
    return found


def fstrings_inside_translation(path):
    """``_(f"...")``: the catalogue builder reads constants only, so this is dead.

    The string never reaches the template, so it is English in all eight
    languages, and no translation test can see it because it is not an entry.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if not underscore(node) or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.JoinedStr):
            found.append((node.lineno, "f-string"))
        elif isinstance(first, ast.BinOp) and isinstance(first.op, ast.Add):
            found.append((node.lineno, "concatenation"))
    return found


def shipped_files():
    for entry in SOURCES:
        path = Path(support.ROOT) / entry
        if path.is_file():
            yield path
            continue
        for child in sorted(path.rglob("*.py")):
            if "__pycache__" in child.parts:
                continue
            yield child


class TestEveryUserVisibleStringIsTranslatable(unittest.TestCase):
    def test_no_message_or_label_is_written_without_the_translation_call(self):
        problems = []
        for path in shipped_files():
            for line, sink, text in offenders_in(path):
                problems.append(
                    "%s:%d %s %r"
                    % (path.relative_to(support.ROOT).as_posix(), line, sink, text[:60])
                )
        self.assertEqual([], problems, "untranslated user text:\n" + "\n".join(problems))

    def test_the_check_would_catch_a_new_one(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                'ui.message("Something the user reads")\n'
                'wx.Button(self, label="Press me")\n',
                encoding="utf-8",
            )
            self.assertEqual(2, len(offenders_in(path)))

    def test_a_positional_widget_label_is_caught(self):
        # The shipped defect: a rename dialog whose message and title were
        # literals passed by position, in an otherwise translated dialog.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                "wx.TextEntryDialog(\n"
                '    self,\n'
                '    "Please enter a new name:",\n'
                '    "Enter New Name",\n'
                "    name,\n"
                ")\n"
                'wx.CheckBox(page, -1, "Enable typing sounds")\n',
                encoding="utf-8",
            )
            self.assertEqual(3, len(offenders_in(path)))

    def test_a_file_dialog_message_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                'wx.FileDialog(self, message="Select a directory and enter a filename")\n',
                encoding="utf-8",
            )
            self.assertEqual(1, len(offenders_in(path)))

    def test_a_choices_list_of_literals_is_caught(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                'wx.Choice(page, -1, choices=[_("Light"), "Medium", "Full"])\n',
                encoding="utf-8",
            )
            self.assertEqual(2, len(offenders_in(path)))

    def test_a_script_description_is_caught(self):
        # NVDA lists every script description in its Input Gestures dialog.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                '@script(description="Next navigation mode.")\n'
                "def script_next(self, gesture):\n"
                "    pass\n"
                "@script(description=_('Spoken correctly.'))\n"
                "def script_ok(self, gesture):\n"
                "    pass\n",
                encoding="utf-8",
            )
            self.assertEqual(1, len(offenders_in(path)))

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


class TestNoTranslationGuardOnGlobals(unittest.TestCase):
    """``if "_" in globals()`` is never true, so it only hides translations."""

    def test_no_shipped_file_guards_on_globals(self):
        problems = []
        for path in shipped_files():
            for line, what in ternary_guards_in(path):
                problems.append(
                    "%s:%d %s" % (path.relative_to(support.ROOT).as_posix(), line, what)
                )
        self.assertEqual(
            [],
            problems,
            "a guard that is always false, so the English fallback always wins:\n"
            + "\n".join(problems),
        )

    def test_the_check_would_catch_one(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                'NAMES = [_("Character") if "_" in globals() else "Character"]\n',
                encoding="utf-8",
            )
            self.assertEqual(1, len(ternary_guards_in(path)))

    def test_the_translated_names_are_reached(self):
        # The guard exists only in the shipped files' history; the mode names
        # themselves must be plain ``_()`` calls, and every one of them must be
        # in the Arabic catalogue.
        source = support.read_text("globalPlugins/audiothemes/navLayer.py")
        self.assertNotIn('"_" in globals()', source)
        translations = support.read_mo(
            Path(support.ROOT) / "locale" / "ar" / "LC_MESSAGES" / "nvda.mo"
        )
        for name in ("Character", "Word", "Lines", "Headings", "Searches"):
            self.assertIn(name, translations)
            self.assertNotEqual(name, translations[name])


class TestNoFStringInsideTranslation(unittest.TestCase):
    """An f-string inside ``_()`` never reaches the template."""

    def test_no_fstring_is_passed_to_the_translation_call(self):
        problems = []
        for path in shipped_files():
            for line, what in fstrings_inside_translation(path):
                problems.append(
                    "%s:%d %s" % (path.relative_to(support.ROOT).as_posix(), line, what)
                )
        self.assertEqual(
            [],
            problems,
            "a string the catalogue builder cannot read:\n" + "\n".join(problems),
        )

    def test_the_check_would_catch_one(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.py"
            path.write_text(
                'ui.message(_(f"Downloading... {progress}%"))\n'
                'ui.message(_("Downloading... {progress}%").format(progress=progress))\n',
                encoding="utf-8",
            )
            self.assertEqual(1, len(fstrings_inside_translation(path)))

    def test_the_three_repaired_messages_are_in_every_catalogue(self):
        # Each of these was an f-string inside ``_()`` and so in no catalogue.
        repaired = [
            "Cannot parse attribute: {error}",
            "Error creating audio rule: {error}",
            "Downloading... {progress}%",
        ]
        for locale in ("ar", "de", "es", "it", "ru", "uk", "zh_CN"):
            translations = support.read_mo(
                Path(support.ROOT) / "locale" / locale / "LC_MESSAGES" / "nvda.mo"
            )
            for text in repaired:
                self.assertIn(text, translations, "%s: %s" % (locale, text))
                self.assertIn("{", translations[text], "%s: %s" % (locale, text))


if __name__ == "__main__":
    unittest.main()
