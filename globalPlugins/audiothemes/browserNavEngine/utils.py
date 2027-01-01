#A part of the BrowserNav addon for NVDA
#Copyright (C) 2017-2021 Tony Malykh
#This file is covered by the GNU General Public License.
#See the file LICENSE  for more details.

from __future__ import annotations

import controlTypes
import core
import _ctypes
from collections.abc import Callable, Iterable, Iterator
from enum import Enum
from typing import Any
import IAccessibleHandler
import os
import queue
from queue import Queue
import speech
import textInfos
import threading
from threading import Thread
from threading import Lock, Condition
import time
import types
from virtualBuffers.gecko_ia2 import Gecko_ia2_TextInfo
import ui
import winUser
import api
import itertools
from logHandler import log
import NVDAObjects.IAccessible

# One queued unit of work: the callable, its positional arguments and its keyword arguments.
TaskTuple = tuple[Callable[..., Any], tuple[Any, ...], dict[str, Any]]


class FakeObjectForWeakMemoize:
    pass

NoneObjectForWeakRef = FakeObjectForWeakMemoize()


def executeAsynchronously(gen: Any) -> None:
    """
    This function executes a generator-function in such a manner, that allows updates from the operating system to be processed during execution.
    For an example of such generator function, please see GlobalPlugin.script_editJupyter.
    Specifically, every time the generator function yilds a positive number,, the rest of the generator function will be executed
    from within wx.CallLater() call.
    If generator function yields a value of 0, then the rest of the generator function
    will be executed from within wx.CallAfter() call.
    This allows clear and simple expression of the logic inside the generator function, while still allowing NVDA to process update events from the operating system.
    Essentially the generator function will be paused every time it calls yield, then the updates will be processed by NVDA and then the remainder of generator function will continue executing.
    """
    if not isinstance(gen, types.GeneratorType):
        raise Exception("Generator function required")
    try:
        value = gen.__next__()
    except StopIteration:
        return
    core.callLater(value, executeAsynchronously, gen)

class Worker(Thread):
    """ Thread executing tasks from a given tasks queue """
    def __init__(self, tasks: "Queue[TaskTuple]") -> None:
        Thread.__init__(self)
        self.tasks = tasks
        self.daemon = True
        self.start()
    def run(self) -> None:
        while True:
            func, args, kargs = self.tasks.get()
            try:
                func(*args, **kargs)
            except Exception as e:
                # An exception happened in this thread
                log.error("Error in ThreadPool ", e)
            finally:
                # Mark this task as done, whether an exception happened or not
                self.tasks.task_done()


class ThreadPool:
    """ Pool of threads consuming tasks from a queue """
    def __init__(self, num_threads: int) -> None:
        self.tasks: Queue[TaskTuple] = Queue(maxsize=30)
        for _ in range(num_threads):
            Worker(self.tasks)
    def add_task(self, func: Callable[..., Any], *args: Any, **kargs: Any) -> bool:
        """Add a task to the queue. Returns False if the task had to be dropped."""
        try:
            self.tasks.put_nowait((func, args, kargs))
            return True
        except queue.Full:
            # Queue full -> task dropped. Callers that wait on a future created for
            # this task must learn about it, otherwise they block until their timeout.
            try:
                from ..utils import report_dropped_task
                report_dropped_task("BrowserNav ThreadPool", func, self.tasks)
            except Exception:
                log.debug("AudioThemes: swallowed Exception in browserNavEngine.utils.add_task")
            return False
    def map(self, func: Callable[..., Any], args_list: Iterable[Any]) -> None:
        """ Add a list of tasks to the queue """
        for args in args_list:
            self.add_task(func, args)
    def wait_completion(self) -> None:
        """ Wait for completion of all the tasks in the queue """
        self.tasks.join()


_threadPool = None
def _get_threadPool() -> ThreadPool:
    global _threadPool
    if _threadPool is None:
        _threadPool = ThreadPool(1)
    return _threadPool

class _ThreadPoolProxy:
    def __getattr__(self, name: str) -> Any:
        return getattr(_get_threadPool(), name)

threadPool = _ThreadPoolProxy()


class Future:
    def __init__(self) -> None:
        self.__condition = Condition(Lock())
        self.__val: Any = None
        self.__exc: BaseException | None = None
        self.__is_set: bool = False

    def get(self, timeout: float | None = None) -> Any:
        with self.__condition:
            if timeout is not None:
                endTime = time.time() + timeout
                while not self.__is_set:
                    remaining = endTime - time.time()
                    if remaining <= 0:
                        raise TimeoutError("AudioThemes Future.get() timed out")
                    self.__condition.wait(remaining)
            else:
                while not self.__is_set:
                    self.__condition.wait()
            if self.__exc is not None:
                raise self.__exc
            return self.__val

    def set(self, val: Any) -> None:
        with self.__condition:
            if self.__is_set:
                raise RuntimeError("Future has already been set")
            self.__val = val
            self.__is_set = True
            self.__condition.notify_all()

    def setException(self, val: BaseException) -> None:
        with self.__condition:
            if self.__is_set:
                raise RuntimeError("Future has already been set")
            self.__exc = val
            self.__is_set = True
            self.__condition.notify_all()
            
    def isSet(self) -> bool:
        return self.__is_set

    def done(self) -> bool:
        return self.__is_set


def getIA2Document(textInfo: Any = None) -> Any:
    focus = api.getFocusObject()
    for obj in itertools.chain(api.getFocusAncestors(), [focus]):
        if obj.role == controlTypes.Role.DOCUMENT:
            return obj
    return None

def getIA2FocusedObject(obj: Any) -> Any:
    if obj is None:
        return None
    tup = IAccessibleHandler.accFocus(obj.IAccessibleObject)
    if tup is None:
        return None
    ia2Focus, ia2ChildId = tup
    realObj = NVDAObjects.IAccessible.IAccessible(
        IAccessibleObject=ia2Focus,
        IAccessibleChildID=ia2ChildId,
    )
    return realObj

def getIA2DocumentInThread() -> Any:
    focus = api.getFocusObject()
    obj = NVDAObjects.IAccessible.getNVDAObjectFromEvent(focus.windowHandle, winUser.OBJID_CLIENT, 0)
    if obj is None:
        return None
    if obj.role == controlTypes.Role.DOCUMENT:
        return obj
    else:
        obj = getIA2FocusedObject(obj)
        while obj is not None:
            if obj.role == controlTypes.Role.DOCUMENT:
                return obj
            try:
                obj = obj.parent
            except Exception:
                break
        return None

class DocumentHolder:
    def __init__(self, document: Any) -> None:
        self.originalDocument = document
        self.localDocument = threading.local()
        self.localDocument.document = document
    
    def getDocument(self) -> Any:
        try:
            return self.localDocument.document
        except AttributeError:
            document = getIA2DocumentInThread()
            if document is not None:
                self.localDocument.document = document
            return document

def getGeckoParagraphIndent(
    textInfo: Any, documentHolder: Any = None, oneLastAttempt: bool = False
) -> int | None:
    if not isinstance(textInfo, Gecko_ia2_TextInfo):
        raise Exception("This function only works with Gecko_ia2_TextInfo")
    # This is an optimized version of flow for Chrome and Firefox browsers, that avoids creating NVDAObject for performance reasons.
    # The original flow goes like this:
    # OffsetsTextInfo._get_NVDAObjectAtStart()
    # VirtualBufferTextInfo._getNVDAObjectFromOffset()
    # Gecko_ia2.getNVDAObjectFromIdentifier
    # NVDAObjects.IAccessible.getNVDAObjectFromEvent
    # IAccessibleHandler.accessibleObjectFromEvent
    # oleacc.AccessibleObjectFromEvent
    # In order to optimize performance we query IAccessible document.
    # This allows us to have a single IAccessible object and query locations of all its children without the need to create multiple objects.
    try:
        if documentHolder is None:
            document = getIA2Document(textInfo)
        else:
            document = documentHolder.getDocument()
        offset = textInfo._startOffset
        docHandle,ID=textInfo._getFieldIdentifierFromOffset(offset)
        location = document.IAccessibleObject.accLocation(ID)
        return location[0]
    except WindowsError:
        return None
    except LookupError:
        return None
    except _ctypes.COMError:  # type: ignore[attr-defined]  # private COM attribute, not in typeshed
        if oneLastAttempt or documentHolder is None:
            return None
        # This tends to happen when page changes dynamically.
        # We need to retry by recreating document and storing a new copy of it in the document holder.
        documentHolder.document = getIA2Document(textInfo)
        return getGeckoParagraphIndent(textInfo, documentHolder, oneLastAttempt=True)
        
        return None
# For quick finding paragraphs, look at:
# VirtualBufferTextInfo._getParagraphOffsets

# Role constants changed in NVDA v2022 so we need to decode the old values.
class NVDA2021Role(Enum):
    UNKNOWN = 0
    WINDOW = 1
    TITLEBAR = 2
    PANE = 3
    DIALOG = 4
    CHECKBOX = 5
    RADIOBUTTON = 6
    STATICTEXT = 7
    EDITABLETEXT = 8
    BUTTON = 9
    MENUBAR = 10
    MENUITEM = 11
    POPUPMENU = 12
    COMBOBOX = 13
    LIST = 14
    LISTITEM = 15
    GRAPHIC = 16
    HELPBALLOON = 17
    TOOLTIP = 18
    LINK = 19
    TREEVIEW = 20
    TREEVIEWITEM = 21
    TAB = 22
    TABCONTROL = 23
    SLIDER = 24
    PROGRESSBAR = 25
    SCROLLBAR = 26
    STATUSBAR = 27
    TABLE = 28
    TABLECELL = 29
    TABLECOLUMN = 30
    TABLEROW = 31
    TABLECOLUMNHEADER = 32
    TABLEROWHEADER = 33
    FRAME = 34
    TOOLBAR = 35
    DROPDOWNBUTTON = 36
    CLOCK = 37
    SEPARATOR = 38
    FORM = 39
    HEADING = 40
    HEADING1 = 41
    HEADING2 = 42
    HEADING3 = 43
    HEADING4 = 44
    HEADING5 = 45
    HEADING6 = 46
    PARAGRAPH = 47
    BLOCKQUOTE = 48
    TABLEHEADER = 49
    TABLEBODY = 50
    TABLEFOOTER = 51
    DOCUMENT = 52
    ANIMATION = 53
    APPLICATION = 54
    BOX = 55
    GROUPING = 56
    PROPERTYPAGE = 57
    CANVAS = 58
    CAPTION = 59
    CHECKMENUITEM = 60
    DATEEDITOR = 61
    ICON = 62
    DIRECTORYPANE = 63
    EMBEDDEDOBJECT = 64
    ENDNOTE = 65
    FOOTER = 66
    FOOTNOTE = 67
    GLASSPANE = 69
    HEADER = 70
    IMAGEMAP = 71
    INPUTWINDOW = 72
    LABEL = 73
    NOTE = 74
    PAGE = 75
    RADIOMENUITEM = 76
    LAYEREDPANE = 77
    REDUNDANTOBJECT = 78
    ROOTPANE = 79
    EDITBAR = 80
    TERMINAL = 82
    RICHEDIT = 83
    RULER = 84
    SCROLLPANE = 85
    SECTION = 86
    SHAPE = 87
    SPLITPANE = 88
    VIEWPORT = 89
    TEAROFFMENU = 90
    TEXTFRAME = 91
    TOGGLEBUTTON = 92
    BORDER = 93
    CARET = 94
    CHARACTER = 95
    CHART = 96
    CURSOR = 97
    DIAGRAM = 98
    DIAL = 99
    DROPLIST = 100
    SPLITBUTTON = 101
    MENUBUTTON = 102
    DROPDOWNBUTTONGRID = 103
    MATH = 104
    GRIP = 105
    HOTKEYFIELD = 106
    INDICATOR = 107
    SPINBUTTON = 108
    SOUND = 109
    WHITESPACE = 110
    TREEVIEWBUTTON = 111
    IPADDRESS = 112
    DESKTOPICON = 113
    INTERNALFRAME = 115
    DESKTOPPANE = 116
    OPTIONPANE = 117
    COLORCHOOSER = 118
    FILECHOOSER = 119
    FILLER = 120
    MENU = 121
    PANEL = 122
    PASSWORDEDIT = 123
    FONTCHOOSER = 124
    LINE = 125
    FONTNAME = 126
    FONTSIZE = 127
    BOLD = 128
    ITALIC = 129
    UNDERLINE = 130
    FGCOLOR = 131
    BGCOLOR = 132
    SUPERSCRIPT = 133
    SUBSCRIPT = 134
    STYLE = 135
    INDENT = 136
    ALIGNMENT = 137
    ALERT = 138
    DATAGRID = 139
    DATAITEM = 140
    HEADERITEM = 141
    THUMB = 142
    CALENDAR = 143
    VIDEO = 144
    AUDIO = 145
    CHARTELEMENT = 146
    DELETED_CONTENT = 147
    INSERTED_CONTENT = 148
    LANDMARK = 149
    ARTICLE = 150
    REGION = 151
    FIGURE = 152
    MARKED_CONTENT = 153

def speakMessage(message: Any) -> None:
    if message is None:
        return
    if isinstance(message, str):
        if not speech.isBlank(message):
            ui.message(message)
    elif isinstance(message, textInfos.TextInfo):
        speech.speakTextInfo(message, reason=controlTypes.OutputReason.CARET)
    else:
        raise RuntimeError(f"speakMessage got unsupported argument of type {type(message)}.")
allModifiers = [
    winUser.VK_LCONTROL, winUser.VK_RCONTROL,
    winUser.VK_LSHIFT, winUser.VK_RSHIFT, winUser.VK_LMENU,
    winUser.VK_RMENU, winUser.VK_LWIN, winUser.VK_RWIN,
]

def getCurrentModifiers() -> list[int]:
    status = [
        k
        for k in allModifiers
        if winUser.getKeyState(k) & 32768 > 0
    ]
    return status

def waitForModifiersToBeReleased(timeoutSecs: float = 1) -> Iterator[int]:
    t0 = time.time()
    t1 = t0 + timeoutSecs
    while True:
        if time.time() > t1:
            raise TimeoutError()
        status = [
            winUser.getKeyState(k) & 32768
            for k in allModifiers
        ]
        if not any(status):
            return
        yield 1

def getSoundsPath() -> str:
    thisDir = os.path.abspath(os.path.dirname(__file__))  # browserNavEngine/
    audiothemesDir = os.path.dirname(thisDir)               # audiothemes/
    globalPluginsDir = os.path.dirname(audiothemesDir)      # globalPlugins/
    addonDir = os.path.dirname(globalPluginsDir)            # advanced_audio_themes/
    soundsPath = os.path.join(addonDir, "sounds", "browsernav")
    return soundsPath
