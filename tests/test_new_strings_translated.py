# -*- coding: UTF-8 -*-
"""Every string this work added is really translated, in every shipped locale.

The catalogue carries a long-standing backlog of English text in some locales;
this test is not about that.  It guards the strings the defect fixes added, so a
new option or dialog never reaches a user in English (or empty) in a locale that
ships a translation.

A translation must also keep every placeholder the source string has: a lost
{name} would show the user a sentence with a hole in it.
"""

import re
import unittest

import support

NEW_STRINGS = (
    # phase 2 - the audio beacon shortcut
    "Audio beacon shortcut",
    "Audio beacon shortcut:",
    "NVDA+Alt+B (keeps NVDA+Shift+B for the battery report)",
    "NVDA+Shift+B (replaces NVDA's battery report)",
    "No shortcut (use the command layer, NVDA+Shift+A then a)",
    # phase 4 - the theme folder watch
    "Reload a theme sound when its file changes on disk",
    # phase 5 - role sounds inside documents
    "Play a sound for every role inside documents and web pages",
    # phase 6 - conversion is an explicit option
    "Convert theme sounds that need FFmpeg into WAV or FLAC files on disk",
    # phase 7 - the quality level
    "Audio quality:",
    "Audio quality",
    "Light",
    "Medium",
    "Full",
    # phase 7 - replacing an installed item
    "{name} is already installed. Replacing it removes the installed copy. Continue?",
    "Replace installed item?",
    # themes/files audit - a theme folder that could not be deleted
    "Audio theme {name}: the folder could not be deleted. "
    "Its files may be in use, or you may not have permission to delete them.",
    # themes/files round two - the background prefetch option
    "Prepare theme sounds in the background after a theme is loaded",
    # playback round two - a theme sound the decoder refused, spoken once
    "Audio theme {name}: {count} sound files could not be decoded and are "
    "skipped ({files}).",
    # themes/files round two - a theme name left in active_theme by 10.2
    "Audio theme {name} is still active; its stored name was corrected.",
    "Audio theme {name} is not installed any more. The Default theme is now active.",
    # the basic page - the first tab, eight controls grouped by what is heard
    "Basic",
    "Eight controls, one line each on what you will hear. "
    "Everything else is in the tabs that follow.",
    "The sound as a whole",
    "What you hear while you move",
    "What you hear while you read and write",
    "Unchecked, the add-on goes silent and NVDA speaks with its own voice alone.",
    "The set of sounds that gives every element its own voice.",
    "How loud the add-on's sounds are, apart from the speech; "
    "it does nothing while the sounds follow the speech volume.",
    "A different sound for each element: button, link, check box, heading.",
    "A short tone with every line you move through with the arrow keys.",
    "A tone when the mouse rests on an element, instead of reading its name.",
    "Theme sounds keep playing while NVDA reads a page straight through.",
    "A soft click with every letter, and a different tone for Space and Enter.",
    "Run the voice guide",
    "The voice guide will ask three questions and set these eight controls for you. "
    "It is not available in this version yet.",
)

PLACEHOLDER = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}|%[sd]")


class TestNewStringsAreTranslated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.locales = [path for path in support.locale_dirs() if path.name != "en"]

    def test_there_is_something_to_check(self):
        self.assertTrue(NEW_STRINGS)
        self.assertTrue(self.locales)

    def test_every_new_string_is_in_every_locale(self):
        missing = []
        for locale in self.locales:
            known = {
                entry["msgid"]
                for entry in support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
                if entry["msgid"]
            }
            for text in NEW_STRINGS:
                if text not in known:
                    missing.append("%s: %r" % (locale.name, text[:60]))
        self.assertEqual([], missing, "\n".join(missing))

    def test_no_new_string_is_left_empty_or_english(self):
        problems = []
        for locale in self.locales:
            entries = {
                entry["msgid"]: entry["msgstr"]
                for entry in support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
                if entry["msgid"]
            }
            for text in NEW_STRINGS:
                translated = entries.get(text, "").strip()
                if not translated:
                    problems.append("%s: empty for %r" % (locale.name, text[:60]))
                elif translated == text.strip():
                    problems.append("%s: still English for %r" % (locale.name, text[:60]))
        self.assertEqual([], problems, "\n".join(problems))

    def test_every_placeholder_survives_translation(self):
        problems = []
        for locale in self.locales:
            entries = {
                entry["msgid"]: entry["msgstr"]
                for entry in support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
                if entry["msgid"]
            }
            for text in NEW_STRINGS:
                wanted = set(PLACEHOLDER.findall(text))
                if not wanted:
                    continue
                got = set(PLACEHOLDER.findall(entries.get(text, "")))
                if not wanted.issubset(got):
                    problems.append(
                        "%s: %r lost %s" % (locale.name, text[:50], sorted(wanted - got))
                    )
        self.assertEqual([], problems, "\n".join(problems))

    def test_the_compiled_catalogue_has_the_same_text(self):
        problems = []
        for locale in self.locales:
            compiled = support.read_mo(locale / "LC_MESSAGES" / "nvda.mo")
            entries = {
                entry["msgid"]: entry["msgstr"]
                for entry in support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
                if entry["msgid"]
            }
            for text in NEW_STRINGS:
                if compiled.get(text) != entries[text]:
                    problems.append("%s: .mo out of date for %r" % (locale.name, text[:50]))
        self.assertEqual([], problems, "\n".join(problems))

    def test_the_template_lists_every_source_string(self):
        # The .pot is the reference for future translators: it must not lag
        # behind the code.
        templates = sorted((support.ROOT / "locale" / "en").glob("*.pot"))
        self.assertEqual(1, len(templates), templates)
        known = {entry["msgid"] for entry in support.parse_po(templates[0]) if entry["msgid"]}
        missing = sorted(support.source_strings() - known)
        self.assertEqual([], missing, "\n".join(missing[:10]))


if __name__ == "__main__":
    unittest.main()
