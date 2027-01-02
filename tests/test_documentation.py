# -*- coding: UTF-8 -*-
"""Every documentation folder must ship the file NVDA opens for Help."""

import html
import re
import unittest

import support

#: The eight manuals NVDA can open, each shipped twice: the markdown source and
#: the html NVDA actually reads (manifest.docFileName).
LANGUAGES = ("ar", "de", "en", "es", "it", "ru", "uk", "zh_CN")


def markdown_shape(path):
    """(headings, bullets per section) for a markdown manual."""
    headings = []
    counts = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = re.match(r"^(#{1,6})\s+(.*)$", line)
        if match:
            headings.append((len(match.group(1)), match.group(2).strip()))
            counts.append(0)
        elif re.match(r"^\s*([-*+]|\d+\.)\s+", line):
            if counts:
                counts[-1] += 1
    return headings, counts


def html_shape(path):
    """(headings, bullets per section) for the html NVDA opens."""
    text = path.read_text(encoding="utf-8-sig")
    headings = []
    counts = []
    for match in re.finditer(r"<h([1-6])[^>]*>(.*?)</h\1>|<li[ >]", text, re.S):
        if match.group(1):
            headings.append(
                (int(match.group(1)), html.unescape(re.sub(r"<[^>]+>", "", match.group(2))).strip())
            )
            counts.append(0)
        elif counts:
            counts[-1] += 1
    return headings, counts


class TestDocumentation(unittest.TestCase):
    def test_manifest_doc_file_is_html(self):
        manifest = support.parse_manifest()
        self.assertEqual(manifest["docFileName"], "readme.html")

    def test_every_doc_folder_has_the_manual_in_both_formats(self):
        doc = support.ROOT / "doc"
        self.assertTrue(doc.is_dir(), "doc/ is missing")
        missing = []
        for folder in sorted(p for p in doc.iterdir() if p.is_dir()):
            for name in ("readme.md", "readme.html"):
                if not (folder / name).is_file():
                    missing.append("%s/%s" % (folder.name, name))
        self.assertEqual(
            missing, [], "documentation folders missing a manual:\n" + "\n".join(missing)
        )

    def test_english_manual_is_the_fallback(self):
        english = support.read_text("doc/en/readme.html")
        self.assertIn("<h1>Advanced Audio Themes</h1>", english)
        self.assertIn('lang="en"', english)

    def test_german_manual_is_german_and_well_formed(self):
        german = support.read_text("doc/de/readme.html")
        self.assertIn('lang="de"', german)
        self.assertIn("<h1>Erweiterte Audio-Themes", german)
        self.assertIn("Funktionen", german)
        # No markdown leftovers: the browser would show them literally.
        self.assertNotIn("**", german)
        self.assertNotIn("| ---", german)

    def test_no_manual_shows_markdown_leftovers(self):
        """A blind user reads the html: nothing may reach it as literal markdown.

        The Ukrainian and Chinese manuals gained an option whose bold lead-in was
        copied from the markdown with its asterisks, so the html showed **text**
        instead of bold text.  The German check above covered German only.
        """
        problems = []
        for language in LANGUAGES:
            text = support.read_text("doc/%s/readme.html" % language)
            for leftover in ("**", "| ---", "]("):
                if leftover in text:
                    problems.append("%s/readme.html shows %r" % (language, leftover))
        self.assertEqual([], problems, "\n".join(problems))

    def test_no_manual_repeats_a_version(self):
        """A manual that lists the same release twice is two histories in one.

        The German manual carried three copies of "Version 9.33" and two change
        log sections, one of them headed "Was ist neu", so a reader scrolling to
        the history met the same release again and again.
        """
        problems = []
        for language in LANGUAGES:
            for name in ("readme.md", "readme.html"):
                text = support.read_text("doc/%s/%s" % (language, name))
                headings = re.findall(
                    r"^(?:###\s+(Version .*)|<h3>(Version .*)</h3>)$", text, re.M
                )
                versions = [markdown or html_heading for markdown, html_heading in headings]
                repeated = sorted(
                    version for version in set(versions) if versions.count(version) > 1
                )
                if repeated:
                    problems.append("%s/%s repeats %s" % (language, name, repeated))
        self.assertEqual([], problems, "\n".join(problems))

    def test_manual_tags_are_balanced(self):
        german = support.read_text("doc/de/readme.html")
        for tag in ("ul", "ol", "li", "p", "table", "th", "td", "strong"):
            with self.subTest(tag=tag):
                self.assertEqual(
                    len(re.findall(r"<%s\b" % tag, german)),
                    len(re.findall(r"</%s>" % tag, german)),
                )

    def test_every_manual_matches_its_own_html(self):
        """The two files NVDA can open must say the same thing.

        The markdown is the source and the html is what Help opens, so the html
        is what a blind user reads.  "All 27 Navigation Modes" listed modes 1 to 5
        as list items and 6 to 27 as one paragraph of running text, and nothing
        noticed: the English html carried 277 list items against the markdown's
        299, so a screen reader read the second half of that list as prose.
        """
        problems = []
        for language in LANGUAGES:
            folder = support.ROOT / "doc" / language
            md_headings, md_counts = markdown_shape(folder / "readme.md")
            html_headings, html_counts = html_shape(folder / "readme.html")
            if len(md_headings) != len(html_headings):
                problems.append(
                    "%s: %d headings in readme.md, %d in readme.html"
                    % (language, len(md_headings), len(html_headings))
                )
                continue
            for (md_level, md_text), (html_level, html_text) in zip(md_headings, html_headings):
                if md_level != html_level or md_text != html_text:
                    problems.append(
                        "%s: heading %r (%d) became %r (%d)"
                        % (language, md_text[:50], md_level, html_text[:50], html_level)
                    )
            for (md_level, md_text), md_count, html_count in zip(
                md_headings, md_counts, html_counts
            ):
                if md_count != html_count:
                    problems.append(
                        "%s: %r has %d list items in readme.md and %d in readme.html"
                        % (language, md_text[:50], md_count, html_count)
                    )
        self.assertEqual([], problems, "\n".join(problems[:20]))

    def test_help_script_opens_the_shipped_file_name(self):
        text = support.read_text("globalPlugins/audiothemes/__init__.py")
        self.assertIn('os.path.join(addonDir, "doc", lang, "readme.html")', text)


if __name__ == "__main__":
    unittest.main()
