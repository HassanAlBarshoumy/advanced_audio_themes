# -*- coding: UTF-8 -*-
# A part of the Advanced Audio Themes addon for NVDA
# Originally part of the Earcons and Speech rules addon for NVDA by Tony Malykh.
# Integrated and maintained by Hassan AlBarshoumy.
# Special thanks: Ahmed Sami
# This file is covered by the GNU General Public License.

try:
    import audioop
    _HAS_AUDIOOP = True
except ImportError:
    _HAS_AUDIOOP = False
import config
import collections
import controlTypes
import globalPluginHandler
import json
from logHandler import log
import re
import speech
import speech.commands
import textInfos
import threading
import time
from typing import Any, cast

from .common import *
from . import common
from .utils import *
from . import utils
from .commands import *

from .commands import PpSynchronousCommand

# ``from .utils import *`` / ``from .commands import *`` both bind ``array`` to
# the module (they each do ``import array``), which used to leave ``array(...)``
# below calling a module. The class is imported under a private name that the
# star imports cannot overwrite.
from array import array as _array  # noqa: E402
from controlTypes import OutputReason
from config.configFlags import ReportLineIndentation

# This module installs the add-on's own catalogue: ``initTranslation`` puts the
# translation function in ``builtins``, where every add-on that calls it later
# replaces that one name for the whole process.  A module that only reads ``_``
# gets whichever add-on installed it last, and its strings come out in English.
import addonHandler

try:
	addonHandler.initTranslation()
except AttributeError:
	log.debug("AudioThemes: swallowed AttributeError in frenzy.py")



try:
    _ctypes_mod: Any = __import__('_ctypes')
except ImportError:
    _ctypes_mod = None

ROLE_TO_FORMAT_KEY = {
    controlTypes.Role.LINK: "reportLinks",
    controlTypes.Role.HEADING: "reportHeadings",
    controlTypes.Role.TABLE: "reportTables",
    controlTypes.Role.LIST: "reportLists",
    controlTypes.Role.BLOCKQUOTE: "reportBlockQuotes",
    controlTypes.Role.FRAME: "reportFrames",
    controlTypes.Role.LANDMARK: "reportLandmarks",
    controlTypes.Role.ARTICLE: "reportArticles",
    controlTypes.Role.COMMENT: "reportComments",
}

# Roles that are structure, not content: a document, a pane, a window, and the
# paragraph/section/text-frame wrappers NVDA puts around text.  One list, used
# here and by the state-sound path in the global plugin (_CONTAINER_ROLES
# there is imported from this one), so the two can never drift apart again.
_CONTAINER_ROLE_NAMES = (
    "DOCUMENT",
    "PARAGRAPH",
    "SECTION",
    "TEXTFRAME",
    "PANE",
    "WINDOW",
    "APPLICATION",
    "UNKNOWN",
)

_CONTAINER_ROLES = frozenset(
    role
    for role in (getattr(controlTypes.Role, name, None) for name in _CONTAINER_ROLE_NAMES)
    if role is not None
)

_CONTAINER_ROLE_VALUES = frozenset(getattr(role, "value", role) for role in _CONTAINER_ROLES)

# Kept under the old name for callers that still import it.
_IGNORED_ROLES = _CONTAINER_ROLE_VALUES

_DEFAULT_FRENZY_CONFIG = {
    "speak_roles": True,
    "announceFormat": "0",
    "roleAnnounceFormats": "{}",
    "blacklisted_roles": "[19]",
    "audio_ducking_enabled": False,
    "audio_ducking_volume": 30,
    "ducking_categories": '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}',
}

_frenzy_cached_config = dict(_DEFAULT_FRENZY_CONFIG)
_frenzy_config_version = 0
_cached_blacklisted_roles = [19]
_cached_blacklisted_roles_version = -1
_cached_delayed_char_descriptions = False
_cached_doc_formatting: dict[Any, Any] = {}
_cached_role_formats_json: Any = None
_cached_role_formats_dict: dict[Any, Any] = {}

def refreshFrenzyCachedConfig() -> None:
    global _frenzy_cached_config, _frenzy_config_version, _cached_delayed_char_descriptions, _cached_doc_formatting
    global _cached_role_formats_json, _cached_role_formats_dict
    _frenzy_cached_config = dict(_DEFAULT_FRENZY_CONFIG)
    ac = config.conf["audiothemes"]
    for key in _frenzy_cached_config:
        _frenzy_cached_config[key] = ac.get(key, _frenzy_cached_config[key])
    _frenzy_config_version += 1
    _cached_delayed_char_descriptions = config.conf["speech"].get("delayedCharacterDescriptions", False)
    try:
        _cached_doc_formatting = config.conf["documentFormatting"]
    except Exception:
        _cached_doc_formatting = {}
    try:
        rj = _frenzy_cached_config.get("roleAnnounceFormats", "{}")
        _cached_role_formats_json = rj
        _cached_role_formats_dict = json.loads(cast(Any, rj))
    except Exception:
        _cached_role_formats_json = None
        _cached_role_formats_dict = {}

def _get_blacklisted_roles() -> Any:
    global _cached_blacklisted_roles, _cached_blacklisted_roles_version
    if _cached_blacklisted_roles_version == _frenzy_config_version:
        return _cached_blacklisted_roles
    fc = _frenzy_cached_config
    val = fc.get("blacklisted_roles", "[19]")
    try:
        if isinstance(val, list):
            if all(isinstance(r, int) for r in val):
                _cached_blacklisted_roles = val
                _cached_blacklisted_roles_version = _frenzy_config_version
                return _cached_blacklisted_roles
        if isinstance(val, str):
            parsed = json.loads(val)
            if isinstance(parsed, list) and all(isinstance(r, int) for r in parsed):
                _cached_blacklisted_roles = parsed
                _cached_blacklisted_roles_version = _frenzy_config_version
                return _cached_blacklisted_roles
    except Exception:
        log.debug("AudioThemes: swallowed Exception in frenzy._get_blacklisted_roles")
    _cached_blacklisted_roles = [19]
    _cached_blacklisted_roles_version = _frenzy_config_version
    return _cached_blacklisted_roles


#: Speech functions this module installed a wrapper on: name -> (owner, attribute,
#: the wrapper installed, what it replaced).  Kept so a wrapper another add-on
#: puts on top later in the session can be recognised while it matters, not only
#: when the add-on is being unloaded.
_installed: dict = {}

#: One announcement per session per kind of finding.  A user needs to hear this
#: once, not on every utterance.
_announced: set = set()

#: How this module's speech hooks could stop composing with another add-on's, and
#: the way out.  NVDA's own ``speech.extensions`` (pre_speech,
#: filter_speechSequence, post_speech) is the only route that composes cleanly,
#: because it never replaces a function: it adds a filter NVDA calls itself.
#: autoTTS uses it and coexists with everything.
#:
#: The functions below cannot all move there today.  getTextInfoSpeech,
#: getPropertiesSpeech and getControlFieldSpeech are re-implemented here, not
#: wrapped, because the rules rewrite the order of the role and state blocks and
#: put earcons inside the sequence - a filter that sees the finished sequence can
#: neither reorder it nor know which block came from which element.  The public
#: extension points also do not expose the property speech at all.
#:
#: The direction, when this is next opened: move what fits onto
#: filter_speechSequence (the word and symbol rewrites, the emoji substitution),
#: keep the reordering on the fork, and shrink the fork to the property speech it
#: is actually needed for.  Until then a foreign wrapper is announced, never
#: silently overridden and never a reason to switch the feature off.


#: The name of this add-on's own package.  A wrapper that belongs to one of our
#: own modules is not another add-on, however it ended up in the chain: the
#: health check and the health report both went as far as telling the user that
#: "audiothemes" works on the same functions as Advanced Audio Themes.
_OWN_PACKAGE = "audiothemes"


def _is_ours(function: Any) -> bool:
    """Whether ``function`` is one of this add-on's own hooks.

    A bound method carries the module its function was defined in, so the
    speech hook the plugin installs in ``configure()`` is recognised as ours
    however it reached the attribute: it is a method of a class in this
    package, and telling the user that "another add-on wrapped a speech
    function" because of our own hook is simply false.
    """
    module = getattr(function, "__module__", "") or ""
    for prefix in ("globalPlugins.", "synthDrivers."):
        if module.startswith(prefix):
            # The package's own path, exactly: globalPlugins.audiothemes.  A
            # different add-on that happens to have "audiothemes" further down
            # its module path is still a different add-on, and so is one named
            # audio_themes_NG.
            return module[len(prefix):].split(".")[0] == _OWN_PACKAGE
    return False


def _foreign_add_on(function: Any) -> str:
    """The add-on a wrapper belongs to, or "" when it is not another add-on.

    Only a module under ``globalPlugins`` or ``synthDrivers`` counts: a C
    function, a builtin or an NVDA module is left alone, so this can never name
    an add-on that is not there.  Neither does one of this add-on's own modules:
    this package is ``globalPlugins.audiothemes`` and everything under it is us.
    """
    module = getattr(function, "__module__", "") or ""
    for prefix in ("globalPlugins.", "synthDrivers."):
        if module.startswith(prefix):
            if _is_ours(function):
                return ""
            return module[len(prefix):].split(".")[0]
    return ""


def _announce_once(key: str, message: str) -> None:
    """Say something once per session, and always leave it in the log."""
    log.warning(f"AudioThemes: {message}")
    if key in _announced:
        return
    _announced.add(key)
    try:
        import ui

        ui.message(message)
    except Exception:
        log.warning("AudioThemes: could not speak the speech-patch notice", exc_info=True)


def note_foreign_origin(functionName: str, original: Any) -> None:
    """Record that ``functionName`` was already wrapped when this add-on loaded."""
    addon = _foreign_add_on(original)
    if not addon:
        return
    log.warning(
        f"AudioThemes: {functionName} was already wrapped by {addon} when this add-on "
        "loaded; both are now in the same chain"
    )
    _announce_once(
        "foreign-at-install",
        _(
            "Another add-on works on the same speech functions as Advanced Audio Themes: {addon}. "
            "The two may not work together, and both can stay installed. "
            "The NVDA log names each function."
        ).format(addon=addon),
    )


#: (function, add-on) pairs already reported by notice_if_wrapped_on_top().
#: The health check runs every few seconds for the whole session, so a wrapper
#: that is still there must not fill the NVDA log with one WARNING per tick.
_reported_on_top: set = set()


def notice_if_wrapped_on_top() -> None:
    """Announce a wrapper another add-on put over one of ours after we loaded.

    Called from the plugin's health check, so the user hears about it while the
    add-on is still running rather than at unload, when it is too late to matter.
    A hook of this add-on's own is not another add-on: in the real boot order
    the plugin's deferred configure() puts its speech hook over ours, and
    announcing that as a foreign wrapper told the user about an add-on that was
    never there.
    """
    for functionName, (owner, name, patched, original) in list(_installed.items()):
        try:
            current = getattr(owner, name, None)
        except Exception:
            continue
        if _same_function(current, patched) or _same_function(current, original):
            continue
        if _is_ours(current):
            continue
        addon = _foreign_add_on(current) or _("another add-on")
        if (functionName, addon) in _reported_on_top:
            continue
        _reported_on_top.add((functionName, addon))
        log.warning(
            f"AudioThemes: {functionName} was wrapped by {addon} after this add-on loaded; "
            "its wrapper sits on top of ours"
        )
        _announce_once(
            "foreign-on-top",
            _(
                "An add-on wrapped a speech function of Advanced Audio Themes after it started: {addon}. "
                "It stays on top until NVDA restarts. The NVDA log names each function."
            ).format(addon=addon),
        )
        return


original_getObjectPropertiesSpeech: Any = None

def new_getObjectPropertiesSpeech(
        obj: Any,
        reason: Any = controlTypes.OutputReason.QUERY,
        _prefixSpeechCommand: Any = None,
        **allowedProperties: Any
) -> Any:
    try:
        return _new_getObjectPropertiesSpeech_inner(obj, reason, _prefixSpeechCommand, **allowedProperties)
    except Exception:
        try:
            if original_getObjectPropertiesSpeech is not None:
                return original_getObjectPropertiesSpeech(obj, reason, _prefixSpeechCommand, **allowedProperties)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in frenzy.new_getObjectPropertiesSpeech")
        return []

def _new_getObjectPropertiesSpeech_inner(
        obj: Any,
        reason: Any = controlTypes.OutputReason.QUERY,
        _prefixSpeechCommand: Any = None,
        **allowedProperties: Any
) -> Any:
    if obj is None:
        if original_getObjectPropertiesSpeech is not None:
            return original_getObjectPropertiesSpeech(
                obj, reason, _prefixSpeechCommand, **allowedProperties
            )
        return

    fc = _frenzy_cached_config
    global_fmt = fc.get("announceFormat", "0")
    speak_roles = fc.get("speak_roles", True)
    
    roleFormatsDict = _cached_role_formats_dict
    
    # Determine format for this specific role
    try:
        role_val = obj.role
        role_key = str(role_val.value) if hasattr(role_val, 'value') else str(role_val)
    except Exception:
        role_key = ""
    fmt = roleFormatsDict.get(role_key, None)
    if fmt is None or fmt == "global":
        fmt = global_fmt
        
    # Helper to generate properties specifically
    def get_prop(**props: Any) -> Any:
        res = []
        patchedProps = props.copy()
        
        if props.get('role', False):
            if not speak_roles:
                patchedProps['role'] = False

        if props.get('role', False) and isPhoneticPunctuationEnabled():
            role = obj.role
            ruleList = roleRules.get(role, [])
            if ruleList:
                rule = getActiveRuleContext(ruleList, *utils.getCurrentContext())
                if rule is not None:
                    speechBehavior = getattr(rule, 'speechBehavior', 0)
                    if speechBehavior != 1:
                        patchedProps['role']=False
                    command = rule.speechCommand
                    if command:
                        res.append(command)
                    if speechBehavior == 2 and getattr(rule, 'customSpeechText', ""):
                        res.append(rule.customSpeechText)
                    
        try:
            orig_res = original_getObjectPropertiesSpeech(obj, reason=reason, _prefixSpeechCommand=None, **patchedProps)
        except Exception:
            orig_res = []
        
        cleaned_orig_res = []
        for item in orig_res:
            if isinstance(item, str):
                cleaned = item.replace(PROPERTY_SPEECH_SIGNATURE2, "")
                if PROPERTY_SPEECH_SIGNATURE in cleaned:
                    cleaned = cleaned.replace(PROPERTY_SPEECH_SIGNATURE, "")
            else:
                cleaned = item
            if cleaned:
                cleaned_orig_res.append(cleaned)
                
        res.extend(cleaned_orig_res)
        return res

    # If it is standard NVDA formatting or they aren't asking for name/role/states together
    if fmt == "0" or not allowedProperties.get("name", False) or (not allowedProperties.get("role", False) and not allowedProperties.get("states", False)):
        seq = []
        if _prefixSpeechCommand:
            seq.append(_prefixSpeechCommand)
        seq.extend(get_prop(**allowedProperties))
        return seq

    # We are using custom formatting (rsc or sc) AND NVDA is requesting multiple properties
    base_kwargs = {k: False for k, v in allowedProperties.items() if isinstance(v, bool)}
    seq = []
    if _prefixSpeechCommand:
        seq.append(_prefixSpeechCommand)
        
    def add_part(part_name: Any) -> None:
        if allowedProperties.get(part_name, False):
            kwargs = base_kwargs.copy()
            kwargs[part_name] = True
            part_seq = get_prop(**kwargs)
            if part_seq:
                seq.extend(part_seq)
                if seq and isinstance(seq[-1], str) and not seq[-1].endswith(" "):
                    seq[-1] = seq[-1] + " "

    if fmt == "rsc":
        add_part("role")
        add_part("states")
        add_part("name")
    elif fmt == "sc":
        add_part("states")
        add_part("name")
        add_part("role")

    # Add remaining requested properties in default NVDA order
    remaining_kwargs = base_kwargs.copy()
    for k, v in allowedProperties.items():
        if isinstance(v, bool):
            if k not in ("role", "states", "name"):
                remaining_kwargs[k] = v
        else:
            remaining_kwargs[k] = v

    if any(v for k, v in remaining_kwargs.items() if isinstance(v, bool)):
        seq.extend(get_prop(**remaining_kwargs))
        
    return seq


    # monkey patch speak was removed as it caused double speech and deduplication bugs

def monkeyPatch() -> None:
    global original_getObjectPropertiesSpeech
    # Only re-capture the original if it hasn't been set yet.
    # __init__.py installs new_getObjectPropertiesSpeech unconditionally at startup
    # and stores the NVDA original. If we overwrite original_getObjectPropertiesSpeech
    # here (when speech.speech.getObjectPropertiesSpeech is already our function),
    # monkeyUnpatch would restore to our own function instead of the real original.
    if speech.speech.getObjectPropertiesSpeech is not new_getObjectPropertiesSpeech:
        original_getObjectPropertiesSpeech = speech.speech.getObjectPropertiesSpeech
        speech.speech.getObjectPropertiesSpeech = new_getObjectPropertiesSpeech


    global original_getTextInfoSpeech, original_sayAll_getTextInfoSpeech
    if speech.speech.getTextInfoSpeech is not new_getTextInfoSpeech:
        original_getTextInfoSpeech = speech.speech.getTextInfoSpeech
        speech.speech.getTextInfoSpeech = new_getTextInfoSpeech
        try:
            sayAllCurrent = speech.sayAll.SayAllHandler._getTextInfoSpeech
        except AttributeError:
            sayAllCurrent = None
        if sayAllCurrent is not None and sayAllCurrent is not new_getTextInfoSpeech:
            original_sayAll_getTextInfoSpeech = sayAllCurrent
        speech.sayAll.SayAllHandler._getTextInfoSpeech = new_getTextInfoSpeech
    
    global original_getPropertiesSpeech, original_getControlFieldSpeech
    if hasattr(speech.speech, 'getPropertiesSpeech') and speech.speech.getPropertiesSpeech is not new_getPropertiesSpeech:
        original_getPropertiesSpeech = speech.speech.getPropertiesSpeech
        speech.speech.getPropertiesSpeech = new_getPropertiesSpeech
        speech.getPropertiesSpeech = speech.speech.getPropertiesSpeech
    if hasattr(speech.speech, 'getControlFieldSpeech') and speech.speech.getControlFieldSpeech is not new_getControlFieldSpeech:
        original_getControlFieldSpeech = speech.speech.getControlFieldSpeech
        speech.speech.getControlFieldSpeech = new_getControlFieldSpeech
        speech.getControlFieldSpeech = speech.speech.getControlFieldSpeech
    
    global original_processAndLabelStates
    if controlTypes.processAndLabelStates is not new_processAndLabelStates:
        original_processAndLabelStates = controlTypes.processAndLabelStates
        controlTypes.processAndLabelStates = new_processAndLabelStates

    global original_getTextInfoSpeech_considerSpelling    
    if hasattr(speech.speech, "_getTextInfoSpeech_considerSpelling") and speech.speech._getTextInfoSpeech_considerSpelling is not new_getTextInfoSpeech_considerSpelling:
        original_getTextInfoSpeech_considerSpelling = speech.speech._getTextInfoSpeech_considerSpelling
        speech.speech._getTextInfoSpeech_considerSpelling = new_getTextInfoSpeech_considerSpelling

    # Track speech time for audio ducking
    for _functionName, _original in (
        ("getObjectPropertiesSpeech", original_getObjectPropertiesSpeech),
        ("getTextInfoSpeech", original_getTextInfoSpeech),
        ("getPropertiesSpeech", original_getPropertiesSpeech),
        ("getControlFieldSpeech", original_getControlFieldSpeech),
        ("processAndLabelStates", original_processAndLabelStates),
    ):
        note_foreign_origin(_functionName, _original)
    _installed.update(
        {
            "getTextInfoSpeech": (
                speech.speech, "getTextInfoSpeech", new_getTextInfoSpeech, original_getTextInfoSpeech
            ),
            "getPropertiesSpeech": (
                speech.speech, "getPropertiesSpeech", new_getPropertiesSpeech, original_getPropertiesSpeech
            ),
            "getControlFieldSpeech": (
                speech.speech, "getControlFieldSpeech", new_getControlFieldSpeech, original_getControlFieldSpeech
            ),
        }
    )

    global _speech_time_handler, _original_speak
    if _speech_time_handler is None:
        # Registered once.  A reload re-executes this module, and a second
        # handler on the same extension point is a handler the single unregister
        # in monkeyUnpatch can never take back out.
        try:
            _speech_time_handler = speech.manager.pre_synthSpeak.register(_track_speech_time)
        except Exception:
            try:
                if _original_speak is None and speech.speech.speak is not _tracking_speak:
                    _original_speak = speech.speech.speak
                    speech.speech.speak = _tracking_speak
            except Exception:
                log.warning("Audio ducking: could not hook speech")

def _restore_if_ours(owner: Any, name: str, original: Any, patched: Any) -> None:
    """Put ``original`` back on ``owner.name``, but only when it is ours.

    A patch another add-on installed after ours belongs to that add-on: writing
    our captured original over it would switch its feature off silently until
    NVDA restarts.  Same rule as phoneticPunctuation._restore_target.
    """
    if original is None:
        return
    try:
        current = getattr(owner, name, None)
        if not _same_function(current, patched) and not _is_ours(current):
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


def monkeyUnpatch() -> None:
    _installed.clear()
    _restore_if_ours(speech.speech, "getObjectPropertiesSpeech", original_getObjectPropertiesSpeech, new_getObjectPropertiesSpeech)

    if original_getTextInfoSpeech is not None:
        _restore_if_ours(speech.speech, "getTextInfoSpeech", original_getTextInfoSpeech, new_getTextInfoSpeech)
        global original_sayAll_getTextInfoSpeech
        try:
            sayAllHandler = speech.sayAll.SayAllHandler
        except AttributeError:
            sayAllHandler = None
        if sayAllHandler is not None and getattr(sayAllHandler, "_getTextInfoSpeech", None) is new_getTextInfoSpeech:
            sayAllHandler._getTextInfoSpeech = (
                original_sayAll_getTextInfoSpeech
                if original_sayAll_getTextInfoSpeech is not None
                else original_getTextInfoSpeech
            )
        original_sayAll_getTextInfoSpeech = None
    _restore_if_ours(speech.speech, "getPropertiesSpeech", original_getPropertiesSpeech, new_getPropertiesSpeech)
    _restore_if_ours(speech, "getPropertiesSpeech", original_getPropertiesSpeech, new_getPropertiesSpeech)
    _restore_if_ours(speech.speech, "getControlFieldSpeech", original_getControlFieldSpeech, new_getControlFieldSpeech)
    _restore_if_ours(speech, "getControlFieldSpeech", original_getControlFieldSpeech, new_getControlFieldSpeech)
    _restore_if_ours(controlTypes, "processAndLabelStates", original_processAndLabelStates, new_processAndLabelStates)
    _restore_if_ours(speech.speech, "_getTextInfoSpeech_considerSpelling", original_getTextInfoSpeech_considerSpelling, new_getTextInfoSpeech_considerSpelling)

    # Restore speech time tracking for audio ducking
    global _speech_time_handler, _original_speak
    if _speech_time_handler is not None:
        try:
            _speech_time_handler.unregister()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in frenzy.monkeyUnpatch")
        _speech_time_handler = None
    if _original_speak is not None:
        # Only when the value in place is still ours: another add-on that wrapped
        # ``speak`` after this one keeps its wrapper, and the fact is logged.
        try:
            _restore_if_ours(speech.speech, "speak", _original_speak, _tracking_speak)
        except Exception:
            log.warning("AudioThemes: could not restore speak after audio ducking", exc_info=True)
        _original_speak = None

roleRules: dict[Any, Any] = {}
stateRules: dict[Any, Any] = {}
negativeStateRules: dict[Any, Any] = {}
formatRules: dict[Any, Any] = {}
numericFormatRules: dict[Any, Any] = {}
otherRules: dict[Any, Any] = {}


# Audio ducking speech tracking
last_speech_time = 0.0
_speech_time_handler: Any = None
_original_speak: Any = None
_ducking_categories_json = ""
_ducking_categories_dict: dict[Any, Any] = {}
_ducking_categories_lock = threading.Lock()

_DEFAULT_DUCKING_CATEGORIES = {
    "theme_sounds": True,
    "typing_sounds": True,
    "earcons": True,
    "browsernav": True,
    "sentencenav": True,
    "textnav": True,
    "ui_beeps": True,
}

def _track_speech_time() -> None:
    global last_speech_time
    last_speech_time = time.time()

def _tracking_speak(sequence: Any) -> Any:
    global last_speech_time
    last_speech_time = time.time()
    if _original_speak:
        _original_speak(sequence)

def get_ducking_factor(category: Any="theme_sounds", cached_config: Any=None) -> Any:
    global _ducking_categories_json, _ducking_categories_dict
    try:
        if cached_config is None:
            cached_config = _frenzy_cached_config
        if not cached_config.get("audio_ducking_enabled", False):
            return 1.0
        dc_raw = cached_config.get("ducking_categories", '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}')
        with _ducking_categories_lock:
            if dc_raw != _ducking_categories_json:
                _ducking_categories_json = dc_raw
                try:
                    _ducking_categories_dict = json.loads(dc_raw) if dc_raw else {}
                except Exception:
                    _ducking_categories_dict = {}
            if not _ducking_categories_dict.get(category, True):
                return 1.0
        if time.time() - last_speech_time < 1.0:
            return cached_config.get("audio_ducking_volume", 30) / 100.0
    except Exception:
        log.debug("AudioThemes: swallowed Exception in frenzy.get_ducking_factor")
    return 1.0

def apply_ducking_to_pcm(pcm_bytes: Any, df: Any, sample_width: Any=2) -> Any:
    if df >= 1.0:
        return pcm_bytes
    if _HAS_AUDIOOP and sample_width != 1:
        return audioop.mul(pcm_bytes, sample_width, df)
    if sample_width == 2:
        arr = _array('h', (int(x * df) for x in _array('h', pcm_bytes)))
        return arr.tobytes()
    elif sample_width == 1:
        arr = _array('b')
        arr.frombytes(pcm_bytes)
        for i in range(len(arr)):
            val = int((arr[i] - 128) * df)
            arr[i] = max(0, min(255, val + 128))
        return arr.tobytes()
    elif sample_width == 3:
        count = len(pcm_bytes) // 3
        result = bytearray(len(pcm_bytes))
        for i in range(count):
            offset = i * 3
            sample = pcm_bytes[offset] | (pcm_bytes[offset + 1] << 8) | (pcm_bytes[offset + 2] << 16)
            if sample & 0x800000:
                sample |= ~0xFFFFFF
            sample = int(sample * df)
            sample = max(-8388608, min(8388607, sample))
            result[offset] = sample & 0xFF
            result[offset + 1] = (sample >> 8) & 0xFF
            result[offset + 2] = (sample >> 16) & 0xFF
        return bytes(result)
    elif sample_width == 4:
        arr = _array('i')
        arr.frombytes(pcm_bytes)
        for i in range(len(arr)):
            arr[i] = int(arr[i] * df)
        return arr.tobytes()
    return pcm_bytes

def updateRules() -> None:
    global roleRules, stateRules, negativeStateRules, formatRules, numericFormatRules, otherRules
    # Imported lazily (function scope): a module-level import would create an
    # import cycle phoneticPunctuation <-> frenzy.
    from . import phoneticPunctuation as pp
    
    def buildList(frenzyType: Any) -> Any:
        d = collections.defaultdict(list)
        rulesByFrenzy = getattr(pp, 'rulesByFrenzy', None) or {}
        for rule in rulesByFrenzy.get(frenzyType, []):
            if rule.enabled:
                d[rule.getFrenzyValue()].append(rule)
        return dict(d)

    new_roleRules = buildList(FrenzyType.ROLE)
    new_stateRules = buildList(FrenzyType.STATE)
    new_negativeStateRules = buildList(FrenzyType.NEGATIVE_STATE)
    new_formatRules = buildList(FrenzyType.FORMAT)
    new_numericFormatRules = buildList(FrenzyType.NUMERIC_FORMAT)
    new_otherRules = buildList(FrenzyType.OTHER_RULE)
    roleRules = new_roleRules
    stateRules = new_stateRules
    negativeStateRules = new_negativeStateRules
    formatRules = new_formatRules
    numericFormatRules = new_numericFormatRules
    otherRules = new_otherRules
    utils.refresh_needs_window_title()

class _LRUCache:
    """Lock-free reads, locked writes. Under CPython GIL, dict reads are atomic."""
    def __init__(self, capacity: int) -> None:
        self._data: dict[Any, Any] = {}
        self._order: list[Any] = []
        self.capacity = capacity
        self._write_lock = threading.Lock()

    def get(self, key: Any) -> Any:
        if key in self._data:
            return True, self._data[key]
        return False, None

    def put(self, key: Any, value: Any) -> None:
        with self._write_lock:
            if key in self._data:
                self._order.remove(key)
            self._data[key] = value
            self._order.append(key)
            if len(self._order) > self.capacity:
                old = self._order.pop(0)
                self._data.pop(old, None)

_active_rule_cache = _LRUCache(256)

def getActiveRuleContext(ruleList: Any, appName: Any, windowTitle: Any, url: Any) -> Any:
    if not ruleList:
        return None
        
    cache_key = (id(ruleList), appName, windowTitle, url)
    found, cached_val = _active_rule_cache.get(cache_key)
    if found:
        return cached_val

    matched_rule = None
    for rule in ruleList:
        if len(rule.applicationFilterRegex) > 0 and not rule._applicationFilterRegex.search(appName):
            continue
        if len(rule.windowTitleRegex) > 0 and not rule._windowTitleRegex.search(windowTitle):
            continue
        if len(rule.urlRegex) > 0:
            if url is None:
                # `utils` here is audiothemes.utils (module-level `from . import utils`),
                # NOT NVDA's top-level `utils` package. Avoid a bare `import utils`.
                url = utils.getCurrentURLSafe()
                # Update cache key since URL was just resolved
                cache_key = (id(ruleList), appName, windowTitle, url)
                # Check cache again with the resolved URL
                found, cached_val = _active_rule_cache.get(cache_key)
                if found:
                    return cached_val
            if url is None or not rule._urlRegex.search(url):
                continue
        matched_rule = rule
        break
        
    _active_rule_cache.put(cache_key, matched_rule)
    return matched_rule

def getRuleStateValue(rule: Any, is_negative: Any=False) -> Any:
    verbose = utils.getConfig("stateVerbose")
    speechBehavior = getattr(rule, 'speechBehavior', 0)
    customText = getattr(rule, 'customSpeechText', "")
    
    if speechBehavior == 1:
        try:
            if is_negative:
                orig_text = controlTypes.State(rule.getFrenzyValue()).negativeDisplayString
            else:
                orig_text = controlTypes.State(rule.getFrenzyValue()).displayString
        except Exception:
            try:
                if is_negative:
                    orig_text = controlTypes.negativeStateLabels[rule.getFrenzyValue()]
                else:
                    orig_text = controlTypes.stateLabels[rule.getFrenzyValue()]
            except Exception:
                orig_text = ""
        return [rule.speechCommand, orig_text] if rule.speechCommand else orig_text
    elif speechBehavior == 2 and customText:
        return [rule.speechCommand, customText] if rule.speechCommand else customText
    elif not verbose and rule.suppressStateClutter:
        return ""
    elif rule.ruleType == audioRuleNoop:
        return None
    else:
        return rule.speechCommand

class FakeTextInfo:
    def __init__(self, info: Any, formatConfig: Any, preventSpellingCharacters: Any, addFakeEmptyText: Any) -> None:
        self.info = info
        self.formatConfig = formatConfig
        self.preventSpellingCharacters = preventSpellingCharacters
        fields = info.getTextWithFields(formatConfig)
        if addFakeEmptyText:
            specialFormatIndices = [
                i 
                for i,field in enumerate(fields)
                if
                    isinstance(field,textInfos.FieldCommand)
                    and field.command == "controlStart"
                    and field.field.get('role', None) in [
                        controlTypes.Role.HEADING,
                        controlTypes.Role.MARKED_CONTENT,
                    ]
            ]
            if len(specialFormatIndices) > 0:
                index = specialFormatIndices[0]
                strings = [
                    field
                    for i,field in enumerate(fields)
                    if
                        isinstance(field,str)
                ]
                if len(strings) > 0:
                    firstString = strings[0]
                    if hasattr(speech.speech, "RE_INDENTATION_CONVERT"):
                        if m:=speech.speech.RE_INDENTATION_CONVERT.search(firstString):
                            fields.insert(index, m.group() + "\n")
        self.fields = fields
    
    def setSkipSet(self, skipSet: Any) -> None:
        self.skipSet = skipSet
        
    def setStartAndEnd(self, start: Any, end: Any) -> None:
        self.start, self.end = start, end

    def getTextWithFields(self, formatConfig: Any= None) -> Any:
        # We tweak indentation reporting, so it's ok that indentation reporting field value is different.
        # However for sanity check we would like to ensure that all the other fields are identical.
        try:
            self.formatConfig["reportLineIndentation"] = formatConfig["reportLineIndentation"]
        except KeyError:
            log.debug("AudioThemes: swallowed KeyError in frenzy.getTextWithFields")
        # Also in MSWord in Legacy non-UIA mode somehow 'autoLanguageSwitching' gets changed, so tweaking it as well
        try:
            self.formatConfig ["autoLanguageSwitching"] = formatConfig["autoLanguageSwitching"]
        except KeyError:
            log.debug("AudioThemes: swallowed KeyError in frenzy.getTextWithFields")
        if formatConfig != self.formatConfig:
            #raise ValueError
            pass
        skipSet = self.skipSet
        start = self.start
        end = self.end
        result = []
        fields = self.fields
        controlStackDepth = 0
        for i, field in enumerate(fields[:end]):
            if i in skipSet:
                continue
            if isinstance(field,textInfos.FieldCommand):
                if field.command == "controlStart":
                    controlStackDepth += 1
                elif field.command == "controlEnd":
                    controlStackDepth -= 1
            if i < start:
                if isinstance(field,textInfos.FieldCommand):
                    if field.command == "controlStart":
                        result.append(field)
                    elif field.command == "controlEnd":
                        if result:
                            del result[-1]
            else:
                # If we are just closing the previous controlStart without any content - drop that controlStart instead
                if (
                    len(result) > 0
                    and isinstance(result[-1], textInfos.FieldCommand)
                    and isinstance(field,textInfos.FieldCommand)
                    and result[-1].command == "controlStart"
                    and field.command == "controlEnd"
                ):
                    del result[-1]
                else:
                    # In order to avoid single spaces being spoken in a longer line when speaking by word, line or paragraph, augment them with another character to avoid spelling symbol names.
                    if self.preventSpellingCharacters and isinstance(field, str):
                        fieldToAppend = field + '\n'
                    else:
                        fieldToAppend = field
                    result.append(fieldToAppend)
        for _i in range(controlStackDepth):
            # If we are just closing the previous controlStart without any content - drop that controlStart instead
            if (
                len(result) > 0
                and isinstance(result[-1], textInfos.FieldCommand)
                and isinstance(field,textInfos.FieldCommand)
                and result[-1].command == "controlStart"
            ):
                del result[-1]
            else:
                result.append(textInfos.FieldCommand("controlEnd", field=None))
        return result
    
    def getControlFieldSpeech(
            self,
            attrs: Any,
            ancestorAttrs: Any,
            fieldType: Any,
            formatConfig: Any = None,
            extraDetail: Any = False,
            reason: Any= None
    ) -> Any:
        return self.info.getControlFieldSpeech(
            attrs,
            ancestorAttrs,
            fieldType,
            formatConfig,
            extraDetail,
            reason,
        )

    def getFormatFieldSpeech(
            self,
            attrs: Any,
            attrsCache: Any= None,
            formatConfig: Any= None,
            reason: Any = None,
            unit: Any = None,
            extraDetail: Any = False,
            initialFormat: Any = False,
    ) -> Any:
        return self.info.getFormatFieldSpeech(
            attrs,
            attrsCache,
            formatConfig,
            reason ,
            unit ,
            extraDetail ,
            initialFormat ,
        )
    @property
    def obj(self) -> Any:
        return self.info.obj
    
    def getMathMl(self, field: Any) -> Any:
        return self.info.getMathMl(field)

def findControlEnd(fields: Any, start: Any) -> Any:
    i = start
    stack = []
    while i < len(fields):
        field = fields[i]
        if isinstance(field,textInfos.FieldCommand):
            if field.command == "controlStart":
                stack.append(field)
            elif field.command == "controlEnd":
                if stack:
                    del stack[-1]
        if len(stack) == 0:
            return i
        i += 1
    raise RuntimeError()


def findAllControlFields(fields: Any, role: Any=controlTypes.Role.HEADING) -> Any:
    for i, field in enumerate(fields):
        if isinstance(field,textInfos.FieldCommand):
            if field.command == "controlStart":
                try:
                    if field.field.get('role', None) == role:
                        yield i
                except KeyError:
                    log.debug("AudioThemes: swallowed KeyError in frenzy.findAllControlFields")

def findAllFormatFieldBrackets(fields: Any) -> Any:
    currentStartIndex = None
    for i, field in enumerate(fields):
        if isinstance(field,textInfos.FieldCommand):
            if currentStartIndex is not None:
                yield (currentStartIndex, i)
                currentStartIndex = None
            if field.command == "formatChange":
                currentStartIndex = i
    if currentStartIndex is not None:
        yield (currentStartIndex, len(fields))

def isBlankSequence(sequence: Any) -> Any:
    for grouping  in sequence:
        for s in grouping:
            if isinstance(s, str)  and not speech.speech.isBlank(s):
                return False
    return True

def computeStackAtIndex(fields: Any, index: Any) -> Any:
    stack = []
    for field in fields[:index]:
        if isinstance(field,textInfos.FieldCommand):
            if field.command == "controlStart":
                stack.append(field)
            elif field.command == "controlEnd":
                del stack[-1]
    return stack

def computeCacheableStateAtEnd(fields: Any) -> Any:
    stringFieldIndices = [i for i, field in enumerate(fields) if isinstance(field, str)]
    if len(stringFieldIndices) == 0:
        return {}
    lastIndex = stringFieldIndices[-1]
    stack = computeStackAtIndex(fields, lastIndex)
    result = {}
    for field in stack:
        if field.field.get('role', None) == controlTypes.Role.HEADING:
            headingLevel = field.field.get('level', None)
            if headingLevel is not None:
                result['headingLevel'] = int(headingLevel)
        if field.field.get('role', None) == controlTypes.Role.MARKED_CONTENT:
            result['highlighted'] = True
    return result

original_getTextInfoSpeech: Any = None
# Say All keeps its own reference to the function it speaks through.  Another
# add-on (an extension plugin, a say-all enhancer) may already have replaced it,
# so what was there is kept and put back instead of being overwritten for good.
original_sayAll_getTextInfoSpeech: Any = None
def new_getTextInfoSpeech(
        info: Any,
        useCache: Any = True,
        formatConfig: Any= None,
        unit: Any = None,
        reason: Any = OutputReason.QUERY,
        _prefixSpeechCommand: Any= None,
        onlyInitialFields: Any = False,
        suppressBlanks: Any = False
) -> Any:
    try:
        yield from _new_getTextInfoSpeech_inner(
            info, useCache, formatConfig, unit, reason, _prefixSpeechCommand, onlyInitialFields, suppressBlanks
        )
    except Exception:
        if original_getTextInfoSpeech is not None:
            yield from original_getTextInfoSpeech(
                info, useCache, formatConfig, unit, reason, _prefixSpeechCommand, onlyInitialFields, suppressBlanks
            )

def _new_getTextInfoSpeech_inner(
        info: Any,
        useCache: Any = True,
        formatConfig: Any= None,
        unit: Any = None,
        reason: Any = OutputReason.QUERY,
        _prefixSpeechCommand: Any= None,
        onlyInitialFields: Any = False,
        suppressBlanks: Any = False
) -> Any:
    if not isPhoneticPunctuationEnabled():
        if original_getTextInfoSpeech is not None:
            yield from original_getTextInfoSpeech(
                info,
                useCache,
                formatConfig,
                unit,
                reason,
                _prefixSpeechCommand,
                onlyInitialFields,
                suppressBlanks,
            )
        return
    # Computing formatConfig - identical to logic in the original function
    extraDetail = unit in (textInfos.UNIT_CHARACTER, textInfos.UNIT_WORD)
    if not formatConfig:
        formatConfig = _cached_doc_formatting
    formatConfig = formatConfig.copy()
    if extraDetail:
        formatConfig["extraDetail"] = True
    # For performance reasons, when navigating by paragraph or table cell, spelling errors will not be announced.
    if unit in (textInfos.UNIT_PARAGRAPH, textInfos.UNIT_CELL) and reason == OutputReason.CARET:
        formatConfig["reportSpellingErrors"] = False
    appName, windowTitle, url = utils.getCurrentContext()
    
    headingRule = getActiveRuleContext(formatRules.get(TextFormat.HEADING, []), appName, windowTitle, url)
    headingLevelRules = {
        level: getActiveRuleContext(formatRules.get(getattr(TextFormat, f'HEADING{level}'), []), appName, windowTitle, url)
        for level in range(1, 7)
    }
    headingLevelRule = getActiveRuleContext(numericFormatRules.get(NumericTextFormat.HEADING_LEVEL, []), appName, windowTitle, url)
    fontSizeRule = getActiveRuleContext(numericFormatRules.get(NumericTextFormat.FONT_SIZE, []), appName, windowTitle, url)
    highlightedRule = getActiveRuleContext(formatRules.get(TextFormat.HIGHLIGHTED, []), appName, windowTitle, url)
    processHeadings = True
    
    # Dynamically override formatConfig for roles/states that have active speech rules
    for r, key in ROLE_TO_FORMAT_KEY.items():
        if getActiveRuleContext(roleRules.get(r, []), appName, windowTitle, url) is not None:
            formatConfig[key] = True

    # Check for states that require specific document formatting settings
    if getActiveRuleContext(stateRules.get(controlTypes.State.CLICKABLE, []), appName, windowTitle, url) is not None:
        formatConfig["reportClickable"] = True
    if getActiveRuleContext(stateRules.get(controlTypes.State.VISITED, []), appName, windowTitle, url) is not None:
        formatConfig["reportLinks"] = True
        
    firstHeadingLevelCommand = None
    try:
        preventSpellingCharacters = (
            unit not in  [textInfos.UNIT_CHARACTER, textInfos.UNIT_WORD]
            or len(info.text) != 1
        )
    except Exception:
        preventSpellingCharacters = False
    
    fakeTextInfo  = FakeTextInfo(info, formatConfig, preventSpellingCharacters=preventSpellingCharacters, addFakeEmptyText=False)
    fields = fakeTextInfo.fields

    #skip set contains indices where heading controls start and end.
    # We will filter them out before returning from this function as we don't want built-in NVDA logic to double-process headings.
    # They also serve as boundaries for other font attribute processing as typically text formatting changes when we enter/exit a heading.
    skipSet = set()
    newCommands = collections.defaultdict(lambda: [])
    try:
        cache = info.obj.ppCache
    except AttributeError:
        cache = {}
    newCache = {}
    try:
        newCache['fontSize'] = cache['fontSize']
    except KeyError:
        log.debug("AudioThemes: swallowed KeyError in frenzy._new_getTextInfoSpeech_inner")
    if processHeadings:
        headingStarts = list(findAllControlFields(fields))
        headingEnds = []
        for headingSstart in headingStarts:
            try:
                headingEnds.append(findControlEnd(fields, headingSstart))
            except RuntimeError:
                headingEnds.append(len(fields) - 1)
        nHeadings = len(headingStarts)
        # Filter out nested headings.
        # Nested headings happen on very few web pages and typically are not meaningful.
        # In theory we can handle nested headings properly, but this greatly overcomplicates the code with only marginal return.
        lastHeadingEnd = -1
        nestedHeadingIndices = set()
        for i in range(nHeadings):
            if headingStarts[i] < lastHeadingEnd:
                nestedHeadingIndices.add(i)
            lastHeadingEnd = headingEnds[i]

        for i, (start, end) in enumerate(zip(headingStarts, headingEnds, strict=False)):
            if i in nestedHeadingIndices:
                continue
            level = fields[start].field.get('level', None)
            try:
                level = int(level)
            except (ValueError, TypeError):
                continue
                
            hlr = headingLevelRules.get(level, None)
            if hlr is None:
                hlr = headingRule
                
            # If no rule applies (neither earcon nor numeric prosody), let NVDA handle it natively
            if hlr is None and headingLevelRule is None:
                continue
                
            skipSet.add(start)
            skipSet.add(end)

            if headingLevelRule is not None:
                try:
                    preCommand, postCommand = headingLevelRule.getNumericSpeechCommand(level)
                except Exception:
                    continue
                if isinstance(preCommand, speech.commands.BaseProsodyCommand):
                    pass
                elif isinstance(preCommand, (str, PpSynchronousCommand)):
                    if i == 0 and unit in [textInfos.UNIT_CHARACTER, textInfos.UNIT_WORD]:
                        # Compare with cached heading level - we don't want to repeat heading level on every char or word move
                        if cache.get('headingLevel', None) == level:
                            continue
                    elif reason == OutputReason.QUICKNAV:
                        # During quickNav speak Heading level at the end.
                        preCommand, postCommand = postCommand, preCommand
                elif preCommand is None:
                    pass  # no command configured
                else:
                    log.error(f"new_getTextInfoSpeech: unexpected preCommand type {type(preCommand)} for headingLevelRule")
                if preCommand is not None:
                    if firstHeadingLevelCommand is None:
                        firstHeadingLevelCommand = preCommand
                    newCommands[start].append(preCommand)
                if postCommand is not None:
                    newCommands[end].insert(0, postCommand)
                    
            if hlr is None:
                # If there's a numeric rule but no text rule, we still need to restore the native NVDA text
                # because we added this heading to skipSet
                try:
                    orig_text = original_getPropertiesSpeech(reason=reason, **fields[start].field)
                    if orig_text:
                        newCommands[start].extend(orig_text)
                except Exception as e:
                    log.error(f"Error getting original properties: {e}", exc_info=True)
            else:
                preCommand, postCommand = hlr.speechCommand, hlr.postSpeechCommand
                if isinstance(preCommand, speech.commands.BaseProsodyCommand):
                    pass
                elif isinstance(preCommand, (str, PpSynchronousCommand)):
                    if i == 0 and unit in [textInfos.UNIT_CHARACTER, textInfos.UNIT_WORD]:
                        # Compare with cached heading level - we don't want to repeat heading level on every char or word move
                        if cache.get('headingLevel', None) == level:
                            continue
                    elif reason == OutputReason.QUICKNAV and isinstance(preCommand, str):
                        # During quickNav speak Heading level at the end.
                        preCommand, postCommand = postCommand, preCommand
                elif preCommand is None:
                    pass  # no command configured for this heading level
                else:
                    log.error(f"new_getTextInfoSpeech: unexpected preCommand type {type(preCommand)} for hlr rule")
                    
                speechBehavior = getattr(hlr, 'speechBehavior', 0)
                customText = getattr(hlr, 'customSpeechText', "")
                
                if preCommand is not None:
                    if firstHeadingLevelCommand is None:
                        firstHeadingLevelCommand = preCommand
                    newCommands[start].append(preCommand)
                    
                if speechBehavior == 2 and customText:
                    newCommands[start].append(customText)
                elif speechBehavior == 1:
                    try:
                        orig_text = original_getPropertiesSpeech(reason=reason, **fields[start].field)
                        if orig_text:
                            newCommands[start].extend(orig_text)
                    except Exception as e:
                        log.error(f"Error getting original properties: {e}", exc_info=True)
                        
                if postCommand is not None:
                    newCommands[end].insert(0, postCommand)
                    
    if highlightedRule is not None:
        highlightedStarts = list(findAllControlFields(fields, role=controlTypes.Role.MARKED_CONTENT))
        highlightedEnds = []
        for highlightedSstart in highlightedStarts:
            try:
                highlightedEnds.append(findControlEnd(fields, highlightedSstart))
            except RuntimeError:
                highlightedEnds.append(len(fields) - 1)
        nHighlighteds = len(highlightedStarts)
        # Filter out nested highlighteds.
        # This has never been observed in real life.
        lastHighlightedEnd = -1
        nestedHighlightedIndices = set()
        for i in range(nHighlighteds):
            if highlightedStarts[i] < lastHighlightedEnd:
                nestedHighlightedIndices.add(i)
            lastHighlightedEnd = highlightedEnds[i]
        skipSet.update(highlightedStarts)
        skipSet.update(highlightedEnds)
        for i, (start, end) in enumerate(zip(highlightedStarts, highlightedEnds, strict=False)):
            if i in nestedHighlightedIndices:
                continue
            if highlightedRule is not None:
                preCommand, postCommand = highlightedRule.speechCommand, highlightedRule.postSpeechCommand
                if isinstance(preCommand, str):
                    if i == 0 and unit in [textInfos.UNIT_CHARACTER, textInfos.UNIT_WORD]:
                        # Compare with cached heading level - we don't want to repeat heading level on every char or word move
                        if cache.get('highlighted', None) is True:
                            continue
                    elif reason == OutputReason.QUICKNAV:
                        # During quickNav speak highlighted at the end.
                        preCommand, postCommand = postCommand, preCommand
                if preCommand is not None:
                    newCommands[start].append(preCommand)
                if postCommand is not None:
                    newCommands[end].insert(0, postCommand)

    if fontSizeRule is not None:
        samplePreCommand, samplePostCommand = fontSizeRule.getNumericSpeechCommand(10)
        # If configured to report heading levels and font size via same prosody  command, then skip headings to avoid interference
        skipHeadingsForFontSize = headingLevelRule is not None and isinstance(samplePreCommand, speech.commands.BaseProsodyCommand) and type(samplePreCommand) is type(firstHeadingLevelCommand)
        for begin, end in findAllFormatFieldBrackets(fields):
            if skipHeadingsForFontSize and any(headingStart < begin < headingEnd for headingStart, headingEnd in zip(headingStarts, headingEnds, strict=False)):
                continue
            try:
                fontSizeStr = fields[begin].field['font-size']
                fontSizeStr =re.sub(" ?pt$", "", fontSizeStr)
                fontSize = float(fontSizeStr)
            except (KeyError, ValueError):
                try:
                    del newCache['fontSize']
                except KeyError:
                    log.debug("AudioThemes: swallowed KeyError in frenzy._new_getTextInfoSpeech_inner")
                continue
            prevFontSize = newCache.get('fontSize', None)
            newCache['fontSize'] = fontSize
            try:
                preCommand, postCommand = fontSizeRule.getNumericSpeechCommand(fontSize)
            except Exception:
                continue
            if isinstance(preCommand, speech.commands.BaseProsodyCommand):
                pass
            elif isinstance(preCommand, str):
                if True:
                    # Compare with cached font size
                    if prevFontSize == fontSize:
                        continue
            else:
                continue
            if preCommand is not None:
                newCommands[begin].append(preCommand)
            if postCommand is not None:
                newCommands[end].insert(0, postCommand)
    # italic and bold and stuff
    for textFormatting in [
        TextFormat.BOLD,
        TextFormat.ITALIC,
        TextFormat.UNDERLINE,
        TextFormat.STRIKETHROUGH,
    ]:
        try:
            fList = formatRules[textFormatting]
        except KeyError:
            continue
        fRule = getActiveRuleContext(fList, appName, windowTitle, url)
        if fRule is None:
            continue
        for begin, end in findAllFormatFieldBrackets(fields):
            value = fields[begin].field.get(textFormatting.value, None)
            prevValue = newCache.get(textFormatting.value, None)
            newCache[textFormatting.value] = value
            if value:
                preCommand, postCommand = fRule.speechCommand, fRule.postSpeechCommand
                if isinstance(preCommand, str):
                    if True:
                        # Compare with cached value
                        if prevValue == value:
                            continue
                if preCommand is not None:
                    newCommands[begin].append(preCommand)
                if postCommand is not None:
                    newCommands[end].insert(0, postCommand)
    newCache.update(computeCacheableStateAtEnd(fields))
    info.obj.ppCache = newCache
    
    previousIndex = 0
    fakeTextInfo.setSkipSet(skipSet)
    nFields = len(fields)
    intervalsAndCommands: list[Any] = []
    nIntervals = 0
    emptyIntervals = set()
    newCommandKeys = sorted(newCommands.keys())
    if nFields not in newCommandKeys:
        newCommandKeys.append(nFields)
    for i in newCommandKeys:
        intervalsAndCommands.append((previousIndex, i))
        nIntervals += 1
        # If there are no str fields in this range, skip it, otherwise it'll believe we exited some controls and store that in the cache.
        isEmpty = not any(isinstance(field, str) for field in fields[previousIndex:i])
        if isEmpty:
            emptyIntervals.add(len(intervalsAndCommands) - 1)
        try:
            intervalsAndCommands.append(newCommands[i])
        except KeyError:
            log.debug("AudioThemes: swallowed KeyError in frenzy._new_getTextInfoSpeech_inner")
        previousIndex = i
    emptyIndex = 0
    allEmpty = nIntervals == len(emptyIntervals)
    filteredIntervalsAndCommands: list[Any] = []
    # Filtering out empty intervals. However, if all intervals are empty, we would like to keep the first one.
    for i, interval in enumerate(intervalsAndCommands):
        if isinstance(interval, list):
            # injected commands - always keep them
            filteredIntervalsAndCommands.append(interval)
        elif isinstance(interval, tuple):
            isEmpty = i in emptyIntervals
            if not isEmpty or (allEmpty and emptyIndex ==0):
                filteredIntervalsAndCommands.append(interval)
            emptyIndex += int(isEmpty)
        else:
            log.warning(f"AudioThemes: unexpected item type in intervalsAndCommands: {type(interval)}")
    
    # Here is the meaning of buffer
    # upstream speech commands return lists of speech sequences
    # We can't merge these lists, otherwise this affects some synthesizers,
    # For example when characters  are being spelled, eSpeak would spell delta as 
    # delta echo lima tango alpha
    # That's because we switch to spelling mode in the first sequence and send delta in the second sequence
    # We also can't have too  many separate sequences, because OneCore is pretty sluggish
    # and adds extra delay on each sequence.
    # Trying to find a good balance point by merging what we can merge,
    # but when upstream function returns a list of 2+ sequences,
    # then yielding them separately.
    buffer: list[Any] = []
    # Even though we have already filtered out empty intervals (e.g. intervals containingg no string to speak),
    # Some of the intervals might still be blank, e.g., if an interval only contains a single whitespace character,
    # NVDA would speak it as blank".
    # We would like to avoid that, so we will suppress blanks on all intervals except for the last one if all previous are blank.
    _tupleIndices = [i for i, interval in enumerate(filteredIntervalsAndCommands) if isinstance(interval, tuple)]
    lastIntervalIndex = _tupleIndices[-1] if _tupleIndices else -1
    isBlankSoFar = True
    for i, item in enumerate(filteredIntervalsAndCommands):
        if isinstance(item, list):
            # Injected commands
            buffer.extend(item)
        elif isinstance(item, tuple):
            # Interval
            start, end = item
            fakeTextInfo.setStartAndEnd(start, end)
            effectiveSuppressBlanks=True if i < lastIntervalIndex or not isBlankSoFar else suppressBlanks
            blankRule = getActiveRuleContext(otherRules.get(OtherRule.BLANK, []), appName, windowTitle, url)
            if blankRule is not None:
                if isinstance(useCache, speech.speech.SpeakTextInfoState):
                    useCacheBackup = useCache.copy()
                elif useCache:
                    speakTextInfoStateBackup = speech.speech.SpeakTextInfoState(info.obj)
                suppressedSequences = list(original_getTextInfoSpeech(
                    fakeTextInfo,
                    useCache,
                    formatConfig,
                    unit,
                    reason,
                    _prefixSpeechCommand,
                    onlyInitialFields,
                    suppressBlanks=True,
                ))
                if isinstance(useCache, speech.speech.SpeakTextInfoState):
                    useCache = useCacheBackup
                elif useCache:
                    speakTextInfoStateBackup.updateObj()
                sequences = list(original_getTextInfoSpeech(
                    fakeTextInfo,
                    useCache,
                    formatConfig,
                    unit,
                    reason,
                    _prefixSpeechCommand,
                    onlyInitialFields,
                    suppressBlanks=False,
                ))
                sequenceStrings = [s for ss in sequences for s in ss if isinstance(s, str)]
                suppressedSequenceStrings = [s for ss in suppressedSequences for s in ss if isinstance(s, str)]
                match = len(sequenceStrings) == 1 + len(suppressedSequenceStrings) and sequenceStrings[:-1] == suppressedSequenceStrings
                
                if match:
                    blankString = sequenceStrings[-1]
                    blankCommand = blankRule.speechCommand
                    speechBehavior = getattr(blankRule, 'speechBehavior', 0)
                    customText = getattr(blankRule, 'customSpeechText', "")
                    
                    replacement = []
                    if blankCommand:
                        replacement.append(blankCommand)
                    if speechBehavior == 1:
                        replacement.append(blankString)
                    elif speechBehavior == 2 and customText:
                        replacement.append(customText)
                        
                    for idx, subsequence in enumerate(sequences):
                        new_subseq = []
                        for command in subsequence:
                            if command == blankString:
                                new_subseq.extend(replacement)
                            else:
                                new_subseq.append(command)
                        sequences[idx] = new_subseq
            else:
                sequences = list(original_getTextInfoSpeech(
                    fakeTextInfo,
                    useCache,
                    formatConfig,
                    unit,
                    reason,
                    _prefixSpeechCommand,
                    onlyInitialFields,
                    suppressBlanks=effectiveSuppressBlanks,
                ))
            isBlank = isBlankSequence(sequences)
            if not isBlank:
                isBlankSoFar = False
            for index, subsequence in enumerate(sequences):
                if index > 0:
                    yield buffer
                    buffer = []
                buffer.extend(subsequence)
            # Whatever is the original value of indentation reporting,
            # we should only report it for the first interval and turn off for all the rest.
            formatConfig["reportLineIndentation"] = ReportLineIndentation.OFF
    if len(buffer) > 0:
        yield buffer

# some random funny Unicode characters
PROPERTY_SPEECH_SIGNATURE = "🪛🪕🚛"
PROPERTY_SPEECH_SIGNATURE2 = "🪼‣⁋"
original_getPropertiesSpeech: Any = None
ignore_get_properties_hook = 0
def new_getPropertiesSpeech(
    reason: OutputReason = OutputReason.QUERY,
    **propertyValues: Any,
) -> Any:
    try:
        # Track Say All driven speech (see utils.say_all_running): a crashed
        # Say All must not mute theme sounds forever.
        try:
            utils.note_say_all_speech(reason)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in frenzy.new_getPropertiesSpeech")
        return _new_getPropertiesSpeech_inner(reason, **propertyValues)
    except Exception:
        try:
            if original_getPropertiesSpeech is not None:
                return original_getPropertiesSpeech(reason, **propertyValues)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in frenzy.new_getPropertiesSpeech")
        return []

def _new_getPropertiesSpeech_inner(
    reason: OutputReason = OutputReason.QUERY,
    **propertyValues: Any,
) -> Any:
    if not isPhoneticPunctuationEnabled() or ignore_get_properties_hook > 0:
        if original_getPropertiesSpeech is not None:
            return original_getPropertiesSpeech(reason, **propertyValues)
        return

    fc = _frenzy_cached_config
    speak_roles = fc.get("speak_roles", True)
    global_fmt = fc.get("announceFormat", "0")
    roleFormatsDict = _cached_role_formats_dict
        
    role = propertyValues.get('role', None)
    
    earcon_signature = None
    customText = None
    speechBehavior = 0
    
    pre_numeric_cmd = None
    post_numeric_cmd = None
    
    if role is not None:
        appName, windowTitle, url = utils.getCurrentContext()
        rule = None
        
        if role == controlTypes.Role.HEADING:
            level = propertyValues.get('level', None)
            if level is not None:
                try:
                    lvl = int(level)
                    headingLevelRules = formatRules.get(getattr(common.TextFormat, f'HEADING{lvl}'), [])
                    rule = getActiveRuleContext(headingLevelRules, appName, windowTitle, url)
                except (ValueError, TypeError):
                    log.debug("AudioThemes: swallowed ValueError|TypeError in frenzy._new_getPropertiesSpeech_inner")
            if rule is None:
                rule = getActiveRuleContext(formatRules.get(common.TextFormat.HEADING, []), appName, windowTitle, url)
                
        if rule is None and role in roleRules:
            rule = getActiveRuleContext(roleRules[role], appName, windowTitle, url)
            
        has_numeric_rule = False
        num_rule = None
        if rule is None and role == controlTypes.Role.HEADING:
            num_rule = getActiveRuleContext(numericFormatRules.get(common.NumericTextFormat.HEADING_LEVEL, []), appName, windowTitle, url)
            if num_rule is not None:
                has_numeric_rule = True
                try:
                    level = int(propertyValues.get('level', 1))
                    pre_numeric_cmd, post_numeric_cmd = num_rule.getNumericSpeechCommand(level)
                except (ValueError, TypeError):
                    log.debug("AudioThemes: swallowed ValueError|TypeError in frenzy._new_getPropertiesSpeech_inner")

        if rule is not None or has_numeric_rule:
            earcon_signature = f"{PROPERTY_SPEECH_SIGNATURE}{role.name}{PROPERTY_SPEECH_SIGNATURE}"
            if rule is not None:
                speechBehavior = getattr(rule, 'speechBehavior', 0)
                if speechBehavior == 2:
                    customText = getattr(rule, 'customSpeechText', "")

    fmt: Any = "0"
    if role is not None:
        role_key = str(role.value) if hasattr(role, 'value') else str(role)
        fmt = roleFormatsDict.get(role_key, None)
        if fmt is None or fmt == "global":
            fmt = global_fmt

    if len(propertyValues) == 1:
        if 'role' in propertyValues and earcon_signature:
            result = []
            if pre_numeric_cmd:
                result.append(pre_numeric_cmd)
            result.append(earcon_signature)
            if speechBehavior == 2 and customText:
                result.append(customText)
            else:
                role_val = propertyValues['role']
                if hasattr(role_val, 'value'): role_val = role_val.value
                blacklisted_roles = _get_blacklisted_roles()
                user_wants_speech = (speak_roles or role_val == controlTypes.Role.HEADING) and role_val not in blacklisted_roles
                if user_wants_speech and fmt != "sc":
                    result.extend(original_getPropertiesSpeech(reason, **propertyValues))
            if post_numeric_cmd:
                result.append(post_numeric_cmd)
            return result
        
        if 'role' in propertyValues and (not speak_roles or fmt == "sc"):
            role_val = propertyValues['role']
            if hasattr(role_val, 'value'): role_val = role_val.value
            blacklisted_roles = _get_blacklisted_roles()
            if not (role_val == controlTypes.Role.HEADING and role_val not in blacklisted_roles and fmt != "sc"):
                return []
            
        result = original_getPropertiesSpeech(reason, **propertyValues)
        if 'role' in propertyValues and len(result) == 1:
            result = [f"{PROPERTY_SPEECH_SIGNATURE2}{result[0]}{PROPERTY_SPEECH_SIGNATURE2}"]
        return result

    if fmt == "0":
        role_output = []
        speak_text_role = speak_roles
        patchedValues = propertyValues.copy()
        
        if "role" in propertyValues:
            if earcon_signature:
                role_val = propertyValues['role']
                if hasattr(role_val, 'value'): role_val = role_val.value
                blacklisted_roles = _get_blacklisted_roles()
                user_wants_speech = (speak_roles or role_val == controlTypes.Role.HEADING) and role_val not in blacklisted_roles
                
                if speechBehavior == 2 and customText:
                    role_output.append(customText)
                    speak_text_role = (role_val == controlTypes.Role.HEADING)
                elif user_wants_speech:
                    speak_text_role = True
                else:
                    speak_text_role = False
                    
            if not speak_text_role:
                patchedValues.pop("role", None)

        result = original_getPropertiesSpeech(reason, **patchedValues)
        if earcon_signature or role_output or pre_numeric_cmd or post_numeric_cmd:
            # Inject earcon, custom text, and numeric commands into the result
            final_res = []
            if pre_numeric_cmd:
                final_res.append(pre_numeric_cmd)
            final_res.extend(role_output)
            if earcon_signature:
                final_res.append(earcon_signature)
            final_res.extend(result)
            if post_numeric_cmd:
                final_res.append(post_numeric_cmd)
            return final_res
        return result

    ordered_keys = []
    if fmt == "rsc":
        ordered_keys = ["role", "states", "name"]
    elif fmt == "sc":
        ordered_keys = ["states", "name", "role"]
    else:
        ordered_keys = ["name", "role", "value", "states", "description", "keyboardShortcut", "positionInfo"]

    for k in propertyValues:
        if k not in ordered_keys and k != "level":
            ordered_keys.append(k)

    result = []
    for k in ordered_keys:
        if k in propertyValues:
            if k == "role":
                role_output = []
                if pre_numeric_cmd:
                    role_output.append(pre_numeric_cmd)
                    
                speak_text_role = True
                
                if not earcon_signature:
                    role_val = propertyValues['role']
                    if hasattr(role_val, 'value'): role_val = role_val.value
                    blacklisted_roles = _get_blacklisted_roles()
                    user_wants_speech = (speak_roles or role_val == controlTypes.Role.HEADING) and role_val not in blacklisted_roles
                    
                    if fmt == "sc":
                        speak_text_role = False
                    else:
                        speak_text_role = user_wants_speech
                else:
                    if speechBehavior == 2 and customText:
                        role_output.append(customText)
                        speak_text_role = False
                    else:
                        role_val = propertyValues['role']
                        if hasattr(role_val, 'value'): role_val = role_val.value
                        blacklisted_roles = _get_blacklisted_roles()
                        user_wants_speech = (speak_roles or role_val == controlTypes.Role.HEADING) and role_val not in blacklisted_roles
                        if user_wants_speech and fmt != "sc":
                            speak_text_role = True
                        else:
                            speak_text_role = False

                if speak_text_role:
                    kwargs = {"role": propertyValues["role"]}
                    if "level" in propertyValues:
                        kwargs["level"] = propertyValues["level"]
                    part_res = original_getPropertiesSpeech(reason, **kwargs)
                    if part_res:
                        role_output.extend(part_res)
                
                if earcon_signature:
                    role_output.append(earcon_signature)
                    
                if post_numeric_cmd:
                    role_output.append(post_numeric_cmd)
                    
                result.extend(role_output)
            else:
                kwargs = {k: propertyValues[k]}
                part_res = original_getPropertiesSpeech(reason, **kwargs)
                if part_res:
                    result.extend(part_res)
                    
    return result

PROPERTY_SPEECH_PATTERN = re.compile(fr"{PROPERTY_SPEECH_SIGNATURE}(\w+){PROPERTY_SPEECH_SIGNATURE}")
PROPERTY_SPEECH_PATTERN2 = re.compile(fr"{PROPERTY_SPEECH_SIGNATURE2}(.+){PROPERTY_SPEECH_SIGNATURE2}")
original_getControlFieldSpeech: Any = None
def new_getControlFieldSpeech(
    attrs: Any,
    ancestorAttrs: Any,
    fieldType: Any,
    formatConfig: Any=None,
    extraDetail: Any = False,
    reason: Any = None,
) -> Any:
    try:
        # Track Say All driven speech (see utils.say_all_running).
        try:
            utils.note_say_all_speech(reason)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in frenzy.new_getControlFieldSpeech")
        return _new_getControlFieldSpeech_inner(attrs, ancestorAttrs, fieldType, formatConfig, extraDetail, reason)
    except Exception:
        try:
            if original_getControlFieldSpeech is not None:
                return original_getControlFieldSpeech(attrs, ancestorAttrs, fieldType, formatConfig, extraDetail, reason)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in frenzy.new_getControlFieldSpeech")
        return ""

# The control-field types NVDA's speech passes for a field being entered
# (source/speech/speech.py): plain strings, not an enum.  "start_inControlFieldStack"
# is deliberately absent - that field is an ancestor that was already
# announced, so playing it again would double every heading in a document.
_START_FIELD_TYPES = ("start", "start_addedToControlFieldStack", "start_relative")

# The same field can be announced through more than one start type in a single
# utterance; its role sound plays once.
_ROLE_SOUND_THROTTLE_S = 0.15
# The clock the throttle reads. The default is the real one, so nothing changes
# at runtime; a test replaces it to move time forward instead of sleeping the
# throttle window and hoping the machine is not loaded.
_now = time.monotonic
# (field attrs, role, level, when).  The attrs object is held, not its id: an
# id can be reused by the next dict and would swallow a real sound.
_last_role_sound: Any = (None, None, None, 0.0)
# Holds the last field's attrs dict alive.  A field with no name and no
# position is identified by its dict, and keeping the previous one alive stops
# Python from reusing its address for the next field's dict.
_last_role_sound_attrs: Any = None


# The plugin that plays role sounds for control fields.  Registered by the
# global plugin: the hook runs for every control field NVDA speaks, so it must
# not scan the plugin list or compare module names on that path.
_role_sound_plugin: Any = None


def set_role_sound_plugin(plugin: Any) -> None:
    """Register (or clear, with None) the plugin that plays role sounds."""
    global _role_sound_plugin
    _role_sound_plugin = plugin


def _document_role_sounds(plugin: Any) -> bool:
    """Whether role sounds inside documents were switched on (off by default)."""
    try:
        return bool(plugin.handler._cached_config.get("document_role_sounds", False))
    except Exception:
        return False


def _container_role_sounds_suppressed(plugin: Any) -> bool:
    """Whether container roles (document, pane, window ...) stay silent.

    This is the "Silence theme sounds for container elements" option, read on
    the role-sound path too: the two paths share one list of container roles
    and one switch.
    """
    try:
        return bool(plugin.handler._cached_config.get("suppress_container_role_sounds", True))
    except Exception:
        return True


def _role_sound_key(attrs: Any, role_val: Any, heading_level: Any) -> tuple:
    """What makes two role-sound requests the same field.

    NVDA builds a fresh ``attrs`` dict for every control field it speaks, so
    comparing the dict by identity (the old check) never matched two calls for
    one field and never blocked a real repeat.  The key is the field's own
    content instead: its role, its heading level, where it sits in its group
    and its name.
    """
    name = attrs.get("name") if hasattr(attrs, "get") else None
    if not isinstance(name, str):
        name = ""
    index = attrs.get("indexInGroup") if hasattr(attrs, "get") else None
    total = attrs.get("similarItemsInGroup") if hasattr(attrs, "get") else None
    if name or index is not None:
        return (role_val, heading_level, index, total, name)
    # A field with no name and no position cannot be told apart from the next
    # one, so fall back to the dict itself (the old behaviour): two different
    # unnamed fields must both play.
    return (role_val, heading_level, None, None, id(attrs))


def _same_field(key: Any, last_key: Any) -> bool:
    """Whether two keys describe one field.

    NVDA sometimes announces one field twice and leaves the name out of the
    second call, which made two different keys for one field and played it
    twice.  A name and no name at the same role and position are the same
    field; two unnamed fields are not, and stay told apart by their dict.
    """
    if key == last_key:
        return True
    if not (isinstance(key, tuple) and isinstance(last_key, tuple)):
        return False
    if len(key) != 5 or len(last_key) != 5:
        return False
    named_now = isinstance(key[4], str) and bool(key[4])
    named_before = isinstance(last_key[4], str) and bool(last_key[4])
    if named_now == named_before:
        # Both named (different names: two fields) or both unnamed (told apart
        # by their dict): not the same field.
        return False
    return key[:4] == last_key[:4]


def _role_sound_allowed(attrs: Any, role_val: Any, heading_level: Any) -> bool:
    """One sound per field: the same field announced twice plays once."""
    global _last_role_sound, _last_role_sound_attrs
    now = _now()
    key = _role_sound_key(attrs, role_val, heading_level)
    last_key, last_role, last_level, last_time = _last_role_sound
    if _same_field(key, last_key) and (now - last_time) < _ROLE_SOUND_THROTTLE_S:
        return False
    _last_role_sound = (key, role_val, heading_level, now)
    _last_role_sound_attrs = attrs
    return True


def _control_field_role_sound(attrs: Any, fieldType: Any, plugin: Any) -> Any:
    """(role, heading level) to play for this control field, or None.

    A heading always plays - a heading sound was always meant to play, and its
    level picks heading1..heading6.  Every other role inside a document is new
    sound, so it waits for the "document_role_sounds" option (off by default).
    """
    if getattr(fieldType, "value", fieldType) not in _START_FIELD_TYPES:
        return None
    role = attrs.get("role")
    if role is None:
        return None
    role_val = getattr(role, "value", role)
    if role_val in _IGNORED_ROLES and _container_role_sounds_suppressed(plugin):
        return None
    heading_value = getattr(controlTypes.Role.HEADING, "value", controlTypes.Role.HEADING)
    is_heading = role == controlTypes.Role.HEADING or role_val == heading_value
    heading_level = None
    if is_heading:
        try:
            heading_level = int(attrs.get("level", 0) or 0) or None
        except (ValueError, TypeError):
            heading_level = None
    if not is_heading and not _document_role_sounds(plugin):
        return None
    if not _role_sound_allowed(attrs, role_val, heading_level):
        return None
    return (role_val, heading_level)


def _play_role_sound_for_field(attrs: Any, fieldType: Any) -> None:
    """Play the role sound for a control field, whatever the rules engine does.

    This used to sit inside the ``not isPhoneticPunctuationEnabled()`` branch
    below, so switching the "Earcons and Speech Rules" engine on took the
    whole block with it and the option produced no sound at all - not even a
    heading.  It now runs first, for both branches, and the engine's own work
    is untouched.
    """
    try:
        plugin = _role_sound_plugin
        if plugin is None:
            # No registration yet (the plugin registers itself in its
            # constructor): fall back to the plugin list once.
            for candidate in globalPluginHandler.runningPlugins:
                if candidate.__module__ == "globalPlugins.audiothemes":
                    plugin = candidate
                    break
        if plugin is not None:
            decision = _control_field_role_sound(attrs, fieldType, plugin)
            if decision is not None:
                states = attrs.get("states", set())
                name = attrs.get("name")
                try:
                    plugin._unspoken_play_role(
                        decision[0], states, heading_level=decision[1], name=name
                    )
                except TypeError:
                    # A plugin object that predates the name argument: the
                    # element cannot be matched across the two paths, but its
                    # sound still plays.
                    plugin._unspoken_play_role(
                        decision[0], states, heading_level=decision[1]
                    )
    except Exception:
        log.debug("AudioThemes: swallowed Exception in frenzy._play_role_sound_for_field")


def _new_getControlFieldSpeech_inner(
    attrs: Any,
    ancestorAttrs: Any,
    fieldType: Any,
    formatConfig: Any=None,
    extraDetail: Any = False,
    reason: Any = None,
) -> Any:
    _play_role_sound_for_field(attrs, fieldType)
    if not isPhoneticPunctuationEnabled():
        return original_getControlFieldSpeech(attrs, ancestorAttrs, fieldType, formatConfig, extraDetail, reason)
        
    global ignore_get_properties_hook
    appName, windowTitle, url = utils.getCurrentContext()
    
    original_formatConfig_values = {}
    heading_has_rule = False
    _heading_level_rules_cache = {}
    _heading_generic_rule = None
    for r, key in ROLE_TO_FORMAT_KEY.items():
        has_active_rule = getActiveRuleContext(roleRules.get(r, []), appName, windowTitle, url) is not None
        
        if not has_active_rule and r == controlTypes.Role.HEADING:
            for lvl in range(1, 7):
                fmt = getattr(TextFormat, f'HEADING{lvl}', None)
                if fmt:
                    _rule = getActiveRuleContext(formatRules.get(fmt, []), appName, windowTitle, url)
                    _heading_level_rules_cache[lvl] = _rule
                    if _rule is not None:
                        has_active_rule = True
                else:
                    _heading_level_rules_cache[lvl] = None
            if not has_active_rule:
                _heading_generic_rule = getActiveRuleContext(formatRules.get(TextFormat.HEADING, []), appName, windowTitle, url)
                if _heading_generic_rule is not None:
                    has_active_rule = True
            if not has_active_rule:
                if getActiveRuleContext(numericFormatRules.get(NumericTextFormat.HEADING_LEVEL, []), appName, windowTitle, url) is not None:
                    has_active_rule = True

        if has_active_rule:
            if r == controlTypes.Role.HEADING:
                heading_has_rule = True
            if formatConfig is not None:
                original_formatConfig_values[key] = formatConfig.get(key, False)
                formatConfig[key] = True

    if getActiveRuleContext(stateRules.get(controlTypes.State.CLICKABLE, []), appName, windowTitle, url) is not None:
        if formatConfig is not None:
            original_formatConfig_values["reportClickable"] = formatConfig.get("reportClickable", False)
            formatConfig["reportClickable"] = True

    if getActiveRuleContext(stateRules.get(controlTypes.State.VISITED, []), appName, windowTitle, url) is not None:
        if formatConfig is not None:
            original_formatConfig_values["reportLinks"] = formatConfig.get("reportLinks", False)
            formatConfig["reportLinks"] = True
            
    level_popped = False
    popped_level_val = None
    if attrs.get('role') == controlTypes.Role.HEADING and heading_has_rule:
        if 'level' in attrs:
            popped_level_val = attrs['level']
            del attrs['level']
            level_popped = True
            
    try:
        result = original_getControlFieldSpeech(attrs, ancestorAttrs, fieldType, formatConfig, extraDetail, reason)
    finally:
        if level_popped:
            attrs['level'] = popped_level_val
        if formatConfig is not None:
            for k, v in original_formatConfig_values.items():
                formatConfig[k] = v

    result2 = []
    
    # Reuse heading level rules from first-pass cache (avoids duplicate getActiveRuleContext calls)
    headingLevelRules = _heading_level_rules_cache if _heading_level_rules_cache else {
        level: getActiveRuleContext(formatRules.get(getattr(TextFormat, f'HEADING{level}'), []), appName, windowTitle, url)
        for level in range(1, 7)
    }
    headingRule = _heading_generic_rule if _heading_generic_rule is not None else getActiveRuleContext(formatRules.get(TextFormat.HEADING, []), appName, windowTitle, url)
    
    patched_attrs = attrs.copy()
    if 'role' in patched_attrs:
        patched_role = patched_attrs['role']
        fmt_key = ROLE_TO_FORMAT_KEY.get(patched_role)
        if fmt_key and not original_formatConfig_values.get(fmt_key, True):
            patched_attrs.pop('role', None)
            patched_attrs.pop('level', None)
            
    if 'level' in patched_attrs and 'positionInfo' not in patched_attrs:
        patched_attrs['positionInfo'] = {'level': patched_attrs['level']}
            
    if 'states' in patched_attrs:
        new_states = set(patched_attrs['states'])
        if not original_formatConfig_values.get("reportClickable", True) and controlTypes.State.CLICKABLE in new_states:
            new_states.remove(controlTypes.State.CLICKABLE)
        if not original_formatConfig_values.get("reportLinks", True) and controlTypes.State.VISITED in new_states:
            new_states.remove(controlTypes.State.VISITED)
        patched_attrs['states'] = new_states
    
    for _i, utterance in enumerate(result):
        if isinstance(utterance, str):
            if m := PROPERTY_SPEECH_PATTERN.match(utterance):
                # Replacing role speech with earcon
                role_name = m.group(1)
                role = getattr(controlTypes.Role, role_name, None)
                if role is None:
                    continue
                
                rule = None
                if role == controlTypes.Role.HEADING:
                    level = attrs.get('level', None)
                    try:
                        level = int(level)
                        rule = headingLevelRules.get(level, None)
                    except (ValueError, TypeError):
                        log.debug("AudioThemes: swallowed ValueError|TypeError in frenzy._new_getControlFieldSpeech_inner")
                    
                    if rule is None:
                        rule = headingRule
                
                if rule is None:
                    rule = getActiveRuleContext(roleRules.get(role, []), appName, windowTitle, url)
                    
                post_numeric_cmd = None
                if role == controlTypes.Role.HEADING:
                    num_rule = getActiveRuleContext(numericFormatRules.get(NumericTextFormat.HEADING_LEVEL, []), appName, windowTitle, url)
                    if num_rule is not None:
                        try:
                            level = int(attrs.get('level', 1))
                            pre_cmd, post_numeric_cmd = num_rule.getNumericSpeechCommand(level)
                            if pre_cmd is not None:
                                result2.append(pre_cmd)
                        except (ValueError, TypeError):
                            log.debug("AudioThemes: swallowed ValueError|TypeError in frenzy._new_getControlFieldSpeech_inner")

                if rule is not None:
                    command = rule.speechCommand
                    speechBehavior = getattr(rule, 'speechBehavior', 0)
                    customText = getattr(rule, 'customSpeechText', "")
                    if command:
                        result2.append(command)
                        
                    if speechBehavior == 1:
                        ignore_get_properties_hook += 1
                        try:
                            orig_text = speech.speech.getPropertiesSpeech(reason=reason, **patched_attrs)
                        finally:
                            ignore_get_properties_hook -= 1
                        result2.extend(orig_text)
                    elif speechBehavior == 2 and customText:
                        result2.append(customText)
                else:
                    ignore_get_properties_hook += 1
                    try:
                        orig_text = speech.speech.getPropertiesSpeech(reason=reason, **patched_attrs)
                    finally:
                        ignore_get_properties_hook -= 1
                    result2.extend(orig_text)
                    
                if post_numeric_cmd is not None:
                    result2.append(post_numeric_cmd)
                continue
            elif m := PROPERTY_SPEECH_PATTERN2.match(utterance):
                # Just strip off the signature - this is just a role utterance
                result2.append(m.group(1))
                continue
            elif m := PROPERTY_SPEECH_PATTERN.search(utterance):
                # Extra characters present → "Out of <container>" scenario
                oocRule = getActiveRuleContext(otherRules.get(OtherRule.OUT_OF_CONTAINER, []), appName, windowTitle, url)
                role_name = m.group(1)
                if oocRule is not None:
                    command = oocRule.speechCommand
                    speechBehavior = getattr(oocRule, 'speechBehavior', 0)
                    customText = getattr(oocRule, 'customSpeechText', "")
                    
                    if command:
                        result2.append(command)
                    if speechBehavior == 1:
                        ignore_get_properties_hook += 1
                        try:
                            orig_text = speech.speech.getPropertiesSpeech(reason=reason, **patched_attrs)
                        finally:
                            ignore_get_properties_hook -= 1
                        result2.extend(orig_text)
                    elif speechBehavior == 2 and customText:
                        result2.append(customText)
                    continue
                else:
                    role = getattr(controlTypes.Role, role_name, None)
                    if role is None:
                        continue
                    rule = None
                    if role == controlTypes.Role.HEADING:
                        level = attrs.get('level', None)
                        try:
                            level = int(level)
                            rule = headingLevelRules.get(level, None)
                        except (ValueError, TypeError):
                            log.debug("AudioThemes: swallowed ValueError|TypeError in frenzy._new_getControlFieldSpeech_inner")
                        if rule is None:
                            rule = headingRule
                    
                    if rule is None:
                        rule = getActiveRuleContext(roleRules.get(role, []), appName, windowTitle, url)
                        
                    if rule is not None:
                        command = rule.speechCommand
                        result2.append(_("out of"))
                        result2.append(command)
                    else:
                        orig_text = original_getPropertiesSpeech(reason=reason, **patched_attrs)
                        result2.extend(orig_text)
                    continue
            elif m := PROPERTY_SPEECH_PATTERN2.search(utterance):
                # We have the string, but there are also some other extra characters present.
                # We assume this says something like "Out of frame" - that is we are exiting a container.
                # Since "out of" is possibly translated to other languages, we can't just match it, so we detect presence of extra characters instead.
                oocRule = getActiveRuleContext(otherRules.get(OtherRule.OUT_OF_CONTAINER, []), appName, windowTitle, url)
                if oocRule is not None:
                    command = oocRule.speechCommand
                    speechBehavior = getattr(oocRule, 'speechBehavior', 0)
                    customText = getattr(oocRule, 'customSpeechText', "")
                    
                    if command:
                        result2.append(command)
                    if speechBehavior == 1:
                        restoredUtterance = PROPERTY_SPEECH_PATTERN2.sub(r'\1', utterance)
                        result2.append(restoredUtterance)
                    elif speechBehavior == 2 and customText:
                        result2.append(customText)
                    continue
                else:
                    restoredUtterance = PROPERTY_SPEECH_PATTERN2.sub(r'\1', utterance)
                    result2.append(restoredUtterance)
                    continue
        result2.append(utterance)
    return result2

original_processAndLabelStates: Any = None
def new_processAndLabelStates(
    role: Any,
    states: Any,
    reason: Any,
    positiveStates: Any= None,
    negativeStates: Any=None,
    positiveStateLabelDict: Any=None,
    negativeStateLabelDict: Any=None,
) -> Any:
    try:
        return _new_processAndLabelStates_inner(role, states, reason, positiveStates, negativeStates, positiveStateLabelDict, negativeStateLabelDict)
    except Exception:
        try:
            if original_processAndLabelStates is not None:
                return original_processAndLabelStates(role, states, reason, positiveStates, negativeStates, positiveStateLabelDict, negativeStateLabelDict)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in frenzy.new_processAndLabelStates")
        return []

def _new_processAndLabelStates_inner(
    role: Any,
    states: Any,
    reason: Any,
    positiveStates: Any= None,
    negativeStates: Any=None,
    positiveStateLabelDict: Any=None,
    negativeStateLabelDict: Any=None,
) -> Any:
    if positiveStateLabelDict is None:
        positiveStateLabelDict = {}
    if negativeStateLabelDict is None:
        negativeStateLabelDict = {}
    # Braille provides custom dictionaries for positive and negative states - we don't mess with Braille.
    # However when the dictionaries are empty, we provide our own custom dictionaries.
    if isPhoneticPunctuationEnabled() and len(positiveStateLabelDict) == 0 and len(negativeStateLabelDict) == 0:
        appName, windowTitle, url = utils.getCurrentContext()
        pDict = {}
        for state, ruleList in stateRules.items():
            rule = getActiveRuleContext(ruleList, appName, windowTitle, url)
            if rule is not None:
                val = getRuleStateValue(rule, is_negative=False)
                if val is not None:
                    pDict[state] = val
                        
        nDict = {}
        for state, ruleList in negativeStateRules.items():
            rule = getActiveRuleContext(ruleList, appName, windowTitle, url)
            if rule is not None:
                val = getRuleStateValue(rule, is_negative=True)
                if val is not None:
                    nDict[state] = val
                            
        positiveStateLabelDict = pDict
        negativeStateLabelDict = nDict
    res = original_processAndLabelStates(
        role,
        states,
        reason,
        positiveStates,
        negativeStates,
        positiveStateLabelDict,
        negativeStateLabelDict,
    )
    
    flattened = []
    for item in res:
        if isinstance(item, list):
            flattened.extend(item)
        else:
            flattened.append(item)
    return flattened

original_getTextInfoSpeech_considerSpelling: Any = None
def new_getTextInfoSpeech_considerSpelling(
    unit: Any,
    onlyInitialFields: Any,
    textWithFields: Any,
    reason: Any,
    speechSequence: Any,
    language: Any,
) -> Any:
    try:
        yield from _new_getTextInfoSpeech_considerSpelling_inner(
            unit, onlyInitialFields, textWithFields, reason, speechSequence, language
        )
    except Exception:
        if original_getTextInfoSpeech_considerSpelling is not None:
            yield from original_getTextInfoSpeech_considerSpelling(
                unit, onlyInitialFields, textWithFields, reason, speechSequence, language
            )

def _new_getTextInfoSpeech_considerSpelling_inner(
    unit: Any,
    onlyInitialFields: Any,
    textWithFields: Any,
    reason: Any,
    speechSequence: Any,
    language: Any,
) -> Any:
    """
    For some reason the original function is set up to drop all the previous commands unless a string is present.
    This inadvertently drops our earcons when navigating by character.
    Specifically "out of container" earcon.
    Overriding the whole function to patch that behavior.
    """
    #if onlyInitialFields or any(isinstance(x, str) for x in speechSequence):
    if onlyInitialFields or any(isinstance(x, (str, PpSynchronousCommand, speech.commands.BaseProsodyCommand)) for x in speechSequence):
        yield speechSequence
    if not onlyInitialFields:
        spellingSequence = list(
            speech.speech.getSpellingSpeech(
                textWithFields[0],
                locale=language,
            ),
        )
        speech.types.logBadSequenceTypes(spellingSequence)
        yield spellingSequence
        if (
            reason == OutputReason.CARET
            and unit == textInfos.UNIT_CHARACTER
            and _cached_delayed_char_descriptions
        ):
            descriptionSequence = list(
                speech.speech.getSingleCharDescription(
                    textWithFields[0],
                    locale=language,
                ),
            )
            yield descriptionSequence

