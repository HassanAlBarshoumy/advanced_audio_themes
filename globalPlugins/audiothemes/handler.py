# coding: utf-8


# This file is covered by the GNU General Public License.

from __future__ import annotations
from enum import IntEnum
from collections import OrderedDict
from dataclasses import dataclass, field
from zipfile import ZipFile, ZIP_DEFLATED
from uuid import uuid4
import api
import os
import random
import sys
import shutil
import copy
import json
import threading
import time
import config
import controlTypes
import extensionPoints
from config import post_configSave, post_configReset, post_configProfileSwitch
from . import unspoken as _unspoken_module
from .unspoken import (
    NATIVE_DECODER_FORMATS,
    UnspokenPlayer,
    native_decoder_available,
    unspoken_config_defaults,
)
from . import diagnostics
from . import typing_pack_storage
from .utils import write_theme_choice_to_base as _theme_choice
import globalVars

import NVDAObjects

import speech
from speech.sayAll import SayAllHandler

import addonHandler
from logHandler import log
from typing import Any
try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in handler")


_at_utils_cache: Any = None


#: The speech reasons during which a sound already carried the role or state,
#: so suppressing it in speech loses nothing.  Everything else - a query, a
#: live region, a change - keeps the words.
SPEECH_SUPPRESSING_REASONS = frozenset({"focus", "caret", "quicknav", "mouse"})


#: Every output reason NVDA has, by name: used to recognise a reason whatever
#: shape it arrives in (an enum member, its integer, or a stand-in).
KNOWN_SPEECH_REASONS = frozenset(
    {
        "focus", "focusentered", "mouse", "query", "change", "message",
        "sayall", "caret", "onlycache", "quicknav",
    }
)


def _reason_name(reason: Any) -> str:
    """The output reason's name, lower case, whatever form it arrives in."""
    for candidate in (getattr(reason, "name", None), str(reason), repr(reason)):
        if not isinstance(candidate, str):
            continue
        # "OutputReason.FOCUS", "<stub ... .FOCUS>" and "focus" all end the
        # same way once the last segment is taken.
        tail = candidate.rsplit(".", 1)[-1].strip().rstrip(">").strip().lower()
        if tail in KNOWN_SPEECH_REASONS:
            return tail
    return ""


def _reason_suppresses_speech(reason: Any, cfg: Any = None) -> bool:
    """Whether this output reason is one where a sound replaces the words.

    Mouse is special: this add-on only plays a hover sound when the user turned
    mouse sounds on, and suppressing the role without a sound would take the
    words away for nothing.  Say All and state changes are never suppressed:
    nothing here plays a sound on those paths, so the words are all there is.
    """
    try:
        name = _reason_name(reason)
    except Exception:
        log.debug("AudioThemes: could not read the speech reason", exc_info=True)
        return False
    if name == "mouse":
        try:
            return bool((cfg or {}).get("mouse_sounds_enabled", True))
        except Exception:
            return True
    return name in SPEECH_SUPPRESSING_REASONS


def _say_all_running() -> bool:
    """Say All genuinely running (a crashed/stuck Say All no longer counts).

    SayAllHandler.isRunning() only means "a Say All reader object still
    exists".  A Say All that dies inside NVDA never calls stop(), so the reader
    can stay referenced and isRunning() stays True - which muted every theme
    sound while normal navigation kept working, with nothing in the log.
    utils.say_all_running() additionally requires recent Say All driven speech.
    """
    global _at_utils_cache
    u = _at_utils_cache
    if u is None:
        try:
            from . import utils as u
            _at_utils_cache = u
        except Exception:
            u = None
    if u is not None:
        try:
            return u.say_all_running()
        except Exception:
            log.debug("AudioThemes: say_all_running probe failed", exc_info=True)
    try:
        return SayAllHandler.isRunning()
    except Exception:
        return False


def _note_say_all_speech(reason: str | None) -> None:
    """Record Say All driven speech so the muting gate can expire again."""
    global _at_utils_cache
    u = _at_utils_cache
    if u is None:
        try:
            from . import utils as u
            _at_utils_cache = u
        except Exception:
            return
    try:
        u.note_say_all_speech(reason)
    except Exception:
        log.debug("AudioThemes: swallowed Exception in handler._note_say_all_speech")

THEMES_DIR = os.path.join(globalVars.appArgs.configPath, "audio-themes")
INFO_FILE_NAME = "info.json"
SUPPORTED_FILE_TYPES = OrderedDict()
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["ogg"] = _("Ogg audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["wav"] = _("Wave audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["mp3"] = _("MPEG audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["flac"] = _("FLAC audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["m4a"] = _("AAC/M4A audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["aac"] = _("AAC audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["opus"] = _("Opus audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["wma"] = _("WMA audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["mp2"] = _("MP2 audio files")
# Translators: The file type to be shown in a dialog used to browse for audio files.
SUPPORTED_FILE_TYPES["ac3"] = _("AC3 audio files")

# Additional formats supported natively (without FFmpeg)
NATIVE_FORMATS = {"ogg", "wav", "mp3", "flac"}
# Formats that require FFmpeg
FFMPEG_ONLY_FORMATS = {"m4a", "aac", "opus", "wma", "mp2", "ac3"}

SPECIAL_TYPING_FILES = frozenset({"enter", "backspace", "space", "shift", "ctrl", "alt", "win"})

_SPECIAL_VK_FILE_MAP = {
    0x0D: "enter", 0x08: "backspace", 0x20: "space",
    0x10: "shift", 0x11: "ctrl", 0x12: "alt",
    0x5B: "win", 0x5C: "win"
}

def get_active_file_types() -> Any:
    try:
        from config import conf
        if conf.get("audiothemes", {}).get("enable_ffmpeg", False):
            return SUPPORTED_FILE_TYPES
    except Exception:
        log.debug("AudioThemes: swallowed Exception in handler.get_active_file_types")
    return OrderedDict((k, v) for k, v in SUPPORTED_FILE_TYPES.items() if k in NATIVE_FORMATS)


def resolve_theme_sound_name(available: Any, sound_name: str, supported: Any = None) -> str | None:
    """Return the stored file name a requested sound maps to, or None.

    A theme sound may be stored under a different extension than the requested
    one after a format conversion (``button.flac`` instead of ``button.wav``),
    so the lookup falls back to the filename stem across every supported
    extension. Kept as a pure function so the resolution rule is testable
    without NVDA.
    """
    if supported is None:
        supported = SUPPORTED_FILE_TYPES
    if not sound_name:
        return None
    available = available or set()
    if not any(sound_name.endswith('.' + ext) for ext in supported):
        sound_name += '.wav'
    resolved = sound_name.lower()
    if resolved in available:
        return resolved
    stem = os.path.splitext(resolved)[0]
    for ext in supported:
        candidate = f"{stem}.{ext}"
        if candidate in available:
            return candidate
    return None


# --- Typing sound pack storage -------------------------------------------
# Packs used to be installed inside the add-on folder, which NVDA replaces on
# every update, so every imported pack was lost after updating (issue #4).
# They now live in the user configuration folder next to the themes, and
# installTasks copies the old ones over on install.  The path rules live in
# typing_pack_storage.py so the install tasks can use the same ones.
TYPING_SOUNDS_DIR = os.path.join(globalVars.appArgs.configPath, "audio-themes-typing-sounds")
BUNDLED_TYPING_SOUNDS_DIR = os.path.join(os.path.dirname(__file__), "typingSounds")
DEFAULT_TYPING_PACK = typing_pack_storage.DEFAULT_PACK
THEME_TYPING_PACK = typing_pack_storage.THEME_SENTINEL
TYPING_SOUND_SOURCES = typing_pack_storage.TYPING_SOUND_SOURCES
TYPING_SOUND_SOURCE_PACK = typing_pack_storage.SOURCE_PACK
TYPING_SOUND_SOURCE_THEME = typing_pack_storage.SOURCE_THEME
TYPING_SOUND_SOURCE_MIX = typing_pack_storage.SOURCE_MIX
# Spoken and shown labels for the three modes.  Only the stable values above
# are ever stored.
TYPING_SOUND_SOURCE_LABELS = {
    TYPING_SOUND_SOURCE_PACK: _("The selected typing sound pack"),
    TYPING_SOUND_SOURCE_THEME: _("The theme's own typing sounds"),
    TYPING_SOUND_SOURCE_MIX: _("Theme sounds first, then the pack"),
}


def typing_pack_roots() -> tuple[str, str]:
    """Folders searched for typing sound packs, highest priority first."""
    return (TYPING_SOUNDS_DIR, BUNDLED_TYPING_SOUNDS_DIR)


def list_typing_sound_packs(roots: Any = None) -> list[Any]:
    """Every installed pack name, user packs first, no duplicates."""
    return typing_pack_storage.list_packs(
        typing_pack_roots() if roots is None else roots
    )


def typing_pack_path(name: str, roots: Any = None) -> str | None:
    """Folder of the named pack, or None when it is not installed."""
    return typing_pack_storage.pack_path(
        name, typing_pack_roots() if roots is None else roots
    )


def normalize_typing_sound_source(value: Any) -> Any:
    """The stored mode, or the default for an empty/unknown value."""
    if value in TYPING_SOUND_SOURCES:
        return value
    return TYPING_SOUND_SOURCE_PACK


def resolve_typing_sound_dirs(
    selected: Any, theme_dir: Any = None, source: Any = None, roots: Any = None
) -> Any:
    """Folders to play typing sounds from (priority order), plus the reason.

    See typing_pack_storage.resolve_typing_dirs: the mode decides whether the
    selected pack or the theme's own sounds win, and "mix" returns both.
    """
    return typing_pack_storage.resolve_typing_dirs(
        selected,
        typing_pack_roots() if roots is None else roots,
        theme_dir,
        source=normalize_typing_sound_source(source),
    )


def migrate_typing_sound_packs(
    source_dirs: Any, target_dir: str, bundled_dir: Any = None
) -> Any:
    """Copy packs from old add-on folders into the permanent user folder."""
    return typing_pack_storage.migrate_packs(source_dirs, target_dir, bundled_dir)


# When the active audio theme is being changed
audiotheme_changed = extensionPoints.Action()

#: Why the last ``audiotheme_changed.notify()`` fired.  Every notifier used to
#: be reported as the one label "theme changed", so a report that showed twelve
#: theme changes in twenty seconds could not say which call did it.  A notifier
#: sets this through notify_theme_changed() and the configure() registration
#: reads it into the source counter.
_theme_change_reason = "unspecified"


def notify_theme_changed(reason: str) -> None:
    """Fire ``audiotheme_changed``, naming the caller for the report."""
    global _theme_change_reason
    previous = _theme_change_reason
    _theme_change_reason = reason
    try:
        audiotheme_changed.notify()
    finally:
        _theme_change_reason = previous

# Configuration spec
audiothemes_config_defaults = {
    "enable_audio_themes": "boolean(default=True)",
    #: Set once the first-time setup guide has opened, so it never opens on its own again.
    "wizard_shown": "boolean(default=False)",
    "active_theme": 'string(default="Default")',
    "audio3d": "boolean(default=False)",
    # The audio beacon must not sit on NVDA+Shift+B: that is NVDA's own
    # "report battery status" command, and a global plugin's script wins over
    # a built-in one, so the user lost the battery report. "nvda+shift+b"
    # keeps the old shortcut for anyone who asks for it; "none" leaves the
    # beacon on the command layer only (NVDA+Shift+A, then a).
    "beacon_gesture": "string(default='nvda+alt+b')",
    "use_in_say_all": "boolean(default=True)",
    "speak_roles": "boolean(default=True)",
    # Borrowed from NavigationSounds ("sayStates"): when off, a control state
    # that already has a theme sound is no longer announced in speech.
    "speak_states": "boolean(default=True)",
    "use_synth_volume": "boolean(default=False)",
    "volume": "integer(default=20)",
    "migrated_to_named_files": "boolean(default=False)",
    "disabled_apps": "string(default='')",
    "default_theme_deleted": "boolean(default=False)",
    "blacklisted_roles": "string(default='[19]')",
    "typing_sounds": "boolean(default=False)",
    "typing_sounds_edit_only": "boolean(default=True)",
    "typing_sounds_volume": "integer(default=10)",
    "typing_sound_pack": "string(default='1blueSwitch')",
    # "pack" (default), "theme" or "mix": which typing sounds play.  Stored as
    # a stable value, never as the translated label.
    "typing_sound_source": "string(default='pack')",
    "typing_sounds_spatial": "boolean(default=False)",
    "typing_sounds_spatial_smart": "boolean(default=False)",
    "announceFormat": "string(default='0')",
    "roleAnnounceFormats": "string(default='{}')",
    "app_profiles": "string(default='{}')",
    "app_profiles_enabled": "boolean(default=True)",
    "app_sound_overrides": "string(default='{}')",
    "navLayerPassThrough": "boolean(default=False)",
    "navLayerTimeout": "boolean(default=False)",
    "navLayerPlaySounds": "boolean(default=False)",
    "navLayerEnabledModes": "string(default='[\"character\",\"word\",\"line\",\"sentence\",\"paragraph\"]')",
    "audio_ducking_enabled": "boolean(default=False)",
    "audio_ducking_volume": "integer(default=30)",
    "output_mode": "string(default='stereo')",
    "ffmpeg_path": "string(default='')",
    "enable_ffmpeg": "boolean(default=False)",
    "convert_target": "string(default='wav')",
    # Converting a theme's sounds writes new files into the theme folder, so it
    # is off by default: a non-native file plays through the in-memory decoder
    # without anything being written.  Turning it on converts the folder.
    "auto_convert_non_native": "boolean(default=False)",
    "dont_show_conflicts": "boolean(default=False)",
    "ducking_categories": "string(default='{\"theme_sounds\":true,\"typing_sounds\":true,\"earcons\":true,\"browsernav\":true,\"sentencenav\":true,\"textnav\":true,\"ui_beeps\":true}')",
    "disabled_apps_suppress_categories": "string(default='{\"theme_sounds\":true,\"typing_sounds\":true,\"earcons\":true,\"browsernav\":true,\"sentencenav\":true,\"textnav\":true,\"ui_beeps\":true}')",
    "check_for_updates_auto": "boolean(default=True)",
    "check_for_updates_prerelease": "boolean(default=False)",
    "store_url": "string(default='https://raw.githubusercontent.com/HassanAlBarshoumy/AudioThemesStore/main/store.json')",
    "optional_quality": "string(default='small')",
    "optional_pack_quality": "string(default='{}')",
    "optional_packs_url": "string(default='https://raw.githubusercontent.com/HassanAlBarshoumy/AudioThemesStore/main/packs.json')",
    "firstlast_fallback": "string(default='role')",
    "first_fallback_role_name": "string(default='listitem')",
    "last_fallback_role_name": "string(default='listitem')",
    "general_fallback": "string(default='silence')",
    "general_fallback_role_name": "string(default='listitem')",
    "state_sounds_suppress_role": "boolean(default=True)",
    # Mouse hover + arrow navigation sound switches (borrowed from NavigationSounds).
    # Defaults preserve the pre-existing behaviour (sounds on, no hover delay).
    "mouse_sounds_enabled": "boolean(default=True)",
    # Watch the active theme's folder while NVDA runs: a sound deleted or
    # replaced there used to keep playing until the next settings save.
    "theme_folder_watch": "boolean(default=True)",
    # Decode the active theme's sounds in the background after a load, so the
    # first sound of a role does not wait for it.  On by default; off keeps
    # every decode on the thread that plays the sound.
    "theme_prefetch": "boolean(default=True)",
    # light / medium / full: one switch for the heavy audio processing.
    "quality_level": "string(default='light')",
    # Role sounds inside documents and web pages.  Off by default: it is new
    # sound for every role, not only the headings that were always meant to
    # play, so the lightest behaviour stays the default.
    "document_role_sounds": "boolean(default=False)",
    "mouse_hover_delay": "integer(default=0, min=0, max=2000)",
    "arrow_nav_sounds": "boolean(default=True)",
    # Event-driven browse-mode navigation: "auto" uses the NVDA
    # post_browseModeMove vision extension point (with the timer as a safety
    # net); "timer" forces the legacy polling behaviour.
    "browse_nav_engine": "string(default='auto')",
    # Optional physical-caret sounds inside editable text: "off" (default),
    # "field" (sound per caret context), "field_line" (also a cue per line).
    "caret_nav_sounds": "string(default='off')",
    # Same-object dedup + navigation-noise filters (borrowed from NavigationSounds).
    "dedupe_same_object_ms": "integer(default=250, min=0, max=2000)",
    "suppress_sounds_while_selecting": "boolean(default=True)",
    "suppress_container_role_sounds": "boolean(default=True)",
    "universal_fl_enabled": "boolean(default=True)",
    "fl_enabled_roles": "string(default='[\"listitem\",\"treeviewitem\",\"menuitem\",\"tab\"]')",
    "fl_solo_behavior": "string(default='none')",
    "fl_detection_mode": "string(default='strict')",
    "progress_pan_mode": "string(default='progress')",
    "progress_pan_range": "integer(default=180, min=45, max=180)",
    "progress_pitch_shift": "boolean(default=True)",
    "sys_status_enabled": "boolean(default=False)",
    "sys_status_volume": "integer(default=20)",
    "sys_ac_enabled": "boolean(default=True)",
    "sys_battery_enabled": "boolean(default=True)",
    "sys_battery_low_threshold": "integer(default=20, min=0, max=100)",
    "sys_battery_critical_threshold": "integer(default=10, min=0, max=100)",
    "sys_usb_enabled": "boolean(default=True)",
    "sys_volume_enabled": "boolean(default=True)",
    "sys_network_enabled": "boolean(default=True)",
    "sys_wake_enabled": "boolean(default=True)",
    "sys_network_check_interval": "integer(default=15, min=5, max=300)",
    "sys_battery_check_interval": "integer(default=30, min=5, max=300)",
    "sys_all_usb": "boolean(default=True)",
    "emoji_enabled": "boolean(default=False)",
    "emoji_sound": "boolean(default=True)",
    "emoji_prefix": "boolean(default=True)",
    "emoji_prefix_text": "string(default='emoji')",
    "emoji_suffix_text": "string(default='emoji')",
    "emoji_volume": "integer(default=20)",
    "emoji_position": "string(default='before')",
    "emoji_sound_position": "string(default='before')",
    "emoji_cat_smileys": "boolean(default=True)",
    "emoji_cat_people": "boolean(default=True)",
    "emoji_cat_animals": "boolean(default=True)",
    "emoji_cat_food": "boolean(default=True)",
    "emoji_cat_travel": "boolean(default=True)",
    "emoji_cat_activities": "boolean(default=True)",
    "emoji_cat_objects": "boolean(default=True)",
    "emoji_cat_symbols": "boolean(default=True)",
    "emoji_cat_flags": "boolean(default=True)",
    # Separate repeat modes for sound and prefix
    "emoji_sound_repeat": "string(default='per_emoji')",
    "emoji_prefix_repeat": "string(default='per_emoji')",
    # Per-category prefix/suffix text (JSON)
    "emoji_prefix_text_per_category": "string(default='{}')",
    "emoji_suffix_text_per_category": "string(default='{}')",
    # Per-category volume override (JSON)
    "emoji_volume_per_category": "string(default='{}')",
    # Delay before/after emoji sound (ms)
    "emoji_delay_before": "integer(default=0, min=0, max=5000)",
    "emoji_delay_after": "integer(default=0, min=0, max=5000)",
    # Suppress role sound when emoji is present
    "emoji_suppress_role_sound": "boolean(default=False)",
    # Emoji blacklist (string of emoji characters)
    "emoji_blacklist": "string(default='')",
    # Per-emoji custom descriptions (JSON map)
    "emoji_custom_descriptions": "string(default='{}')",
    # Per-category sound position (JSON map)
    "emoji_sound_position_per_category": "string(default='{}')",
    # Clipboard Announcements
    "clipboard_enabled": "boolean(default=True)",
    "clipboard_announce_mode": "string(default='both')",
    "clipboard_volume": "integer(default=20, min=0, max=100)",
    "clipboard_delay": "integer(default=50, min=0, max=500)",
    "clipboard_copy": "boolean(default=True)",
    "clipboard_cut": "boolean(default=True)",
    "clipboard_paste": "boolean(default=True)",
    "clipboard_selectall": "boolean(default=True)",
    "clipboard_undo": "boolean(default=True)",
    "clipboard_redo": "boolean(default=True)",
    "clipboard_pasteplain": "boolean(default=True)",
    "clipboard_redo2": "boolean(default=True)",
    "clipboard_copy_sound": "boolean(default=True)",
    "clipboard_cut_sound": "boolean(default=True)",
    "clipboard_paste_sound": "boolean(default=True)",
    "clipboard_selectall_sound": "boolean(default=True)",
    "clipboard_undo_sound": "boolean(default=True)",
    "clipboard_redo_sound": "boolean(default=True)",
    "clipboard_pasteplain_sound": "boolean(default=True)",
    "clipboard_redo2_sound": "boolean(default=True)",
    "clipboard_copy_speech": "boolean(default=True)",
    "clipboard_cut_speech": "boolean(default=True)",
    "clipboard_paste_speech": "boolean(default=True)",
    "clipboard_selectall_speech": "boolean(default=True)",
    "clipboard_undo_speech": "boolean(default=True)",
    "clipboard_redo_speech": "boolean(default=True)",
    "clipboard_pasteplain_speech": "boolean(default=True)",
    "clipboard_redo2_speech": "boolean(default=True)",
    "clipboard_custom_texts": "string(default='{}')",
    "config_version": "integer(default=1)",
    # Document save (Ctrl+S) sound.
    "save_sound_enabled": "boolean(default=True)",
    "save_sound_apps": "string(default='{}')",
}

# Current config schema version.  Increment when making backward-incompatible
# changes (e.g. renaming or removing a key, changing a default that existing
# users should not inherit without migration).
CONFIG_VERSION = 2


_blacklisted_roles_cache = None
_blacklisted_roles_cache_raw = None
_blacklisted_roles_lock = threading.Lock()

def _get_blacklisted_roles() -> Any:
    global _blacklisted_roles_cache, _blacklisted_roles_cache_raw
    raw = config.conf["audiothemes"].get("blacklisted_roles", "[19]")
    with _blacklisted_roles_lock:
        if raw == _blacklisted_roles_cache_raw:
            return _blacklisted_roles_cache
    if isinstance(raw, list):
        result = raw if all(isinstance(r, int) for r in raw) else [19]
    elif isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            result = parsed if isinstance(parsed, list) and all(isinstance(r, int) for r in parsed) else [19]
        except Exception:
            result = [19]
    else:
        result = [19]
    with _blacklisted_roles_lock:
        _blacklisted_roles_cache = result
        _blacklisted_roles_cache_raw = raw
    return result


class SpecialProps(IntEnum):
    """Represents sounds defined by this addon."""

    protected = 2500
    first = 2501
    last = 2502
    notify = 2503
    loaded = 2504
    heading7 = 2505
    heading8 = 2506
    heading9 = 2507

    # System Status Sounds (2510+)
    sys_ac_plug = 2510
    sys_ac_unplug = 2511
    sys_battery_low = 2512
    sys_battery_critical = 2513
    sys_battery_full = 2514
    sys_usb_plug = 2515
    sys_usb_unplug = 2516
    sys_volume_plug = 2517
    sys_volume_unplug = 2518
    sys_network_connect = 2519
    sys_network_disconnect = 2520
    sys_wake = 2521
    sys_sleep = 2522

    emoji = 2523
    emoji_before = 2524
    emoji_after = 2525

    # Per-category emoji sounds (2526-2534)
    emoji_smileys = 2526
    emoji_people = 2527
    emoji_animals = 2528
    emoji_food = 2529
    emoji_travel = 2530
    emoji_activities = 2531
    emoji_objects = 2532
    emoji_symbols = 2533
    emoji_flags = 2534

    # Clipboard Announcements (2535-2542)
    clipboard_copy = 2535
    clipboard_cut = 2536
    clipboard_paste = 2537
    clipboard_selectall = 2538
    clipboard_undo = 2539
    clipboard_redo = 2540
    clipboard_pasteplain = 2541
    clipboard_redo2 = 2542

    # Document saved (Ctrl+S) -- 2549
    document_saved = 2549

    # Heading levels 1-6 (2543-2548).  Levels 7-9 keep their historical
    # values above so themes that use numeric filenames keep working.
    heading1 = 2543
    heading2 = 2544
    heading3 = 2545
    heading4 = 2546
    heading5 = 2547
    heading6 = 2548


theme_roles = copy.copy(controlTypes.roleLabels)
theme_roles.update(
    {
        # Translators: The label of the sound which will be played when focusing a protected edit control.
        SpecialProps.protected: _("Protected Edit Field"),
        # Translators: The label of the sound which will be played when focusing the first item in a list.
        SpecialProps.first: _("First Item"),
        # Translators: The label of the sound which will be played when focusing the last item in a list.
        SpecialProps.last: _("Last Item"),
        # Translators: The label of the sound which will be played when a help balloon or a toast is shown.
        SpecialProps.notify: _("New Notification Sound"),
        # Translators: The label of the sound which will be played when a web page is loaded.
        SpecialProps.loaded: _("Web Page Loaded"),
        # Translators: The label of the sound for heading level 1.
        SpecialProps.heading1: _("Heading Level 1"),
        # Translators: The label of the sound for heading level 2.
        SpecialProps.heading2: _("Heading Level 2"),
        # Translators: The label of the sound for heading level 3.
        SpecialProps.heading3: _("Heading Level 3"),
        # Translators: The label of the sound for heading level 4.
        SpecialProps.heading4: _("Heading Level 4"),
        # Translators: The label of the sound for heading level 5.
        SpecialProps.heading5: _("Heading Level 5"),
        # Translators: The label of the sound for heading level 6.
        SpecialProps.heading6: _("Heading Level 6"),
        # Translators: The label of the sound for heading level 7.
        SpecialProps.heading7: _("Heading Level 7"),
        # Translators: The label of the sound for heading level 8.
        SpecialProps.heading8: _("Heading Level 8"),
        # Translators: The label of the sound for heading level 9.
        SpecialProps.heading9: _("Heading Level 9"),
        # Translators: The label of the sound played when AC power is connected.
        SpecialProps.sys_ac_plug: _("AC Power Connected"),
        # Translators: The label of the sound played when AC power is disconnected.
        SpecialProps.sys_ac_unplug: _("AC Power Disconnected"),
        # Translators: The label of the sound played when battery level is low.
        SpecialProps.sys_battery_low: _("Battery Low"),
        # Translators: The label of the sound played when battery level is critical.
        SpecialProps.sys_battery_critical: _("Battery Critical"),
        # Translators: The label of the sound played when battery is fully charged.
        SpecialProps.sys_battery_full: _("Battery Fully Charged"),
        # Translators: The label of the sound played when a USB device is plugged in.
        SpecialProps.sys_usb_plug: _("USB Device Plugged"),
        # Translators: The label of the sound played when a USB device is unplugged.
        SpecialProps.sys_usb_unplug: _("USB Device Unplugged"),
        # Translators: The label of the sound played when a storage volume is mounted.
        SpecialProps.sys_volume_plug: _("Storage Volume Mounted"),
        # Translators: The label of the sound played when a storage volume is unmounted.
        SpecialProps.sys_volume_unplug: _("Storage Volume Unmounted"),
        # Translators: The label of the sound played when network connectivity is established.
        SpecialProps.sys_network_connect: _("Network Connected"),
        # Translators: The label of the sound played when network connectivity is lost.
        SpecialProps.sys_network_disconnect: _("Network Disconnected"),
        # Translators: The label of the sound played when the system wakes from sleep.
        SpecialProps.sys_wake: _("System Wake"),
        # Translators: The label of the sound played when the system is going to sleep.
        SpecialProps.sys_sleep: _("System Sleep"),
        # Translators: The label of the sound played when an emoji character is encountered.
        SpecialProps.emoji: _("Emoji Sound"),
        # Translators: The label of the sound played before an emoji character.
        SpecialProps.emoji_before: _("Emoji Before Sound"),
        # Translators: The label of the sound played after an emoji character.
        SpecialProps.emoji_after: _("Emoji After Sound"),
        # Translators: The label of the sound for emoji category smileys.
        SpecialProps.emoji_smileys: _("Emoji Smileys Sound"),
        # Translators: The label of the sound for emoji category people.
        SpecialProps.emoji_people: _("Emoji People Sound"),
        # Translators: The label of the sound for emoji category animals.
        SpecialProps.emoji_animals: _("Emoji Animals Sound"),
        # Translators: The label of the sound for emoji category food.
        SpecialProps.emoji_food: _("Emoji Food Sound"),
        # Translators: The label of the sound for emoji category travel.
        SpecialProps.emoji_travel: _("Emoji Travel Sound"),
        # Translators: The label of the sound for emoji category activities.
        SpecialProps.emoji_activities: _("Emoji Activities Sound"),
        # Translators: The label of the sound for emoji category objects.
        SpecialProps.emoji_objects: _("Emoji Objects Sound"),
        # Translators: The label of the sound for emoji category symbols.
        SpecialProps.emoji_symbols: _("Emoji Symbols Sound"),
        # Translators: The label of the sound for emoji category flags.
        SpecialProps.emoji_flags: _("Emoji Flags Sound"),
        # Translators: The label of the sound for clipboard copy.
        SpecialProps.clipboard_copy: _("Clipboard Copy"),
        # Translators: The label of the sound for clipboard cut.
        SpecialProps.clipboard_cut: _("Clipboard Cut"),
        # Translators: The label of the sound for clipboard paste.
        SpecialProps.clipboard_paste: _("Clipboard Paste"),
        # Translators: The label of the sound for clipboard select all.
        SpecialProps.clipboard_selectall: _("Clipboard Select All"),
        # Translators: The label of the sound for clipboard undo.
        SpecialProps.clipboard_undo: _("Clipboard Undo"),
        # Translators: The label of the sound for clipboard redo.
        SpecialProps.clipboard_redo: _("Clipboard Redo"),
        # Translators: The label of the sound for clipboard paste plain text.
        SpecialProps.clipboard_pasteplain: _("Clipboard Paste Plain Text"),
        # Translators: The label of the sound for clipboard alternate redo.
        SpecialProps.clipboard_redo2: _("Clipboard Alternate Redo"),
        # Translators: The label of the sound played when a document is saved (Ctrl+S).
        SpecialProps.document_saved: _("Document Saved"),
    }
)

role_int_to_name = {}
if hasattr(controlTypes, "Role"):
    for member in controlTypes.Role:
        role_int_to_name[member.value] = member.name.lower()
else:
    for name, value in vars(controlTypes).items():
        if name.startswith("ROLE_"):
            role_int_to_name[value] = name.replace("ROLE_", "").lower()

role_name_to_int = {v: k for k, v in role_int_to_name.items()}

STATE_OFFSET = 10000
state_int_to_name = {}
if hasattr(controlTypes, "State"):
    for member in controlTypes.State:
        state_int_to_name[member.value] = member.name.lower()
else:
    for name, value in vars(controlTypes).items():
        if name.startswith("STATE_"):
            state_int_to_name[value] = name.replace("STATE_", "").lower()
state_name_to_int = {v: k for k, v in state_int_to_name.items()}

# Theme-sound keys that represent control states (STATE_OFFSET + state value).
# Used by the "speak states" option, borrowed from NavigationSounds' "sayStates":
# a state that already has a theme sound must not also be announced.  Derived
# from state_int_to_name so it stays exact regardless of the State value range.
_STATE_SOUND_KEYS = frozenset(v + STATE_OFFSET for v in state_int_to_name)

# Deterministic state-sound ordering (borrowed from NavigationSounds).
# When several states of an element have matching sounds, pick the most
# meaningful one in this order instead of relying on set-iteration order.
_STATE_PRIORITY = (
    "CHECKED",
    "PRESSED",
    "SELECTED",
    "FOCUSED",
    "HALFCHECKED",
    "EXPANDED",
    "COLLAPSED",
    "HASPOPUP",
    "READONLY",
    "REQUIRED",
    "PROTECTED",
)


def state_sort_key(state: Any) -> tuple[Any, Any]:
    """Sort key for controlTypes.State values: _STATE_PRIORITY order first, then name."""
    try:
        name = controlTypes.State(state).name
    except (ValueError, TypeError):
        name = str(state).upper()
    order = _STATE_PRIORITY.index(name) if name in _STATE_PRIORITY else len(_STATE_PRIORITY)
    return (order, name)


# --- Archive import safety (zip-bomb + path-traversal guards) ---------------
# Theme / typing packages are downloaded in-app from a store, so the files
# must not be trusted: a crafted zip could otherwise fill the disk, walk out
# of the extraction root, or (worse) make the package name escape
# typingSounds and delete an arbitrary directory via shutil.rmtree. Every
# extract now goes through these caps and helpers.
ARCHIVE_MAX_ENTRIES = 2000
ARCHIVE_MAX_TOTAL_BYTES = 64 * 1024 * 1024      # 64 MB uncompressed
ARCHIVE_MAX_FILE_BYTES = 32 * 1024 * 1024       # 32 MB per file
# A full .atcfg export can legitimately contain every theme + typing pack and
# is a file the user explicitly chose, so it gets a much larger total cap.
ARCHIVE_CONFIG_MAX_ENTRIES = 20000
ARCHIVE_CONFIG_MAX_TOTAL_BYTES = 512 * 1024 * 1024

# Folder names this add-on creates for a theme or a typing pack.  Windows
# refuses these names whatever the extension, so a theme called "CON" could
# never be installed and the user only saw "could not be installed".
_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {"COM%d" % index for index in range(1, 10)}
    | {"LPT%d" % index for index in range(1, 10)}
)
# Long enough for a real theme name, short enough that the folder still fits a
# path on Windows once the configuration folder and a file name are added.
_FOLDER_NAME_MAX_LENGTH = 64


def _info_text(value: Any, fallback: str) -> str:
    """A text field from info.json, or *fallback* when it is not usable.

    A hand-edited or damaged info.json can carry a number, a list or a nested
    object where a string belongs.  A non-string name used to reach the theme
    list, where sorted() raised on str against int and the whole Audio Themes
    settings panel failed to open; the About dialog raised on .strip().
    """
    if isinstance(value, str):
        text = value.strip()
        return text or fallback
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return fallback


def is_safe_archive_name(name: str) -> bool:
    """True when an archive entry name cannot escape the extraction root."""
    if not name or "\x00" in name:
        return False
    normalized = name.replace("\\", "/")
    if normalized.startswith("/"):
        return False
    if len(normalized) >= 2 and normalized[0].isalpha() and normalized[1] == ":":
        return False  # Windows drive letter (C:)
    if any(part == ".." for part in normalized.split("/")):
        return False
    return True


def is_within(base_dir: str, path: str) -> bool:
    """True when path is base_dir itself or a descendant of it."""
    base = os.path.abspath(base_dir)
    candidate = os.path.abspath(path)
    return candidate == base or candidate.startswith(base + os.sep)


def safe_archive_target(dest_dir: str, rel_name: str) -> str | None:
    """Absolute extraction path for rel_name under dest_dir, or None if unsafe."""
    if not is_safe_archive_name(rel_name):
        return None
    try:
        return os.path.abspath(os.path.join(dest_dir, rel_name.replace("\\", "/")))
    except Exception:
        return None


def validate_archive(
    pack: Any,
    max_entries: int = ARCHIVE_MAX_ENTRIES,
    max_total_bytes: int = ARCHIVE_MAX_TOTAL_BYTES,
    max_file_bytes: int = ARCHIVE_MAX_FILE_BYTES,
) -> Any:
    """Validate a ZipFile against zip-bomb and traversal limits.

    Returns the infolist; raises ValueError on any violation. Declared header
    sizes are checked here and the actual bytes are capped again while
    extracting (safe_extract_archive), so a forged header cannot slip through.
    """
    infolist = pack.infolist()
    if len(infolist) > max_entries:
        raise ValueError(f"archive has too many entries ({len(infolist)} > {max_entries})")
    total = 0
    for info in infolist:
        if not is_safe_archive_name(info.filename):
            raise ValueError(f"unsafe archive entry: {info.filename!r}")
        declared = getattr(info, "file_size", 0) or 0
        if declared > max_file_bytes:
            raise ValueError(f"archive entry too large: {info.filename!r}")
        total += declared
        if total > max_total_bytes:
            raise ValueError("archive is too large (uncompressed)")
    return infolist


#: Entries an archive carries without meaning: a zip made on a Mac ships
#: __MACOSX and .DS_Store, Windows adds Thumbs.db and desktop.ini, a clone adds
#: .git.  They are not theme files, they inflate every count the user is told,
#: and one of them can fail a decode and make a whole pack look broken.
ARCHIVE_JUNK_NAMES = frozenset(
    {"__macosx", ".ds_store", "thumbs.db", "desktop.ini", ".git", ".gitignore"}
)


#: The extensions a theme sound file can have, with the leading dot.
AUDIO_FILE_EXTENSIONS = frozenset("." + extension for extension in SUPPORTED_FILE_TYPES)


def is_archive_junk(name: Any) -> bool:
    """Whether an archive entry is an operating-system leftover."""
    try:
        parts = [part for part in str(name).replace("\\", "/").split("/") if part]
    except Exception:
        return False
    return any(part.strip().lower() in ARCHIVE_JUNK_NAMES for part in parts)


#: Where the sounds a package brought that cannot be decoded are put: inside
#: the theme, never deleted.  The files are the user's, even when they are
#: broken - a corrupt file is evidence, and a file that fails to decode in this
#: build may decode in the next one.
DROPPED_FOLDER_NAME = "dropped"


def drop_unreadable_audio(directory: str, decoder: Any = None, move_aside: bool = True) -> list:
    """Find the audio files in *directory* that cannot be decoded.

    A single corrupt file used to leave the whole pack installed but silent,
    with nothing said to the user.  Each file is tried on its own here and the
    names that failed are returned, so the caller can say how many there were.

    ``move_aside`` decides whether a failing file is also moved into a
    ``dropped`` folder inside the theme (keeping the sub-folder it came from).
    It stays True for a theme that is already installed: cleaning up a theme
    the user asked to clean up is the point.  A freshly installed or imported
    package passes False, because installing a package must hand the user the
    theme exactly as they imported it: their files are not moved, renamed or
    hidden behind their back, and a file this build cannot decode may decode
    in the next one.
    """
    from .utils import decodeSoundToFloat

    decode = decoder or decodeSoundToFloat
    dropped = []
    for root, _dirs, files in os.walk(directory):
        if os.path.basename(root) == DROPPED_FOLDER_NAME:
            continue
        for name in files:
            if os.path.splitext(name)[1].lower() not in AUDIO_FILE_EXTENSIONS:
                continue
            path = os.path.join(root, name)
            try:
                if decode(path) is None:
                    raise ValueError("the decoder returned nothing")
            except Exception:
                if not move_aside:
                    # The user imported this file a moment ago: report it, keep
                    # it exactly where the package put it.
                    log.warning("AudioThemes: unreadable sound file left in place: %s", path)
                    dropped.append(name)
                    continue
                log.warning("AudioThemes: unreadable sound file moved aside: %s", path)
                target_dir = os.path.join(directory, DROPPED_FOLDER_NAME)
                relative = os.path.relpath(root, directory)
                if relative not in (".", ""):
                    target_dir = os.path.join(target_dir, relative)
                try:
                    os.makedirs(target_dir, exist_ok=True)
                    shutil.move(path, os.path.join(target_dir, name))
                except OSError:
                    log.debug("AudioThemes: could not move %s aside", path, exc_info=True)
                    continue
                dropped.append(name)
    return dropped


def safe_extract_archive(
    pack: Any,
    dest_dir: str,
    allowed_prefix: Any = None,
    skip_existing: bool = False,
    max_file_bytes: int = ARCHIVE_MAX_FILE_BYTES,
) -> int:
    """Extract pack into dest_dir, rejecting traversal and capping file size.

    With allowed_prefix, only entries under that prefix are extracted and the
    prefix is stripped (the config-import directory semantics). Returns the
    number of files written.
    """
    dest_root = os.path.abspath(dest_dir)
    prefix = None
    if allowed_prefix:
        prefix = allowed_prefix.replace("\\", "/").rstrip("/") + "/"
    written = 0
    for info in pack.infolist():
        name = info.filename
        if is_archive_junk(name):
            continue
        if not is_safe_archive_name(name):
            continue
        normalized = name.replace("\\", "/")
        if prefix is not None:
            if not normalized.startswith(prefix):
                continue
            rel = normalized[len(prefix):]
        else:
            rel = normalized
        if not rel or rel.endswith("/"):
            target = safe_archive_target(dest_root, rel) if rel else None
            if target:
                os.makedirs(target, exist_ok=True)
            continue
        target = safe_archive_target(dest_root, rel)
        if target is None or not is_within(dest_root, target):
            continue
        if skip_existing and os.path.exists(target):
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        count = 0
        try:
            with pack.open(info) as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > max_file_bytes:
                        raise ValueError(f"archive entry exceeded size limit: {info.filename!r}")
                    dst.write(chunk)
        except Exception:
            # Never leave a half-written / oversized file behind.
            try:
                os.remove(target)
            except OSError:
                log.debug("AudioThemes: could not remove the partial file %s", target, exc_info=True)
            raise
        written += 1
    return written


for state_val, state_label in getattr(controlTypes, "stateLabels", {}).items():
    theme_roles[state_val + STATE_OFFSET] = state_label

# Ensure ALL roles are in theme_roles, even if missing from roleLabels
for val, name in role_int_to_name.items():
    if val not in theme_roles:
        theme_roles[val] = name.replace("_", " ").title()

# Ensure ALL states are in theme_roles, even if missing from stateLabels
for val, name in state_int_to_name.items():
    if (val + STATE_OFFSET) not in theme_roles:
        theme_roles[val + STATE_OFFSET] = f"State: {name.replace('_', ' ').title()}"

for member in SpecialProps:
    role_int_to_name[member.value] = member.name

QUICKNAV_OFFSET = 20000
QUICKNAV_PSEUDO_ROLES = {
    QUICKNAV_OFFSET + 1: "unvisitedlink",
    QUICKNAV_OFFSET + 2: "nonheading",
    QUICKNAV_OFFSET + 3: "quote",
    QUICKNAV_OFFSET + 4: "annotation",
}
_QUICKNAV_LABELS = {
    "unvisitedlink": _("Unvisited Link"),
    "nonheading": _("Non-Heading Element"),
    "quote": _("Quotation"),
    "annotation": _("Annotation"),
}
for _qval, _qname in QUICKNAV_PSEUDO_ROLES.items():
    role_int_to_name[_qval] = _qname
    theme_roles[_qval] = _QUICKNAV_LABELS[_qname]

role_name_to_int = {v: k for k, v in role_int_to_name.items()}

# Short heading aliases: "h1".."h9" resolve to the matching heading sound, so a
# theme can ship h1.wav .. h9.wav (or heading1.wav .. heading9.wav) and have the
# sound picked up for that heading level.
for _level in range(1, 10):
    _hkey = role_name_to_int.get(f"heading{_level}")
    if _hkey is not None:
        role_name_to_int[f"h{_level}"] = _hkey

_SYSTEM_SOUND_ALIASES = {
    # Battery
    "battery": SpecialProps.sys_battery_low,
    "battery_low": SpecialProps.sys_battery_low,
    "low_battery": SpecialProps.sys_battery_low,
    "battery_critical": SpecialProps.sys_battery_critical,
    "critical_battery": SpecialProps.sys_battery_critical,
    "battery_full": SpecialProps.sys_battery_full,
    "full_battery": SpecialProps.sys_battery_full,
    "battery_charged": SpecialProps.sys_battery_full,
    # AC power
    "ac": SpecialProps.sys_ac_plug,
    "ac_power": SpecialProps.sys_ac_plug,
    "power": SpecialProps.sys_ac_plug,
    "power_plug": SpecialProps.sys_ac_plug,
    "ac_plug": SpecialProps.sys_ac_plug,
    "ac_unplug": SpecialProps.sys_ac_unplug,
    "power_unplug": SpecialProps.sys_ac_unplug,
    "ac_disconnect": SpecialProps.sys_ac_unplug,
    # USB
    "usb": SpecialProps.sys_usb_plug,
    "usb_plug": SpecialProps.sys_usb_plug,
    "usb_unplug": SpecialProps.sys_usb_unplug,
    # Storage volumes
    "volume": SpecialProps.sys_volume_plug,
    "volume_plug": SpecialProps.sys_volume_plug,
    "storage": SpecialProps.sys_volume_plug,
    "storage_mount": SpecialProps.sys_volume_plug,
    "volume_unplug": SpecialProps.sys_volume_unplug,
    "storage_unmount": SpecialProps.sys_volume_unplug,
    # Network
    "network": SpecialProps.sys_network_connect,
    "network_connect": SpecialProps.sys_network_connect,
    "online": SpecialProps.sys_network_connect,
    "network_disconnect": SpecialProps.sys_network_disconnect,
    "offline": SpecialProps.sys_network_disconnect,
    # Sleep / wake
    "wake": SpecialProps.sys_wake,
    "system_wake": SpecialProps.sys_wake,
    "sleep": SpecialProps.sys_sleep,
    "system_sleep": SpecialProps.sys_sleep,
}

# Friendly aliases for system-status sounds, so a theme can ship battery.wav,
# ac.wav, usb.wav, network.wav, ... and have them picked up.
for _alias, _target in _SYSTEM_SOUND_ALIASES.items():
    role_name_to_int.setdefault(_alias, _target.value)


def _drop_unspoken_sound_cache_entry(path: str) -> None:
    """Drop one decoded-sound cache entry so a changed file is re-decoded.

    ``UnspokenPlayer.make_sound_object`` caches by path only, so a file that was
    replaced on disk would otherwise keep playing the old samples.
    """
    # The module is bound at import time, never imported here: this runs on the
    # theme prefetch thread, and a thread that imports a submodule for the first
    # time can deadlock against the main thread's own import (Round 96).  The
    # harness purges the package between tests, which makes that first import
    # happen on this thread for real.
    try:
        with _unspoken_module.sounds_lock:
            _unspoken_module.sounds.pop(path, None)
    except Exception:
        log.debug("AudioThemes: swallowed Exception dropping the unspoken sound cache entry")


# CPython hands the GIL over every sys.getswitchinterval() seconds.  The theme
# prefetch is pure Python, so a single sound holds it for its whole decode and
# every other thread waits up to that interval.  The prefetch lowers it for its
# own run (see _start_theme_prefetch); a counter makes nested or overlapping
# prefetches safe, so the value is restored exactly once, by the last one out.
PREFETCH_SWITCH_INTERVAL = 0.001
_switch_lock = threading.Lock()

# How a background thread is created. The default is the real one, so nothing
# changes at runtime; a test replaces it to see whether a thread was asked for
# at all, which "did the process have one more thread just now" cannot answer.
_new_thread = threading.Thread
_switch_depth = 0
_switch_saved: Any = None


def _lower_switch_interval() -> None:
    """Ask CPython to switch threads more often while a prefetch runs."""
    global _switch_depth, _switch_saved
    with _switch_lock:
        if _switch_depth == 0:
            _switch_saved = None
            try:
                current = sys.getswitchinterval()
                if current > PREFETCH_SWITCH_INTERVAL:
                    _switch_saved = current
                    sys.setswitchinterval(PREFETCH_SWITCH_INTERVAL)
            except Exception:
                _switch_saved = None
        _switch_depth += 1


def _restore_switch_interval() -> None:
    """Undo _lower_switch_interval once the last prefetch has finished."""
    global _switch_depth, _switch_saved
    with _switch_lock:
        _switch_depth = max(0, _switch_depth - 1)
        if _switch_depth == 0 and _switch_saved is not None:
            try:
                sys.setswitchinterval(_switch_saved)
            except Exception:
                log.debug("AudioThemes: could not restore the thread switch interval")
            _switch_saved = None


# Roles and states a theme is expected to cover.  A theme that has no sound
# for one of them used to get a copy of an unrelated sound written into its
# folder; now the gap is only reported.
STAPLE_ROLES = (
    controlTypes.Role.LISTITEM,
    controlTypes.Role.BUTTON,
    controlTypes.Role.CHECKBOX,
    controlTypes.Role.RADIOBUTTON,
    controlTypes.Role.TREEVIEWITEM,
    controlTypes.Role.EDITABLETEXT,
    controlTypes.Role.COMBOBOX,
    controlTypes.Role.TAB,
    controlTypes.Role.SLIDER,
    controlTypes.Role.LINK,
    controlTypes.Role.HEADING,
    QUICKNAV_OFFSET + 1,
    QUICKNAV_OFFSET + 2,
    QUICKNAV_OFFSET + 3,
    QUICKNAV_OFFSET + 4,
) + tuple(
    getattr(SpecialProps, f"heading{i}") for i in range(1, 10)
) + tuple(
    getattr(SpecialProps, name) for name in (
        "sys_ac_plug", "sys_ac_unplug", "sys_battery_low", "sys_battery_critical",
        "sys_battery_full", "sys_usb_plug", "sys_usb_unplug", "sys_volume_plug",
        "sys_volume_unplug", "sys_network_connect", "sys_network_disconnect",
        "sys_wake", "sys_sleep", "document_saved", "notify", "loaded",
    )
) + tuple(
    role
    for role in (
        getattr(controlTypes.Role, name, None)
        for name in ("TOGGLEBUTTON", "MENUBUTTON", "SPLITBUTTON",
                     "DROPDOWNBUTTON", "DROPDOWNBUTTONGRID")
    )
    if role is not None
)


# The roles a theme must cover for navigation to sound right.  Only these are
# spoken when they are missing: the optional system-status sounds in
# STAPLE_ROLES are logged, but a theme is allowed not to ship them.
CORE_ROLES = (
    controlTypes.Role.LISTITEM,
    controlTypes.Role.BUTTON,
    controlTypes.Role.CHECKBOX,
    controlTypes.Role.RADIOBUTTON,
    controlTypes.Role.TREEVIEWITEM,
    controlTypes.Role.EDITABLETEXT,
    controlTypes.Role.COMBOBOX,
    controlTypes.Role.TAB,
    controlTypes.Role.SLIDER,
    controlTypes.Role.LINK,
    controlTypes.Role.HEADING,
)


def missing_core_roles(loaded_roles: Any) -> list[Any]:
    """Core roles that have no sound in ``loaded_roles``.

    A role whose file the decoder refused is stored as None (see
    scan_theme_sounds), and it has no sound just as surely as an absent one.
    """
    loaded = loaded_roles or ()
    getter = getattr(loaded, "get", None)
    return [
        role for role in CORE_ROLES
        if role not in loaded or (getter is not None and getter(role) is None)
    ]


# A role with no sound of its own borrows its family's sound, so switching
# "Play a sound for every role inside documents and web pages" on does not
# leave 136 of NVDA's roles silent.  Only roles that really are the same kind
# of control share a family; structure (static text, tables, regions, groups,
# separators, progress bars) has no family and stays silent, and its count is
# reported with the other theme gaps.  Values are the role name whose sound is
# borrowed, and every borrowed name is one the shipped theme provides.
ROLE_FAMILIES = {
    "togglebutton": "button",
    "dropdownbutton": "button",
    "menubutton": "button",
    "dropdownbuttongrid": "button",
    "checkmenuitem": "checkbox",
    "switch": "checkbox",
    "radiomenuitem": "radiobutton",
    "droplist": "combobox",
    "richedit": "editabletext",
    "passwordedit": "editabletext",
    "hotkeyfield": "editabletext",
    "ipaddress": "editabletext",
    "dataitem": "listitem",
    "headeritem": "listitem",
    "treeviewbutton": "treeviewitem",
    "spinbutton": "slider",
    "dial": "slider",
    "grip": "slider",
    "scrollbar": "slider",
    "graphic": "icon",
    "figure": "icon",
    "imagemap": "icon",
    "page": "tab",
}


def role_family_sound(sounds: Any, role: Any) -> Any:
    """The sound a role borrows from its family, or None.

    ``role`` is the role's integer value.  A theme that ships its own sound for
    the family member wins; a theme that ships nothing for the family leaves the
    role silent, exactly as before.
    """
    try:
        name = role_int_to_name.get(role)
        if not isinstance(name, str):
            return None
        family = ROLE_FAMILIES.get(name.lower())
        if family is None:
            return None
        family_role = role_name_to_int.get(family)
        if family_role is None:
            return None
        return sounds.get(family_role)
    except Exception:
        return None


def role_display_name(role: Any) -> Any:
    """Human name for a role or state key, used in reports."""
    return theme_roles.get(role) or role_int_to_name.get(role) or str(role)


# Spellings of official NVDA role and state names that themes in the wild use.
# A file named after one of these is the sound for the official name, but the
# official spelling always wins when a theme ships both: the official table is
# consulted first here, and scan_theme_sounds() keeps an official file over an
# alias file for the same role.
_THEME_FILE_ALIASES = {
    "halfpressed": "half_pressed",
    "invalidentry": "invalid_entry",
    "invisibled": "invisible",
    "expended": "expanded",
    "tablecoulmnheader": "tablecolumnheader",
    "tableraw": "tablerow",
    "edit_text": "editabletext",
}

# Alias names already reported, so a theme load says it once instead of on
# every scan (the settings dialog scans too).
_reported_theme_aliases: set = set()

# Bundled theme files that are deliberately not role sounds.  "activity" ships
# in sounds/roles and maps to no NVDA role; it is kept because it may be used
# again, and excluded from the "file matches no role" report so a clean theme
# does not look broken.
_UNMATCHED_FILE_ALLOWLIST = frozenset({"activity"})


def _theme_file_role_detail(filepath: str, supported: Any = None) -> tuple:
    """(role, alias) for a theme audio file, or (None, None) when it is not one.

    ``alias`` is the alias-table name the file matched, or None when the file
    carries an official role or state name. The official name is always tried
    first, so an alias can never take a role away from its official spelling.
    """
    if supported is None:
        supported = SUPPORTED_FILE_TYPES
    filename = os.path.split(filepath)[-1]
    fnrole, ext = os.path.splitext(filename)
    if not os.path.isfile(filepath) or ext[1:].lower() not in supported:
        return (None, None)
    try:
        return (int(fnrole), None)
    except ValueError:
        log.debug("AudioThemes: swallowed ValueError in handler.theme_file_role")
    name = fnrole.lower()
    key = role_name_to_int.get(name)
    if key is not None:
        return (key, None)
    # Check if it's a state name
    state_key = state_name_to_int.get(name)
    if state_key is not None:
        return (state_key + STATE_OFFSET, None)
    alias = _THEME_FILE_ALIASES.get(name)
    if alias is not None:
        key = role_name_to_int.get(alias)
        if key is None:
            state_key = state_name_to_int.get(alias)
            if state_key is not None:
                key = state_key + STATE_OFFSET
        if key is not None:
            if name not in _reported_theme_aliases:
                _reported_theme_aliases.add(name)
                log.info(
                    "AudioThemes: theme file %r matched the official name %r through the alias table",
                    filename,
                    alias,
                )
            return (key, name)
    return (None, None)


def theme_file_role(filepath: str, supported: Any = None) -> Any:
    """The role a theme audio file represents, or None when it is not one.

    ``supported`` is the set of extensions this build can actually decode, so
    a file whose format needs FFmpeg is not mistaken for a usable sound.
    """
    return _theme_file_role_detail(filepath, supported)[0]


def missing_staple_roles(loaded_roles: Any) -> list[Any]:
    """Staple roles that have no sound in ``loaded_roles`` (None counts)."""
    loaded = loaded_roles or ()
    getter = getattr(loaded, "get", None)
    return [
        role for role in STAPLE_ROLES
        if role not in loaded or (getter is not None and getter(role) is None)
    ]


class _LazySound(dict):
    """A theme sound that is decoded the first time it is read.

    The folder scan already knows every role and its file without opening one,
    so a theme can be loaded without decoding 86 files on NVDA's main thread.
    The first read (a play, or the background prefetch) decodes it; after that
    this is an ordinary sound dict, and the rest of the add-on never has to know
    the difference.
    """

    __slots__ = ("_path", "_player", "_role", "_lock", "_ready", "_failed", "_on_failure")

    def __init__(
        self, path: str, player: Any, role: Any = None, on_failure: Any = None
    ) -> None:
        super().__init__()
        self._path = path
        self._player = player
        self._role = role
        self._on_failure = on_failure
        self._lock = threading.Lock()
        self._ready = False
        self._failed = False
        dict.__setitem__(self, "path", path)

    @property
    def failed(self) -> bool:
        """True once the file was found undecodable.

        Reading it never decodes: a sound that has not been touched yet is not
        a failure, it is just not decoded yet.
        """
        return self._failed

    def materialise(self) -> Any:
        """Decode now (idempotent, thread-safe) and return self."""
        if self._ready:
            return self
        with self._lock:
            if self._ready:
                return self
            sound = None
            try:
                sound = self._player.make_sound_object(self._path)
            except Exception:
                log.warning(
                    "AudioThemes: failed to load sound for role %r: %s",
                    self._role, self._path, exc_info=True,
                )
            if sound:
                for key, value in sound.items():
                    dict.__setitem__(self, key, value)
                # make_sound_object also keeps this same dict in the module-level
                # decoded cache.  This object is what the theme plays from, so
                # the second reference is dropped: one buffer, not two.
                _drop_unspoken_sound_cache_entry(self._path)
            else:
                # The decoder refused the file.  This stays marked for good: a
                # corrupt or truncated file would fail identically on every
                # retry, and retrying on each read would turn one bad file into
                # a decode attempt per navigation event.  The role is dropped
                # from the theme's sound map so the fallback chain still works,
                # and the theme reports the file the way an eager load does.
                self._failed = True
                callback = self._on_failure
                if callback is not None:
                    try:
                        callback(self._role, os.path.basename(self._path))
                    except Exception:
                        log.debug(
                            "AudioThemes: swallowed Exception reporting an "
                            "undecodable theme sound"
                        )
            self._ready = True
        return self

    # -- dict interface: reading anything means decoding -------------------
    def get(self, key: Any, default: Any = None) -> Any:
        self.materialise()
        return dict.get(self, key, default)

    def __getitem__(self, key: Any) -> Any:
        self.materialise()
        return dict.__getitem__(self, key)

    def __setitem__(self, key: Any, value: Any) -> None:
        self.materialise()
        dict.__setitem__(self, key, value)

    def values(self) -> Any:
        self.materialise()
        return dict.values(self)

    def items(self) -> Any:
        self.materialise()
        return dict.items(self)

    def copy(self) -> Any:
        self.materialise()
        return dict.copy(self)

    def __repr__(self) -> str:
        return "<theme sound %r%s>" % (
            self._path, "" if self._ready else ", not decoded yet",
        )


def scan_theme_sounds(
    directory: str,
    player: Any,
    supported: Any = None,
    previous: Any = None,
    drop_cache: Any = None,
    lazy: bool = False,
) -> Any:
    """Read a theme folder into sound objects without ever writing to it.

    Returns a dict with ``sounds`` (role -> sound object), ``loaded``
    (path -> (signature, sound object)), ``available`` (lower-case file
    names), ``missing`` (staple roles with no sound), ``unsupported``
    (file name, extension) for files whose format this build cannot play,
    ``unreadable`` for supported files a decoder refused, ``unmatched`` for
    playable files that map to no role, and ``shadowed`` for (ignored, used)
    pairs when a role has more than one file: the newest one is used and the
    older one is only reported, never deleted or renamed.
    """
    if supported is None:
        supported = SUPPORTED_FILE_TYPES
    previous = previous or {}
    result: dict[str, Any] = {
        "sounds": {},
        "loaded": {},
        "available": set(),
        "missing": [],
        "missing_core": [],
        "unsupported": [],
        "unreadable": [],
        "missing_decoders": [],
        "unmatched": [],
        "shadowed": [],
    }
    try:
        entries = sorted(os.listdir(directory))
    except OSError:
        return result
    sounds = result["sounds"]

    def _lazy_sound_failed(role: Any, name: Any) -> None:
        """Record a lazy sound the decoder refused, and report it once.

        The role is set to None rather than deleted: the theme's sound map is
        read from the main thread while this runs on the prefetch thread, and
        deleting a key can break an iteration in progress.  None reads as "no
        sound" everywhere the fallback chain looks, which is what an eager load
        produced for the same file.
        """
        sounds[role] = None
        if name not in result["unreadable"]:
            result["unreadable"].append(name)
        log.warning(
            "AudioThemes: theme audio file could not be decoded: %s", name
        )

    # Resolve every file name once, before decoding anything: a theme may ship
    # both editabletext.ogg and edit_text.ogg, and the official spelling must
    # win whatever the alphabetical order says.
    resolved: dict[str, Any] = {}
    official_roles = set()
    for filename in entries:
        path = os.path.join(directory, filename)
        if not os.path.isfile(path):
            continue
        try:
            role, alias = _theme_file_role_detail(path, supported)
        except Exception:
            # A corrupt file can raise while its name is being read (a decoder
            # sniffing a header it cannot parse).  That file belongs in the
            # theme's gap report, not in a traceback: the theme would otherwise
            # play without it and say nothing.
            log.warning(
                "AudioThemes: theme audio file could not be read: %s", filename,
                exc_info=True,
            )
            if filename not in result["unreadable"]:
                result["unreadable"].append(filename)
            continue
        resolved[filename] = (role, alias)
        if role is not None and alias is None:
            official_roles.add(role)
    # One role can have more than one file: button.ogg next to a newer
    # button.wav that replaced it.  The newest file is the one the user meant,
    # so it is the one decoded; the older one is reported, never deleted or
    # renamed.  Decoding only the winner also skips the work the old
    # last-name-wins loop spent on the file nobody hears.
    candidates: dict[Any, list[tuple[int, str, str, Any]]] = {}
    for filename in entries:
        result["available"].add(filename.lower())
        path = os.path.join(directory, filename)
        if filename not in resolved:
            continue
        rep_role, alias = resolved[filename]
        if rep_role is not None:
            if alias is not None and rep_role in official_roles:
                # An official file for this role is in the folder: the alias is
                # the same sound under a different spelling, so it is not
                # decoded and does not replace it.
                continue
            try:
                stat_result = os.stat(path)
                signature = (stat_result.st_mtime_ns, stat_result.st_size)
                modified = stat_result.st_mtime_ns
            except OSError:
                signature = None
                modified = -1
            candidates.setdefault(rep_role, []).append(
                (modified, filename, path, signature)
            )
            continue
        ext = os.path.splitext(filename)[1].lstrip(".").lower()
        if ext in SUPPORTED_FILE_TYPES and ext not in supported:
            result["unsupported"].append((filename, ext))
        elif ext in supported:
            if os.path.splitext(filename)[0].lower() in _UNMATCHED_FILE_ALLOWLIST:
                # Shipped with the theme, deliberately not a role sound.  Kept
                # (it may come back into use), and never reported as a file
                # that maps to nothing on every scan.
                log.debug(
                    "AudioThemes: %s is a bundled sound with no role; kept and not reported",
                    filename,
                )
            else:
                result["unmatched"].append(filename)
    for rep_role, files in candidates.items():
        # Newest first; the name breaks a tie so the choice is stable.
        files.sort(key=lambda item: (-item[0], item[1]))
        _modified, used_name, path, signature = files[0]
        for ignored in files[1:]:
            result["shadowed"].append((ignored[1], used_name))
        sound_obj = None
        if signature is not None:
            cached = previous.get(path)
            if cached is not None:
                if cached[0] == signature:
                    sound_obj = cached[1]
                elif drop_cache is not None:
                    # The file changed on disk: the shared module-level decode
                    # cache still holds the old samples for this path, so drop
                    # that entry.
                    drop_cache(path)
        if sound_obj is None:
            if lazy:
                # Nothing is decoded here: the sound decodes on first read (see
                # _LazySound), which is what keeps a theme load off the decode
                # path when it runs on NVDA's main thread.
                sound_obj = _LazySound(
                    path, player, rep_role, on_failure=_lazy_sound_failed
                )
            else:
                try:
                    sound_obj = player.make_sound_object(path)
                except Exception:
                    sound_obj = None
                    log.warning(
                        f"AudioThemes: failed to load sound for role {rep_role}: {path}"
                    )
        if sound_obj is not None:
            sounds[rep_role] = sound_obj
            if signature is not None:
                result["loaded"][path] = (signature, sound_obj)
        else:
            result["unreadable"].append(used_name)
    result["missing"] = missing_staple_roles(sounds)
    result["missing_core"] = missing_core_roles(sounds)
    # Which of the files that failed belong to a format whose native decoder is
    # not available at all: that is one problem for the theme, not one per file.
    # The lookups go through globals() because this function is also compiled on
    # its own by the test harness (support.load_parts), where the module's other
    # names are not present.
    formats = globals().get("NATIVE_DECODER_FORMATS") or ()
    available = globals().get("native_decoder_available")
    counts: dict[str, int] = {}
    if available is not None:
        for entry in result["unreadable"]:
            name = entry[0] if isinstance(entry, (tuple, list)) else entry
            ext = os.path.splitext(str(name))[1].lstrip(".").lower()
            if ext not in formats:
                continue
            try:
                if available(ext):
                    continue
            except Exception:
                continue
            counts[ext] = counts.get(ext, 0) + 1
    result["missing_decoders"] = sorted(counts.items())
    return result


#: Human names for the native decoders, used in the one sentence a missing
#: decoder produces.
DECODER_DISPLAY_NAMES = {
    "ogg": "Ogg Vorbis",
    "mp3": "MP3",
    "flac": "FLAC",
    "wav": "WAV",
}


def missing_decoders_in(unreadable: Any) -> list:
    """[(extension, file count)] for files whose native decoder is not available.

    A library that failed to load fails every file of its format, so the theme
    has one problem - "the Ogg decoder is not there" - and not eighty-three
    problems.  The count is kept so the sentence can say how much is missing.
    """
    counts: dict[str, int] = {}
    for entry in unreadable or ():
        name = entry[0] if isinstance(entry, (tuple, list)) else entry
        ext = os.path.splitext(str(name))[1].lstrip(".").lower()
        if ext not in NATIVE_DECODER_FORMATS:
            continue
        if native_decoder_available(ext):
            continue
        counts[ext] = counts.get(ext, 0) + 1
    return sorted(counts.items())


def missing_decoders_message(theme_name: str, missing_decoders: Any, limit: int = 5) -> str:
    """User-facing sentence about sound formats this build cannot decode, or ''."""
    if not missing_decoders:
        return ""
    names = [
        _("{count} {format} files").format(
            count=count, format=DECODER_DISPLAY_NAMES.get(ext, ext.upper())
        )
        for ext, count in missing_decoders[:limit]
    ]
    return _(
        "Audio theme {name}: the decoder for {formats} is not available, so those files are skipped. Reinstall the add-on, or enable FFmpeg in the Audio Themes settings."
    ).format(name=theme_name, formats=", ".join(names))


def _join_names(names: Any, limit: int) -> str:
    """Join up to ``limit`` names, then say how many were left out."""
    shown = [str(name) for name in list(names)[:limit]]
    remaining = len(names) - len(shown)
    text = ", ".join(shown)
    if remaining > 0:
        text = f"{text}, " + _("and {count} more").format(count=remaining)
    return text


def missing_roles_message(theme_name: str, missing_roles: Any, limit: int = 5) -> str:
    """User-facing sentence about roles a theme has no sound for, or ''."""
    if not missing_roles:
        return ""
    return _(
        "Audio theme {name}: {count} roles have no sound ({roles})."
    ).format(
        name=theme_name,
        count=len(missing_roles),
        roles=_join_names([role_display_name(role) for role in missing_roles], limit),
    )


def unsupported_formats_message(theme_name: str, unsupported: Any, limit: int = 5) -> str:
    """User-facing sentence about sound files this build cannot play, or ''."""
    if not unsupported:
        return ""
    names = [entry[0] if isinstance(entry, (tuple, list)) else entry for entry in unsupported]
    return _(
        "Audio theme {name}: {count} sound files use a format this build cannot play ({files}). Enable FFmpeg in the Audio Themes settings or convert them."
    ).format(
        name=theme_name,
        count=len(names),
        files=_join_names(names, limit),
    )


def unreadable_files_message(theme_name: str, unreadable: Any, limit: int = 5) -> str:
    """User-facing sentence about sound files this build could not decode, or ''."""
    if not unreadable:
        return ""
    names = [
        entry[0] if isinstance(entry, (tuple, list)) else entry
        for entry in unreadable
    ]
    return _(
        "Audio theme {name}: {count} sound files could not be decoded and are skipped ({files})."
    ).format(
        name=theme_name,
        count=len(names),
        files=_join_names(names, limit),
    )


def pick_typing_sound(sources: Any, vk_code: Any = None) -> str | None:
    """Pick the typing sound file to play from ordered (folder, cache) pairs.

    ``sources`` is a list of ``(directory, {"files": [...], "valid_choices":
    [...]})`` in priority order.  A special key (enter, backspace, ...) plays
    the matching file from the first folder that has one, so the "mix" mode can
    take the theme's own key sound and fall back to the pack.  Any other key
    plays a random non-special file from the first folder that has one.
    Returns the absolute path, or None when no folder has a sound.
    """
    expected_stem = _SPECIAL_VK_FILE_MAP.get(vk_code) if vk_code is not None else None
    if expected_stem:
        for directory, cache in sources:
            for name in cache.get("files") or ():
                if os.path.splitext(name)[0].lower() == expected_stem:
                    return os.path.join(directory, name)
    for directory, cache in sources:
        choices = cache.get("valid_choices") or cache.get("files") or ()
        if choices:
            return os.path.join(directory, random.choice(choices))
    return None


def active_theme_after_removal(
    active_folder: Any, removed_folder: Any, remaining_folders: Any
) -> Any:
    """Theme folder that should be active after a theme folder was deleted.

    Deleting a theme that is not the active one must not change the active
    theme.  When the active theme itself was deleted the Default theme is
    preferred, then the first remaining theme.
    """
    remaining = [
        folder for folder in remaining_folders if folder and folder != removed_folder
    ]
    if not remaining:
        return ""
    if removed_folder != active_folder and active_folder in remaining:
        return active_folder
    if "Default" in remaining:
        return "Default"
    return remaining[0]


def announce_theme_sound_gaps(theme: Any) -> None:
    """Speak a theme's missing / unplayable sounds, once per change.

    load() also runs from worker threads (the deferred migration), where
    speaking directly is unsafe, so the report is posted through wx.
    """
    result = getattr(theme, "_scan_result", None)
    if result is not None:
        try:
            theme.refresh_gap_message(result)
        except Exception:
            log.debug("AudioThemes: could not rebuild the theme gap report")
    message = getattr(theme, "gap_message", "")
    if not message:
        return
    if getattr(theme, "_reported_gap_message", None) == message:
        return
    theme._reported_gap_message = message
    try:
        import ui
        import wx
    except ImportError:
        log.debug("AudioThemes: ui is not available for the theme sound report", exc_info=True)
        return
    try:
        wx.CallAfter(ui.message, message)
    except Exception:
        log.debug("AudioThemes: could not post the theme sound report", exc_info=True)


# One level for the heavy audio processing, above the individual options.
# Light is the default: the lightest thing that still sounds right.  The strong
# settings stay available, and the individual options stay editable after a
# level is applied - the level is a preset, not a lock.
QUALITY_LEVELS = ("light", "medium", "full")

# audio3d lives in the audiothemes section, the rest in unspoken.
QUALITY_LEVEL_PRESETS: dict[str, dict[str, Any]] = {
    "light": {
        "audio3d": False,
        "Reverb": False,
        "SmartVolume": False,
        "SmoothEnvelope": False,
        "NoiseGate": False,
        "BassBoost": False,
        "TrimSilence": False,
    },
    "medium": {
        "audio3d": False,
        "Reverb": False,
        "SmartVolume": True,
        "SmoothEnvelope": True,
        "NoiseGate": False,
        "BassBoost": False,
        "TrimSilence": True,
    },
    "full": {
        "audio3d": True,
        "Reverb": True,
        "SmartVolume": True,
        "SmoothEnvelope": True,
        "NoiseGate": True,
        "BassBoost": True,
        "TrimSilence": True,
    },
}

# Keys that live in the unspoken section rather than the audiothemes one.
QUALITY_UNSPOKEN_KEYS = frozenset(
    key for preset in QUALITY_LEVEL_PRESETS.values() for key in preset if key != "audio3d"
)


def apply_quality_level(level: Any, audio_conf: Any, unspoken_conf: Any) -> list:
    """Write one quality level's switches into the configuration.

    Returns the keys it changed, so a caller can say what happened.  Only the
    keys in the preset are touched; every other option keeps its value.
    """
    preset = QUALITY_LEVEL_PRESETS.get(str(level).strip().lower())
    if preset is None:
        return []
    changed = []
    for key, value in preset.items():
        target = unspoken_conf if key in QUALITY_UNSPOKEN_KEYS else audio_conf
        if target is None:
            continue
        try:
            if target.get(key) != value:
                target[key] = value
                changed.append(key)
        except Exception:
            log.debug("AudioThemes: could not set %s for the quality level", key)
    return changed


def _theme_folder_stat(directory: Any) -> Any:
    """``(mtime_ns, size, entries)`` of a folder, or None: one stat and one read.

    Adding, deleting or renaming a file inside the folder changes the entry
    count, and on most file systems the folder's own timestamp too; replacing a
    file in place changes neither, which is why the folder watch still runs the
    full listing now and then (see theme_folder_changed).

    The entry count is part of the signature because the folder's timestamp is
    not reliable everywhere: on NTFS the directory times are cached by the file
    system and a file added to a folder can leave them unchanged, so a cheap
    check built on the stat alone reported "nothing changed" for every addition
    on Windows and the watch never noticed a new theme sound.
    """
    try:
        with os.scandir(directory) as entries:
            count = sum(1 for _entry in entries)
    except OSError:
        return None
    try:
        stat_result = os.stat(directory)
    except OSError:
        return None
    return (stat_result.st_mtime_ns, stat_result.st_size, count)


# The themes folder's own stat at the last listing: a theme folder copied in by
# hand (or restored from a backup) invalidates the installed-themes cache.
_last_themes_dir_stat: Any = None
# The folder's own stat at the last full listing, and when that listing ran.
_last_theme_folder_stat: Any = None
_last_theme_full_check = 0.0
# A file replaced in place does not change the folder's own timestamp, so the
# full listing still runs this often even when the cheap check says nothing
# changed.  Adding, deleting and renaming are caught on every call.
#
# Left at 3 seconds on purpose, not by oversight: a test pins the full check to
# within five seconds because a file replaced in place is invisible to the cheap
# check, and on Windows the listing is one directory read (os.scandir, whose
# entries carry their own stat) rather than one syscall per file - so the cost
# that a performance report measures on another platform is not the cost a user
# pays.  Making the interval longer buys nothing that is worth losing the
# in-place edit.
THEME_FOLDER_FULL_CHECK_INTERVAL = 3.0


def folder_file_signatures(directory: Any) -> Any:
    """{filename: (mtime_ns, size)} for the files in a folder, in one read.

    One ``os.scandir`` reads the whole directory: on Windows the entry already
    carries the times and size, so this costs one directory read however many
    sounds a theme has.  ``None`` means the folder could not be read at all.
    """
    signatures: dict[str, Any] = {}
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                try:
                    if not entry.is_file():
                        continue
                    stat_result = entry.stat()
                except OSError:
                    continue
                signatures[entry.name] = (stat_result.st_mtime_ns, stat_result.st_size)
    except OSError:
        return None
    return signatures


@dataclass(order=True)
class AudioTheme:
    name: str
    directory: str
    author: str
    summary: str
    is_active: bool = False
    sounds: dict = field(default_factory=dict)
    available_files: set = field(default_factory=set)
    # What the last load() could not play.  Reported to the user instead of
    # writing a replacement sound into the theme folder.
    missing_roles: list = field(default_factory=list, repr=False, compare=False)
    unsupported_files: list = field(default_factory=list, repr=False, compare=False)
    unreadable_files: list = field(default_factory=list, repr=False, compare=False)
    gap_message: str = field(default="", repr=False, compare=False)
    # {path: ((mtime_ns, size), sound_object)} from the last load(), used to
    # reuse already-decoded sounds instead of re-decoding every file on every
    # settings save.  Not part of equality/ordering.
    _loaded_sounds: dict = field(default_factory=dict, repr=False, compare=False)
    # Audio-settings signature that _loaded_sounds was built with.  A sound
    # object carries processed samples, so it may only be reused while the
    # audio-processing settings are unchanged.
    _loaded_audio_sig: object = field(default=None, repr=False, compare=False)
    # The folder as it was when load() last ran (see folder_file_signatures).
    # The folder watch compares it with the folder now: equal means nothing to
    # do, different means a sound was added, deleted or replaced.
    folder_signature: object = field(default=None, repr=False, compare=False)
    # Whether the last load() found a different set of sounds than the one
    # before it.  The handler drops the player's processed-audio caches when
    # this is True, because those are keyed by file path.
    last_load_changed: bool = field(default=False, repr=False, compare=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    @property
    def info_file_path(self) -> str:
        return os.path.join(self.directory, INFO_FILE_NAME)

    @property
    def folder(self) -> str:
        return os.path.split(self.directory)[-1]

    def exists(self) -> bool:
        return os.path.isdir(self.directory)

    def todict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "author": self.author,
            "summary": self.summary
        }

    def load(self, player: Any, reuse: bool = False, audio_sig: Any = None, lazy: bool = False) -> None:
        """Scan the theme folder and build ``self.sounds``.

        ``reuse=True`` reuses sound objects that were already decoded and whose
        file signature ``(mtime_ns, size)`` is unchanged, so a settings save no
        longer re-decodes every file in the theme.  ``audio_sig`` is the
        audio-processing settings signature; reuse is skipped when it differs
        from the one the cached sounds were built with, because the decoded data
        carries the processed samples.

        The folder is only read: a role with no sound is reported through
        ``self.missing_roles`` instead of being filled with a copy of another
        sound.

        ``lazy=True`` scans without decoding: every role gets a _LazySound that
        decodes on first read.  The handler uses it for the theme it loads at
        startup, so NVDA's main thread never waits for 86 decodes; the prefetch
        thread then decodes them in the background (see
        AudioThemesHandler._start_theme_prefetch).
        """
        with self._lock:
            if hasattr(self, 'available_files'):
                self.available_files.clear()
            else:
                self.available_files = set()
            previous = {}
            if reuse and self._loaded_audio_sig == audio_sig:
                previous = dict(self._loaded_sounds)
        if not os.path.isdir(self.directory):
            # The folder is gone (the user deleted or moved the theme): its
            # sounds must stop, not keep playing from the last scan.
            with self._lock:
                changed = bool(self.sounds) or bool(previous)
                self.sounds = {}
                self._loaded_sounds = {}
                self._loaded_audio_sig = audio_sig
                self.folder_signature = None
                self.last_load_changed = changed
            return
        result = scan_theme_sounds(
            self.directory,
            player,
            supported=get_active_file_types(),
            previous=previous,
            drop_cache=_drop_unspoken_sound_cache_entry,
            lazy=lazy,
        )
        self.report_theme_sound_gaps(result)
        new_signatures = {path: entry[0] for path, entry in result["loaded"].items()}
        old_signatures = {path: entry[0] for path, entry in previous.items()}
        folder_now = folder_file_signatures(self.directory)
        with self._lock:
            self.sounds = result["sounds"]
            self.available_files = result["available"]
            self._loaded_sounds = result["loaded"]
            self._loaded_audio_sig = audio_sig
            self.missing_roles = result["missing"]
            self.unsupported_files = result["unsupported"]
            self.unreadable_files = result["unreadable"]
            # Kept so a sound that fails to decode later can still be spoken
            # about (see refresh_gap_message and announce_theme_sound_gaps).
            self._scan_result = result
            self.folder_signature = folder_now
            self.last_load_changed = new_signatures != old_signatures

    def folder_signature_now(self) -> Any:
        """The folder as it is on disk right now (see folder_file_signatures)."""
        return folder_file_signatures(self.directory)

    def report_theme_sound_gaps(self, result: Any) -> None:
        """Record and log what this theme cannot play (see load())."""
        # A user's log carried about sixty WARNING lines in four seconds: four
        # lines per theme load, and the theme was loaded fifteen times.  The
        # same gap is logged once per theme state now.
        fingerprint = (
            self.folder,
            tuple(sorted(result.get("unmatched") or ())),
            tuple(sorted(result.get("unreadable") or ())),
            tuple(sorted(result.get("shadowed") or ())),
            tuple(result.get("missing") or ()),
            tuple(sorted(name for name, _ext in (result.get("unsupported") or ()))),
        )
        # getattr: a theme built directly (by a test, or by the studio's
        # preview) never went through the handler that seeds this.
        if fingerprint == getattr(self, "_gap_fingerprint", None):
            return
        self._gap_fingerprint = fingerprint
        if result["unmatched"]:
            log.warning(
                "AudioThemes: theme audio files that match no sound key (ignored): "
                + ", ".join(sorted(result["unmatched"]))
            )
        if result["unreadable"]:
            log.warning(
                "AudioThemes: theme audio files that could not be decoded: "
                + ", ".join(sorted(result["unreadable"]))
            )
        if result.get("shadowed"):
            # Two files for one role: the newest plays.  Reported, never
            # deleted - the older file may be the user's own recording.
            log.warning(
                "AudioThemes: theme %s has more than one file for %d sounds; "
                "the newest of each plays and the older one is ignored: %s"
                % (
                    self.folder,
                    len(result["shadowed"]),
                    ", ".join("%s (using %s)" % (ignored, used) for ignored, used in result["shadowed"]),
                )
            )
        # Spoken: the roles that shape navigation, plus any file this build
        # cannot play and any file it could not decode.  Every gap, including
        # the optional system sounds, is in the log.
        missing_decoders = result.get("missing_decoders") or []
        # Files whose decoder is missing are one sentence, not one name each.
        decoder_message = globals().get("missing_decoders_message")
        unreadable = [
            entry
            for entry in (result.get("unreadable") or ())
            if os.path.splitext(
                str(entry[0] if isinstance(entry, (tuple, list)) else entry)
            )[1].lstrip(".").lower() not in {ext for ext, _count in missing_decoders}
        ]
        messages = [
            missing_roles_message(self.name, result["missing_core"]),
            decoder_message(self.name, missing_decoders) if decoder_message else "",
            unsupported_formats_message(self.name, result["unsupported"]),
            unreadable_files_message(self.name, unreadable),
        ]
        if result["missing"]:
            # A short summary, not a wall of role names: this line is read by a
            # human looking at a log, and the full list is the theme's own report.
            shown = [role_display_name(role) for role in result["missing"][:5]]
            more = len(result["missing"]) - len(shown)
            log.warning(
                "AudioThemes: theme %s has no sound for %d roles%s"
                % (
                    self.folder,
                    len(result["missing"]),
                    (": " + ", ".join(shown) + (", and %d more" % more if more > 0 else ""))
                    if shown
                    else "",
                )
            )
        if result["unsupported"]:
            log.warning(
                "AudioThemes: theme %s has %d files in a format this build cannot "
                "play (enable FFmpeg or convert them): %s"
                % (
                    self.folder,
                    len(result["unsupported"]),
                    ", ".join(name for name, _ext in result["unsupported"]),
                )
            )
        self.gap_message = " ".join(message for message in messages if message)

    def refresh_gap_message(self, result: Any) -> None:
        """Rebuild the spoken report from a scan that has since changed.

        A lazily loaded sound is decoded long after load() returned, so a file
        it cannot read is discovered late.  This rebuilds the sentence the
        user hears without repeating any of the logging.
        """
        missing_decoders = result.get("missing_decoders") or []
        decoder_message = globals().get("missing_decoders_message")
        unreadable = [
            entry
            for entry in (result.get("unreadable") or ())
            if os.path.splitext(
                str(entry[0] if isinstance(entry, (tuple, list)) else entry)
            )[1].lstrip(".").lower() not in {ext for ext, _count in missing_decoders}
        ]
        messages = [
            missing_roles_message(self.name, result["missing_core"]),
            decoder_message(self.name, missing_decoders) if decoder_message else "",
            unsupported_formats_message(self.name, result["unsupported"]),
            unreadable_files_message(self.name, unreadable),
        ]
        self.gap_message = " ".join(message for message in messages if message)

    def unload(self) -> None:
        with self._lock:
            self.sounds = {}
            self._loaded_sounds = {}
            self._loaded_audio_sig = None

    def deactivate(self) -> None:
        """Deactivate this theme"""
        self.unload()
        self.is_active = False

    @staticmethod
    def is_valid_audio_file(filepath: str, supported: Any = None) -> Any:
        """Return the role that this file represent (if any) else None."""
        return theme_file_role(filepath, supported)


def migrate_theme_to_named_files(theme_directory: str) -> None:
    for filename in os.listdir(theme_directory):
        filepath = os.path.join(theme_directory, filename)
        fnrole, ext = os.path.splitext(filename)
        if not os.path.isfile(filepath) or ext[1:] not in SUPPORTED_FILE_TYPES:
            continue
        try:
            role_int = int(fnrole)
            if role_int >= STATE_OFFSET:
                state_name = state_int_to_name.get(role_int - STATE_OFFSET)
                if state_name:
                    new_filename = f"{state_name}{ext}"
                    new_filepath = os.path.join(theme_directory, new_filename)
                    if not os.path.exists(new_filepath):
                        os.rename(filepath, new_filepath)
            else:
                role_name = role_int_to_name.get(role_int)
                if role_name:
                    new_filename = f"{role_name}{ext}"
                    new_filepath = os.path.join(theme_directory, new_filename)
                    # Windows refuses a rename onto an existing file, POSIX
                    # replaces it.  Check first so both keep the user's file.
                    if not os.path.exists(new_filepath):
                        os.rename(filepath, new_filepath)
        except (ValueError, OSError):
            continue



# Conflicting add-ons found during this session.  This used to be a JSON file in
# the themes folder that was written and deleted again inside the same function;
# it is a value held in memory, so the add-on never writes a file to say what it
# found in RAM.
_pending_conflicts: list[Any] = []
_pending_shared: list[Any] = []


def _isPendingRemove(addon: Any) -> bool:
    """Return True only when the add-on is definitely marked for removal.

    ``addonHandler.Addon`` has no ``isPendingRemove`` attribute (only
    ``isPendingInstall``); ``isPendingRemove`` lives on the Add-on Store
    models in ``addonStore``. Reading it unconditionally raises
    ``AttributeError`` and silently disables the whole conflict feature.
    Probe both flags, defaulting to False.
    """
    try:
        if getattr(addon, "isPendingInstall", False):
            return True
        return bool(getattr(addon, "isPendingRemove", False))
    except Exception:
        return False


INSTALL_WARNING_FILE = os.path.join(THEMES_DIR, ".install_warning.json")


def showInstallWarning() -> None:
    """Say, once, why this installation has no sounds.

    installTasks writes the note when it cannot put the Default theme in place;
    the installer cannot speak to the user, and without this the add-on simply
    made no sound and nothing anywhere said why.
    """
    try:
        with open(INSTALL_WARNING_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception:
        return
    try:
        os.remove(INSTALL_WARNING_FILE)
    except OSError:
        log.debug("AudioThemes: could not remove the install warning", exc_info=True)
    reason = str(data.get("reason", "")) if isinstance(data, dict) else ""
    if reason == "default_theme":
        message = _(
            "Advanced Audio Themes has no sounds: the Default theme could not be "
            "copied when the add-on was installed. Add a theme in the add-on's "
            "settings, or reinstall the add-on."
        )
    else:
        message = _("Advanced Audio Themes could not finish setting up its sounds.")
    try:
        import ui

        ui.message(message)
    except Exception:
        log.debug("AudioThemes: could not speak the install warning", exc_info=True)


def showPendingConflicts() -> None:
    if config.conf["audiothemes"].get("dont_show_conflicts", False):
        return
    conflicting_ids = {
        "navSounds": "Navigation Sound Effects",
        "SentenceNav": "SentenceNav",
        "browserNav": "BrowserNav",
        "phoneticPunctuation": "Earcons and Speech Rules",
        "audiothemes": "Audio Themes (legacy)",
        "audio_themes_NG": "Audio Themes NG (legacy)",
    }
    # Share the speech functions but are not part of this add-on and work
    # alongside it in practice: named to the user as a possible conflict,
    # never offered for removal.  Their code is not in this package, so saying
    # "now included in Advanced Audio Themes" about them would be untrue.
    shared_ids = {
        "WorldVoice": "WorldVoice",
        "NVDAExtensionGlobalPlugin": "NVDAExtensionGlobalPlugin",
        "translate": "Translate",
    }
    try:
        addons = addonHandler.getAvailableAddons()
        found = [
            addon.name for addon in addons
            if addon.name in conflicting_ids and not _isPendingRemove(addon)
        ]
        _pending_conflicts[:] = found
        _pending_shared[:] = [
            addon.name for addon in addons
            if addon.name in shared_ids and not _isPendingRemove(addon)
        ]
    except Exception:
        log.exception("Failed to check for conflicting add-ons")
    found_ids = list(_pending_conflicts)
    _pending_conflicts.clear()
    shared_ids_found = list(_pending_shared)
    _pending_shared.clear()
    if not found_ids and not shared_ids_found:
        return
    display_names = [conflicting_ids.get(n, n) for n in found_ids]
    shared_names = [shared_ids.get(n, n) for n in shared_ids_found]
    import gui
    import wx
    try:
        addonHandler.initTranslation()
    except Exception:
        log.debug("AudioThemes: swallowed Exception in handler.showPendingConflicts")
    gui.mainFrame.prePopup()
    try:
        dlg = wx.Dialog(gui.mainFrame, title=_("Conflicting Add-ons"))
        dlg.Name = _("Conflicting Add-ons")
        sizer = wx.BoxSizer(wx.VERTICAL)
        conflict_list = None
        if found_ids:
            label = wx.StaticText(dlg, label=_(
                "The following add-ons are now included in Advanced Audio Themes.\n"
                "Select the ones you want to remove to prevent conflicts:"
            ))
            label.Name = _("The following add-ons are now included in Advanced Audio Themes. Select the ones you want to remove to prevent conflicts:")
            sizer.Add(label, flag=wx.ALL | wx.EXPAND, border=10)
            conflict_list = wx.ListView(dlg, style=wx.LC_REPORT | wx.LC_NO_HEADER, name=_("Conflicting add-ons"))
            conflict_list.EnableCheckBoxes(True)
            conflict_list.InsertColumn(0, _("Conflicting add-ons"), width=460)
            for display in display_names:
                idx = conflict_list.GetItemCount()
                conflict_list.InsertItem(idx, display)
            sizer.Add(conflict_list, proportion=1, flag=wx.ALL | wx.EXPAND, border=10)
        if shared_names:
            shared_label = wx.StaticText(dlg, label=_(
                "These add-ons share the same speech functions and are kept: {addons}.\n"
                "Both can still work; the NVDA log says if they do not."
            ).format(addons=", ".join(shared_names)))
            shared_label.Name = _("Add-ons sharing the speech functions")
            sizer.Add(shared_label, flag=wx.ALL | wx.EXPAND, border=10)
        dont_show = wx.CheckBox(dlg, label=_("Don't show this dialog again"))
        dont_show.Name = _("Don't show this dialog again")
        sizer.Add(dont_show, flag=wx.ALL | wx.EXPAND, border=10)
        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)
        # Only a bundled add-on can be removed from here.  When the dialog is
        # showing nothing but a warning about add-ons that are kept, there is
        # no removal button to press.
        if conflict_list is not None:
            ok_btn = wx.Button(dlg, wx.ID_OK, _("Remove selected"))
            ok_btn.Name = _("Remove selected")
            btn_sizer.Add(ok_btn, flag=wx.ALL, border=5)
        cancel_btn = wx.Button(dlg, wx.ID_CANCEL, _("Skip"))
        cancel_btn.Name = _("Skip")
        btn_sizer.Add(cancel_btn, flag=wx.ALL, border=5)
        sizer.Add(btn_sizer, flag=wx.ALIGN_CENTER | wx.ALL, border=10)
        dlg.SetSizer(sizer)
        dlg.SetSize((500, 400))
        dlg.CenterOnScreen()
        dlg.Raise()
        result = dlg.ShowModal()
        # The box is read whatever closed the dialog.  A dialog that only warns
        # has no "Remove selected" button, so the only way out of it is "Skip" -
        # and reading the box inside the ID_OK branch alone left a user who was
        # only being warned with no way to stop it coming back on every start.
        if dont_show.IsChecked():
            config.conf["audiothemes"]["dont_show_conflicts"] = True
        if result == wx.ID_OK and conflict_list is not None:
            removed = 0
            for i, name in enumerate(found_ids):
                if conflict_list.IsItemChecked(i):
                    for addon in addonHandler.getAvailableAddons():
                        if addon.name == name and not _isPendingRemove(addon):
                            addon.requestRemove()
                            removed += 1
            if removed:
                wx.MessageBox(
                    _("The selected conflicting add-ons will be removed after you restart NVDA."),
                    _("Restart Required"),
                    wx.OK | wx.ICON_INFORMATION
                )
        dlg.Destroy()
    except Exception:
        log.exception("Failed to process conflicting add-ons dialog")
    finally:
        gui.mainFrame.postPopup()


_typing_dir_cache: dict[Any, Any] = {}
_typing_dir_cache_lock = threading.Lock()

# Reasons returned by resolve_typing_sound_dirs() that the user must hear about:
# the pack they chose is not playing.
_TYPING_PACK_FALLBACK_REASONS = frozenset(
    {
        typing_pack_storage.FALLBACK_THEME,
        typing_pack_storage.FALLBACK_DEFAULT,
        typing_pack_storage.THEME_MISSING,
        typing_pack_storage.NONE,
    }
)
_is_sound_suppressed_cache = None


def spec_default_value(spec_str: Any, fallback: Any = None) -> Any:
    """The default declared in one configobj spec string, or *fallback*.

    The first-time setup guide compares the stored configuration against the
    level the user picks, and a key that nvda.ini never stored must read as the
    value the spec declares, not as False: the "Balanced" level is the shipped
    configuration, so a missing key is not a change to it.
    """
    if not isinstance(spec_str, str):
        return fallback
    kind = spec_str.split("(", 1)[0].strip()
    value = _spec_default(spec_str, kind)
    return fallback if value is None else value


def conf_bool(section: Any, key: str, default: bool = False) -> bool:
    """Read a boolean from an NVDA config section, never raising.

    The addon registers its config spec only after NVDA has already loaded
    (and validated) the config, so two hazards exist at read time:
    * a key that is not present in nvda.ini raises KeyError on a bare
      section[key] lookup, and
    * a value that did come from nvda.ini is still the raw string
      "True"/"False", because configobj never converted it (validation ran
      before this section had a spec).
    Normalising both here lets callers rely on plain truthiness.
    """
    try:
        value = section.get(key, default)
    except Exception:
        value = default
    if isinstance(value, str):
        token = value.strip().lower()
        if token in ("true", "1", "yes", "on"):
            return True
        if token in ("false", "0", "no", "off"):
            return False
        # Empty or a typo: behave as if the key were unset instead of silently
        # forcing every toggle off.
        return bool(default)
    return bool(value)


def conf_str(section: Any, key: str, default: str = "") -> str:
    """Read a string from an NVDA config section, never raising."""
    try:
        value = section.get(key, default)
    except Exception:
        return default
    if value is None:
        return default
    return value if isinstance(value, str) else str(value)


def conf_int(section: Any, key: str, default: int = 0) -> int:
    """Read an integer from an NVDA config section, never raising."""
    try:
        value = section.get(key, default)
    except Exception:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def conf_float(section: Any, key: str, default: float = 0.0) -> float:
    """Read a float from an NVDA config section, never raising.

    Replaces bare ``float(section.get(key, default))`` on the player-settings
    path, where a hand-edited nvda.ini value such as ``abc`` would otherwise
    raise ValueError and abort configure() half way through.
    """
    try:
        value = section.get(key, default)
    except Exception:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def conf_toggle(section: Any, key: str, default: bool = False) -> Any:
    """Flip a boolean flag in an NVDA config section and return its new value.

    Replaces the `enabled = not section[key]` pattern, which raised KeyError
    for keys that are not in nvda.ini yet and always evaluated to False for
    values stored as the strings "True"/"False".
    """
    new_value = not conf_bool(section, key, default)
    try:
        section[key] = new_value
    except Exception:
        log.debug("AudioThemes: swallowed Exception in conf_toggle")
    return new_value


def _spec_default(spec_str: str, kind: str) -> Any:
    """Best-effort extraction of the default declared in a configobj spec string.

    Used only when the value found in nvda.ini cannot be parsed, so that a
    hand-edited or truncated entry degrades to the documented default (which is
    what configobj's own validator would have done) instead of leaving an
    untyped value behind for the hot paths to trip over.
    """
    i = spec_str.find("default")
    if i < 0:
        return None
    j = spec_str.find("=", i)
    if j < 0:
        return None
    rest = spec_str[j + 1:].lstrip()
    if not rest:
        return None
    if rest[0] in ("'", '"'):
        k = rest.find(rest[0], 1)
        if k < 0:
            return None
        literal = rest[1:k]
    else:
        depth = 0
        out = []
        for ch in rest:
            if ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    break
                depth -= 1
            elif ch == "," and depth == 0:
                break
            out.append(ch)
        literal = "".join(out).strip()
    if kind == "boolean":
        token = literal.strip().lower()
        if token in ("true", "1", "yes", "on"):
            return True
        if token in ("false", "0", "no", "off"):
            return False
        return None
    if kind == "integer":
        try:
            return int(literal)
        except ValueError:
            return None
    if kind == "float":
        try:
            return float(literal)
        except ValueError:
            return None
    if kind == "string":
        return literal
    return None


def audio_signatures(user_config: Any, unspoken_cfg: Any) -> tuple:
    """(decode_signature, play_signature) for the two audio caches.

    * decode_signature covers the values _ensure_processed() bakes into the
      decoded samples (trim, normalise, envelope, gate, bass boost) plus whether
      caching is on at all.  Only these may drop the decoded-sound cache and make
      the theme decode again.
    * play_signature covers the values that change the processed buffer but not
      the decoded samples (reverb geometry, output mode, 3D).  A change here
      clears the player's play caches and nothing else.

    Volume and use_synth_volume appear in neither: play() applies them per call
    and the play cache is keyed by the computed volume, so a volume step no
    longer re-decodes the whole theme (86 files, ~6.7 MB) on NVDA's main thread.
    """
    decode_signature = (
        conf_bool(unspoken_cfg, "TrimSilence", False),
        conf_float(unspoken_cfg, "TrimSilenceThreshold", 0.01),
        conf_bool(unspoken_cfg, "SmartVolume", False),
        conf_bool(unspoken_cfg, "SmoothEnvelope", False),
        conf_bool(unspoken_cfg, "NoiseGate", False),
        conf_float(unspoken_cfg, "NoiseGateThreshold", 0.02),
        conf_int(unspoken_cfg, "NoiseGateAttack", 5),
        conf_int(unspoken_cfg, "NoiseGateRelease", 50),
        conf_bool(unspoken_cfg, "BassBoost", False),
        conf_float(unspoken_cfg, "BassBoostGain", 3),
        conf_float(unspoken_cfg, "BassBoostCutoff", 200),
        conf_bool(unspoken_cfg, "AudioCache", True),
    )
    play_signature = (
        conf_bool(user_config, "audio3d", False),
        conf_str(user_config, "output_mode", "stereo"),
        conf_bool(unspoken_cfg, "Reverb", False),
        conf_int(unspoken_cfg, "RoomSize", 100),
        conf_int(unspoken_cfg, "Damping", 0),
        conf_int(unspoken_cfg, "WetLevel", 0),
        conf_int(unspoken_cfg, "DryLevel", 30),
        conf_int(unspoken_cfg, "Width", 100),
    )
    return decode_signature, play_signature


def normalize_config_section(section: Any, spec: Any) -> None:
    """Coerce the raw strings held by configobj back into the declared types.

    configobj stores every scalar from nvda.ini as a string, and NVDA validates
    the config *before* addons register their specs — so an addon section is
    never run through the validator.  A key such as ``enable_audio_themes`` is
    therefore the string "True" rather than the bool True, and `not value` (any
    non-empty string is truthy) or `value >= 1` (str vs int) misbehaves or
    raises TypeError.

    This walks the spec and rewrites **only the keys that are already present**
    (so no defaults are materialised into nvda.ini on the next save) with their
    properly typed value.  It is idempotent and never raises.
    """
    try:
        items = list(spec.items())
    except Exception:
        return
    for key, spec_str in items:
        if not isinstance(spec_str, str):
            continue
        try:
            if key not in section:
                continue
            value = section[key]
        except Exception:
            continue
        if not isinstance(value, str):
            continue
        kind = spec_str.split("(", 1)[0].strip()
        coerced: Any = None
        if kind == "boolean":
            token = value.strip().lower()
            if token in ("true", "1", "yes", "on"):
                coerced = True
            elif token in ("false", "0", "no", "off"):
                coerced = False
            else:
                # Unrecognised text: leave it for conf_bool() to fall back on
                # rather than silently rewriting it to False.
                coerced = None
        elif kind == "integer":
            try:
                coerced = int(value.strip())
            except ValueError:
                coerced = None
        elif kind == "float":
            try:
                coerced = float(value.strip())
            except ValueError:
                coerced = None
        elif kind == "string":
            coerced = value
        if coerced is None:
            # Unparseable value (or a type we do not handle): fall back to the
            # default declared in the spec — what configobj's validator would
            # have done — so the key still ends up properly typed.  Only leave
            # the raw value alone when even that cannot be determined.
            coerced = _spec_default(spec_str, kind)
            if coerced is None:
                continue
        try:
            section[key] = coerced
        except Exception:
            log.debug("AudioThemes: swallowed Exception in normalize_config_section")


# Roles a user meets first (focus, navigation, lists, edit fields).  The theme
# prefetch decodes in this order, so the sounds the first key presses need are
# ready within milliseconds of the theme loading instead of after all of it.
_PREFETCH_PRIORITY = (
    "button", "listitem", "link", "editabletext", "document", "application",
    "menu", "menuitem", "checkbox", "radiobutton", "combobox", "treeviewitem",
    "tab", "statictext", "frame", "heading", "list", "treeview", "dialog",
)


class AudioThemesHandler:
    """Query and manage audio themes."""
    _installed_themes_cache = None

    def __init__(self, defer_configure: bool = False) -> None:
        """Build the handler.

        ``defer_configure`` is for the global plugin only: the configuration is
        applied one event-loop turn later instead of inside plugin init, because
        applying it loads the theme, opens the audio player and rescans the
        theme folder, all on NVDA's main thread.  Tests and any other caller get
        the synchronous behaviour they have always had.
        """
        config.conf.spec["audiothemes"] = audiothemes_config_defaults
        self.enabled = True
        self.player: Any = None  # Lazy: created on first play via _ensure_player()
        self.active_theme = None
        self._config_lock = threading.RLock()
        # Cache updated on main thread by GlobalPlugin events (avoids COM in hook)
        self._current_app_name = None
        self._current_url = None
        # Set by the global plugin's event handlers for the rules that ask for it.
        self._current_window_title: str | None = None
        # Initialize debounce state to avoid hasattr in hot paths
        self._last_typing_time = 0.0
        self._last_typing_vk = 0
        # Set while the quick-nav script runs, so the browse-mode event it
        # triggers does not double-play the quick-nav sound.
        self._suppress_nav_event = False
        self._cached_config: dict[str, Any] = {}  # populated by configure()
        self._theme_cache: dict[str, Any] = {}  # populated by configure()
        self._app_profiles_cache: dict[str, Any] = {}  # populated by configure()
        # Memoised {theme.sounds identity -> frozenset of state sound keys} for
        # the "speak states" option; AudioTheme.load() replaces .sounds wholesale.
        self._state_sound_cache: dict[str, Any] = {"sounds": None, "keys": frozenset()}
        self._frenzy_mod: Any = None  # populated by configure()
        self._utils_mod_cache: Any = None  # populated by configure()
        self._system_monitor: Any = None
        self._system_monitor_timer: Any = None
        self._closed = False
        # Re-entrancy and idempotence for configure().  A real user's log showed
        # fifteen configure() calls in four seconds, alternating between
        # "enabled, theme Default" and "disabled, no theme", each one loading
        # the theme again on the main thread for 357-476 ms.
        self._configuring = False
        self._configure_calls = 0
        self._configure_sources: dict[str, int] = {}
        self._configure_reentrant = 0
        self._applied_signature: Any = None
        self._gap_fingerprint: Any = None
        self._loaded_theme: Any = None
        self._requested_theme_folder: str | None = None
        # Tuple of the audio-processing settings; only a real change may
        # invalidate the decoded sound caches (previously every save did).
        self._audio_settings_signature: Any = None
        # Separate signature for the settings that only change the processed
        # buffer (reverb geometry, output mode, 3D).  A change here clears the
        # player's play caches without re-decoding the theme.
        self._play_settings_signature: Any = None
        # Per-app sound overrides: {app_lower: {sound_key: target_key_or_name}}
        self._app_sound_overrides: dict[str, Any] = {}
        try:
            self.ensure_themes_dir()
        except Exception as e:
            log.error(f"AudioThemes: failed to ensure themes directory: {e}", exc_info=True)
        # Defer migration to background thread — avoids blocking startup on first run.
        def _deferred_migrate() -> None:
            copied = False
            try:
                copied = self._copy_bundled_themes()
            except Exception as e:
                log.error(f"AudioThemes: failed to copy the bundled themes: {e}", exc_info=True)
            try:
                self.migrate_all_themes_to_named_files()
            except Exception as e:
                log.error(f"AudioThemes: failed to migrate themes: {e}", exc_info=True)
            self._auto_convert_non_native()
            if copied:
                # The active theme may not have existed when the first
                # configure() ran.  Force the next one to load it rather than
                # trust the "the configuration still asks for the same folder"
                # short circuit.
                self._requested_theme_folder = None
                try:
                    import wx as _wx
                    _wx.CallAfter(self.configure, source="themes-copied")
                except Exception:
                    log.debug("AudioThemes: could not re-configure after copying themes")
        try:
            import threading as _t
            _t.Thread(target=_deferred_migrate, daemon=True, name="ATMigrate").start()
        except Exception:
            try:
                self.migrate_all_themes_to_named_files()
            except Exception as e:
                log.error(f"AudioThemes: failed to migrate themes: {e}", exc_info=True)
        self._configure_deferred = bool(defer_configure)
        if self._configure_deferred:
            # One event-loop turn later, not 3 seconds later: sounds must work
            # on the first keypress, but plugin init must not carry the load.
            try:
                import wx as _defer_wx

                self._deferred_configure_timer = _defer_wx.CallAfter(
                    self._startup_configure
                )
            except Exception:
                self._configure_deferred = False
                log.debug(
                    "AudioThemes: could not defer configure, running it now",
                    exc_info=True,
                )
        if not self._configure_deferred:
            try:
                self.configure()
            except Exception as e:
                log.error(f"AudioThemes: failed to configure: {e}", exc_info=True)
        # Every caller of configure() is tagged, so the log can name the one
        # that keeps calling.  A user's report showed the enable flag flipping
        # ten times in seven seconds, half a second apart, right after the
        # settings dialog opened: the count alone said "a loop", not "who".
        self._registered_actions = (
            post_configSave,
            post_configReset,
            post_configProfileSwitch,
            audiotheme_changed,
        )
        self._configure_handlers = []
        for action, label in zip(
            self._registered_actions,
            ("config save", "config reset", "profile switch", "theme changed"),
        ):
            if action is audiotheme_changed:
                handler = self._configure_from_theme_change()
            else:
                handler = self._configure_from(label)
            self._configure_handlers.append(handler)
            action.register(handler)
        self._NVDA_getPropertiesSpeech: Any = getattr(speech.speech, 'getPropertiesSpeech', None)
        if self._NVDA_getPropertiesSpeech is not None:
            speech.speech.getPropertiesSpeech = self._hook_getSpeechTextForProperties
        # System status monitor — deferred to avoid Win32 window + thread creation at startup.
        try:
            import wx as _wx
            self._system_monitor_timer = _wx.CallLater(
                3000, self._sync_system_status_monitor
            )
        except Exception:
            try:
                # Same gate as the deferred path: no monitor unless the system
                # sounds are on.
                self._sync_system_status_monitor()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in handler.__init__")

    def _state_sound_keys(self, theme: Any) -> Any:
        """Frozenset of the theme's sound keys that represent control states.

        Memoised by ``theme.sounds`` identity: ``AudioTheme.load()`` replaces
        the dict wholesale on every reload, so the identity check is exact and
        costs one comparison on the speech hot path.  Borrowed from
        NavigationSounds' "sayStates" (state speech suppression).
        """
        sounds = getattr(theme, "sounds", None)
        if not sounds:
            return frozenset()
        cache = self._state_sound_cache
        if cache.get("sounds") is sounds:
            return cache["keys"]
        keys = frozenset(k for k in sounds if k in _STATE_SOUND_KEYS)
        cache["sounds"] = sounds
        cache["keys"] = keys
        return keys

    def _hook_getSpeechTextForProperties(
        self,
        reason: Any = NVDAObjects.controlTypes.OutputReason.QUERY,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        if getattr(self, "_closed", False):
            # Another add-on may still be holding this wrapper in its chain
            # after this one closed.  With the configuration cleared, the old
            # code would keep filtering roles with default settings for the
            # rest of the session; after a close it must do nothing at all.
            return self._NVDA_getPropertiesSpeech(reason, *args, **kwargs)
        try:
            # Suppressing the role or the state in speech is only right when
            # the sound already carried it - that is, when the user is moving
            # around.  On a query the user asked for the description on
            # purpose ("what is this?"), so a user who turned role sounds off
            # must still hear the role.  Matched by name, not by value: NVDA
            # may renumber its enum, and a number would then silently match
            # the wrong reason.
            suppress_allowed = _reason_suppresses_speech(reason, self._cached_config)
            # Remember Say All driven speech; the theme-sound muting gate uses
            # it to expire instead of staying closed forever after a crash.
            _note_say_all_speech(reason)

            # Borrowed from NavigationSounds ("sayStates"): when the user turns
            # "speak states" off, a control state that already has a theme sound
            # is not also announced - the sound alone carries the information.
            # The default (True) leaves NVDA's speech untouched.  During Say All
            # the use_in_say_all option decides, exactly like role suppression
            # below.
            if suppress_allowed and not self._cached_config.get("speak_states", True):
                states = kwargs.get("states", None)
                if states:
                    player = self.player
                    if not (player is not None and player.use_in_say_all and _say_all_running()):
                        try:
                            theme = self.get_theme_for_app(getattr(self, "_current_app_name", None))
                            if theme is not None:
                                state_keys = self._state_sound_keys(theme)
                                if state_keys:
                                    to_remove = set()
                                    for state in states:
                                        try:
                                            if (int(state) + STATE_OFFSET) in state_keys:
                                                to_remove.add(state)
                                        except (TypeError, ValueError):
                                            continue
                                    if to_remove:
                                        if isinstance(states, (set, frozenset)):
                                            kwargs["states"] = states - to_remove
                                        elif isinstance(states, list):
                                            kwargs["states"] = [s for s in states if s not in to_remove]
                        except Exception as e:
                            log.debug(f"AudioThemes: state speech suppression skipped: {e}")

            role = kwargs.get("role", None)
            if role is not None and suppress_allowed:
                player = self.player
                cfg = self._cached_config
                suppress = False

                if not player or not player.speak_roles:
                    suppress = True

                blacklisted_roles = cfg.get("blacklisted_roles", [19])
                if isinstance(blacklisted_roles, str):
                    # Defensive: _cached_config normally stores the parsed list,
                    # but a stale/raw value must never be compared as string.
                    blacklisted_roles = _get_blacklisted_roles()
                if role in blacklisted_roles:
                    suppress = True

                if role == controlTypes.Role.HEADING and role not in blacklisted_roles:
                    suppress = False

                if suppress:
                    try:
                        frenzy = self._frenzy_mod
                        utils = self._utils_mod_cache
                        if frenzy is None or utils is None:
                            from . import frenzy
                            from . import utils
                        appName, windowTitle, url = utils.getCurrentContext()
                        if hasattr(frenzy, "roleRules") and role in frenzy.roleRules:
                            rule = frenzy.getActiveRuleContext(frenzy.roleRules[role], appName, windowTitle, url)
                            if rule is not None and getattr(rule, 'speechBehavior', 2) == 0:
                                suppress = False
                    except Exception as e:
                        log.error(f"AudioThemes Error: {e}", exc_info=True)
                if player and player.use_in_say_all and _say_all_running():
                    suppress = False

                if suppress:
                    kwargs["_role"] = kwargs["role"]
                    del kwargs["role"]
                    if "level" in kwargs:
                        kwargs["_level"] = kwargs["level"]
                        del kwargs["level"]
        except Exception as e:
            log.error(f"AudioThemes _hook_getSpeechTextForProperties error: {e}", exc_info=True)
            if "_role" in kwargs:
                kwargs["role"] = kwargs.pop("_role")
            if "_level" in kwargs:
                kwargs["level"] = kwargs.pop("_level")

        return self._NVDA_getPropertiesSpeech(reason, *args, **kwargs)

    def _apply_player_settings(self, player: Any) -> None:
        """Push the audio configuration onto a player.

        One place, called from the two that need it: a player built on first use
        (_ensure_player) and every configure() afterwards.  The same ~25 keys
        used to be read and written twice on the startup path, once by each
        copy of this block, so the second copy re-applied values that were
        already in place.
        """
        try:
            user_config = config.conf["audiothemes"]
        except Exception:
            user_config = {}
        try:
            unspoken_config = config.conf["unspoken"]
        except Exception:
            unspoken_config = {}
        player.audio3d = conf_bool(user_config, "audio3d", False)
        player.use_in_say_all = conf_bool(user_config, "use_in_say_all", True)
        player.speak_roles = conf_bool(user_config, "speak_roles", True)
        player.use_synth_volume = conf_bool(user_config, "use_synth_volume", False)
        player.volume = conf_int(user_config, "volume", 20)
        player.reverb = conf_bool(unspoken_config, "Reverb", False)
        player.room_size = conf_int(unspoken_config, "RoomSize", 100)
        player.damping = conf_int(unspoken_config, "Damping", 0)
        player.wet_level = conf_int(unspoken_config, "WetLevel", 0)
        player.dry_level = conf_int(unspoken_config, "DryLevel", 30)
        player.width = conf_int(unspoken_config, "Width", 100)
        player._trim_silence = conf_bool(unspoken_config, "TrimSilence", False)
        player._trim_silence_threshold = conf_float(unspoken_config, "TrimSilenceThreshold", 0.01)
        player._smart_volume = conf_bool(unspoken_config, "SmartVolume", False)
        player._smooth_envelope = conf_bool(unspoken_config, "SmoothEnvelope", False)
        player._noise_gate = conf_bool(unspoken_config, "NoiseGate", False)
        player._noise_gate_threshold = conf_float(unspoken_config, "NoiseGateThreshold", 0.02)
        player._noise_gate_attack = conf_int(unspoken_config, "NoiseGateAttack", 5)
        player._noise_gate_release = conf_int(unspoken_config, "NoiseGateRelease", 50)
        player._bass_boost = conf_bool(unspoken_config, "BassBoost", False)
        player._bass_boost_gain = conf_float(unspoken_config, "BassBoostGain", 3)
        player._bass_boost_cutoff = conf_float(unspoken_config, "BassBoostCutoff", 200)
        player._cached_config = self._cached_config

    def _ensure_player(self) -> Any:
        if self.player is None:
            self.player = UnspokenPlayer()
            try:
                self._apply_player_settings(self.player)
            except Exception:
                log.warning("AudioThemes: failed to apply initial config to player", exc_info=True)
        return self.player

    def ensure_themes_dir(self) -> None:
        """Make the themes folder exist.  The bundled themes are copied later.

        Copying them is 92 files (55 ms measured on a first install) and it used
        to happen inside the handler's own construction, on NVDA's main thread,
        while NVDA was still starting.  The copy now runs on the migrate thread
        that this handler already starts, and re-configures once it lands (see
        _copy_bundled_themes).
        """
        if not os.path.isdir(THEMES_DIR):
            try:
                os.makedirs(THEMES_DIR)
            except OSError:
                log.error(f"AudioThemes: failed to create themes directory: {THEMES_DIR}")

    def _copy_bundled_themes(self) -> bool:
        """Copy the shipped themes into the user's folder.  True if it copied one.

        Runs on the migrate thread, never on the main thread.  Returns whether
        anything was copied, so the caller can re-apply the configuration: the
        active theme may not have existed when the first configure() ran.
        """
        user_config = config.conf["audiothemes"]
        bundled_themes_dir = os.path.join(os.path.dirname(__file__), "Themes")
        copied = False

        # Copy ALL bundled themes to the user's THEMES_DIR if they don't exist
        if os.path.isdir(bundled_themes_dir):
            try:
                bundled_entries = os.listdir(bundled_themes_dir)
            except OSError:
                bundled_entries = []
            for theme_name in bundled_entries:
                if theme_name == "Default" and user_config.get("default_theme_deleted"):
                    continue
                bundled_theme_path = os.path.join(bundled_themes_dir, theme_name)
                if not os.path.isdir(bundled_theme_path):
                    continue
                    
                target_theme_path = os.path.join(THEMES_DIR, theme_name)
                if not os.path.exists(target_theme_path):
                    try:
                        shutil.copytree(bundled_theme_path, target_theme_path)
                        copied = True
                    except Exception:
                        log.debug("AudioThemes: swallowed Exception in handler._copy_bundled_themes")

        default_theme_path = os.path.join(THEMES_DIR, "Default")
        if os.path.isdir(default_theme_path):
            if user_config.get("default_theme_deleted"):
                user_config["default_theme_deleted"] = False
            return copied
        if user_config.get("default_theme_deleted"):
            return copied

        # Fallback: create empty directory with info.json if Default was completely missing.
        try:
            os.makedirs(default_theme_path)
        except OSError:
            return copied
        info_path = os.path.join(default_theme_path, INFO_FILE_NAME)
        if not os.path.exists(info_path):
            try:
                with open(info_path, "w") as f:
                    json.dump(
                        {"name": "Default", "author": "NVDA Contributers", "summary": "Default theme"}, f
                    )
            except OSError:
                log.debug("AudioThemes: swallowed OSError in handler._copy_bundled_themes")
        return copied

    def close(self) -> None:
        self._closed = True
        # Stop a prefetch thread at its next sound instead of letting it finish
        # decoding a theme nobody will hear.
        self._prefetch_generation = getattr(self, "_prefetch_generation", 0) + 1
        if self._system_monitor_timer is not None:
            try:
                self._system_monitor_timer.Stop()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in handler.close (system monitor timer)")
            self._system_monitor_timer = None
        if self.active_theme is not None:
            self.active_theme.deactivate()
            self.active_theme = None
        if self._system_monitor is not None:
            self._system_monitor.stop()
        self._system_monitor = None
        # Cached module references for hot-path hooks (avoids `from . import` per speech event)
        self._frenzy_mod = None
        self._utils_mod_cache = None
        if self.player is not None:
            try:
                self.player.terminate()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in handler.close")
            self.player = None
        if self._NVDA_getPropertiesSpeech is not None:
            try:
                current = getattr(speech.speech, "getPropertiesSpeech", None)
                # Bound methods are created afresh on every access, so the
                # comparison is on the function behind them.
                if getattr(current, "__func__", current) is type(self)._hook_getSpeechTextForProperties:
                    speech.speech.getPropertiesSpeech = self._NVDA_getPropertiesSpeech
                else:
                    # Someone wrapped the function after us.  Putting our
                    # original back would silently drop their wrapper, so the
                    # chain is left alone and the fact is recorded.
                    log.warning(
                        "AudioThemes: getPropertiesSpeech was wrapped by another "
                        "add-on after this one; leaving the chain in place"
                    )
            except Exception:
                log.debug("AudioThemes: swallowed Exception in handler.close")
        for action, handler in zip(
            getattr(self, '_registered_actions', ()),
            getattr(self, '_configure_handlers', ()),
        ):
            try:
                action.unregister(handler)
            except (ValueError, AttributeError):
                log.debug("AudioThemes: swallowed ValueError|AttributeError in handler.close")
        with self._config_lock:
            self._theme_cache.clear()
            self._app_profiles_cache.clear()
            self._cached_config = {}
        with _typing_dir_cache_lock:
            _typing_dir_cache.clear()

    def shouldNukeRoleSpeech(self) -> bool:
        if self.player is None:
            return True
        if self.player.use_in_say_all and _say_all_running():
            return False
        if self.player.speak_roles:
            return False
        return True

    def migrate_all_themes_to_named_files(self) -> None:
        if config.conf["audiothemes"].get("migrated_to_named_files"):
            return
        for theme in self.get_installed_themes():
            migrate_theme_to_named_files(theme.directory)
        config.conf["audiothemes"]["migrated_to_named_files"] = True

    def _auto_convert_non_native(self) -> None:
        """Convert FFmpeg-only theme sounds to the configured target format.

        Runs on the deferred migration thread. Only files whose format has no
        bundled native decoder (m4a/aac/opus/wma/mp2/ac3) are candidates; the
        bundled stores are all WAV and are never touched. FFmpeg.exe is used
        only to DECODE the source (if present) — the output (WAV/FLAC) is
        written natively, permanently removing the FFmpeg dependency.
        """
        try:
            if not self._cached_config.get("auto_convert_non_native", False):
                return
            target = self._cached_config.get("convert_target", "wav")
            if not target:
                try:
                    target = config.conf["audiothemes"].get("convert_target", "wav")
                except Exception:
                    target = "wav"
            if target not in ("wav", "flac"):
                target = "wav"
            if not os.path.isdir(THEMES_DIR):
                return
            allow_ffmpeg = False
            try:
                from .unspoken import ffmpeg_utils
                allow_ffmpeg = ffmpeg_utils.get_ffmpeg_path() is not None
            except Exception:
                allow_ffmpeg = False
            from .unspoken import audio_converter
            # delete_original=False on purpose: a converted theme file is newer
            # than its source, so the scan plays it, and the user's own file is
            # never removed from their theme folder.
            converted, skipped, failed, errors = audio_converter.convert_all(
                [THEMES_DIR],
                target_ext=target,
                allow_ffmpeg=allow_ffmpeg,
                delete_original=False,
            )
            for src, msg in errors:
                log.warning(f"AudioThemes: auto-convert failed for {src}: {msg}")
            if converted or failed or skipped:
                log.info(
                    f"AudioThemes: auto-convert done: {converted} converted, "
                    f"{skipped} skipped, {failed} failed (target .{target})"
                )
        except Exception as e:
            log.error(
                f"AudioThemes: failed to auto-convert non-native theme sounds: {e}",
                exc_info=True,
            )

    def get_active_theme(self) -> Any:
        try:
            conf = config.conf["audiothemes"]
        except KeyError:
            conf = {}
        if not conf_bool(conf, "enable_audio_themes", True):
            log.debug("get_active_theme: themes disabled")
            return
        folder = conf_str(conf, "active_theme", "Default")
        stamp = (folder, self._theme_folder_stamp(folder), self._audio_settings_signature)
        cached = self._loaded_theme
        if cached is not None and cached[0] == stamp:
            return cached[1]
        theme = self.get_theme_from_folder(folder)
        if not theme:
            try:
                _theme_choice("active_theme", "Default")
            except Exception:
                log.debug("AudioThemes: swallowed Exception in get_active_theme")
            theme = self.get_theme_from_folder("Default")
        if not theme:
            log.debug("get_active_theme: no theme found")
            return
        if theme.exists():
            # Lazy: this runs on NVDA's main thread at startup (and on a theme
            # switch), and decoding the whole theme here cost ~0.3-1 s.  The scan
            # still reports every gap at once; the samples arrive from the
            # prefetch thread below, and a sound played before it reaches that
            # role decodes itself on the playing thread.
            theme.load(
                self._ensure_player(),
                audio_sig=self._audio_settings_signature,
                lazy=True,
            )
            theme.is_active = True
            self._loaded_theme = (stamp, theme)
            announce_theme_sound_gaps(theme)
            # The prefetch is started by the caller (see _apply_config), after
            # the folder has been rescanned: starting it here meant the reload
            # ran while the decode thread was holding the GIL, which cost it
            # 11-16 ms instead of 1.2 ms.
            return theme

    def _migrate_config(self) -> None:
        try:
            conf = config.conf["audiothemes"]
        except Exception:
            conf = {}
        # conf_int(): config_version may still be the raw string "1" if
        # normalization was skipped, and `'1' >= 1` raises TypeError.
        saved = conf_int(conf, "config_version", 0)
        if saved >= CONFIG_VERSION:
            return
        if saved < 1:
            pass  # Placeholder for future migrations.
        if saved < 2:
            self._migrate_active_theme_name(conf)
        try:
            conf["config_version"] = CONFIG_VERSION
        except Exception:
            log.debug("AudioThemes: swallowed Exception in _migrate_config")

    def _migrate_active_theme_name(self, conf: Any) -> None:
        """Turn a theme display name stored in active_theme into its folder.

        Version 10.2's NVDA+Alt+T shortcut stored the theme's display name where
        a folder name belongs, so the theme could not be found and the user
        silently fell back to the Default theme.  The name is matched once, the
        folder is stored, and the user is told what happened: either the theme is
        still active, or it is gone and the Default theme took over.
        """
        try:
            stored = str(conf.get("active_theme", "Default") or "Default").strip()
        except Exception:
            return
        if not stored or stored.lower() == "default":
            return
        try:
            if os.path.isdir(os.path.join(THEMES_DIR, stored)):
                return
        except Exception:
            return
        AudioThemesHandler._invalidate_themes_cache()
        folder = None
        try:
            wanted = stored.lower()
            for theme in AudioThemesHandler.get_installed_themes():
                if str(theme.name).strip().lower() == wanted:
                    folder = theme.folder
                    break
        except Exception:
            folder = None
        try:
            _theme_choice("active_theme", folder or "Default")
        except Exception:
            log.debug("AudioThemes: swallowed Exception in _migrate_active_theme_name")
            return
        if folder:
            message = _(
                "Audio theme {name} is still active; its stored name was corrected."
            ).format(name=stored)
        else:
            message = _(
                "Audio theme {name} is not installed any more. The Default theme is now active."
            ).format(name=stored)
        try:
            import ui
            import wx
            # configure() also runs from a worker; speaking must be on the main thread.
            wx.CallAfter(ui.message, message)
        except Exception:
            log.debug("AudioThemes: swallowed Exception announcing a theme migration")

    def _normalize_config_types(self) -> None:
        """Coerce raw nvda.ini strings back into the types the specs declare.

        NVDA validates the config before addons register their specs, so the
        [audiothemes]/[unspoken] sections are never validated and every value
        that came from the file is still a string.  Running this first means
        everything that follows (configure(), the toggle scripts, the settings
        panel) sees real bools/ints/floats.
        """
        for name, spec in (
            ("audiothemes", audiothemes_config_defaults),
            ("unspoken", unspoken_config_defaults),
        ):
            try:
                # The spec has to be in place BEFORE this first read of the
                # session: NVDA remembers a section it could not find by caching
                # the KeyError itself, and only a profile switch clears it.  So
                # reading first and registering the schema afterwards would keep
                # raising for the rest of the session - which is exactly what
                # broke the settings dialog.
                if name not in config.conf.spec:
                    config.conf.spec[name] = dict(spec)
                section = config.conf[name]
            except Exception:
                continue
            normalize_config_section(section, spec)

    def _startup_configure(self) -> Any:
        """The deferred first configure: measured, and never allowed to raise."""
        self._deferred_configure_timer = None
        try:
            self.configure(source="startup")
        except Exception as e:
            log.error(f"AudioThemes: failed to configure: {e}", exc_info=True)

    def _configure_from_theme_change(self) -> Any:
        """A registration that reports who asked for the theme change."""

        def _run(*args: Any, **kwargs: Any) -> Any:
            self.configure(source="theme changed: " + _theme_change_reason)

        return _run

    def _configure_from(self, label: str) -> Any:
        """A registration that remembers which action called configure()."""

        def _run(*args: Any, **kwargs: Any) -> Any:
            self.configure(source=label)

        return _run

    def configure(self, *args: Any, source: str = "direct", **kwargs: Any) -> None:
        """Apply the configuration, measured so the report can name the cost."""
        try:
            sources = self._configure_sources
            sources[source] = sources.get(source, 0) + 1
        except Exception:
            log.debug("AudioThemes: could not count a configure source", exc_info=True)
        with diagnostics.measure("handler.configure"):
            self._configure(*args, **kwargs)

    def _configure(self, *args: Any, **kwargs: Any) -> None:
        self._configure_calls += 1
        if self._configuring:
            # A nested call: the outer one is still applying this same
            # configuration, so running again would only load the theme twice.
            self._configure_reentrant += 1
            log.debug(
                "AudioThemes: configure() called again while it was running; ignored"
            )
            return
        self._configuring = True
        try:
            self._apply_config(*args, **kwargs)
        finally:
            self._configuring = False

    def _theme_folder_stamp(self, folder: Any) -> Any:
        """The theme folder's modification time: it changes when its files do."""
        try:
            return os.path.getmtime(os.path.join(THEMES_DIR, folder))
        except Exception:
            return None

    def _apply_config(self, *args: Any, **kwargs: Any) -> None:
        self._normalize_config_types()
        self._migrate_config()
        new_active_theme = None
        with self._config_lock:
            try:
                user_config = config.conf["audiothemes"]
            except KeyError:
                user_config = {}
            new_enabled = conf_bool(user_config, "enable_audio_themes", True)
            new_theme_folder = conf_str(user_config, "active_theme", "Default") if new_enabled else None
            # The folder the configuration asks for, not the folder of the
            # object that happens to be loaded.  A theme that could not be
            # loaded leaves active_theme None while the configuration still asks
            # for "Default", so comparing against the loaded object made every
            # configure() believe the theme had changed and load it again.
            old_theme_folder = self._requested_theme_folder
            theme_changed = (
                new_enabled != self.enabled or
                new_theme_folder != old_theme_folder
            )
            self._requested_theme_folder = new_theme_folder
            if theme_changed:
                if self.active_theme is not None:
                    self.active_theme.deactivate()
                self.enabled = new_enabled
            else:
                self.enabled = new_enabled
            # Always invalidate theme/typing caches so converted files
            # (e.g. WAV->FLAC) are re-scanned even when the theme selection
            # and enable state did not change.
            with _typing_dir_cache_lock:
                _typing_dir_cache.clear()
            self._theme_cache = {}

            # Always re-parse app profiles (they may have changed independently)
            try:
                raw_profiles = json.loads(user_config.get("app_profiles", "{}"))
                self._app_profiles_cache = {}
                for k, v in raw_profiles.items():
                    if isinstance(v, str):
                        self._app_profiles_cache[k] = {"theme": v, "typing_pack": ""}
                    else:
                        self._app_profiles_cache[k] = v
            except Exception as e:
                log.debugWarning(f"Malformed app_profiles JSON: {e}")
                self._app_profiles_cache = {}

        # Two signatures, because two different caches are at stake.
        # * decode_signature: the values _ensure_processed() bakes into the
        #   decoded samples (trim, normalise, envelope, gate, bass boost) plus
        #   whether caching is on at all.  Only these may drop the decoded-sound
        #   cache and make the theme decode again.
        # * play_signature: the values that change the processed buffer but not
        #   the decoded samples (reverb geometry, output mode, 3D).  They clear
        #   the player's processed-audio caches and nothing else.
        # Volume and use_synth_volume appear in neither: play() applies them per
        # call and the play cache is keyed by the computed volume, so a volume
        # step no longer re-decodes the whole theme (86 files, ~6.7 MB).
        try:
            unspoken_cfg = config.conf["unspoken"]
        except Exception:
            unspoken_cfg = {}
        decode_signature, play_signature = audio_signatures(user_config, unspoken_cfg)
        decode_changed = decode_signature != self._audio_settings_signature
        play_changed = play_signature != self._play_settings_signature
        self._audio_settings_signature = decode_signature
        self._play_settings_signature = play_signature
        if decode_changed:
            # The decoded data carries the processed samples, so a real audio
            # change must drop it.  The module-level cache is shared by every
            # player (theme, preview, blender), so it is cleared here instead of
            # in the settings dialog - and only when the values really changed.
            try:
                from .unspoken import sounds as _unspoken_sounds, sounds_lock as _unspoken_sounds_lock
                with _unspoken_sounds_lock:
                    _unspoken_sounds.clear()
            except Exception:
                log.debug("AudioThemes: swallowed Exception clearing the unspoken sound cache")
            self._clear_player_caches()
        elif play_changed:
            self._clear_player_caches()

        # Theme loading outside the lock — avoids blocking get_theme_for_app()
        theme_loaded_now = False
        if theme_changed:
            try:
                with diagnostics.measure("theme load"):
                    new_active_theme = self.get_active_theme()
            except Exception:
                # Never let a config read (KeyError/str-vs-bool) abort configure():
                # that would leave self.active_theme unset and silence every
                # role/navigation sound until the next successful configure().
                log.error(
                    "AudioThemes: failed to resolve the active theme, "
                    "falling back to no theme",
                    exc_info=True,
                )
                new_active_theme = None
            theme_loaded_now = new_active_theme is not None
            with self._config_lock:
                self.active_theme = new_active_theme
            log.debug(f"configure: enabled={self.enabled} active_theme={'present' if self.active_theme else 'None'}")

        if self.active_theme is not None:
            try:
                with diagnostics.measure("audio player init"):
                    self._ensure_player()
            except Exception:
                # Invisible before (debugWarning is below INFO): a failed player
                # init left self.player None, so every theme sound was silently
                # dropped with no trace at all in the log.
                log.warning(
                    "AudioThemes: failed to initialize the audio player during "
                    "configure - theme sounds stay silent until the next save",
                    exc_info=True,
                )
            # Re-scan the active theme folder so converted files (e.g. WAV->FLAC)
            # are picked up even when the theme selection did not change.
            #
            # Not when this configure() just loaded the theme: get_active_theme()
            # read that folder a moment ago, so the second scan of the same
            # directory (one listing, ~180 isfile and ~270 stat calls) answered
            # a question that had just been answered.  A configure() that only
            # changed a setting still rescans, because a converted file may be
            # waiting.
            if self.player is not None and not theme_loaded_now:
                try:
                    with diagnostics.measure("theme reload"):
                        self.reload_active_theme()
                except Exception:
                    log.warning(
                        "AudioThemes: failed to reload the active theme",
                        exc_info=True,
                    )
            # Decode the theme in the background once the folder is settled.
            if self.player is not None:
                try:
                    self._start_theme_prefetch(self.active_theme)
                except Exception:
                    log.debug("AudioThemes: could not start the theme prefetch")
            if self.player is not None:
                # Files may have been added or removed since the last load; the
                # report is spoken only when it actually changed.
                announce_theme_sound_gaps(self.active_theme)
            if self.player is not None:
                # Straight from configobj: a key that is absent raises, and a
                # key that came from nvda.ini may still be the raw string
                # "True"/"0.01".  conf_* never raises and normalises the type,
                # so one malformed value can no longer abort configure() half
                # way through (which would leave the player on stale settings
                # and skip the cache rebuilds below).
                try:
                    self._apply_player_settings(self.player)
                except Exception:
                    log.error("AudioThemes: failed to apply audio settings to the player", exc_info=True)
        # Rebuild the hot-path config caches (disabled_apps + _cached_config)
        # and republish them to the player/monitor instances.
        self._rebuild_hot_path_caches(user_config)
        # The system sounds setting may have just changed: start or stop the
        # monitor instead of leaving it running (or missing) until the restart.
        try:
            self._sync_system_status_monitor()
        except Exception:
            log.debug("AudioThemes: swallowed Exception syncing the system monitor")
        try:
            raw = user_config.get("app_sound_overrides", "{}")
            parsed = json.loads(raw) if isinstance(raw, str) else (raw or {})
            if not isinstance(parsed, dict):
                parsed = {}
            self._app_sound_overrides = {
                str(k).lower(): (v if isinstance(v, dict) else {})
                for k, v in parsed.items()
            }
        except Exception:
            self._app_sound_overrides = {}
        # Refresh every dependent submodule cache; each refresh is isolated
        # so one failure never skips the remaining refreshes.
        self._refresh_dependent_caches()
        # One INFO line per configure() so the log always shows the values that
        # decide whether a sound is actually audible.  NVDA's default log level
        # is INFO, so this is visible while log.debug is not — which is exactly
        # why the "silent ducking" bug left no traces.
        log.info(
            f"AudioThemes: enabled={conf_bool(user_config, 'enable_audio_themes', True)} "
            f"theme={self.active_theme.name if self.active_theme is not None else None} "
            f"ducking={conf_bool(user_config, 'audio_ducking_enabled', False)} "
            f"duckingVolume={conf_int(user_config, 'audio_ducking_volume', 30)} "
            f"volume={conf_int(user_config, 'volume', 20)} "
            f"mode={conf_str(user_config, 'output_mode', 'stereo')} "
            f"audio3d={conf_bool(user_config, 'audio3d', False)} "
            f"sayAll={conf_bool(user_config, 'use_in_say_all', True)}"
        )

    def _clear_player_caches(self) -> None:
        """Drop the live player's processed-audio caches (audio settings changed)."""
        player = self.player
        if player is None:
            return
        try:
            cache = getattr(player, "_play_cache", None)
            if cache is not None:
                with getattr(player, "_play_cache_lock", threading.Lock()):
                    cache.clear()
        except Exception:
            log.debug("AudioThemes: swallowed Exception clearing the player play cache")
        try:
            cache = getattr(player, "_play_file_cache", None)
            if cache is not None:
                with getattr(player, "_cache_lock", threading.Lock()):
                    cache.clear()
        except Exception:
            log.debug("AudioThemes: swallowed Exception clearing the player file cache")

    def theme_folder_changed(self) -> bool:
        """Whether the active theme's folder differs from what was loaded.

        Two stages, because the full answer reads and stats every file in the
        folder (0.22 ms for the 90-file default theme, ~2760 stats a minute at
        the watch's 2 s cadence).  One stat of the folder answers "was a file
        added, deleted or renamed?" for a few microseconds, so the listing only
        runs when that answer changed or when the slow stage is due.
        """
        global _last_theme_folder_stat, _last_theme_full_check
        theme = self.active_theme
        if theme is None:
            return False
        now = time.monotonic()
        folder_stat = _theme_folder_stat(theme.directory)
        try:
            if folder_stat is not None and folder_stat == _last_theme_folder_stat:
                # The folder itself has not changed: no file was added, removed
                # or renamed.  The listing that names every file (35 stat and
                # 34 isfile calls for the shipped theme) used to run every three
                # seconds anyway, to catch a file replaced in place.  That is
                # now checked on a slow cadence instead of on every tick: the
                # cheap stat answers the question the watch exists for, and the
                # user is not paying for a directory listing four times a second
                # worth of navigation.
                if (now - _last_theme_full_check) < THEME_FOLDER_FULL_CHECK_INTERVAL:
                    return False
                _last_theme_full_check = now
                return theme.folder_signature_now() != theme.folder_signature
            _last_theme_folder_stat = folder_stat
            _last_theme_full_check = now
            return theme.folder_signature_now() != theme.folder_signature
        except Exception:
            log.debug("AudioThemes: swallowed Exception checking the theme folder")
            return False

    def _start_theme_prefetch(self, theme: Any) -> None:
        """Decode and process a lazily loaded theme in the background.

        get_active_theme() scans a theme without decoding it, so the add-on's
        startup no longer blocks on 86 decodes (and the volume slider no longer
        re-decodes on every step).  This thread does that work afterwards, in the
        order a user is likely to need it, and stops as soon as another prefetch
        starts, the theme is replaced, or the add-on closes.  A sound that is
        played before this reaches it decodes itself on the playing thread, so
        the first sound is never delayed by the rest of the theme.
        """
        if self._closed or theme is None:
            return
        if not self._cached_config.get("theme_prefetch", True):
            return
        try:
            sounds = list(theme.sounds.items())
        except Exception:
            return
        if not any(isinstance(sound, _LazySound) for _role, sound in sounds):
            return
        rank = {}
        for index, name in enumerate(_PREFETCH_PRIORITY):
            role = role_name_to_int.get(name)
            if role is not None and role not in rank:
                rank[role] = index
        # Only the roles a user reaches in the first seconds are decoded ahead
        # of time.  The rest decode on first use (1.8 ms for one sound), which
        # is what _LazySound is for: decoding all 83 sounds of the shipped theme
        # cost 137 ms of CPU and held the main thread back by half again for
        # that whole time, for sounds a session may never play.
        sounds = [item for item in sounds if item[0] in rank]
        sounds.sort(key=lambda item: (rank.get(item[0], len(rank)), item[0]))
        self._prefetch_generation = getattr(self, "_prefetch_generation", 0) + 1
        generation = self._prefetch_generation

        def _prefetch_loop() -> None:
            for _role, sound in sounds:
                if self._closed or getattr(self, "_prefetch_generation", 0) != generation:
                    return
                current = self.active_theme
                if current is not None and current is not theme:
                    # The user switched theme: this prefetch is for a theme
                    # nobody is listening to any more.
                    return
                try:
                    if isinstance(sound, _LazySound):
                        sound.materialise()
                    player = self.player
                    # Processing (resampling a non-44.1 kHz sound, the optional
                    # filters) is pure Python and costs up to 0.3 s for one
                    # sound: doing it here keeps it off the play path.
                    if player is not None and hasattr(player, "prepare_sound"):
                        player.prepare_sound(sound)
                except Exception:
                    log.debug(
                        "AudioThemes: swallowed Exception prefetching a theme sound",
                        exc_info=True,
                    )

        def run() -> None:
            # Pure-Python decoding holds the GIL for a whole sound, so NVDA's
            # own threads wait up to one switch interval at a time: measured
            # 5.73 ms worst case at CPython's 5 ms default.  One millisecond
            # brings that to 1.54 ms for 1.5% more prefetch time (539 -> 547 ms
            # for 20 half-second sounds), and the old value is put back as soon
            # as this thread is done.
            _lower_switch_interval()
            try:
                _prefetch_loop()
            finally:
                _restore_switch_interval()
                # A file this theme cannot decode is only discovered here.
                # Speak it once, now that the whole theme has been tried.
                announce = getattr(self, "_announce_gaps_after_prefetch", None)
                if announce is not None:
                    announce(theme)

        try:
            _new_thread(
                target=run, daemon=True, name="AudioThemesPrefetch"
            ).start()
        except Exception:
            log.debug("AudioThemes: could not start the theme prefetch thread")

    def _announce_gaps_after_prefetch(self, theme: Any) -> None:
        """Speak the gap report once the background decode has finished.

        One sentence for the whole theme, however many of its files turned out
        to be unreadable - not one per file and not one per keypress.
        """
        try:
            if getattr(theme, "_scan_result", None) is None:
                return
            if self._closed or self.active_theme is not theme:
                return
            announce_theme_sound_gaps(theme)
        except Exception:
            log.debug(
                "AudioThemes: could not report the theme gaps after the prefetch"
            )

    def reload_active_theme(self, reuse: bool = True) -> bool:
        """Rescan the active theme folder; drop stale audio when it changed.

        Returns True when the folder no longer holds the sounds that were
        loaded.  The player's processed-audio caches are keyed by file path,
        so they are cleared then: a replaced file must not be served from them.
        """
        theme = self.active_theme
        if theme is None or self.player is None:
            return False
        theme.load(self.player, reuse=reuse, audio_sig=self._audio_settings_signature)
        if not theme.last_load_changed:
            return False
        self._clear_player_caches()
        return True

    def _rebuild_hot_path_caches(self, user_config: Any) -> None:
        self.disabled_apps = []
        raw_disabled = user_config.get("disabled_apps", "")
        if raw_disabled:
            for raw_app in raw_disabled.split(','):
                app_name = raw_app.strip().lower().removesuffix('.exe')
                if app_name:
                    self.disabled_apps.append(app_name)
        # Cache ALL hot-path config values to avoid ~15-20 config.conf lookups per event cycle.
        # Refreshed on every configure() call (post_configSave, post_configProfileSwitch, etc.).
        fl_roles_raw = user_config.get(
            "fl_enabled_roles", '["listitem","treeviewitem","menuitem","tab"]'
        )
        fl_enabled_roles_set = None
        if fl_roles_raw and fl_roles_raw != "all":
            try:
                fl_enabled_roles_set = set(json.loads(fl_roles_raw))
            except Exception:
                fl_enabled_roles_set = None
        blr = user_config.get("blacklisted_roles", "[19]")
        if isinstance(blr, list):
            blr_parsed = blr if all(isinstance(r, int) for r in blr) else [19]
        elif isinstance(blr, str):
            try:
                blr_parsed_tmp = json.loads(blr)
                blr_parsed = blr_parsed_tmp if isinstance(blr_parsed_tmp, list) and all(isinstance(r, int) for r in blr_parsed_tmp) else [19]
            except Exception:
                blr_parsed = [19]
        else:
            blr_parsed = [19]
        try:
            unspoken_cfg = config.conf["unspoken"]
        except KeyError:
            unspoken_cfg = {}
        self._cached_config = {
            # First/Last detection
            "universal_fl_enabled": user_config.get("universal_fl_enabled", True),
            "fl_enabled_roles": fl_roles_raw,
            "fl_enabled_roles_set": fl_enabled_roles_set,
            "fl_detection_mode": user_config.get("fl_detection_mode", "strict"),
            "fl_solo_behavior": user_config.get("fl_solo_behavior", "none"),
            "state_sounds_suppress_role": user_config.get("state_sounds_suppress_role", True),
            "speak_states": user_config.get("speak_states", True),
            "mouse_sounds_enabled": user_config.get("mouse_sounds_enabled", True),
            "theme_folder_watch": user_config.get("theme_folder_watch", True),
            "theme_prefetch": user_config.get("theme_prefetch", True),
            "document_role_sounds": user_config.get("document_role_sounds", False),
            "mouse_hover_delay": user_config.get("mouse_hover_delay", 0),
            "arrow_nav_sounds": user_config.get("arrow_nav_sounds", True),
            "browse_nav_engine": user_config.get("browse_nav_engine", "auto"),
            "caret_nav_sounds": user_config.get("caret_nav_sounds", "off"),
            "dedupe_same_object_ms": user_config.get("dedupe_same_object_ms", 250),
            "suppress_sounds_while_selecting": user_config.get("suppress_sounds_while_selecting", True),
            "suppress_container_role_sounds": user_config.get("suppress_container_role_sounds", True),
            "emoji_suppress_role_sound": user_config.get("emoji_suppress_role_sound", False),
            "firstlast_fallback": user_config.get("firstlast_fallback", "role"),
            "first_fallback_role_name": user_config.get("first_fallback_role_name", "listitem"),
            "last_fallback_role_name": user_config.get("last_fallback_role_name", "listitem"),
            "general_fallback": user_config.get("general_fallback", "silence"),
            "general_fallback_role_name": user_config.get("general_fallback_role_name", "listitem"),
            "blacklisted_roles": blr_parsed,
            # Theme/app hot-path config
            "volume": user_config.get("volume", 20),
            "typing_sounds": user_config.get("typing_sounds", False),
            "typing_sounds_edit_only": user_config.get("typing_sounds_edit_only", True),
            "typing_sounds_volume": user_config.get("typing_sounds_volume", 10),
            "typing_sound_pack": user_config.get("typing_sound_pack", "1blueSwitch"),
            "typing_sound_source": normalize_typing_sound_source(
                user_config.get("typing_sound_source", TYPING_SOUND_SOURCE_PACK)
            ),
            "app_profiles_enabled": user_config.get("app_profiles_enabled", True),
            "app_sound_overrides": user_config.get("app_sound_overrides", "{}"),
            "disabled_apps_suppress_categories": user_config.get("disabled_apps_suppress_categories", '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}'),
            "clipboard_volume": user_config.get("clipboard_volume", 20),
            "clipboard_enabled": user_config.get("clipboard_enabled", True),
            "clipboard_announce_mode": user_config.get("clipboard_announce_mode", "both"),
            "clipboard_delay": user_config.get("clipboard_delay", 50),
            "clipboard_copy": user_config.get("clipboard_copy", True),
            "clipboard_cut": user_config.get("clipboard_cut", True),
            "clipboard_paste": user_config.get("clipboard_paste", True),
            "clipboard_selectall": user_config.get("clipboard_selectall", True),
            "clipboard_undo": user_config.get("clipboard_undo", True),
            "clipboard_redo": user_config.get("clipboard_redo", True),
            "clipboard_pasteplain": user_config.get("clipboard_pasteplain", True),
            "clipboard_redo2": user_config.get("clipboard_redo2", True),
            "clipboard_copy_sound": user_config.get("clipboard_copy_sound", True),
            "clipboard_cut_sound": user_config.get("clipboard_cut_sound", True),
            "clipboard_paste_sound": user_config.get("clipboard_paste_sound", True),
            "clipboard_selectall_sound": user_config.get("clipboard_selectall_sound", True),
            "clipboard_undo_sound": user_config.get("clipboard_undo_sound", True),
            "clipboard_redo_sound": user_config.get("clipboard_redo_sound", True),
            "clipboard_pasteplain_sound": user_config.get("clipboard_pasteplain_sound", True),
            "clipboard_redo2_sound": user_config.get("clipboard_redo2_sound", True),
            "clipboard_copy_speech": user_config.get("clipboard_copy_speech", True),
            "clipboard_cut_speech": user_config.get("clipboard_cut_speech", True),
            "clipboard_paste_speech": user_config.get("clipboard_paste_speech", True),
            "clipboard_selectall_speech": user_config.get("clipboard_selectall_speech", True),
            "clipboard_undo_speech": user_config.get("clipboard_undo_speech", True),
            "clipboard_redo_speech": user_config.get("clipboard_redo_speech", True),
            "clipboard_pasteplain_speech": user_config.get("clipboard_pasteplain_speech", True),
            "clipboard_redo2_speech": user_config.get("clipboard_redo2_speech", True),
            "clipboard_custom_texts": user_config.get("clipboard_custom_texts", "{}"),
            # System sounds
            "sys_status_enabled": user_config.get("sys_status_enabled", False),
            "sys_ac_enabled": user_config.get("sys_ac_enabled", True),
            "sys_battery_enabled": user_config.get("sys_battery_enabled", True),
            "sys_usb_enabled": user_config.get("sys_usb_enabled", True),
            "sys_volume_enabled": user_config.get("sys_volume_enabled", True),
            "sys_network_enabled": user_config.get("sys_network_enabled", True),
            "sys_wake_enabled": user_config.get("sys_wake_enabled", True),
            # Document save (Ctrl+S) sound
            "save_sound_enabled": user_config.get("save_sound_enabled", True),
            "save_sound_apps": user_config.get("save_sound_apps", "{}"),
            "sys_status_volume": user_config.get("sys_status_volume", 20),
            "sys_all_usb": user_config.get("sys_all_usb", True),
            "sys_battery_low_threshold": user_config.get("sys_battery_low_threshold", 20),
            "sys_battery_critical_threshold": user_config.get("sys_battery_critical_threshold", 10),
            "enable_audio_themes": user_config.get("enable_audio_themes", True),
            "progress_pan_mode": user_config.get("progress_pan_mode", "progress"),
            "progress_pan_range": user_config.get("progress_pan_range", 180),
            "progress_pitch_shift": user_config.get("progress_pitch_shift", True),
            # Audio ducking config
            "audio_ducking_enabled": user_config.get("audio_ducking_enabled", False),
            "audio_ducking_volume": user_config.get("audio_ducking_volume", 30),
            "ducking_categories": user_config.get("ducking_categories", '{"theme_sounds":true,"typing_sounds":true,"earcons":true,"browsernav":true,"sentencenav":true,"textnav":true,"ui_beeps":true}'),
            # Navigation Layer config
            "navLayerPassThrough": user_config.get("navLayerPassThrough", False),
            "navLayerTimeout": user_config.get("navLayerTimeout", False),
            "navLayerPlaySounds": user_config.get("navLayerPlaySounds", False),
            "navLayerEnabledModes": user_config.get("navLayerEnabledModes", '["character","word","line","sentence","paragraph"]'),
            # unspoken player config (rarely changes mid-session)
            "output_mode": user_config.get("output_mode", "stereo"),
            "typing_sounds_spatial": user_config.get("typing_sounds_spatial", False),
            "typing_sounds_spatial_smart": user_config.get("typing_sounds_spatial_smart", False),
            "UnspokenReverb": unspoken_cfg.get("Reverb", False),
            "SmoothPanning": unspoken_cfg.get("SmoothPanning", False),
            "noSounds": unspoken_cfg.get("noSounds", False),
            "TrimSilence": unspoken_cfg.get("TrimSilence", False),
            "TrimSilenceThreshold": unspoken_cfg.get("TrimSilenceThreshold", 0.01),
            "SmartVolume": unspoken_cfg.get("SmartVolume", False),
            "SmartVolumePeak": unspoken_cfg.get("SmartVolumePeak", 0.8),
            "SmoothEnvelope": unspoken_cfg.get("SmoothEnvelope", False),
            "SmoothEnvelopeAttack": unspoken_cfg.get("SmoothEnvelopeAttack", 5),
            "SmoothEnvelopeRelease": unspoken_cfg.get("SmoothEnvelopeRelease", 50),
            "NoiseGate": unspoken_cfg.get("NoiseGate", False),
            "NoiseGateThreshold": unspoken_cfg.get("NoiseGateThreshold", 0.02),
            "NoiseGateAttack": unspoken_cfg.get("NoiseGateAttack", 5),
            "NoiseGateRelease": unspoken_cfg.get("NoiseGateRelease", 50),
            "BassBoost": unspoken_cfg.get("BassBoost", False),
            "BassBoostGain": unspoken_cfg.get("BassBoostGain", 3),
            "BassBoostCutoff": unspoken_cfg.get("BassBoostCutoff", 200),
            "HRTF": unspoken_cfg.get("HRTF", True),
            "AudioCache": unspoken_cfg.get("AudioCache", True),
            "enable_ffmpeg": user_config.get("enable_ffmpeg", False),
            "convert_target": user_config.get("convert_target", "wav"),
            "auto_convert_non_native": user_config.get("auto_convert_non_native", False),
        }
        if self.player is not None:
            self.player._cached_config = self._cached_config
        if self._system_monitor is not None:
            self._system_monitor._cached_config = self._cached_config
        self._note_typing_sound_source()

    def _note_typing_sound_source(self) -> None:
        """Say the new typing sound source once, when it actually changes."""
        source = self._cached_config.get(
            "typing_sound_source", TYPING_SOUND_SOURCE_PACK
        )
        previous = getattr(self, "_typing_source_seen", None)
        self._typing_source_seen = source
        if previous is None or previous == source:
            return
        label = TYPING_SOUND_SOURCE_LABELS.get(source, source)
        log.info("AudioThemes: typing sound source changed to %s", source)
        try:
            import ui
            ui.message(_("Typing sound source: {source}").format(source=label))
        except Exception:
            log.debug(
                "AudioThemes: could not announce the typing sound source",
                exc_info=True,
            )

    def _refresh_dependent_caches(self) -> None:
        try:
            from .emoji_handler import refreshCachedConfig as _refreshEmojiConfig
            _refreshEmojiConfig()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from .phoneticPunctuation import refreshCachedConfig as _refreshPpConfig
            _refreshPpConfig()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from .frenzy import refreshFrenzyCachedConfig
            refreshFrenzyCachedConfig()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from .commands import refreshCommandsCachedConfig
            refreshCommandsCachedConfig()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from .browserNavEngine.beeper import refreshBeeperOutputDevice
            refreshBeeperOutputDevice()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from .browserNavEngine.quickJump import refreshQjOutputDevice
            refreshQjOutputDevice()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        # The theme player holds its own wave players, opened on the device that
        # was configured when they were created.  They are not NVDA's players, so
        # nothing else moves them when the user changes the output device; the
        # beeper and quickJump above already re-read it, and this is the same
        # rule for the player that carries every role and navigation sound.
        try:
            player = self.player
            if player is not None and hasattr(player, "refresh_output_device"):
                player.refresh_output_device()
        except Exception:
            log.debug("AudioThemes: swallowed Exception refreshing the theme output device")
        try:
            from . import utils
            utils._set_cached_output_mode(self._cached_config.get("output_mode", "stereo"))
            utils.refreshPpConfigCache()
            utils.refresh_needs_window_title()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from . import sentenceNavEngine
            sentenceNavEngine._refresh_doc_formatting()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from .browserNavEngine import _bne_refresh_doc_formatting
            _bne_refresh_doc_formatting()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        try:
            from .browserNavEngine.addonConfig import refreshBNEConfigCache
            refreshBNEConfigCache()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")
        # Cache module references for _hook_getSpeechTextForProperties hot path
        try:
            from . import frenzy as _f
            from . import utils as _u
            self._frenzy_mod = _f
            self._utils_mod_cache = _u
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.configure")

    def _sync_system_status_monitor(self) -> None:
        """Run the system status monitor only while system sounds are on.

        The monitor is a Win32 window with a message loop and two timers
        (battery every 30 s, network every 15 s).  It used to start on every
        startup whatever the setting, so the add-on kept a thread and two timers
        alive for sounds the user had switched off.
        """
        if self._closed:
            return
        enabled = bool(self._cached_config.get("sys_status_enabled", False))
        if enabled:
            if self._system_monitor is None:
                self._start_system_status_monitoring()
            return
        if self._system_monitor is not None:
            try:
                self._system_monitor.stop()
            except Exception:
                log.debug("AudioThemes: swallowed Exception stopping the system monitor")
            self._system_monitor = None

    def _start_system_status_monitoring(self) -> None:
        # A deferred CallLater may fire after close(); never resurrect the monitor.
        if self._closed:
            return
        try:
            from .systemStatus import SystemStatusMonitor
            self._system_monitor = SystemStatusMonitor(self._play_system_sound, self._cached_config)
            self._system_monitor.start()
        except Exception as e:
            log.warning(f"Failed to start system status monitor: {e}", exc_info=True)

    def _is_app_disabled_for_category(self, category: str) -> bool:
        app_name = getattr(self, '_current_app_name', None)
        if not app_name or not self.disabled_apps:
            return False
        if not any(p in app_name.lower() for p in self.disabled_apps):
            return False
        global _is_sound_suppressed_cache
        if _is_sound_suppressed_cache is None:
            from .utils import is_sound_suppressed
            _is_sound_suppressed_cache = is_sound_suppressed
        return _is_sound_suppressed_cache(category)

    def _play_system_sound(self, sound_key: str) -> None:
        if not self._cached_config.get("sys_status_enabled", False):
            return
        if not self.enabled or self.active_theme is None:
            return
        try:
            if self._ensure_player() is None:
                return
        except Exception:
            log.warning("AudioThemes: failed to initialize player", exc_info=True)
            return
        cfg = self._cached_config
        if sound_key == SpecialProps.sys_ac_plug or sound_key == SpecialProps.sys_ac_unplug:
            if not cfg.get("sys_ac_enabled", True):
                return
        elif sound_key in (SpecialProps.sys_battery_low, SpecialProps.sys_battery_critical, SpecialProps.sys_battery_full):
            if not cfg.get("sys_battery_enabled", True):
                return
        elif sound_key in (SpecialProps.sys_usb_plug, SpecialProps.sys_usb_unplug):
            if not cfg.get("sys_usb_enabled", True):
                return
        elif sound_key in (SpecialProps.sys_volume_plug, SpecialProps.sys_volume_unplug):
            if not cfg.get("sys_volume_enabled", True):
                return
        elif sound_key in (SpecialProps.sys_network_connect, SpecialProps.sys_network_disconnect):
            if not cfg.get("sys_network_enabled", True):
                return
        elif sound_key in (SpecialProps.sys_wake, SpecialProps.sys_sleep):
            if not cfg.get("sys_wake_enabled", True):
                return
        if self._is_app_disabled_for_category("theme_sounds"):
            return
        theme = self.get_theme_for_app(getattr(self, '_current_app_name', None))
        if not theme:
            return
        sounds = theme.sounds
        sound_obj = sounds.get(sound_key)
        if sound_obj is None:
            app = getattr(self, "_current_app_name", None)
            app_map = self._app_sound_overrides.get(str(app).lower(), {}) if app else {}
            if isinstance(app_map, dict):
                raw = None
                _keys_to_try = [str(sound_key.value), str(sound_key), getattr(sound_key, "name", None)]
                _rn = role_int_to_name.get(sound_key.value if hasattr(sound_key, "value") else sound_key)
                if _rn:
                    _keys_to_try.append(_rn)
                for _k in _keys_to_try:
                    if _k is not None and _k in app_map:
                        raw = app_map[_k]
                        break
                target = None
                if isinstance(raw, int) and not isinstance(raw, bool):
                    target = raw
                elif isinstance(raw, str):
                    target = role_name_to_int.get(raw.lower())
                    if target is None:
                        try:
                            target = int(raw)
                        except (ValueError, TypeError):
                            target = None
                if target is not None:
                    sound_obj = sounds.get(target)
        if sound_obj is None:
            return
        try:
            self.player.play({"name": str(sound_key.value), "role": 0, "system_sound": True, "volume_override": cfg.get("sys_status_volume", 20) / 100.0}, sound_obj)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler._play_system_sound")

    def play(self, obj_info: Any, sound: Any, _pre_resolved_theme: Any = None) -> None:
        """
        Play a themed sound.  obj_info is a plain dict (no COM object).
        _pre_resolved_theme may be passed from playObject() to skip a redundant lookup.
        """
        force_3d = obj_info.get("force_3d", False) if isinstance(obj_info, dict) else False
        if not force_3d and (not self.enabled or (self.active_theme is None)):
            self._set_play_gate("themes-disabled")
            return
        try:
            self._ensure_player()
        except Exception:
            # Invisible before (debugWarning is below INFO): this is the single
            # most important failure path - no player means NO theme sound at
            # all, for as long as it stays broken.
            log.warning("AudioThemes: failed to initialize player", exc_info=True)
            self._set_play_gate("player-init-failed")
            return

        if not force_3d and self._is_app_disabled_for_category("theme_sounds"):
            self._set_play_gate("app-disabled")
            return

        if _pre_resolved_theme is not None:
            theme = _pre_resolved_theme
        else:
            app = obj_info.get("foreground_app") if isinstance(obj_info, dict) else getattr(self, '_current_app_name', None)
            theme = self.get_theme_for_app(app)
            if not theme:
                theme = self.active_theme

        if not theme:
            self._set_play_gate("no-theme")
            return

        sounds = theme.sounds
        sound_obj = sounds.get(sound)
        # Per-app sound overrides (non-mutating overlay): an app may remap a
        # sound key to another role key (int) or role name (str) without
        # editing the theme's sounds dict.
        if sound_obj is None and isinstance(obj_info, dict):
            app = obj_info.get("foreground_app") or getattr(self, "_current_app_name", None)
            app_map = self._app_sound_overrides.get(str(app).lower(), {}) if app else {}
            if isinstance(app_map, dict):
                # Accept several key forms: the integer value, the role name,
                # or the SpecialProps member name.
                raw = None
                _keys_to_try = []
                if hasattr(sound, "value"):
                    _keys_to_try.append(str(sound.value))
                _keys_to_try.append(str(sound))
                _name = getattr(sound, "name", None)
                if _name:
                    _keys_to_try.append(_name)
                    _keys_to_try.append(_name.lower())
                _rn = role_int_to_name.get(sound if isinstance(sound, int) else getattr(sound, "value", None))
                if _rn:
                    _keys_to_try.append(_rn)
                    _keys_to_try.append(_rn.lower())
                for _k in _keys_to_try:
                    if _k in app_map:
                        raw = app_map[_k]
                        break
                target = None
                if isinstance(raw, bool):
                    target = None
                elif isinstance(raw, int):
                    target = raw
                elif isinstance(raw, str):
                    target = role_name_to_int.get(raw.lower())
                    if target is None:
                        try:
                            target = int(raw)
                        except (ValueError, TypeError):
                            target = None
                if target is not None and target != sound:
                    sound_obj = sounds.get(target)
        # System sounds must not fall back to any other sound
        if sound_obj is None and isinstance(obj_info, dict) and obj_info.get("system_sound"):
            self._set_play_gate("missing-sound")
            return
        # Heading levels without a dedicated sound fall back to heading level 1,
        # then to the generic HEADING sound, so a theme that ships only
        # heading1.wav still voices every heading.
        if sound_obj is None:
            _heading_keys = (controlTypes.Role.HEADING,) + tuple(
                getattr(SpecialProps, f"heading{i}").value for i in range(1, 10)
            )
            if isinstance(sound, int) and sound in _heading_keys:
                sound_obj = sounds.get(SpecialProps.heading1)
                if sound_obj is None:
                    sound_obj = sounds.get(controlTypes.Role.HEADING)
        # Document-saved sound falls back to the notification sound, then to any
        # available sound, so a theme without document_saved.wav still voices it.
        if sound_obj is None and isinstance(sound, int) and sound == SpecialProps.document_saved:
            sound_obj = sounds.get(SpecialProps.notify)
            if sound_obj is None and sounds:
                sound_obj = next((s for s in sounds.values() if s is not None), None)
        fl_cfg = self._cached_config
        if sound_obj is None and isinstance(obj_info, dict):
            role = obj_info.get("role", 0)
            if role and sound in (SpecialProps.first, SpecialProps.last):
                fb = fl_cfg["firstlast_fallback"]
                if fb == "role":
                    sound_obj = sounds.get(role)
                elif fb == "first_available" and sounds:
                    sound_obj = next((s for s in sounds.values() if s is not None), None)
                elif fb == "custom_role":
                    name = fl_cfg["first_fallback_role_name" if sound == SpecialProps.first else "last_fallback_role_name"]
                    target = role_name_to_int.get(name)
                    if target is not None:
                        sound_obj = sounds.get(target)
        if sound_obj is None and isinstance(sound, int) and sound < STATE_OFFSET:
            sound_obj = role_family_sound(sounds, sound)
        if sound_obj is None and force_3d:
            sound_obj = sounds.get(controlTypes.Role.BUTTON)
            if sound_obj is None and sounds:
                sound_obj = next((s for s in sounds.values() if s is not None), None)
        if sound_obj is None and sounds:
            fb = fl_cfg["general_fallback"]
            if fb == "role":
                snd_role = obj_info.get("role", 0) if isinstance(obj_info, dict) else 0
                if snd_role:
                    sound_obj = sounds.get(snd_role)
            if sound_obj is None and fb in ("role", "first_available"):
                sound_obj = next((s for s in sounds.values() if s is not None), None)
            elif fb == "custom_role":
                name = fl_cfg["general_fallback_role_name"]
                target = role_name_to_int.get(name)
                if target is not None:
                    sound_obj = sounds.get(target)
        if sound_obj is None:
            self._set_play_gate("missing-sound")
            return
        try:
            self.player.play(obj_info, sound_obj)
        except Exception:
            log.warning(
                f"AudioThemes: failed to play sound {getattr(sound, 'name', sound)}",
                exc_info=True,
            )

    def _set_play_gate(self, gate: Any) -> None:
        """Record why a sound request was dropped, for check_playback_health().

        Every one of these returns used to be completely silent, so a theme
        sound that never reached the device left no trace in the log.
        """
        try:
            player = self.player
            if player is None:
                return
            player._last_request_time = time.monotonic()
            player._last_gate = gate
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler._set_play_gate")

    def get_theme_for_app(self, app_name: Any) -> Any:
        # Lock-free fast path: no profiles enabled (covers ~90% of calls).
        # _cached_config is an atomic reference swap, safe to read without lock.
        if not app_name or not self._cached_config.get("app_profiles_enabled", True):
            return self.active_theme
        with self._config_lock:
            app_name = app_name.lower()
            profile = self._app_profiles_cache.get(app_name)
            if profile is None:
                return self.active_theme
            target_folder = profile.get("theme") if isinstance(profile, dict) else (profile if isinstance(profile, str) else None)
            if target_folder and self.active_theme is not None:
                if target_folder == self.active_theme.folder:
                    return self.active_theme
                if target_folder in self._theme_cache:
                    return self._theme_cache[target_folder]
            else:
                return self.active_theme
        # Lock released before disk I/O / theme.load
        theme = self.get_theme_from_folder(target_folder)
        if theme and theme.exists():
            theme.load(
                self._ensure_player(),
                reuse=True,
                audio_sig=self._audio_settings_signature,
                lazy=True,
            )
            self._start_theme_prefetch(theme)
            with self._config_lock:
                # Re-check cache (another thread may have loaded it)
                if target_folder not in self._theme_cache:
                    if len(self._theme_cache) >= 64:
                        self._theme_cache.pop(next(iter(self._theme_cache)))
                    self._theme_cache[target_folder] = theme
            return theme
        return self.active_theme

    def play_theme_sound(self, sound_name: str, angle_x: float = 0, angle_y: float = 0) -> bool:
        if not self.enabled or (self.active_theme is None):
            return False
        try:
            if self._ensure_player() is None:
                return False
        except Exception:
            log.warning("AudioThemes: failed to initialize player", exc_info=True)
            return False

        if self._is_app_disabled_for_category("theme_sounds"):
            return False

        theme = self.get_theme_for_app(getattr(self, '_current_app_name', None))
        if not theme:
            return False

        available = getattr(theme, 'available_files', set())

        # Resolve the actual stored file. After a format conversion the sound
        # may live under a different extension than ".wav" (e.g. button.flac),
        # so match by filename stem against the indexed files when the exact
        # requested name is absent.
        resolved = resolve_theme_sound_name(available, sound_name)
        if resolved is None:
            return False

        sound_path = os.path.join(theme.directory, resolved)

        try:
            self.player.play_file(
                sound_path,
                audio3d=bool(angle_x or angle_y),
                angle_x=angle_x,
                angle_y=angle_y,
                theme_sound=True,
            )
        except Exception:
            return False
        return True

    def get_earcon_angles(self) -> tuple[float, float]:
        try:
            from . import _latest_earcon_angles
            return _latest_earcon_angles
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.get_earcon_angles")
        try:
            focus = api.getFocusObject()
            obj = focus
            location = getattr(obj, 'location', None)
            if not location:
                return 0.0, 0.0
            desktop_max_x = 1920
            desktop_max_y = 1080
            try:
                from . import _cached_desktop_location
                if _cached_desktop_location:
                    desktop_max_x = _cached_desktop_location[2] if _cached_desktop_location[2] else 1920
                    desktop_max_y = _cached_desktop_location[3] if _cached_desktop_location[3] else 1080
            except Exception:
                try:
                    desk_location = api.getDesktopObject().location
                    desktop_max_x = desk_location[2] if desk_location else 1920
                    desktop_max_y = desk_location[3] if desk_location else 1080
                except Exception:
                    log.debug("AudioThemes: swallowed Exception in handler.get_earcon_angles")
            obj_x = location[0] + (location[2] / 2.0)
            obj_y = location[1] + (location[3] / 2.0)
            if desktop_max_x == 0 or desktop_max_y == 0:
                return 0.0, 0.0
            angle_x = ((obj_x - desktop_max_x / 2.0) / desktop_max_x) * 180.0
            percent = (desktop_max_y - obj_y) / desktop_max_y
            angle_y = 50.0 * percent + (-40.0)
            angle_x = max(-90.0, min(90.0, angle_x))
            angle_y = max(-90.0, min(90.0, angle_y))
            return angle_x, angle_y
        except Exception:
            return 0.0, 0.0

    def play_clipboard_sound(self, special_prop: Any, volume: Any = None) -> bool:
        if not self.enabled or self.active_theme is None:
            return False
        try:
            if self._ensure_player() is None:
                return False
        except Exception:
            log.warning("AudioThemes: failed to initialize player", exc_info=True)
            return False
        theme = self.active_theme
        sound_obj = theme.sounds.get(special_prop)
        if sound_obj is None:
            return False
        vol = (volume if volume is not None
               else self._cached_config.get("clipboard_volume", 20))
        try:
            self.player.play(
                {"name": str(special_prop.value), "role": 0, "system_sound": True,
                 "volume_override": vol / 100.0},
                sound_obj
            )
        except Exception:
            log.debug("AudioThemes: swallowed Exception in handler.play_clipboard_sound")
        return True

    def _typing_sound_cache(self, typing_dir: str) -> Any:
        """Files of one typing sound folder, cached until the caches clear."""
        with _typing_dir_cache_lock:
            cache = _typing_dir_cache.get(typing_dir)
        if cache is not None:
            return cache
        if os.path.isdir(typing_dir):
            try:
                files = [
                    f for f in os.listdir(typing_dir)
                    if os.path.splitext(f)[1].lower().lstrip('.') in SUPPORTED_FILE_TYPES
                ]
            except OSError:
                files = []
            cache = {
                'files': files,
                'valid_choices': [
                    f for f in files
                    if os.path.splitext(f)[0].lower() not in SPECIAL_TYPING_FILES
                ]
            }
        else:
            cache = {'files': [], 'valid_choices': []}
        with _typing_dir_cache_lock:
            if len(_typing_dir_cache) > 32:
                _typing_dir_cache.pop(next(iter(_typing_dir_cache)))
            _typing_dir_cache[typing_dir] = cache
        return cache

    def _report_typing_pack_fallback(self, selected_pack: str, reason: str, typing_dirs: list[str]) -> None:
        """Tell the user, once, why another folder plays the typing sounds."""
        fallback = os.path.basename(typing_dirs[0]) if typing_dirs else ""
        if reason == typing_pack_storage.FALLBACK_THEME:
            message = _(
                "Typing sound pack {pack} is not installed. Using the theme's typing sounds instead."
            ).format(pack=selected_pack)
        elif reason == typing_pack_storage.THEME_MISSING:
            message = _("This theme has no typing sounds. Using {fallback} instead.").format(
                fallback=fallback
            )
        elif reason == typing_pack_storage.NONE:
            # Reuses the string the pack-cycle script already uses.
            message = _("No typing sound packs available")
        else:
            message = _(
                "Typing sound pack {pack} is not installed. Using {fallback} instead."
            ).format(pack=selected_pack, fallback=fallback)
        reported: set[tuple[str, str, str]] | None = getattr(self, "_typing_pack_reports", None)
        if reported is None:
            reported = set()
            self._typing_pack_reports = reported
        key = (selected_pack, reason, fallback)
        if key in reported:
            return
        reported.add(key)
        log.warning("AudioThemes: typing sound fallback (%s): %s", reason, message)
        try:
            import ui
            ui.message(message)
        except Exception:
            log.debug(
                "AudioThemes: could not announce the typing sound fallback", exc_info=True
            )

    def get_typing_pack_for_app(self, app_name: Any) -> Any:
        global_pack = self._cached_config.get("typing_sound_pack", DEFAULT_TYPING_PACK)
        # Lock-free fast path: no profiles enabled (covers ~90% of calls).
        if not app_name or not self._cached_config.get("app_profiles_enabled", True):
            return global_pack
        with self._config_lock:
            app_name = app_name.lower()
            profile = self._app_profiles_cache.get(app_name)
            if isinstance(profile, dict):
                pack = profile.get("typing_pack")
                if pack:
                    return pack
            return global_pack

    def play_typing_sound(self, ch: Any = None, vkCode: Any = None, extended: Any = None) -> None:
        try:
            self._play_typing_sound_inner(ch, vkCode, extended)
        except Exception as e:
            log.warning(f"play_typing_sound failed: {e}")

    def _play_typing_sound_inner(
        self, ch: Any = None, vkCode: Any = None, extended: Any = None
    ) -> None:
        if not self._cached_config.get("typing_sounds", False):
            return
        if not self.enabled or (self.active_theme is None):
            return
        try:
            if self._ensure_player() is None:
                return
        except Exception:
            log.warning("AudioThemes: failed to initialize player", exc_info=True)
            return
        # Debounce: prevent same key sound from playing twice rapidly (keyDown + typedCharacter overlap)
        now = time.monotonic()
        if (now - self._last_typing_time) < 0.05 and self._last_typing_vk == vkCode:
            return
        self._last_typing_time = now
        self._last_typing_vk = vkCode
            
        foreground_app = getattr(self, '_current_app_name', None)
        if self._is_app_disabled_for_category("typing_sounds"):
            return

        theme = self.get_theme_for_app(foreground_app)
        if theme is None:
            return

        # Which folder plays is the user's choice (typing_sound_source):
        # "pack" (default) = the selected pack always wins, "theme" = the
        # theme's own typingSounds folder, "mix" = the theme's sounds first and
        # the pack for the rest.  A per-app profile may store the theme
        # sentinel, which forces the theme for that app.
        selected_pack = self.get_typing_pack_for_app(foreground_app)
        theme_typing_dir = os.path.join(theme.directory, "typingSounds")
        source = normalize_typing_sound_source(
            self._cached_config.get("typing_sound_source")
        )
        # One stat per folder per keystroke is too much: the decision is cached
        # until the caches are cleared (any configure() clears them, and every
        # pack, source or theme change goes through configure()).
        cache_key = ("typing-dirs", selected_pack, theme_typing_dir, source)
        with _typing_dir_cache_lock:
            resolved = _typing_dir_cache.get(cache_key)
        if resolved is None:
            resolved = resolve_typing_sound_dirs(
                selected_pack, theme_typing_dir, source=source
            )
            with _typing_dir_cache_lock:
                if len(_typing_dir_cache) > 32:
                    _typing_dir_cache.pop(next(iter(_typing_dir_cache)))
                _typing_dir_cache[cache_key] = resolved
        typing_dirs, reason = resolved
        if reason in _TYPING_PACK_FALLBACK_REASONS:
            self._report_typing_pack_fallback(selected_pack, reason, typing_dirs)

        sound_path = pick_typing_sound(
            [(directory, self._typing_sound_cache(directory)) for directory in typing_dirs],
            vkCode,
        )
        if sound_path:
            self.player.play_file(
                sound_path,
                volume=self._cached_config.get("typing_sounds_volume", 10),
                audio3d=False,
                ch=ch,
                vkCode=vkCode,
                extended=extended
            )

    @classmethod
    def get_theme_from_folder(cls, folderpath: str) -> Any:
        """Read one theme folder.  Never writes: listing is a read.

        A folder without info.json used to get one created just by being
        listed, so opening the settings dialog (or starting NVDA, which lists
        the themes for the migration) wrote into the user's themes folder.  The
        folder name is a fine display name for such a theme.
        """
        expected = os.path.join(THEMES_DIR, folderpath)
        if not os.path.isdir(expected):
            return None
        folder_name = os.path.basename(os.path.normpath(expected))
        info_file = os.path.join(expected, INFO_FILE_NAME)
        info = cls.load_info_file(info_file) if os.path.isfile(info_file) else {}
        if not isinstance(info, dict):
            info = {}
        name = _info_text(info.get("name"), folder_name)
        return AudioTheme(
            directory=expected,
            name=name,
            author=_info_text(info.get("author"), "Unknown"),
            summary=_info_text(info.get("summary"), name),
        )

    @classmethod
    def get_installed_themes(cls) -> list[Any]:
        global _last_themes_dir_stat
        # One stat of the themes folder per listing.  A theme folder added by
        # hand (copied from another machine, restored from a backup) is listed
        # the next time anything asks for the themes, instead of only after the
        # next NVDA restart: the cache used to be dropped by the add-on's own
        # install and remove, and by nothing else.
        dir_stat = _theme_folder_stat(THEMES_DIR)
        if cls._installed_themes_cache is not None and dir_stat != _last_themes_dir_stat:
            cls._installed_themes_cache = None
        _last_themes_dir_stat = dir_stat
        if cls._installed_themes_cache is not None:
            return list(cls._installed_themes_cache)
        result = []
        try:
            entries = os.listdir(THEMES_DIR)
        except OSError:
            return []
        for folder in entries:
            if folder.startswith("."):
                # Our own staging and replaced-copy folders: a theme the user
                # installs never starts with a dot (_sanitize_folder_name
                # strips leading dots), so these are never listed as themes.
                continue
            try:
                theme = cls.get_theme_from_folder(folder)
            except Exception:
                log.warning(f"AudioThemes: failed to load theme from {folder}")
                continue
            if theme is None:
                continue
            result.append(theme)
        cls._installed_themes_cache = result
        return list(result)

    @classmethod
    def _invalidate_themes_cache(cls) -> None:
        cls._installed_themes_cache = None

    @staticmethod
    def _sanitize_folder_name(name: str) -> str:
        """A safe folder name for a theme or pack, keeping its own script.

        Letters and digits of every script are kept: an Arabic, Hebrew or CJK
        theme name used to collapse to "Theme", so the second theme with a
        name in that script landed in the same folder and replaced the first.
        """
        text = str(name).strip()
        cleaned = "".join(c if (c.isalnum() or c in "_-.") else "_" for c in text)
        # A folder name must never resolve outside its parent. Collapse any run
        # of dots and drop leading/trailing dots and underscores so that ".",
        # ".." and hidden/traversal names can no longer be produced.
        while ".." in cleaned:
            cleaned = cleaned.replace("..", ".")
        cleaned = cleaned.strip("._")
        if len(cleaned) > _FOLDER_NAME_MAX_LENGTH:
            cleaned = cleaned[:_FOLDER_NAME_MAX_LENGTH].rstrip("._")
        if cleaned.split(".")[0].upper() in _WINDOWS_RESERVED_NAMES:
            cleaned = "_" + cleaned
        return cleaned or "Theme"

    @classmethod
    def _confirm_replace(cls, target_path: str) -> bool:
        """Ask before replacing something that is already installed.

        Returns True when the caller may remove what is there.  A user who says
        no, or closes the dialog, keeps what they have: nothing is removed and
        the install is cancelled.
        """
        if not os.path.isdir(target_path):
            return True
        name = os.path.basename(os.path.normpath(target_path))
        try:
            import gui
            import wx
        except Exception:
            log.debug("AudioThemes: no dialog available for the replace confirmation")
            return False
        # Translators: asked before an installed theme or typing pack is replaced
        message = _(
            "{name} is already installed. Replacing it removes the installed copy. Continue?"
        ).format(name=name)
        # Translators: title of the replace confirmation dialog
        title = _("Replace installed item?")
        try:
            answer = wx.MessageBox(
                message, title, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, gui.mainFrame
            )
        except Exception:
            log.debug("AudioThemes: the replace confirmation could not be shown")
            return False
        return answer == wx.YES

    @classmethod
    def _discard_extraction(cls, path: str) -> None:
        """Remove our own staging folder after a refused or failed install."""
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
        except Exception:
            log.debug("AudioThemes: swallowed Exception cleaning a theme install")

    #: Files moved aside as unreadable by the last install, and where they went,
    #: for the caller to report.  Nothing is ever deleted: they are the user's.
    last_dropped_files: ClassVar[tuple] = ()
    last_dropped_folder: ClassVar[str] = ""

    @classmethod
    def _swap_into_place(cls, staged_path: str, target_path: str) -> bool:
        """Put a fully staged theme or pack at target_path, keeping the old one.

        The installed copy is renamed aside first, the staged copy takes its
        place, and the old copy is deleted only after that second move worked.
        A failure at any point puts the old copy back, so an interrupted or
        refused replace leaves the user with what they had instead of nothing.
        The backup lives beside the target (same volume, so the rename is a
        move and not a copy) under a dot name the theme and pack listings skip.
        """
        backup = os.path.join(
            os.path.dirname(target_path), ".replaced-" + uuid4().hex[:8]
        )
        moved_old = False
        try:
            if os.path.exists(target_path):
                os.rename(target_path, backup)
                moved_old = True
            os.rename(staged_path, target_path)
        except OSError:
            log.warning(
                "AudioThemes: could not put the new copy at %s; keeping what was there",
                target_path,
                exc_info=True,
            )
            if moved_old and not os.path.exists(target_path):
                try:
                    os.rename(backup, target_path)
                except OSError:
                    log.error(
                        "AudioThemes: could not restore %s; its previous copy is at %s",
                        target_path,
                        backup,
                        exc_info=True,
                    )
            return False
        if moved_old:
            try:
                shutil.rmtree(backup)
            except OSError:
                log.warning(
                    "AudioThemes: could not delete the replaced copy %s",
                    backup,
                    exc_info=True,
                )
        return True

    @classmethod
    def install_audio_themePackage(cls, theme_pack: Any, display_name: str | None = None) -> bool:
        """Install a theme package.

        ``display_name`` is the name the caller already knows (the store entry),
        used when the package itself does not name the theme.  A package with
        no usable name used to land in a 32-character hex folder and be listed
        under that hex string, or under the temporary download file's name.
        """
        cls._invalidate_themes_cache()
        identified_path = os.path.join(THEMES_DIR, uuid4().hex).lower()
        archive_name = ""
        try:
            with ZipFile(theme_pack, "r") as pack:
                infolist = validate_archive(pack)
                if not infolist:
                    return False
                if infolist[0].is_dir():
                    archive_name = infolist[0].orig_filename.strip("/").split("/")[0]
                    cls._install_legacy(pack, identified_path)
                else:
                    safe_extract_archive(pack, identified_path)
        except Exception as e:
            log.warning(f"AudioThemes: theme package rejected ({e})")
            cls._discard_extraction(identified_path)
            return False
        # One corrupt file must not leave a silently incomplete theme: the
        # files that cannot be decoded are counted here, so the caller can tell
        # the user instead of saying nothing.  They are not moved: this is the
        # install path, and installing a package must not rearrange the files
        # the user just imported.
        dropped = drop_unreadable_audio(identified_path, move_aside=False)
        cls.last_dropped_files = tuple(dropped)
        cls.last_dropped_folder = (
            os.path.join(identified_path, DROPPED_FOLDER_NAME) if dropped else ""
        )
        info_file = os.path.join(identified_path, INFO_FILE_NAME)
        theme_info = cls.load_info_file(info_file) if os.path.isfile(info_file) else {}
        if not isinstance(theme_info, dict):
            theme_info = {}
        theme_name = str(theme_info.get("name") or "").strip()
        if not theme_name:
            # In order: the name the caller knows, the package's own top-level
            # folder, then the file name the user chose.
            theme_name = (
                str(display_name or "").strip()
                or archive_name
                or os.path.splitext(os.path.basename(str(theme_pack)))[0]
            )
        safe_name = cls._sanitize_folder_name(theme_name)
        if theme_name.lower() == "default":
            safe_name = "Default"
        target_path = os.path.join(THEMES_DIR, safe_name)
        if not is_within(THEMES_DIR, target_path):
            cls._discard_extraction(identified_path)
            return False
        if not cls._confirm_replace(target_path):
            # The user kept what they had: drop our own extraction and stop.
            cls._discard_extraction(identified_path)
            return False
        if not cls._swap_into_place(identified_path, target_path):
            cls._discard_extraction(identified_path)
            return False
        info_path = os.path.join(target_path, INFO_FILE_NAME)
        if not str(theme_info.get("name") or "").strip():
            # Keep the name the theme was installed under, so the list does not
            # fall back to a folder name the sanitizer produced.
            theme_info = dict(theme_info)
            theme_info["name"] = theme_name
            theme_info.setdefault("author", "Unknown")
            theme_info.setdefault("summary", theme_name)
            cls.write_info_file(info_path, theme_info)
        return True

    @classmethod
    def _copy_theme_folder(cls, source_path: str, target_path: str) -> bool:
        """Copy a theme folder without following symlinks, within the caps.

        shutil.copytree followed a symlink and copied whatever it pointed at
        (another drive, a network share) with no limit at all, on the main
        thread.  The caps are the ones an archive import already has, so the
        same theme is accepted or refused whichever way it is imported.
        """
        copied = 0
        total = 0
        try:
            # copytree created the target even for an empty source; keep that
            # so a theme folder with no sounds yet still installs.
            os.makedirs(target_path, exist_ok=True)
            for base, dirnames, filenames in os.walk(source_path, followlinks=False):
                dirnames[:] = [
                    name for name in dirnames
                    if not os.path.islink(os.path.join(base, name))
                ]
                for name in filenames:
                    source_file = os.path.join(base, name)
                    if os.path.islink(source_file):
                        continue
                    copied += 1
                    if copied > ARCHIVE_MAX_ENTRIES:
                        log.warning(
                            "AudioThemes: theme folder has more than %d files",
                            ARCHIVE_MAX_ENTRIES,
                        )
                        return False
                    try:
                        total += os.path.getsize(source_file)
                    except OSError:
                        continue
                    if total > ARCHIVE_MAX_TOTAL_BYTES:
                        log.warning(
                            "AudioThemes: theme folder is larger than %d bytes",
                            ARCHIVE_MAX_TOTAL_BYTES,
                        )
                        return False
                    target_file = os.path.join(
                        target_path, os.path.relpath(source_file, source_path)
                    )
                    os.makedirs(os.path.dirname(target_file), exist_ok=True)
                    shutil.copy2(source_file, target_file)
        except OSError:
            log.warning("AudioThemes: could not copy the theme folder", exc_info=True)
            return False
        return True

    @classmethod
    def install_audio_themeFolder(cls, source_path: str) -> bool:
        cls._invalidate_themes_cache()
        staging = None
        try:
            folder_name = os.path.basename(os.path.normpath(source_path))
            safe_name = cls._sanitize_folder_name(folder_name)
            target_path = os.path.join(THEMES_DIR, safe_name)
            if not is_within(THEMES_DIR, target_path):
                return False
            if not cls._confirm_replace(target_path):
                return False
            # Copy into our own staging folder first: the installed theme is
            # only touched once the new copy is complete, so a full disk or a
            # locked file can no longer take the old theme with it.
            staging = os.path.join(THEMES_DIR, ".staging-" + uuid4().hex[:8])
            if not cls._copy_theme_folder(source_path, staging):
                cls._discard_extraction(staging)
                return False
            if not cls._swap_into_place(staging, target_path):
                cls._discard_extraction(staging)
                return False
            info_file = os.path.join(target_path, INFO_FILE_NAME)
            if not os.path.isfile(info_file):
                info = {"name": folder_name, "author": "Unknown", "summary": folder_name}
                cls.write_info_file(info_file, info)
            return True
        except Exception as e:
            log.warning(f"AudioThemes: theme folder rejected ({e})")
            if staging is not None:
                cls._discard_extraction(staging)
            return False

    @classmethod
    def install_typing_soundPackage(cls, pack_path: Any) -> bool:
        pack_name = "Imported_" + uuid4().hex[:8]
        staging = None
        try:
            with ZipFile(pack_path, "r") as pack:
                infolist = validate_archive(pack)
                if not infolist:
                    return False
                names = pack.namelist()
                info_name = "info.json" if "info.json" in names else None
                if info_name is None:
                    # A pack may wrap everything in a single folder
                    # (navigation-sounds style): read info.json from there.
                    for n in names:
                        parts = n.split("/", 1)
                        if len(parts) == 2 and parts[1] == "info.json":
                            info_name = n
                            break
                if info_name is not None:
                    try:
                        info_data = json.loads(pack.read(info_name).decode("utf-8"))
                        raw_name = info_data.get("name", pack_name) if isinstance(info_data, dict) else pack_name
                        if isinstance(raw_name, str) and raw_name.strip():
                            pack_name = raw_name
                    except Exception:
                        log.debug("AudioThemes: swallowed Exception in handler.install_typing_soundPackage")
                elif infolist and infolist[0].is_dir():
                    pack_name = infolist[0].orig_filename.strip("/")

                # Packs go to the user configuration folder, never inside the
                # add-on: NVDA replaces the add-on folder on every update, which
                # is how every imported pack used to disappear (issue #4).
                typing_root = os.path.abspath(TYPING_SOUNDS_DIR)
                safe_name = cls._sanitize_folder_name(pack_name)
                typing_dir = os.path.abspath(os.path.join(typing_root, safe_name))
                # The old code fed the raw package name into shutil.rmtree, so
                # a crafted name like ".." could delete an arbitrary directory.
                # Never let the resolved directory escape the pack root.
                if typing_dir == typing_root or not is_within(typing_root, typing_dir):
                    typing_dir = os.path.join(typing_root, "Imported_" + uuid4().hex[:8])

                if not cls._confirm_replace(typing_dir):
                    return False
                # Extract into a staging folder and swap it in: the pack that
                # is installed now stays until the new one is complete.
                staging = os.path.join(typing_root, ".staging-" + uuid4().hex[:8])
                os.makedirs(staging)
                safe_extract_archive(pack, staging)

                contents = os.listdir(staging)
                if len(contents) == 1:
                    inner_path = os.path.join(staging, contents[0])
                    if os.path.isdir(inner_path):
                        for item in os.listdir(inner_path):
                            shutil.move(os.path.join(inner_path, item), staging)
                        os.rmdir(inner_path)
                if not cls._swap_into_place(staging, typing_dir):
                    cls._discard_extraction(staging)
                    return False
            return True
        except Exception as e:
            log.warning(f"AudioThemes: typing sound package rejected ({e})")
            if staging is not None:
                cls._discard_extraction(staging)
            return False

    @classmethod
    def _install_legacy(cls, pack: Any, final_dst: str) -> None:
        """Extract a package whose entries sit under one top-level folder.

        The top-level folder is stripped and everything under it keeps its own
        relative path.  Flattening every entry to its bare file name put a
        typingSounds/ sound in the theme root, where it matched no role, and let
        two files with the same name overwrite each other without a word.
        """
        pack_infolist = pack.infolist()
        if not pack_infolist:
            return
        prefix = pack_infolist[0].orig_filename.strip("/").split("/")[0]
        try:
            os.mkdir(final_dst)
        except OSError:
            return
        for zinfo in pack_infolist[1:]:
            rel = zinfo.filename.replace("\\", "/")
            if not rel or rel.endswith("/"):
                continue
            if prefix and rel.startswith(prefix + "/"):
                rel = rel[len(prefix) + 1:]
            target = safe_archive_target(final_dst, rel)
            if target is None or not is_within(final_dst, target):
                continue
            try:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as soundfile:
                    soundfile.write(pack.read(zinfo))
            except OSError:
                continue
        info_file = os.path.join(final_dst, INFO_FILE_NAME)
        theme_info = cls.load_info_file(info_file)
        if "name" not in theme_info:
            theme_info["name"] = prefix
            cls.write_info_file(info_file, theme_info)

    @staticmethod
    def remove_audio_theme(theme: AudioTheme) -> bool:
        """Delete a theme folder.  False when its files could not be removed.

        shutil.rmtree raised on a read-only or locked file, so the exception
        left the settings dialog through the event handler, the user saw
        nothing, and the theme stayed behind half deleted.
        """
        AudioThemesHandler._invalidate_themes_cache()
        if theme.name == "Default":
            config.conf["audiothemes"]["default_theme_deleted"] = True
        theme.deactivate()
        if not theme.directory:
            return True
        try:
            shutil.rmtree(theme.directory)
        except OSError:
            log.warning(
                "AudioThemes: could not delete the theme folder %s",
                theme.directory,
                exc_info=True,
            )
            return False
        return True

    @staticmethod
    def load_info_file(info_file: str) -> dict[str, Any]:
        try:
            with open(info_file, "r", encoding="utf8") as f:
                return json.load(f)
        except Exception:
            return {}

    @staticmethod
    def write_info_file(file_path: str, data: dict[str, Any]) -> None:
        try:
            with open(file_path, "w", encoding="utf8") as f:
                json.dump(data, f)
        except OSError:
            log.debug("AudioThemes: swallowed OSError in handler.write_info_file")

    @staticmethod
    def make_zip_file(output_filename: str, source_dir: str) -> None:
        with ZipFile(output_filename, "w", ZIP_DEFLATED) as zip:
            try:
                entries = os.listdir(source_dir)
            except OSError:
                return
            for filename in entries:
                file = os.path.join(source_dir, filename)
                if os.path.isfile(file):
                    zip.write(file, filename)


def get_typing_sound_packs() -> list[Any]:
    """Every installed typing sound pack: user packs first, then bundled."""
    return list_typing_sound_packs()
