# -*- coding: UTF-8 -*-
"""Translation coverage: no source string may be missing from a locale."""

import unittest

import support


class TestTheHeaderIsTheFirstEntry(unittest.TestCase):
    """A .po file starts with its header, and carries no empty msgid.

    Three catalogues had the header moved onto a ``#: .../clipboard.py``
    reference with an empty entry left above it, so the metadata sat on a
    normal entry instead of the header.  The empty entry came from the
    extractor treating the ``_("")`` probe in clipboard.py as a message.
    """

    def po_files(self):
        import glob

        return sorted(glob.glob(str(support.ROOT / "locale" / "*" / "LC_MESSAGES" / "nvda.po")))

    def test_every_catalogue_starts_with_its_header(self):
        import polib

        files = self.po_files()
        self.assertTrue(files, "no catalogue was found")
        for path in files:
            with open(path, encoding="utf-8") as handle:
                first = handle.readline().strip()
            self.assertIn(first, ("#", 'msgid ""'), path)
            with open(path, encoding="utf-8") as handle:
                head = handle.read(400)
            self.assertNotIn(
                "#: globalPlugins/audiothemes/clipboard.py",
                head,
                "%s: the header is attached to a source reference" % path,
            )
            po = polib.pofile(path)
            self.assertTrue(po.metadata.get("Content-Type"), path)
            self.assertFalse(
                [entry for entry in po if entry.msgid == ""],
                "%s: an entry with an empty msgid cannot be told from the header" % path,
            )


class TestTranslations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = support.source_strings()
        cls.locales = support.locale_dirs()

    def test_there_is_at_least_one_locale(self):
        self.assertTrue(self.locales, "no locale directory was found")

    def test_every_source_string_exists_in_every_po(self):
        self.assertTrue(self.strings, "no translatable strings were found")
        missing = []
        for locale in self.locales:
            entries = support.parse_po(locale / "LC_MESSAGES" / "nvda.po")
            known = {entry["msgid"] for entry in entries if entry["msgid"]}
            for text in sorted(self.strings - known):
                missing.append("%s: %r" % (locale.name, text[:80]))
        self.assertEqual(
            missing,
            [],
            "source strings missing from a .po file (add them, translated or not):\n"
            + "\n".join(missing),
        )

    def test_arabic_is_fully_translated(self):
        arabic = support.ROOT / "locale" / "ar" / "LC_MESSAGES" / "nvda.po"
        if not arabic.is_file():
            self.skipTest("Arabic locale is not present")
        empty = [
            entry["msgid"]
            for entry in support.parse_po(arabic)
            if entry["msgid"] and not entry["msgstr"].strip()
        ]
        self.assertEqual(
            empty, [], "untranslated Arabic strings:\n" + "\n".join(empty[:10])
        )

    def test_compiled_mo_matches_the_po_file(self):
        for locale in self.locales:
            po = locale / "LC_MESSAGES" / "nvda.po"
            mo = locale / "LC_MESSAGES" / "nvda.mo"
            with self.subTest(locale=locale.name):
                self.assertTrue(mo.is_file(), "%s has no nvda.mo" % locale.name)
                translated = {
                    entry["msgid"]: entry["msgstr"]
                    for entry in support.parse_po(po)
                    if entry["msgid"] and entry["msgstr"].strip()
                }
                compiled = support.read_mo(mo)
                for msgid, msgstr in translated.items():
                    self.assertEqual(
                        compiled.get(msgid),
                        msgstr,
                        "%s: nvda.mo is out of date for %r" % (locale.name, msgid[:60]),
                    )

    def test_mo_never_contains_an_empty_translation(self):
        for locale in self.locales:
            compiled = support.read_mo(locale / "LC_MESSAGES" / "nvda.mo")
            empty = [key for key, value in compiled.items() if key and not value.strip()]
            with self.subTest(locale=locale.name):
                self.assertEqual(
                    empty,
                    [],
                    "%s: an empty msgstr makes gettext return an empty string\n%s"
                    % (locale.name, empty[:5]),
                )

    def test_mo_header_declares_utf8(self):
        for locale in self.locales:
            compiled = support.read_mo(locale / "LC_MESSAGES" / "nvda.mo")
            header = compiled.get("", "")
            with self.subTest(locale=locale.name):
                self.assertIn("charset=utf-8", header.lower())


if __name__ == "__main__":
    unittest.main()
