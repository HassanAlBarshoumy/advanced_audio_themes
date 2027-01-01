#A part of the BrowserNav addon for NVDA
#Copyright (C) 2017-2022 Tony Malykh
#This file is covered by the GNU General Public License.
#See the file LICENSE  for more details.

from __future__ import annotations
import ctypes
import gui
import winUser
import wx
from typing import Any

def ephemeralCopyToClip(text: str) -> None:
    """
    Copies string to clipboard without leaving an entry in clipboard history.
    """
    with winUser.openClipboard(gui.mainFrame.Handle):
        winUser.emptyClipboard()
        winUser.setClipboardData(winUser.CF_UNICODETEXT, text)
        ephemeralFormat = ctypes.windll.user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")  # type: ignore[attr-defined]  # Windows-only: absent from typeshed off Windows
        ctypes.windll.user32.SetClipboardData(ephemeralFormat,None)  # type: ignore[attr-defined]  # Windows-only: absent from typeshed off Windows

TEXT_FORMAT = "Text"
def deleteEntryFromClipboardHistory(textToDelete: str, maxEntries: int = 10) -> Any:
    from .pywinsdk.relative.winsdk.windows.applicationmodel.datatransfer import Clipboard
    from .pywinsdk.relative.winsdk.windows.foundation import AsyncStatus
    
    def dummyAwait(result: Any) -> Any:
        while result.status == AsyncStatus.STARTED:
            wx.Yield()
        if result.status == AsyncStatus.COMPLETED:
            return result
        raise RuntimeError(f"Bad async status {result.status}")

    history = dummyAwait(Clipboard.get_history_items_async())
    items = history.get_results()
    itemTuples = []    
    result = False
    for i in range(maxEntries):
        try:
            item = items.items[i]
        except OSError:
            continue
        content = item.content
        avf = content.available_formats
        avf2 = [avf.get_at(j) for j in range(avf.size)]
        if TEXT_FORMAT not in avf2:
            continue
        itemTuples.append((item,content.get_text_async()))
    for item, textTask in itemTuples:
        text = dummyAwait(textTask)
        value = text.get_results()
        if value == textToDelete:
            r = Clipboard.delete_item_from_history(item)
            result = result or r
    return result
