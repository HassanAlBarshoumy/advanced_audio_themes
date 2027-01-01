# -*- coding: UTF-8 -*-
"""The themes store download path: link escaping, progress, failure reporting.

Two shipped defects lived in this path.  ``DownloadAndInstall`` rebound ``_``,
the translation function, to the byte count of the download, so the progress
callback and the failure message both raised and the worker thread died with
the dialog stuck on "Downloading... Please wait".  The published store index
also links two packages with a space in the file name, which ``urlopen``
refuses with ``InvalidURL`` before a byte is fetched.

These tests run the real method bodies against a fake dialog and a fake HTTP
layer, so they need no NVDA and no network.
"""

import __future__
import ast
import contextlib
import hashlib
import os
import tempfile
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request

import support

STORE = "globalPlugins/audiothemes/studio/themes_store.py"
DIALOG = "ThemesStoreDialog"
METHODS = ("DownloadAndInstall", "_report_download_failure", "InstallFinished")

# Two links the published store.json carries with a space in the file name
# (checked against the live index on 2026-12-31; both fetch with HTTP 200 once
# the space is escaped).
SPACED_PACKAGE_URL = (
    "https://raw.githubusercontent.com/HassanAlBarshoumy/AudioThemesStore/main/"
    "typing_Classic Typewriter.tsp"
)
SPACED_PREVIEW_URL = (
    "https://raw.githubusercontent.com/HassanAlBarshoumy/AudioThemesStore/main/"
    "preview_typing_Perkins Braill.wav"
)

STORE_CONSTANTS = (
    "THEME_PACKAGE_MAX_BYTES",
    "_URL_PATH_SAFE",
    "_URL_QUERY_SAFE",
)

STORE_FUNCTIONS = (
    "_quote_url",
    "_classify_download_error",
    "_download_error_reason",
    "_download_guidance",
    "_stream_to_file",
    "_sha256_of_file",
)


def extract_method(relative, class_name, method_name, namespace):
    """Compile one method body out of its class, ready to run with a fake self."""
    path = support.ROOT / relative
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name == method_name:
                        module = ast.Module(body=[item], type_ignores=[])
                        ast.fix_missing_locations(module)
                        # The extracted method does not carry the module's own
                        # imports, so evaluate annotations the way the module
                        # does (as strings) instead of failing on their names.
                        exec(
                            compile(
                                module,
                                str(path),
                                "exec",
                                flags=__future__.annotations.compiler_flag,
                                dont_inherit=True,
                            ),
                            namespace,
                        )
                        return namespace[method_name]
    raise AssertionError(
        "%s: %s.%s was not found" % (relative, class_name, method_name)
    )


class FakeLabel:
    def __init__(self):
        self.value = None

    def SetLabel(self, text):
        self.value = text


class FakeGauge:
    def __init__(self):
        self.values = []

    @property
    def value(self):
        return self.values[-1] if self.values else None

    def SetValue(self, value):
        self.values.append(value)


class FakeButton:
    def __init__(self):
        self.enabled = None

    def Enable(self, enabled=True):
        self.enabled = enabled

    def Disable(self):
        self.enabled = False


class FakeText:
    def __init__(self, value):
        self.value = value


class FakeSizer:
    def __init__(self, orientation=0):
        self.orientation = orientation

    def Add(self, *args, **kwargs):
        return None


class FakeDialog:
    def __init__(self, title=""):
        self.title = title
        self.texts = []
        self.shown = 0

    def SetSizer(self, sizer):
        self.sizer = sizer

    def SetSize(self, size):
        self.size = size

    def ShowModal(self):
        self.shown += 1
        return 5100

    def Destroy(self):
        self.destroyed = True


class FakeWx:
    """The part of wx the store dialog touches, recording what the user sees."""

    DEFAULT_DIALOG_STYLE = 1
    RESIZE_BORDER = 2
    VERTICAL = 4
    EXPAND = 8
    ALL = 16
    ALIGN_CENTER = 32
    TE_MULTILINE = 64
    TE_READONLY = 128
    ID_OK = 5100
    OK = 4
    ICON_INFORMATION = 64
    ICON_ERROR = 128

    def __init__(self):
        self.message_boxes = []
        self.dialogs = []

    def CallAfter(self, function, *args, **kwargs):
        # Run immediately: the assertions inspect the result of the call.
        function(*args, **kwargs)

    def MessageBox(self, message, caption="", style=0, parent=None):
        self.message_boxes.append((message, caption, style))
        return self.OK

    def Dialog(self, parent, title="", style=0):
        dialog = FakeDialog(title)
        self.dialogs.append(dialog)
        return dialog

    def TextCtrl(self, parent, value="", style=0):
        text = FakeText(value)
        parent.texts.append(text)
        return text

    def Button(self, parent, identifier=0, label=""):
        return FakeText(label)

    def BoxSizer(self, orientation=0):
        return FakeSizer(orientation)


class FakeResponse:
    """The tiny part of an ``urlopen`` response the download uses."""

    def __init__(self, payload, content_length=None):
        self.payload = payload
        self.position = 0
        self.headers = {}
        if content_length is not None:
            self.headers["Content-Length"] = str(content_length)

    def info(self):
        return self.headers

    def read(self, size=-1):
        if size is None or size < 0:
            size = len(self.payload) - self.position
        chunk = self.payload[self.position:self.position + size]
        self.position += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class FakeHTTP:
    """``urlopen`` replacement that records every URL it was asked for."""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requested = []

    def urlopen(self, request, timeout=None):
        self.requested.append(getattr(request, "full_url", request))
        if self.error is not None:
            raise self.error
        return self.response


class FakeHandler:
    def __init__(self):
        self.installed = []
        self.names = []

    # The installer takes the store entry's name as a second argument, so a
    # package that does not name itself is not installed under the temporary
    # download file's name.
    def install_audio_themePackage(self, path, display_name=None):
        self.installed.append(("theme", os.path.getsize(path)))
        self.names.append(display_name)
        return True

    def install_typing_soundPackage(self, path):
        self.installed.append(("typing", os.path.getsize(path)))
        return True


def build_dialog(http):
    """A fake store dialog whose methods are the real source methods."""
    wx_stub = FakeWx()
    urllib_module = types.SimpleNamespace(
        request=types.SimpleNamespace(
            Request=urllib.request.Request,
            urlopen=http.urlopen,
        ),
        error=urllib.error,
        parse=urllib.parse,
    )
    namespace = support.load_parts(
        STORE,
        functions=STORE_FUNCTIONS,
        constants=STORE_CONSTANTS,
        extra_globals={
            "urllib": urllib_module,
            "hashlib": hashlib,
            "os": os,
            "_": lambda text: text,
        },
    )
    handler = FakeHandler()
    namespace.update({
        "__builtins__": __builtins__,
        "__file__": str(support.ROOT / STORE),
        "__name__": "_extracted_themes_store",
        "wx": wx_stub,
        "urllib": urllib_module,
        "log": support.StubLog(),
        "os": os,
        "tempfile": tempfile,
        "suppress": contextlib.suppress,
        "AudioThemesHandler": handler,
    })
    for name in METHODS:
        extract_method(STORE, DIALOG, name, namespace)

    class FakeStoreDialog:
        _closed = False
        _cancelled = False

        def __init__(self):
            self.statusLabel = FakeLabel()
            self.progressBar = FakeGauge()
            self.downloadBtn = FakeButton()
            self.previewBtn = FakeButton()

    for name in METHODS:
        setattr(FakeStoreDialog, name, namespace[name])
    dialog = FakeStoreDialog()
    dialog.log = namespace["log"]
    return dialog, wx_stub, handler


class TestQuoteUrl(unittest.TestCase):
    """Defect 2: a link with a space can never be fetched as written."""

    def setUp(self):
        namespace = support.load_parts(
            STORE,
            functions=("_quote_url",),
            constants=("_URL_PATH_SAFE", "_URL_QUERY_SAFE"),
            extra_globals={"urllib": types.SimpleNamespace(parse=urllib.parse)},
        )
        self.quote_url = namespace["_quote_url"]

    def test_a_space_in_a_store_link_is_escaped(self):
        for url in (SPACED_PACKAGE_URL, SPACED_PREVIEW_URL):
            with self.subTest(url=url):
                quoted = self.quote_url(url)
                self.assertNotIn(" ", quoted)
                self.assertEqual(quoted, url.replace(" ", "%20"))
                self.assertTrue(quoted.startswith("https://"))

    def test_escaping_is_idempotent_and_keeps_existing_escapes(self):
        once = self.quote_url(SPACED_PACKAGE_URL)
        self.assertEqual(self.quote_url(once), once)
        self.assertEqual(
            self.quote_url("https://example.com/a%20b.atp"),
            "https://example.com/a%20b.atp",
        )
        self.assertEqual(
            self.quote_url("https://example.com/plain.atp"),
            "https://example.com/plain.atp",
        )

    def test_a_link_without_a_host_is_left_alone(self):
        self.assertEqual(self.quote_url("not a url"), "not a url")


class TestDownloadAndInstall(unittest.TestCase):
    """Defect 1: the worker rebound ``_`` and died without telling anyone."""

    URL = "https://example.com/theme.atp"

    def test_a_successful_download_reports_progress_and_installs(self):
        payload = b"x" * 4096
        http = FakeHTTP(FakeResponse(payload, content_length=len(payload)))
        dialog, wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme")

        self.assertEqual(len(http.requested), 1)
        self.assertIn(100, dialog.progressBar.values)
        self.assertEqual(handler.installed, [("theme", len(payload))])
        self.assertEqual(dialog.statusLabel.value, "Installation successful!")
        self.assertTrue(wx_stub.message_boxes)

    def test_a_typing_pack_is_installed_as_a_typing_pack(self):
        payload = b"y" * 512
        http = FakeHTTP(FakeResponse(payload, content_length=len(payload)))
        dialog, _wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "typing_pack")

        self.assertEqual(handler.installed, [("typing", len(payload))])

    def test_a_network_failure_is_spoken_with_the_next_step(self):
        http = FakeHTTP(error=urllib.error.URLError("no route to host"))
        dialog, wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme")

        self.assertEqual(handler.installed, [])
        self.assertEqual(
            dialog.statusLabel.value,
            "Failed to connect to store. Check your internet connection.",
        )
        self.assertIs(dialog.downloadBtn.enabled, True)
        self.assertEqual(dialog.progressBar.value, 0)
        self.assertEqual(len(wx_stub.message_boxes), 1)
        body = wx_stub.message_boxes[0][0]
        self.assertIn("Check your internet connection", body)
        # The next step must name something the user can actually do.
        self.assertIn("Add Audio Theme", body)

    def test_a_broken_link_is_reported_instead_of_hanging(self):
        http = FakeHTTP(error=ValueError("unknown url type"))
        dialog, wx_stub, _handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme")

        self.assertEqual(
            dialog.statusLabel.value,
            "This theme has an invalid download link.",
        )
        self.assertIs(dialog.downloadBtn.enabled, True)
        self.assertEqual(len(wx_stub.message_boxes), 1)

    def test_a_removed_store_entry_is_named_as_removed(self):
        error = urllib.error.HTTPError(self.URL, 404, "Not Found", {}, None)
        http = FakeHTTP(error=error)
        dialog, wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme")

        self.assertEqual(handler.installed, [])
        self.assertEqual(
            dialog.statusLabel.value,
            "This theme is no longer available in the store.",
        )
        self.assertEqual(len(wx_stub.message_boxes), 1)
        self.assertIs(dialog.downloadBtn.enabled, True)

    def test_an_oversized_package_is_reported(self):
        payload = b"z" * 2048
        http = FakeHTTP(FakeResponse(payload, content_length=10 ** 12))
        dialog, wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme")

        self.assertEqual(handler.installed, [])
        self.assertEqual(
            dialog.statusLabel.value,
            "The theme package is larger than the allowed size.",
        )
        self.assertEqual(len(wx_stub.message_boxes), 1)
        self.assertIs(dialog.downloadBtn.enabled, True)

    def test_a_failed_integrity_check_installs_nothing(self):
        payload = b"w" * 256
        http = FakeHTTP(FakeResponse(payload, content_length=len(payload)))
        dialog, wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme", expected_sha256="0" * 64)

        self.assertEqual(handler.installed, [])
        self.assertEqual(
            dialog.statusLabel.value,
            "The downloaded file failed its integrity check.",
        )
        self.assertEqual(len(wx_stub.message_boxes), 1)
        self.assertIs(dialog.downloadBtn.enabled, True)

    def test_a_spaced_store_link_is_escaped_before_the_request(self):
        payload = b"p" * 128
        http = FakeHTTP(FakeResponse(payload, content_length=len(payload)))
        dialog, _wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(SPACED_PACKAGE_URL, "typing_pack")

        self.assertEqual(len(http.requested), 1)
        self.assertNotIn(" ", http.requested[0])
        self.assertEqual(http.requested[0], SPACED_PACKAGE_URL.replace(" ", "%20"))
        self.assertEqual(handler.installed, [("typing", len(payload))])

    def test_a_closed_dialog_is_not_touched(self):
        http = FakeHTTP(error=urllib.error.URLError("gone"))
        dialog, wx_stub, _handler = build_dialog(http)
        dialog._closed = True

        dialog.DownloadAndInstall(self.URL, "theme")

        self.assertEqual(wx_stub.message_boxes, [])
        self.assertIsNone(dialog.statusLabel.value)


class TestStoreEntryHash(unittest.TestCase):
    """Defect 4: every entry in the published index has no sha256.

    The check itself works, but nothing published a hash, so no download was
    ever verified and nothing said so.  The download now says it in the log,
    and the store entry's own name reaches the installer so a package that does
    not name itself is not installed under the temporary file's name.
    """

    URL = "https://example.com/theme.atp"

    def test_a_missing_hash_is_said_in_the_log(self):
        payload = b"x" * 100
        http = FakeHTTP(FakeResponse(payload, content_length=len(payload)))
        dialog, _wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme")

        self.assertEqual([("theme", 100)], handler.installed)
        self.assertTrue(
            any("sha256" in message for _level, message in dialog.log.messages),
            dialog.log.messages,
        )

    def test_a_published_hash_is_still_checked(self):
        payload = b"x" * 100
        http = FakeHTTP(FakeResponse(payload, content_length=len(payload)))
        dialog, _wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme", "ab" * 32)

        self.assertEqual([], handler.installed)

    def test_the_store_name_reaches_the_installer(self):
        payload = b"x" * 10
        http = FakeHTTP(FakeResponse(payload, content_length=len(payload)))
        dialog, _wx_stub, handler = build_dialog(http)

        dialog.DownloadAndInstall(self.URL, "theme", None, "Store Theme")

        self.assertEqual(["Store Theme"], handler.names)


if __name__ == "__main__":
    unittest.main()
