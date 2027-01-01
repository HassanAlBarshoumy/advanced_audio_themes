# -*- coding: UTF-8 -*-
#A part of the Earcons and Speech Rules addon for NVDA

#This file is covered by the GNU General Public License.
#See the file COPYING.txt for more details.

import addonHandler
import controlTypes
import copy
import core
import gui
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import SettingsPanel
import json
from logHandler import log
import nvwave
import os
import re
import shutil
import speech
from typing import ClassVar, Any, cast
import speech.commands
import time
import ui
import wave
import wx

from .phoneticPunctuation import *
from . import phoneticPunctuation as pp
from .utils import *
from . import common

try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in phoneticPunctuationGui")

class AudioRuleDialog(wx.Dialog):
    TYPE_LABELS: ClassVar[dict] = {
        audioRuleBuiltInWave: _("&Built in wave"),
        audioRuleWave: _("&Wave file"),
        audioRuleBeep: _("&Beep"),
        audioRuleProsody: _("&Prosody"),
        audioRuleNumericProsody: _("&Prosody"),
        audioRuleTextSubstitution: _("&Text"),
        audioRuleNoop: _("&Keep original"),
    }
    PROSODY_LABELS = common.PROSODY_LABELS
    TYPE_LABELS_ORDERING = audioRuleTypes

    def __init__(
        self,
        parent: Any,
        title: Any=None,
        frenzyType: Any=None,
        disallowedFrenzyValues: Any=None,
    ) -> None:
        if title is None:
            title = _("Edit audio rule")
        if disallowedFrenzyValues is None:
            disallowedFrenzyValues = []
        self.frenzyType = frenzyType
        if frenzyType        == FrenzyType.ROLE:
            self.possibleFrenzyValues = [controlTypes.role._roleLabels.get(role, str(role)) for role in controlTypes.Role]
        elif frenzyType        in [FrenzyType.STATE]:
            possibleFrenzyValues = []
            possibleFrenzyObjects = []
            for state in controlTypes.State:
                try:
                    controlTypes.state._stateLabels[state]
                    possibleFrenzyValues.append(state.displayString)
                    possibleFrenzyObjects.append(state)
                except KeyError:
                    log.debug("AudioThemes: swallowed KeyError in phoneticPunctuationGui.__init__")
            self.possibleFrenzyValues = possibleFrenzyValues
            self.possibleFrenzyObjects = possibleFrenzyObjects
        elif frenzyType        in [FrenzyType.NEGATIVE_STATE]:
            possibleFrenzyValues = []
            possibleFrenzyObjects = []
            for state in controlTypes.State:
                try:
                    controlTypes.state._negativeStateLabels[state]
                    possibleFrenzyValues.append(state.negativeDisplayString)
                    possibleFrenzyObjects.append(state)
                except KeyError:
                    log.debug("AudioThemes: swallowed KeyError in phoneticPunctuationGui.__init__")
            self.possibleFrenzyValues = possibleFrenzyValues
            self.possibleFrenzyObjects = possibleFrenzyObjects
        elif frenzyType        in [FrenzyType.TEXT, FrenzyType.CHARACTER]:
            self.possibleFrenzyValues = []
        elif frenzyType        == FrenzyType.FORMAT:
            self.possibleFrenzyValues = [TEXT_FORMAT_NAMES.get(f, str(f)) for f in TextFormat]
        elif frenzyType        == FrenzyType.NUMERIC_FORMAT:
            self.possibleFrenzyValues = [NUMERIC_TEXT_FORMAT_NAMES.get(f, str(f)) for f in NumericTextFormat]
        elif frenzyType        == FrenzyType.OTHER_RULE:
            self.possibleFrenzyValues = [OTHER_RULE_NAMES.get(f, str(f)) for f in OtherRule]
        else:
            raise RuntimeError
        self.disallowedFrenzyValues = disallowedFrenzyValues
        self.possibleTypes = common.ALLOWED_TYPES_BY_FRENZY_TYPE[frenzyType]
        
        self.lastTestTime: float = 0
        super(AudioRuleDialog,self).__init__(parent,title=title)
        mainSizer=wx.BoxSizer(wx.VERTICAL)
        sHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)

      # Translators: label for pattern  edit field in add Audio Rule dialog.
        patternLabelText = _("&Pattern")
        self.patternTextCtrl=sHelper.addLabeledControl(patternLabelText, wx.TextCtrl)

      # Translators: label for frenzyValue
        labelText=FRENZY_NAMES_SINGULAR[self.frenzyType]
        self.frenzyValueCategory=guiHelper.LabeledControlHelper(
            self,
            labelText,
            wx.Choice,
            choices=self.possibleFrenzyValues,
        )
        self.frenzyValueCategory.control.Bind(wx.EVT_CHOICE,self.onFrenzyValueCategory)

      # Translators: label for rule_enabled  checkbox in add audio rule dialog.
        enabledText = _("Rule enabled")
        self.enabledCheckBox=sHelper.addItem(wx.CheckBox(self,label=enabledText))
        self.enabledCheckBox.SetValue(True)
      # Translators: label for enable passthrough checkbox
        labelText = _("Pass raw text through to synth. Typically you want to enable this only for punctuation marks and disable for all other rules.")
        self.passThroughCheckBox=sHelper.addItem(wx.CheckBox(self,label=labelText))
        self.passThroughCheckBox.SetValue(False)
      # Translators: label for case sensitive checkbox in add audio rule dialog.
        caseSensitiveText = _("&Case sensitive pattern matching")
        self.caseSensitiveCheckBox=sHelper.addItem(wx.CheckBox(self,label=caseSensitiveText))
        self.caseSensitiveCheckBox.SetValue(True)

      # Translators:  label for type selector radio buttons in add audio rule dialog
        typeText = _("&Type")
        typeChoices = [AudioRuleDialog.TYPE_LABELS[i] for i in self.possibleTypes]
        self.typeRadioBox=sHelper.addItem(wx.RadioBox(self,label=typeText, choices=typeChoices))
        self.typeRadioBox.Bind(wx.EVT_RADIOBOX,self.onType)
        self.setType(audioRuleTextSubstitution if frenzyType == FrenzyType.NUMERIC_FORMAT else audioRuleBuiltInWave)

        self.typeControls: dict[Any, Any] = {
            audioRuleBuiltInWave: [],
            audioRuleWave: [],
            audioRuleBeep: [],
            audioRuleProsody: [],
            audioRuleNumericProsody: [],
            audioRuleTextSubstitution: [],
            audioRuleNoop: [],
        }

      # Translators: built in wav category  combo box
        biwCategoryLabelText=_("&Category:")
        self.biwCategory=guiHelper.LabeledControlHelper(
            self,
            biwCategoryLabelText,
            wx.Choice,
            choices=self.getBiwCategories(),
        )
        self.biwCategory.control.Bind(wx.EVT_CHOICE,self.onBiwCategory)
        self.typeControls[audioRuleBuiltInWave].append(self.biwCategory.control)
      # Translators: built in wav file combo box
        biwListLabelText=_("&Wave:")
        #self.biwList = sHelper.addLabeledControl(biwListLabelText, wx.Choice, choices=self.getBuiltInWaveFiles())
        self.biwList=guiHelper.LabeledControlHelper(
            self,
            biwListLabelText,
            wx.Choice,
            choices=[],
        )

        self.biwList.control.Bind(wx.EVT_CHOICE,self.onBiw)
        self.typeControls[audioRuleBuiltInWave].append(self.biwList.control)
      # Translators: wav file edit box
        self.wavName  = sHelper.addLabeledControl(_("Wav file"), wx.TextCtrl)
        #self.wavName.Disable()
        self.typeControls[audioRuleWave].append(self.wavName)

      # Translators: This is the button to browse for wav file
        self._browseButton = sHelper.addItem (wx.Button (self, label = _("&Browse...")))
        self._browseButton.Bind(wx.EVT_BUTTON, self._onBrowseClick)
        self.typeControls[audioRuleWave].append(self._browseButton)
      # Volume slider
        label = _("Volume")
        self.volumeSlider = sHelper.addLabeledControl(label, wx.Slider, minValue=0,maxValue=100)
        self.volumeSlider.SetValue(100)
        self.typeControls[audioRuleWave].append(self.volumeSlider)
        self.typeControls[audioRuleBuiltInWave].append(self.volumeSlider)
        self.typeControls[audioRuleBeep].append(self.volumeSlider)

      # Speech Behavior Radio Box
        speechBehaviorChoices = [_("Do not speak anything"), _("Keep original text"), _("Edit spoken text")]
        self.speechBehaviorRadioBox = sHelper.addItem(wx.RadioBox(self, label=_("Speech Action"), choices=speechBehaviorChoices))
        self.speechBehaviorRadioBox.Bind(wx.EVT_RADIOBOX, self.onSpeechBehavior)
        self.typeControls[audioRuleWave].append(self.speechBehaviorRadioBox)
        self.typeControls[audioRuleBuiltInWave].append(self.speechBehaviorRadioBox)
        self.typeControls[audioRuleBeep].append(self.speechBehaviorRadioBox)
        
      # Custom Speech Text
        self.customSpeechTextCtrl = sHelper.addLabeledControl(_("Custom Text"), wx.TextCtrl)
        self.typeControls[audioRuleWave].append(self.customSpeechTextCtrl)
        self.typeControls[audioRuleBuiltInWave].append(self.customSpeechTextCtrl)
        self.typeControls[audioRuleBeep].append(self.customSpeechTextCtrl)

      # Translators: label for adjust start
        label = _("Start adjustment in millis - positive to cut off start, negative for extra pause in the beginning.")
        self.startAdjustmentTextCtrl=sHelper.addLabeledControl(label, wx.TextCtrl)
        self.typeControls[audioRuleWave].append(self.startAdjustmentTextCtrl)
        self.typeControls[audioRuleBuiltInWave].append(self.startAdjustmentTextCtrl)
      # Translators: label for adjust end
        label = _("End adjustment in millis - positive for early cut off, negative for extra pause in the end")
        self.endAdjustmentTextCtrl=sHelper.addLabeledControl(label, wx.TextCtrl)
        self.typeControls[audioRuleWave].append(self.endAdjustmentTextCtrl)
        self.typeControls[audioRuleBuiltInWave].append(self.endAdjustmentTextCtrl)
      # Translators: label for tone
        toneLabelText = _("&Tone")
        self.toneTextCtrl=sHelper.addLabeledControl(toneLabelText, wx.TextCtrl)
        #self.toneTextCtrl.Disable()
        self.typeControls[audioRuleBeep].append(self.toneTextCtrl)
      # Translators: label for duration
        durationLabelText = _("Duration in milliseconds:")
        self.durationTextCtrl=sHelper.addLabeledControl(durationLabelText, wx.TextCtrl)
        #self.durationTextCtrl.Disable()
        self.typeControls[audioRuleBeep].append(self.durationTextCtrl)
      # Translators: prosody name comboBox
        prosodyNameLabelText=_("&Prosody name:")
        self.prosodyNameCategory=guiHelper.LabeledControlHelper(
            self,
            prosodyNameLabelText,
            wx.Choice,
            choices=self.PROSODY_LABELS,
        )
        self.typeControls[audioRuleProsody].append(self.prosodyNameCategory.control)
        self.typeControls[audioRuleNumericProsody].append(self.prosodyNameCategory.control)
      # Translators: label for prosody offset
        prosodyOffsetLabelText = _("Prosody offset:")
        self.prosodyOffsetTextCtrl=sHelper.addLabeledControl(prosodyOffsetLabelText, wx.TextCtrl)
        self.typeControls[audioRuleProsody].append(self.prosodyOffsetTextCtrl)
      # Numeric prosody edit boxes
        numericProsodyControlsData = dict(
            minNumericValue=dict(
                label=_("Minimum font size or heading level"),
                min=0,
                max=100,
            ),
            maxNumericValue=dict(
                label=_("Maximum font size or heading level"),
                min=0,
                max=100,
            ),
            prosodyMinOffset=dict(
                label=_("Minimum prosody offset"),
                min=-100,
                max=100,
            ),
            prosodyMaxOffset=dict(
                label=_("Maximum prosody offset"),
                min=-100,
                max=100,
            ),
        )
        self.numericProsodyControls = {
            name: sHelper.addLabeledControl(
                entry['label'],
                nvdaControls.SelectOnFocusSpinCtrl,
                min=entry['min'],
                max=entry['max'],
                initial=0,
            )
            for name, entry in numericProsodyControlsData.items()
        }
        self.typeControls[audioRuleNumericProsody].extend(list(self.numericProsodyControls.values()))
      # Text replacement edit box
        label = _("&Replacement pattern")
        self.replacementPatternTextCtrl=sHelper.addLabeledControl(label, wx.TextCtrl)
        self.typeControls[audioRuleTextSubstitution].append(self.replacementPatternTextCtrl)
      # suppressStateClutter checkbox
        labelText = _("Suppress this state in non-verbose mode.")
        self.suppressStateClutterCheckBox=sHelper.addItem(wx.CheckBox(self,label=labelText))
        self.suppressStateClutterCheckBox.SetValue(False)
      # Translators: label for comment edit box
        commentLabelText = _("&Comment")
        self.commentTextCtrl=sHelper.addLabeledControl(commentLabelText, wx.TextCtrl)
      # Translators: label for custom label
        customLabelText = _("Custom Display Name (optional)")
        self.customLabelTextCtrl=sHelper.addLabeledControl(customLabelText, wx.TextCtrl)
      # Translators: This is the button to test audio rule
        self.testButton = sHelper.addItem (wx.Button (self, label = _("&Test, press twice for repeated sound")))
        self.testButton.Bind(wx.EVT_BUTTON, self.onTestClick)

      # application name filter regex
        label = _("Filter applications regex")
        self.applicationFilterRegexTextCtrl=sHelper.addLabeledControl(label, wx.TextCtrl)
      # Window title filter regex
        label = _("Filter window title regex")
        self.windowTitleRegexTextCtrl=sHelper.addLabeledControl(label, wx.TextCtrl)
      # URL filter regex
        label = _("Filter URL regex")
        self.urlRegexTextCtrl=sHelper.addLabeledControl(label, wx.TextCtrl)
      # OK Cancel buttons
        sHelper.addDialogDismissButtons(self.CreateButtonSizer(wx.OK|wx.CANCEL))
        mainSizer.Add(sHelper.sizer,border=20,flag=wx.ALL)
        mainSizer.Fit(self)
        self.SetSizer(mainSizer)
        self.patternTextCtrl.SetFocus()
        self.Bind(wx.EVT_BUTTON,self.onOk,id=wx.ID_OK)
      # Touching up
        self.onType(None)
        if self.frenzyType in [FrenzyType.TEXT, FrenzyType.CHARACTER]:
            self.frenzyValueCategory.control.Disable()
        else:
            self.patternTextCtrl.Disable()
            self.passThroughCheckBox.Disable()
            self.caseSensitiveCheckBox.Disable()
            self.frenzyValueCategory.control.SetFocus()
        self.suppressStateClutterCheckBox.Enable(self.frenzyType in [FrenzyType.STATE, FrenzyType.NEGATIVE_STATE])
        for textFilterTextCtrl in [
            self.applicationFilterRegexTextCtrl,
            self.windowTitleRegexTextCtrl,
            self.urlRegexTextCtrl,
        ]:
            textFilterTextCtrl.Enable(True)


    def getType(self) -> Any:
        typeRadioValue = self.typeRadioBox.GetSelection()
        if typeRadioValue == wx.NOT_FOUND:
            return audioRuleBuiltInWave
        return self.possibleTypes[typeRadioValue]

    def setType(self, type: Any) -> None:
        self.typeRadioBox.SetSelection(self.possibleTypes.index(type))

    def getInt(self, s: Any) -> Any:
        if len(s) == 0:
            return None
        return int(s)

    def editRule(self, rule: Any) -> Any:
        self.commentTextCtrl.SetValue(rule.comment)
        self.customLabelTextCtrl.SetValue(getattr(rule, "customLabel", ""))
        self.patternTextCtrl.SetValue(rule.pattern)
        if self.frenzyType != rule.getFrenzyType():
            raise RuntimeError
        idx = None
        try:
            if self.frenzyType        == FrenzyType.ROLE:
                idx = list(controlTypes.Role).index(rule.getFrenzyValue())
            elif self.frenzyType        in [FrenzyType.STATE, FrenzyType.NEGATIVE_STATE]:
                idx = self.possibleFrenzyObjects.index(rule.getFrenzyValue())
            elif self.frenzyType        == FrenzyType.FORMAT:
                idx = list(TextFormat).index(rule.getFrenzyValue())
            elif self.frenzyType        == FrenzyType.NUMERIC_FORMAT:
                idx = list(NumericTextFormat).index(rule.getFrenzyValue())
            elif self.frenzyType        == FrenzyType.OTHER_RULE:
                idx = list(OtherRule).index(rule.getFrenzyValue())
            elif self.frenzyType        in [FrenzyType.TEXT, FrenzyType.CHARACTER]:
                pass
            else:
                raise ValueError
        except ValueError:
            idx = 0
        if idx is not None:
            self.frenzyValueCategory.control.SetSelection(idx)

        try:
            self.setType(rule.ruleType)
        except ValueError:
            self.setType(self.possibleTypes[0])
        if rule.wavFile is not None:
            self.wavName.SetValue(rule.wavFile)
        if rule.builtInWavFile is not None:
            self.setBiw(rule.builtInWavFile)
        self.volumeSlider.SetValue(rule.volume if rule.volume is not None else 100)
        if hasattr(rule, 'speechBehavior'):
            self.speechBehaviorRadioBox.SetSelection(rule.speechBehavior)
        if hasattr(rule, 'customSpeechText'):
            self.customSpeechTextCtrl.SetValue(rule.customSpeechText or "")
        self.startAdjustmentTextCtrl.SetValue(str(rule.startAdjustment if rule.startAdjustment is not None else 0))
        self.endAdjustmentTextCtrl.SetValue(str(rule.endAdjustment if rule.endAdjustment is not None else 0))
        self.toneTextCtrl.SetValue(str(rule.tone if rule.tone is not None else 500))
        self.durationTextCtrl.SetValue(str(rule.duration if rule.duration is not None else 50))
        self.enabledCheckBox.SetValue(rule.enabled)
        try:
            prosodyCategoryIndex = self.PROSODY_LABELS.index(rule.prosodyName)
        except ValueError:
            prosodyCategoryIndex = 0
        self.prosodyNameCategory.control.SetSelection(prosodyCategoryIndex)
        self.prosodyOffsetTextCtrl.SetValue(str(rule.prosodyOffset if rule.prosodyOffset is not None else ""))
        self.caseSensitiveCheckBox.SetValue(rule.caseSensitive)
        self.passThroughCheckBox.SetValue(rule.passThrough)
        for name, control in self.numericProsodyControls.items():
            control.SetValue(getattr(rule, name, 0))
        self.replacementPatternTextCtrl.SetValue(rule.replacementPattern or "")
        self.suppressStateClutterCheckBox.SetValue(rule.suppressStateClutter)
        self.applicationFilterRegexTextCtrl.SetValue(rule.applicationFilterRegex)
        self.windowTitleRegexTextCtrl.SetValue(rule.windowTitleRegex)
        self.urlRegexTextCtrl.SetValue(rule.urlRegex)
        self.onType(None)

    def makeRule(self) -> Any:
        if self.frenzyType == FrenzyType.TEXT:
            if not self.patternTextCtrl.GetValue():
                # Translators: This is an error message to let the user know that the pattern field is not valid.
                gui.messageBox(_("A pattern is required."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.patternTextCtrl.SetFocus()
                return
            try:
                r = re.compile(self.patternTextCtrl.GetValue())
            except re.error:
                # Translators: Invalid regular expression
                gui.messageBox(_("Invalid regular expression."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.patternTextCtrl.SetFocus()
                return
            if r.search(''):
                gui.messageBox(_("Regular expression pattern matches empty string. This is not allowed. Please change the pattern."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.patternTextCtrl.SetFocus()
                return
            frenzyValue = None
        elif self.frenzyType == FrenzyType.CHARACTER:
            if not self.patternTextCtrl.GetValue():
                # Translators: This is an error message to let the user know that the pattern field is not valid.
                gui.messageBox(_("A pattern is required."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.patternTextCtrl.SetFocus()
                return
            if len(self.patternTextCtrl.GetValue()) > 1:
                gui.messageBox(_("Please enter a single character as pattern."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.patternTextCtrl.SetFocus()
                return
            frenzyValue = None
        else:
            frenzyValueStr = self.possibleFrenzyValues[self.frenzyValueCategory.control.GetSelection()]
            if self.frenzyType == FrenzyType.ROLE:
                frenzyValue = next((k for k, v in controlTypes.role._roleLabels.items() if v == frenzyValueStr), None)
                if frenzyValue is None:
                    gui.messageBox(_("Role not found."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                    self.frenzyValueCategory.control.SetFocus()
                    return
            elif self.frenzyType in [FrenzyType.STATE, FrenzyType.NEGATIVE_STATE]:
                frenzyValue = self.possibleFrenzyObjects[self.frenzyValueCategory.control.GetSelection()]
            elif self.frenzyType == FrenzyType.FORMAT:
                frenzyValue = next((value for value, name in TEXT_FORMAT_NAMES.items() if name == frenzyValueStr), None)
                if frenzyValue is None:
                    gui.messageBox(_("Format not found."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                    self.frenzyValueCategory.control.SetFocus()
                    return
            elif self.frenzyType == FrenzyType.NUMERIC_FORMAT:
                frenzyValue = next((value for value, name in NUMERIC_TEXT_FORMAT_NAMES.items() if name == frenzyValueStr), None)
                if frenzyValue is None:
                    gui.messageBox(_("Format not found."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                    self.frenzyValueCategory.control.SetFocus()
                    return
                if self.numericProsodyControls['minNumericValue'].GetValue() >= self.numericProsodyControls['maxNumericValue'].GetValue():
                    gui.messageBox(_("Minimum numeric value must be strictly less than maximum numeric value."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                    self.numericProsodyControls['minNumericValue'].SetFocus()
                    return
            elif self.frenzyType == FrenzyType.OTHER_RULE:
                frenzyValue = next((value for value, name in OTHER_RULE_NAMES.items() if name == frenzyValueStr), None)
                if frenzyValue is None:
                    gui.messageBox(_("Rule not found."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                    self.frenzyValueCategory.control.SetFocus()
                    return
            else:
                raise RuntimeError
            if frenzyValue in self.disallowedFrenzyValues:
                gui.messageBox(_("This value is already used in another rule."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.frenzyValueCategory.control.SetFocus()
                return

        for textFilterTextCtrl in [
            self.applicationFilterRegexTextCtrl,
            self.windowTitleRegexTextCtrl,
            self.urlRegexTextCtrl,
        ]:
            if textFilterTextCtrl.GetValue():
                try:
                    re.compile(textFilterTextCtrl.GetValue())
                except re.error:
                    gui.messageBox(_("Invalid regular expression."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                    textFilterTextCtrl.SetFocus()
                    return
        if len(self.urlRegexTextCtrl.GetValue()) > 0 and not isURLResolutionAvailable():
            gui.messageBox(
                _(
                    "Error: you have entered URL filter for this rule.\n"
                    "URL detection feature requires BrowserNav v2.6.2 or later add-on to be installed.\n"
                    "However it is either not installed, or failed to initialize.\n"
                    "Please install the latest BrowserNav add-on from add-on store and restart NVDA.\n"
                    "Alternatively, please clear URL regex field to enable this rule on all web sites.\n"
                ),
                _("Earcons and speech rules add-on Error"),
                wx.ICON_ERROR | wx.OK,
            )
            self.urlRegexTextCtrl.SetFocus()
            return

        if self.getType() == audioRuleWave:
            if not self.wavName.GetValue() or not os.path.exists(self.wavName.GetValue()):
                gui.messageBox(_("Audio file not found."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.wavName.SetFocus()
                return
            wavPath = self.wavName.GetValue()
            isWav = wavPath.lower().endswith('.wav')
            if isWav:
                try:
                    wave.open(wavPath, "r").close()
                except (wave.Error, OSError):
                    gui.messageBox(_("Invalid WAV file."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                    self.wavName.SetFocus()
                    return
            elif wavPath.lower().endswith(('.mp3', '.ogg', '.flac')):
                pass
            else:
                from .unspoken import ffmpeg_utils
                if not ffmpeg_utils.get_ffmpeg_path():
                    ext = os.path.splitext(wavPath)[1]
                    gui.messageBox(
                        _("FFmpeg is required to play {ext} files but is not installed.\nPlease install FFmpeg from the Audio Themes settings, or convert the file to WAV/MP3/OGG/FLAC.").format(ext=ext),
                        _("Dictionary Entry Error"),
                        wx.OK|wx.ICON_WARNING,
                        self,
                    )
                    self.wavName.SetFocus()
                    return
        elif self.getType() == audioRuleTextSubstitution:
            if self.frenzyType == FrenzyType.NUMERIC_FORMAT:
                sampleLevel = 1
                replacementPattern = self.replacementPatternTextCtrl.GetValue()
                try:
                    replacementPattern.format(sampleLevel)
                except ValueError as e:
                    gui.messageBox(
                        _("Invalid replacement pattern: {}\nPlease use curly braces {} as a format placeholder; please don't use any other curly braces in replacement string.").format(str(e)), 
                        _("Dictionary Entry Error"), 
                        wx.OK|wx.ICON_WARNING, 
                        self,
                    )
                    self.replacementPatternTextCtrl.SetFocus()
                    return
        try:
            self.getInt(self.startAdjustmentTextCtrl.GetValue())
        except ValueError:
            # Translators: Invalid regular expression
            gui.messageBox(_("Start adjustment must be a number."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
            self.startAdjustmentTextCtrl.SetFocus()
            return
        try:
            self.getInt(self.endAdjustmentTextCtrl.GetValue())
        except ValueError:
            # Translators: Invalid regular expression
            gui.messageBox(_("End adjustment must be a number."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
            self.endAdjustmentTextCtrl.SetFocus()
            return
        if self.getType() == audioRuleBeep:
            good = False
            try:
                tone = self.getInt(self.toneTextCtrl.GetValue())
                if tone is not None and 0 <= tone <= 50000:
                    good = True
            except (ValueError, TypeError):
                log.debug("AudioThemes: swallowed ValueError|TypeError in phoneticPunctuationGui.makeRule")
            if not good:
                gui.messageBox(_("tone must be an integer between 0 and 50000"), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.toneTextCtrl.SetFocus()
                return

            good = False
            try:
                duration = self.getInt(self.durationTextCtrl.GetValue())
                if duration is not None and 0 <= duration <= 60000:
                    good = True
            except (ValueError, TypeError):
                log.debug("AudioThemes: swallowed ValueError|TypeError in phoneticPunctuationGui.makeRule")
            if not good:
                gui.messageBox(_("duration must be an integer between 0 and 60000"), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.durationTextCtrl.SetFocus()
                return
        prosodyOffset = None
        if self.getType() == audioRuleProsody:
            good = False
            try:
                if len(self.prosodyOffsetTextCtrl.GetValue()) == 0:
                    prosodyOffset = None
                    good = True
                else:
                    prosodyOffset = self.getInt(self.prosodyOffsetTextCtrl.GetValue())
                    if -100 <= prosodyOffset <= 100:
                        good = True
            except ValueError:
                log.debug("AudioThemes: swallowed ValueError in phoneticPunctuationGui.makeRule")
            if not good:
                gui.messageBox(_("prosody offset must be an integer between -100 and 100"), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.prosodyOffsetTextCtrl.SetFocus()
                return
            if prosodyOffset is  None:
                gui.messageBox(_("You must specify prosody offset."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.prosodyOffsetTextCtrl.SetFocus()
                return
            if prosodyOffset == 0:
                gui.messageBox(_("Prosody offset cannot be zero."), _("Dictionary Entry Error"), wx.OK|wx.ICON_WARNING, self)
                self.prosodyOffsetTextCtrl.SetFocus()
                return
            mylog(f"prosodyOffset={prosodyOffset}")

        try:
            result = AudioRule(
                comment=self.commentTextCtrl.GetValue(),
                pattern=self.patternTextCtrl.GetValue(),
                ruleType=self.getType(),
                wavFile=self.wavName.GetValue(),
                builtInWavFile=self.getBiw(),
                startAdjustment=self.getInt(self.startAdjustmentTextCtrl.GetValue()) or 0,
                endAdjustment=self.getInt(self.endAdjustmentTextCtrl.GetValue()) or 0,
                tone=self.getInt(self.toneTextCtrl.GetValue()),
                duration=self.getInt(self.durationTextCtrl.GetValue()),
                enabled=bool(self.enabledCheckBox.GetValue()),
                caseSensitive=bool(self.caseSensitiveCheckBox.GetValue()),
                prosodyName=self.PROSODY_LABELS[self.prosodyNameCategory.control.GetSelection()],
                prosodyOffset=prosodyOffset,
                prosodyMultiplier=None,
                volume=self.volumeSlider.Value,
                passThrough=bool(self.passThroughCheckBox.GetValue()),
                frenzyType=self.frenzyType,
                frenzyValue=frenzyValue,
                minNumericValue=self.numericProsodyControls['minNumericValue'].GetValue(),
                maxNumericValue=self.numericProsodyControls['maxNumericValue'].GetValue(),
                prosodyMinOffset=self.numericProsodyControls['prosodyMinOffset'].GetValue(),
                prosodyMaxOffset=self.numericProsodyControls['prosodyMaxOffset'].GetValue(),
                replacementPattern = self.replacementPatternTextCtrl.GetValue(),
                suppressStateClutter=self.suppressStateClutterCheckBox.GetValue(),
                applicationFilterRegex=self.applicationFilterRegexTextCtrl.GetValue(),
                windowTitleRegex=self.windowTitleRegexTextCtrl.GetValue(),
                urlRegex=self.urlRegexTextCtrl.GetValue(),
                speechBehavior=self.speechBehaviorRadioBox.GetSelection(),
                customSpeechText=self.customSpeechTextCtrl.GetValue(),
                customLabel=self.customLabelTextCtrl.GetValue(),
            )
            return result
        except Exception as e:
            log.error(f"Could not add Audio Rule: {e}")
            # Translators: This is an error message to let the user know that the Audio rule is not valid.
            gui.messageBox(
                _("Error creating audio rule: {error}").format(error=e),
                _("Audio rule Error"),
                wx.OK|wx.ICON_WARNING, self
            )
            return


    def onOk(self,evt: Any) -> None:
        rule = self.makeRule()
        if rule is not None:
            self.rule = rule
            evt.Skip()

    def _onBrowseClick(self, evt: Any) -> Any:
        p= 'c:'
        fd = wx.FileDialog(self, message=_("Select audio file:"),
            wildcard=_("Audio files")+"|*.wav;*.mp3;*.ogg;*.flac;*.m4a;*.aac|"+_("WAV files")+"|*.wav|"+_("All files")+"|*.*",
            defaultDir=os.path.dirname(p), style=wx.FD_OPEN
        )
        try:
            if fd.ShowModal() == wx.ID_OK:
                self.wavName.SetValue(fd.GetPath())
        finally:
            fd.Destroy()

    def onTestClick(self, evt: Any) -> None:
        if time.time() - self.lastTestTime < 1:
            # Button pressed twice within a second
            repeat = True
        else:
            repeat = False
        self.lastTestTime = time.time()
        rule = self.makeRule()
        if rule is None:
            return
        preText = _("Hello")
        postText = _("world")
        preCommand, postCommand = rule.getSpeechCommand()
        if preCommand is None and postCommand is None:
            gui.messageBox(
                _("This rule type cannot be tested in isolation."),
                _("Test Rule"),
                wx.OK|wx.ICON_INFORMATION,
                self,
            )
            return
        if postCommand is not None:
            utterance = [preText, preCommand, postText, postCommand]
        elif not repeat:
            utterance = [preText, preCommand, postText]
        else:
            utterance = [preText] + [preCommand] * 3 + [postText]
        speech.cancelSpeech()
        speech.speak(utterance)
    def getBiwCategories(self) -> Any:
        # Wave packs shared with the browser navigation engine are stored only
        # once (under sounds\browsernav), so both places are listed here.
        categories = set()
        for basePath in (getSoundsPath(), getBrowsernavSoundsPath()):
            try:
                for entry in os.listdir(basePath):
                    if os.path.isdir(os.path.join(basePath, entry)):
                        categories.add(entry)
            except OSError:
                continue
        return sorted(categories)

    def getBuiltInWaveFilesInCategory(self) -> Any:
        category = self.getBiwCategory()
        if not category:
            return []
        categoryPath = resolveSoundsCategoryPath(category)
        if not categoryPath:
            return []
        try:
            return [o for o in os.listdir(categoryPath)
                if not os.path.isdir(os.path.join(categoryPath, o))
                    and o.lower().endswith(BUNDLED_SOUND_EXTENSIONS)
            ]
        except OSError:
            return []

    def getBuiltInWaveFiles(self) -> Any:
        # Every search root, so a downloaded pack appears in the picker next to
        # the packaged ones.
        result = []
        seen = set()
        for soundsPath in getSoundsSearchPaths():
            if not os.path.isdir(soundsPath):
                continue
            for dirName, _subdirList, fileList in os.walk(soundsPath, topdown=True):
                relDirName = dirName[len(soundsPath):]
                if len(relDirName) > 0 and relDirName[0] == "\\":
                    relDirName = relDirName[1:]
                for fileName in fileList:
                    if not fileName.lower().endswith(BUNDLED_SOUND_EXTENSIONS):
                        continue
                    rel = os.path.join(relDirName, fileName)
                    if rel in seen:
                        continue
                    seen.add(rel)
                    result.append(rel)
        return result

    def getBiw(self) -> Any:
        files = self.getBuiltInWaveFilesInCategory()
        idx = self.biwList.control.GetSelection()
        if idx < 0 or idx >= len(files):
            return ""
        return os.path.join(
            self.getBiwCategory(),
            files[idx]
        )

    def setBiw(self, biw: Any) -> None:
        category, biwFile = os.path.split(biw)
        categories = self.getBiwCategories()
        try:
            categoryIndex = categories.index(category)
        except ValueError:
            return
        self.biwCategory.control.SetSelection(categoryIndex)
        self.onBiwCategory(None)
        files = self.getBuiltInWaveFilesInCategory()
        try:
            biwIndex = files.index(biwFile)
        except ValueError:
            return
        self.biwList.control.SetSelection(biwIndex)


    def onBiw(self, evt: Any) -> None:
        biw = self.getBiw()
        if not biw:
            return
        fullPath = resolveSoundsRelPath(biw) or os.path.join(getSoundsPath(), biw)
        nvwave.playWaveFile(fullPath)

    def getBiwCategory(self) -> Any:
        cats = self.getBiwCategories()
        idx = self.biwCategory.control.GetSelection()
        if idx < 0 or idx >= len(cats):
            return cats[0] if cats else ""
        return cats[idx]

    def onBiwCategory(self, evt: Any) -> None:
        getSoundsPath()
        self.getBiwCategory()
        self.biwList.control.SetItems(self.getBuiltInWaveFilesInCategory())

    def onType(self, evt: Any) -> None:
        [control.Disable() for (t,controls) in self.typeControls.items() for control in controls]
        ct = self.getType()
        [control.Enable() for control in self.typeControls[ct]]
        if self.customSpeechTextCtrl.Enabled:
            self.onSpeechBehavior(None)

    def onSpeechBehavior(self, evt: Any) -> None:
        if self.speechBehaviorRadioBox.GetSelection() == 2:
            self.customSpeechTextCtrl.Enable()
        else:
            self.customSpeechTextCtrl.Disable()

    def onFrenzyValueCategory(self, evt: Any) -> None:
        pass

class RulesDialog(SettingsPanel):
    # Translators: Title for the settings dialog
    title = _("Audio Themes: Earcons & Speech Rules")

    def makeSettings(self, settingsSizer: Any) -> Any:
        pp.reloadRules()
        self.allRules = [rule for frenzyType, rules in cast(Any, pp.rulesByFrenzy).items() for rule in rules]
        self.frenzyRules: list[Any] = []
        self._searchQuery = ""

        sHelper = gui.guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
      # Translators: frenzy type combo box
        labelText=_("&Category:")
        self.frenzyCategory=guiHelper.LabeledControlHelper(
            self,
            labelText,
            wx.Choice,
            choices=[FRENZY_NAMES[ft] for ft in FrenzyType]
        )
        self.frenzyCategory.control.Bind(wx.EVT_CHOICE,self.onFrenzyType)
        self.frenzyCategory.control.SetSelection(0)
        self.frenzyType = None

      # Search box for filtering rules
        self.ruleSearchEdit = sHelper.addLabeledControl(_("&Search rules:"), wx.TextCtrl)
        self.ruleSearchEdit.Bind(wx.EVT_TEXT, self.onRuleSearchChanged)

      # Statistics label
        self.statsLabel = wx.StaticText(self, -1, "")
        sHelper.addItem(self.statsLabel)

      # Rules table
        self.prepareRulesForFrenzy(FrenzyType.TEXT)
        rulesText = _("&Rules")
        self.rulesList = sHelper.addLabeledControl(
            rulesText,
            nvdaControls.AutoWidthColumnListCtrl,
            autoSizeColumn=2,
            itemTextCallable=self.getItemTextForList,
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_VIRTUAL
        )

        # Translators: The label for a column in symbols list used to identify a symbol.
        self.rulesList.InsertColumn(0, _("Pattern"), width=self.scaleSize(150))
        self.rulesList.InsertColumn(1, _("Status"))
        self.rulesList.InsertColumn(2, _("Type"))
        self.rulesList.InsertColumn(3, _("Effect"))
        self.rulesList.Bind(wx.EVT_LIST_ITEM_FOCUSED, self.onListItemFocused)
        self.rulesList.ItemCount = len(self.frenzyRules)
      # Buttons
        bHelper = sHelper.addItem(guiHelper.ButtonHelper(orientation=wx.HORIZONTAL))
        self.toggleButton = bHelper.addButton(self, label=_("Toggle"))
        self.toggleButton.Bind(wx.EVT_BUTTON, self.onToggleClick)
        self.moveUpButton = bHelper.addButton(self, label=_("Move &up"))
        self.moveUpButton.Bind(wx.EVT_BUTTON, lambda evt: self.OnMoveClick(evt, -1))
        self.moveDownButton = bHelper.addButton(self, label=_("Move &down"))
        self.moveDownButton.Bind(wx.EVT_BUTTON, lambda evt: self.OnMoveClick(evt, 1))
        self.addAudioButton = bHelper.addButton(self, label=_("Add &audio rule"))
        self.addAudioButton.Bind(wx.EVT_BUTTON, self.OnAddClick)
        self.editButton = bHelper.addButton(self, label=_("&Edit"))
        self.editButton.Bind(wx.EVT_BUTTON, self.OnEditClick)
        self.duplicateButton = bHelper.addButton(self, label=_("D&uplicate"))
        self.duplicateButton.Bind(wx.EVT_BUTTON, self.OnDuplicateClick)
        self.removeButton = bHelper.addButton(self, label=_("Re&move rule"))
        self.removeButton.Bind(wx.EVT_BUTTON, self.OnRemoveClick)
        self.testRuleButton = bHelper.addButton(self, label=_("T&est rule"))
        self.testRuleButton.Bind(wx.EVT_BUTTON, self.OnTestRuleClick)
      # Batch buttons
        bHelper2 = sHelper.addItem(guiHelper.ButtonHelper(orientation=wx.HORIZONTAL))
        self.enableAllButton = bHelper2.addButton(self, label=_("Enable A&ll"))
        self.enableAllButton.Bind(wx.EVT_BUTTON, self.onEnableAllClick)
        self.disableAllButton = bHelper2.addButton(self, label=_("Disable A&ll"))
        self.disableAllButton.Bind(wx.EVT_BUTTON, self.onDisableAllClick)
      # Export/Import buttons
        bHelper3 = sHelper.addItem(guiHelper.ButtonHelper(orientation=wx.HORIZONTAL))
        self.exportButton = bHelper3.addButton(self, label=_("&Export rules"))
        self.exportButton.Bind(wx.EVT_BUTTON, self.onExportClick)
        self.importButton = bHelper3.addButton(self, label=_("&Import rules"))
        self.importButton.Bind(wx.EVT_BUTTON, self.onImportClick)

        self.applicationsBlacklistEdit = sHelper.addLabeledControl(_("Disable PhoneticPunctuation in applications (comma-separated list)"), wx.TextCtrl)
        self.applicationsBlacklistEdit.Value = getConfig("applicationsBlacklist")
        self._updateStats()

    def postInit(self) -> Any:
        self.frenzyCategory.SetFocus()
        self.frenzyCategory.control.SetSelection(1)

    def getItemTextForList(self, item: Any, column: Any) -> Any:
        try:
            rule = self.displayedRules[item]
        except IndexError:
            return "?"
        if column == 0:
            return rule.getDisplayName()
        elif column == 1:
            return _("Enabled") if rule.enabled else _("Disabled")
        elif column == 2:
            return rule.ruleType
        elif column == 3:
            return rule.getReplacementDescription()
        else:
            raise ValueError("Unknown column: %d" % column)

    def updateAllRules(self, oldFrenzyType: Any) -> Any:
        if self.frenzyType is not None:
            self.allRules = sorted(
                [
                    rule
                    for rule in self.allRules
                    if rule.getFrenzyType() != oldFrenzyType
                ] + self.frenzyRules,
                key=lambda r:r.getFrenzyType().value,
            )
            i = self.frenzyCategory.control.GetSelection()
            self.prepareRulesForFrenzy(list(FrenzyType)[i])
            
        
    def prepareRulesForFrenzy(self, frenzyType: Any) -> Any:
        self.frenzyType = frenzyType
        self.frenzyRules = [
            rule
            for rule in self.allRules
            if rule.getFrenzyType() == self.frenzyType
        ]
        self._filterDisplayedRules()

    def _filterDisplayedRules(self) -> Any:
        query = getattr(self, '_searchQuery', '').lower()
        if query:
            self.displayedRules = [r for r in self.frenzyRules if query in r.getDisplayName().lower()]
            if hasattr(self, 'moveUpButton'):
                self.moveUpButton.Disable()
                self.moveDownButton.Disable()
        else:
            self.displayedRules = list(self.frenzyRules)
            if hasattr(self, 'moveUpButton'):
                self.moveUpButton.Enable()
                self.moveDownButton.Enable()

    def _refreshList(self) -> Any:
        self.rulesList.SetItemCount(len(self.displayedRules))
        self.rulesList.Refresh()
        self._updateStats()

    def _updateStats(self) -> Any:
        if not hasattr(self, 'statsLabel'):
            return
        total = len(self.displayedRules)
        enabled = sum(1 for r in self.displayedRules if r.enabled)
        disabled = total - enabled
        self.statsLabel.SetLabel(
            _("Total: {total} | Enabled: {enabled} | Disabled: {disabled}").format(
                total=total, enabled=enabled, disabled=disabled
            )
        )

    def onRuleSearchChanged(self, evt: Any) -> None:
        self._searchQuery = self.ruleSearchEdit.GetValue()
        self._filterDisplayedRules()
        self._refreshList()

    def onEnableAllClick(self, evt: Any) -> None:
        for rule in self.displayedRules:
            rule.enabled = True
        self._refreshList()
        core.callLater(100, lambda: ui.message(_("All rules enabled")))

    def onDisableAllClick(self, evt: Any) -> None:
        for rule in self.displayedRules:
            rule.enabled = False
        self._refreshList()
        core.callLater(100, lambda: ui.message(_("All rules disabled")))

    def onExportClick(self, evt: Any) -> None:
        with wx.FileDialog(
            self,
            _("Export Earcons & Speech Rules"),
            wildcard=_("JSON files (*.json)|*.json"),
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
            defaultFile=os.path.basename(rulesFileName),
        ) as dlg:
            if dlg.ShowModal() == wx.ID_CANCEL:
                return
            path = dlg.GetPath()
            try:
                shutil.copy2(rulesFileName, path)
                core.callLater(100, lambda: ui.message(_("Rules exported to {}").format(path)))
            except Exception as e:
                log.error(f"Export rules failed: {e}", exc_info=True)
                gui.messageBox(
                    _("Failed to export rules: {}").format(str(e)),
                    _("Export Error"),
                    wx.OK | wx.ICON_ERROR,
                    self,
                )

    def onImportClick(self, evt: Any) -> None:
        with wx.FileDialog(
            self,
            _("Import Earcons & Speech Rules"),
            wildcard=_("JSON files (*.json)|*.json"),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_CANCEL:
                return
            path = dlg.GetPath()
            try:
                with open(path, "r", encoding="utf-8") as f:
                    imported = json.load(f)
                if not isinstance(imported, list):
                    raise ValueError(_("File does not contain a valid rules list"))
                result = gui.messageBox(
                    _("This will replace ALL current rules with the imported rules.\nA backup of your current rules will be saved.\n\nContinue?"),
                    _("Import Rules"),
                    wx.YES_NO | wx.ICON_WARNING,
                    self,
                )
                if result != wx.YES:
                    return
                shutil.copy2(rulesFileName, rulesFileName + ".backup")
                shutil.copy2(path, rulesFileName)
                reloadRules()
                self.allRules = []
                for _ft, rules in cast(Any, pp.rulesByFrenzy).items():
                    self.allRules.extend(rules)
                self.allRules.sort(key=lambda r: r.getFrenzyType().value)
                i = self.frenzyCategory.control.GetSelection()
                self.prepareRulesForFrenzy(list(FrenzyType)[i])
                self._refreshList()
                core.callLater(100, lambda: ui.message(_("Rules imported successfully")))
            except Exception as e:
                log.error(f"Import rules failed: {e}", exc_info=True)
                gui.messageBox(
                    _("Failed to import rules: {}").format(str(e)),
                    _("Import Error"),
                    wx.OK | wx.ICON_ERROR,
                    self,
                )

    def onFrenzyType(self, evt: Any) -> None:
        oldFrenzyType = self.frenzyType
        if oldFrenzyType is not None:
            self.updateAllRules(oldFrenzyType)
        i = self.frenzyCategory.control.GetSelection()
        self.prepareRulesForFrenzy(list(FrenzyType)[i])
        self._refreshList()

    def onListItemFocused(self, evt: Any) -> None:
        if self.rulesList.GetSelectedItemCount()!=1:
            return
        index=self.rulesList.GetFirstSelected()
        rule = self.displayedRules[index]
        if rule.enabled:
            self.toggleButton.SetLabel(_("Disable (&toggle)"))
        else:
            self.toggleButton.SetLabel(_("Enable (&toggle)"))

    def onToggleClick(self,evt: Any) -> None:
        if self.rulesList.GetSelectedItemCount()!=1:
            return
        index=self.rulesList.GetFirstSelected()
        self.displayedRules[index].enabled = not self.displayedRules[index].enabled
        self.rulesList.RefreshItem(index)
        if self.displayedRules[index].enabled:
            msg = _("Rule enabled")
        else:
            msg = _("Rule disabled")
        core.callLater(100, lambda: ui.message(msg))
        self.onListItemFocused(None)
        self._updateStats()

    def OnAddClick(self,evt: Any) -> None:
        disallowedFrenzyValues = [rule.getFrenzyValue() for rule in self.frenzyRules]
        entryDialog=AudioRuleDialog(self,title=_("Add audio rule"), frenzyType=self.frenzyType, disallowedFrenzyValues=disallowedFrenzyValues)
        if entryDialog.ShowModal()==wx.ID_OK:
            self.frenzyRules.append(entryDialog.rule)
            self._filterDisplayedRules()
            self._refreshList()
            index = len(self.displayedRules) - 1
            if index >= 0:
                self.rulesList.Select(index)
                self.rulesList.Focus(index)
                self.rulesList.sendListItemFocusedEvent(index)
            self.rulesList.SetFocus()
        entryDialog.Destroy()

    def OnEditClick(self,evt: Any) -> None:
        if self.rulesList.GetSelectedItemCount()!=1:
            return
        editIndex=self.rulesList.GetFirstSelected()
        if editIndex<0:
            return
        disallowedFrenzyValues = [rule.getFrenzyValue() for rule in self.frenzyRules]
        allowedFrenzyValue = self.displayedRules[editIndex].getFrenzyValue()
        del disallowedFrenzyValues[disallowedFrenzyValues.index(allowedFrenzyValue)]
        entryDialog=AudioRuleDialog(self, frenzyType=self.frenzyType, disallowedFrenzyValues=disallowedFrenzyValues)
        entryDialog.editRule(self.displayedRules[editIndex])
        if entryDialog.ShowModal()==wx.ID_OK:
            old_rule = self.displayedRules[editIndex]
            new_rule = entryDialog.rule
            self.displayedRules[editIndex] = new_rule
            try:
                idx = self.frenzyRules.index(old_rule)
                self.frenzyRules[idx] = new_rule
            except ValueError:
                log.debug("AudioThemes: swallowed ValueError in phoneticPunctuationGui.OnEditClick")
            self.rulesList.RefreshItem(editIndex)
            self.rulesList.SetFocus()
        entryDialog.Destroy()

    def OnDuplicateClick(self, evt: Any) -> None:
        if self.rulesList.GetSelectedItemCount()!=1:
            return
        editIndex=self.rulesList.GetFirstSelected()
        if editIndex<0:
            return
        disallowedFrenzyValues = [rule.getFrenzyValue() for rule in self.frenzyRules]
        entryDialog=AudioRuleDialog(self, frenzyType=self.frenzyType, disallowedFrenzyValues=disallowedFrenzyValues)
        
        # Create a deep copy of the selected rule
        new_rule = copy.copy(self.displayedRules[editIndex])
        
        # Append " - Copy" to the custom label or comment if applicable
        if hasattr(new_rule, "customLabel") and new_rule.customLabel:
            new_rule.customLabel += _(" - Copy")
        elif hasattr(new_rule, "comment") and new_rule.comment:
            new_rule.comment += _(" - Copy")
            
        entryDialog.editRule(new_rule)
        
        if entryDialog.ShowModal()==wx.ID_OK:
            self.frenzyRules.append(entryDialog.rule)
            self._filterDisplayedRules()
            self._refreshList()
            index = len(self.displayedRules) - 1
            if index >= 0:
                self.rulesList.Select(index)
                self.rulesList.Focus(index)
                self.rulesList.sendListItemFocusedEvent(index)
            self.rulesList.SetFocus()
        entryDialog.Destroy()

    def OnMoveClick(self,evt: Any, increment: Any) -> None:
        if self.rulesList.GetSelectedItemCount()!=1:
            return
        index=self.rulesList.GetFirstSelected()
        if index<0:
            return
        newIndex = index + increment
        if 0 <= newIndex < len(self.displayedRules):
            # Swap
            tmp = self.displayedRules[index]
            self.displayedRules[index] = self.displayedRules[newIndex]
            self.displayedRules[newIndex] = tmp
            try:
                idx1 = self.frenzyRules.index(tmp)
                idx2 = self.frenzyRules.index(self.displayedRules[index])
                self.frenzyRules[idx1], self.frenzyRules[idx2] = self.frenzyRules[idx2], self.frenzyRules[idx1]
            except ValueError:
                log.debug("AudioThemes: swallowed ValueError in phoneticPunctuationGui.OnMoveClick")
            self.rulesList.RefreshItem(index)
            self.rulesList.RefreshItem(newIndex)
            self.rulesList.Select(newIndex)
            self.rulesList.Focus(newIndex)
        else:
            return

    def OnToggleEnable(self,evt: Any, increment: Any) -> None:
        """Intentionally empty — reserved for future batch toggle feature."""
        pass

    def OnRemoveClick(self,evt: Any) -> None:
        index=self.rulesList.GetFirstSelected()
        if index >= 0:
            old_rule = self.displayedRules[index]
            del self.displayedRules[index]
            try:
                self.frenzyRules.remove(old_rule)
            except ValueError:
                log.debug("AudioThemes: swallowed ValueError in phoneticPunctuationGui.OnRemoveClick")
            self.rulesList.SetItemCount(len(self.displayedRules))
            self.rulesList.Refresh()
            if index < len(self.displayedRules):
                self.rulesList.Select(index)
            elif len(self.displayedRules) > 0:
                self.rulesList.Select(index - 1)
        self.rulesList.SetFocus()

    def OnTestRuleClick(self, evt: Any) -> None:
        if self.rulesList.GetSelectedItemCount() != 1:
            return
        index = self.rulesList.GetFirstSelected()
        if index < 0:
            return
        rule = self.displayedRules[index]
        if not hasattr(self, '_lastTestTime'):
            self._lastTestTime: float = 0
        now = time.time()
        repeat = (now - self._lastTestTime) < 1
        self._lastTestTime = now

        preText = _("Hello")
        postText = _("world")
        try:
            preCommand, postCommand = rule.getSpeechCommand()
        except Exception as e:
            log.error(f"OnTestRuleClick: getSpeechCommand failed: {e}", exc_info=True)
            gui.messageBox(
                _("Failed to test rule: {}").format(str(e)),
                _("Test Rule"),
                wx.OK|wx.ICON_ERROR,
                self,
            )
            return
        if preCommand is None:
            gui.messageBox(
                _("This rule type cannot be tested in isolation."),
                _("Test Rule"),
                wx.OK|wx.ICON_INFORMATION,
                self,
            )
            return
        if postCommand is not None:
            utterance = [preText, preCommand, postText, postCommand]
        elif not repeat:
            utterance = [preText, preCommand, postText]
        else:
            utterance = [preText] + [preCommand] * 3 + [postText]
        speech.cancelSpeech()
        speech.speak(utterance)

    def onSave(self) -> None:
        self.updateAllRules(self.frenzyType)
        rulesDicts = [rule.asDict() for rule in self.allRules]
        rulesJson = json.dumps(rulesDicts, indent=4, sort_keys=True)
        if os.path.exists(rulesFileName):
            try:
                shutil.copy2(rulesFileName, rulesFileName + ".backup")
            except Exception as e:
                log.error(f"AudioThemes Error: {e}", exc_info=True)
        try:
            with open(rulesFileName, "w", encoding="utf-8") as rulesFile:
                rulesFile.write(rulesJson)
        except OSError as e:
            log.error(f"AudioThemes Error saving rules: {e}", exc_info=True)
            ui.message(_("Error saving rules. Check file permissions."))
            return
        reloadRules()

        setConfig("applicationsBlacklist",self.applicationsBlacklistEdit.Value)

    def onDiscard(self) -> None:
        pass
