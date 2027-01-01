# -*- coding: UTF-8 -*-
"""The Basic page asks for strings the catalogues actually translate.

A string can be in the catalogue and still reach the user in English: the page
has to ask for it with the add-on's own translation function, at the moment the
panel is built.  This page asked through ``builtins._``, which every add-on
replaces when it calls ``initTranslation``, and the whole tab came out in
English while the rest of the dialog was translated.

So the test does what the running add-on does: it loads each shipped ``.mo``
with ``gettext`` and asks it for the exact strings this page sends.  A string
that comes back unchanged is a string the user would hear in English.
"""

import ast
import gettext
import unittest
from pathlib import Path

import support

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ("ar", "de", "es", "it", "ru", "uk", "zh_CN")
BASIC_PAGE = "globalPlugins/audiothemes/basicPage.py"
SETTINGS = "globalPlugins/audiothemes/settings.py"

#: The two strings the panel itself adds around the page's own groups.
PANEL_STRINGS = (
    "Basic",
    "Run the voice guide",
    "Eight controls, one line each on what you will hear. "
    "Everything else is in the tabs that follow.",
    "The voice guide will ask three questions and set these eight "
    "controls for you. It is not available in this version yet.",
)


def page_strings() -> list[str]:
    """Every string this page sends to the translation function."""
    tree = ast.parse(support.read_text(BASIC_PAGE))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Name) and func.id == "_") or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            found.append(first.value)
    return sorted(set(found))


class TestTheBasicPageIsTranslated(unittest.TestCase):
    def test_the_page_asks_for_its_strings(self):
        # A page that stopped calling _() would pass the catalogue tests below
        # while shipping English, so this comes first.
        strings = page_strings()
        self.assertGreaterEqual(len(strings), 19, strings[:3])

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

    def test_the_page_installs_the_add_on_catalogue_itself(self):
        # initTranslation puts the add-on's gettext in builtins, where the next
        # add-on to call it takes the name away.  This module has to install it
        # at the moment it is imported - just before the panel reads the
        # strings - instead of trusting whichever add-on called it last.
        text = support.read_text(BASIC_PAGE)
        self.assertIn("addonHandler.initTranslation()", text)


if __name__ == "__main__":
    unittest.main()
