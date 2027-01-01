# -*- coding: UTF-8 -*-
"""Every module that shows a string installs the add-on's own catalogue.

``addonHandler.initTranslation()`` puts the translation function in ``builtins``,
and every add-on that calls it afterwards replaces that one name for the whole
process.  A module that only reads ``_`` therefore gets whichever add-on called
it last: with another add-on installed beside this one, its strings come out in
English while the rest of the dialog is translated.  That is exactly what
happened to the whole Basic page.

Two checks, both of them about the running add-on rather than the source alone:

* every shipped module that calls ``_()`` installs the catalogue itself;
* every string the Basic page sends is translated in all seven catalogues, read
  with ``gettext`` from the shipped ``.mo`` files.
"""

import ast
import gettext
import unittest
from pathlib import Path

import support

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ("ar", "de", "es", "it", "ru", "uk", "zh_CN")
PACKAGE = "globalPlugins"
BASIC_PAGE = "globalPlugins/audiothemes/basicPage.py"

#: The strings the panel itself adds around the page's own groups.
PANEL_STRINGS = (
    "Basic",
    "Run the voice guide",
    "Eight controls, one line each on what you will hear. "
    "Everything else is in the tabs that follow.",
    "The voice guide will ask three questions and set these eight "
    "controls for you. It is not available in this version yet.",
)


def shipped_modules():
    for path in sorted(ROOT.glob(PACKAGE + "/**/*.py")):
        if "__pycache__" in path.parts:
            continue
        yield path


def underscore_calls(tree):
    return [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name) and node.func.id == "_"
    ]


def page_strings() -> list[str]:
    tree = ast.parse(support.read_text(BASIC_PAGE))
    found = []
    for node in underscore_calls(tree):
        if not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            found.append(first.value)
    return sorted(set(found))


class TestEveryModuleInstallsTheCatalogue(unittest.TestCase):
    def test_no_module_reads_the_translation_function_it_did_not_install(self):
        offenders = []
        for path in shipped_modules():
            text = path.read_text(encoding="utf-8")
            if not text.strip():
                continue
            calls = underscore_calls(ast.parse(text))
            if calls and "addonHandler.initTranslation()" not in text:
                offenders.append("%s (%d calls)" % (path.relative_to(ROOT), len(calls)))
        self.assertEqual(
            [], offenders,
            "these modules read _() without installing the add-on's catalogue: %r" % offenders,
        )

    def test_the_check_would_catch_a_module_that_forgot(self):
        # A guard that cannot fail is not a guard: prove the scan sees a module
        # that calls _() and does not install the catalogue.
        sample = "def f():\n\treturn _('hello')\n"
        calls = underscore_calls(ast.parse(sample))
        self.assertTrue(calls)
        self.assertNotIn("addonHandler.initTranslation()", sample)


class TestTheBasicPageIsTranslated(unittest.TestCase):
    def test_the_page_asks_for_its_strings(self):
        self.assertGreaterEqual(len(page_strings()), 19, page_strings()[:3])

    def test_every_string_of_the_page_is_translated_in_every_language(self):
        strings = page_strings() + list(PANEL_STRINGS)
        for locale in LOCALES:
            mo = ROOT / "locale" / locale / "LC_MESSAGES" / "nvda.mo"
            with mo.open("rb") as handle:
                catalogue = gettext.GNUTranslations(handle)
            untranslated = [text for text in strings if catalogue.gettext(text) == text]
            self.assertEqual(
                [], untranslated,
                "%s would show these in English: %r" % (locale, untranslated[:3]),
            )


if __name__ == "__main__":
    unittest.main()
