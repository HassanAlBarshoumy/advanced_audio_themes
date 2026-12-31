# -*- coding: UTF-8 -*-
"""Skip clutter must never hand an unhashable list to the cached regex.

Issue #2: with the default skip clutter settings, Up and Down Arrow did nothing
in browse mode and NVDA logged "TypeError: unhashable type: 'list'" on every
key press.  ``shouldSkipClutter`` fell back to ``bookmarks0 = []`` when the
offsets dictionary had no entry for offset 0 (the normal case: a page without a
skip clutter bookmark at offset 0), and that list reached the
``functools.lru_cache``-decorated ``makeCompositeRegex``.
"""

import functools
import unittest

import support

QUICK_JUMP = "globalPlugins/audiothemes/browserNavEngine/quickJump.py"


class FakeBookmark:
    """The only two attributes ``shouldSkipClutter`` reads."""

    bytecode = None

    def getDisplayName(self):
        return "fake"


class FakeTextInfo:
    text = ""

    def copy(self):
        return self


class TestSkipClutterHashing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        calls = []

        @functools.lru_cache(maxsize=256)
        def cachedRegex(bookmarks):
            # Stands in for makeCompositeRegex: the same lru_cache contract, so
            # an unhashable argument raises exactly the TypeError users saw.
            return bookmarks

        def matchTextAndAttributes(bookmarks, textInfo, distance=None):
            cachedRegex(bookmarks)
            calls.append(bookmarks)
            return iter(())

        namespace = support.load_parts(
            QUICK_JUMP,
            functions=("shouldSkipClutter",),
            extra_globals={
                "matchTextAndAttributes": matchTextAndAttributes,
                "runScriptAndApplyOffset": lambda *args, **kwargs: (None, None, None),
                "moveParagraph": lambda textInfo, offset: 0,
            },
        )
        cls.shouldSkipClutter = staticmethod(namespace["shouldSkipClutter"])
        cls.calls = calls

    def test_offsets_dict_without_offset_zero(self):
        """The reported crash: the page has no skip clutter rule at offset 0."""
        result = self.shouldSkipClutter(FakeTextInfo(), {-1: (FakeBookmark(),)})
        self.assertFalse(result)

    def test_offsets_dict_with_offset_zero(self):
        result = self.shouldSkipClutter(FakeTextInfo(), {0: (FakeBookmark(),)})
        self.assertFalse(result)

    def test_sequence_argument_is_still_accepted(self):
        self.assertFalse(self.shouldSkipClutter(FakeTextInfo(), (FakeBookmark(),)))
        self.assertFalse(self.shouldSkipClutter(FakeTextInfo(), [FakeBookmark()]))

    def test_empty_inputs(self):
        self.assertFalse(self.shouldSkipClutter(FakeTextInfo(), {}))
        self.assertFalse(self.shouldSkipClutter(FakeTextInfo(), ()))
        self.assertFalse(self.shouldSkipClutter(FakeTextInfo(), []))

    def test_cached_regex_only_receives_hashable_arguments(self):
        for argument in (
            {},
            {0: (FakeBookmark(),)},
            {-2: (FakeBookmark(),)},
            (FakeBookmark(),),
            [FakeBookmark()],
            [],
        ):
            with self.subTest(argument=argument):
                self.shouldSkipClutter(FakeTextInfo(), argument)
        self.assertTrue(self.calls)
        for call in self.calls:
            self.assertIsInstance(call, tuple)


if __name__ == "__main__":
    unittest.main()
