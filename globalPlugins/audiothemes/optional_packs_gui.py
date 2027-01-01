# -*- coding: UTF-8 -*-
"""The Optional sounds dialog: download a pack, in the quality you choose.

The dialog is written for a screen reader user first: every state change is
spoken, the list items read out their own size and state, the quality list
reads out the total size of each choice, and a running download announces
progress at four points instead of on every chunk. A progress bar is present
for sighted and braille users, but nothing depends on seeing it.
"""

from __future__ import annotations

import os
import threading
import traceback
from typing import Any

import addonHandler
import ui
import wx
from logHandler import log

from . import optional_packs as packs

try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in optional_packs_gui")


def _error_text(code: str, detail: str = "") -> str:
    """The sentence spoken for a failed download, never a raw error code."""
    if code == "not_published":
        # Translators: a pack or the pack list has not been published yet
        return _("This pack is not available for download yet.")
    if code == "invalid_url":
        # Translators: the download link is not an https address
        return _("The download address is not valid.")
    if code == "unreachable":
        # Translators: the download could not reach the server
        return _("Could not reach the download server. Check your internet connection and try again.")
    if code == "too_large":
        # Translators: the download is bigger than the allowed size
        return _("The download is larger than the allowed size.")
    if code == "checksum":
        # Translators: the downloaded file does not match its published checksum
        return _("The downloaded file is damaged. Nothing was changed; try again.")
    if code == "extract":
        # Translators: the downloaded archive could not be unpacked
        return _("The downloaded pack could not be unpacked. Nothing was changed.")
    if code == "busy":
        # Translators: the pack cannot be removed because it is in use
        return _("This pack is in use, so it cannot be removed now.")
    # Translators: an unexpected download failure
    return _("The download failed for an unexpected reason.")


class OptionalPacksDialog(wx.Dialog):
    def __init__(self, parent: Any, defer_quality_save: bool = False) -> None:
        super().__init__(parent, title=_("Optional sounds"))
        # The chosen quality is held here and written when the dialog closes.
        # A caller that has its own Cancel button (the settings panel) asks for
        # the write to wait until its own OK, so its Cancel can drop it.
        self._defer_quality_save = defer_quality_save
        self.chosen_quality = packs.global_quality()
        self._closed = False
        self._cancelled = False
        self._busy = False
        self._manifest: dict[str, Any] | None = None
        self._manifest_error: str | None = None
        self._manifest_pending = True
        self._packs = packs.catalog()

        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        qualitySizer = wx.BoxSizer(wx.HORIZONTAL)
        qualityLabel = wx.StaticText(panel, -1, _("&Quality:"))
        self.qualityChoice = wx.Choice(
            panel,
            -1,
            choices=[packs.quality_label(quality) for quality in packs.QUALITIES],
            name=_("Quality"),
        )
        qualitySizer.Add(qualityLabel, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        qualitySizer.Add(self.qualityChoice, 1, wx.EXPAND)
        sizer.Add(qualitySizer, 0, wx.EXPAND | wx.ALL, 10)

        self.packsList = wx.ListBox(panel, -1, choices=[], name=_("Optional sounds"))
        sizer.Add(self.packsList, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.statusText = wx.StaticText(panel, -1, "")
        sizer.Add(self.statusText, 0, wx.EXPAND | wx.ALL, 10)

        self.progressBar = wx.Gauge(panel, range=100, style=wx.GA_HORIZONTAL)
        sizer.Add(self.progressBar, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        buttonSizer = wx.BoxSizer(wx.HORIZONTAL)
        self.downloadBtn = wx.Button(panel, -1, _("&Download"))
        self.removeBtn = wx.Button(panel, -1, _("&Remove"))
        self.closeBtn = wx.Button(panel, id=wx.ID_CANCEL, label=_("&Close"))
        buttonSizer.Add(self.downloadBtn, 0, wx.ALL, 5)
        buttonSizer.Add(self.removeBtn, 0, wx.ALL, 5)
        buttonSizer.Add(self.closeBtn, 0, wx.ALL, 5)
        sizer.Add(buttonSizer, 0, wx.ALIGN_CENTER)

        panel.SetSizer(sizer)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.SetMinSize((520, 380))

        self.Bind(wx.EVT_BUTTON, self.onDownload, self.downloadBtn)
        self.Bind(wx.EVT_BUTTON, self.onRemove, self.removeBtn)
        self.Bind(wx.EVT_BUTTON, self.onClose, self.closeBtn)
        self.Bind(wx.EVT_CHOICE, self.onQualityChanged, self.qualityChoice)
        self.Bind(wx.EVT_LISTBOX, self.onSelectionChanged, self.packsList)
        self.Bind(wx.EVT_CHAR_HOOK, self.onCharHook)

        current = packs.global_quality()
        self.qualityChoice.SetSelection(packs.QUALITIES.index(current))
        self.refreshList()
        self.refreshButtons()
        wx.CallAfter(self._announceOpening)

    # --- state ------------------------------------------------------------

    def _selected_pack_id(self) -> str | None:
        index = self.packsList.GetSelection()
        if index < 0 or index >= len(self._packs):
            return None
        return self._packs[index]["id"]

    def _selected_quality(self) -> str:
        index = self.qualityChoice.GetSelection()
        if index < 0:
            return packs.global_quality()
        return packs.QUALITIES[index]

    def _item_label(self, pack: dict[str, Any]) -> str:
        pack_id = pack["id"]
        state = packs.installed(pack_id)
        if state is None:
            # Translators: a pack that is not downloaded yet, with its size on disk once installed
            status = _("not downloaded, %s on disk when installed") % packs.format_size(
                packs.catalog_bytes(pack, self._selected_quality())
            )
        else:
            quality = state.get("quality")
            quality_text = (
                packs.quality_label(quality) if quality else _("unknown quality")
            )
            # Translators: a downloaded pack, its quality and its size on disk
            status = _("installed, %s, %s on disk") % (
                quality_text,
                packs.format_size(state.get("bytes")),
            )
        return "%s: %s" % (packs.pack_name(pack_id), status)

    def refreshList(self) -> None:
        index = self.packsList.GetSelection()
        labels = [self._item_label(pack) for pack in self._packs]
        self.packsList.Set(labels)
        if labels:
            self.packsList.SetSelection(max(0, min(index, len(labels) - 1)))
        if not labels:
            self.packsList.Set([_("No optional sounds are available.")])

    def refreshButtons(self) -> None:
        pack_id = self._selected_pack_id()
        state = packs.installed(pack_id) if pack_id else None
        quality = self._selected_quality()
        if state is None:
            self.downloadBtn.SetLabel(_("&Download"))
        elif state.get("quality") != quality:
            self.downloadBtn.SetLabel(_("&Replace with this quality"))
        else:
            self.downloadBtn.SetLabel(_("&Reinstall"))
        self.downloadBtn.Enable(not self._busy and bool(pack_id))
        self.removeBtn.Enable(not self._busy and state is not None)
        self.qualityChoice.Enable(not self._busy)
        self.packsList.Enable(not self._busy)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.refreshButtons()
        if busy:
            # While a download runs the same button stops it, so a keyboard
            # user never has to hunt for a second control.
            self.downloadBtn.SetLabel(_("&Cancel"))
            self.downloadBtn.Enable(True)

    # --- speech -----------------------------------------------------------

    def _announceOpening(self) -> None:
        missing = sum(1 for pack in self._packs if packs.installed(pack["id"]) is None)
        # Translators: spoken summary when the optional sounds dialog opens
        message = _(
            "Optional sounds. %(count)s packs can be downloaded, %(missing)s of them are not downloaded yet. Selected quality: %(quality)s."
        ) % {
            "count": len(self._packs),
            "missing": missing,
            "quality": packs.quality_label(self._selected_quality()),
        }
        ui.message(message)
        self.packsList.SetFocus()

    def _speak_quality_total(self) -> None:
        quality = self._selected_quality()
        total = packs.total_disk_bytes(quality)
        # Translators: spoken total size of every optional pack at the chosen quality
        ui.message(
            _("%(quality)s: %(size)s on disk for every pack.") %
            {"quality": packs.quality_label(quality), "size": packs.format_size(total)}
        )

    # --- events -----------------------------------------------------------

    def onQualityChanged(self, event: Any) -> None:
        quality = self._selected_quality()
        # Held, not saved: see _defer_quality_save.  The list and the buttons
        # below already read the choice, so the sizes follow it at once.
        self.chosen_quality = quality
        self.refreshList()
        self.refreshButtons()
        self._speak_quality_total()

    def onSelectionChanged(self, event: Any) -> None:
        pack_id = self._selected_pack_id()
        if pack_id:
            summary = packs.pack_summary(pack_id)
            if summary:
                ui.message("%s. %s" % (packs.pack_name(pack_id), summary))
        self.refreshButtons()

    def onCharHook(self, event: Any) -> None:
        if event.GetKeyCode() == wx.WXK_ESCAPE and self._busy:
            self.onCancelDownload(event)
            return
        event.Skip()

    def onClose(self, event: Any) -> None:
        if self._busy:
            self._cancelled = True
        if not self._defer_quality_save:
            try:
                packs.set_global_quality(self.chosen_quality)
            except Exception:
                log.debug("AudioThemes: could not save the optional quality", exc_info=True)
        self._closed = True
        self.Destroy()

    def onCancelDownload(self, event: Any) -> None:
        if not self._busy:
            return
        self._cancelled = True
        # Translators: spoken while a download is being stopped
        ui.message(_("Cancelling the download."))

    def onRemove(self, event: Any) -> None:
        pack_id = self._selected_pack_id()
        if not pack_id:
            return
        try:
            packs.remove(pack_id)
        except packs.PackError as error:
            ui.message(_error_text(error.code, error.detail))
            return
        except Exception:
            log.error("AudioThemes: could not remove the pack", exc_info=True)
            ui.message(_error_text("unknown"))
            return
        # Translators: spoken after a downloaded pack was deleted
        ui.message(_("%s was removed.") % packs.pack_name(pack_id))
        self.refreshList()
        self.refreshButtons()

    def onDownload(self, event: Any) -> None:
        if self._busy:
            self.onCancelDownload(event)
            return
        pack_id = self._selected_pack_id()
        if not pack_id:
            return
        quality = self._selected_quality()
        state = packs.installed(pack_id)
        name = packs.pack_name(pack_id)
        # A folder that this dialog did not install (a theme the user made or
        # edited, a pack without its marker) is replaced only after a question:
        # the install used to delete it silently.  The quality question only
        # makes sense for a pack this dialog installed, because only then is
        # the old quality known.
        old_quality = state.get("quality") if state is not None else None
        managed = old_quality is not None
        allow_replace = managed
        if managed and old_quality != quality:
            # Translators: confirmation before replacing a pack with another quality
            answer = wx.MessageBox(
                _(
                    "%(name)s is installed at %(old)s quality and takes %(oldsize)s on disk. "
                    "Downloading %(new)s replaces it and takes %(newsize)s on disk. Continue?"
                )
                % {
                    "name": name,
                    "old": packs.quality_label(old_quality or ""),
                    "oldsize": packs.format_size((state or {}).get("bytes")),
                    "new": packs.quality_label(quality),
                    "newsize": packs.format_size(packs.catalog_bytes(
                        packs.pack_entry(pack_id) or {}, quality
                    )),
                },
                _("Change the quality"),
                style=wx.YES_NO | wx.ICON_QUESTION,
                parent=self,
            )
            if answer != wx.YES:
                return
        elif not managed:
            target = packs.install_path(pack_id)
            if target and os.path.isdir(target):
                answer = wx.MessageBox(
                    _("{name} is already installed. Replacing it removes the installed copy. Continue?").format(
                        name=name
                    ),
                    _("Replace installed item?"),
                    style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
                    parent=self,
                )
                if answer != wx.YES:
                    return
                allow_replace = True
        self._cancelled = False
        self._set_busy(True)
        self.progressBar.SetValue(0)
        self.statusText.SetLabel(_("Downloading..."))
        # Translators: spoken when a download starts
        ui.message(_("Downloading %s.") % name)
        threading.Thread(
            target=self._download_worker,
            args=(pack_id, quality, allow_replace),
            name="AudioThemesPackDownload",
            daemon=True,
        ).start()

    def _download_worker(self, pack_id: str, quality: str, allow_replace: bool = False) -> None:
        announced = set()

        def on_progress(downloaded: int, expected: int) -> None:
            if expected <= 0:
                return
            percent = int(downloaded * 100 / expected)
            for mark in (25, 50, 75):
                if percent >= mark and mark not in announced:
                    announced.add(mark)
                    wx.CallAfter(self._progress, percent, mark)

        def on_stage(stage: str) -> None:
            if stage == "install":
                wx.CallAfter(self._stage, stage)

        try:
            state = packs.download(
                pack_id,
                quality,
                should_stop=lambda: self._cancelled or self._closed,
                on_progress=on_progress,
                on_stage=on_stage,
                allow_replace=allow_replace,
            )
        except packs.PackError as error:
            wx.CallAfter(self._failed, pack_id, error.code, error.detail)
            return
        except Exception:
            log.error("AudioThemes: unexpected pack download failure", exc_info=True)
            wx.CallAfter(self._failed, pack_id, "unknown", traceback.format_exc())
            return
        wx.CallAfter(self._succeeded, pack_id, state)

    def _progress(self, percent: int, mark: int) -> None:
        if self._closed:
            return
        self.progressBar.SetValue(percent)
        # Translators: spoken download progress
        ui.message(_("%s percent") % mark)

    def _stage(self, stage: str) -> None:
        if self._closed:
            return
        self.statusText.SetLabel(_("Installing..."))
        self.progressBar.SetValue(100)
        # Translators: spoken while an unpacked pack is being installed
        ui.message(_("Installing..."))

    def _succeeded(self, pack_id: str, state: dict[str, Any]) -> None:
        if self._closed:
            return
        self._set_busy(False)
        self.statusText.SetLabel(_("Installed."))
        self.progressBar.SetValue(100)
        self.refreshList()
        self.refreshButtons()
        # Translators: spoken after a pack was downloaded and installed
        ui.message(
            _("%(name)s is installed, %(quality)s, %(size)s on disk.") % {
                "name": packs.pack_name(pack_id),
                "quality": packs.quality_label(state.get("quality") or ""),
                "size": packs.format_size(state.get("bytes")),
            }
        )

    def _failed(self, pack_id: str, code: str, detail: str) -> None:
        if self._closed:
            return
        self._set_busy(False)
        self.progressBar.SetValue(0)
        self.statusText.SetLabel(_error_text(code, detail))
        if code == "cancelled":
            # Translators: spoken after the user cancelled a download
            ui.message(_("Cancelled. Nothing was changed."))
            return
        ui.message(_error_text(code, detail))
