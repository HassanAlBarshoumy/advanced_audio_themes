# -*- coding: UTF-8 -*-
"""No shipped locale is left with English or empty text in its catalogue.

The catalogue carried a long-standing backlog: hundreds of entries were either
empty or a copy of the English source in de, es, it, ru and zh_CN.  A screen
reader user who switches NVDA to their own language should not hear the rest of
the interface in English, so the whole catalogue is now translated and this test
keeps it that way.

Two things are deliberately exempt and named explicitly below:

* format-only strings and product names that are not translated anywhere
  ("%d°", "BrowserNav", "QuickJump2", ...), and
* words that are already the correct word in that language ("Name" in German,
  "Volume" in Italian, "No" in Spanish).

A translation must also keep every placeholder the source string has: a lost
{name} or %s would either show a sentence with a hole in it or raise while the
string is formatted.
"""

import re
import unittest

import support

#: Never translated: accelerator labels, format-only text and product names.
NAMES_AND_FORMATS = frozenset(
    {
        "&URL",
        "URL",
        "OK",
        "%d\u00b0",
        "%d%%",
        "{summary}\n\n{detail}",
        "{topic}: {value} ({setting})",
        "Audio Themes NG",
        "Audio Themes Studio",
        "BrowserNav",
        "{topic}: {value}",
        "QuickClick",
        "QuickClick2",
        "QuickClick3",
        "QuickJump",
        "QuickJump2",
        "QuickJump3",
        "SkipClutter",
    }
)

#: Per locale, words that are already right in that language.
SPELLED_THE_SAME = {
    "de": frozenset(
        {
            "&Text",
            "&Website",
            "&Websites",
            "Audio Sonar",
            "Format",
            "Name",
            "Status",
            "Theme Studio",
            "Theme Studio - ",
            "Themes Store",
            "Version",
            "%d Hz",
            "%d dB",
            "Emoji",
        }
    ),
    "es": frozenset(
        {
            "Error",
            "General",
            "Roles",
            "Script",
            "No",
            "%d Hz",
            "%d dB",
            "Emoji",
            "{size} kilobytes",
            "{size} megabytes",
        }
    ),
    "it": frozenset(
        {
            "Script",
            "No",
            "Volume",
            "Volume {vol}",
            "Volume (0-100)",
            "Volume:",
            "%d Hz",
            "%d dB",
            "Emoji",
        }
    ),
}

PLACEHOLDER = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}|%[sd]")


def allowed(locale_name):
    every = NAMES_AND_FORMATS | SPELLED_THE_SAME.get(locale_name, frozenset())
    return {text.strip() for text in every}


def catalogues():
    for locale in support.locale_dirs():
        if locale.name == "en":
            continue
        path = locale / "LC_MESSAGES" / "nvda.po"
        entries = [entry for entry in support.parse_po(path) if entry["msgid"]]
        yield locale.name, locale, entries


class TestWholeCatalogueIsTranslated(unittest.TestCase):
    def test_there_are_locales_to_check(self):
        self.assertTrue(list(catalogues()))

    def test_no_entry_is_empty_or_english(self):
        problems = []
        for name, _locale, entries in catalogues():
            skip = allowed(name)
            for entry in entries:
                source = entry["msgid"]
                if source.strip() in skip:
                    continue
                for raw in support.po_forms(entry):
                    translated = raw.strip()
                    if not translated:
                        problems.append("%s: empty for %r" % (name, source[:70]))
                    elif translated == source.strip():
                        problems.append("%s: still English %r" % (name, source[:70]))
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_the_allowlist_has_no_stale_entries(self):
        # An allowlisted string that no catalogue contains any more would hide
        # a future translation gap.
        known = set()
        for _name, _locale, entries in catalogues():
            known.update(entry["msgid"].strip() for entry in entries)
        stale = sorted(text for text in NAMES_AND_FORMATS if text.strip() not in known)
        self.assertEqual([], stale)
        for name, texts in SPELLED_THE_SAME.items():
            self.assertTrue(set(SPELLED_THE_SAME) <= {"de", "es", "it"}, name)
            for text in texts:
                self.assertIn(text.strip(), known, name)

    def test_every_placeholder_survives_in_every_entry(self):
        problems = []
        for name, _locale, entries in catalogues():
            for entry in entries:
                for translated in support.po_forms(entry):
                    if not translated.strip():
                        continue
                    wanted = sorted(set(PLACEHOLDER.findall(entry["msgid"])))
                    got = sorted(set(PLACEHOLDER.findall(translated)))
                    if wanted != got:
                        problems.append(
                            "%s: %r has %s, translation has %s"
                            % (name, entry["msgid"][:60], wanted, got)
                        )
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_every_translation_keeps_the_surrounding_spaces(self):
        """A lost edge space glues two words together at run time.

        "BrowserNav navigates by " is concatenated with the mode name, and the
        Arabic translation dropped its trailing space, so an Arabic user heard
        "بواسطةالإزاحة".  The space is part of the source string, so it is part
        of the translation too; no other check looks at it, because a stripped
        msgstr still matches every placeholder and is never empty.
        """
        live = support.source_strings()
        problems = []
        for name, _locale, entries in catalogues():
            for entry in entries:
                source = entry["msgid"]
                if source not in live:
                    # A string the code no longer asks for is never shown, so a
                    # lost space there cannot reach anyone.
                    continue
                for translated in support.po_forms(entry):
                    if not translated.strip():
                        continue
                    if source.startswith(" ") and not translated.startswith(" "):
                        problems.append("%s: leading space lost for %r" % (name, source[:50]))
                    if source.endswith(" ") and not translated.endswith(" "):
                        problems.append("%s: trailing space lost for %r" % (name, source[:50]))
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_every_compiled_catalogue_matches_its_po(self):
        problems = []
        for name, locale, entries in catalogues():
            compiled = support.read_mo(locale / "LC_MESSAGES" / "nvda.mo")
            for entry in entries:
                if compiled.get(entry["msgid"]) != entry["msgstr"]:
                    problems.append("%s: .mo out of date for %r" % (name, entry["msgid"][:60]))
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_every_entry_in_the_file_is_actually_checked(self):
        # The parser used to read only msgid/msgstr, so a contextual or plural
        # entry could sit in the catalogue unexamined.  Every msgid line in the
        # file (including the header entry, and the empty first line of a
        # multi-line string) must become exactly one parsed entry, and every
        # form of that entry is what the other tests look at.
        problems = []
        for name, locale, _entries in catalogues():
            path = locale / "LC_MESSAGES" / "nvda.po"
            raw = path.read_text(encoding="utf-8")
            declared = sum(1 for line in raw.splitlines() if line.startswith("msgid "))
            parsed = support.parse_po(path)
            if declared != len(parsed):
                problems.append(
                    "%s: %d msgid lines, %d entries parsed" % (name, declared, len(parsed))
                )
            for entry in parsed:
                if not support.po_forms(entry):
                    problems.append("%s: no form read for %r" % (name, entry["msgid"][:50]))
        self.assertEqual([], problems, "\n".join(problems[:40]))


if __name__ == "__main__":
    unittest.main()
