#-*- coding:utf-8 -*-
#A part of the BrowserNav addon for NVDA
#Copyright (C) 2017-2022 Tony Malykh
#This file is covered by the GNU General Public License.
#See the file LICENSE  for more details.

# This addon allows to navigate documents by indentation or offset level.
# In browsers you can navigate by object location on the screen.
# Author: Tony Malykh <anton.malykh@gmail.com>
# https://github.com/mltony/nvda-indent-nav/

import addonHandler
from logHandler import log
try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in browserNavEngine")
import api
import browseMode
from contextlib import ExitStack
from typing import Any, Iterator, cast
import controlTypes
import config
from . constants import *
from .. import diagnostics
import core
import cursorManager
import documentBase
import editableText
import gui
from gui.settingsDialogs import SettingsPanel
import inputCore
import itertools
import keyboardHandler
import NVDAHelper
import operator
import re
import scriptHandler
from scriptHandler import script
import speech
import textInfos
import threading
import time
import tones
import ui
from . import utils
from ..utils import PATCH_LOAD as _PATCH_LOAD
from ..utils import is_sound_suppressed as _at_is_sound_suppressed
from virtualBuffers.gecko_ia2 import Gecko_ia2_TextInfo
import virtualBuffers
import winUser
import wx

_bne_cached_doc_formatting: dict[Any, Any] = {}
def _bne_refresh_doc_formatting() -> None:
    global _bne_cached_doc_formatting
    try:
        _bne_cached_doc_formatting = config.conf["documentFormatting"]
    except Exception:
        _bne_cached_doc_formatting = {}

# Reference to the active Audio Themes GlobalPlugin for layer interception
_activeAudioThemesPlugin: Any = None

from . addonConfig import *
from . beeper import *
from . import quickJump
from . import clipboard
from .editor import EditTextDialog

from comtypes import COMError
import NVDAObjects.IAccessible
from NVDAObjects.UIA import UIA
import globalVars
from gui import nvdaControls
import extensionPoints
from .beeper import Beeper

debug = False
def mylog(s: str) -> None:
    if debug:
        from logHandler import log as _log
        _log.debug(str(s))


def myAssert(condition: bool) -> None:
    if not condition:
        raise RuntimeError("Assertion failed")

try:
    REASON_CARET = controlTypes.REASON_CARET
except AttributeError:
    REASON_CARET = controlTypes.OutputReason.CARET




def pairUp(l: list[Any]) -> Iterator[tuple[Any, Any]]:
    for i in range(0, len(l), 2):
        try:
            yield (l[i], l[i+1])
        except IndexError:
            yield (l[i], None)
            return
def initConfiguration() -> None:
    confspec = {
        "crackleVolume" : "integer( default=0, min=0, max=100)",
        "beepVolume" : "integer( default=0, min=0, max=100)",
        "noNextTextChimeVolume" : "integer( default=50, min=0, max=100)",
        "noNextTextMessage" : "boolean( default=True)",
        "browserMode" : "integer( default=0, min=0, max=2)",
        "useFontFamily" : "boolean( default=True)",
        "useColor" : "boolean( default=True)",
        "useBackgroundColor" : "boolean( default=True)",
        "useBoldItalic" : "boolean( default=True)",
        "marks" : "string( default='(^upvote$|^up vote$)')",
        "skipEmptyParagraphs" : "boolean( default=True)",
        "skipEmptyLines" : "boolean( default=True)",
        "skipChimeVolume" : "integer( default=0, min=0, max=100)",
        "skipRegex" : "string( default='(^Hide or report this$)')",
        "tableNavigateToCell" : "boolean( default=True)",
        "verticalAlignmentMargin" : "integer( default=2, min=0, max=10000)",
    }
    config.conf.spec["browsernav"] = confspec

browseModeGestures = {
    "kb:NVDA+Alt+DownArrow" :"moveToNextSibling",
}



try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in browserNavEngine")
initConfiguration()

class SettingsDialog(SettingsPanel):
    # Translators: Title for the settings dialog
    title = _("BrowserNav Settings")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super(SettingsDialog, self).__init__(*args, **kwargs)

    def makeSettings(self, settingsSizer: Any) -> None:
        sHelper = gui.guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
      # crackleVolumeSlider
        sizer=wx.BoxSizer(wx.HORIZONTAL)
        # Translators: volume of crackling slider
        label=wx.StaticText(self,wx.ID_ANY,label=_("Crackling volume"))
        slider=wx.Slider(self, wx.NewId(), minValue=0,maxValue=100)
        slider.SetValue(getConfig("crackleVolume"))
        sizer.Add(label)
        sizer.Add(slider)
        settingsSizer.Add(sizer)
        self.crackleVolumeSlider = slider
      # beep volume slider
        sizer=wx.BoxSizer(wx.HORIZONTAL)
        # Translators: volume of beeping  slider
        label=wx.StaticText(self,wx.ID_ANY,label=_("Beeping volume (Beeping)"))
        slider=wx.Slider(self, wx.NewId(), minValue=0,maxValue=100)
        slider.SetValue(getConfig("beepVolume"))
        sizer.Add(label)
        sizer.Add(slider)
        settingsSizer.Add(sizer)
        self.beepVolumeSlider = slider

      # noNextTextChimeVolumeSlider
        sizer=wx.BoxSizer(wx.HORIZONTAL)
        # Translators: End of document chime volume
        label=wx.StaticText(self,wx.ID_ANY,label=_("Volume of the No Next Text chime"))
        slider=wx.Slider(self, wx.NewId(), minValue=0,maxValue=100)
        slider.SetValue(getConfig("noNextTextChimeVolume"))
        sizer.Add(label)
        sizer.Add(slider)
        settingsSizer.Add(sizer)
        self.noNextTextChimeVolumeSlider = slider

      # Checkboxes
        # Translators: Checkbox that controls spoken message when no next or previous text paragraph is available in the document
        label = _("Read an error message instead of playing a chime")
        self.noNextTextMessageCheckbox = sHelper.addItem(wx.CheckBox(self, label=label))
        self.noNextTextMessageCheckbox.Value = getConfig("noNextTextMessage")

        # Translators: Checkbox that controls whether font family should be used for style
        label = _("Speak font family")
        self.useFontFamilyCheckBox = sHelper.addItem(wx.CheckBox(self, label=label))
        self.useFontFamilyCheckBox.Value = getConfig("useFontFamily")

        # Translators: Checkbox that controls whether font color should be used for style
        label = _("Speak font color")
        self.useColorCheckBox = sHelper.addItem(wx.CheckBox(self, label=label))
        self.useColorCheckBox.Value = getConfig("useColor")

        # Translators: Checkbox that controls whether background color should be used for style
        label = _("Speak background color")
        self.useBackgroundColorCheckBox = sHelper.addItem(wx.CheckBox(self, label=label))
        self.useBackgroundColorCheckBox.Value = getConfig("useBackgroundColor")

        # Translators: Checkbox that controls whether bold and italic should be used for style
        label = _("Speak bold and italic text")
        self.useBoldItalicCheckBox = sHelper.addItem(wx.CheckBox(self, label=label))
        self.useBoldItalicCheckBox.Value = getConfig("useBoldItalic")

        label = _("Navigate to table cells by pressing T and Shift+T")
        self.tableNavigateToCellCheckBox = sHelper.addItem(wx.CheckBox(self, label=label))
        self.tableNavigateToCellCheckBox.Value = getConfig("tableNavigateToCell")



      # skipChimeVolumeSlider
        sizer=wx.BoxSizer(wx.HORIZONTAL)
        # Translators: volume of skip chime slider
        label=wx.StaticText(self,wx.ID_ANY,label=_("Volume of Skip Clutter (skipClutter) chime"))
        slider=wx.Slider(self, wx.NewId(), minValue=0,maxValue=100)
        slider.SetValue(getConfig("skipChimeVolume"))
        sizer.Add(label)
        sizer.Add(slider)
        settingsSizer.Add(sizer)
        self.skipChimeVolumeSlider = slider
      # Vertical alignment margin edit box
        label = _("Vertical margin between paragraphs")
        self.verticalMarginSpinControl = sHelper.addLabeledControl(
            label,
            nvdaControls.SelectOnFocusSpinCtrl,
            min=0,
            max=10000,
            initial=getConfig("verticalAlignmentMargin"),
        )

    def onSave(self) -> None:
        # Write into the BASE config (nvda.ini) directly.  [browsernav] is
        # absent from nvda.ini, so a plain aggregate write would be redirected
        # into the most recently activated configuration profile
        # (AggregatedSection._getUpdateSection) and lost again on profile
        # switch.
        from ..utils import write_config_to_base as _wcfg
        _wcfg("browsernav", "crackleVolume", self.crackleVolumeSlider.Value)
        _wcfg("browsernav", "beepVolume", self.beepVolumeSlider.Value)
        _wcfg("browsernav", "noNextTextChimeVolume", self.noNextTextChimeVolumeSlider.Value)
        _wcfg("browsernav", "noNextTextMessage", self.noNextTextMessageCheckbox.Value)
        _wcfg("browsernav", "useFontFamily", self.useFontFamilyCheckBox.Value)
        _wcfg("browsernav", "useColor", self.useColorCheckBox.Value)
        _wcfg("browsernav", "useBackgroundColor", self.useBackgroundColorCheckBox.Value)
        _wcfg("browsernav", "useBoldItalic", self.useBoldItalicCheckBox.Value)
        _wcfg("browsernav", "tableNavigateToCell", self.tableNavigateToCellCheckBox.Value)
        _wcfg("browsernav", "skipChimeVolume", self.skipChimeVolumeSlider.Value)
        _wcfg("browsernav", "verticalAlignmentMargin", self.verticalMarginSpinControl.GetValue())


def getMode() -> Any:
    return getConfig("browserMode")

# Browse mode constants:
BROWSE_MODES = [
    _("horizontal offset"),
    _("font size"),
    _("font size and same style"),
]
margin_eq = lambda x,y : abs(x-y) <= getConfig("verticalAlignmentMargin")
margin_lt = lambda x,y : (y - x) > getConfig("verticalAlignmentMargin")
margin_gt = lambda x,y : (x - y) > getConfig("verticalAlignmentMargin")
PARENT_OPERATORS = [operator.lt, operator.gt, operator.gt]
CHILD_OPERATORS = [operator.gt, operator.lt, operator.lt]
OPERATOR_STRINGS = {
    operator.lt: _("smaller"),
    margin_lt: _("smaller"),
    operator.gt: _("greater"),
    margin_gt: _("greater"),
}
# Just some random unicode character that is not likely to appear anywhere.
# This character is used for semi-accessible jupyter edit box automation.
controlCharacter = "➉" # U+2789, Dingbat circled sans-serif digit ten

# This function is a fixed version of fromName function.
# As of v2020.3 it doesn't work correctly for gestures containing letters when the default locale on the computer is set to non-Latin, such as Russian.
import vkCodes
en_us_input_Hkl = 1033 + (1033 << 16)
def fromNameEnglish(name: str) -> Any:
    """Create an instance given a key name.
    @param name: The key name.
    @type name: str
    @return: A gesture for the specified key.
    @rtype: L{KeyboardInputGesture}
    """
    keyNames = name.split("+")
    keys = []
    for keyName in keyNames:
        # A key name can't include "+" except as a separator.
        keyToken = "+" if keyName == "plus" else keyName
        if keyToken == keyboardHandler.VK_WIN:
            vk = winUser.VK_LWIN
            ext = False
        elif keyToken.lower() == keyboardHandler.VK_NVDA.lower():
            vk, ext = keyboardHandler.getNVDAModifierKeys()[0]
        elif len(keyToken) == 1:
            ext = False
            requiredMods, vk = winUser.VkKeyScanEx(keyToken, en_us_input_Hkl)
            if requiredMods & 1:
                keys.append((winUser.VK_SHIFT, False))
            if requiredMods & 2:
                keys.append((winUser.VK_CONTROL, False))
            if requiredMods & 4:
                keys.append((winUser.VK_MENU, False))
            # Not sure whether we need to support the Hankaku modifier (& 8).
        else:
            vk, ext = vkCodes.byName[keyToken.lower()]
            if ext is None:
                ext = False
        keys.append((vk, ext))

    if not keys:
        raise ValueError

    return keyboardHandler.KeyboardInputGesture(keys[:-1], vk, 0, ext)

def fromNameSmart(name: str) -> Any:
    try:
        return keyboardHandler.KeyboardInputGesture.fromName(name)
    except Exception:
        log.error(f"Couldn't resolve {name} keystroke using system default locale.", exc_info=True)
    try:
        return fromNameEnglish(name)
    except Exception:
        log.error(f"Couldn't resolve {name} keystroke using English default locale.", exc_info=True)
    return None

def getControlKeyGesture(key: str, vkCode: int) -> Any:
    try:
        return keyboardHandler.KeyboardInputGesture.fromName(f"Control+{key}")
    except (LookupError, ValueError):
        # This happens if vk code  fails to resolve, when current keyboard layout is for example Russian
        # NVDA 2027.1 raises ValueError from fromName for an unknown key name
        # where earlier releases raised LookupError, so both are caught here.
        return keyboardHandler.KeyboardInputGesture(modifiers={(winUser.VK_CONTROL, False)}, vkCode=vkCode, scanCode=0, isExtended=False)

kbdControlC = getControlKeyGesture("c", 67)
kbdControlV = getControlKeyGesture("v", 86)
kbdControlA = getControlKeyGesture("a", 65)
kbdControlHome = fromNameSmart("Control+Home")
kbdControlShiftHome = fromNameSmart("Control+Shift+Home")
kbdControlShiftDown = fromNameSmart("Control+Shift+DownArrow")
kbdShiftRight = fromNameSmart("Shift+RightArrow")
kbdControlEnd = fromNameSmart("Control+End")
kbdDelete = fromNameSmart("Delete")
kbdLeft = fromNameSmart("LeftArrow")
kbdRight = fromNameSmart("RightArrow")
kbdUp = fromNameSmart("UpArrow")
kbdDown = fromNameSmart("DownArrow")
_kbd_gestures_resolved = all(g is not None for g in [
    kbdControlC, kbdControlV, kbdControlA, kbdControlHome,
    kbdControlShiftHome, kbdControlShiftDown, kbdShiftRight,
    kbdControlEnd, kbdDelete, kbdLeft, kbdRight, kbdUp, kbdDown,
])

class NoSelectionError(Exception):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super(NoSelectionError, self).__init__(*args, **kwargs)

class EditBoxUpdateError(Exception):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super(EditBoxUpdateError, self).__init__(*args, **kwargs)

jupyterUpdateInProgress = False

originalExecuteGesture: Any = None
blockBeeper = Beeper()

# دالة NVDA الأصلية قبل الترقيع. يجب تعريفها على مستوى الموديول: هناك دالة
# أخرى تقرأها، ولو لم تعمل التهيئة لظهر NameError.
_original_editInBrowserNav: Any = None
# The exact object this module installed, and what the gesture entry held before.
_installed_editInBrowserNav: Any = None
_MISSING = object()
_original_editInBrowserNavGesture: Any = _MISSING
blockKeysUntil: float = 0
_post_startup_handler: Any = None


def _installExecuteGesturePatch() -> None:
    """Hook NVDA's gesture entry point, once.

    ``core.postNvdaStartup`` fires once per NVDA run, so enabling the add-on
    without restarting NVDA never reaches this.  ``initBrowserNav`` calls it
    directly for that case, which makes idempotence load-bearing: the original
    is captured only while NVDA's own function is still installed, so a second
    call can never store our own wrapper as "the original".
    """
    global originalExecuteGesture
    current = inputCore.InputManager.executeGesture
    if current is preExecuteGesture:
        # Already installed (the other caller ran first, or a reload kept it).
        # Recover the original this wrapper recorded instead of leaving the
        # restore path with nothing to put back.
        if originalExecuteGesture is None:
            originalExecuteGesture = getattr(preExecuteGesture, "_aat_replaced", None)
        return
    stale = getattr(current, "_aat_replaced", None)
    if stale is not None:
        # A previous load of this module left its wrapper installed.
        originalExecuteGesture = stale
    elif originalExecuteGesture is None:
        originalExecuteGesture = current
    try:
        preExecuteGesture._aat_replaced = originalExecuteGesture  # type: ignore[attr-defined]
    except Exception:
        log.debug("AudioThemes: could not mark the executeGesture patch", exc_info=True)
    inputCore.InputManager.executeGesture = preExecuteGesture


_post_startup_handler = core.postNvdaStartup.register(_installExecuteGesturePatch)

def preExecuteGesture(selfself: Any, gesture: Any, *args: Any, **kwargs: Any) -> Any:
    global originalExecuteGesture
    if originalExecuteGesture is None:
        # Returning from here consumes the gesture: NVDA's key processing calls
        # this and treats a plain return as "handled". A None original therefore
        # took every key with it, so recover it from the wrapper that recorded
        # it before doing anything else.
        originalExecuteGesture = getattr(preExecuteGesture, "_aat_replaced", None)
        if originalExecuteGesture is None:
            log.error(
                "AudioThemes: no original executeGesture to fall back to; "
                "leaving NVDA's key handling alone",
                exc_info=True,
            )
            return
    now = time.time()
    if now < blockKeysUntil:
        # Block this keystroke!
        blockBeeper.fancyBeep("DG#", length=100, left=50, right=50)
        return
    
    # Audio Themes Layer: intercept before browse mode consumes single-letter keys
    gp = _activeAudioThemesPlugin
    if gp is not None and isinstance(gesture, keyboardHandler.KeyboardInputGesture):
        if getattr(gp, 'toggling', False):
            layer_gestures = getattr(gp, '_audioThemesLayerGestures', {})
            for ident in gesture.normalizedIdentifiers:
                if ident in layer_gestures:
                    script = cast(Any, gp).getScript(gesture)
                    if script:
                        script(gesture)
                        return
                    break
        # Navigation Layer: intercept before browse mode consumes arrow/letter keys
        if getattr(gp, '_navLayerActive', False):
            nav_gestures = getattr(gp, '_navLayerGestures', {})
            for ident in gesture.normalizedIdentifiers:
                if ident in nav_gestures:
                    import speech
                    speech.cancelSpeech()
                    script = cast(Any, gp).getScript(gesture)
                    if script:
                        script(gesture)
                        return
                    break
    
    # Every keystroke NVDA turns into a gesture comes through here, on the main
    # thread.  Timing it is what turns "the dialog stopped taking keys" into a
    # number: a gesture that takes longer than SLOW_MS is logged with its name.
    try:
        label = getattr(gesture, "displayName", None) or str(gesture)
    except Exception:
        label = "gesture"
    with diagnostics.measure("gesture %s" % label):
        return originalExecuteGesture(selfself, gesture, *args, **kwargs)

def blockAllKeys(timeoutSeconds: float) -> None:
    global blockKeysUntil
    now = time.time()
    if blockKeysUntil > now:
        raise Exception("Keys are already blocked")
    blockKeysUntil =now  + timeoutSeconds
    beeper.fancyBeep("CDGA", length=int(1000 * timeoutSeconds), left=5, right=5)

def unblockAllKeys() -> None:
    global blockKeysUntil
    blockKeysUntil = 0
    beeper.stop()

def getSimpleHorizontalOffset(textInfo: Any) -> int | None:
    try:
        obj = textInfo.NVDAObjectAtStart
        x = obj.location[0]
        return x
    except Exception:
        return None

def getFontSize(textInfo: Any, formatting: Any) -> float:
    try:
        size =float( formatting["font-size"].replace("pt", ""))
        return size
    except Exception:
        return 0

def extractRoles(textInfo: Any) -> set[Any]:
    result = set()
    fields = textInfo.getTextWithFields()
    for field in fields:
        try:
            role = field.field['role']
        except Exception:
            continue
        result.add(role)
    return result

def isRolePresent(textInfo: Any, roles: Any) -> bool:
    formatConfig=_bne_cached_doc_formatting
    fields = textInfo.getTextWithFields(formatConfig)
    for field in fields:
        try:
            role = field.field['role']
        except Exception:
            continue
        if role in roles:
            return True
    return False
def getFormatting(info: Any) -> Any:
    formatField=textInfos.FormatField()
    formatConfig=_bne_cached_doc_formatting
    for field in info.getTextWithFields(formatConfig):
        #if isinstance(field,textInfos.FieldCommand): and isinstance(field.field,textInfos.FormatField):
        try:
            formatField.update(field.field)
        except Exception as e:
            import logging
            logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
    return formatField

def getBeepTone(textInfo: Any) -> float:
    mode = getConfig("browserMode")
    if mode == 0:
        try:
            offset = getSimpleHorizontalOffset(textInfo)
            width = api.getDesktopObject().location.right
        except Exception:
            return 0
        if offset is None:
            return 0
        MAX_ALLOWED_OCTAVES = 3
        octave_pixels = width/MAX_ALLOWED_OCTAVES
        base_freq = speech.IDT_BASE_FREQUENCY
        tone = base_freq * (2 ** (offset/octave_pixels))
        return tone
    elif mode in [1,2]:
        size = getFontSize(textInfo, getFormatting(textInfo))
        if size == 0:
            return 0
        # Larger fonts should map onto lower tones, so computing inverse here
        tone = 3000/size
        return tone
    else:
        raise Exception(f'Unknown mode {mode}')
lastTone: float = 0
lastTextInfo: Any = None



def sonifyTextInfo(textInfo: Any, oldTextInfo: Any = None, includeCrackle: bool = False) -> None:
    if textInfo is None:
        return
    return sonifyTextInfoImpl(textInfo, oldTextInfo, includeCrackle)
quickJump.sonifyTextInfo = sonifyTextInfo
def sonifyTextInfoImpl(textInfo: Any, lastTextInfo: Any, includeCrackle: bool) -> None:
    w = lambda: scriptHandler.isScriptWaiting()
    beepVolume=getConfig("beepVolume")
    if beepVolume > 0:
        if w():return

        global lastTone
        try:
            tone = getBeepTone(textInfo)
        except Exception:
            return
        tone = max(tone, 10)
        tone = min(tone, 20000)

        if tone != lastTone:
            if _at_is_sound_suppressed("browsernav"):
                return
            try:
                from .. import frenzy
                df = frenzy.get_ducking_factor("browsernav")
                if df < 1.0:
                    tones.beep(tone, 50, left=int(beepVolume * df), right=int(beepVolume * df))
                else:
                    tones.beep(tone, 50, left=beepVolume, right=beepVolume)
            except Exception:
                tones.beep(tone, 50, left=beepVolume, right=beepVolume)
        lastTone = tone

    if (
        includeCrackle
        and lastTextInfo is not None
        and getConfig("crackleVolume") > 0
        and isinstance(textInfo, Gecko_ia2_TextInfo)
        and isinstance(lastTextInfo, Gecko_ia2_TextInfo)
        and lastTextInfo.obj == textInfo.obj
    ):
        if w():return
        lastTextInfo = lastTextInfo.copy()
        lastTextInfo.expand(textInfos.UNIT_PARAGRAPH)
        t1, t2 = textInfo, lastTextInfo
        if textInfo.compareEndPoints(lastTextInfo, 'startToStart') == 0:
            return
        if textInfo.compareEndPoints(lastTextInfo, 'startToStart') > 0:
            t1,t2 = t2,t1
        # new simplified way (the old, more precise way was abandoned: it caused a rare NVDA deadlock,
        # roughly once every couple of days, so it was very hard to debug):
        paragraphs = (t2._endOffset - t1._startOffset) // 20
        paragraphs = max(0, paragraphs - 2)
        initialDelay = 0 if beepVolume==0 else 50
        beeper.simpleCrackle(paragraphs, volume=getConfig("crackleVolume"), initialDelay=initialDelay)

originalCaretMovementScriptHelper: Any = None
originalQuickNavScript: Any = None
originalTableScriptHelper: Any = None
original_set_selection: Any = None
def preCaretMovementScriptHelper(
	self: Any,
	gesture: Any,
	unit: Any,
	direction: Any = None,
	posConstant: Any = textInfos.POSITION_SELECTION,
	*args: Any,
	**kwargs: Any,
) -> None:
    try:
        # Probe that a selection exists at all; the value itself is not needed.
        getattr(self, "selection")
    except Exception:
        originalCaretMovementScriptHelper(self, gesture, unit, direction, posConstant, *args, **kwargs)
        return
    if (
        (
            quickJump.isSkipClutterEnabledForThisUnit(unit)
        )
        and direction is not None
        and posConstant==textInfos.POSITION_SELECTION
        and not isinstance(self,textInfos.DocumentWithPageTurns)
        and not scriptHandler.willSayAllResume(gesture)
    ):
        quickJump.caretMovementWithAutoSkip(self, gesture,unit, direction,posConstant, *args, **kwargs)
    else:
        originalCaretMovementScriptHelper(self, gesture, unit, direction, posConstant, *args, **kwargs)
    if unit not in {textInfos.UNIT_CHARACTER, textInfos.UNIT_WORD}:
        try:
            sonifyTextInfo(self.selection)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in browserNavEngine.preCaretMovementScriptHelper")

def preQuickNavScript(
	self: Any,
	gesture: Any,
	itemType: Any,
	direction: Any,
	errorMessage: Any,
	readUnit: Any,
	*args: Any,
	**kwargs: Any,
) -> Any:
    try:
        oldSelection = self.selection
    except Exception:
        return originalQuickNavScript(self,gesture, itemType, direction, errorMessage, readUnit, *args, **kwargs)
    result = originalQuickNavScript(self,gesture, itemType, direction, errorMessage, readUnit, *args, **kwargs)
    if itemType == 'table' and getConfig("tableNavigateToCell"):
        try:
            info = self.selection.copy()
        except Exception:
            return result
        info.collapse()
        info.expand(textInfos.UNIT_PARAGRAPH)
        roles = extractRoles(info)
        if (
            controlTypes.Role.TABLE in roles
            and controlTypes.Role.TABLECELL not in roles
            and controlTypes.Role.TABLECOLUMNHEADER not in roles
        ):
            info.move(textInfos.UNIT_PARAGRAPH, 1)
            info.expand(textInfos.UNIT_PARAGRAPH)
            roles = extractRoles(info)
            if (
                controlTypes.Role.TABLE in roles
                and (
                    controlTypes.Role.TABLECELL in roles
                    or controlTypes.Role.TABLECOLUMNHEADER in roles
                )
            ):
                self._set_selection(info, reason=controlTypes.OutputReason.QUICKNAV)
                speech.speakTextInfo(info, reason=controlTypes.OutputReason.QUICKNAV)

    try:
        sonifyTextInfo(self.selection, oldTextInfo=oldSelection, includeCrackle=True)
    except Exception:
        log.debug("AudioThemes: swallowed Exception in browserNavEngine.preQuickNavScript")
    return result

def preTableScriptHelper(self: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        # Probe that a selection exists at all; the value itself is not needed.
        getattr(self, "selection")
    except Exception:
        return originalTableScriptHelper(self, *args, **kwargs)
    result = originalTableScriptHelper(self, *args, **kwargs)
    try:
        sonifyTextInfo(self.selection)
    except Exception:
        log.debug("AudioThemes: swallowed Exception in browserNavEngine.preTableScriptHelper")
    return result

def pre_set_selection(self: Any, info: Any) -> Any:
    try:
        sh = self.selectionHistory
    except AttributeError:
        sh = SelectionHistory()
        self.selectionHistory = sh
    sh.append(info)
    return original_set_selection(self, info)

class SelectionHistory:
    def __init__(self) -> None:
        self.entries: list[Any] = []
        self.ptr = -1

    def append(self, info: Any) -> None:
        if not isinstance(info, Gecko_ia2_TextInfo):
            return
        try:
            del self.entries[self.ptr + 1:]
        except IndexError:
            log.debug("AudioThemes: swallowed IndexError in browserNavEngine.append")
        info = info.copy()
        info.expand(textInfos.UNIT_PARAGRAPH)
        self.entries.append(info._startOffset)
        self.ptr = len(self.entries)

    def goBack(self, info: Any) -> Any:
        currentInfo = info.copy()
        currentInfo.expand(textInfos.UNIT_PARAGRAPH)
        historicalInfo = currentInfo.copy()
        while self.ptr > 0:
            self.ptr -= 1
            offset = self.entries[self.ptr]
            historicalInfo._startOffset = historicalInfo._endOffset = offset
            historicalInfo.expand(textInfos.UNIT_PARAGRAPH)
            if not currentInfo.isOverlapping(historicalInfo):
                return historicalInfo
        raise IndexError()


def browserNavPopup(selfself: Any, gesture: Any) -> None:
    self = selfself
    gui.mainFrame.prePopup()
    menu = None
    frame = None
    try:
        frame = wx.Frame(None, -1,"Fake popup frame", pos=(1, 1),size=(1, 1))
        menu = wx.Menu()
        menu.AppendMenu(wx.ID_ANY, _("&Bookmark"), quickJump.makeBookmarkSubmenu(self, frame))
        menu.AppendMenu(wx.ID_ANY, _("&Website"), quickJump.makeWebsiteSubmenu(self, frame))
        frame.Bind(
            wx.EVT_MENU_CLOSE,
            lambda evt: frame.Close()
        )
        frame.Show()

        wx.CallAfter(lambda: frame.PopupMenu(menu))
    finally:
        gui.mainFrame.postPopup()
        if menu is not None:
            try:
                menu.Destroy()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in browserNavEngine.browserNavPopup")
        if frame is not None:
            try:
                frame.Destroy()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in browserNavEngine.browserNavPopup")

def getFocusedURL() -> str | None:
    focus = api.getFocusObject()
    if isinstance(focus, UIA):
        # UIA Chromium or Edge:
        # Unfortunately, there appears to be no easy way to obtain URL directly from UIA - the discarded approach
        # returned obj.parent._getUIACacheablePropertyValue(UIAHandler.UIA_AutomationIdPropertyId), i.e. only a
        # numeric document-constant identifier, not a URL. Googling returns ways to find the address bar and read
        # the URL from it; we keep that in mind for the future if the current way changes.
        # However, we prefer falling back to IA2 since the address bar is not necessarily visible.
        # Retrieve topmost IA2 object in the window
        obj = utils.getIA2DocumentInThread()
        if obj is None:
            return None
        try:
            return obj.IAccessibleObject.accValue(0)
        except COMError:
            return None
    elif isinstance(focus, NVDAObjects.IAccessible.IAccessible):
        document = utils.getIA2Document()
        if document is not None:
            # Chrome, Firefox, Thunderbird
            # Using def _get_documentConstantIdentifier from virtualBuffers/gecko_ia2.py.
            try:
                return document.IAccessibleObject.accValue(0)
            except COMError:
                log.debug("AudioThemes: swallowed COMError in browserNavEngine.getFocusedURL")
        return None
    else:
        return None

globalUpdateUrlCounter = 0
globalVars.currentURL = None
def getCurrentURL() -> Any:
    return globalVars.currentURL


def _is_our_patch(value: Any) -> bool:
    """Whether ``value`` is something this module installed (survives a reload)."""
    return bool(getattr(value, "_aat_patch", False))


try:
    getCurrentURL._aat_patch = True  # type: ignore[attr-defined]
except Exception:
    log.debug("AudioThemes: could not mark getCurrentURL", exc_info=True)

# Installed at import because the URL rules read api.getCurrentURL during
# start-up.  An api.postFocusOrURLChange that already exists is reused, never
# replaced: NVDA or another add-on may have handlers registered on that exact
# object, and swapping it in would drop them silently.
_original_api_getCurrentURL = getattr(api, 'getCurrentURL', None)
if _is_our_patch(_original_api_getCurrentURL):
    # A previous load of this module left its patch behind.
    _original_api_getCurrentURL = None
api.getCurrentURL = getCurrentURL

_original_api_postFocusOrURLChange = getattr(api, 'postFocusOrURLChange', None)
if _original_api_postFocusOrURLChange is not None and hasattr(_original_api_postFocusOrURLChange, "notify"):
    _post_focus_action = _original_api_postFocusOrURLChange
else:
    _original_api_postFocusOrURLChange = None
    _post_focus_action = extensionPoints.Action()
    try:
        _post_focus_action._aat_patch = True
    except Exception:
        log.debug("AudioThemes: could not mark postFocusOrURLChange", exc_info=True)
    api.postFocusOrURLChange = _post_focus_action
updateURLLock = threading.Lock()
def updateURLIfChanged() -> None:
    newURL = getFocusedURL()
    if globalVars.currentURL != newURL:
        api.postFocusOrURLChange.notify()
    globalVars.currentURL = newURL
URL_WATCH_DELAYS_MS = [300, 700, 2000, 7000]
def watchURLAsync(localUpdateUrlCounter: Any, delays: Any = None) -> Iterator[int]:
    delays = delays or URL_WATCH_DELAYS_MS
    for delayMs in delays:
        yield delayMs
        with updateURLLock:
            if globalUpdateUrlCounter != localUpdateUrlCounter:
                return
            updateURLIfChanged()

def watchURL(initialDelayMs: int | None = None) -> None:
    with updateURLLock:
        global globalUpdateUrlCounter
        globalUpdateUrlCounter += 1
        localUpdateUrlCounter = globalUpdateUrlCounter
        updateURLIfChanged()
    utils.executeAsynchronously(watchURLAsync(localUpdateUrlCounter, None))

originalVirtualBufferHandleUpdate: Any = None
def bnVirtualBufferHandleUpdate(self: Any) -> Any:
    result = originalVirtualBufferHandleUpdate(self)
    watchURL()
    quickJump.onVirtualBufferUpdate(self)
    return result

originalSpeakTextInfo: Any = None
def bnSpeakTextInfo(info: Any, *args: Any, **kwargs: Any) -> Any:
    return  originalSpeakTextInfo(quickJump.adjustTextInfoForSpeech(info), *args, **kwargs)

def _resolve(module: Any, path: str) -> Any:
    """The object that owns the last name in a dotted ``path``."""
    owner = module
    for part in path.split(".")[:-1]:
        owner = getattr(owner, part)
    return owner


#: What each BrowserNav patch replaced, by dotted path.  Kept beside the module
#: globals so a second ``initBrowserNav`` cannot overwrite a capture.
_bnOriginals: dict[str, Any] = {}


def _install_patch(module: Any, path: str, patched: Any) -> Any:
    """Install ``patched`` at ``module.path`` once, and return what it replaced.

    ``initBrowserNav`` runs from a one second timer and a reload re-executes
    this module, so a second call is reachable and must not capture our own
    wrapper as "the original": the restore would then compare against what it
    installed, find it, and write the same wrapper back, leaving that function
    patched for good.  A leftover wrapper is unwrapped through ``_aat_replaced``
    instead.  Same rule as ``_installExecuteGesturePatch`` above.
    """
    name = path.split(".")[-1]
    owner = _resolve(module, path)
    current = getattr(owner, name, None)
    if getattr(current, "__func__", current) is patched:
        # Already installed: the original is the one recorded when it went in.
        original = _bnOriginals.get(path) or getattr(patched, "_aat_replaced", None)
        if original is not None:
            _bnOriginals[path] = original
        return original
    stale = None
    if getattr(current, "_aat_load", None) is not _PATCH_LOAD:
        stale = getattr(current, "_aat_replaced", None)
    original = stale if stale is not None else current
    try:
        # ``patched`` is typed Any (every wrapper here is a plain function), so
        # marking it needs no ignore.
        patched._aat_replaced = original
        patched._aat_load = _PATCH_LOAD
    except Exception:
        log.debug(f"AudioThemes: could not mark {path}", exc_info=True)
    _bnOriginals[path] = original
    setattr(owner, name, patched)
    return original


def _same_function(left: Any, right: Any) -> bool:
    """Whether two references point at the same function.

    ``is`` on a bound method is always False: Python builds a new one on every
    access, so the comparison is made on the function behind the method.
    """
    return getattr(left, "__func__", left) is getattr(right, "__func__", right)


def _restore_patch(module: Any, path: str, original: Any, patched: Any) -> None:
    """Put ``original`` back on ``module.path``, but only when it is ours.

    Two guards, both needed.  ``original`` is ``None`` when the patch was never
    installed (``initBrowserNav`` did not run, or a capture failed), and writing
    ``None`` over a live NVDA function breaks NVDA itself.  The identity check
    keeps us from overwriting a patch another add-on installed after ours.

    ``path`` is dotted so every lookup happens inside the guard: one attribute
    that an NVDA release moved cannot stop the rest of the restore.
    """
    if original is None:
        return
    try:
        parts = path.split(".")
        owner = module
        for part in parts[:-1]:
            owner = getattr(owner, part)
        name = parts[-1]
        current = getattr(owner, name, None)
        if _same_function(current, original):
            # Already restored: a second terminate is not a conflict.
            return
        if not _same_function(current, patched):
            log.warning(
                f"AudioThemes: {path} was wrapped by another add-on after this one; "
                "leaving the chain in place"
            )
            return
        setattr(owner, name, original)
    except Exception:
        # A restore that fails leaves our wrapper in NVDA with the add-on
        # disabled.  Debug level hid that from every user's log, so it is a
        # warning: the traceback names the function that stayed patched.
        log.warning(f"AudioThemes: could not restore {path}", exc_info=True)


class BrowserNavMixin:
    """Mixin providing BrowserNav's indentation/style/QuickJump navigation.
    Inherit alongside globalPluginHandler.GlobalPlugin in the main plugin."""
    _bn_scriptCategory = "Advanced Audio Themes"
    beeper = Beeper()

    def initBrowserNav(self) -> None:
        """Call from the main GlobalPlugin.__init__ to wire up BrowserNav."""
        from .addonConfig import refreshBNEConfigCache
        refreshBNEConfigCache()
        global _activeAudioThemesPlugin
        _activeAudioThemesPlugin = self
        # The gesture hook is normally installed from core.postNvdaStartup.
        # That event fires once per NVDA run, so when the add-on is enabled
        # without a restart nothing would install it and the navigation layer
        # would stay dead.  Idempotent, so the normal path is unaffected.
        try:
            _installExecuteGesturePatch()
        except Exception:
            log.error("AudioThemes: could not hook executeGesture", exc_info=True)
        self.lastJupyterText = ""
        global originalCaretMovementScriptHelper, originalQuickNavScript, originalTableScriptHelper, original_set_selection, _original_editInBrowserNav
        global _installed_editInBrowserNav, _original_editInBrowserNavGesture
        # Every install below is idempotent, and a failure undoes the ones that
        # already ran: a half-patched BrowserNav layer is a class of functions
        # NVDA calls with nothing left that knows how to take them out again.
        try:
            originalCaretMovementScriptHelper = _install_patch(
                cursorManager, "CursorManager._caretMovementScriptHelper", preCaretMovementScriptHelper
            )
            originalQuickNavScript = _install_patch(
                browseMode, "BrowseModeTreeInterceptor._quickNavScript", preQuickNavScript
            )
            originalTableScriptHelper = _install_patch(
                documentBase,
                "DocumentWithTableNavigation._tableMovementScriptHelper",
                preTableScriptHelper,
            )
            original_set_selection = _install_patch(
                cursorManager, "CursorManager._set_selection", pre_set_selection
            )
            current_edit = getattr(editableText.EditableText, 'script_editInBrowserNav', None)
            if _installed_editInBrowserNav is None or current_edit is not _installed_editInBrowserNav:
                _original_editInBrowserNav = current_edit
                _installed_editInBrowserNav = lambda selfself, gesture: self.script_editJupyter(gesture, selfself)
            editableText.EditableText.script_editInBrowserNav = _installed_editInBrowserNav
            try:
                _original_editInBrowserNavGesture = editableText.EditableText._EditableText__gestures.get("kb:NVDA+E", _MISSING)
            except Exception:
                _original_editInBrowserNavGesture = _MISSING
            editableText.EditableText._EditableText__gestures['kb:NVDA+E'] = 'editInBrowserNav'
            quickJump.original_event_gainFocus = _install_patch(
                browseMode, "BrowseModeDocumentTreeInterceptor.event_gainFocus", quickJump.new_event_gainFocus
            )
            quickJump.originalShouldPassThrough = _install_patch(
                browseMode, "BrowseModeTreeInterceptor.shouldPassThrough", quickJump.newShouldPassThrough
            )
            quickJump.original_event_treeInterceptor_gainFocus = _install_patch(
                browseMode,
                "BrowseModeDocumentTreeInterceptor.event_treeInterceptor_gainFocus",
                quickJump.pre_event_treeInterceptor_gainFocus,
            )
            quickJump.originalGetAlternativeScript = _install_patch(
                browseMode,
                "BrowseModeDocumentTreeInterceptor.getAlternativeScript",
                quickJump.postGetAlternativeScript,
            )

            # Safe Live Region hook: verify existence before injection (NVDA 2026.1+ compat)
            if hasattr(NVDAHelper, 'nvdaControllerInternal_reportLiveRegion'):
                quickJump.originalReportLiveRegion = _install_patch(
                    NVDAHelper, "nvdaControllerInternal_reportLiveRegion", quickJump.newReportLiveRegion
                )
                log.debug("BrowserNav: Live Region Python-level hook installed.")
            else:
                quickJump.originalReportLiveRegion = None
                log.debug("BrowserNav: nvdaControllerInternal_reportLiveRegion not available in NVDAHelper; Live Region hook disabled.")
            # Destructive GC patches removed to ensure NVDA core stability
            global originalVirtualBufferHandleUpdate
            originalVirtualBufferHandleUpdate = _install_patch(
                virtualBuffers, "VirtualBuffer._handleUpdate", bnVirtualBufferHandleUpdate
            )
            global originalSpeakTextInfo
            originalSpeakTextInfo = _install_patch(speech, "speakTextInfo", bnSpeakTextInfo)
            self.injectBrowseModeKeystrokes()
        except Exception:
            log.error(
                "AudioThemes: BrowserNav patching failed; undoing what was installed",
                exc_info=True,
            )
            from contextlib import suppress
            with suppress(Exception):
                self.terminateBrowserNav()
        # Register QuickJump settings panel removed - now in settings.py tabs

    def terminateBrowserNav(self) -> None:
        """Call from the main GlobalPlugin.terminate to restore BrowserNav patches.

        Safe when ``initBrowserNav`` never ran (the call is deferred by a timer,
        so a quick enable/disable never reaches it): every restore is a no-op
        unless this module installed that exact patch.  Nothing is ever written
        as ``None`` over a live NVDA function, and a patch another add-on put
        there after ours is left alone.
        """
        global _activeAudioThemesPlugin, _original_editInBrowserNav
        _activeAudioThemesPlugin = None
        from contextlib import suppress
        _restore_patch(cursorManager, "CursorManager._caretMovementScriptHelper", originalCaretMovementScriptHelper, preCaretMovementScriptHelper)
        _restore_patch(inputCore, "InputManager.executeGesture", originalExecuteGesture, preExecuteGesture)
        _restore_patch(browseMode, "BrowseModeTreeInterceptor._quickNavScript", originalQuickNavScript, preQuickNavScript)
        _restore_patch(documentBase, "DocumentWithTableNavigation._tableMovementScriptHelper", originalTableScriptHelper, preTableScriptHelper)
        _restore_patch(cursorManager, "CursorManager._set_selection", original_set_selection, pre_set_selection)
        _restore_patch(browseMode, "BrowseModeDocumentTreeInterceptor.event_gainFocus", getattr(quickJump, "original_event_gainFocus", None), quickJump.new_event_gainFocus)
        _restore_patch(browseMode, "BrowseModeDocumentTreeInterceptor.getAlternativeScript", getattr(quickJump, "originalGetAlternativeScript", None), quickJump.postGetAlternativeScript)
        _restore_patch(browseMode, "BrowseModeTreeInterceptor.shouldPassThrough", getattr(quickJump, "originalShouldPassThrough", None), quickJump.newShouldPassThrough)
        _restore_patch(browseMode, "BrowseModeDocumentTreeInterceptor.event_treeInterceptor_gainFocus", getattr(quickJump, "original_event_treeInterceptor_gainFocus", None), quickJump.pre_event_treeInterceptor_gainFocus)
        # Safe Live Region unhook: only restore if the hook was successfully installed
        with suppress(Exception):
            _restore_patch(NVDAHelper, "nvdaControllerInternal_reportLiveRegion", getattr(quickJump, "originalReportLiveRegion", None), quickJump.newReportLiveRegion)
        _restore_patch(virtualBuffers, "VirtualBuffer._handleUpdate", originalVirtualBufferHandleUpdate, bnVirtualBufferHandleUpdate)
        _restore_patch(speech, "speakTextInfo", originalSpeakTextInfo, bnSpeakTextInfo)
        # api module patches: only ever remove what this module put there.
        with suppress(Exception):
            if getattr(api, "getCurrentURL", None) is getCurrentURL:
                if _original_api_getCurrentURL is not None:
                    api.getCurrentURL = _original_api_getCurrentURL
                else:
                    del api.getCurrentURL
        with suppress(Exception):
            if _original_api_postFocusOrURLChange is None and getattr(api, "postFocusOrURLChange", None) is _post_focus_action:
                del api.postFocusOrURLChange
        # editableText class patches
        with suppress(Exception):
            if getattr(editableText.EditableText, "script_editInBrowserNav", None) is _installed_editInBrowserNav:
                if _original_editInBrowserNav is not None:
                    editableText.EditableText.script_editInBrowserNav = _original_editInBrowserNav
                else:
                    del editableText.EditableText.script_editInBrowserNav
        with suppress(Exception):
            gestures = editableText.EditableText._EditableText__gestures
            if gestures.get("kb:NVDA+E") == "editInBrowserNav":
                if _original_editInBrowserNavGesture is _MISSING:
                    del gestures["kb:NVDA+E"]
                else:
                    gestures["kb:NVDA+E"] = _original_editInBrowserNavGesture
        with suppress(Exception):
            from core import postNvdaStartup
            postNvdaStartup.unregister(_installExecuteGesturePatch)

    def maybeAdjustOperator(self, op: Any) -> Any:
        mode = getConfig("browserMode")
        margin = getConfig("verticalAlignmentMargin")
        if mode != 0 or margin == 0:
            return op
        if op == operator.eq:
            return lambda x, y: abs(x - y) <= margin
        elif op == operator.lt:
            return lambda x, y: (y - x) > margin
        elif op == operator.gt:
            return lambda x, y: (x - y) > margin
        else:
            raise RuntimeError

    def script_moveToNextSibling(self, gesture: Any, selfself: Any) -> None:
        mode = getMode()
        # Translators: error message if next sibling couldn't be found
        errorMessage = _("No next paragraph with the same {mode} in the document").format(
            mode=BROWSE_MODES[mode])
        self.moveInBrowser(1, errorMessage, self.maybeAdjustOperator(operator.eq), selfself)

    def script_moveToPreviousSibling(self, gesture: Any, selfself: Any) -> None:
        mode = getMode()
        # Translators: error message if previous sibling couldn't be found
        errorMessage = _("No previous paragraph with the same {mode} in the document").format(
            mode=BROWSE_MODES[mode])
        self.moveInBrowser(-1, errorMessage, self.maybeAdjustOperator(operator.eq), selfself)

    def script_moveToParent(self, gesture: Any, selfself: Any) -> None:
        mode = getMode()
        rawOp = PARENT_OPERATORS[mode]
        op = self.maybeAdjustOperator(rawOp)
        # Translators: error message if parent could not be found
        errorMessage = _("No previous paragraph  with {qualifier} {mode} in the document").format(
            mode=BROWSE_MODES[mode],
            qualifier=OPERATOR_STRINGS[rawOp])
        self.moveInBrowser(-1, errorMessage, op, selfself)

    def script_moveToNextParent(self, gesture: Any, selfself: Any) -> None:
        mode = getMode()
        rawOp = PARENT_OPERATORS[mode]
        op = self.maybeAdjustOperator(rawOp)
        # Translators: error message if parent could not be found
        errorMessage = _("No next paragraph  with {qualifier} {mode} in the document").format(
            mode=BROWSE_MODES[mode],
            qualifier=OPERATOR_STRINGS[rawOp])
        self.moveInBrowser(1, errorMessage, op, selfself)


    def script_moveToChild(self, gesture: Any, selfself: Any) -> None:
        mode = getMode()
        rawOp = CHILD_OPERATORS[mode]
        op = self.maybeAdjustOperator(rawOp)
        # Translators: error message if child could not be found
        errorMessage = _("No next paragraph  with {qualifier} {mode} in the document").format(
            mode=BROWSE_MODES[mode],
            qualifier=OPERATOR_STRINGS[rawOp])
        self.moveInBrowser(1, errorMessage, op, selfself)

    def script_moveToPreviousChild(self, gesture: Any, selfself: Any) -> None:
        mode = getMode()
        rawOp = CHILD_OPERATORS[mode]
        op = self.maybeAdjustOperator(rawOp)
        # Translators: error message if child could not be found
        errorMessage = _("No previous paragraph  with {qualifier} {mode} in the document").format(
            mode=BROWSE_MODES[mode],
            qualifier=OPERATOR_STRINGS[rawOp])
        self.moveInBrowser(-1, errorMessage, op, selfself)

    def script_rotor(self, gesture: Any, selfself: Any) -> None:
        mode = getMode()
        mode = (mode + 1) % len(BROWSE_MODES)
        setConfig("browserMode", mode)
        ui.message(_("BrowserNav navigates by {mode}").format(mode=BROWSE_MODES[mode]))

    def generateBrowseModeExtractors(self, selfself: Any) -> tuple[Any, ...]:
        textInfo = selfself.selection
        geckoMode = isinstance(textInfo, Gecko_ia2_TextInfo)
        #geckoMode = False
        if geckoMode:
            document = utils.getIA2Document(textInfo)
            documentHolder = utils.DocumentHolder(document)
        mode = getConfig("browserMode")
        if mode == 0:
            # horizontal offset
            extractFormattingFunc = lambda x: None
            if geckoMode:
                extractIndentFunc: Any = lambda textInfo,x: utils.getGeckoParagraphIndent(textInfo, documentHolder)
            else:
                extractIndentFunc= lambda textInfo,x: getSimpleHorizontalOffset(textInfo)
            extractStyleFunc: Any = lambda x,y: None
        elif mode in [1,2]:
            extractFormattingFunc = lambda textInfo: getFormatting(textInfo)
            extractIndentFunc = getFontSize
            if mode == 1:
                # Font size only
                extractStyleFunc = lambda textInfo, formatting: None
            else:
                # Both font fsize and style
                extractStyleFunc = lambda textInfo, formatting: self.formattingToStyle(formatting)
        return (
            extractFormattingFunc,
            extractIndentFunc,
            extractStyleFunc
        )

    def formattingToStyle(self, formatting: Any) -> tuple[Any, ...]:
        result = []
        if getConfig("useFontFamily"):
            result.append(formatting.get("font-family", None))
        if getConfig("useColor"):
            result.append(formatting.get("color", None))
        if getConfig("useBackgroundColor"):
            result.append(formatting.get("background-color", None))
        if getConfig("useBoldItalic"):
            result.append(formatting.get("bold", None))
            result.append(formatting.get("italic", None))
        return tuple(result)

    def moveInBrowser(self, increment: int, errorMessage: str, op: Any, selfself: Any) -> None:
        (
            extractFormattingFunc,
            extractIndentFunc,
            extractStyleFunc
        ) = self.generateBrowseModeExtractors(selfself)

        textInfo = selfself.selection.copy()
        textInfo.collapse()
        mylog(f"start: {textInfo.text}")
        textInfo.expand(textInfos.UNIT_PARAGRAPH)
        origFormatting = extractFormattingFunc(textInfo)
        origIndent = extractIndentFunc(textInfo, origFormatting)
        origStyle = extractStyleFunc(textInfo, origFormatting)
        mylog(f"origIndent={str(origIndent)}")
        distance = 0
        while True:
            result =textInfo.move(textInfos.UNIT_PARAGRAPH, increment)
            if result == 0:
                return endOfDocument(errorMessage)
            textInfo.expand(textInfos.UNIT_PARAGRAPH)
            text = textInfo.text
            if speech.isBlank(text):
                continue
            formatting = extractFormattingFunc(textInfo)
            indent = extractIndentFunc(textInfo, formatting)
            style = extractStyleFunc(textInfo, formatting)
            mylog(f'@{distance} text: {textInfo.text}')
            mylog(f'indent={str(indent)}')
            if style == origStyle:
                mylog("Styles math!")
                if op(indent, origIndent):
                    self.beeper.simpleCrackle(distance, volume=getConfig("crackleVolume"))
                    speech.speakTextInfo(textInfo, reason=REASON_CARET)
                    textInfo.collapse()
                    textInfo.updateCaret()
                    selfself.selection = textInfo
                    return
            distance += 1

    def findByRole(self, direction: Any, roles: Any, errorMessage: Any, newMethod: bool = False) -> None:
        focus_obj = api.getFocusObject()
        if not focus_obj or not focus_obj.treeInterceptor:
            endOfDocument(errorMessage)
            return
        focus = focus_obj.treeInterceptor
        textInfo = focus.makeTextInfo(textInfos.POSITION_CARET)
        textInfo.expand(textInfos.UNIT_PARAGRAPH)
        distance = 0
        while True:
            distance += 1
            textInfo.collapse()
            result = textInfo.move(textInfos.UNIT_PARAGRAPH, direction)
            if result == 0:
                endOfDocument(errorMessage)
                return
            textInfo.expand(textInfos.UNIT_PARAGRAPH)
            if not newMethod:
                obj = textInfo.NVDAObjectAtStart
                testResult =  obj is not None and obj.role in roles
            else:
                testResult = isRolePresent(textInfo, roles)
            if testResult:
                textInfo.updateCaret()
                self.beeper.simpleCrackle(distance, volume=getConfig("crackleVolume"))
                speech.speakTextInfo(textInfo, reason=REASON_CARET)
                textInfo.collapse()
                focus._set_selection(textInfo)
                return

    def scrollToAll(self, direction: Any, message: Any) -> None:
        ui.message(message)
        focus_obj = api.getFocusObject()
        if not focus_obj or not focus_obj.treeInterceptor:
            return
        focus = focus_obj.treeInterceptor
        textInfo = focus.makeTextInfo(textInfos.POSITION_CARET)
        textInfo.expand(textInfos.UNIT_PARAGRAPH)
        textInfo.collapse()
        distance = 0
        while True:
            distance += 1
            #textInfo.collapse()
            result = textInfo.move(textInfos.UNIT_PARAGRAPH, direction)
            if result == 0:
                ui.message(_("Done."))
                return
            #textInfo.expand(textInfos.UNIT_PARAGRAPH)
            textInfo.NVDAObjectAtStart.scrollIntoView()

    #blacklistKeys = {"_startOfNode", "_endOfNode"}
    whitelistKeys = "color,font-family,font-size,bold,italic,strikethrough,underline".split(",")
    def compareFormatFields(self, f1: Any, f2: Any) -> bool:
        # Note: the old blacklist-based comparison was disabled because it relied on self.blacklistKeys, which no
        # longer exists (see the commented-out definition above); only the whitelist below is used.
        for key in self.whitelistKeys:
            if key not in f1 and key not in f2:
                continue
            try:
                if f1[key] != f2[key]:
                    return False
            except KeyError:
                mylog(f"KeyError during comparison; key={key} f1={key in f1} f2={key in f2}")
                return False

        return True

    def findFormatChange(self, selfself: Any, direction: Any, errorMessage: Any) -> None:
        mylog(f"findFormatChange direction={direction}")
        caretInfo = selfself.makeTextInfo(textInfos.POSITION_CARET)
        caretInfo.collapse()
        paragraphInfo = caretInfo.copy()
        paragraphInfo.expand(textInfos.UNIT_PARAGRAPH)
        textInfo = paragraphInfo.copy()
        paragraphInfo.collapse()
        textInfo.setEndPoint(caretInfo, 'startToStart' if direction > 0 else "endToEnd")
        formatConfig=_bne_cached_doc_formatting
        formatInfo = caretInfo.copy()
        formatInfo.move(textInfos.UNIT_CHARACTER, 1, endPoint="end")
        fields = formatInfo.getTextWithFields(formatConfig)
        fields = [field
            for field in fields
            if (
                isinstance(field, textInfos.FieldCommand)
                and field.command == 'formatChange'
            )
        ]
        if len(fields) == 0:
            raise Exception("No formatting information available at the cursor!")
        originalFormat = fields[0]
        mylog(f"originalFormat={originalFormat}")
        while True:
            fields = textInfo.getTextWithFields(formatConfig)
            fields = [field
                for field in fields
                if (
                    isinstance(field, textInfos.FieldCommand)
                    and field.command == 'formatChange'
                )
                or isinstance(field, str)
            ]
            if len(fields) == 0:
                # This happens if curssor at the beginning of paragraph and we're moving back. Well, just go directly to the previous paragraph, nothing to do in this one.
                pass
            else:
                if not  isinstance(fields[0], textInfos.FieldCommand):
                    raise Exception("No formatting information found at cursor!")
                if not isinstance(fields[-1], str):
                    raise Exception("Formatting information found in the end - unexpected!")
                if direction < 0:
                    # First we swap the order of each format-string pair
                    # Second we invert the whole list
                    mylog("Inverting for backward search")
                    mylog(f"fields={fields}")
                    newFields = []
                    for (p1, p2) in pairUp([
                        (k, list(g))
                        for (k, g) in itertools.groupby(fields, key=type)
                    ]):
                        mylog(f"p2={p2}")
                        (k1, g1) = p1
                        g1 = list(g1)
                        mylog(f"p1={p1}")
                        mylog(f"g1={g1}")
                        if   k1 != textInfos.FieldCommand:
                            raise Exception("Corrupted order of format fields!")
                        if p2 is not None:
                            mylog("p2 is not None")
                            (k2, g2) = p2
                            if k2 is not str:
                                raise Exception("Corrupted order of format fields!")
                            newFields.extend(list(g2)[::-1])
                            mylog("After extending g2")
                            mylog(str(newFields))
                        newFields.extend(list(g1)[::-1])
                        mylog("After extending g1")
                        mylog(str(newFields))

                    mylog("Before inversion")
                    mylog("\n".join(map(str, fields)))
                    fields = newFields[::-1]
                    mylog("After inversion")
                    mylog("\n".join(map(str, fields)))
                    mylog("###")

                adjustment = 0
                beginAdjustment = endAdjustment = None
                for field in fields:
                    if isinstance(field, textInfos.FieldCommand):
                        mylog(f"Field: {field}")
                        #if field != originalFormat:
                        if not self.compareFormatFields(field.field, originalFormat.field):
                            #Bingo! But we still need to keep going to find the end of that piece with different formatting
                            beginAdjustment = adjustment
                            mylog(f"beginAdjustment={beginAdjustment}")
                    elif isinstance(field, str):
                        mylog(f"'{field}'")
                        oldAdjustment = adjustment
                        adjustment += len(field)
                        mylog(f"old={oldAdjustment} adjustment={adjustment}")
                        if beginAdjustment is not None:
                            # Now really bingo!
                            endAdjustment = adjustment
                            mylog(f"endAdjustment={endAdjustment}")
                            break
                    else:
                        raise Exception("Impossible!")
                if beginAdjustment is not None:
                    # Found format change in this paragraph
                    if endAdjustment is None:
                        raise Exception("Found the beginning of format change, but failed to find the end!")
                    caretInfo.move(textInfos.UNIT_CHARACTER, direction * beginAdjustment)
                    caretInfo.move(textInfos.UNIT_CHARACTER, direction * (endAdjustment - beginAdjustment), endPoint="end" if direction > 0 else "start")
                    caretInfo.updateCaret()
                    selfself.selection = caretInfo
                    speech.speakTextInfo(caretInfo, reason=REASON_CARET)
                    return
            if True:
                # Now move to the next paragraph
                mylog("nextParagraph!")
                if direction < 0:
                    # If moving back, then position caret at the beginning of the following paragraph, since we'll be computing adjustment from the end
                    caretInfo = paragraphInfo.copy()
                result = paragraphInfo.move(textInfos.UNIT_PARAGRAPH, direction)
                if result == 0:
                    endOfDocument(_("No next format change!"))
                    return
                textInfo = paragraphInfo.copy()
                textInfo.expand(textInfos.UNIT_PARAGRAPH)
                mylog(f"paragraph: {textInfo.text}")
                if direction > 0:
                    caretInfo = paragraphInfo.copy()



    def findByControlField(self, direction: Any, role: Any, errorMessage: Any) -> None:
        def getUniqueId(info: Any) -> Any:
            fields = info.getTextWithFields()
            for field in fields:
                if (
                    isinstance(field, textInfos.FieldCommand)
                    and field.command == "controlStart"
                    and "role" in field.field
                    and field.field['role'] == role
                ):
                    return field.field.get('uniqueID', 0)
            return None
        focusObj = api.getFocusObject()
        if focusObj is None or focusObj.treeInterceptor is None:
            endOfDocument(errorMessage)
            return
        focus = focusObj.treeInterceptor
        textInfo = focus.makeTextInfo(textInfos.POSITION_CARET)
        textInfo.expand(textInfos.UNIT_PARAGRAPH)
        originalId = getUniqueId(textInfo)
        distance = 0
        while True:
            distance += 1
            textInfo.collapse()
            result = textInfo.move(textInfos.UNIT_PARAGRAPH, direction)
            if result == 0:
                endOfDocument(errorMessage)
                return
            textInfo.expand(textInfos.UNIT_PARAGRAPH)
            newId = getUniqueId(textInfo)
            if newId is not None and (newId != originalId):
                textInfo.updateCaret()
                self.beeper.simpleCrackle(distance, volume=getConfig("crackleVolume"))
                speech.speakTextInfo(textInfo, reason=REASON_CARET)
                textInfo.collapse()
                focus._set_selection(textInfo)
                return

    def script_editJupyter(self, gesture: Any, selfself: Any) -> None:
        # global jupyterUpdateInProgress
        if jupyterUpdateInProgress:
            ui.message(_("Jupyter cell update in progress!"))
            self.beeper.fancyBeep("AF#", length=100, left=20, right=20)
            return
        fg=winUser.getForegroundWindow()
        focus = api.getFocusObject()
        if focus is None or focus.appModule is None:
            ui.message(_("No focused application."))
            return
        appName = focus.appModule.appName
        if appName == 'nvda':
            ui.message(_("Cannot edit in this window."))
            return
        url = api.getCurrentURL()
        hackerRankMode =  re.search(r"^https://www.hackerrank.com/", url or "") is not None
        googleCollabMode =  re.search(r"^https://colab.research.google.com/", url or "") is not None
        if isinstance(selfself, editableText.EditableText):
            obj = selfself
        elif not config.conf["virtualBuffers"]["autoFocusFocusableElements"]:
            # We need to temporarily disable NVDA setting "Browse Mode > Automatic focus mode for focus changes"
            # Since we are going to focus current editable and don't want to enter focus mode.
            originalAutoPassThrough = config.conf["virtualBuffers"]["autoPassThroughOnFocusChange"]
            config.conf["virtualBuffers"]["autoPassThroughOnFocusChange"] = False
            with ExitStack() as stack:
                # return original value upon exiting this function
                # Actually sometimes focus events come in delayed, so we need to wait still a little longer, hence delaying for 1 second after exiting.
                def restoreAutoPassThrough() -> None:
                    config.conf["virtualBuffers"]["autoPassThroughOnFocusChange"] =             originalAutoPassThrough
                def restoreAutoPassThroughDelayed() -> None:
                    core.callLater(1000, restoreAutoPassThrough)
                stack.callback(restoreAutoPassThroughDelayed)

            selfself._focusLastFocusableObject()
            try:
                obj = selfself._lastFocusableObj
            except AttributeError:
                obj = selfself.currentFocusableNVDAObject
            timeout = time.time() + 2
            # Wait until the element we'd like to focus is actually focused
            while True:
                if time.time() > timeout:
                    raise EditBoxUpdateError(_("Timeout while trying to focus current edit box."))
                focus = api.getFocusObject()
                if obj.IA2UniqueID == focus.IA2UniqueID:
                    break
                time.sleep(10/1000) # sleep a bit to make sure that this object has properly focused
                api.processPendingEvents(processEventQueue=True)
        else:
            obj=selfself.currentNVDAObject
        if obj.role != ROLE_EDITABLETEXT:
            ui.message(_("Not editable"))
            return
        uniqueID = obj.IA2UniqueID
        self.startInjectingKeystrokes()
        try:
            kbdLeft.send()
            kbdRight.send()
            kbdControlShiftHome.send()
            preText = self.getSelection()
            kbdControlA.send()
            text = self.getSelection()
            kbdControlHome.send()
        except NoSelectionError:
            self.endInjectingKeystrokes()
            core.callLater(
                100,
                speech.speak,
                [_("Cannot copy text out of edit box. Please make sure edit box is not empty and not read-only!")],
            )
            raise
        finally:
            self.endInjectingKeystrokes()
        if (uniqueID is not None) and (uniqueID != 0):
            focus = api.getFocusObject()
            if uniqueID != focus.IA2UniqueID:
                message = _("Warning! While copying text out of edit box, focused element on the page has changed. Please try again.")
                gui.messageBox(message)
                return
        if (len(text) == 0) or len(preText) == 0:
            ui.message(_("Failed to copy text from semi-accessible edit-box. Please make sure edit box is not empty."))
            return
        preLines = preText.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        cursorLine = len(preLines) - 1
        cursorColumn = len(preLines[-1])
        def getFocusObjectVerified() -> Any:
                focus = api.getFocusObject()
                if focus.role != ROLE_EDITABLETEXT:
                    raise EditBoxUpdateError(_("Browser state has changed. Focused element is not an edit box. Role: %d.") % focus.role)
                if (uniqueID is not None) and (uniqueID != 0):
                    if uniqueID != focus.IA2UniqueID:
                        raise EditBoxUpdateError(_("Browser state has changed. Different element on the page is now focused."))
                return focus

        def makeVkInput(vkCodes: Any) -> list[Any]:
            result = []
            if not isinstance(vkCodes, list):
                vkCodes = [vkCodes]
            for vk in vkCodes:
                input = winUser.Input(type=winUser.INPUT_KEYBOARD)
                input.ii.ki.wVk = vk
                result.append(input)
            for vk in reversed(vkCodes):
                input = winUser.Input(type=winUser.INPUT_KEYBOARD)
                input.ii.ki.wVk = vk
                input.ii.ki.dwFlags = winUser.KEYEVENTF_KEYUP
                result.append(input)
            return result

        def goToPosition(lineNum: int, columnNum: int) -> None:
            # This function is too slow for line numbers > 1000.
            # This is probably due to slow performance of Python's marshalling complex arguments to native Windows DLL
            # This is a good candidate to rewrite in a native code and supply in a tiny DLL file
            mylog(f"Pressing arrows to go to line={lineNum}, col={columnNum}")
            inputs = []
            inputs.extend(makeVkInput(winUser.VK_DOWN) * lineNum)
            inputs.extend(makeVkInput(winUser.VK_RIGHT) * columnNum)
            with keyboardHandler.ignoreInjection():
                winUser.SendInput(inputs)

        def updateText(
            result: Any,
            text: Any,
            hasChanged: Any,
            cursorLine: int,
            cursorColumn: int,
            keystroke: Any,
        ) -> Iterator[Any]:
            mylog(f"hasChanged={hasChanged}")
            global jupyterUpdateInProgress
            jupyterUpdateInProgress = True
            self.lastJupyterText = text
            timeoutSeconds = 5
            timeout = time.time() + timeoutSeconds
            blockAllKeys(timeoutSeconds)
            try:
              # step 1. wait for all modifiers to be released
                try:
                    yield from utils.waitForModifiersToBeReleased(5)
                except TimeoutError as e:
                    raise EditBoxUpdateError(_("Timed out during release modifiers stage"), e) from e
              # Step 2: switch back to that browser window
                while  winUser.getForegroundWindow() != fg:
                    if time.time() > timeout:
                        raise EditBoxUpdateError(_("Timed out during switch to browser window stage"))
                    winUser.setForegroundWindow(fg)
                    winUser.setFocus(fg)
                    yield 1
              # Step 2.1: Ensure that the browser window is fully focused.
                if True:
                    # This is needed sometimes for Firefox - switching to it takes hundreds of milliseconds, especially when jupyter cells are large.
                    # This also proves necessary for Chrome on some websites like Jupyter
                    obj.setFocus()
                    #step21timeout = time.time() + 1 # Leave 1 second for this step
                    goodCounter = 0
                    roles = []
                    kbdControlHome.send()
                    while True:
                        if time.time() > timeout:
                            raise EditBoxUpdateError(_("Timed out during switch to window stage"))
                        focus = api.getFocusObject()
                        roles.append(focus.role)
                        if focus.role in [
                            ROLE_PANE,
                            ROLE_FRAME,
                            ROLE_DOCUMENT,
                        ]:
                            # All good, Firefox is burning cpu, keep sleeping!
                            yield 10
                            goodCounter = 0
                            continue
                        elif focus.role == ROLE_EDITABLETEXT:
                            goodCounter += 1
                            if goodCounter > 10:
                                if _at_is_sound_suppressed("browsernav"):
                                    break
                                try:
                                    from .. import frenzy
                                    df = frenzy.get_ducking_factor("browsernav")
                                    if df < 1.0:
                                        tones.beep(1000, 100, left=int(25*df), right=int(25*df))
                                    else:
                                        tones.beep(1000, 100)
                                except Exception:
                                    tones.beep(1000, 100)
                                break
                            yield 10
                        else:
                            raise EditBoxUpdateError(_("Error during switch to window stage, focused element role is %d") % focus.role)
              # Step 2.2: Ensure that the same edit box is focused
                if (uniqueID is not None) and (uniqueID != 0):
                    focus = api.getFocusObject()
                    if uniqueID != focus.IA2UniqueID:
                        message = _("Error! When switching back to browser window, a different edit box is focused.")
                        raise EditBoxUpdateError(message)

              # Step 3: start sending keys
                self.startInjectingKeystrokes()
                try:
                    shortTextMode = len(text) < 5
                    if not shortTextMode:
                        firstChar = text[0]
                  # Step 3.1. Select all and paste
                    if hasChanged:
                        self.copyToClip(text)
                        kbdControlA.send()
                        if hackerRankMode:
                            yield 100
                        elif googleCollabMode:
                            yield 300
                        kbdControlV.send()
                  # Step 3.2. Select first character and copy to clip and wait to assure that edit box has processed the previous paste
                    if  hasChanged and not shortTextMode:
                        kbdControlHome.send()
                        kbdShiftRight.send()
                        kbdControlC.send()
                  # Step 3.3: Position cursor to synchronize with edit text window cursor
                    kbdControlHome.send()
                    goToPosition(cursorLine, cursorColumn)
                  # Step 3.4: Wait for clipbord to be updated to make sure we can flush clipboard
                  # (disabled: this wait/sleep step is intentionally skipped)
                finally:
                    # Step 3.3. the sleep-to-propagate delay was disabled: it used to defer endInjectingKeystrokes in
                    # short-text mode (without it, the previous value with ` was sometimes used, or the original
                    # clipboard contents got pasted). The disabled implementation is preserved in the git history.
                    def watchAndRestoreClipboard() -> Iterator[Any]:
                        if not hasChanged:
                            return
                        if shortTextMode:
                            yield 1000
                            self.endInjectingKeystrokes()
                            return
                        t0 = time.time()
                        timeout = t0 + 3
                        newLineRegexp = re.compile(r"[\r\n]+")
                        while time.time() <= timeout:
                            yield 20
                            try:
                                newText = api.getClipData()
                            except PermissionError:
                                continue
                            if newText == text:
                                # still same text in clipboard => wait a bit longer
                                continue
                            elif (
                                newText == firstChar
                                or (
                                    newLineRegexp.match(firstChar) is not None
                                    and newLineRegexp.match(newText) is not None
                                )
                            ):
                                # Bingo! First char has appeared in clipboard. Restoring original clipboard state and exiting
                                clipboard.deleteEntryFromClipboardHistory(firstChar, maxEntries=1)
                                self.endInjectingKeystrokes()
                                return
                            else:
                                # Something else found in clipboard - likely user has already copied something there. So just exit without restoring state
                                # Demoted from log.error: NVDA's logHandler beeps on ERROR records, and the
                                # previous four lines wrote the full clipboard content into nvda.log.
                                log.debug(
                                    "AudioThemes: clipboard watch stopped - unexpected clipboard content "
                                    "(edit text %d chars, clipboard %d chars); exiting without restoring state.",
                                    len(text), len(newText),
                                )
                                return
                        # Demoted from log.error: this is a normal edge case (the first-character copy
                        # confirmation simply never arrived), not a crash, and ERROR records beep.
                        log.warning(
                            "AudioThemes: clipboard watch timed out after 3 seconds waiting for the "
                            "first-character copy confirmation."
                        )
                        # Timeout: the loop can only reach this point while the clipboard still holds
                        # our injected text (any user copy or the first-character confirmation exits
                        # earlier), so restore the user's original clipboard instead of leaving the
                        # injected edit text behind.
                        self.endInjectingKeystrokes()
                    utils.executeAsynchronously(watchAndRestoreClipboard())
                    
              # Step 4: send the original keystroke, e.g. Control+Enter
                if keystroke is not None:
                    keystroke.send()
              # Step 4.2: Verify again that the right edit box is focused
                if (uniqueID is not None) and (uniqueID != 0):
                    focus = api.getFocusObject()
                    if uniqueID != focus.IA2UniqueID:
                        message = _("Error! Focused element on the page has changed while pasting updated text. Possibly content of a different edit box has changed. Please inspect edit boxes manually and undo if needed.")
                        raise EditBoxUpdateError(message)

            except EditBoxUpdateError as e:
                tones.player.stop()
                unblockAllKeys()
                jupyterUpdateInProgress = False
                #self.copyToClip(text)
                message = ("BrowserNav failed to update edit box.")
                message += "\n" + str(e)
                message += "\n" + _("Last edited text has been copied to the clipboard.")
                gui.messageBox(message)
            finally:
                unblockAllKeys()
                jupyterUpdateInProgress = False

        self.popupEditTextDialog(
            text, cursorLine, cursorColumn,
            lambda result, text, hasChanged, cursorLine, cursorColumn, keystroke: utils.executeAsynchronously(updateText(result, text, hasChanged, cursorLine, cursorColumn, keystroke))
        )

    def script_copyJupyterText(self, gesture: Any, selfself: Any) -> None:
        if len(self.lastJupyterText) > 0:
            self.copyToClip(self.lastJupyterText)
            ui.message(_("Last Jupyter text has been copied to clipboard."))
        else:
            ui.message(_("No last Jupyter text., or last Jupyter text is empty."))

    def startInjectingKeystrokes(self) -> None:
        self.restoreKeyboardState()
        try:
            self.clipboardBackup = api.getClipData()
        except OSError:
            core.callLater(
                100,
                speech.speak,
                [_("Failed to read clipboard data. Please make sure clipboard is not empty - copy some text to clipboard.")],
            )
            raise

    def endInjectingKeystrokes(self) -> None:
        self.copyToClip(self.clipboardBackup)

    def restoreKeyboardState(self) -> None:
        """
        Most likely this class is called from within a gesture. This means that Some of the modifiers, like
        Shift, Control, Alt are pressed at the moment.
        We need to virtually release them in order to send other keystrokes to VSCode.
        """
        modifiers = [winUser.VK_LCONTROL, winUser.VK_RCONTROL,
            winUser.VK_LSHIFT, winUser.VK_RSHIFT, winUser.VK_LMENU,
            winUser.VK_RMENU, winUser.VK_LWIN, winUser.VK_RWIN, ]
        for k in modifiers:
            if winUser.getKeyState(k) & 32768:
                winUser.keybd_event(k, 0, 2, 0)

    def copyToClip(self, text: Any) -> None:
        lastException = None
        for _i in range(10):
            try:
                clipboard.ephemeralCopyToClip(text)
                return
            except PermissionError as e:
                lastException = e
                wx.Yield()
                continue
        raise Exception(lastException)

    def getSelection(self) -> Any:
        self.copyToClip(controlCharacter)
        t0 = time.time()
        timeout = t0+3
        lastControlCTimestamp: float = 0
        while True:
            if time.time() - lastControlCTimestamp > 1:
                lastControlCTimestamp = time.time()
                kbdControlC.send()
            if time.time() > timeout:
                raise NoSelectionError("Time out while trying to copy data out of application.")

            try:
                data = api.getClipData()
            except PermissionError:
                wx.Yield()
                continue
            if data != controlCharacter:
                # Sleep for testing - otherwise clipboard history doesn't even notice new item
                #time.sleep(1)
                #core.callLater(1000, clipboard.deleteEntryFromClipboardHistory, data)
                clipboard.deleteEntryFromClipboardHistory(data, maxEntries=1)
                # self.endInjectingKeystrokes() will be called outside 
                return data
            wx.Yield()
            time.sleep(10/1000)

    def popupEditTextDialog(self, text: Any, cursorLine: int, cursorColumn: int, onTextComplete: Any) -> None:
        gui.mainFrame.prePopup()
        d = EditTextDialog(gui.mainFrame, text, cursorLine, cursorColumn, onTextComplete)
        d.Show()
        gui.mainFrame.postPopup()
        # d is non-modal; it will be destroyed when the user closes it

    def script_toggleOption(self, gesture: Any, selfself: Any, option: Any, messages: Any) -> None:
        setConfig(option, not getConfig(option))
        message = messages[int(getConfig(option))]
        ui.message(message)

    def script_goBack(self, gesture: Any, selfself: Any) -> None:
        try:
            sh = selfself.selectionHistory
        except AttributeError:
            endOfDocument(_("No cursor history available"))
            return
        try:
            info = sh.goBack(selfself.selection)
        except  IndexError:
            endOfDocument(_("Cannot go back any more"))
            return
        expandInfo = info.copy()
        expandInfo.expand(textInfos.UNIT_PARAGRAPH)
        speech.speakTextInfo(expandInfo, unit=textInfos.UNIT_PARAGRAPH, reason=REASON_CARET)
        original_set_selection(selfself, info)

    def injectBrowseModeKeystroke(self, keystrokes: Any, funcName: Any, script: Any = None, doc: Any = None) -> None:
        gp = self
        cls = browseMode.BrowseModeTreeInterceptor
        scriptFuncName = "script_" + funcName
        if script is None:
            gpFunc = getattr(gp, scriptFuncName)
            script = lambda selfself, gesture: gpFunc(gesture, selfself)
        script.__name__ = scriptFuncName
        script.category = "Advanced Audio Themes"
        if doc is not None:
            script.__doc__ = doc
        # Recorded before the write, so the cleanup can put back what NVDA (or
        # another add-on) had there and only take back what is still ours.
        self._injectedBrowseScripts.append((cls, scriptFuncName, script, getattr(cls, scriptFuncName, _MISSING)))
        setattr(cls, scriptFuncName, script)
        if not isinstance(keystrokes, list):
            keystrokes = [keystrokes]
        for keystroke in keystrokes:
            gestures = cls._BrowseModeTreeInterceptor__gestures
            self._injectedBrowseGestures.append((cls, keystroke, funcName, gestures.get(keystroke, _MISSING)))
            gestures[keystroke] = funcName

    def removeBrowseModeKeystrokes(self) -> None:
        """Take the scripts and keystrokes this add-on added off NVDA's class.

        They live on ``BrowseModeTreeInterceptor`` itself, so leaving them there
        keeps NVDA's browse mode bound to a plugin that no longer exists: the
        keys still resolve, the script still runs, and any add-on that wants
        one of those keys never gets it.  Nothing is removed unless it is still
        what was installed; a value another add-on put there is left alone and
        the fact is logged.
        """
        kept: list[Any] = []
        for cls, keystroke, funcName, previous in reversed(getattr(self, "_injectedBrowseGestures", [])):
            try:
                gestures = cls._BrowseModeTreeInterceptor__gestures
                if gestures.get(keystroke, _MISSING) != funcName:
                    log.warning(
                        f"AudioThemes: the browse-mode key {keystroke} was changed by another "
                        "add-on after this one; leaving it in place"
                    )
                    kept.append((cls, keystroke, funcName, previous))
                    continue
                if previous is _MISSING:
                    del gestures[keystroke]
                else:
                    gestures[keystroke] = previous
            except Exception:
                log.warning(f"AudioThemes: could not remove the browse-mode key {keystroke}", exc_info=True)
        kept.reverse()
        self._injectedBrowseGestures = kept

        kept_scripts: list[Any] = []
        for cls, scriptFuncName, script, previous in reversed(getattr(self, "_injectedBrowseScripts", [])):
            try:
                if getattr(cls, scriptFuncName, None) is not script:
                    log.warning(
                        f"AudioThemes: {scriptFuncName} was replaced by another add-on after "
                        "this one; leaving it in place"
                    )
                    kept_scripts.append((cls, scriptFuncName, script, previous))
                    continue
                if previous is _MISSING:
                    delattr(cls, scriptFuncName)
                else:
                    setattr(cls, scriptFuncName, previous)
            except Exception:
                log.warning(f"AudioThemes: could not remove {scriptFuncName}", exc_info=True)
        kept_scripts.reverse()
        self._injectedBrowseScripts = kept_scripts

    def injectBrowseModeKeystrokes(self) -> None:
        # A repeat run (the timer, then a reload) must not stack a second copy
        # of the same scripts on NVDA's class.
        self.removeBrowseModeKeystrokes()
      # Indentation navigation
        self.injectBrowseModeKeystroke(
            "kb:NVDA+Alt+DownArrow",
            "moveToNextSibling",
            doc=_("Moves to next sibling in browser"))
        self.injectBrowseModeKeystroke(
            "kb:NVDA+Alt+UpArrow",
            "moveToPreviousSibling",
            doc=_("Moves to previous sibling in browser"))
        self.injectBrowseModeKeystroke(
            ["kb:NVDA+Alt+LeftArrow"],
            "moveToParent",
            doc=_("Moves to next parent in browser"))
        self.injectBrowseModeKeystroke(
            ["kb:NVDA+Control+Alt+LeftArrow"],
            "moveToNextParent",
            doc=_("Moves to next parent in browser"))
        self.injectBrowseModeKeystroke(
            ["kb:NVDA+Alt+RightArrow"],
            "moveToChild",
            doc=_("Moves to next child in browser"))
        self.injectBrowseModeKeystroke(
            ["kb:NVDA+Control+Alt+RightArrow"],
            "moveToPreviousChild",
            doc=_("Moves to previous child in browser"))
      #Rotor
        self.injectBrowseModeKeystroke(
            "kb:NVDA+O",
            "rotor",
            doc=_("Adjusts BrowserNav rotor"))

      # QuickJump 1 bookmarks
        self.injectBrowseModeKeystroke(
            "kb:J",
            "quickJumpForward",
            script=lambda selfself, gesture: quickJump.quickJump(selfself, gesture, quickJump.BookmarkCategory.QUICK_JUMP, 1,  _("No next QuickJump result. To configure QuickJump rules, please go to BrowserNav settings in NVDA configuration window.")),
            doc=_("QuickJump forward according to BrowserNav QuickJump bookmarks; please check browserNav configuration panel for the list of bookmarks."))
        self.injectBrowseModeKeystroke(
            "kb:Shift+J",
            "quickJumpBack",
            script=lambda selfself, gesture: quickJump.quickJump(selfself, gesture, quickJump.BookmarkCategory.QUICK_JUMP, -1,  _("No next QuickJump result. To configure QuickJump rules, please go to BrowserNav settings in NVDA configuration window.")),
            doc=_("QuickJump back according to BrowserNav QuickJump bookmarks; please check browserNav configuration panel for the list of bookmarks."))
      # AutoClick
        self.injectBrowseModeKeystroke(
            "kb:Alt+J",
            "autoClick",
            script=lambda selfself, gesture: quickJump.autoClick(selfself, gesture, quickJump.BookmarkCategory.QUICK_CLICK),
            doc=_("AutoClick  according to BrowserNav AutoClick bookmark; please check browserNav configuration panel for the list of bookmarks."))
        self.injectBrowseModeKeystroke(
            [],
            "autoClick2",
            script=lambda selfself, gesture: quickJump.autoClick(selfself, gesture, quickJump.BookmarkCategory.QUICK_CLICK_2),
            doc=_("AutoClick  according to BrowserNav AutoClick2 bookmark; please check browserNav configuration panel for the list of bookmarks."))
        self.injectBrowseModeKeystroke(
            [],
            "autoClick3",
            script=lambda selfself, gesture: quickJump.autoClick(selfself, gesture, quickJump.BookmarkCategory.QUICK_CLICK_3),
            doc=_("AutoClick  according to BrowserNav AutoClick3 bookmark; please check browserNav configuration panel for the list of bookmarks."))
      # Hierarchical
        for letter in "`1234567890":
            try:
                level = int(letter)
                if level == 0:
                    level = 10
                levelStr = _("at level {level}").format(level=level)
            except ValueError:
                level = None
                levelStr = ""
            self.injectBrowseModeKeystroke(
                f"kb:Alt+{letter}",
                f"hierarchicalQuickJumpForward{level}",
                script=lambda selfself, gesture, level=level, levelStr=levelStr: quickJump.hierarchicalQuickJump(
                    selfself,
                    gesture,
                    quickJump.BookmarkCategory.HIERARCHICAL,
                    direction=1,
                    level=level - 1 if level is not None else None,
                    unbounded=False,
                    errorMsg=_("No next hierarchical bookmark {levelStr}").format(levelStr=levelStr)
                ),
                doc=_("Jump to next hierarchical bookmark {levelStr}; please check browserNav configuration panel for hierarchical bookmark configuration.").format(
                    levelStr=levelStr
                ))
            self.injectBrowseModeKeystroke(
                f"kb:Alt+Shift+{letter}",
                f"hierarchicalQuickJumpBack{level}",
                script=lambda selfself, gesture, level=level, levelStr=levelStr: quickJump.hierarchicalQuickJump(
                    selfself,
                    gesture,
                    quickJump.BookmarkCategory.HIERARCHICAL,
                    direction=-1,
                    level=level - 1 if level is not None else None,
                    unbounded=False,
                    errorMsg=_("No previous hierarchical bookmark {levelStr}").format(levelStr=levelStr)
                ),
                doc=_("Jump to previous hierarchical bookmark {levelStr}; please check browserNav configuration panel for hierarchical bookmark configuration.").format(
                    levelStr=levelStr
                ))
      # quick_speak
        self.injectBrowseModeKeystroke(
            "kb:Control+Alt+J",
            "quickSpeak",
            script=lambda selfself, gesture: quickJump.autoClick(selfself, gesture, quickJump.BookmarkCategory.QUICK_SPEAK),
            doc=_("QuickSpeak  according to BrowserNav QuickSpeak bookmark; please check browserNav configuration panel for the list of bookmarks."))

      # Scroll all:
        self.injectBrowseModeKeystroke(
            "kb:\\",
            "scrollAllForward",
            script=lambda selfself, gesture: self.scrollToAll(
                direction=1,
                message=_("Scrolling forward. This may load more elements on the page.")),
            doc=_("Scroll to all possible elements forward"))
        self.injectBrowseModeKeystroke(
            "kb:Shift+\\",
            "scrollAllBackward",
            script=lambda selfself, gesture: self.scrollToAll(
                direction=-1,
                message=_("Scrolling backward. This may load more elements on the page.")),
            doc=_("Scroll to all possible elements backward"))

      # Edit Jupyter
        self.injectBrowseModeKeystroke(
            "kb:NVDA+E",
            "editJupyter",
            script=lambda selfself, gesture: self.script_editJupyter(gesture, selfself),
            doc=_("Edit semi-accessible edit box."))
        self.injectBrowseModeKeystroke(
            "kb:NVDA+Control+E",
            "copyJupyterText",
            script=lambda selfself, gesture: self.script_copyJupyterText(gesture, selfself),
            doc=_("Copy the last text from semi-accessible edit box to clipboard."))
      # Toggle skip clutter
        self.injectBrowseModeKeystroke(
            "kb:Control+/",
            "toggleSkipEmptyParagraphs",
            script=lambda selfself, gesture: self.script_toggleOption(
                gesture,
                selfself,
                "skipEmptyParagraphs",
                [
                    _("Skip clutter off for paragraph navigation"),
                    _("Skip clutter on for paragraph navigation"),
                ]
            ),
            doc=_("Toggle skip clutter for paragraph navigation"))
        self.injectBrowseModeKeystroke(
            "kb:/",
            "toggleSkipEmptyLines",
            script=lambda selfself, gesture: self.script_toggleOption(
                gesture,
                selfself,
                "skipEmptyLines",
                [
                    _("Skip clutter off for line navigation"),
                    _("Skip clutter on for line navigation"),
                ]
            ),
            doc=_("Toggle skip clutter for line navigation"))
      # Go back in browse mode
        self.injectBrowseModeKeystroke(
            "kb:NVDA+Shift+LeftArrow",
            "goBack",
            script=lambda selfself, gesture: self.script_goBack(
                gesture,
                selfself,
            ),
            doc=_("Experimental: go back to the previous location of cursor in current document"))
        self.injectBrowseModeKeystroke(
            "kb:NVDA+J",
            "browserNavPopup",
            script=lambda selfself, gesture: browserNavPopup(
                selfself,
                gesture,
            ),
            doc=_("Show BrowserNav popup menu."))
            
    @script(description=_("Speak current URL."), gestures=['kb:NVDA+shift+l'])
    def script_speakCurrentURL(self, gesture: Any) -> None:
        #return quickJump.testOverwriteSiteDialog()
        #url = getFocusedURL()
        url = api.getCurrentURL()
        if url is None:
            ui.message(_("No URL"))
            return
        count=scriptHandler.getLastScriptRepeatCount()
        if count >= 1:
            api.copyToClip(url)
            ui.message(_("Copied to clipboard: {}").format(url))
        else:
            ui.message(url)
