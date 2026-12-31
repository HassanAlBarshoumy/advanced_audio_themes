# -*- coding: UTF-8 -*-
"""The update checker: fetching a release, verifying it, and asking the user.

These four functions are the only part of the add-on that downloads and runs a
file from the internet. Two properties matter and both are easy to lose in a
refactor: a package is never installed without a matching SHA-256, and an
automatic check never interrupts the user unless there is something newer.

Every network call and every thread is faked; the download path writes real
bytes to a real temporary file, because that is what it does for the user.
"""

import hashlib
import importlib
import os
import tempfile
import types
import unittest
from urllib.error import URLError

import nvda_runtime as rt

COVERS = [
    "globalPlugins.audiothemes.update_checker:get_latest_release",
    "globalPlugins.audiothemes.update_checker:download_addon",
    "globalPlugins.audiothemes.update_checker:check_for_updates",
    "globalPlugins.audiothemes.update_checker:check_for_updates_auto",
    "globalPlugins.audiothemes.update_checker:parse_version",
]

PACKAGE = "globalPlugins.audiothemes"


class InlineThread:
    """``threading.Thread`` that runs its target on ``start``."""

    started = 0

    def __init__(self, target=None, name=None, daemon=None, args=(), kwargs=None):
        self.target = target
        self.name = name
        self.daemon = daemon
        self.args = args
        self.kwargs = kwargs or {}

    def start(self):
        InlineThread.started += 1
        if self.target is not None:
            self.target(*self.args, **self.kwargs)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.position = 0

    def read(self, size=-1):
        if size is None or size < 0:
            chunk = self.payload[self.position :]
            self.position = len(self.payload)
            return chunk
        chunk = self.payload[self.position : self.position + size]
        self.position += len(chunk)
        return chunk


def release(tag, published="2026-12-01T00:00:00Z", draft=False, addon=True, checksum=True):
    assets = []
    if addon:
        assets.append(
            {
                "name": "advanced_audio_themes-%s.nvda-addon" % tag,
                "browser_download_url": "https://example.invalid/%s.nvda-addon" % tag,
            }
        )
    if checksum:
        assets.append(
            {
                "name": "advanced_audio_themes-%s.nvda-addon.sha256" % tag,
                "browser_download_url": "https://example.invalid/%s.sha256" % tag,
            }
        )
    return {
        "tag_name": tag,
        "html_url": "https://example.invalid/releases/%s" % tag,
        "published_at": published,
        "draft": draft,
        "assets": assets,
    }


class UpdateTestCase(unittest.TestCase):
    def setUp(self):
        self.h = rt.harness(build_plugin=False)
        self.h.__enter__()
        self.addon = self.h.addon
        self.runtime = self.h.runtime
        self.uc = importlib.import_module(PACKAGE + ".update_checker")
        self._saved = {
            "threading": self.uc.threading,
            "urlopen": self.uc.urlopen,
            "CURRENT_VERSION": self.uc.CURRENT_VERSION,
        }
        self.uc.threading = types.SimpleNamespace(Thread=InlineThread)
        InlineThread.started = 0
        self.urlopen_calls = []
        self.payload = b""
        self.uc.CURRENT_VERSION = "9.53"

    def tearDown(self):
        for name, value in self._saved.items():
            setattr(self.uc, name, value)
        self.h.__exit__(None, None, None)

    # -- helpers ---------------------------------------------------------
    def serve(self, payload):
        self.payload = payload

        def fake_urlopen(request, timeout=None, context=None):
            self.urlopen_calls.append((request, timeout))
            return FakeResponse(self.payload)

        self.uc.urlopen = fake_urlopen

    def message_box_texts(self):
        return [text for text, _, _ in self.runtime.message_boxes]


class TestGetLatestRelease(UpdateTestCase):
    def test_reads_the_tag_the_package_and_the_checksum(self):
        self.uc._fetch_json = lambda url: release("v9.60")
        tag, download, html, checksum = self.uc.get_latest_release()
        self.assertEqual("v9.60", tag)
        self.assertEqual("https://example.invalid/v9.60.nvda-addon", download)
        self.assertTrue(html.endswith("/v9.60"))
        self.assertEqual("https://example.invalid/v9.60.sha256", checksum)

    def test_a_release_without_a_checksum_asset_reports_none(self):
        self.uc._fetch_json = lambda url: release("v9.60", checksum=False)
        _, _, _, checksum = self.uc.get_latest_release()
        self.assertIsNone(checksum)

    def test_prerelease_picks_the_newest_published_release(self):
        releases = [
            release("v9.60", published="2026-11-01T00:00:00Z"),
            release("v9.61", published="2026-12-20T00:00:00Z"),
            release("v9.62", published="2026-12-25T00:00:00Z", draft=True),
            release("v9.59", published="2026-10-01T00:00:00Z"),
        ]
        self.uc._fetch_json = lambda url: releases
        tag, download, _, checksum = self.uc.get_latest_release(prerelease=True)
        self.assertEqual("v9.61", tag)
        self.assertIsNotNone(download)
        self.assertIsNotNone(checksum)

    def test_a_network_failure_returns_nothing_instead_of_raising(self):
        def explode(url):
            raise URLError("no route to host")

        self.uc._fetch_json = explode
        self.assertEqual((None, None, None, None), self.uc.get_latest_release())


class TestDownloadAddon(UpdateTestCase):
    def download(self, **kwargs):
        results = []
        self.uc.download_addon(
            "https://example.invalid/update.nvda-addon",
            lambda success, path, error: results.append((success, path, error)),
            **kwargs,
        )
        # The callback is delivered through wx.CallAfter, like in NVDA.
        self.runtime.flush_call_afters()
        self.assertEqual(1, len(results), "the callback must run exactly once")
        return results[0]

    def test_a_release_without_a_checksum_is_refused_before_any_download(self):
        self.serve(b"payload")
        success, path, error = self.download(checksum_url=None)
        self.assertFalse(success)
        self.assertIsNone(path)
        self.assertIn("checksum", error.lower())
        self.assertEqual([], self.urlopen_calls, "nothing may be fetched without a checksum")

    def test_a_matching_checksum_hands_the_package_back(self):
        payload = b"a real add-on package"
        digest = hashlib.sha256(payload).hexdigest()
        self.serve(payload)
        success, path, error = self.download(expected_sha256=digest)
        self.assertTrue(success, error)
        self.assertIsNone(error)
        try:
            with open(path, "rb") as handle:
                self.assertEqual(payload, handle.read())
        finally:
            os.unlink(path)

    def test_a_wrong_checksum_is_refused_and_the_file_is_deleted(self):
        self.serve(b"tampered")
        before = set(os.listdir(tempfile.gettempdir()))
        success, path, error = self.download(expected_sha256="0" * 64)
        self.assertFalse(success)
        self.assertIsNone(path)
        self.assertIn("integrity", error.lower())
        left = set(os.listdir(tempfile.gettempdir())) - before
        leftovers = [name for name in left if name.startswith("audiothemes_update_")]
        self.assertEqual([], leftovers, "a refused package must not be left on disk")

    def test_the_checksum_can_come_from_the_release_asset(self):
        payload = b"published bytes"
        digest = hashlib.sha256(payload).hexdigest()
        self.serve(payload)
        texts = iter([digest + "  advanced_audio_themes-9.60.nvda-addon\n"])
        self.uc._fetch_text = lambda url: next(texts)
        success, path, error = self.download(checksum_url="https://example.invalid/x.sha256")
        self.assertTrue(success, error)
        os.unlink(path)

    def test_a_package_larger_than_the_limit_is_refused(self):
        self.uc.MAX_DOWNLOAD_BYTES = 10
        payload = b"x" * 64
        self.serve(payload)
        success, path, error = self.download(expected_sha256=hashlib.sha256(payload).hexdigest())
        self.assertFalse(success)
        self.assertIn("larger", error.lower())


class TestCheckForUpdates(UpdateTestCase):
    def test_the_user_is_told_the_check_started(self):
        self.uc.get_latest_release = lambda prerelease=False: (None, None, None, None)
        self.uc.check_for_updates()
        self.assertIn("Checking for updates...", self.runtime.messages)

    def test_a_network_failure_is_reported_as_an_error_dialog(self):
        self.uc.get_latest_release = lambda prerelease=False: (None, None, None, None)
        self.uc.check_for_updates()
        self.runtime.flush_call_afters()
        self.assertEqual(1, len(self.runtime.message_boxes))
        self.assertIn("Could not check for updates", self.message_box_texts()[0])

    def test_an_unknown_installed_version_is_reported_instead_of_guessed(self):
        self.uc.CURRENT_VERSION = None
        self.uc.get_latest_release = lambda prerelease=False: ("v9.60", "u", "h", "c")
        self.uc.check_for_updates()
        self.runtime.flush_call_afters()
        self.assertIn("could not be determined", self.message_box_texts()[0])

    def test_the_latest_version_is_reported_without_a_download_prompt(self):
        self.uc.get_latest_release = lambda prerelease=False: ("v9.53", "u", "h", "c")
        self.uc.check_for_updates()
        self.runtime.flush_call_afters()
        self.assertIn("already running the latest version", self.message_box_texts()[0])

    def test_a_newer_version_asks_before_downloading(self):
        self.uc.get_latest_release = lambda prerelease=False: ("v9.60", "u", "h", "c")
        self.runtime.message_box_result = self.runtime.modules["wx"][0].NO
        downloads = []
        self.uc.download_addon = lambda *a, **k: downloads.append((a, k))
        self.uc.check_for_updates()
        self.runtime.flush_call_afters()
        self.assertIn("A new version is available", self.message_box_texts()[0])
        self.assertEqual([], downloads, "a NO answer must not download anything")

    def test_answering_yes_downloads_the_package(self):
        self.uc.get_latest_release = lambda prerelease=False: ("v9.60", "u", "h", "c")
        self.runtime.message_box_result = self.runtime.modules["wx"][0].YES
        downloads = []
        self.uc.download_addon = lambda *a, **k: downloads.append((a, k))
        self.uc.check_for_updates()
        self.runtime.flush_call_afters()
        self.assertEqual(1, len(downloads))
        self.assertEqual("u", downloads[0][0][0])
        self.assertEqual("c", downloads[0][1]["checksum_url"])


class TestCheckForUpdatesAuto(UpdateTestCase):
    def test_the_automatic_check_can_be_switched_off(self):
        self.h.section("audiothemes")["check_for_updates_auto"] = False
        self.uc.get_latest_release = lambda prerelease=False: ("v9.60", "u", "h", "c")
        self.uc.check_for_updates_auto()
        self.assertEqual(0, InlineThread.started)
        self.assertEqual([], self.runtime.message_boxes)

    def test_a_newer_version_asks_once_the_check_finishes(self):
        self.uc.get_latest_release = lambda prerelease=False: ("v9.60", "u", "h", "c")
        self.runtime.message_box_result = self.runtime.modules["wx"][0].NO
        self.uc.check_for_updates_auto()
        self.assertEqual([], self.runtime.message_boxes, "nothing may be shown from the worker thread")
        self.runtime.flush_call_afters()
        self.assertIn("A new version is available", self.message_box_texts()[0])

    def test_the_latest_version_says_nothing_at_all(self):
        self.uc.get_latest_release = lambda prerelease=False: ("v9.53", "u", "h", "c")
        self.uc.check_for_updates_auto()
        self.runtime.flush_call_afters()
        self.assertEqual([], self.runtime.message_boxes)

    def test_a_failure_is_silent_in_the_automatic_check(self):
        self.uc.get_latest_release = lambda prerelease=False: (None, None, None, None)
        self.uc.check_for_updates_auto()
        self.runtime.flush_call_afters()
        self.assertEqual([], self.runtime.message_boxes)

    def test_the_prerelease_setting_is_passed_through(self):
        self.h.section("audiothemes")["check_for_updates_prerelease"] = True
        seen = []
        self.uc.get_latest_release = lambda prerelease=False: seen.append(prerelease) or (
            None,
            None,
            None,
            None,
        )
        self.uc.check_for_updates_auto()
        self.assertEqual([True], seen)
