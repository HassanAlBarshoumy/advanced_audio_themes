# -*- coding: UTF-8 -*-
# A part of the Advanced Audio Themes addon for NVDA
# Originally part of the Earcons and Speech rules addon for NVDA by Tony Malykh.
# Integrated and maintained by Hassan AlBarshoumy.
# Special thanks: Ahmed Sami
# This file is covered by the GNU General Public License.

from __future__ import annotations
import characterProcessing
import config
import collections
import controlTypes
import copy
import core
from enum import Enum
from functools import lru_cache
import globalVars
import gui
import json
from logHandler import log
import os
import re
import speech
import speech.commands
import threading
import wx

from .common import *
from .utils import *
from .commands import *
from .emoji_handler import is_emoji_enabled, is_emoji_sound_enabled, is_emoji_prefix_enabled, get_emoji_prefix_text, get_emoji_suffix_text, get_emoji_position, get_emoji_sound_position, get_emoji_volume, find_emojis, is_category_enabled, get_special_prop_for_category, get_emoji_sound_repeat, get_emoji_prefix_repeat, get_emoji_prefix_text_for_category, get_emoji_suffix_text_for_category, get_emoji_volume_for_category, get_emoji_sound_position_for_category, get_emoji_delay_before, get_emoji_delay_after, is_emoji_suppress_role_sound, is_emoji_blacklisted, get_emoji_custom_description, _EMOJI_RANGES
from .handler import SpecialProps
from . import commands
from . import frenzy
from . import utils as _utils_mod
from config.configFlags import ReportLineIndentation
import languageHandler
import shutil
from typing import Any

# This module installs the add-on's own catalogue: ``initTranslation`` puts the
# translation function in ``builtins``, where every add-on that calls it later
# replaces that one name for the whole process.  A module that only reads ``_``
# gets whichever add-on installed it last, and its strings come out in English.
import addonHandler

try:
	addonHandler.initTranslation()
except AttributeError:
	log.debug("AudioThemes: swallowed AttributeError in phoneticPunctuation.py")



# audioRuleTypes and audioRule* constants are imported from .common via wildcard import above.
# Do NOT redefine them here — common.py has the complete list including numericProsody, textSubstitution, and noop.

class MaskedString:
    """
    We convert a string into Masked string to prevent rules from acting on it.
    This is useful when we have processed some punctuation marks, such as a comma,
    and would like to feed it to the synth, and avoid any other rules from acting upon it.
    So we temporarily mask the comma, and unmask it at the end.
    """
    
    def __init__(self, s: Any) -> None:
        self.s = s

class AudioRule:
    jsonFields = "comment pattern ruleType wavFile builtInWavFile tone duration enabled caseSensitive startAdjustment endAdjustment prosodyName prosodyOffset prosodyMultiplier volume passThrough frenzyType frenzyValue minNumericValue maxNumericValue prosodyMinOffset prosodyMaxOffset replacementPattern suppressStateClutter applicationFilterRegex windowTitleRegex urlRegex speechBehavior customSpeechText customLabel voiceChangeSynthId voiceChangeVoiceId".split()
    def __init__(
        self,
        comment: Any,
        pattern: Any,
        ruleType: Any,
        wavFile: Any=None,
        builtInWavFile: Any=None,
        startAdjustment: Any=0,
        endAdjustment: Any=0,
        tone: Any=None,
        duration: Any=None,
        enabled: Any=True,
        caseSensitive: Any=True,
        prosodyName: Any=None,
        prosodyOffset: Any=None,
        prosodyMultiplier: Any=None,
        volume: Any=100,
        passThrough: Any=False,
        frenzyType: Any=FrenzyType.TEXT.name,
        frenzyValue: Any="",
        minNumericValue: Any=1,
        maxNumericValue: Any=5,
        prosodyMinOffset: Any=-10,
        prosodyMaxOffset: Any=10,
        replacementPattern: Any=None,
        suppressStateClutter: Any=False,
        applicationFilterRegex: Any="",
        windowTitleRegex: Any="",
        urlRegex: Any="",
        speechBehavior: Any=0,
        customSpeechText: Any="",
        customLabel: Any="",
        voiceChangeSynthId: Any="",
        voiceChangeVoiceId: Any="",
    ) -> None:
        self.comment = comment
        self.pattern = pattern
        self.ruleType = ruleType
        self.wavFile = wavFile
        self.builtInWavFile = builtInWavFile
        self.startAdjustment = startAdjustment
        self.endAdjustment = endAdjustment
        self.tone = tone
        self.duration = duration
        self.enabled = enabled
        self.caseSensitive = caseSensitive
        self.prosodyName = prosodyName
        self.prosodyOffset = prosodyOffset
        self.prosodyMultiplier = prosodyMultiplier
        self.volume = volume
        self.passThrough = passThrough
        if isinstance(frenzyType, FrenzyType):
            self.frenzyType = frenzyType.name
        else:
            self.frenzyType = frenzyType
        if isinstance(frenzyValue, Enum):
            self.frenzyValue = frenzyValue.name
        else:
            self.frenzyValue = frenzyValue
        self.minNumericValue = minNumericValue
        self.maxNumericValue = maxNumericValue
        self.prosodyMinOffset = prosodyMinOffset
        self.prosodyMaxOffset = prosodyMaxOffset
        self.replacementPattern = replacementPattern
        self.suppressStateClutter = suppressStateClutter
        self.applicationFilterRegex = applicationFilterRegex
        self.windowTitleRegex = windowTitleRegex
        self.urlRegex = urlRegex
        self.speechBehavior = speechBehavior
        self.customSpeechText = customSpeechText
        self.customLabel = customLabel
        self.voiceChangeSynthId = voiceChangeSynthId
        self.voiceChangeVoiceId = voiceChangeVoiceId

        try:
            self.regexp = re.compile(self.pattern, 0 if self.caseSensitive else re.IGNORECASE)
        except re.error:
            self.regexp = re.compile(".*", re.IGNORECASE)
        try:
            self._applicationFilterRegex = re.compile(applicationFilterRegex)
        except re.error:
            self._applicationFilterRegex = re.compile(".*")
        try:
            self._windowTitleRegex = re.compile(windowTitleRegex)
        except re.error:
            self._windowTitleRegex = re.compile(".*")
        try:
            self._urlRegex = re.compile(urlRegex)
        except re.error:
            self._urlRegex = re.compile(".*")
        self.speechCommand, self.postSpeechCommand = self.getSpeechCommand()

    def getDisplayName(self) -> Any:
        if getattr(self, "customLabel", ""):
            return self.customLabel
        ft = self.getFrenzyType()
        if ft in [FrenzyType.TEXT, FrenzyType.CHARACTER]:
            return self.comment or self.pattern
        if ft is None:
            return self.comment or self.pattern
        return f"{FRENZY_NAMES_SINGULAR[ft]}:{self.getFrenzyValueStr()}"

    def getReplacementDescription(self) -> Any:
        if self.ruleType == audioRuleWave:
            return f"Wav: {self.wavFile}"
        elif self.ruleType == audioRuleBuiltInWave:
            return self.builtInWavFile
        elif self.ruleType == audioRuleBeep:
            return f"Beep: {self.tone}@{self.duration}"
        elif self.ruleType == audioRuleProsody:
            if self.prosodyName == VOICE_CHANGE_PROSODY:
                return f"VoiceChange: {self.voiceChangeSynthId}/{self.voiceChangeVoiceId}"
            return f"Prosody: {self.prosodyName}:{self.prosodyOffset}:{self.prosodyMultiplier}"
        elif self.ruleType in [audioRuleTextSubstitution]:
            return f"TextSubstitution: '{self.replacementPattern}'"
        elif self.ruleType in [audioRuleNumericProsody]:
            return "DynamicNumericProsody"
        elif self.ruleType in [audioRuleNoop]:
            return "Noop"
        else:
            raise ValueError()

    def asDict(self) -> Any:
        return {k:v for k,v in self.__dict__.items() if k in self.jsonFields}
        
    def getFrenzyType(self) -> Any:
        if not self.frenzyType or len(self.frenzyType) == 0:
            return None
        return getattr(FrenzyType, self.frenzyType)
    
    def getFrenzyValue(self) -> Any:
        if self.frenzyValue is None:
            return None
        if len(self.frenzyValue) == 0:
            return None
        type = self.getFrenzyType()
        s = self.frenzyValue
        try:
            if type == FrenzyType.ROLE:
                return getattr(controlTypes.Role, s)
            elif type in [FrenzyType.STATE, FrenzyType.NEGATIVE_STATE]:
                return getattr(controlTypes.State, s)
            elif type == FrenzyType.FORMAT:
                return getattr(TextFormat, s)
            elif type == FrenzyType.NUMERIC_FORMAT:
                return getattr(NumericTextFormat, s)
            elif type == FrenzyType.OTHER_RULE:
                return getattr(OtherRule, s)
            else:
                raise ValueError
        except AttributeError:
            # A stale role/state/format name from an old rules file (e.g. EDIT).
            return None

    def getFrenzyValueStr(self) -> Any:
        if self.frenzyValue is None or len(self.frenzyValue) == 0:
            return None
        type = self.getFrenzyType()
        s = self.frenzyValue
        try:
            if type == FrenzyType.ROLE:
                return controlTypes.role._roleLabels.get(getattr(controlTypes.Role, s, None), s)
            elif type in [FrenzyType.STATE, FrenzyType.NEGATIVE_STATE]:
                return controlTypes.state._stateLabels.get(getattr(controlTypes.State, s, None), s)
            elif type == FrenzyType.FORMAT:
                return TEXT_FORMAT_NAMES.get(self.getFrenzyValue(), s)
            elif type == FrenzyType.NUMERIC_FORMAT:
                return NUMERIC_TEXT_FORMAT_NAMES.get(self.getFrenzyValue(), s)
            elif type == FrenzyType.OTHER_RULE:
                return OTHER_RULE_NAMES.get(self.getFrenzyValue(), s)
            else:
                return s
        except Exception:
            return s

    def getSpeechCommand(self) -> Any:
        if self.ruleType in [audioRuleBuiltInWave, audioRuleWave]:
            if self.ruleType == audioRuleBuiltInWave:
                wavFile = resolveSoundsRelPath(self.builtInWavFile) or os.path.join(
                    getSoundsPath(), self.builtInWavFile
                )
            else:
                wavFile = self.wavFile
            return PpWaveFileCommand(
                wavFile,
                startAdjustment=self.startAdjustment,
                endAdjustment=self.endAdjustment,
                volume=self.volume,
            ), None
        elif self.ruleType == audioRuleBeep:
            return PpBeepCommand(self.tone, self.duration, left=self.volume, right=self.volume), None
        elif self.ruleType == audioRuleProsody:
            if self.prosodyName == VOICE_CHANGE_PROSODY:
                return None, None
            classClass = getProsodyClass(self.prosodyName)
            if self.prosodyOffset is not None:
                # We shouldn't set offset to zero because it means restore defaults and confuses our nested prosody commands algorithm.
                offset = self.prosodyOffset or 0.001
                preCommand = classClass(offset=offset)
            else:
                preCommand = classClass(multiplier=self.prosodyMultiplier)
            postCommand = classClass()
            return preCommand, postCommand
        elif self.ruleType in [audioRuleTextSubstitution]:
            if self.replacementPattern is None:
                raise ValueError
            return self.replacementPattern, None
        elif self.ruleType in [audioRuleNumericProsody, audioRuleNoop]:
            return None, None
        else:
            raise ValueError()

    def getNumericSpeechCommand(self, numericValue: Any) -> Any:
        if self.ruleType == audioRuleNumericProsody:
            if (
                self.prosodyName is None or
                self.minNumericValue is None or
                self.maxNumericValue is None or 
                self.prosodyMinOffset is None or 
                self.prosodyMaxOffset  is None
            ):
                raise ValueError
            className = self.prosodyName
            className = className[0].upper() + className[1:] + 'Command'
            classClass = getattr(speech.commands, className)
            numericValue = max(self.minNumericValue, min(self.maxNumericValue, numericValue))
            if self.maxNumericValue == self.minNumericValue:
                offset = self.prosodyMinOffset
            else:
                offset = self.prosodyMinOffset + (self.prosodyMaxOffset - self.prosodyMinOffset) * (numericValue - self.minNumericValue) / (self.maxNumericValue - self.minNumericValue)
            if offset == 0:
                offset = 0.001
            preCommand = classClass(offset=offset)
            postCommand = classClass()
            return preCommand, postCommand
        elif self.ruleType == audioRuleTextSubstitution:
            if self.replacementPattern is None:
                raise ValueError
            preCommand = self.replacementPattern.format(numericValue)
            return preCommand, None
        else:
            raise ValueError()

    def processString(self, s: Any, *args: Any, **kwargs: Any) -> Any:
        if not self.enabled:
            yield s
            return
        for command in self.processStringInternal(s, *args, **kwargs):
            if command is None:
                continue
            if isinstance(command, str):
                if len(command) > 0:
                    yield command
            else:
                yield command

    def processStringInternal(self, s: Any, symbolLevel: Any, language: Any) -> Any:
        index = 0
        for match in self.regexp.finditer(s):
            index2 = match.start(0)
            yield s[index:index2]
            if self.speechCommand is not None:
                yield self.speechCommand
            
            speechBehavior = getattr(self, 'speechBehavior', 0)
            customText = getattr(self, 'customSpeechText', "")
            
            spoken_item = None
            if speechBehavior == 1 or (speechBehavior == 0 and self.passThrough):
                # returning masked string to avoid other rules processing this punctuation mark again
                spoken_item = MaskedString(match.group(0))
            elif speechBehavior == 2 and customText:
                spoken_item = MaskedString(customText)
            elif self.postSpeechCommand is not None:
                # For prosody commands with no explicit text behavior, we must output the original text
                spoken_item = match.group(0)
                
            if spoken_item is not None:
                yield spoken_item
                
            if self.postSpeechCommand is not None:
                yield self.postSpeechCommand
            index = match.end(0)
        yield s[index:]


rulesByFrenzy: Any = None
characterRules: Any = None
allProsodies: Any = None
cached_passThrough_regex: Any = None
rulesFileName = os.path.join(globalVars.appArgs.configPath, "earconsAndSpeechRules.json")
ppRulesFileName = os.path.join(globalVars.appArgs.configPath, "phoneticPunctuationRules.json")
defaultRulesFileName = os.path.join(os.path.dirname(__file__), "defaultEarconsAndSpeechRules.json")
_rules_lock = threading.Lock()
#: Set once the damaged rules file has been reported, so one bad file cannot
#: put a dialog on the screen on every reload.
_rules_error_reported = False


def _report_rules_file_error() -> None:
    """Say, once per session, that the rules file could not be read."""
    global _rules_error_reported
    if _rules_error_reported:
        return
    _rules_error_reported = True
    try:
        wx.CallAfter(
            gui.messageBox,
            _("File does not contain a valid rules list"),
            _("Earcons and Speech Rules"),
            wx.OK | wx.ICON_WARNING,
        )
    except Exception:
        log.debug("AudioThemes: could not report the damaged rules file", exc_info=True)


def reloadRules() -> Any:
    """Load the rules file into memory; True when the rules were loaded.

    A damaged file used to raise JSONDecodeError out of every caller: the
    settings panel could not be built at all, and at start-up the rules stayed
    empty for the rest of the session with nothing said. The file is now
    reported once, the rules already in memory are kept, and False is returned
    so the caller knows the file still needs fixing.
    """
    global rulesByFrenzy, characterRules, allProsodies, cached_passThrough_regex
    if not os.path.exists(rulesFileName):
        try:
            if os.path.exists(ppRulesFileName):
                # Copy, never rename: the user's old rules file stays exactly where
                # it is (the add-on does not move or rename a user's file), and the
                # migration cannot repeat because rulesFileName now exists.
                shutil.copy(ppRulesFileName, rulesFileName)
                wx.CallAfter(
                    gui.messageBox,
                    _(
                        "Phonetic punctuation add-on has been renamed to Earcons and Speech Rules.\n"
                        "We have automatically migrated all your phonetic punctuation rules to Earcons and Speech Rules add-on, so no further action is required.\n"
                        "Please feel free to explore add-on settings to discover new features.\n"
                    ),
                    _("Earcons and Speech Rules add-on"),
                    wx.OK|wx.ICON_INFORMATION,
                )
            else:
                shutil.copy(defaultRulesFileName, rulesFileName)
        except OSError:
            # No permission in the config folder, a full disk, a locked file:
            # there is nothing to load and nothing to overwrite.
            log.error("AudioThemes: could not create the rules file", exc_info=True)
            _report_rules_file_error()
            return False

    try:
        with open(rulesFileName, "r", encoding="utf-8") as f:
            rulesConfig = f.read()
    except (OSError, IOError):
        log.error("AudioThemes: could not read the rules file", exc_info=True)
        _report_rules_file_error()
        return False
    try:
        rulesList = json.loads(rulesConfig)
    except ValueError as error:
        log.error("AudioThemes: the rules file is not valid JSON: %s", error, exc_info=True)
        _report_rules_file_error()
        return False
    if not isinstance(rulesList, list):
        log.error(
            "AudioThemes: the rules file holds %s, not a list of rules",
            type(rulesList).__name__,
        )
        _report_rules_file_error()
        return False
    newRulesByFrenzy: dict[Any, Any] = {
        frenzy: []
        for frenzy in FrenzyType
    }
    newAllProsodies = set()
    errors = []
    for ruleDict in rulesList:
        try:
            rule = AudioRule(**ruleDict)
        except Exception as e:
            errors.append(e)
        else:
            try:
                frenzyType = rule.getFrenzyType()
            except Exception as e:
                errors.append(e)
                continue
            if frenzyType is None:
                errors.append(ValueError(f"Rule {rule.pattern!r} returned None for getFrenzyType()"))
                continue
            newRulesByFrenzy[frenzyType].append(rule)
            if rule.enabled and rule.ruleType == audioRuleProsody and rule.prosodyName != VOICE_CHANGE_PROSODY:
                newAllProsodies.add(rule.prosodyName)
    if len(errors) > 0:
        log.exception(f"Failed to load {len(errors)} audio rules; last exception:", errors[-1])
        wx.CallAfter(
            gui.messageBox,
            _("Failed to load {count} audio rule(s). They may have invalid fields or be corrupted.\nCheck the NVDA log for details.").format(count=len(errors)),
            _("Earcons and Speech Rules"),
            wx.OK|wx.ICON_WARNING,
        )
    
    newCharacterRules = {
        rule.pattern: rule
        for rule in newRulesByFrenzy[FrenzyType.CHARACTER]
        if rule.enabled
    }
    
    pattern = "|".join([
        rule.pattern
        for rule in newRulesByFrenzy[FrenzyType.TEXT]
        if rule.enabled and rule.passThrough
    ])
    if pattern:
        pattern = f"({pattern})+"
        try:
            new_cached_passThrough_regex = re.compile(pattern, re.UNICODE)
        except Exception as e:
            log.warning(f"Failed to compile passThrough regex {pattern!r}: {e}")
            new_cached_passThrough_regex = None
    else:
        new_cached_passThrough_regex = None

    with _rules_lock:
        rulesByFrenzy = newRulesByFrenzy
        allProsodies = newAllProsodies
        characterRules = newCharacterRules
        cached_passThrough_regex = new_cached_passThrough_regex
    _prosody_setting_cache.clear()

    frenzy.updateRules()
    return True

#: Whether the start-up work (rules + extension-plugin hooks) has run yet.
_rules_loaded_once = False


def onPostNvdaStartup() -> None:
    _ensure_startup_work()


def _ensure_startup_work(createRulesFile: bool = True) -> None:
    """Load the rules and install the extension-plugin hooks, once.

    ``core.postNvdaStartup`` fires once per NVDA run, so an add-on enabled
    without restarting NVDA registers its handler too late and the handler
    never runs: the speech rules would stay empty and the feature would be
    dead until the user opened the settings.  ``injectMonkeyPatches`` schedules
    this through ``wx.CallAfter`` for that case; on the normal start-up path the
    event has already done the work, so the guard makes the extra call free.

    ``createRulesFile`` is False for the deferred call: reloadRules() copies the
    bundled default into place when the file is missing, and a late enable must
    not write that file.  The normal start-up path keeps that first-run write.
    """
    global _rules_loaded_once
    if not _rules_loaded_once:
        # Deferred reloadRules from module-level __init__ to avoid blocking startup.
        loaded = True
        if createRulesFile or os.path.exists(rulesFileName):
            try:
                loaded = reloadRules() is not False
            except Exception:
                loaded = False
                log.error("AudioThemes: Failed to reload rules at startup", exc_info=True)
        # Only a load that worked counts as done: a damaged or unreadable file
        # is retried on the next call (the settings panel reloads it too)
        # instead of leaving the rules empty for the whole session.
        if loaded:
            _rules_loaded_once = True
        if rulesByFrenzy and any([len(rule.urlRegex) > 0 for rule in rulesByFrenzy.get(FrenzyType.TEXT, [])]) and not isURLResolutionAvailable():
            log.warning(
                "AudioThemes: the page address could not be read, so the text rules with a "
                "URL filter are disabled"
            )
            wx.CallAfter(
                gui.messageBox,
                _(
                    "Some speech rules filter on the address of the page, and it could not be read, so those rules are off until NVDA restarts.\n"
                    "Reading the address needs no other add-on.\n"
                ),
                _("Earcons and speech rules add-on Error"),
                wx.ICON_ERROR | wx.OK,
            )
        # Load CLDR emoji data in background, but only when the emoji feature is
        # on: the data is downloaded from unicode.org and cached on disk, and the
        # feature is off by default, so the default user pays neither.  The handler
        # loads it lazily if the feature is switched on later.
        if _emoji_feature_enabled():
            import threading
            threading.Thread(target=_load_cldr_emoji_data, daemon=True).start()
    _patch_nvda_extension_plugin()


def _patch_nvda_extension_plugin() -> None:
    """Patch NVDAExtensionGlobalPlugin's speech paths if present.

    Idempotent: a second call returns at once instead of capturing our own
    wrapper as the original.
    """
    global _original_ext_speechEx, _original_ext_sayAll, _ext_patched_myGet
    if _original_ext_speechEx is not None:
        return
    import sys
    for mod_name in list(sys.modules.keys()):
        if 'NVDAExtensionGlobalPlugin' in mod_name and 'speechEx' in mod_name:
            try:
                speechEx = sys.modules[mod_name]
                if not hasattr(speechEx, '_myGetTextInfoSpeech') or not callable(speechEx._myGetTextInfoSpeech):
                    log.debugWarning(f"NVDAExtensionGlobalPlugin module {mod_name} has no callable _myGetTextInfoSpeech, skipping patch")
                    break
                from speech import sayAll
                _original_ext_speechEx = speechEx._myGetTextInfoSpeech
                _original_ext_sayAll = sayAll.SayAllHandler._getTextInfoSpeech
                def _patched_myGet(info: Any, useCache: Any=True, formatConfig: Any=None, unit: Any=None, reason: Any=None, _prefixSpeechCommand: Any=None, onlyInitialFields: Any=False, suppressBlanks: Any=False) -> Any:
                    if reason is None:
                        reason = controlTypes.OutputReason.QUERY
                    yield from frenzy.new_getTextInfoSpeech(info, useCache, formatConfig, unit, reason, _prefixSpeechCommand, onlyInitialFields, suppressBlanks)
                _ext_patched_myGet = _patched_myGet
                speechEx._myGetTextInfoSpeech = _patched_myGet  # type: ignore[attr-defined]  # private NVDA attribute, not in typeshed
                # Also patch SayAllHandler._getTextInfoSpeech, which received a direct
                # reference to the original _myGetTextInfoSpeech at initialize() time.
                sayAll.SayAllHandler._getTextInfoSpeech = _patched_myGet
                log.warning(f"Patched NVDAExtensionGlobalPlugin speech paths in module: {mod_name}")
            except Exception as e:
                log.warning(f"Failed to patch NVDAExtensionGlobalPlugin speech paths: {e}", exc_info=True)
            break


def _emoji_feature_enabled() -> bool:
    """Whether the emoji feature is on (it is off by default).

    The CLDR emoji data is downloaded from unicode.org and cached on disk, so
    it is only brought in when something will use it.
    """
    try:
        from config import conf as _conf
        return bool(_conf["audiothemes"].get("emoji_enabled", False))
    except Exception:
        return False


# Imported once, at package import: this runs on a background thread, and a
# thread must never be the first importer of a submodule (that deadlocks
# against the thread still importing the package).
try:
    from . import emoji_cldr_data
except Exception:  # pragma: no cover
    emoji_cldr_data = None  # type: ignore[assignment]


def _load_cldr_emoji_data() -> Any:
    if emoji_cldr_data is None:
        return None
    return emoji_cldr_data.load()

_pp_post_startup_handler = core.postNvdaStartup.register(onPostNvdaStartup)

originalSpeechSpeechSpeak: Any = None
originalSpeechCancel: Any = None
originalProcessSpeechSymbols: Any = None

_cached_speech_symbolLevel = 100

def refreshCachedConfig() -> None:
    global _cached_speech_symbolLevel
    try:
        _cached_speech_symbolLevel = config.conf["speech"]["symbolLevel"]
    except Exception:
        _cached_speech_symbolLevel = 100
    _utils_mod._reset_pp_enabled_cache()

def _absorb_positional_symbolLevel(symbolLevel: Any, args: Any) -> Any:
    """Fold a positionally-passed ``symbolLevel`` out of ``*args``.

    NVDA's real signature is
    ``speak(speechSequence, symbolLevel, priority, speechViewer=..., inputCore=...)``
    - ``symbolLevel`` is the second POSITIONAL parameter and there is no
    ``*args``.  A caller (NVDA core or another add-on) that passes it
    positionally makes it land inside our ``*args``; forwarding that with a
    ``symbolLevel`` keyword plus ``*args`` then raises
    ``TypeError: got multiple values for argument 'symbolLevel'``.
    Returns ``(symbolLevel, remaining_args)``.
    """
    if symbolLevel is None and args:
        return args[0], args[1:]
    return symbolLevel, args


def _call_original_speak(speechSequence: Any, symbolLevel: Any, args: Any, kwargs: Any) -> Any:
    """Call NVDA's original ``speak`` with positional arguments.

    ``symbolLevel`` is passed POSITIONALLY to match NVDA's real signature and
    to avoid ever binding it twice when ``args`` carries extra positionals.
    """
    if originalSpeechSpeechSpeak is None:
        return None
    if symbolLevel is None:
        return originalSpeechSpeechSpeak(speechSequence, *args, **kwargs)
    return originalSpeechSpeechSpeak(speechSequence, symbolLevel, *args, **kwargs)


#: True while this module's hooks are installed.
#:
#: Another add-on can wrap our functions and keep the wrapper installed after
#: this one is unloaded.  Such a wrapper still calls the function it captured,
#: so that function has to go quiet by itself instead of keeping the rules
#: alive for a disabled add-on.
_patch_active = False


def preSpeak(speechSequence: Any, symbolLevel: Any=None, *args: Any, **kwargs: Any) -> Any:
    global speechCancelledFlag
    if not _patch_active:
        level, rest = _absorb_positional_symbolLevel(symbolLevel, args)
        return _call_original_speak(speechSequence, level, rest, kwargs)
    try:
        _utils_mod._reset_pp_enabled_cache()
    except Exception:
        log.debug("AudioThemes: swallowed Exception in phoneticPunctuation.preSpeak")
    try:
        if not isPhoneticPunctuationEnabled():
            level, rest = _absorb_positional_symbolLevel(symbolLevel, args)
            return _call_original_speak(speechSequence, level, rest, kwargs)

        if symbolLevel is None:
            symbolLevel = _cached_speech_symbolLevel
        newSequence = list(speechSequence)
        language = speech.getCurrentLanguage()
        appName, windowTitle, _ = getCurrentContext(fetch_url=False)
        url_fetched = False
        url = None
        with _rules_lock:
            text_rules = rulesByFrenzy.get(FrenzyType.TEXT, []) if rulesByFrenzy else []
        for rule in text_rules:
            try:
                if len(rule.applicationFilterRegex) > 0 and not rule._applicationFilterRegex.search(appName):
                    continue
                if len(rule.windowTitleRegex) > 0 and not rule._windowTitleRegex.search(windowTitle):
                    continue
                if len(rule.urlRegex) > 0:
                    if not url_fetched:
                        _, _, url = getCurrentContext(fetch_url=True)
                        url_fetched = True
                    if url is None or not rule._urlRegex.search(url):
                        continue
                newSequence = processRule(newSequence, rule, symbolLevel, language)
            except Exception:
                continue
        resetProsodiesSequence = []
        if speechCancelledFlag:
            try:
                resetProsodiesSequence = resetProsodies([])
            except Exception:
                resetProsodiesSequence = []
            speechCancelledFlag = False
        newSequence = postProcessSynchronousCommands(newSequence, symbolLevel)
        if resetProsodiesSequence:
            resetProsodiesSequence.extend(newSequence)
            newSequence = resetProsodiesSequence
        mylog(str(newSequence))
        
        # Emoji processing
        if is_emoji_enabled():
            newSequence = _processEmojiSequence(newSequence)
        newSequence.append(' ') # Otherwise v2024.2 throws weird Braille Exception
        
        return _call_original_speak(newSequence, symbolLevel, args, kwargs)
    except Exception as e:
        log.error(f"AudioThemes preSpeak error: {e}", exc_info=True)
        if originalSpeechSpeechSpeak is not None:
            level, rest = _absorb_positional_symbolLevel(symbolLevel, args)
            return _call_original_speak(speechSequence, level, rest, kwargs)

class EmojiSoundCommand(speech.commands.BaseCallbackCommand):
    """Plays emoji sound at the correct position during speech.
    Tries category-specific sound first, then emoji_before/emoji_after/emoji, then general fallback.
    """
    def __init__(self, category: Any=None, position: Any=None, sound_key: Any=SpecialProps.emoji) -> None:
        self.category = category
        self.position = position
        self.sound_key = sound_key

    def run(self) -> Any:
        try:
            handler = _utils_mod._handler_ref
            if handler and handler.enabled and handler.active_theme:
                cat_prop = get_special_prop_for_category(self.category) if self.category is not None else None
                vol = get_emoji_volume_for_category(self.category) if self.category is not None else get_emoji_volume()
                with handler.active_theme._lock:
                    keys_to_try = []
                    if cat_prop is not None:
                        keys_to_try.append(cat_prop)
                    if self.sound_key != SpecialProps.emoji:
                        keys_to_try.append(self.sound_key)
                    keys_to_try.append(SpecialProps.emoji)
                    key = None
                    for k in keys_to_try:
                        if k in handler.active_theme.sounds:
                            key = k
                            break
                if key is not None:
                    handler.play({"name": "emoji", "role": 0, "volume_override": vol / 100.0}, key)
        except Exception as e:
            log.warning(f"EmojiSoundCommand.run() failed: {e}")


# Module-level flag for emoji role sound suppression
_suppress_role_sound_flag = False
_suppress_role_sound_lock = threading.Lock()

# Build a quick pre-scan regex covering every emoji codepoint range handled by
# emoji_handler (including BMP-only emoji like \u2600, \u2764), plus variation
# selectors (FE00-FE0F) and a defensive catch-all for all supplementary-plane
# codepoints. Compiled once at import time.
_emoji_quick_ranges = [(0xFE00, 0xFE0F)]
for _cat, _ranges in _EMOJI_RANGES:
    _emoji_quick_ranges.extend(_ranges)
_emoji_quick_ranges.append((0x1F000, 0x1FFFF))
_emoji_quick_ranges.sort()
_emoji_quick_regex = re.compile(
    '[' + ''.join(r'\U%08X-\U%08X' % (lo, hi) for lo, hi in _emoji_quick_ranges) + ']'
)

def _has_emoji_codepoints(text: Any) -> Any:
    """Fast check if text contains any emoji-range codepoints using regex."""
    return bool(_emoji_quick_regex.search(text))

def _processEmojiSequence(sequence: Any) -> Any:
    global _suppress_role_sound_flag
    master_enabled = is_emoji_enabled()
    if not master_enabled:
        with _suppress_role_sound_lock:
            _suppress_role_sound_flag = False
        return sequence
    # Quick pre-scan: skip full processing if no string contains emoji codepoints
    has_emoji = False
    for item in sequence:
        if isinstance(item, str) and _has_emoji_codepoints(item):
            has_emoji = True
            break
    if not has_emoji:
        with _suppress_role_sound_lock:
            _suppress_role_sound_flag = False
        return sequence
    do_prefix_global = is_emoji_prefix_enabled()
    do_sound_global = is_emoji_sound_enabled()
    global_position = get_emoji_position()
    global_sound_position = get_emoji_sound_position()
    global_prefix = get_emoji_prefix_text()
    global_suffix = get_emoji_suffix_text()
    sound_repeat = get_emoji_sound_repeat()
    prefix_repeat = get_emoji_prefix_repeat()
    delay_before = get_emoji_delay_before()
    delay_after = get_emoji_delay_after()
    suppress_role = is_emoji_suppress_role_sound()
    found_emoji = False

    def _make_emoji_commands(cat: Any, snd_pos: Any, delay_b: Any, delay_a: Any, emoji_char: Any=None) -> Any:
        before: list[Any] = []
        after: list[Any] = []
        effective_snd_pos = snd_pos
        if cat is not None:
            cat_snd_pos = get_emoji_sound_position_for_category(cat)
            if cat_snd_pos != get_emoji_sound_position():
                effective_snd_pos = cat_snd_pos
        effective_prefix = get_emoji_prefix_text_for_category(cat) if cat is not None else global_prefix
        effective_suffix = get_emoji_suffix_text_for_category(cat) if cat is not None else global_suffix
        effective_pos = global_position
        if do_sound_global and effective_snd_pos != "none":
            if delay_b > 0:
                before.append(speech.commands.BreakCommand(delay_b))
            if effective_snd_pos in ("before", "both"):
                before.append(EmojiSoundCommand(category=cat, position="before", sound_key=SpecialProps.emoji_before))
            if effective_snd_pos in ("after", "both"):
                after.append(EmojiSoundCommand(category=cat, position="after", sound_key=SpecialProps.emoji_after))
            if delay_a > 0:
                after.append(speech.commands.BreakCommand(delay_a))
        if do_prefix_global and effective_pos != "none":
            prefix_text = effective_prefix + " " if effective_prefix else ""
            suffix_text = effective_suffix + " " if effective_suffix else ""
            if effective_pos in ("before", "both") and prefix_text.strip():
                before.append(prefix_text)
            if effective_pos in ("after", "both") and suffix_text.strip():
                after.append(suffix_text)
        return before, after

    def _get_emoji_text(emoji_char: Any) -> Any:
        desc = get_emoji_custom_description(emoji_char)
        if desc:
            return desc
        return emoji_char

    newSeq = []
    for item in sequence:
        if not isinstance(item, str):
            newSeq.append(item)
            continue
        emojis = find_emojis(item)
        if not emojis:
            newSeq.append(item)
            continue
        cats = {cat for _, cat, _, _ in emojis}
        if not any(is_category_enabled(c) for c in cats):
            newSeq.append(item)
            continue

        found_emoji = True

        # Filter blacklisted emojis
        emojis = [(e, c, s, en) for e, c, s, en in emojis if not is_emoji_blacklisted(e)]
        if not emojis:
            newSeq.append(item)
            continue

        # Determine if we have any sound or prefix to add
        has_any_sound = do_sound_global and global_sound_position != "none"
        has_any_prefix = do_prefix_global and global_position != "none"

        if not has_any_sound and not has_any_prefix:
            newSeq.append(item)
            continue

        # Determine repeat modes
        effective_sound_repeat = sound_repeat
        effective_prefix_repeat = prefix_repeat

        if effective_sound_repeat == "per_block" and effective_prefix_repeat == "per_block":
            # Both per_block: single block-level instructions
            before_cmds, after_cmds = _make_emoji_commands(None, global_sound_position, delay_before, delay_after)
            newSeq.extend(before_cmds)
            newSeq.append(item)
            newSeq.extend(after_cmds)
        elif effective_sound_repeat == "per_block" and effective_prefix_repeat == "per_emoji":
            # Sound per_block, prefix per_emoji
            # Insert block sound commands around the whole block, prefix per emoji inside
            snd_before_cmds, snd_after_cmds = _make_emoji_commands(None, global_sound_position, delay_before, delay_after)
            items = []
            items.extend(snd_before_cmds)
            last_end = 0
            for emoji, cat, start, end in emojis:
                if not is_category_enabled(cat):
                    continue
                items.append(item[last_end:start])
                pfx_before, pfx_after = _make_emoji_commands(cat, "none", 0, 0)
                items.extend(pfx_before)
                items.append(_get_emoji_text(emoji))
                items.extend(pfx_after)
                last_end = end
            items.append(item[last_end:])
            items.extend(snd_after_cmds)
            merged = _merge_strings(items)
            newSeq.extend(merged)
        elif effective_sound_repeat == "per_emoji" and effective_prefix_repeat == "per_block":
            # Sound per_emoji, prefix per_block
            pfx_before, pfx_after = _make_emoji_commands(None, "none", 0, 0)
            items = []
            items.extend(pfx_before)
            last_end = 0
            for emoji, cat, start, end in emojis:
                if not is_category_enabled(cat):
                    continue
                items.append(item[last_end:start])
                snd_before, snd_after = _make_emoji_commands(cat, global_sound_position, delay_before, delay_after)
                items.extend(snd_before)
                items.append(_get_emoji_text(emoji))
                items.extend(snd_after)
                last_end = end
            items.append(item[last_end:])
            items.extend(pfx_after)
            merged = _merge_strings(items)
            newSeq.extend(merged)
        else:
            # Both per_emoji: insert sound and prefix per emoji
            items = []
            last_end = 0
            for emoji, cat, start, end in emojis:
                if not is_category_enabled(cat):
                    continue
                items.append(item[last_end:start])
                before_cmds, after_cmds = _make_emoji_commands(cat, global_sound_position, delay_before, delay_after)
                items.extend(before_cmds)
                items.append(_get_emoji_text(emoji))
                items.extend(after_cmds)
                last_end = end
            items.append(item[last_end:])
            merged = _merge_strings(items)
            newSeq.extend(merged)
    with _suppress_role_sound_lock:
        _suppress_role_sound_flag = found_emoji and suppress_role
    return newSeq


def _merge_strings(items: Any) -> Any:
    """Merge adjacent string items in a list."""
    merged = []
    buf = ""
    for x in items:
        if isinstance(x, str):
            buf += x
        else:
            if buf:
                merged.append(buf)
                buf = ""
            merged.append(x)
    if buf:
        merged.append(buf)
    return merged

speechCancelledFlag = False

def is_emoji_suppress_role_flag_set() -> Any:
    """Check if the current utterance should suppress role sounds due to emoji presence."""
    with _suppress_role_sound_lock:
        return _suppress_role_sound_flag

def preCancelSpeech(*args: Any, **kwargs: Any) -> Any:
    global speechCancelledFlag
    if not _patch_active:
        if originalSpeechCancel is not None:
            return originalSpeechCancel(*args, **kwargs)
        return None
    speechCancelledFlag = True
    _utils_mod._reset_pp_enabled_cache()
    try:
        if isPhoneticPunctuationEnabled():
            commands.terminateCurrentChain()
    except Exception:
        log.debug("AudioThemes: swallowed Exception in phoneticPunctuation.preCancelSpeech")
    originalSpeechCancel(*args, **kwargs)

def preProcessSpeechSymbols(locale: Any, text: Any, level: Any) -> Any:
    if not cached_passThrough_regex:
        return originalProcessSpeechSymbols(locale, text, level)
    try:
        r = cached_passThrough_regex
        prevIndex = 0
        result = []
        for m in r.finditer(text):
            start = m.start(0)
            end = m.end(0)
            prefix = text[prevIndex:start]
            if len(prefix) > 0 and not speech.isBlank(prefix):
                chunk = originalProcessSpeechSymbols(locale, prefix, level)
                result.append(chunk)
            result.append(m.group(0))
            prevIndex = end
        suffix = text[prevIndex:]
        if (
            prevIndex == 0
            or (
                len(suffix) > 0 and
                not speech.isBlank(suffix)
            )
        ):
            chunk = originalProcessSpeechSymbols(locale, suffix, level)
            result.append(chunk)
        finalResult = "".join(result)
        return finalResult
    except Exception as e:
        log.error(f"AudioThemes preProcessSpeechSymbols error: {e}", exc_info=True)
        return originalProcessSpeechSymbols(locale, text, level)


def _patch_target(owner: Any, name: str, patched: Any) -> Any:
    """Install ``patched`` as ``owner.name`` and return the function it replaced.

    A reload re-executes this module, so its globals go back to ``None`` while
    the functions it installed stay in NVDA's modules.  Such a leftover is
    unwrapped (``_aat_replaced``) instead of being captured as "the original",
    which would otherwise stack one copy of the speech pipeline per reload.
    """
    try:
        current = getattr(owner, name)
    except AttributeError:
        return None
    if current is patched:
        # Already ours: the original is the one recorded when it was installed.
        return getattr(patched, "_aat_replaced", None)
    stale = getattr(current, "_aat_replaced", None)
    if stale is not None:
        current = stale
    try:
        patched._aat_replaced = current
        setattr(owner, name, patched)
    except Exception:
        # A patch that did not go in is a feature that is silently missing.
        log.warning(f"AudioThemes: could not patch {name}", exc_info=True)
        return None
    return current


def _restore_target(owner: Any, name: str, original: Any, patched: Any) -> None:
    """Put ``original`` back, only when ``patched`` is what is installed now.

    Never writes ``None`` over a live NVDA function, and never overwrites a
    patch another add-on installed after ours.  A failure here leaves our
    wrapper in NVDA with the add-on disabled, which is the failure mode nobody
    ever notices, so it is a warning rather than a debug line.
    """
    if original is None:
        return
    try:
        current = getattr(owner, name, None)
        if _same_function(current, original):
            # Already restored: a repeat restore is not a conflict.
            return
        if not _same_function(current, patched):
            log.warning(
                f"AudioThemes: {name} was wrapped by another add-on after this one; "
                "leaving the chain in place"
            )
            return
        setattr(owner, name, original)
    except Exception:
        log.warning(f"AudioThemes: could not restore {name}", exc_info=True)


def _same_function(left: Any, right: Any) -> bool:
    """Whether two references point at the same function.

    ``is`` on a bound method is always False: Python builds a new one on every
    access, so the comparison is made on the function behind the method.
    """
    return getattr(left, "__func__", left) is getattr(right, "__func__", right)


def _restore_instance_attribute(owner: Any, name: str, original: Any, patched: Any) -> None:
    """Put ``original`` back on an instance, only when ``patched`` is there now.

    The Say All object is shared: NVDA keeps a single ``speechWithoutPausesInstance``
    and every add-on that wants to see Say All speech wraps the same attribute.
    Writing our original back over a wrapper another add-on installed after ours
    switches its feature off until NVDA restarts, with nothing in the log, so the
    chain is left alone and the fact is recorded instead.
    """
    if original is None or patched is None:
        return
    try:
        if not _same_function(getattr(owner, name, None), patched):
            log.warning(
                f"AudioThemes: {name} was wrapped by another add-on after this one; "
                "leaving the chain in place"
            )
            return
        setattr(owner, name, original)
    except Exception:
        log.warning(f"AudioThemes: could not restore {name}", exc_info=True)


def injectMonkeyPatches() -> Any:
    global originalSpeechSpeechSpeak, originalSpeechCancel, originalProcessSpeechSymbols
    global original_processSpeechSymbol, original_getIndentationSpeech, original_getSelectionMessageSpeech
    global _patch_active

    replaced = _patch_target(speech.speech, "speak", preSpeak)
    if originalSpeechSpeechSpeak is None:
        originalSpeechSpeechSpeak = replaced
        # Somebody else's wrapper already on ``speak`` is chained, not dropped:
        # the user is told once, by name, and the log has the function.
        frenzy.note_foreign_origin("speak", replaced)
    installed_speak = speech.speech.speak
    speech.speak = installed_speak
    # Recorded so the restore can tell this patch from one another add-on puts
    # on the same Say All object later.  It is the function actually installed,
    # not the one we meant to install: ``_patch_target`` can decline.
    global _sayAllPatchedSpeak
    _sayAllPatchedSpeak = installed_speak
    try:
        speech.sayAll.SayAllHandler.speechWithoutPausesInstance.speak = installed_speak
    except Exception:
        log.debug("AudioThemes: swallowed Exception in phoneticPunctuation.injectMonkeyPatches")

    replaced = _patch_target(speech.speech, "cancelSpeech", preCancelSpeech)
    if originalSpeechCancel is None:
        originalSpeechCancel = replaced
    speech.cancelSpeech = speech.speech.cancelSpeech

    replaced = _patch_target(characterProcessing, "processSpeechSymbols", preProcessSpeechSymbols)
    if originalProcessSpeechSymbols is None:
        originalProcessSpeechSymbols = replaced

    # Register reloadRules to config profile switch instead of monkey patching tones.initialize
    import config
    try:
        if not getattr(config.post_configProfileSwitch, '_atm_reload_registered', False):
            config.post_configProfileSwitch.register(reloadRules)
            config.post_configProfileSwitch._atm_reload_registered = True
    except AttributeError:
        log.debug("AudioThemes: swallowed AttributeError in phoneticPunctuation.injectMonkeyPatches") # Not available in older NVDA versions

    try:
        frenzy.monkeyPatch()
    except Exception as e:
        log.warning(f"AudioThemes: frenzy.monkeyPatch() failed: {e}", exc_info=True)

    replaced = _patch_target(characterProcessing, "processSpeechSymbol", new_processSpeechSymbol)
    if original_processSpeechSymbol is None:
        original_processSpeechSymbol = replaced

    replaced = _patch_target(speech.speech, "getIndentationSpeech", new_getIndentationSpeech)
    if original_getIndentationSpeech is None:
        original_getIndentationSpeech = replaced

    replaced = _patch_target(speech.speech, "_getSelectionMessageSpeech", new_getSelectionMessageSpeech)
    if original_getSelectionMessageSpeech is None:
        original_getSelectionMessageSpeech = replaced

    # core.postNvdaStartup fires once per NVDA run: when the add-on is enabled
    # without a restart, the handler registered for it never runs and the rules
    # would stay empty.  The deferred call below is a no-op on the normal path.
    _patch_active = True
    try:
        import wx
        wx.CallAfter(_ensure_startup_work, False)
    except Exception:
        log.debug("AudioThemes: could not schedule the start-up work", exc_info=True)


def restoreMonkeyPatches() -> None:
    global _patch_active
    # First, so a wrapper another add-on kept cannot run our rules while the
    # rest of the hooks are being removed.
    _patch_active = False
    # CRITICAL: frenzy.monkeyUnpatch() must run BEFORE we restore speak,
    # because frenzy.monkeyUnpatch() sets speech.speech.speak = _original_speak,
    # which was captured as preSpeak (our function), not the real NVDA original.
    try:
        frenzy.monkeyUnpatch()
    except Exception:
        # One failing restore must not skip the rest: that would leave the
        # add-on "disabled" while its rules still rewrite every utterance.
        log.error("AudioThemes: frenzy.monkeyUnpatch() failed", exc_info=True)
    _restore_target(speech.speech, "speak", originalSpeechSpeechSpeak, preSpeak)
    _restore_target(speech, "speak", originalSpeechSpeechSpeak, preSpeak)
    global _sayAllPatchedSpeak
    _restore_instance_attribute(
        speech.sayAll.SayAllHandler.speechWithoutPausesInstance,
        "speak",
        originalSpeechSpeechSpeak,
        _sayAllPatchedSpeak,
    )
    _sayAllPatchedSpeak = None
    _restore_target(speech.speech, "cancelSpeech", originalSpeechCancel, preCancelSpeech)
    _restore_target(speech, "cancelSpeech", originalSpeechCancel, preCancelSpeech)
    _restore_target(characterProcessing, "processSpeechSymbols", originalProcessSpeechSymbols, preProcessSpeechSymbols)
    _restore_target(characterProcessing, "processSpeechSymbol", original_processSpeechSymbol, new_processSpeechSymbol)
    _restore_target(speech.speech, "getIndentationSpeech", original_getIndentationSpeech, new_getIndentationSpeech)
    _restore_target(speech.speech, "_getSelectionMessageSpeech", original_getSelectionMessageSpeech, new_getSelectionMessageSpeech)
    
    # Restore NVDAExtensionGlobalPlugin speech patches
    global _original_ext_speechEx, _original_ext_sayAll, _ext_patched_myGet
    if _original_ext_speechEx is not None:
        try:
            import sys
            for mod_name in list(sys.modules.keys()):
                if 'NVDAExtensionGlobalPlugin' in mod_name and 'speechEx' in mod_name:
                    speechEx = sys.modules[mod_name]
                    if getattr(speechEx, '_myGetTextInfoSpeech', None) is _ext_patched_myGet:
                        speechEx._myGetTextInfoSpeech = _original_ext_speechEx  # type: ignore[attr-defined]  # private NVDA attribute, not in typeshed
                    break
        except Exception as e:
            log.debugWarning(f"Failed to restore NVDAExtensionGlobalPlugin speechEx patch: {e}")
        _original_ext_speechEx = None
    if _original_ext_sayAll is not None:
        try:
            from speech import sayAll
            if getattr(sayAll.SayAllHandler, '_getTextInfoSpeech', None) is _ext_patched_myGet:
                sayAll.SayAllHandler._getTextInfoSpeech = _original_ext_sayAll
        except Exception as e:
            log.debugWarning(f"Failed to restore SayAllHandler patch: {e}")
        _original_ext_sayAll = None
    _ext_patched_myGet = None
    
    try:
        import config
        config.post_configProfileSwitch.unregister(reloadRules)
    except (AttributeError, ValueError):
        log.debug("AudioThemes: swallowed AttributeError|ValueError in phoneticPunctuation.restoreMonkeyPatches")
    try:
        # The flag lives on NVDA's Action object, which outlives this module: it
        # is the same object after a disable and a re-enable.  Left set, the
        # inject above would skip registering the reload again, and the rules
        # would stop following a profile switch until NVDA restarted.
        config.post_configProfileSwitch._atm_reload_registered = False
    except (AttributeError, TypeError):
        log.debug("AudioThemes: could not clear the profile-switch flag")
    from core import postNvdaStartup
    try:
        postNvdaStartup.unregister(onPostNvdaStartup)
    except (AttributeError, ValueError):
        log.debug("AudioThemes: swallowed AttributeError|ValueError in phoneticPunctuation.restoreMonkeyPatches")


def processRule(speechSequence: Any, rule: Any, symbolLevel: Any, language: Any) -> Any:
    newSequence = []
    for command in speechSequence:
        if isinstance(command, str):
            try:
                newSequence.extend(rule.processString(command, symbolLevel, language))
            except Exception:
                newSequence.append(command)
        else:
            newSequence.append(command)
    return newSequence

def postProcessSynchronousCommands(speechSequence: Any, symbolLevel: Any) -> Any:
    """
    This function groups together adjacent earcons.
    For some reason if we issue multiple adjacent wave commands, then either some of them don't get triggered at all,
    or there are extra silence in between.
    To work around that we replace adjacent earcons with a single PPChainCommand,
    that is clever enough to play all earcons with the right timing.
    Then we apply some more tweaks to fix other glitches.
    We also connect earcons separated by some meaningless commands together into a single chain.
    Examples of meaningless commands are LangChain commands or empty strings.
    """
    def isEmptyString(command: Any) -> Any:
        if not isinstance(command, str):
            return False
        if not command.strip():
            return True
        return False
    hasNonEmptyString = False
    newSequence = []
    excludeIndices = set()
    for i, item in enumerate(speechSequence):
        command = item
        if i in excludeIndices:
            continue
        if isinstance(command, PpSynchronousCommand):
            chain = [command]
            for j in range(i+1, len(speechSequence)):
                cj = speechSequence[j]
                if isinstance(cj, PpSynchronousCommand):
                    chain.append(cj)
                    excludeIndices.add(j)
                elif isEmptyString(cj):
                    excludeIndices.add(j)
                elif isinstance(cj, (speech.commands.LangChangeCommand, MaskedString, speech.commands.BaseProsodyCommand)):
                    pass
                else:
                    break
            chainCommand = PpChainCommand(chain)
            newSequence.append(chainCommand)
        elif not isEmptyString(command):
            # Inline unmask: unwrap MaskedString to plain str in the same pass
            if isinstance(command, MaskedString):
                command = command.s
            if isinstance(command, str):
                hasNonEmptyString = True
            newSequence.append(command)
    newSequence = eloquenceFix(newSequence, hasNonEmptyString)
    newSequence = fixProsodyCommands(newSequence)
    return newSequence

def eloquenceFix(speechSequence: Any, hasNonEmptyString: Any=None) -> Any:
    """
    With some versions of eloquence driver, when the entire utterance has been replaced with audio icons, and therefore there is nothing else to speak,
    the driver for some reason issues the callback command after the break command, not before.
    To work around this, we detect this case and remove break command completely.
    """
    if hasNonEmptyString is not None:
        hasNonEmpty = hasNonEmptyString
    else:
        language = speech.getCurrentLanguage()
        symbolLevel = _cached_speech_symbolLevel
        try:
            hasNonEmpty = any(
                isinstance(element, str)
                and not speech.isBlank(speech.processText(language, element, symbolLevel))
                for element in speechSequence
            )
        except Exception:
            hasNonEmpty = any(isinstance(element, str) and element.strip() for element in speechSequence)
    if hasNonEmpty:
        return speechSequence
    indicesToRemove = []
    for i in range(1, len(speechSequence)):
        if  (
            isinstance(speechSequence[i], speech.commands.BreakCommand)
            and isinstance(speechSequence[i-1], PpChainCommand)
        ):
            indicesToRemove.append(i)
    return [speechSequence[i] for i in range(len(speechSequence)) if i not in indicesToRemove]


prosodyStacks: dict[Any, Any] = collections.defaultdict(lambda: [])
prosodyOffsets: dict[Any, Any] = collections.defaultdict(lambda: 0)
_prosody_setting_cache: dict[Any, Any] = {}
def _findProsodySetting(cls) -> Any:
    cached = _prosody_setting_cache.get(cls)
    if cached is not None or cls in _prosody_setting_cache:
        return cached
    clsName = cls.__name__
    commandSuffix = 'Command'
    if not clsName.endswith(commandSuffix):
        return None
    prosodyName = clsName[:-len(commandSuffix)].lower()
    for srs in globalVars.settingsRing.settings:
        if srs.setting.id == prosodyName:
            _prosody_setting_cache[cls] = srs
            return srs
    _prosody_setting_cache[cls] = None
    return None
def fixProsodyCommands(sequence: Any) -> Any:
    """
    Prosody commands in NVDA don't support nesting natively.
    E.g., if you increase pitch by 10, and then increase pitch by 10 again, these numbers don't add up.
    The latter pitch command will simply override the former one.
    That is not desired behavior; we would like pitch offsets to be additive.
    We can't deal with multiplicative  prosody commands, so we just don't support them here.
    Adjusting prosody offsets in this function so that they support nesting.
    """
    # global prosodyStacks, prosodyOffsets
    try:
        # Fast path: if no prosody commands exist, skip list rebuild entirely
        has_prosody = False
        for cmd in sequence:
            if isinstance(cmd, speech.commands.BaseProsodyCommand):
                has_prosody = True
                break
        if not has_prosody:
            return sequence
        result = []
        for _i, item in enumerate(sequence):
            command = item
            if isinstance(command, speech.commands.BaseProsodyCommand):
                cls = type(command)
                if command._multiplier != 1:
                    log.error("Multiplicative prosody commands detected. This is not supported by Earcons and Speech Rules add-on.")
                    return sequence
                commandOffset = command._offset
                if commandOffset == 0:
                    # stack pop
                    if len(prosodyStacks[cls]) == 0:
                        log.error("Stack underflow during fixProsodyCommands in Earcons and Speech Rules add-on.")
                        return sequence
                    prosodyOffsets[cls] = prosodyStacks[cls][-1]
                    del prosodyStacks[cls][-1]
                else:
                    prosodyStacks[cls].append(prosodyOffsets[cls])
                    prosodyOffsets[cls] += commandOffset
                command = copy.copy(command)
                # Let's make sure the offset doesn't go beyond (0, 100) interval - otherwise synths will ignore this command.
                ps = _findProsodySetting(cls)
                if ps is not None:
                    maxOffset = ps.max - ps.value
                    minOffset = ps.min - ps.value
                    effectiveOffset = max(
                        minOffset,
                        min(
                            maxOffset,
                            prosodyOffsets[cls]
                        )
                    )
                else:
                    effectiveOffset = prosodyOffsets[cls]
                command._offset = effectiveOffset
                command.isDefault = command._offset == 0
            result.append(command)
        return result
    except Exception as e:
        log.error(f"AudioThemes fixProsodyCommands error: {e}", exc_info=True)
        return sequence

def resetProsodies(sequence: Any) -> Any:
    prosodyStacks.clear()
    prosodyOffsets.clear()
    if not allProsodies or len(allProsodies) == 0:
        return sequence
    try:
        return [getProsodyClass(prosodyName)() for prosodyName in allProsodies] + sequence
    except Exception as e:
        log.error(f"AudioThemes resetProsodies error: {e}", exc_info=True)
        return sequence

original_processSpeechSymbol: Any = None
_original_ext_speechEx: Any = None
_original_ext_sayAll: Any = None
#: The wrapper this module installed on NVDAExtensionGlobalPlugin, if any.
_ext_patched_myGet: Any = None

#: What ``injectMonkeyPatches`` put on the Say All object, so the restore knows
#: whether that attribute still holds our patch or another add-on's.
_sayAllPatchedSpeak: Any = None

@lru_cache(maxsize=256)
def _cached_native_symbol(locale: Any, symbol: Any, level: Any) -> Any:
    return originalProcessSpeechSymbols(locale, symbol, level)

def new_processSpeechSymbol(locale: Any, symbol: Any) -> Any:
    try:
        return _new_processSpeechSymbol_inner(locale, symbol)
    except Exception:
        # NVDA does not wrap this call, so anything raised here loses the
        # whole text chunk being spoken.  Fall back to NVDA's own symbol.
        log.error("AudioThemes: processSpeechSymbol failed", exc_info=True)
        if original_processSpeechSymbol is None:
            return symbol
        return original_processSpeechSymbol(locale, symbol)


def _new_processSpeechSymbol_inner(locale: Any, symbol: Any) -> Any:
    if isPhoneticPunctuationEnabled():
        with _rules_lock:
            rule = characterRules.get(symbol, None) if characterRules else None
        if rule is not None:
            # Respect NVDA's symbol level setting.
            # Use the original (unpatched) processSpeechSymbols to check what NVDA
            # would do with this symbol at the current level.
            # If NVDA would keep it unchanged (i.e., below the level threshold)
            # or produce empty output, we should NOT fire the earcon either.
            currentLevel = _cached_speech_symbolLevel
            try:
                nativeOut = _cached_native_symbol(locale, symbol, currentLevel)
                if nativeOut == symbol or not nativeOut.strip():
                    return nativeOut
            except Exception as e:
                import logging
                logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
            speechBehavior = getattr(rule, 'speechBehavior', 0)
            customText = getattr(rule, 'customSpeechText', "")
            try:
                cmd = rule.getSpeechCommand()[0]
            except Exception:
                cmd = None
            
            if cmd is not None:
                try:
                    speech.speak([cmd])
                except Exception as e:
                    log.warning(f"new_processSpeechSymbol: failed to speak earcon for {symbol!r}: {e}")

            if speechBehavior == 1:
                return symbol
            elif speechBehavior == 2 and customText:
                return customText

            return ""
            
    return original_processSpeechSymbol(locale, symbol)

original_getIndentationSpeech: Any = None
def new_getIndentationSpeech(indentation: Any, formatConfig: Any) -> Any:
    """Retrieves the indentation speech sequence for a given string of indentation.
    @param indentation: The string of indentation.
    @param formatConfig: The configuration to use.
    """
    if not isPhoneticPunctuationEnabled():
        return original_getIndentationSpeech(indentation, formatConfig)
    try:
        speechIndentConfig = formatConfig.get("reportLineIndentation", ReportLineIndentation.OFF) in (
            ReportLineIndentation.SPEECH,
            ReportLineIndentation.SPEECH_AND_TONES,
        )
        toneIndentConfig = (
            formatConfig.get("reportLineIndentation", ReportLineIndentation.OFF)
            in (
                ReportLineIndentation.TONES,
                ReportLineIndentation.SPEECH_AND_TONES,
            )
            and getattr(getattr(speech.speech, '_speechState', None), 'speechMode', None) == speech.speech.SpeechMode.talk
        )
    except Exception:
        return original_getIndentationSpeech(indentation, formatConfig)
    indentSequence = []
    if not indentation:
        if toneIndentConfig:
            indentSequence.append(speech.commands.BeepCommand(speech.speech.IDT_BASE_FREQUENCY, speech.speech.getIndentToneDuration()))
        if speechIndentConfig:
            # mltony change
            otherRules = getattr(frenzy, 'otherRules', None) or {}
            noIndentList = otherRules.get(OtherRule.NO_INDENT, None)
            if noIndentList:
                noIndentRule = frenzy.getActiveRuleContext(noIndentList, *_utils_mod.getCurrentContext())
                if noIndentRule is None:
                    noIndentRule = noIndentList[0]
                cmd = noIndentRule.getSpeechCommand()[0]
                speechBehavior = getattr(noIndentRule, 'speechBehavior', 0)
                customText = getattr(noIndentRule, 'customSpeechText', "")
                
                if cmd:
                    indentSequence.append(cmd)
                if speechBehavior == 1:
                    indentSequence.append(_("no indent"))
                elif speechBehavior == 2 and customText:
                    indentSequence.append(customText)
            else:
                indentSequence.append(
                    # Translators: This is spoken when the given line has no indentation.
                    _("no indent"),
                )
        return indentSequence

    # The non-breaking space is semantically a space, so we replace it here.
    indentation = indentation.replace("\xa0", " ")
    res = []
    locale = languageHandler.getLanguage()
    quarterTones = 0
    for m in speech.speech.RE_INDENTATION_CONVERT.finditer(indentation):
        raw = m.group()
        symbol = characterProcessing.processSpeechSymbol(locale, raw[0])
        count = len(raw)
        if symbol == raw[0]:
            # There is no replacement for this character, so do nothing.
            res.append(raw)
        elif count == 1:
            res.append(symbol)
        else:
            # @mltony Changed here: supporting earcons for symbols
            #res.append("{count} {symbol}".format(count=count, symbol=symbol))
            res.append(f"{count}")
            res.append(symbol)
        quarterTones += count * 4 if raw[0] == "\t" else count

    speak = speechIndentConfig
    if toneIndentConfig:
        if quarterTones <= speech.speech.IDT_MAX_SPACES:
            pitch = speech.speech.IDT_BASE_FREQUENCY * 2 ** (quarterTones / 24.0)  # 24 quarter tones per octave.
            indentSequence.append(speech.commands.BeepCommand(pitch, speech.speech.getIndentToneDuration()))
        else:
            # we have more than 72 spaces (18 tabs), and must speak it since we don't want to hurt the users ears.
            speak = True
    if speak:
        indentSequence.extend(res)
    return indentSequence

original_getSelectionMessageSpeech: Any = None
def new_getSelectionMessageSpeech(
	message: Any,
	text: Any,
) -> Any:
    """
    When we replace say space character with an earcon, then "space selected" message doesn't work well.
    Fixing that behavior.
    """
    try:
        # Only a single non-string stands in for the text (an earcon).  NVDA now
        # takes a speech sequence here and splits the message around its own
        # placeholder (speech.py _getSelectionMessageSpeech), so wrapping a
        # sequence in another list would build a malformed, nested sequence.
        if (
            isPhoneticPunctuationEnabled()
            and not isinstance(text, str)
            and not isinstance(text, (list, tuple))
        ):
            return [
                message.replace('%s', ''),
                text,
            ]
    except Exception:
        log.debug("AudioThemes: selection message override skipped", exc_info=True)

    if original_getSelectionMessageSpeech is None:
        return [message]
    return original_getSelectionMessageSpeech(message, text)
