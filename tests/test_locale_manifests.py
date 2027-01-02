# -*- coding: UTF-8 -*-
"""The name and description NVDA shows for the add-on are translated too.

``locale/<lang>/manifest.ini`` is what NVDA reads for the add-on's name and
long description in the Add-on Manager and the Add-on Store.  Four of the eight
shipped locales carried the English text word for word, so a German, Italian,
Russian or Chinese user read a whole English paragraph about the add-on in the
middle of their own language, and no test looked at these files at all: the
catalogue tests only ever read ``nvda.po``.
"""

import re
import unittest
from pathlib import Path

import support

LOCALES = ("ar", "de", "en", "es", "it", "ru", "uk", "zh_CN")
SCRIPT = {
    "ar": r"[\u0600-\u06FF]",
    "ru": r"[\u0400-\u04FF]",
    "uk": r"[\u0400-\u04FF]",
    "zh_CN": r"[\u4e00-\u9FFF]",
}


def read_manifest(locale):
    """The ``summary`` and ``description`` of one locale's manifest."""
    path = Path(support.ROOT) / "locale" / locale / "manifest.ini"
    text = path.read_text(encoding="utf-8-sig")
    values = {}
    for key in ("summary", "description"):
        triple = re.search(r'^%s\s*=\s*"""(.*?)"""' % key, text, re.S | re.M)
        single = re.search(r'^%s\s*=\s*"(.*)"' % key, text, re.M)
        match = triple or single
        if match:
            values[key] = match.group(1)
    return values


class TestLocaleManifests(unittest.TestCase):
    def test_every_locale_ships_a_manifest(self):
        missing = [
            locale
            for locale in LOCALES
            if not (Path(support.ROOT) / "locale" / locale / "manifest.ini").is_file()
        ]
        self.assertEqual([], missing)

    def test_every_manifest_has_a_summary_and_a_description(self):
        problems = []
        for locale in LOCALES:
            values = read_manifest(locale)
            for key in ("summary", "description"):
                if not values.get(key, "").strip():
                    problems.append("%s: no %s" % (locale, key))
            if len(values.get("description", "")) < 200:
                problems.append("%s: the description is a stub" % locale)
        self.assertEqual([], problems, "\n".join(problems))

    def test_no_locale_ships_the_english_description(self):
        english = read_manifest("en")
        problems = []
        for locale in LOCALES:
            if locale == "en":
                continue
            values = read_manifest(locale)
            if values.get("summary", "").strip() == english["summary"].strip():
                problems.append("%s: the summary is still English" % locale)
            if values.get("description", "").strip() == english["description"].strip():
                problems.append("%s: the description is still English" % locale)
        self.assertEqual([], problems, "\n".join(problems))

    def test_each_locale_is_written_in_its_own_script(self):
        for locale, pattern in SCRIPT.items():
            text = read_manifest(locale).get("description", "")
            with self.subTest(locale=locale):
                self.assertRegex(text, pattern, "%s: no text in its own script" % locale)

    def test_german_italian_russian_and_chinese_are_translated(self):
        # The four files that shipped the English paragraph verbatim.
        english = read_manifest("en")["description"].strip()
        for locale in ("de", "it", "ru", "zh_CN"):
            with self.subTest(locale=locale):
                text = read_manifest(locale)["description"].strip()
                self.assertNotEqual(english, text)
                self.assertGreater(len(text), 400)


if __name__ == "__main__":
    unittest.main()
