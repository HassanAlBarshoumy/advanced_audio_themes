# -*- coding: UTF-8 -*-
"""Every Arabic string the add-on shows is Modern Standard Arabic.

The Arabic catalogue picked up Egyptian colloquial wording over time ("اللي",
"مفيش", "تكمل؟"), which reads wrong to the Arabic NVDA users the add-on is for.
This test keeps the shipped Arabic text in فصحى: it fails on the colloquial
words below, and it also keeps one word for one thing, so "theme" is always
"ثيم" and never switches to "سمة" halfway through a dialog.

The words are matched as whole words, so "المبتسمة" (smiling) is not read as
"سمة" and "بيانات" (data) is not read as a colloquial "بي..." verb.

A few Egyptian-looking words are deliberately *not* listed because they are
correct standard Arabic too: "فيه" (in it), "خالص" (sincere), "قوي" (strong) and
"شال" (shawl).  Adding them would fail on correct text.
"""

import re
import unittest

import support

#: Egyptian colloquial words that must never reach an Arabic user.
#:
#: Deliberately absent, because they are correct standard Arabic too and would
#: fail on good text: "فيه" (in it), "خالص" (sincere), "قوي" (strong),
#: "شال" (shawl), "رجع" (to return), "جيب" (pocket), "فاضل" (remaining),
#: "كفاية" (sufficiency), "محتاج"/"محتاجة" (needing), "تكمل" (you complete),
#: "روح" (soul), "حجم" (size) and "سمة" (attribute).
COLLOQUIAL = (
    # pronouns and demonstratives
    "كده", "كدا", "اللي", "اللى", "دي", "ده", "دول", "دلوقت", "أهو", "اهو",
    # "of / belonging to"
    "بتاع", "بتاعت", "بتوع",
    # verbs and modals in the Egyptian present/future
    "هيمسح", "هيعمل", "هيستبدلها", "هيبقى", "هتكون", "هتعمل", "هيحصل",
    "هتبقى", "بيتم", "بياخد", "بيتعمل", "بيحصل", "واخدة", "اتعمل", "اتنزل",
    "اتنزّل", "مينفعش", "مفيش", "مالوش", "مالهاش",
    # asking and connecting words
    "إيه", "ايه", "ليه", "فين", "إزاي", "ازاي", "عشان", "علشان", "مين",
    "طب", "يعني", "برضو", "برضه", "كمان", "خلاص", "بقى", "لسه", "تاني",
    # place and quantity
    "جوه", "بره", "شوية", "أوي", "على طول",
    # general vocabulary
    "خلي", "عايز", "عاوز", "مش", "حاجة", "حاجات", "دلوقتي", "معلش",
    "شوف", "بص", "هات", "خد",
)

#: "Attributes" is a different word in Arabic; these three keep "سمات".
ATTRIBUTE_STRINGS = frozenset(
    {
        "&Attributes (space separated list):",
        "Added '{item} to matched attributes edit box.'",
        "Available attributes in current paragraph (press space to add to current bookmark):",
        # A bookmark's attribute, not a theme: "السمة" is the right word here.
        "Cannot parse attribute: {error}",
    }
)

WORD = re.compile(
    r"(?<![\u0621-\u064A\u064B-\u0652])(%s)(?![\u0621-\u064A\u064B-\u0652])"
    % "|".join(COLLOQUIAL)
)
THEME_WORD = re.compile(
    r"(?<![\u0621-\u064A\u064B-\u0652])(سمة|سمات|السمة|السمات|سِمات)"
    r"(?![\u0621-\u064A\u064B-\u0652])"
)


def arabic_sources():
    """(name, text) for every shipped Arabic text a user can read.

    ``support.po_forms`` returns the singular string and every plural form, so
    an entry with a context or a plural is checked instead of skipped.
    """
    yield (
        "locale/ar/LC_MESSAGES/nvda.po",
        "\n".join(
            form
            for entry in support.parse_po("locale/ar/LC_MESSAGES/nvda.po")
            if entry["msgid"]
            for form in support.po_forms(entry)
            if form
        ),
    )
    for name in ("locale/ar/manifest.ini", "doc/ar/readme.md"):
        yield name, support.read_text(name)


def arabic_entries():
    for entry in support.parse_po("locale/ar/LC_MESSAGES/nvda.po"):
        if not entry["msgid"]:
            continue
        for form in support.po_forms(entry):
            if form:
                yield entry["msgid"], form


class TestArabicIsModernStandard(unittest.TestCase):
    def test_there_is_arabic_to_check(self):
        for name, text in arabic_sources():
            self.assertTrue(
                re.search(r"[\u0621-\u064A]", text), "%s has no Arabic text" % name
            )

    def test_no_colloquial_words_in_shipped_arabic(self):
        problems = []
        for name, text in arabic_sources():
            for match in sorted(set(WORD.findall(text))):
                problems.append("%s: %r" % (name, match))
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_no_colloquial_words_in_the_catalogue_entries(self):
        # Reported per entry, so the message names the string to fix.
        problems = []
        for msgid, msgstr in arabic_entries():
            found = sorted(set(WORD.findall(msgstr)))
            if found:
                problems.append("%r -> %s" % (msgid[:50], found))
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_one_word_for_theme(self):
        # "theme" is "ثيم" everywhere; "سمة" survives only where the English
        # source means "attribute".  "موضوع" (topic) was used for "theme" in
        # eleven strings and reads as a different thing entirely.
        problems = []
        for msgid, msgstr in arabic_entries():
            if msgid in ATTRIBUTE_STRINGS:
                continue
            if THEME_WORD.search(msgstr):
                problems.append("%r -> %r" % (msgid[:50], msgstr[:80]))
            elif "موضوع" in msgstr:
                problems.append("%r -> موضوع for theme: %r" % (msgid[:40], msgstr[:70]))
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_the_attribute_strings_still_use_the_attribute_word(self):
        entries = dict(arabic_entries())
        for msgid in ATTRIBUTE_STRINGS:
            self.assertIn(msgid, entries)
            self.assertTrue(
                THEME_WORD.search(entries[msgid]),
                "%r should keep سمات for attributes" % msgid,
            )


#: One concept, one word.  Each pair is (the wrong word, the word the shipped
#: catalogue uses), with the reason it was wrong.  Two words for one thing make
#: a blind user build two pictures of the same feature, and a transliteration or
#: a colloquial word makes a third.
FORBIDDEN_VARIANTS = {
    "طبقة التصفح": ("طبقة التنقل", "navigation layer: the rest of the UI says التنقل"),
    "زمارة": ("صوت تنبيه", "Egyptian colloquial for a whistle or horn"),
    "سكيبكلتر": ("تخطي الفوضى", "a transliteration of a product name that is translated elsewhere"),
    "مخزن": ("متجر", "store: the same store is متجر in every other string"),
    "الملف الشخصي": ("ملف التعريف", "profile: ملف التعريف is the term used everywhere else"),
    "ملفات التطبيقات": ("ملفات تعريف التطبيقات", "profile again, with تعريف dropped"),
    "رموز الأذن": ("قواعد النطق والأصوات", "a literal rendering of Earcons"),
    "الأيقونات الصوتية": ("قواعد النطق والأصوات", "another rendering of Earcons"),
    "تجاوز الفوضى": ("تخطي الفوضى", "Skip Clutter: تخطي is the word used everywhere else"),
    "الرجاء": ("يرجى", "please: one word for one courtesy"),
}

#: A parenthetical English gloss: "إغلاق (Close)".  NVDA reads the label as one
#: string, so the user hears every label twice in two languages, and only some
#: labels carry the gloss, so the interface is inconsistent on top of it.  The
#: exception is a parenthetical the English source itself has: "(BrowserNav)",
#: "(Alt)", "(*.atp)" are names, keys and formats, not a second translation.
GLOSS = re.compile(r"\(([A-Za-z][A-Za-z &'\.\-/]{2,})\)")


class TestOneWordForOneConcept(unittest.TestCase):
    def catalogue(self):
        return support.parse_po("locale/ar/LC_MESSAGES/nvda.po")

    def test_no_forbidden_variant_is_shipped(self):
        problems = []
        for entry in self.catalogue():
            if not entry["msgid"]:
                continue
            for form in support.po_forms(entry):
                if not form:
                    continue
                for wrong, (right, why) in FORBIDDEN_VARIANTS.items():
                    if wrong in form:
                        problems.append(
                            "%r -> %r: %r (%s), should be %r"
                            % (entry["msgid"][:50], form[:60], wrong, why, right)
                        )
        self.assertEqual([], problems, "\n".join(problems[:40]))

    def test_the_chosen_word_is_the_one_that_is_shipped(self):
        # The guard above would also pass if the string had simply vanished, so
        # each concept must still be said, in the word this catalogue settled on.
        text = "\n".join(
            form
            for entry in self.catalogue()
            if entry["msgid"]
            for form in support.po_forms(entry)
            if form
        )
        for word in ("طبقة التنقل", "صوت تنبيه", "تخطي الفوضى", "متجر", "ملف التعريف", "يرجى"):
            self.assertIn(word, text)

    def test_no_english_gloss_in_a_label(self):
        problems = []
        for entry in self.catalogue():
            if not entry["msgid"]:
                continue
            for form in support.po_forms(entry):
                if not form:
                    continue
                for match in GLOSS.finditer(form):
                    if "(%s)" % match.group(1) in entry["msgid"]:
                        continue
                    problems.append("%r -> %r" % (entry["msgid"][:50], form[:70]))
        self.assertEqual([], problems, "\n".join(problems[:40]))


if __name__ == "__main__":
    unittest.main()
