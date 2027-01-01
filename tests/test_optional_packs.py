# -*- coding: UTF-8 -*-
"""Optional packs: what the catalog promises, and what an install does.

The packs are downloaded, so two failures would be invisible until a user hit
them: a catalog that names a folder the installer cannot use, and an install
that leaves the user with nothing after a bad archive. Both are covered here
without touching the network or the real NVDA folders.
"""

import json
import os
import sys
import tempfile
import unittest
import zipfile

import nvda_stubs
import support

sys.path.insert(0, str(support.ROOT))
nvda_stubs.install()

from globalPlugins.audiothemes import optional_packs as packs  # noqa: E402

CATALOG = "globalPlugins/audiothemes/optional_packs.json"


class TestCatalog(unittest.TestCase):
    def test_every_pack_has_a_safe_folder_and_a_known_kind(self):
        for pack in packs.catalog():
            folder = pack.get("folder") or pack.get("id")
            self.assertTrue(folder, pack)
            self.assertNotIn("/", folder)
            self.assertNotIn("\\", folder)
            self.assertNotIn(folder, (".", ".."))
            self.assertIn(pack.get("kind"), ("theme", "browsernav", "typing"))

    def test_every_pack_has_all_three_qualities(self):
        for pack in packs.catalog():
            for quality in packs.QUALITIES:
                size = packs.catalog_bytes(pack, quality)
                self.assertIsNotNone(size, "%s has no %s size" % (pack["id"], quality))
                self.assertGreater(size, 0)

    def test_every_pack_has_a_spoken_name(self):
        for pack in packs.catalog():
            self.assertIn(pack["id"], packs.PACK_TEXT)
            self.assertTrue(packs.pack_name(pack["id"]).strip())
            self.assertTrue(packs.pack_summary(pack["id"]).strip())

    def test_the_catalog_is_valid_json_with_the_expected_shape(self):
        data = json.loads(support.read_text(CATALOG))
        self.assertEqual(data.get("version"), 1)
        self.assertIsInstance(data.get("packs"), list)

    def test_the_quality_labels_never_show_a_code_or_a_bitrate(self):
        for quality in packs.QUALITIES:
            label = packs.quality_label(quality)
            self.assertTrue(label.strip())
            for forbidden in ("q4", "q6", "kbps", "128", "192"):
                self.assertNotIn(forbidden, label.lower())


class TestSizes(unittest.TestCase):
    def test_format_size_speaks_kilobytes_and_megabytes(self):
        self.assertIn("kilobytes", packs.format_size(372632).lower())
        self.assertIn("megabytes", packs.format_size(2 * 1024 * 1024).lower())

    def test_format_size_survives_a_missing_size(self):
        self.assertTrue(packs.format_size(None).strip())

    def test_the_total_is_the_sum_of_the_catalog(self):
        total = packs.total_disk_bytes("small")
        expected = sum(
            packs.catalog_bytes(pack, "small") or 0 for pack in packs.catalog()
        )
        self.assertEqual(total, expected)
        self.assertGreater(total, 0)


class TestPlanning(unittest.TestCase):
    def _manifest(self, **overrides):
        tier = {"url": "https://example.invalid/pack.zip", "size": 1000, "sha256": "ab" * 32}
        tier.update(overrides)
        return {"pack-ringtones": {"small": tier}}

    def test_a_missing_url_is_reported_as_not_published(self):
        with self.assertRaises(packs.PackError) as caught:
            packs.plan("pack-ringtones", "small", manifest={})
        self.assertEqual(caught.exception.code, "not_published")

    def test_an_empty_url_is_not_published(self):
        with self.assertRaises(packs.PackError) as caught:
            packs.plan("pack-ringtones", "small", manifest=self._manifest(url=""))
        self.assertEqual(caught.exception.code, "not_published")

    def test_a_plain_http_url_is_refused(self):
        with self.assertRaises(packs.PackError) as caught:
            packs.plan(
                "pack-ringtones", "small", manifest=self._manifest(url="http://x/y.zip")
            )
        self.assertEqual(caught.exception.code, "invalid_url")

    def test_an_oversized_archive_is_refused_before_downloading(self):
        with self.assertRaises(packs.PackError) as caught:
            packs.plan(
                "pack-ringtones",
                "small",
                manifest=self._manifest(size=packs.PACK_MAX_BYTES + 1),
            )
        self.assertEqual(caught.exception.code, "too_large")

    def test_a_plan_carries_url_size_and_hash(self):
        planned = packs.plan("pack-ringtones", "small", manifest=self._manifest())
        self.assertEqual(planned["url"], "https://example.invalid/pack.zip")
        self.assertEqual(planned["size"], 1000)
        self.assertEqual(planned["sha256"], "ab" * 32)

    def test_an_unknown_quality_is_refused(self):
        with self.assertRaises(packs.PackError):
            packs.plan("pack-ringtones", "medium", manifest=self._manifest())


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        self._saved = (packs.THEMES_DIR, packs.PACKS_SOUNDS_DIR, packs.TYPING_SOUNDS_DIR)
        packs.THEMES_DIR = os.path.join(self.root, "themes")
        packs.PACKS_SOUNDS_DIR = os.path.join(self.root, "sounds")
        packs.TYPING_SOUNDS_DIR = os.path.join(self.root, "typing")
        os.makedirs(packs.THEMES_DIR, exist_ok=True)

    def tearDown(self):
        packs.THEMES_DIR, packs.PACKS_SOUNDS_DIR, packs.TYPING_SOUNDS_DIR = self._saved
        self.temp.cleanup()

    def _zip(self, entries):
        path = os.path.join(self.root, "pack.zip")
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        return path

    def test_a_browsernav_pack_lands_under_browsernav(self):
        path = self._zip(
            {
                "browsernav/pan-chimes/button.ogg": b"x",
                "browsernav/pan-chimes/info.json": b"{}",
            }
        )
        final = packs.install_from_zip(path, "pack-pan-chimes", "small", "ab" * 32)
        self.assertTrue(os.path.isfile(os.path.join(final, "button.ogg")))
        state = packs.installed("pack-pan-chimes")
        self.assertIsNotNone(state)
        self.assertEqual(state["quality"], "small")

    def test_a_theme_pack_lands_as_a_theme_folder(self):
        path = self._zip(
            {
                "HAS_Future_sound_for_audiothemes/info.json": b"{}",
                "HAS_Future_sound_for_audiothemes/button.ogg": b"x",
            }
        )
        final = packs.install_from_zip(path, "theme-has-future", "high", "cd" * 32)
        self.assertEqual(os.path.dirname(final), packs.THEMES_DIR)
        self.assertTrue(os.path.isfile(os.path.join(final, "button.ogg")))

    def test_a_replaced_pack_keeps_only_the_new_copy(self):
        # A replace now needs allow_replace=True: the caller asks the user
        # first, because the folder may be their own theme rather than a pack
        # this dialog installed.  The replace path itself is what is checked
        # here, so the test authorises it the way the dialog does.
        first = self._zip({"browsernav/pan-chimes/button.ogg": b"old"})
        final = packs.install_from_zip(first, "pack-pan-chimes", "small")
        second = self._zip({"browsernav/pan-chimes/button.ogg": b"new"})
        packs.install_from_zip(second, "pack-pan-chimes", "high", allow_replace=True)
        with open(os.path.join(final, "button.ogg"), "rb") as handle:
            self.assertEqual(handle.read(), b"new")
        self.assertEqual(packs.installed("pack-pan-chimes")["quality"], "high")
        leftovers = [
            name
            for name in os.listdir(packs.PACKS_SOUNDS_DIR)
            if name.startswith(".staging")
        ]
        self.assertEqual(leftovers, [], "a staging folder was left behind")

    def test_a_bad_archive_changes_nothing(self):
        good = self._zip({"browsernav/pan-chimes/button.ogg": b"old"})
        final = packs.install_from_zip(good, "pack-pan-chimes", "small")
        bad = self._zip({"browsernav/other/button.ogg": b"new"})
        with self.assertRaises(packs.PackError):
            packs.install_from_zip(bad, "pack-pan-chimes", "high")
        with open(os.path.join(final, "button.ogg"), "rb") as handle:
            self.assertEqual(handle.read(), b"old")

    def test_an_archive_that_escapes_the_folder_is_refused(self):
        path = self._zip({"../evil.ogg": b"x", "browsernav/pan-chimes/a.ogg": b"y"})
        with self.assertRaises(packs.PackError):
            packs.install_from_zip(path, "pack-pan-chimes", "small")
        self.assertFalse(os.path.exists(os.path.join(self.root, "evil.ogg")))

    def test_removing_a_pack_deletes_its_folder(self):
        path = self._zip({"browsernav/pan-chimes/button.ogg": b"x"})
        final = packs.install_from_zip(path, "pack-pan-chimes", "small")
        packs.remove("pack-pan-chimes")
        self.assertFalse(os.path.isdir(final))
        self.assertIsNone(packs.installed("pack-pan-chimes"))

    def test_an_installed_pack_without_a_marker_still_counts(self):
        path = self._zip({"browsernav/pan-chimes/button.ogg": b"x"})
        final = packs.install_from_zip(path, "pack-pan-chimes", "small")
        os.remove(os.path.join(final, packs.MARKER_NAME))
        state = packs.installed("pack-pan-chimes")
        self.assertIsNotNone(state)
        self.assertIsNone(state["quality"])
        self.assertGreater(state["bytes"], 0)


class TestSearchRoots(unittest.TestCase):
    def test_the_downloaded_folder_is_searched_after_the_packaged_ones(self):
        roots = packs.utils.getSoundsSearchPaths() if hasattr(packs, "utils") else None
        if roots is None:
            from globalPlugins.audiothemes import utils as _utils
            roots = _utils.getSoundsSearchPaths()
        self.assertGreaterEqual(len(roots), 4)
        self.assertTrue(roots[0].endswith("sounds"))
        self.assertTrue(roots[-1].endswith(os.path.join("audio-themes-sounds", "browsernav")))


if __name__ == "__main__":
    unittest.main()
