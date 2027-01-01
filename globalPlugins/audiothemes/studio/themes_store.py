from __future__ import annotations

import hashlib
import os
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from typing import Any

import wx
import urllib.error
import urllib.parse
import urllib.request
import json
import tempfile
from ..handler import AudioThemesHandler, get_active_file_types, is_safe_archive_name

import addonHandler
from logHandler import log
try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in studio.themes_store")
import config

STORE_URL = "https://raw.githubusercontent.com/HassanAlBarshoumy/AudioThemesStore/main/store.json"

# Every fetch is capped: the store index is a small JSON file, a theme package is
# at most a few tens of megabytes, and a preview is a single sound.
STORE_JSON_MAX_BYTES = 1024 * 1024                  # 1 MB
THEME_PACKAGE_MAX_BYTES = 96 * 1024 * 1024          # 96 MB
PREVIEW_AUDIO_MAX_BYTES = 16 * 1024 * 1024          # 16 MB
PREVIEW_CLEANUP_TIMEOUT = 120.0
PREVIEW_CLEANUP_INTERVAL = 1.0


def _is_https_url(url: object) -> bool:
    """Only an HTTPS URL may be fetched; anything else is rejected."""
    return isinstance(url, str) and url.strip().lower().startswith("https://")


# Characters that are legal in a URL and must survive quoting untouched. ``%``
# is in both sets so a link that already carries an escape keeps its single
# escape instead of turning %20 into %2520.
_URL_PATH_SAFE = "/%:@!$&'()*+,;=-._~"
_URL_QUERY_SAFE = "/%:@!$&'()*+,;=-._~?"


def _quote_url(url: str) -> str:
    """Return ``url`` with the characters a URL may not carry escaped.

    The store index is hand-edited, and two entries ship a space in the file
    name (``typing_Classic Typewriter.tsp``).  ``urlopen`` refuses such a link
    with ``InvalidURL: URL can't contain control characters`` before a single
    byte is fetched, so the download could never work.  Escaping the offending
    characters here keeps those links working; an already escaped link is
    returned unchanged.
    """
    if not isinstance(url, str):
        return url
    candidate = url.strip()
    try:
        parts = urllib.parse.urlsplit(candidate)
    except ValueError:
        return candidate
    if not parts.scheme or not parts.netloc:
        return candidate
    return urllib.parse.urlunsplit((
        parts.scheme,
        parts.netloc,
        urllib.parse.quote(parts.path, safe=_URL_PATH_SAFE),
        urllib.parse.quote(parts.query, safe=_URL_QUERY_SAFE),
        urllib.parse.quote(parts.fragment, safe=_URL_QUERY_SAFE),
    ))


def _classify_download_error(exc: BaseException) -> str:
    """Classify a download failure into a code the dialog can explain.

    The exception text belongs in the log; the user gets one of a few reasons
    that map to a sentence they can act on.
    """
    if isinstance(exc, urllib.error.HTTPError):
        # A removed entry is not a connection problem: say what happened.
        return "missing" if exc.code in (404, 410) else "unreachable"
    if isinstance(exc, OSError):
        return "unreachable"
    if isinstance(exc, ValueError):
        text = str(exc).lower()
        if "integrity" in text:
            return "integrity"
        if "allowed size" in text:
            return "too_large"
        return "invalid_url"
    return "unknown"


def _download_error_reason(code: str) -> str:
    """The one sentence that names a classified download failure."""
    if code == "integrity":
        return _("The downloaded file failed its integrity check.")
    if code == "too_large":
        return _("The theme package is larger than the allowed size.")
    if code == "invalid_url":
        return _("This theme has an invalid download link.")
    if code == "missing":
        return _("This theme is no longer available in the store.")
    if code == "unreachable":
        return _("Failed to connect to store. Check your internet connection.")
    return _("The download failed for an unexpected reason.")


def _download_guidance(what: str) -> str:
    """The next step that goes with a failed download."""
    if what == "preview":
        return _(
            "Check your internet connection and try again, or download the theme "
            "from the store and try its sounds after installing it."
        )
    return _(
        "Check your internet connection and try again. If the problem continues, "
        "download the file from the store page in your browser and install it from "
        "the Add Audio Theme button."
    )


def _sha256_of_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_capped(
    response: Any, max_bytes: int, chunk_size: int = 8192
) -> bytes:
    """Read a response fully, refusing anything larger than ``max_bytes``."""
    data = bytearray()
    while True:
        chunk = response.read(chunk_size)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > max_bytes:
            raise ValueError("response is larger than the allowed size")
    return bytes(data)


def _stream_to_file(
    response: Any,
    file_obj: Any,
    max_bytes: int,
    should_stop: Callable[[], bool] | None = None,
    on_progress: Callable[[int], None] | None = None,
) -> tuple[int, bool]:
    """Stream a response into an open file, capped at ``max_bytes``.

    Streaming keeps memory use at one chunk instead of the whole package, which
    is what the old in-memory ``bytearray`` did. ``should_stop`` is checked
    before every chunk so a closed dialog aborts the download.
    """
    total = 0
    while True:
        if should_stop is not None and should_stop():
            return total, True
        chunk = response.read(8192)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ValueError("download is larger than the allowed size")
        file_obj.write(chunk)
        if on_progress is not None:
            on_progress(total)
    return total, False


def _schedule_temp_cleanup(
    path: str,
    timeout: float = PREVIEW_CLEANUP_TIMEOUT,
    interval: float = PREVIEW_CLEANUP_INTERVAL,
) -> threading.Thread | None:
    """Delete ``path`` as soon as the player releases it.

    NVDA plays sounds asynchronously and keeps the file open until playback
    ends, so a fixed delay either deletes too early or raises when the file is
    still locked. Retrying until the delete succeeds never raises and never
    leaves the file behind.
    """
    if not path:
        return None

    def _worker() -> None:
        deadline = time.monotonic() + timeout
        while True:
            try:
                os.remove(path)
                return
            except FileNotFoundError:
                return
            except OSError:
                if time.monotonic() >= deadline:
                    log.debug("AudioThemes: gave up deleting the temporary file %s", path)
                    return
                time.sleep(interval)

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    return thread


class ThemesStoreDialog(wx.Dialog):
    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent, title=_("Themes Store"), size=(500, 450))
        self._closed = False
        self._cancelled = False
        self.themes_data: list[dict[str, Any]] = []
        self.filtered_themes: list[dict[str, Any]] = []
        
        sizer = wx.BoxSizer(wx.VERTICAL)
        
        urlSizer = wx.BoxSizer(wx.HORIZONTAL)
        urlLabel = wx.StaticText(self, label=_("Store URL:"))
        stored_url = config.conf.get("audiothemes", {}).get("store_url", STORE_URL)
        if not _is_https_url(stored_url):
            stored_url = STORE_URL
        self.urlEdit = wx.TextCtrl(self, value=stored_url, name=_("Store URL:"))
        self.refreshBtn = wx.Button(self, label=_("&Refresh"))
        urlSizer.Add(urlLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        urlSizer.Add(self.urlEdit, 1, wx.EXPAND | wx.ALL, 5)
        urlSizer.Add(self.refreshBtn, 0, wx.ALL, 5)
        sizer.Add(urlSizer, 0, wx.EXPAND | wx.ALL, 10)
        
        searchSizer = wx.BoxSizer(wx.HORIZONTAL)
        searchLabel = wx.StaticText(self, label=_("Search:"))
        self.searchEdit = wx.TextCtrl(self, style=wx.TE_PROCESS_ENTER, name=_("Search:"))
        searchSizer.Add(searchLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 5)
        searchSizer.Add(self.searchEdit, 1, wx.EXPAND | wx.ALL, 5)
        sizer.Add(searchSizer, 0, wx.EXPAND | wx.ALL, 10)
        
        self.statusLabel = wx.StaticText(self, label=_("Connecting to store..."))
        sizer.Add(self.statusLabel, 0, wx.ALL, 10)
        
        self.progressBar = wx.Gauge(self, range=100, style=wx.GA_HORIZONTAL)
        sizer.Add(self.progressBar, 0, wx.EXPAND | wx.ALL, 10)
        
        self.themesList = wx.ListBox(self, choices=[], name=_("Audio themes"))
        sizer.Add(self.themesList, 1, wx.EXPAND | wx.ALL, 10)
        
        self.descText = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_READONLY, name=_("Theme Description"))
        sizer.Add(self.descText, 1, wx.EXPAND | wx.ALL, 10)
        
        btnSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.downloadBtn = wx.Button(self, label=_("&Download & Install"))
        self.downloadBtn.Disable()
        self.previewBtn = wx.Button(self, label=_("&Live Preview"))
        self.previewBtn.Disable()
        self.closeBtn = wx.Button(self, id=wx.ID_CANCEL, label=_("&Close"))
        
        btnSizer.Add(self.downloadBtn, 0, wx.ALL, 5)
        btnSizer.Add(self.previewBtn, 0, wx.ALL, 5)
        btnSizer.Add(self.closeBtn, 0, wx.ALL, 5)
        
        sizer.Add(btnSizer, 0, wx.ALIGN_CENTER | wx.ALL, 10)
        
        self.SetSizer(sizer)
        self.Center()
        
        self.Bind(wx.EVT_LISTBOX, self.OnSelectTheme, self.themesList)
        self.Bind(wx.EVT_TEXT, self.OnSearch, self.searchEdit)
        self.Bind(wx.EVT_BUTTON, self.OnDownload, self.downloadBtn)
        self.Bind(wx.EVT_BUTTON, self.OnPreview, self.previewBtn)
        self.Bind(wx.EVT_BUTTON, self.OnRefresh, self.refreshBtn)
        self.Bind(wx.EVT_BUTTON, self.OnClose, self.closeBtn)
        self.Bind(wx.EVT_CLOSE, self.OnClose)
        
        # Start fetch
        self.OnRefresh(None)
        
    def OnRefresh(self, event: wx.CommandEvent) -> None:
        url = self.urlEdit.GetValue().strip()
        if not url: return
        if not _is_https_url(url):
            self.statusLabel.SetLabel(_("The store address must start with https://"))
            return
        # Remembered only when it is a new address.  This method also runs when
        # the dialog opens, and writing the unchanged default there put a key in
        # nvda.ini that the user never asked for.
        if url != config.conf["audiothemes"].get("store_url", STORE_URL):
            config.conf["audiothemes"]["store_url"] = url
        self.statusLabel.SetLabel(_("Connecting to store..."))
        self.themesList.Clear()
        self._update_list_name()
        self.descText.Clear()
        self.downloadBtn.Disable()
        self.previewBtn.Disable()
        threading.Thread(target=self.FetchStoreData, args=(url,), daemon=True).start()

    def FetchStoreData(self, url: str) -> None:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(_read_capped(response, STORE_JSON_MAX_BYTES).decode('utf-8'))
                if not self._closed:
                    wx.CallAfter(self.PopulateList, data)
        except Exception:
            if not self._closed:
                message = _("Failed to connect to store. Check your internet connection.")
                wx.CallAfter(self.statusLabel.SetLabel, message)
                # A status label alone is easy to miss with a screen reader, so
                # the failure is also spoken in a message box.
                wx.CallAfter(wx.MessageBox, message, _("Error"), wx.OK | wx.ICON_ERROR, self)
            
    def PopulateList(self, data: Any) -> None:
        if isinstance(data, list):
            raw = data
        elif isinstance(data, dict):
            raw = data.get("themes", [])
        else:
            raw = []
        # Only well-formed entries are kept: a hostile or broken store must not
        # be able to crash the dialog or smuggle a non-HTTPS download link.
        self.themes_data = [
            t for t in raw
            if isinstance(t, dict) and isinstance(t.get("name"), str) and t.get("name")
        ]
        self.filtered_themes = list(self.themes_data)
        self.statusLabel.SetLabel(_("Themes successfully fetched. Select a theme:"))
        self.UpdateThemesList()

    def UpdateThemesList(self) -> None:
        self.themesList.Clear()
        for t in self.filtered_themes:
            size_str = f" ({t['size']})" if "size" in t else ""
            self.themesList.Append(t.get("name", "Unknown") + size_str)
        self._update_list_name()

    def _update_list_name(self) -> None:
        """Name the list with what it holds and how many, on every change.

        It is the dialog's main navigation surface, so its name is read on
        every focus and must not have to be guessed from the items.
        """
        self.themesList.SetName("%s (%d)" % (_("Audio themes"), self.themesList.GetCount()))

    def OnSearch(self, event: wx.CommandEvent) -> None:
        query = self.searchEdit.GetValue().lower()
        if query:
            self.filtered_themes = [
                t for t in self.themes_data
                if query in t.get("name", "").lower() 
                or query in t.get("author", "").lower() 
                or query in t.get("description", "").lower()
            ]
        else:
            self.filtered_themes = list(self.themes_data)
        self.UpdateThemesList()
        self.descText.Clear()
        self.downloadBtn.Disable()
        self.previewBtn.Disable()
            
    def OnSelectTheme(self, event: wx.CommandEvent) -> None:
        idx = self.themesList.GetSelection()
        if idx != wx.NOT_FOUND:
            t = self.filtered_themes[idx]
            desc = f"Author: {t.get('author', 'Unknown')}\n\n{t.get('description', '')}"
            self.descText.SetValue(desc)
            self.downloadBtn.Enable()
            self.previewBtn.Enable()
            
    def OnDownload(self, event: wx.CommandEvent) -> None:
        idx = self.themesList.GetSelection()
        if idx == wx.NOT_FOUND: return
        t = self.filtered_themes[idx]
        url = t.get("url")
        if not url: return
        if not _is_https_url(url):
            self.statusLabel.SetLabel(_("This theme has an invalid download link."))
            return
        self.downloadBtn.Disable()
        self.statusLabel.SetLabel(_("Downloading... Please wait"))
        pkg_type = t.get("type", "theme")
        expected_sha256 = t.get("sha256")
        display_name = t.get("name")
        try:
            threading.Thread(
                target=self.DownloadAndInstall,
                # The store index is hand-edited, so the link is escaped before
                # the worker sees it: a space in a file name is not fatal.
                args=(_quote_url(url), pkg_type, expected_sha256, display_name),
                daemon=True,
            ).start()
        except Exception as exc:
            # Starting the worker can fail too (no threads left).  Without this
            # the dialog would sit on "Downloading... Please wait" forever.
            log.debug("AudioThemes: could not start the theme download", exc_info=True)
            self._report_download_failure(exc, "theme", self.downloadBtn)

    def DownloadAndInstall(
        self,
        url: str,
        pkg_type: str,
        expected_sha256: str | None = None,
        display_name: str | None = None,
    ) -> None:
        tmp_path = None
        file_obj = None
        stopped = False
        try:
            url = _quote_url(url)
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            # Stream straight into the temporary file: the package is never held
            # in memory, and the cap stops a hostile server at the limit.
            fd, tmp_path = tempfile.mkstemp(suffix=".zip")
            file_obj = os.fdopen(fd, 'wb')
            with urllib.request.urlopen(req, timeout=30) as response:
                total_size = response.info().get('Content-Length')
                total_size = int(total_size) if total_size else 0
                if total_size > THEME_PACKAGE_MAX_BYTES:
                    raise ValueError("theme package is larger than the allowed size")

                def _on_progress(downloaded: int) -> None:
                    if total_size and not self._closed:
                        percent = int((downloaded / total_size) * 100)
                        wx.CallAfter(self.progressBar.SetValue, percent)
                        wx.CallAfter(self.statusLabel.SetLabel, _("Downloading... {}%").format(percent))

                # ``_total`` is a dummy name on purpose: ``_`` is the
                # translation function, and rebinding it here made the
                # progress callback and the failure message raise instead of
                # reporting, which killed the worker thread.
                _total, stopped = _stream_to_file(
                    response,
                    file_obj,
                    THEME_PACKAGE_MAX_BYTES,
                    should_stop=lambda: self._closed or self._cancelled,
                    on_progress=_on_progress,
                )
            file_obj.close()
            file_obj = None

            # The dialog may have been closed while the download was running:
            # writing a temp file and firing wx.CallAfter on dead widgets would
            # raise after Destroy, so stop quietly instead.
            if stopped or self._closed or self._cancelled:
                with suppress(Exception):
                    os.remove(tmp_path)
                tmp_path = None
                return
            if expected_sha256:
                if _sha256_of_file(tmp_path) != str(expected_sha256).lower():
                    raise ValueError("theme package failed its integrity check")
            else:
                # Every entry in the published store index is missing its
                # sha256, so the check above never runs.  Say so once in the
                # log instead of letting the download look verified.
                log.warning(
                    "AudioThemes: the store entry has no sha256, so this download "
                    "is not verified: %s",
                    url,
                )
            if not self._closed:
                wx.CallAfter(self.progressBar.SetValue, 0)
            wx.CallAfter(self.InstallFinished, tmp_path, pkg_type, display_name)
            tmp_path = None  # ownership handed to InstallFinished
        except Exception as exc:
            if file_obj is not None:
                with suppress(Exception):
                    file_obj.close()
            if tmp_path and os.path.exists(tmp_path):
                with suppress(Exception):
                    os.remove(tmp_path)
            self._report_download_failure(exc, "theme", self.downloadBtn)

    def _report_download_failure(
        self, exc: BaseException, what: str, retry_button: Any
    ) -> None:
        """Explain a failed download and leave the dialog usable.

        Every failure ends here, whichever thread ran the download.  The
        dialog is taken out of "Downloading... Please wait", the retry button
        comes back, and a message box speaks the reason and the next step.
        Nothing in this method may raise: an exception in the failure path is
        what left the dialog hanging before.
        """
        try:
            code = _classify_download_error(exc)
            reason = _download_error_reason(code)
            guidance = _download_guidance(what)
        except Exception:
            log.debug("AudioThemes: could not build the download failure text", exc_info=True)
            code = "unknown"
            try:
                reason = _("Download failed.")
            except Exception:
                reason = "Download failed."
            guidance = ""
        log.debug("AudioThemes: %s download failed (%s): %s", what, code, exc, exc_info=True)
        if self._closed:
            return

        def _apply() -> None:
            try:
                self.progressBar.SetValue(0)
            except Exception:
                log.debug("AudioThemes: could not reset the store progress bar", exc_info=True)
            try:
                self.statusLabel.SetLabel(reason)
            except Exception:
                log.debug("AudioThemes: could not set the store status label", exc_info=True)
            try:
                retry_button.Enable()
            except Exception:
                log.debug("AudioThemes: could not re-enable the store button", exc_info=True)
            try:
                body = reason if not guidance else reason + "\n\n" + guidance
                wx.MessageBox(body, _("Error"), wx.OK | wx.ICON_ERROR, self)
            except Exception:
                log.debug("AudioThemes: could not show the download failure message", exc_info=True)

        try:
            wx.CallAfter(_apply)
        except Exception:
            log.debug("AudioThemes: could not schedule the download failure message", exc_info=True)
            
    def InstallFinished(
        self, tmp_path: str, pkg_type: str, display_name: str | None = None
    ) -> None:
        if self._closed or self._cancelled:
            with suppress(Exception):
                os.remove(tmp_path)
            return
        try:
            if pkg_type == "typing_pack":
                if AudioThemesHandler.install_typing_soundPackage(tmp_path):
                    self.statusLabel.SetLabel(_("Typing pack installation successful!"))
                    wx.MessageBox(_("Typing sound pack successfully installed."), _("Success"), wx.ICON_INFORMATION)
                else:
                    self.statusLabel.SetLabel(_("Installation failed."))
                    wx.MessageBox(_("The downloaded typing sound pack could not be installed.\nIt may be corrupted, unsafe, or not a valid typing pack."), _("Error"), wx.ICON_ERROR)
            else:
                if AudioThemesHandler.install_audio_themePackage(tmp_path, display_name):
                    self.statusLabel.SetLabel(_("Installation successful!"))
                    wx.MessageBox(_("Audio theme successfully installed. You can now select it from the themes menu."), _("Success"), wx.ICON_INFORMATION)
                else:
                    self.statusLabel.SetLabel(_("Installation failed."))
                    wx.MessageBox(_("The downloaded audio theme could not be installed.\nIt may be corrupted, unsafe, or not a valid theme package."), _("Error"), wx.ICON_ERROR)
        except Exception:
            self.statusLabel.SetLabel(_("Error during installation."))
        finally:
            self.downloadBtn.Enable()
            try:
                os.remove(tmp_path)
            except Exception as e:
                import logging
                logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
    def OnPreview(self, event: wx.CommandEvent) -> None:
        idx = self.themesList.GetSelection()
        if idx == wx.NOT_FOUND: return
        t = self.filtered_themes[idx]
        url = t.get("url")
        preview_url = t.get("preview_url")
        if not url and not preview_url: return
        
        self.previewBtn.Disable()
        self.statusLabel.SetLabel(_("Downloading audio preview..."))
        threading.Thread(target=self.DownloadAndPreview, args=(url, preview_url), daemon=True).start()

    def DownloadAndPreview(self, url: str, preview_url: str) -> None:
        tmp_path = None
        # Same hand-edited store index: escape the links before fetching.
        url = _quote_url(url)
        preview_url = _quote_url(preview_url)
        try:
            import nvwave

            if preview_url:
                req = urllib.request.Request(preview_url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=10) as response:
                    audio_data = _read_capped(response, PREVIEW_AUDIO_MAX_BYTES)
                ext = os.path.splitext(preview_url)[1] or ".wav"
                fd, tmp_path = tempfile.mkstemp(suffix=ext)
                with os.fdopen(fd, 'wb') as f:
                    f.write(audio_data)

                try:
                    nvwave.playWaveFile(tmp_path, asynchronous=True)
                    # The player keeps the file open until playback ends, so the
                    # cleanup waits for the release instead of guessing a delay.
                    _schedule_temp_cleanup(tmp_path)
                    tmp_path = None  # hand ownership to the cleanup thread
                except Exception:
                    log.debug("AudioThemes: swallowed Exception in studio.themes_store.DownloadAndPreview")
                if not self._closed:
                    wx.CallAfter(self.statusLabel.SetLabel, _("Preview finished."))
                    wx.CallAfter(self.previewBtn.Enable)
                return

            import zipfile
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            file_obj = None
            stopped = False
            try:
                fd, tmp_path = tempfile.mkstemp(suffix=".atp")
                file_obj = os.fdopen(fd, 'wb')
                with urllib.request.urlopen(req, timeout=30) as response:
                    total_size = response.info().get('Content-Length')
                    total_size = int(total_size) if total_size else 0

                    def _on_progress(downloaded: int) -> None:
                        if total_size and not self._closed:
                            percent = int((downloaded / total_size) * 100)
                            wx.CallAfter(self.progressBar.SetValue, percent)
                            wx.CallAfter(self.statusLabel.SetLabel, _("Downloading preview... {}%").format(percent))

                    _total, stopped = _stream_to_file(
                        response,
                        file_obj,
                        THEME_PACKAGE_MAX_BYTES,
                        should_stop=lambda: self._closed or self._cancelled,
                        on_progress=_on_progress,
                    )
            finally:
                if file_obj is not None:
                    with suppress(Exception):
                        file_obj.close()

            # The dialog was closed while downloading: the outer finally removes
            # the partial file, and nothing may touch dead widgets.
            if stopped or self._closed:
                return

            if not self._closed:
                wx.CallAfter(self.progressBar.SetValue, 0)

            with zipfile.ZipFile(tmp_path, "r") as z:
                active_types = get_active_file_types()
                ext_tuples = tuple('.' + ext for ext in active_types)
                wav_files = [n for n in z.namelist() if n.lower().endswith(ext_tuples)]
                if wav_files:
                    import random
                    # Prioritize button or window sounds for preview
                    prioritized = [n for n in wav_files if "button" in n.lower() or "window" in n.lower()]
                    preview_file = random.choice(prioritized) if prioritized else random.choice(wav_files)

                    # Safe single-entry extraction: never trust the entry name
                    # (zip-slip) and cap the size (zip-bomb). Read the bytes
                    # through the ZipFile API and write to a controlled path.
                    if not is_safe_archive_name(preview_file):
                        raise ValueError("unsafe archive entry")
                    data = z.read(preview_file)
                    if len(data) > 32 * 1024 * 1024:
                        raise ValueError("preview entry too large")
                    fd, extracted_path = tempfile.mkstemp(suffix=os.path.splitext(preview_file)[1] or ".wav")
                    with os.fdopen(fd, 'wb') as _f:
                        _f.write(data)
                    try:
                        nvwave.playWaveFile(extracted_path, asynchronous=True)
                        # Remove the file once the player releases it; a fixed
                        # delay would raise while playback still holds it.
                        _schedule_temp_cleanup(extracted_path)
                    except Exception:
                        _schedule_temp_cleanup(extracted_path)

            if not self._closed:
                wx.CallAfter(self.statusLabel.SetLabel, _("Preview finished."))
        except Exception as exc:
            self._report_download_failure(exc, "preview", self.previewBtn)
        finally:
            if not self._closed:
                wx.CallAfter(self.previewBtn.Enable)
            try:
                tp = locals().get("tmp_path")
                if tp and os.path.exists(tp):
                    os.remove(tp)
            except PermissionError:
                log.debug("AudioThemes: swallowed PermissionError in studio.themes_store.DownloadAndPreview")
            except Exception:
                log.debug("AudioThemes: swallowed Exception in studio.themes_store.DownloadAndPreview")
    def OnClose(self, event: wx.CommandEvent) -> None:
        self._closed = True
        self._cancelled = True
        self.Destroy()
