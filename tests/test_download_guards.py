# -*- coding: UTF-8 -*-
"""Download guards: store caps, temporary-file cleanup, FFmpeg verification.

Every download in the add-on must be capped, and nothing is installed unless a
published SHA-256 matches.  These tests pin those rules down without touching
the network.
"""

import hashlib
import io
import os
import re
import tempfile
import threading
import time
import unittest
import urllib.request

import support

STORE = "globalPlugins/audiothemes/studio/themes_store.py"
FFMPEG = "globalPlugins/audiothemes/unspoken/ffmpeg_utils.py"

STORE_FUNCTIONS = (
    "_is_https_url",
    "_sha256_of_file",
    "_read_capped",
    "_stream_to_file",
    "_schedule_temp_cleanup",
)
STORE_CONSTANTS = (
    "STORE_JSON_MAX_BYTES",
    "THEME_PACKAGE_MAX_BYTES",
    "PREVIEW_AUDIO_MAX_BYTES",
    "PREVIEW_CLEANUP_TIMEOUT",
    "PREVIEW_CLEANUP_INTERVAL",
)

FFMPEG_FUNCTIONS = (
    "_is_https_url",
    "_sha256_of_file",
    "_published_checksum",
    "download_ffmpeg",
)
FFMPEG_CONSTANTS = (
    "FFMPEG_DOWNLOAD_URL",
    "FFMPEG_CHECKSUM_URL",
    "FFMPEG_MAX_DOWNLOAD_BYTES",
    "FFMPEG_ARCHIVE_MAX_TOTAL_BYTES",
    "FFMPEG_ARCHIVE_MAX_FILE_BYTES",
    "_FFMPEG_SHA256_RE",
)

FAKE_DIGEST = "b" * 64


class FakeResponse:
    """The tiny part of an ``urlopen`` response the code under test uses."""

    def __init__(self, payload):
        self.payload = payload
        self.position = 0
        self.headers = {}

    def read(self, size=-1):
        if size is None or size < 0:
            data = self.payload[self.position:]
        else:
            data = self.payload[self.position:self.position + size]
        self.position += len(data)
        return data

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class TestStoreDownloadGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = support.StubLog()
        cls.namespace = support.load_parts(
            STORE,
            functions=STORE_FUNCTIONS,
            constants=STORE_CONSTANTS,
            extra_globals={
                "hashlib": hashlib,
                "os": os,
                "time": time,
                "threading": threading,
                "log": cls.log,
            },
        )

    def test_caps_are_the_documented_sizes(self):
        self.assertEqual(self.namespace["STORE_JSON_MAX_BYTES"], 1024 * 1024)
        self.assertEqual(self.namespace["THEME_PACKAGE_MAX_BYTES"], 96 * 1024 * 1024)
        self.assertEqual(self.namespace["PREVIEW_AUDIO_MAX_BYTES"], 16 * 1024 * 1024)

    def test_read_capped_accepts_a_small_body(self):
        payload = b"x" * 100
        self.assertEqual(self.namespace["_read_capped"](io.BytesIO(payload), 1000), payload)

    def test_read_capped_refuses_an_oversized_body(self):
        with self.assertRaises(ValueError):
            self.namespace["_read_capped"](io.BytesIO(b"x" * 101), 100)

    def test_stream_to_file_writes_every_chunk(self):
        handle = io.BytesIO()
        written, stopped = self.namespace["_stream_to_file"](
            io.BytesIO(b"y" * 4096), handle, 10_000
        )
        self.assertEqual(written, 4096)
        self.assertFalse(stopped)
        self.assertEqual(handle.getvalue(), b"y" * 4096)

    def test_stream_to_file_refuses_an_oversized_body(self):
        with self.assertRaises(ValueError):
            self.namespace["_stream_to_file"](io.BytesIO(b"y" * 4096), io.BytesIO(), 1000)

    def test_stream_to_file_honours_should_stop(self):
        handle = io.BytesIO()
        written, stopped = self.namespace["_stream_to_file"](
            io.BytesIO(b"y" * 4096), handle, 10_000, should_stop=lambda: True
        )
        self.assertEqual(written, 0)
        self.assertTrue(stopped)
        self.assertEqual(handle.getvalue(), b"")

    def test_sha256_matches_hashlib(self):
        path = None
        try:
            fd, path = tempfile.mkstemp()
            payload = b"advanced audio themes"
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
            self.assertEqual(
                self.namespace["_sha256_of_file"](path),
                hashlib.sha256(payload).hexdigest(),
            )
        finally:
            if path and os.path.exists(path):
                os.unlink(path)

    def test_https_is_required(self):
        is_https = self.namespace["_is_https_url"]
        self.assertTrue(is_https("https://example.invalid/a.zip"))
        self.assertTrue(is_https(" HTTPS://example.invalid/a.zip"))
        self.assertFalse(is_https("http://example.invalid/a.zip"))
        self.assertFalse(is_https("ftp://example.invalid/a.zip"))
        self.assertFalse(is_https(""))
        self.assertFalse(is_https(None))

    def test_temporary_preview_file_is_deleted_once_released(self):
        fd, path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        thread = self.namespace["_schedule_temp_cleanup"](
            path, timeout=5.0, interval=0.01
        )
        self.assertIsNotNone(thread)
        thread.join(5.0)
        self.assertFalse(os.path.exists(path))

    def test_cleanup_of_a_missing_file_is_harmless(self):
        thread = self.namespace["_schedule_temp_cleanup"](
            os.path.join(tempfile.gettempdir(), "audio_themes_absent_preview.wav"),
            timeout=1.0,
            interval=0.01,
        )
        thread.join(5.0)
        self.assertFalse(thread.is_alive())

    def test_cleanup_without_a_path_does_nothing(self):
        self.assertIsNone(self.namespace["_schedule_temp_cleanup"](None))


class TestFFmpegDownloadGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = support.StubLog()
        cls.namespace = support.load_parts(
            FFMPEG,
            functions=FFMPEG_FUNCTIONS,
            constants=FFMPEG_CONSTANTS,
            extra_globals={
                "hashlib": hashlib,
                "os": os,
                "re": re,
                "tempfile": tempfile,
                "log": cls.log,
                "_": lambda message: message,
                "_get_tools_dir": tempfile.gettempdir,
            },
        )
        cls.functions = cls.namespace

    def setUp(self):
        self.original_urlopen = urllib.request.urlopen
        self.original_checksum = self.namespace["_published_checksum"]
        self.original_url = self.namespace["FFMPEG_DOWNLOAD_URL"]
        self.progress = []
        self.addCleanup(self._restore)

    def _restore(self):
        urllib.request.urlopen = self.original_urlopen
        self.namespace["_published_checksum"] = self.original_checksum
        self.namespace["FFMPEG_DOWNLOAD_URL"] = self.original_url

    def _download(self):
        return self.functions["download_ffmpeg"](
            lambda percent, message: self.progress.append((percent, message))
        )

    def test_caps_exceed_the_real_ffmpeg_archive(self):
        # The archive is ~114 MB and expands to ~314 MB with a ~100 MB
        # ffmpeg.exe, so the shared 64 MB / 32 MB archive limits cannot be used.
        self.assertEqual(self.namespace["FFMPEG_MAX_DOWNLOAD_BYTES"], 160 * 1024 * 1024)
        self.assertEqual(
            self.namespace["FFMPEG_ARCHIVE_MAX_TOTAL_BYTES"], 400 * 1024 * 1024
        )
        self.assertEqual(
            self.namespace["FFMPEG_ARCHIVE_MAX_FILE_BYTES"], 160 * 1024 * 1024
        )
        self.assertGreater(self.namespace["FFMPEG_MAX_DOWNLOAD_BYTES"], 114_768_076)
        self.assertGreater(
            self.namespace["FFMPEG_ARCHIVE_MAX_FILE_BYTES"], 102 * 1024 * 1024
        )

    def test_checksum_address_sits_next_to_the_archive(self):
        self.assertEqual(
            self.namespace["FFMPEG_CHECKSUM_URL"],
            self.namespace["FFMPEG_DOWNLOAD_URL"] + ".sha256",
        )
        self.assertTrue(self.namespace["FFMPEG_DOWNLOAD_URL"].startswith("https://"))

    def test_published_checksum_is_parsed(self):
        urllib.request.urlopen = lambda request, timeout=None: FakeResponse(
            ("%s  ffmpeg-release-essentials.zip\n" % FAKE_DIGEST.upper()).encode()
        )
        self.assertEqual(
            self.namespace["_published_checksum"]("https://example.invalid/a.sha256"),
            FAKE_DIGEST,
        )

    def test_published_checksum_rejects_an_empty_body(self):
        urllib.request.urlopen = lambda request, timeout=None: FakeResponse(b"not a digest")
        self.assertIsNone(
            self.namespace["_published_checksum"]("https://example.invalid/a.sha256")
        )

    def test_non_https_address_is_refused_before_downloading(self):
        self.namespace["FFMPEG_DOWNLOAD_URL"] = "http://example.invalid/ffmpeg.zip"

        def _unexpected(*args, **kwargs):
            raise AssertionError("the network must not be touched")

        urllib.request.urlopen = _unexpected
        self.assertIsNone(self._download())
        self.assertEqual(
            self.progress[-1], (-1, "The FFmpeg download address is not HTTPS.")
        )

    def test_missing_published_checksum_refuses_the_download(self):
        self.namespace["_published_checksum"] = lambda *args, **kwargs: None

        def _unexpected(*args, **kwargs):
            raise AssertionError("the archive must not be downloaded unverified")

        urllib.request.urlopen = _unexpected
        self.assertIsNone(self._download())
        self.assertEqual(
            self.progress[-1],
            (
                -1,
                "The published FFmpeg checksum could not be read, so the download was refused.",
            ),
        )

    def test_mismatched_archive_is_refused(self):
        self.namespace["_published_checksum"] = lambda *args, **kwargs: FAKE_DIGEST
        urllib.request.urlopen = lambda request, timeout=None: FakeResponse(b"PK\x03\x04bad")
        self.assertIsNone(self._download())
        self.assertEqual(
            self.progress[-1],
            (-1, "The downloaded FFmpeg archive failed its integrity check."),
        )


if __name__ == "__main__":
    unittest.main()
