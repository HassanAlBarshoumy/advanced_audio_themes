# coding: utf-8


# This file is covered by the GNU General Public License.

"""
  Audio Themes Add-on — Unified Edition
  ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
  This add-on creates a virtual audio display that plays sounds when focusing or navigating objects.
  It also enables the user to activate, install, remove, edit, create, and distribute audio theme packages.

  CREDITS & ACKNOWLEDGEMENTS:
  - Hassan AlBarshoumy: Main developer, maintainer, and unifier of this add-on (Advanced Audio Themes).
  - Ahmed Sami: Special thanks and acknowledgements.
  - Musharraf Omer: Original author of the "Audio Themes 3D" add-on.
  - Austin Hicks & Bryan Smart: Original creators of the "Unspoken" add-on.
  - Tony Malykh: Original author of "Earcons and Speech Rules", "Phonetic Punctuation", "BrowserNav", and "SentenceNav".
"""

from __future__ import annotations
from contextlib import contextmanager, suppress
from typing import TYPE_CHECKING, Any, Callable, ClassVar

if TYPE_CHECKING:  # NVDA is only importable inside NVDA; these names are annotations only.
	from NVDAObjects import NVDAObject
from functools import lru_cache, wraps
import ctypes
import itertools
import _ctypes
import time
import json
import threading
import tones
import wx
import config
import globalPluginHandler
import re
from keyboardHandler import KeyboardInputGesture

import scriptHandler
from scriptHandler import script
import NVDAObjects
import gui
import eventHandler
import controlTypes
import globalCommands
import ui
import textInfos
import logHandler
log = logHandler.log

from .handler import (
    AudioThemesHandler,
    SpecialProps,
    role_int_to_name,
    showInstallWarning,
    showPendingConflicts,
    STATE_OFFSET,
    state_sort_key,
    conf_bool,
    conf_str,
    conf_int,
    conf_toggle,
)
# The settings panel, the studio dialog and the update check are imported where
# they are used, not here.  Importing them at module level cost 25 ms of NVDA's
# startup (settings 17 ms, studio 3 ms, update_checker 5 ms) for dialogs the
# user may never open and a network check that runs 15 seconds later.

from . import phoneticPunctuation as pp
from .phoneticPunctuation import is_emoji_suppress_role_flag_set
from . import utils
from . import diagnostics
from .utils import is_sound_suppressed
from .utils import write_theme_choice_to_base as _theme_choice
from . import frenzy
from .clipboard import ClipboardManager

# Import the SentenceNav engine (Alt+Arrow sentence/phrase navigation)
from .sentenceNavEngine import SentenceNavMixin, initSentenceNavConfiguration

 # Import the BrowserNav engine (NVDA+Alt+Arrow browser navigation, QuickJump, etc.)
from .browserNavEngine import BrowserNavMixin

_cached_desktop_location = None
_cached_desktop_location_time = 0.0

_HEADING_LEVEL_MAP = {
    1: SpecialProps.heading1,
    2: SpecialProps.heading2,
    3: SpecialProps.heading3,
    4: SpecialProps.heading4,
    5: SpecialProps.heading5,
    6: SpecialProps.heading6,
    7: SpecialProps.heading7,
    8: SpecialProps.heading8,
    9: SpecialProps.heading9,
}

# Container roles never produce state sounds nor navigation dispatch
# (borrowed from NavigationSounds). A document/pane/window is not a
# navigational target; a "focused"/"checked" sound for it is noise.
# One list, shared with the role-sound hook: frenzy._CONTAINER_ROLES adds the
# paragraph/section/text-frame wrappers and covers document/pane/window, so the
# state-sound path and the role-sound path can never disagree again.
_CONTAINER_ROLES = frenzy._CONTAINER_ROLES

# Makes every role-sound request a distinct sound for the player's same-name
# dedupe: a role sound has no object, so without this every one of them looked
# like the same sound and all but one within 50 ms were dropped.
_role_sound_serial = itertools.count(1)

# How long one element's role sound stays "already played" for the other path.
# The event path (focus, navigator) and the speech path (the control-field
# hook) both describe the same element, and each played its role sound, so a
# focused button sounded twice.  300 ms is longer than the gap between the two
# calls for one element and shorter than deliberate navigation.
def _heading_role_values() -> frozenset:
    """Every integer a heading role can arrive as, whatever the path."""
    values = set()
    try:
        for member in controlTypes.Role:
            if "heading" in str(getattr(member, "name", member)).lower():
                values.add(getattr(member, "value", member))
    except Exception:
        log.debug("AudioThemes: could not enumerate the heading roles", exc_info=True)
    return frozenset(values)


_HEADING_ROLE_VALUES = _heading_role_values()

_ROLE_SOUND_SHARED_WINDOW_S = 0.3
_ROLE_SOUND_SHARED_LIMIT = 64
_role_sound_shared_lock = threading.Lock()

import api
import winUser

import addonHandler
try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in __init__")

utils.initConfiguration()
# pp.reloadRules() deferred to onPostNvdaStartup — avoids disk I/O + JSON parse + regex compile at import time.

from . import quicknav

# Initialize SentenceNav config section
initSentenceNavConfiguration()

from .navLayer import NavLayerMixin

_EMOJI_QUICK_REGEX = re.compile(
    u'[^\u0000-\uffff]'
    u'|[\u2600-\u27bf]'
    u'|[\u2b50\u2934\u2935]'
    u'|[\u2b05-\u2b07]'
    u'|[\u2b1b\u2b1c]'
    u'|[\u3030\u303d\u3297\u3299]'
    u'|[\ufe00-\ufe0f]'
)

@lru_cache(maxsize=256)
def _text_contains_emoji(text: Any) -> Any:
    """Check if text contains any emoji characters."""
    if not text:
        return False
    if text.isascii():
        return False
    return _EMOJI_QUICK_REGEX.search(text) is not None

import weakref
_snapshot_cache: Any = weakref.WeakKeyDictionary()


def _role_name(role: Any) -> Any:
    """The add-on's name for a role, whether it arrives as int or as a member.

    ``role_int_to_name`` is keyed by the role's integer value, and NVDA returns
    the property as an int; a controlTypes enum member is looked up by its value
    instead of silently missing.
    """
    try:
        name = role_int_to_name.get(role)
    except TypeError:
        name = None
    if name is None:
        name = role_int_to_name.get(getattr(role, "value", None))
    return name
# Pre-computed earcon angles (main thread) for worker thread access.
_latest_earcon_angles: tuple[Any, Any] = (0.0, 0.0)

@contextmanager
def _shutdown_step() -> Any:
    """One cleanup step in ``terminate``: a failure is logged, never swallowed.

    ``terminate`` runs about twenty cleanups and any of them can fail on an NVDA
    whose internals moved.  Swallowing that silently is how the add-on ends up
    "disabled" with its hooks still in NVDA and nothing in the log to say so; the
    traceback names the line that failed.
    """
    try:
        yield
    except Exception:
        log.warning("AudioThemes: a shutdown step failed", exc_info=True)


#: Names this module imports on first use: name -> (submodule, attribute).
#: An empty attribute means the submodule itself is the value.
_LAZY_ATTRIBUTES: dict[str, tuple[str, str]] = {
    "AudioThemesSettingsPanel": (".settings", "AudioThemesSettingsPanel"),
    "AudioThemesStudioStartupDialog": (".studio", "AudioThemesStudioStartupDialog"),
    "check_for_updates_auto": (".update_checker", "check_for_updates_auto"),
    "settings": (".settings", ""),
    "studio": (".studio", ""),
    "update_checker": (".update_checker", ""),
}


def __getattr__(name: str) -> Any:
    """Import the heavy dialogs on first use, not at NVDA's startup.

    The names used to be module-level imports, which is what put the settings
    panel, the studio and the update checker in NVDA's import path for every
    start.  They stay reachable as attributes of this module (that is how the
    add-on's own entry points and its tests reach them), but the import only
    happens when something asks for the name.

    One table and one resolved value, so a name's type is not fixed by whichever
    branch ran first: the three dialogs are a class, a function and a module.
    """
    target = _LAZY_ATTRIBUTES.get(name)
    if target is None:
        raise AttributeError(name)
    module_name, attribute = target
    import importlib

    module = importlib.import_module(module_name, __name__)
    resolved: Any = getattr(module, attribute) if attribute else module
    globals()[name] = resolved
    return resolved


class GlobalPlugin(SentenceNavMixin, BrowserNavMixin, NavLayerMixin, globalPluginHandler.GlobalPlugin):

    _instance_handler = None
    scriptCategory = "Advanced Audio Themes"

    # -- COM-safety: extract everything on the main thread ---------------
    def _snapshot_obj(self, obj: Any, extra_snd: Any=None, foreground_app: Any=None, want_location: bool = False) -> Any:
        """Build a plain dict from a live NVDAObject.

        Every property read here is a COM call on Windows, and a focus event
        pays for all of them, so the snapshot reads only what the current
        configuration and the sound path actually use:

        * role, states and name are always read (the player's 50 ms duplicate
          guard compares names, and state sounds need the states);
        * the first/last item data (parent, position info, previous and next)
          is read only for the roles the user enabled first/last detection
          for, because getOrder() ignores it for every other role;
        * location is read only when the caller asks for it with
          ``want_location``: 3D audio, a placed beacon, a forced 3D sound and
          the screen-pan progress bar read it, nothing else does.  The caller
          knows before the call which of those it is - ``force_3d`` is set
          after the snapshot, for example, so it cannot decide that here;
        * the heading level is read only for headings;
        * windowClassName was collected but read by nothing, so it is gone.

        The ``location`` key is always present, empty when it was not read: a
        consumer that reads the dict must never see a missing key.
        """
        handler = GlobalPlugin._instance_handler
        fl_cfg = getattr(handler, "_cached_config", None) or {}
        try:
            cached = _snapshot_cache.get(obj)
            if (
                cached is not None
                and cached.get("_extra_snd") == extra_snd
                and cached.get("_fg") == foreground_app
                and cached.get("_loc", False) == bool(want_location)
            ):
                return cached.copy()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__._snapshot_obj")

        info: dict[str, Any] = {}
        # The element's identity, so two different elements that share an
        # accessible name are not mistaken for one element (see
        # UnspokenPlayer._dedup_key and _role_sound_seen).
        try:
            info["obj_id"] = id(obj)
        except Exception:
            info["obj_id"] = None
        try:
            info["name"] = obj.name or ""
        except Exception:
            info["name"] = ""
        try:
            info["role"] = obj.role
        except Exception:
            info["role"] = 0
        # Map HEADING roles with level 7-9 to SpecialProps heading7/8/9
        if info.get("role", 0) == controlTypes.Role.HEADING:
            heading_level = None
            try:
                val = obj.value
                if val is not None:
                    heading_level = int(val)
            except Exception:
                log.debug("AudioThemes: swallowed Exception in __init__._snapshot_obj")
            if heading_level is None or heading_level < 1 or heading_level > 9:
                try:
                    val = obj.description
                    if val and val.isdigit():
                        heading_level = int(val)
                except Exception:
                    log.debug("AudioThemes: swallowed Exception in __init__._snapshot_obj")
            if heading_level is not None and heading_level >= 1:
                h_key = _HEADING_LEVEL_MAP.get(heading_level)
                if h_key is not None:
                    info["role"] = h_key.value
        try:
            info["states"] = frozenset(obj.states)
        except Exception:
            info["states"] = frozenset()
        # Location is a COM read and most sounds never use it.  Whether this
        # snapshot needs it is the caller's decision, taken before the call:
        # the callers that force 3D set force_3d *after* the snapshot, so
        # asking here whether 3D is wanted would always answer no.
        if want_location:
            try:
                loc = obj.location
                info["location"] = tuple(loc) if loc else None
            except Exception:
                info["location"] = None
        else:
            info["location"] = None
        # --- getOrder data (parent / previous / next roles) ---
        # Only fetched when first/last detection is active AND for the roles
        # the user enabled it for: getOrder() ignores the data for every other
        # role, so reading it there is a COM call that changes nothing.
        # Which roles need the first/last data must match what get_order()
        # actually looks at, or a role skipped here has prev/next of None
        # there and sounds "first item" on every element:
        #   * legacy detection (universal_fl_enabled off) only ever handles
        #     LISTITEM and TREEVIEWITEM, and ignores fl_enabled_roles;
        #   * universal detection applies the user's role filter.
        fl_mode = fl_cfg.get("fl_detection_mode", "strict")
        _fl_role = _role_name(info.get("role"))
        if not fl_cfg.get("enable_audio_themes", True) or fl_mode == "off":
            fl_role_wanted = False
        elif not fl_cfg.get("universal_fl_enabled", True):
            fl_role_wanted = _fl_role in ("listitem", "treeviewitem")
        else:
            fl_roles = fl_cfg.get("fl_enabled_roles_set")
            fl_role_wanted = fl_roles is None or _fl_role in fl_roles
        if fl_role_wanted:
            try:
                info["parent_role"] = obj.parent.role if obj.parent else None
            except Exception:
                info["parent_role"] = None
            
            # Hybrid approach: Attempt fast positionInfo first
            pos_valid = False
            try:
                pos = obj.positionInfo
                if pos and isinstance(pos, dict):
                    idx = pos.get("indexInGroup")
                    total = pos.get("similarItemsInGroup")
                    if idx and total and idx > 0 and total > 0:
                        info["indexInGroup"] = idx
                        info["similarItemsInGroup"] = total
                        pos_valid = True
            except Exception:
                log.debug("AudioThemes: swallowed Exception in __init__._snapshot_obj")
            
            # Fallback for legacy objects that don't support positionInfo.
            # Tree-walking is avoided on UIA or VirtualBuffer elements to prevent 40s freezes.
            is_slow = getattr(obj, "UIAElement", None) is not None or getattr(obj, "treeInterceptor", None) is not None
            
            if not pos_valid and not is_slow:
                try:
                    info["previous_role"] = obj.previous.role if obj.previous else None
                except Exception:
                    info["previous_role"] = None
                try:
                    info["next_role"] = obj.next.role if obj.next else None
                except Exception:
                    info["next_role"] = None
            else:
                info["previous_role"] = None
                info["next_role"] = None
                
            if fl_mode in ("strict", "smart"):
                _role = info.get("role")
                prev_role = info.get("previous_role")
                info["prev_same_role"] = prev_role if prev_role is not None and prev_role == _role else None
                next_role = info.get("next_role")
                info["next_same_role"] = next_role if next_role is not None and next_role == _role else None
            else:
                info["prev_same_role"] = None
                info["next_same_role"] = None
        else:
            info["parent_role"] = None
            info["previous_role"] = None
            info["next_role"] = None
            info["prev_same_role"] = None
            info["next_same_role"] = None
        # Carry forward a custom snd override (e.g. SpecialProps.notify).
        info["snd"] = extra_snd
        # Desktop dimensions for 3D audio (avoids COM call on worker thread).
        global _cached_desktop_location, _cached_desktop_location_time
        now = time.monotonic()
        if _cached_desktop_location is None or (now - _cached_desktop_location_time) > 30.0:
            try:
                desktop = NVDAObjects.api.getDesktopObject()
                _cached_desktop_location = tuple(desktop.location) if desktop and desktop.location else None
                _cached_desktop_location_time = now
            except Exception:
                _cached_desktop_location = None
                _cached_desktop_location_time = now

        info["desktop_location"] = _cached_desktop_location
        # Pre-compute earcon angles on main thread (avoids COM on worker thread).
        # Skip when audio3d is disabled — no spatial audio needed.
        if fl_cfg.get("audio3d", False):
            try:
                loc = info.get("location")
                dl = _cached_desktop_location
                if loc and dl and dl[2] and dl[3]:
                    dmx = dl[2]
                    dmy = dl[3]
                    ox = loc[0] + (loc[2] / 2.0)
                    oy = loc[1] + (loc[3] / 2.0)
                    ax = ((ox - dmx / 2.0) / dmx) * 180.0
                    pct = (dmy - oy) / dmy
                    ay = 50.0 * pct + (-40.0)
                    info["earcon_angle_x"] = max(-90.0, min(90.0, ax))
                    info["earcon_angle_y"] = max(-90.0, min(90.0, ay))
                else:
                    info["earcon_angle_x"] = 0.0
                    info["earcon_angle_y"] = 0.0
            except Exception:
                info["earcon_angle_x"] = 0.0
                info["earcon_angle_y"] = 0.0
        else:
            info["earcon_angle_x"] = 0.0
            info["earcon_angle_y"] = 0.0
        # Update module-level cache so worker threads can read angles without COM.
        global _latest_earcon_angles
        _latest_earcon_angles = (info["earcon_angle_x"], info["earcon_angle_y"])
        if foreground_app is None:
            try:
                appName, _, _ = utils.getCurrentContext()
                info["foreground_app"] = appName
            except Exception:
                info["foreground_app"] = None
        else:
            info["foreground_app"] = foreground_app
        try:
            info["_extra_snd"] = extra_snd
            info["_fg"] = foreground_app
            info["_loc"] = want_location
            _snapshot_cache[obj] = info.copy()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__._snapshot_obj")
        return info

    def _wants_location(self) -> bool:
        """Whether a sound played from a snapshot may need the object's place.

        3D audio and a placed audio beacon read the location; nothing else
        does, and reading it is a COM call on every focus event, so the caller
        decides before the snapshot is taken.  The callers that force 3D
        (speakObject, audio sonar) ask for it themselves.
        """
        if getattr(self, "_audio_beacon_location", None):
            return True
        try:
            return bool(self.handler._cached_config.get("audio3d", False))
        except Exception:
            return False

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Read the version from the manifest instead of hard-coding it:
        # a stale literal made the log disagree with manifest.ini (9.37 vs 9.43).
        try:
            _version = addonHandler.getCodeAddon().manifest.get("version", "?")
        except Exception:
            _version = "?"
        log.info("Starting Advanced Audio Themes version %s" % _version)
        _init_start = diagnostics.now_ms()
        utils.threadPool.restart()
        # The handler's own configure() loads the active theme, opens the audio
        # player (a DLL) and rescans the theme folder.  Measured in 10.17, it is
        # the single largest block of work this add-on does, and it ran inside
        # plugin init, on the main thread, before NVDA had finished starting.
        # It is now deferred by one event-loop turn: same code, same result, but
        # NVDA's startup is not held behind it.
        with diagnostics.measure("handler build"):
            self.handler = AudioThemesHandler(defer_configure=True)
        GlobalPlugin._instance_handler = self.handler
        from .utils import _set_handler_ref
        _set_handler_ref(self.handler)
        
        # Patch Quick Nav Interceptor
        try:
            with diagnostics.measure("quicknav patch"):
                self.quicknav_interceptor = quicknav.BrowseModeQuickNavInterceptor(self.handler)
                self.quicknav_interceptor.patch()
        except Exception:
            log.error("AudioThemes: Failed to init quicknav interceptor", exc_info=True)
        
        try:
            with diagnostics.measure("settings panel"):
                with diagnostics.measure("dialog: settings panel build"):
                    from .settings import AudioThemesSettingsPanel

                gui.settingsDialogs.NVDASettingsDialog.categoryClasses.append(
                    AudioThemesSettingsPanel
                )
        except Exception:
            log.error("AudioThemes: Failed to add settings panel", exc_info=True)
        self._previous_mouse_object = None
        self._mouse_hover_timer = None  # debounce timer for delayed mouse-hover sounds
        self._mouse_hover_obj = None  # the object whose hover sound is pending (for getMouseObject re-check)
        self._last_navigator_object = None
        # Set while the browse-mode event source owns dispatch: the timer skips
        # its navigator read and re-seeds the tracker on the first quiet tick.
        self._nav_timer_resync = False
        self._last_play_time: float = 0  # debounce: monotonic timestamp of last dispatch
        # Same-object dedup: the last element we actually played a sound for
        # and when. Repeats within dedupe_same_object_ms are suppressed
        # (Electron/Chromium re-send focus/caret events for one element).
        self._last_dedup_obj = None
        self._last_dedup_time = 0.0
        self._last_focused_obj = None   # for gainFocus / becomeNavigator dedup
        self._last_focus_time = 0.0
        self._last_progress_times: dict[Any, Any] = {}  # debounce: {obj_id: timestamp} for progress bars
        # Freeze resilience: other addons (e.g. unigramPlus's 200ms UIA poll)
        # can stall the main thread for 0.5-1s. Track tick gaps so we can pause
        # sound dispatch briefly after a stall instead of firing stale sounds.
        self._last_timer_tick = 0.0
        self._freeze_suppress_until = 0.0
        # Deferred re-dispatch: the object whose sound was dropped because a
        # freeze-suppression window opened right as it gained focus/navigator.
        # Re-dispatched once the window passes (if no newer dispatch occurred).
        self._pending_dispatch_obj = None
        self._pending_dispatch_app = None
        self._pending_dispatch_timer = None
        self._audio_beacon_location: Any = None
        # Theme folder watch: when the active theme's folder was last read.
        self._last_theme_watch = 0.0
        # Register with the control-field speech hook: it runs for every field
        # NVDA speaks and must not scan the plugin list there.
        with suppress(Exception):
            frenzy.set_role_sound_plugin(self)
        # Field evidence for the navigation timer: how many sounds it dispatched
        # that no event had dispatched first.  Reported once when the add-on
        # unloads, so the timer can be retired on evidence rather than a guess.
        self._timer_dispatch_count = 0
        self._last_ep_check = 0.0
        self._health_check_timer: Any = None
        self._schedule_health_check()
        self._audio_beacon_desktop: Any = None
        self._sonar_sweep_active = False
        self._last_focus_is_editable = False
        # Set True in terminate() so deferred callbacks become no-ops after unload.
        self._terminated = False
        # Handles for deferred wx.CallLater work, all cancelled in terminate().
        self._update_check_timer = None
        self._init_browsernav_timer = None
        self._tray_menu_timer = None
        # Defer menu item creation — the main window may not be ready yet
        wx.CallAfter(self._add_tray_menu_items)

        # Auto-check for updates (runs in background thread, respects config)
        # Delayed 15 seconds to let the add-on fully initialize first
        self._update_check_timer = wx.CallLater(15000, self._check_for_updates_auto)

        # Browse-mode navigation: the primary source is now the vision
        # extension point `post_browseModeMove`, which NVDA fires on every
        # virtual-caret move (browseMode -> CursorManager._set_selection ->
        # vision.handler.handleCaretMove). The 250ms timer is kept as a
        # playback health check and as a safety net for apps whose browse mode
        # does not go through CursorManager.
        self._navigation_timer = wx.Timer()
        self._navigation_timer.Bind(wx.EVT_TIMER, self._onNavigationTimer)
        self._navigation_timer.Start(self.NAV_TIMER_MS)

        # Event-driven navigation state (vision extension points).
        # NOTE: the extension points are attributes of the single
        # vision.handler instance (vision.visionHandlerExtensionPoints.
        # EventExtensionPoints), NOT module-level names.
        self._browse_move_ep: Any = None
        self._browse_move_handler = self._on_post_browseModeMove
        self._has_browse_move_ep = False
        self._last_browse_move_event = 0.0
        self._caret_move_ep: Any = None
        self._caret_move_handler = self._on_post_caretMove
        self._has_caret_move_ep = False
        self._registered_ep = None
        self._last_caret_obj = None
        self._last_caret_line = None
        self._last_caret_cue_time = 0.0
        # Register both extension points; each handler gates itself on the
        # live config, so changing a setting takes effect at once without
        # re-registration. The vision handler rebuilds its extension-points
        # object whenever a vision provider is terminated, so the timer
        # re-checks (cheap identity test) and re-registers when that happens.
        self._ensure_nav_event_registration()

        # Phonetic Punctuation Initialization runs at the END of __init__: NVDA
        # only tracks a global plugin that finished constructing (globalPluginHandler
        # .initialize adds it to runningPlugins after the call returns), so a
        # failure further down would leave these hooks installed with no
        # terminate() to remove them.  Installing them last means a failed init
        # leaves nothing behind.

        self._keyboard_hooked = False
        try:
            with diagnostics.measure("keyboard hook"):
                self._hook_keyboard()
        except Exception:
            log.error("AudioThemes: Failed to hook keyboard", exc_info=True)
        
        # ── BrowserNav initialization ──
        # Wire up all BrowserNav monkey patches, browse-mode keystrokes,
        # QuickJump system, and URL tracking.
        # Deferred to avoid blocking startup with heavy imports.
        try:
            self._init_browsernav_timer = wx.CallLater(1000, self.initBrowserNav)
        except Exception:
            try:
                self.initBrowserNav()
            except Exception:
                log.exception("Failed to initialize BrowserNav engine")

        self.toggling = False
        self._audioThemesLayerGestures = {
            "kb:F1": "openHelp",
            "kb:h": "audioThemesHelp",
            "kb:t": "toggleAudioThemes",
            "kb:p": "togglePp",
            "kb:n": "nextAudioTheme",
            "kb:b": "previousAudioTheme",
            "kb:upArrow": "increaseAudioThemesVolume",
            "kb:downArrow": "decreaseAudioThemesVolume",
            "kb:s": "toggleStateVerbosity",
            "kb:c": "speakHeadingLevel",
            "kb:o": "rotateSpeechOrder",
            "kb:y": "cycleAudioThemes",
            "kb:i": "cycleTypingSounds",
            "kb:u": "toggleTypingSounds",
            "kb:a": "toggleAudioBeacon",
            "kb:r": "audioSonar",
            "kb:w": "speakObject",
            "kb:d": "toggleAudioDucking",
            "kb:e": "toggleEmojiSounds",
            "kb:f": "toggleAppProfiles",
            "kb:g": "toggle3DAudio",
            "kb:j": "speakCurrentURL",
            "kb:k": "toggleClipboard",
            "kb:l": "toggleSystemStatus",
            "kb:m": "openStudio",
            "kb:q": "toggleSpeakRoles",
            "kb:v": "openSettings",
            "kb:x": "toggleOutputMode",
            "kb:z": "reportSystemStatus",
        }
        self._helpDialog: Any = None
        self._helpPending = False
        self._studioDialog = None
        self._clipboard_mgr = ClipboardManager(self.handler)
        self._rebindInstanceGestures()
        # The beacon shortcut is a setting: re-apply it whenever the user saves
        # the configuration, so no NVDA restart is needed.
        try:
            from config import post_configSave
            self._config_save_action = post_configSave
            post_configSave.register(self._on_config_saved)
        except Exception:
            self._config_save_action = None
            log.debug("AudioThemes: could not subscribe to config saves", exc_info=True)
        try:
            wx.CallAfter(showPendingConflicts)
        except Exception:
            log.debug("AudioThemes: could not schedule the conflict notice", exc_info=True)
        # The installer cannot speak: an installation that could not put the
        # Default theme in place leaves a note, and this is where it is said.
        try:
            wx.CallAfter(showInstallWarning)
        except Exception:
            log.debug("AudioThemes: could not schedule the install warning", exc_info=True)
        # The first-time setup guide opens after the plugin finished building,
        # never during it: it is a modal dialog, and a dialog opened inside
        # __init__ would hold up the plugin NVDA is still initialising.
        try:
            wx.CallAfter(self._show_first_run_guide)
        except Exception:
            log.debug("AudioThemes: could not schedule the setup guide", exc_info=True)
        # Everything below this line is diagnostics, and it runs before the
        # patches on purpose: NVDA only tracks a global plugin that finished
        # constructing, so the last statement of __init__ must stay the hook
        # installation.
        # One line that answers, from the log alone, what this start cost and
        # whether the keyboard hook is actually in place.
        try:
            diagnostics.phase("plugin init before speech patches", diagnostics.now_ms() - _init_start)
            diagnostics.note(
                "keyboard hook",
                "registered" if self._keyboard_hooked else "NOT registered",
            )
            diagnostics.note(
                "add-on enabled",
                "yes" if getattr(self.handler, "enabled", True) else "no",
            )
            log.info(
                "AUDIO_THEMES: startup v%s hook=%s init=%.0f ms"
                % (
                    _version,
                    "registered" if self._keyboard_hooked else "NOT registered",
                    diagnostics.now_ms() - _init_start,
                )
            )
        except Exception:
            log.debug("AudioThemes: could not write the startup summary", exc_info=True)
        # The heartbeat starts a few seconds in, so its own first beats are not
        # measured against the work of starting up.
        try:
            self._heartbeat_timer = wx.CallLater(5000, diagnostics.start_heartbeat)
        except Exception:
            self._heartbeat_timer = None
        # Last statement of __init__, deliberately: NVDA only tracks a global
        # plugin that finished constructing (globalPluginHandler.initialize adds
        # it to runningPlugins after the call returns), so anything raising after
        # these hooks are installed would leave them in NVDA with no terminate()
        # to remove them.
        try:
            with diagnostics.measure("speech patches"):
                self.injectMonkeyPatches()
        except Exception:
            log.error("AudioThemes: Failed to install speech patches", exc_info=True)

    def _check_for_updates_auto(self) -> Any:
        """The deferred update check, imported only when it runs."""
        try:
            from .update_checker import check_for_updates_auto
        except Exception:
            log.debug("AudioThemes: the update checker is not part of this build", exc_info=True)
            return None
        return check_for_updates_auto()

    def _show_first_run_guide(self) -> Any:
        """Open the setup guide once, on the first start after the add-on was installed.

        The guide stores its own "already opened" flag before it builds, so a
        user who closes it with Escape is not asked again; the settings panel's
        button opens it whenever the user wants.
        """
        if getattr(self, "_terminated", False):
            return None
        try:
            from .wizard import should_open as _guide_should_open
            from .wizard import show_first_run_wizard

            # Whether the guide takes the screen on this start is the one thing
            # in this add-on that can hold a dialog over NVDA's own installer
            # confirmation, so it is stated in the log rather than inferred.
            _opens = bool(_guide_should_open())
            diagnostics.note("setup guide opens on this start", "yes" if _opens else "no")
            log.info(
                "AUDIO_THEMES: setup guide opens on this start: %s"
                % ("yes" if _opens else "no")
            )
        except Exception:
            log.debug("AudioThemes: the setup guide is not part of this build", exc_info=True)
            return None
        with diagnostics.measure("dialog: setup guide build"):
            return show_first_run_wizard()

    def _on_toggle_from_menu(self, event: Any) -> Any:
        state = event.IsChecked()
        _theme_choice("enable_audio_themes", state)
        self.handler.configure()
        if hasattr(self, '_tray_toggle_item') and self._tray_toggle_item:
            self._tray_toggle_item.Check(state)
        if state:
            ui.message(_("Audio themes enabled"))
        else:
            ui.message(_("Audio themes disabled"))

    def _add_tray_menu_items(self) -> Any:
        self._tray_menu_timer = None
        if getattr(self, "_terminated", False):
            return
        try:
            import gui
            import wx
            tray = gui.mainFrame.sysTrayIcon
            if not tray or not tray.menu:
                self._tray_menu_timer = wx.CallLater(500, self._add_tray_menu_items)
                return
            menu = tray.menu
            self._tray_studio_item = menu.Append(
                wx.ID_ANY,
                _("&Audio Themes Studio"),
                _("Open the Audio Theme Studio to create and edit themes")
            )
            tray.Bind(wx.EVT_MENU, self.on_studio_item_clicked, self._tray_studio_item)
            self._tray_packs_item = menu.Append(
                wx.ID_ANY,
                _("Optional &sounds..."),
                _("Download extra themes and sound packs")
            )
            tray.Bind(wx.EVT_MENU, self.on_packs_item_clicked, self._tray_packs_item)
            self._tray_toggle_item = menu.AppendCheckItem(
                wx.ID_ANY,
                _("Enable Audio Themes"),
                _("Toggle audio themes on or off")
            )
            self._tray_toggle_item.Check(conf_bool(config.conf["audiothemes"], "enable_audio_themes", True))
            tray.Bind(wx.EVT_MENU, self._on_toggle_from_menu, self._tray_toggle_item)
            self._tray_report_item = menu.Append(
                wx.ID_ANY,
                _("Copy &diagnostic report"),
                _("Copy a report about this add-on's speed to the clipboard")
            )
            tray.Bind(wx.EVT_MENU, self.on_diagnostic_report_clicked, self._tray_report_item)
            self._tray_trace_start_item = menu.Append(
                wx.ID_ANY,
                _("Start &key trace"),
                _("Record the next five minutes of key presses for the developer"),
            )
            tray.Bind(wx.EVT_MENU, self.on_start_key_trace, self._tray_trace_start_item)
            self._tray_trace_stop_item = menu.Append(
                wx.ID_ANY,
                _("Stop key &trace"),
                _("Stop recording key presses"),
            )
            tray.Bind(wx.EVT_MENU, self.on_stop_key_trace, self._tray_trace_stop_item)
        except Exception:
            import logHandler
            logHandler.log.error("AudioThemes: Failed to add tray menu items", exc_info=True)

    def on_diagnostic_report_clicked(self, event: Any = None) -> Any:
        """Copy the diagnostic report to the clipboard and say so.

        One command, no file dialog: the report is for someone who cannot see a
        save-file window and should not have to walk one.
        """
        try:
            text = diagnostics.build_report(extra=self._diagnostic_state())
        except Exception:
            log.error("AudioThemes: could not build the diagnostic report", exc_info=True)
            try:
                text = diagnostics.build_report()
            except Exception:
                text = "Advanced Audio Themes: the diagnostic report could not be built."
        try:
            api.copyToClip(text)
            ui.message(_("Diagnostic report copied"))
        except Exception:
            log.error("AudioThemes: could not copy the diagnostic report", exc_info=True)
        # The same text goes to a file, so it can be attached to a message even
        # after the clipboard has been used for something else.  Writing it is
        # best effort: the clipboard already carries it.
        try:
            import os

            import globalVars

            folder = os.path.join(globalVars.appArgs.configPath, "audio-themes")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, "diagnostic-report.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            log.info("AudioThemes: diagnostic report written to %s" % path)
        except Exception:
            log.debug("AudioThemes: could not write the diagnostic report", exc_info=True)
        return text

    def on_start_key_trace(self, event: Any = None) -> Any:
        """Start the optional key trace, and say so once."""
        try:
            diagnostics.start_key_trace()
            ui.message(_("Key trace started"))
        except Exception:
            log.error("AudioThemes: could not start the key trace", exc_info=True)
        return True

    def on_stop_key_trace(self, event: Any = None) -> Any:
        """Stop the key trace, keeping what was recorded for the report."""
        try:
            diagnostics.stop_key_trace()
            ui.message(_("Key trace stopped"))
        except Exception:
            log.error("AudioThemes: could not stop the key trace", exc_info=True)
        return True

    def _diagnostic_state(self) -> Any:
        """The few facts about this run that the report cannot read for itself."""
        state = {}
        try:
            state["keyboard hook"] = (
                "registered" if self._keyboard_hooked else "NOT registered"
            )
        except Exception:
            state["keyboard hook"] = "unknown"
        try:
            state["add-on enabled"] = (
                "yes" if getattr(self.handler, "enabled", True) else "no"
            )
        except Exception:
            log.debug("AudioThemes: could not read the enabled state", exc_info=True)
        # Seen in a real user's log, next to our own numbers: another add-on
        # importing heavy modules on the main thread while NVDA starts.  It is
        # recorded, never touched - it is not ours to change.
        try:
            entries = len(diagnostics.key_trace_entries())
            state["key trace"] = (
                "%d events recorded" % entries if entries else "not recorded"
            )
        except Exception:
            log.debug("AudioThemes: could not read the key trace", exc_info=True)
        state["note: other add-ons on the main thread"] = (
            "NVDAExtensionGlobalPlugin imports heavy modules in "
            "handlePostNVDAStartup (speechEx -> sayError, audioCore.initialize); "
            "NVDA's watchdog logged a 0.93 s freeze there. Not this add-on."
        )
        state["note: NVDA's own settings window"] = (
            "opening NVDA's settings window cost 1441 ms on the main thread; "
            "this add-on's panel measured 0 ms. Not this add-on."
        )
        try:
            # How often configure() ran, and how many of those calls arrived
            # while it was already running: the two numbers that show a loop.
            sources = dict(getattr(self.handler, "_configure_sources", {}) or {})
            state["configure calls"] = "%d (%d ignored as re-entrant)" % (
                getattr(self.handler, "_configure_calls", 0),
                getattr(self.handler, "_configure_reentrant", 0),
            )
            state["configure sources"] = ", ".join(
                "%s=%d" % (name, count) for name, count in sorted(sources.items())
            ) or "none recorded"
        except Exception:
            log.debug("AudioThemes: could not read the configure count", exc_info=True)
        try:
            state["active theme"] = (
                "loaded" if getattr(self.handler, "active_theme", None) else "none"
            )
            state["audio player"] = (
                "ready" if getattr(self.handler, "player", None) else "not created"
            )
        except Exception:
            log.debug("AudioThemes: could not read the theme state", exc_info=True)
        try:
            from .wizard import should_open as _guide_should_open

            state["setup guide opens on this start"] = (
                "yes" if _guide_should_open() else "no"
            )
        except Exception:
            log.debug("AudioThemes: could not read the setup guide decision", exc_info=True)
        return state

    def on_packs_item_clicked(self, event: Any) -> None:
        import gui
        from .optional_packs_gui import OptionalPacksDialog
        dlg = OptionalPacksDialog(gui.mainFrame)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _remove_tray_menu_items(self) -> Any:
        try:
            import gui
            tray = gui.mainFrame.sysTrayIcon
            if tray and tray.menu:
                for attr in (
                    "_tray_studio_item",
                    "_tray_packs_item",
                    "_tray_toggle_item",
                    "_tray_report_item",
                    "_tray_trace_start_item",
                    "_tray_trace_stop_item",
                ):
                    item = getattr(self, attr, None)
                    if item:
                        tray.menu.Remove(item)
                        setattr(self, attr, None)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__._remove_tray_menu_items")

    def _rebindInstanceGestures(self) -> Any:
        # ── SentenceNav & TextNav Initialization ──
        # Bind gestures explicitly to ensure NVDA's ScriptableObject metaclass 
        # registers them even when inherited from mixins.
        self.bindGesture("kb:Alt+DownArrow", "nextSentence")
        self.bindGesture("kb:Alt+UpArrow", "previousSentence")
        self.bindGesture("kb:NVDA+Alt+S", "currentSentence")
        self.bindGesture("kb:Alt+Windows+DownArrow", "nextPhrase")
        self.bindGesture("kb:Alt+Windows+UpArrow", "previousPhrase")
        self.bindGesture("kb:Alt+Shift+DownArrow", "nextText")
        self.bindGesture("kb:Alt+Shift+UpArrow", "previousText")
        
        # Navigation Layer
        self.bindGesture("kb:NVDA+windows+n", "navigationLayer")
        # Audio beacon: bound from config so it never shadows a built-in NVDA
        # command by default (NVDA+Shift+B is "report battery status").
        self._apply_beacon_gesture()

    # Gesture identifier for each accepted beacon_gesture value. A global
    # plugin's script is consulted before NVDA's own global commands, so any
    # identifier listed here shadows a built-in command while it is bound.
    BEACON_GESTURES: ClassVar[dict] = {
        "nvda+alt+b": "kb:NVDA+Alt+B",
        "nvda+shift+b": "kb:NVDA+Shift+B",
        "none": None,
    }
    _beacon_gesture_bound = None

    @staticmethod
    def _drop_all_snapshots() -> Any:
        """Forget every cached snapshot: what they answer has changed.

        A snapshot records what the caller asked for at the time (the location
        only when it asked for it), so anything that changes the answer - a
        saved configuration, a beacon placed or removed - must not keep being
        served from an older snapshot.
        """
        try:
            _snapshot_cache.clear()
        except Exception:
            log.debug("AudioThemes: could not clear the snapshot cache")

    def _on_config_saved(self) -> Any:
        """Re-apply the beacon shortcut and drop cached snapshots."""
        self._apply_beacon_gesture()
        self._drop_all_snapshots()
        # The sounds may have just been switched on or off.
        self._sync_navigation_timer()

    def _beacon_gesture_identifier(self) -> Any:
        try:
            value = str(config.conf["audiothemes"].get("beacon_gesture", "nvda+alt+b")).strip().lower()
        except Exception:
            value = "nvda+alt+b"
        if value in ("", "off", "disabled", "no", "false"):
            value = "none"
        return self.BEACON_GESTURES.get(value, self.BEACON_GESTURES["nvda+alt+b"])

    def _apply_beacon_gesture(self) -> Any:
        """(Re)bind the beacon shortcut to the one the user chose.

        Called at start up and again after the settings are saved, so changing
        the option does not need an NVDA restart. The previous binding is
        always removed first, so the shortcut can never be left bound twice.
        """
        previous = getattr(self, "_beacon_gesture_bound", None)
        if previous:
            try:
                self.removeGestureBinding(previous)
            except Exception:
                log.debug("AudioThemes: swallowed Exception removing the beacon gesture")
        identifier = self._beacon_gesture_identifier()
        if identifier:
            try:
                self.bindGesture(identifier, "toggleAudioBeacon")
            except Exception:
                log.warning("AudioThemes: could not bind the audio beacon shortcut", exc_info=True)
                identifier = None
        self._beacon_gesture_bound = identifier
        return identifier

    @script(description=_("Audio themes command layer. Press this then a command key (e.g. h for help)."), gestures=['kb:NVDA+shift+a'])
    def script_audioThemesLayer(self, gesture: Any) -> Any:
        if getattr(self, "toggling", False):
            self.finish()
            return
        self.bindGestures(self._audioThemesLayerGestures)
        self.toggling = True
        from .utils import is_sound_suppressed
        if not is_sound_suppressed("ui_beeps"):
            try:
                from . import frenzy
                df = frenzy.get_ducking_factor("ui_beeps")
                if df < 1.0:
                    tones.beep(200, 40, left=int(25*df), right=int(25*df))
                else:
                    tones.beep(200, 40, left=25, right=25)
            except Exception:
                tones.beep(200, 40)
        ui.message(_("Command layer. Press h for commands list, F1 for help."))

    def getScript(self, gesture: Any) -> Any:
        if not getattr(self, "toggling", False) or not isinstance(gesture, KeyboardInputGesture):
            return super().getScript(gesture)
        
        script = super().getScript(gesture)
        if not script:
            script = self._finally(self.script_error, self.finish)
            return self._finally(script, self.finish)
        
        if hasattr(script, "noFinish") and script.noFinish:
            return self._finally(script, self.noFinish)
        return self._finally(script, self.finish)

    def _finally(self, func: Any, final: Any) -> Any:
        @wraps(func)
        def new(*args: Any, **kwargs: Any) -> Any:
            try:
                func(*args, **kwargs)
            finally:
                final()
        return new

    def finish(self) -> Any:
        self.toggling = False
        for ident in self._audioThemesLayerGestures:
            try:
                self.removeGestureBinding(ident)
            except (LookupError, ValueError):
                log.debug("AudioThemes: swallowed LookupError|ValueError in __init__.finish")

    def noFinish(self) -> Any:
        pass

    def script_error(self, gesture: Any) -> Any:
        from .utils import is_sound_suppressed
        if is_sound_suppressed("ui_beeps"):
            return
        try:
            from . import frenzy
            df = frenzy.get_ducking_factor("ui_beeps")
            if df < 1.0:
                tones.beep(420, 40, left=int(25*df), right=int(25*df))
            else:
                tones.beep(420, 40, left=25, right=25)
        except Exception:
            tones.beep(420, 40)

    @script(description=_("Opens the add-on help file for your language."), gestures=[])
    def script_openHelp(self, gesture: Any) -> Any:
        import os
        import languageHandler
        lang = languageHandler.getLanguage()
        addonDir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        docPath = os.path.join(addonDir, "doc", lang, "readme.html")
        if not os.path.isfile(docPath):
            docPath = os.path.join(addonDir, "doc", "en", "readme.html")
        if os.path.isfile(docPath):
            os.startfile(docPath)  # type: ignore[attr-defined]  # Windows-only: absent from typeshed off Windows
        else:
            ui.message(_("Help file not found."))

    @script(description=_("Shows audio themes commands help."), gestures=[])
    def script_audioThemesHelp(self, gesture: Any) -> Any:
        if self._helpDialog is not None:
            try:
                self._helpDialog.Raise()
                return
            except Exception:
                self._helpDialog = None
        if self._helpPending:
            try:
                self._helpDialog.Raise()
                return
            except Exception:
                self._helpDialog = None
        if self._helpPending:
            return
        self._helpPending = True
        import wx
        from gui import mainFrame
        
        def runDialog() -> Any:
            dlg = wx.SingleChoiceDialog(
                mainFrame,
                _("Select an audio themes command to execute:"),
                _("Audio Themes Commands"),
                [
                    "F1: " + _("Open Help File"),
                    "t: " + _("Toggle Audio Themes"),
                    "p: " + _("Toggle Earcons and Speech Rules"),
                    "n: " + _("Next Audio Theme"),
                    "b: " + _("Previous Audio Theme"),
                    "upArrow: " + _("Increase Audio Themes Volume"),
                    "downArrow: " + _("Decrease Audio Themes Volume"),
                    "s: " + _("Toggle state verbosity"),
                    "c: " + _("Speak current heading level"),
                    "o: " + _("Rotate global speech order"),
                    "y: " + _("Cycle Audio Themes"),
                    "i: " + _("Cycle Typing Sounds"),
                    "u: " + _("Toggle Typing Sounds"),
                    "a: " + _("Toggle Audio Beacon"),
                    "r: " + _("Audio Sonar"),
                    "w: " + _("Speak Object 3D Coordinates") + " " + _("(Plays 3D sound even if 3D mode is disabled)"),
                    "d: " + _("Toggle Audio Ducking"),
                    "e: " + _("Toggle Emoji Sounds"),
                    "f: " + _("Toggle App Profiles"),
                    "g: " + _("Toggle 3D Audio"),
                    "j: " + _("Speak Current URL"),
                    "k: " + _("Toggle Clipboard Announcements"),
                    "l: " + _("Toggle System Status Sounds"),
                    "m: " + _("Open Audio Themes Studio"),
                    "q: " + _("Toggle Speak Roles"),
                    "v: " + _("Open Audio Themes Settings"),
                    "x: " + _("Toggle Output Mode (Stereo/Mono)"),
                    "z: " + _("Report System Power Status"),
                    "NVDA+windows+n: " + _("Navigation Layer (arrows, s=spell, r=read all, c=copy)"),
                ]
            )
            self._helpDialog = dlg
            if dlg.ShowModal() == wx.ID_OK:
                sel = dlg.GetSelection()
                cmds = [
                    self.script_openHelp,
                    self.script_toggleAudioThemes,
                    self.script_togglePp,
                    self.script_nextAudioTheme,
                    self.script_previousAudioTheme,
                    self.script_increaseAudioThemesVolume,
                    self.script_decreaseAudioThemesVolume,
                    self.script_toggleStateVerbosity,
                    self.script_speakHeadingLevel,
                    self.script_rotateSpeechOrder,
                    self.script_cycleAudioThemes,
                    self.script_cycleTypingSounds,
                    self.script_toggleTypingSounds,
                    self.script_toggleAudioBeacon,
                    self.script_audioSonar,
                    self.script_speakObject,
                    self.script_toggleAudioDucking,
                    self.script_toggleEmojiSounds,
                    self.script_toggleAppProfiles,
                    self.script_toggle3DAudio,
                    self.script_speakCurrentURL,
                    self.script_toggleClipboard,
                    self.script_toggleSystemStatus,
                    self.script_openStudio,
                    self.script_toggleSpeakRoles,
                    self.script_openSettings,
                    self.script_toggleOutputMode,
                    self.script_reportSystemStatus,
                    self.script_navigationLayer,
                ]
                if 0 <= sel < len(cmds):
                    try:
                        cmds[sel](None)
                    except Exception:
                        log.debug("AudioThemes: swallowed Exception in __init__.runDialog")
            dlg.Destroy()
            self._helpDialog = None
            self._helpPending = False
        wx.CallAfter(runDialog)

    def terminate(self) -> Any:
        self._terminated = True
        with _shutdown_step():
            diagnostics.stop_heartbeat()
        with _shutdown_step():
            _heartbeat_timer = getattr(self, "_heartbeat_timer", None)
            if _heartbeat_timer is not None:
                _heartbeat_timer.Stop()
            self._heartbeat_timer = None
        with _shutdown_step():
            frenzy.set_role_sound_plugin(None)
        with _shutdown_step():
            _health_timer: Any = getattr(self, "_health_check_timer", None)
            if _health_timer is not None:
                _health_timer.Stop()
            self._health_check_timer = None
        with _shutdown_step():
            if self._timer_dispatch_count:
                log.info(
                    "AudioThemes: the navigation timer dispatched %d browse-mode "
                    "sound(s) that no event dispatched first; this setup still "
                    "needs the timer." % self._timer_dispatch_count
                )
            else:
                log.info(
                    "AudioThemes: the navigation timer dispatched nothing this "
                    "session; no browse-mode move was missed without an event."
                )
        with _shutdown_step():
            # The panel is imported here, not at module import: the lazy table
            # above keeps the settings dialog out of NVDA's start-up path, and a
            # plain name lookup in a function does not go through __getattr__.
            from .settings import AudioThemesSettingsPanel

            gui.settingsDialogs.NVDASettingsDialog.categoryClasses.remove(
                AudioThemesSettingsPanel
            )
        with _shutdown_step():
            if getattr(self, "_config_save_action", None) is not None:
                self._config_save_action.unregister(self._on_config_saved)
        with _shutdown_step():
            self._remove_tray_menu_items()
        with _shutdown_step():
            if self._tray_menu_timer is not None:
                self._tray_menu_timer.Stop()
                self._tray_menu_timer = None
        with _shutdown_step():
            if self._update_check_timer is not None:
                self._update_check_timer.Stop()
                self._update_check_timer = None
        with _shutdown_step():
            if self._init_browsernav_timer is not None:
                self._init_browsernav_timer.Stop()
                self._init_browsernav_timer = None
        try:
            self.restoreMonkeyPatches()
        except Exception:
            log.error("AudioThemes: restoreMonkeyPatches failed during shutdown", exc_info=True)
        try:
            self._unhook_keyboard()
        except Exception:
            log.error("AudioThemes: _unhook_keyboard failed during shutdown", exc_info=True)
        with _shutdown_step():
            if getattr(self, "_browse_move_ep", None) is not None and getattr(self, "_browse_move_handler", None) is not None:
                self._browse_move_ep.unregister(self._browse_move_handler)
        with _shutdown_step():
            if getattr(self, "_caret_move_ep", None) is not None and getattr(self, "_caret_move_handler", None) is not None:
                self._caret_move_ep.unregister(self._caret_move_handler)
        with _shutdown_step():
            self._navigation_timer.Stop()
        with _shutdown_step():
            if self._mouse_hover_timer is not None:
                self._mouse_hover_timer.Stop()
                self._mouse_hover_timer = None
            self._mouse_hover_obj = None
        with _shutdown_step():
            if self._pending_dispatch_timer is not None:
                self._pending_dispatch_timer.Stop()
                self._pending_dispatch_timer = None
            self._pending_dispatch_obj = None
            self._pending_dispatch_app = None
        with _shutdown_step():
            self._stopNavLayerTimer()
        with _shutdown_step():
            self._clipboard_mgr.terminate()
        try:
            self.handler.close()
        except Exception:
            log.error("AudioThemes: handler.close failed during shutdown", exc_info=True)
        GlobalPlugin._instance_handler = None
        with _shutdown_step():
            from .sentenceNavEngine import _unregister_sentence_nav_hooks
            _unregister_sentence_nav_hooks()
        with _shutdown_step():
            utils.threadPool.shutdown(wait=False)
        # ── BrowserNav termination ──
        with _shutdown_step():
            self.removeBrowseModeKeystrokes()
        with _shutdown_step():
            self.terminateBrowserNav()
        # Last: the BrowserNav layer wraps this wrapper, so it has to be off
        # NVDA's class before this one can be recognised and taken back.
        with _shutdown_step():
            self.quicknav_interceptor.terminate()
        # Ensure mixin classes (SentenceNavMixin, BrowserNavMixin) clean up properly.
        with _shutdown_step():
            super().terminate()

    def injectMonkeyPatches(self) -> Any:
        pp.injectMonkeyPatches()

    def restoreMonkeyPatches(self) -> Any:
        pp.restoreMonkeyPatches()

    # Browse-mode navigation: timer-based polling of navigator object.
    def _is_freeze_suppressed(self) -> Any:
        """True while sound dispatch is paused after a main-thread stall."""
        try:
            return time.monotonic() < self._freeze_suppress_until
        except Exception:
            return False

    def _schedule_pending_dispatch(self, obj: Any, app_name: Any=None) -> Any:
        """Record the most recent object whose sound was dropped because a
        freeze-suppression window opened, and dispatch it once the window
        passes -- unless a newer normal dispatch happened first."""
        self._pending_dispatch_obj = obj
        self._pending_dispatch_app = app_name
        if self._pending_dispatch_timer is None:
            self._pending_dispatch_timer = wx.CallLater(300, self._flush_pending_dispatch)

    def _flush_pending_dispatch(self) -> Any:
        """Dispatch the deferred object now that the main thread has settled."""
        self._pending_dispatch_timer = None
        obj = self._pending_dispatch_obj
        self._pending_dispatch_obj = None
        if obj is None:
            return
        if self._is_freeze_suppressed():
            # Still settling; retry shortly.
            self._pending_dispatch_obj = obj
            self._pending_dispatch_timer = wx.CallLater(100, self._flush_pending_dispatch)
            return
        try:
            if not self.handler._cached_config.get("enable_audio_themes", True) or not self.handler.active_theme:
                return
            app = self._pending_dispatch_app
            self._pending_dispatch_app = None
            obj_info = self._snapshot_obj(
                obj, foreground_app=app, want_location=self._wants_location()
            )
            with diagnostics.measure("event: focus queue"):
                utils.threadPool.add_task(self.playObject, obj_info)
            # Only queue the beacon when one is actually placed: this avoids
            # spending a slot on the single shared audio worker for nothing.
            if self._audio_beacon_location:
                utils.threadPool.add_task(self._play_beacon_sonar, obj_info)
        except Exception as e:
            log.warning(f"deferred focus dispatch (theme sound dropped): {e}")

    # The extension-point identity test costs more than the rest of a timer
    # tick together (an import and two attribute lookups), and NVDA rebuilds the
    # vision handler only when a provider terminates.  Checking once a second
    # instead of four times a second is invisible to the user and takes 80% out
    # of the tick.
    NAV_EP_RECHECK_S = 1.0

    def _ensure_nav_event_registration(self) -> Any:
        """(Re)register the vision navigation extension points.

        The extension points live on the single `vision.handler` instance.
        NVDA rebuilds that object whenever a vision provider is terminated
        (visionHandler.terminateProvider), which silently drops any direct
        registration. This re-checks (a cheap identity test) and re-registers
        when the object has changed. Safe to call repeatedly."""
        now = time.monotonic()
        if now - getattr(self, "_last_ep_check", 0.0) < self.NAV_EP_RECHECK_S:
            return
        self._last_ep_check = now
        try:
            import vision
        except Exception:
            return
        ep = getattr(getattr(vision, "handler", None), "extensionPoints", None)
        if ep is None:
            return
        if ep is getattr(self, "_registered_ep", None):
            return
        try:
            if self._browse_move_handler is None:
                self._browse_move_handler = self._on_post_browseModeMove
            if self._caret_move_handler is None:
                self._caret_move_handler = self._on_post_caretMove
            self._browse_move_ep = ep.post_browseModeMove
            self._browse_move_ep.register(self._browse_move_handler)
            self._caret_move_ep = ep.post_caretMove
            self._caret_move_ep.register(self._caret_move_handler)
            self._registered_ep = ep
            self._has_browse_move_ep = True
            self._has_caret_move_ep = True
        except Exception:
            log.debug("AudioThemes: registering navigation events failed", exc_info=True)

    def _dispatch_browse_nav(self, landed_obj: Any, tree_interceptor: Any=None, dedupe_mode: Any="browse", require_browse: Any=False) -> Any:
        """Shared gate: decide and play the theme sound for a navigation move.

        dedupe_mode:
            "browse" - time-window duplicate check (virtual-caret navigation).
            "none"   - the caller has already applied its own duplicate check
                       (the physical-caret feature tracks object identity).
        require_browse:
            True for browse-mode moves (the move must be inside a browse-mode
            tree interceptor that is not in focus/pass-through mode).
        """
        try:
            cfg = self.handler._cached_config or {}
            if not cfg.get("enable_audio_themes", True) or not self.handler.active_theme:
                return
            if landed_obj is None:
                return
            ti = tree_interceptor
            if ti is None:
                try:
                    ti = landed_obj.treeInterceptor
                except Exception:
                    ti = None
            if require_browse and (not ti or getattr(ti, "passThrough", False)):
                return
            # Container roles are not navigational targets: no theme sound for
            # documents, panes, windows, applications or unknown objects.
            if cfg.get("suppress_container_role_sounds", True):
                try:
                    if landed_obj.role in _CONTAINER_ROLES:
                        return
                except Exception:
                    log.debug("AudioThemes: could not read the landed object role", exc_info=True)
            # Skip selection extensions (shift+arrows): sounds follow caret
            # moves only.
            if cfg.get("suppress_sounds_while_selecting", True) and ti is not None:
                try:
                    _sel = ti.makeTextInfo(textInfos.POSITION_SELECTION)
                    if _sel is not None and not _sel.isCollapsed:
                        return
                except Exception:
                    log.debug("AudioThemes: could not read the selection state", exc_info=True)
            if dedupe_mode == "browse":
                if self._is_same_object_duplicate(landed_obj):
                    return
            # dedupe_mode == "none": the caller already guaranteed uniqueness
            # (the physical-caret feature tracks the object identity itself;
            # _last_caret_obj is owned by _on_post_caretMove).
            now = time.monotonic()
            if now - getattr(self, "_last_play_time", 0) < 0.08:
                return
            last_qn = getattr(self.handler, "last_quicknav_time", 0)
            if last_qn and now - last_qn < 0.3:
                return
            self._last_play_time = now
            obj_info = self._snapshot_obj(
                landed_obj, want_location=self._wants_location()
            )
            utils.threadPool.add_task(self.playObject, obj_info)
            # Only queue the beacon when one is actually placed: this avoids
            # spending a slot on the single shared audio worker for nothing.
            if self._audio_beacon_location:
                utils.threadPool.add_task(self._play_beacon_sonar, obj_info)
        except Exception as e:
            log.debug(f"AudioThemes swallowed Exception in _dispatch_browse_nav: {e}", exc_info=True)

    def _on_post_browseModeMove(self, obj: Any=None, **kwargs: Any) -> Any:
        """Vision extension point: fires on every browse-mode virtual-caret
        move (browseMode -> CursorManager._set_selection). `obj` is the browse
        mode tree interceptor."""
        try:
            # Recorded even when suppressed/disabled so the timer's safety net
            # knows the event source is alive.
            self._last_browse_move_event = time.monotonic()
            if getattr(self.handler, "_suppress_nav_event", False):
                return
            cfg = self.handler._cached_config or {}
            if cfg.get("browse_nav_engine", "auto") != "auto":
                return
            if not cfg.get("arrow_nav_sounds", True):
                return
            if obj is None or not hasattr(obj, "passThrough"):
                return
            landed = None
            try:
                info = obj.makeTextInfo(textInfos.POSITION_CARET)
                landed = (getattr(info, "focusableNVDAObjectAtStart", None)
                          or getattr(info, "NVDAObjectAtStart", None))
            except Exception:
                landed = None
            if landed is None:
                try:
                    landed = api.getNavigatorObject()
                except Exception:
                    landed = None
            self._dispatch_browse_nav(landed, obj, dedupe_mode="browse", require_browse=True)
        except Exception as e:
            log.debug(f"AudioThemes swallowed Exception in _on_post_browseModeMove: {e}", exc_info=True)

    def _on_post_caretMove(self, obj: Any=None, **kwargs: Any) -> Any:
        """Vision extension point: fires when the physical caret moves in the
        focused object (editable text etc.). Optional, gated by
        caret_nav_sounds: "off" (default) | "field" | "field_line"."""
        try:
            if getattr(self.handler, "_suppress_nav_event", False):
                return
            cfg = self.handler._cached_config or {}
            mode = cfg.get("caret_nav_sounds", "off")
            if mode == "off" or obj is None:
                return
            # VisionHandler.handleGainFocus also calls handleCaretMove for
            # objects with navigable text, which would duplicate the sound the
            # gain-focus handler is already playing. NVDA's own event_caret
            # uses the same guard.
            try:
                if eventHandler.isPendingEvents("gainFocus"):
                    return
            except Exception:
                log.debug("AudioThemes: could not query pending gainFocus events", exc_info=True)
            if not cfg.get("enable_audio_themes", True) or not self.handler.active_theme:
                return
            # Tier 1: a new caret context (object identity change) -> role sound.
            # Identity is tracked on `obj` (the object whose caret moved), which
            # is stable, and matches the gain-focus seed so entering a field
            # does not double-play the sound focus already played.
            # _last_caret_obj is owned here; the dispatcher is told the caller
            # already deduped (dedupe_mode="none") so the first dispatch is
            # never suppressed.
            if obj is not getattr(self, "_last_caret_obj", None):
                self._last_caret_obj = obj
                self._last_caret_line = None
                self._dispatch_browse_nav(obj, None, dedupe_mode="none", require_browse=False)
                return
            # Tier 2 ("field_line"): a new line inside the same object -> cue.
            if mode == "field_line":
                line_key = None
                try:
                    info = obj.makeTextInfo(textInfos.POSITION_CARET)
                    info.expand(textInfos.UNIT_LINE)
                    line_key = getattr(info, "bookmark", None)
                except Exception:
                    line_key = None
                last_line = getattr(self, "_last_caret_line", None)
                if line_key is not None and last_line is not None and line_key != last_line:
                    self._play_caret_line_cue(obj)
                self._last_caret_line = line_key
        except Exception as e:
            log.debug(f"AudioThemes swallowed Exception in _on_post_caretMove: {e}", exc_info=True)

    def _play_caret_line_cue(self, obj: Any) -> Any:
        """Short, quiet tick when the caret crosses a line inside the same
        object (caret_nav_sounds == "field_line"). Kept very short and quiet
        so it never competes with the synthesised speech."""
        try:
            if not self.handler.active_theme:
                return
            if not (self.handler._cached_config or {}).get("enable_audio_themes", True):
                return
            now = time.monotonic()
            if now - getattr(self, "_last_caret_cue_time", 0.0) < 0.06:
                return
            self._last_caret_cue_time = now
            tones.beep(660, 20, left=12, right=12)
        except Exception as e:
            log.debug(f"AudioThemes swallowed Exception in _play_caret_line_cue: {e}", exc_info=True)

    # Playback health check: one call every five seconds on its own chain, not
    # twenty timer ticks to reach the same place.  The check throttles its own
    # warning to 30 s.
    HEALTH_CHECK_INTERVAL_MS = 5000

    def _schedule_health_check(self) -> None:
        if getattr(self, "_terminated", False):
            return
        try:
            self._health_check_timer = wx.CallLater(
                self.HEALTH_CHECK_INTERVAL_MS, self._run_health_check
            )
        except Exception:
            log.debug("AudioThemes: could not schedule the playback health check")

    def _run_health_check(self) -> None:
        try:
            player = self.handler.player
            if player is not None:
                player.check_playback_health()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in check_playback_health dispatch")
        try:
            # Another add-on can wrap one of our speech hooks at any point in the
            # session.  Checked here, while the add-on is still running, instead
            # of only at unload, when telling the user is too late to help.
            frenzy.notice_if_wrapped_on_top()
        except Exception:
            log.warning("AudioThemes: could not check the speech hooks", exc_info=True)
        self._schedule_health_check()

    # The navigation timer is the browse-mode fallback.  It is kept at 250 ms
    # on purpose: slowing it down while idle would
    # add up to a second of latency to the first browse-mode sound, and the
    # product is the sound.  What it must not do is run for nothing.
    NAV_TIMER_MS = 250

    def _sync_navigation_timer(self) -> None:
        """Run the navigation timer only while theme sounds are on.

        With the add-on's sounds switched off there is nothing to dispatch and
        nothing to health-check, so the timer stops instead of waking four times
        a second and reading the navigator object through COM.
        """
        try:
            enabled = bool(self.handler._cached_config.get("enable_audio_themes", True))
        except Exception:
            enabled = True
        try:
            if enabled:
                if not self._navigation_timer.IsRunning():
                    self._navigation_timer.Start(self.NAV_TIMER_MS)
            else:
                self._navigation_timer.Stop()
        except Exception:
            log.debug("AudioThemes: swallowed Exception syncing the navigation timer")

    def _onNavigationTimer(self, event: Any) -> Any:
        """Check if the navigator object changed (e.g. arrow keys in browse mode)."""
        # Self-heal the event registration if NVDA rebuilt the vision
        # extension-points object (done whenever a vision provider is
        # terminated). Cheap identity check; no-op in the common case.
        self._ensure_nav_event_registration()
        # Freeze resilience: the timer is expected every ~250ms. A gap much
        # larger than that means the main thread was stalled (e.g. by another
        # addon's UIA polling). When the thread recovers, queued timer ticks
        # fire in a burst; skip them so we don't play sounds for stale
        # navigator positions, and pause dispatch briefly until things settle.
        now = time.monotonic()
        last_tick = getattr(self, "_last_timer_tick", 0.0)
        self._last_timer_tick = now
        if last_tick and (now - last_tick) > 0.6:
            self._freeze_suppress_until = now + 0.2
            return
        if self._is_freeze_suppressed():
            return
        try:
            try:
                if not self.handler._cached_config.get("enable_audio_themes", True):
                    # Nothing to dispatch while the sounds are off: stop the
                    # timer until they are switched back on.
                    self._sync_navigation_timer()
                    return
                if not self.handler.active_theme:
                    return
            except Exception:
                return
            # Safety net: when the browse-mode event source is registered and
            # has fired within the last 3s, the event handler owns dispatch and
            # the timer stays a fallback (an app whose browse mode does not go
            # through CursorManager, or the user set browse_nav_engine ==
            # "timer").  This is checked BEFORE the navigator read: while the
            # event owns dispatch there is nothing to read and nothing to play,
            # so the four-times-a-second COM read is skipped entirely.  The
            # tracker is marked stale instead, and the first tick after the
            # event goes quiet re-seeds it without playing, so no sound fires
            # for a position the user has already passed.
            try:
                event_owns_dispatch = (
                    self.handler._cached_config.get("browse_nav_engine", "auto") == "auto"
                    and self._has_browse_move_ep
                    and (now - getattr(self, "_last_browse_move_event", 0.0)) < 3.0
                )
            except Exception:
                event_owns_dispatch = False
            if event_owns_dispatch:
                self._nav_timer_resync = True
                return
            current_nav = api.getNavigatorObject()
            if getattr(self, "_nav_timer_resync", False):
                self._nav_timer_resync = False
                self._last_navigator_object = current_nav
                return
            if current_nav and current_nav != getattr(self, "_last_navigator_object", None):
                self._last_navigator_object = current_nav
                # `arrow_nav_sounds` gates all arrow-key navigation dispatch.
                # The navigator is still tracked above, so re-enabling the
                # option does not fire a stale sound for a position already
                # passed. The legacy speech._caretMovementScriptHelper hook no
                # longer exists in current NVDA, so the gate lives here.
                if not self.handler._cached_config.get("arrow_nav_sounds", True):
                    return
                ti = None
                try:
                    ti = current_nav.treeInterceptor
                except Exception:
                    ti = None
                # Field evidence for whether the timer is still needed: count
                # the sounds it dispatches that no event dispatched first.
                self._timer_dispatch_count = getattr(self, "_timer_dispatch_count", 0) + 1
                self._dispatch_browse_nav(current_nav, ti, dedupe_mode="browse", require_browse=True)
        except Exception as e:
            log.debug(f"AudioThemes Swallowed Exception: {e}", exc_info=True)
    def on_studio_item_clicked(self, event: Any) -> None:
        if self._studioDialog is not None:
            try:
                self._studioDialog.Raise()
                return
            except Exception:
                self._studioDialog = None
        from .studio import AudioThemesStudioStartupDialog

        with AudioThemesStudioStartupDialog(self, _("Audio Themes Studio")) as dlg:
            self._studioDialog = dlg
            dlg.Raise()
            dlg.ShowModal()
        self._studioDialog = None

    def on_settings_item_clicked(self, event: Any) -> None:
        import wx
        def do_open() -> Any:
            try:
                if hasattr(gui.mainFrame, "popupSettingsDialog"):
                    from .settings import AudioThemesSettingsPanel

                    gui.mainFrame.popupSettingsDialog(AudioThemesSettingsPanel)
                else:
                    from .settings import AudioThemesSettingsPanel

                    gui.mainFrame._popupSettingsDialog(AudioThemesSettingsPanel)
            except Exception as e:
                log.error(f"Failed to open Audio Themes settings: {e}", exc_info=True)
                ui.message(_("Failed to open settings. Please open through NVDA Preferences."))
        wx.CallAfter(do_open)

    def on_toggle_item_clicked(self, event: Any) -> None:
        enabled = conf_toggle(config.conf["audiothemes"], "enable_audio_themes", True)
        self.handler.configure()
        if enabled:
            ui.message(_("Audio themes enabled"))
        else:
            ui.message(_("Audio themes disabled"))

    @script(description=_("Report the object under the cursor with full 3D audio coordinates.") + " " + _("(Plays 3D sound even if 3D mode is disabled)"), gestures=['kb:nvda+tab'])
    def script_speakObject(self, gesture: Any) -> Any:
        if scriptHandler.getLastScriptRepeatCount() == 0:
            obj = api.getFocusObject()
            obj_info = self._snapshot_obj(obj, want_location=True)
            obj_info["force_3d"] = True
            self.playObject(obj_info)
        globalCommands.commands.script_reportCurrentFocus(gesture)

    # How often the theme folder may be read at most.  One directory read
    # (os.scandir) covers the whole folder, so twice a second is cheap even on
    # a weak device, and a sound deleted or replaced there stops playing within
    # a couple of seconds instead of at the next NVDA restart.
    THEME_WATCH_INTERVAL = 2.0

    def _watch_theme_folder(self) -> None:
        """Reload the active theme when its folder changed on disk.

        The theme used to be scanned only on a settings save or a theme switch,
        so a sound the user deleted or replaced in the folder kept playing.  The
        check is one directory listing, throttled, and only while audio themes
        are on; the reload reuses every unchanged sound, so nothing is decoded
        twice.
        """
        if not self.handler._cached_config.get("theme_folder_watch", True):
            return
        now = time.monotonic()
        if now - self._last_theme_watch < self.THEME_WATCH_INTERVAL:
            return
        self._last_theme_watch = now
        try:
            if self.handler.theme_folder_changed() and self.handler.reload_active_theme():
                log.info("AudioThemes: the active theme folder changed; its sounds were reloaded")
        except Exception:
            log.debug("AudioThemes: swallowed Exception watching the theme folder")

    def event_gainFocus(self, obj: Any, nextHandler: Any) -> Any:
        """
        Snapshot all COM properties on the main thread, then dispatch the
        plain dict to a background worker.  This eliminates the COMError
        (-2147417842, RPC_E_WRONG_THREAD) that occurred when playObject()
        accessed obj.states / obj.role from a worker thread.
        """
        self._last_focused_obj = obj
        self._last_focus_time = time.monotonic()
        self._last_play_time = self._last_focus_time
        # A focus change is the cheapest regular moment to notice that the theme
        # folder changed (throttled inside).
        self._watch_theme_folder()
        # Seed the physical-caret tracker so the optional caret feature does
        # not repeat the sound this focus event is already playing.
        self._last_caret_obj = obj
        self._last_caret_line = None
        # Also sync navigator tracking so the 250ms timer doesn't double-fire
        try:
            self._last_navigator_object = api.getNavigatorObject()
        except Exception:
            self._last_navigator_object = obj
        # Cache foreground app name on handler (avoids COM calls in keyboard hook)
        try:
            app_name = obj.appModule.appName if obj.appModule else None
            self.handler._current_app_name = app_name
            if log.isEnabledFor(log.DEBUG):
                log.debug(f"event_gainFocus app={app_name} active_theme={self.handler.active_theme.folder if self.handler.active_theme else None}")
        except Exception:
            self.handler._current_app_name = None
        try:
            nextHandler()
        except StopIteration:
            raise
        except Exception as e:
            log.debugWarning(f"event_gainFocus nextHandler: {e}")
        try:
            if not self.handler._cached_config.get("enable_audio_themes", True):
                self._last_focus_is_editable = self._is_editable(obj)
                return
            if self._is_freeze_suppressed():
                self._last_focus_is_editable = self._is_editable(obj)
                self._schedule_pending_dispatch(obj, self.handler._current_app_name)
                return
            with diagnostics.measure("event: focus snapshot"):
                obj_info = self._snapshot_obj(
                    obj,
                    foreground_app=self.handler._current_app_name,
                    want_location=self._wants_location(),
                )
            # Compute editable from snapshot dict instead of live COM object
            # (avoids redundant obj.role + obj.states COM accesses already done by _snapshot_obj)
            _r = obj_info.get("role", 0)
            _s = obj_info.get("states", frozenset())
            _ectl = (controlTypes.Role.EDITABLETEXT, controlTypes.Role.TERMINAL, controlTypes.Role.RICHEDIT)
            self._last_focus_is_editable = (_r in _ectl or controlTypes.State.EDITABLE in _s) and controlTypes.State.READONLY not in _s
            self._pending_dispatch_obj = None
            if self._is_same_object_duplicate(obj):
                return
            # The marker is set whether or not "role sounds in documents" is on:
            # the second path must know that the first already spoke for this
            # element, and which option was on when it did is not its business.
            obj_info["role_sound_seen"] = self._role_sound_seen(
                obj_info.get("role", 0), obj_info.get("name"), id(obj)
            )
            utils.threadPool.add_task(self.playObject, obj_info)
            # Only queue the beacon when one is actually placed: this avoids
            # spending a slot on the single shared audio worker for nothing.
            if self._audio_beacon_location:
                utils.threadPool.add_task(self._play_beacon_sonar, obj_info)
        except Exception as e:
            log.warning(f"event_gainFocus snapshot/dispatch (theme sound dropped): {e}")

    def _play_beacon_sonar(self, obj_info: Any) -> Any:
        if not self._audio_beacon_location or not self.handler.active_theme:
            return
        try:
            loc = obj_info.get("location")
            if not loc: return

            b_loc = self._audio_beacon_location

            b_x = b_loc[0] + (b_loc[2] / 2.0)
            b_y = b_loc[1] + (b_loc[3] / 2.0)

            c_x = loc[0] + (loc[2] / 2.0)
            c_y = loc[1] + (loc[3] / 2.0)

            dx = c_x - b_x
            dy = c_y - b_y

            desktop = self._audio_beacon_desktop
            if not desktop:
                return
            if desktop[2] == 0 or desktop[3] == 0:
                return

            nx = dx / float(desktop[2])
            # Screen y increases downward; the rest of the system maps the
            # TOP of the screen to a POSITIVE angle_y (see unspoken.play(),
            # _snapshot_obj, get_earcon_angles). Negate so a target ABOVE the
            # beacon (smaller c_y) yields a positive angle_y, keeping the
            # beacon's vertical axis consistent with every other path.
            ny = -dy / float(desktop[3])

            # Try theme beacon sound first
            if self.handler.play_theme_sound("beacon", angle_x=nx * 90.0, angle_y=ny * 50.0):
                return

            # Fallback: generate tone when theme has no beacon sound
            if is_sound_suppressed("ui_beeps"):
                return

            distance = (dx * dx + dy * dy) ** 0.5
            max_dist = (desktop[2] * desktop[2] + desktop[3] * desktop[3]) ** 0.5
            if max_dist == 0:
                closeness = 1.0
            else:
                closeness = max(0.05, 1.0 - distance / max_dist)

            pitch = int(300 + closeness * 900)
            volume = int(25 * closeness)
            pan = max(-1.0, min(1.0, nx * 2.0))
            left = int(volume * (1.0 - max(0.0, pan)))
            right = int(volume * (1.0 - max(0.0, -pan)))

            try:
                df = frenzy.get_ducking_factor("ui_beeps", self.handler._cached_config)
                if df < 1.0:
                    tones.beep(pitch, 30, left=int(left * df), right=int(right * df))
                else:
                    tones.beep(pitch, 30, left=left, right=right)
            except Exception:
                tones.beep(pitch, 30, left=left, right=right)
        except Exception as e:
            log.debug(f"AudioThemes Swallowed Exception: {e}", exc_info=True)
    def event_becomeNavigatorObject(self, obj: "NVDAObject", nextHandler: "Callable[[], None]", isFocus: bool = False) -> None:
        """
        Snapshot on main thread, dispatch dict to worker.
        isFocus=True means gainFocus already dispatched -- skip double-play.
        Also skip if this is the same object as the last gainFocus within 300ms
        (some browsers fire both events for the same element on Tab).
        """
        # Cache app name on handler (needed by event_gainFocus and speech hooks).
        # obj.appModule.appName is cheap (no COM). obj.name is a COM call that can
        # block on hung apps; only fetch it when audio themes or phonetic
        # punctuation rules could actually consume the window title.
        try:
            self.handler._current_app_name = obj.appModule.appName if obj.appModule else None
        except Exception:
            self.handler._current_app_name = None
        try:
            need_window_title = self.handler._cached_config.get("enable_audio_themes", True)
            try:
                if utils.isPhoneticPunctuationEnabled():
                    need_window_title = True
            except Exception:
                log.debug("AudioThemes: swallowed Exception in __init__.event_becomeNavigatorObject")
            # obj.name is a blocking IAccessible COM call. Only fetch the window
            # title when a loaded rule can actually consume it (non-empty
            # windowTitleRegex), otherwise skip it entirely.
            if need_window_title and utils.needs_window_title():
                self.handler._current_window_title = getattr(obj, 'name', None)
            else:
                self.handler._current_window_title = None
        except Exception:
            self.handler._current_window_title = None
        if isFocus:
            try:
                nextHandler()
            except StopIteration:
                raise
            except Exception as e:
                log.debugWarning(f"event_becomeNavigatorObject nextHandler (isFocus): {e}")
            return
        # Dedup: skip if gainFocus just fired for this very object
        if obj is self._last_focused_obj and (time.monotonic() - self._last_focus_time) < 0.3:
            try:
                nextHandler()
            except StopIteration:
                raise
            except Exception as e:
                log.debugWarning(f"event_becomeNavigatorObject nextHandler (dedup): {e}")
            return
        try:
            self.handler._current_url = None
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__.event_becomeNavigatorObject")
        try:
            nextHandler()
        except StopIteration:
            raise
        except Exception as e:
            log.debugWarning(f"event_becomeNavigatorObject nextHandler: {e}")
        try:
            if not self.handler._cached_config.get("enable_audio_themes", True) or not self.handler.active_theme:
                return
        except Exception:
            return
        if self._is_freeze_suppressed():
            self._schedule_pending_dispatch(obj, self.handler._current_app_name)
            return
        self._last_play_time = time.monotonic()
        try:
            self._last_navigator_object = api.getNavigatorObject()
        except Exception:
            self._last_navigator_object = obj
        try:
            obj_info = self._snapshot_obj(
                obj,
                foreground_app=self.handler._current_app_name,
                want_location=self._wants_location(),
            )
            self._pending_dispatch_obj = None
            # The marker is set whether or not "role sounds in documents" is on:
            # the second path must know that the first already spoke for this
            # element, and which option was on when it did is not its business.
            obj_info["role_sound_seen"] = self._role_sound_seen(
                obj_info.get("role", 0), obj_info.get("name"), id(obj)
            )
            utils.threadPool.add_task(self.playObject, obj_info)
            # Only queue the beacon when one is actually placed: this avoids
            # spending a slot on the single shared audio worker for nothing.
            if self._audio_beacon_location:
                utils.threadPool.add_task(self._play_beacon_sonar, obj_info)
        except Exception as e:
            log.warning(f"event_becomeNavigatorObject snapshot/dispatch (theme sound dropped): {e}")

    def event_valueChange(self, obj: "NVDAObject", nextHandler: "Callable[[], None]") -> None:
        # The value carries the heading level of a heading, so a cached
        # snapshot of this object is stale from here on.
        self._drop_snapshot(obj)
        try:
            if obj.role == controlTypes.Role.PROGRESSBAR:
                now = time.monotonic()
                obj_key = (id(obj), type(obj).__name__)
                last_t = self._last_progress_times.get(obj_key, 0)
                if now - last_t < 0.5:
                    try:
                        nextHandler()
                    except StopIteration:
                        raise
                    except Exception:
                        log.debug("AudioThemes: swallowed Exception in __init__.event_valueChange")
                    return
                self._last_progress_times[obj_key] = now
                if len(self._last_progress_times) > 64:
                    oldest_key = min(self._last_progress_times, key=lambda k: self._last_progress_times[k])
                    del self._last_progress_times[oldest_key]
                cfg = self.handler._cached_config
                if cfg.get("enable_audio_themes", True) and self.handler.active_theme:
                    val = obj.value
                    if val is not None:
                        try:
                            val_float = float(val.replace('%', '') if isinstance(val, str) else val)
                            min_val = float(getattr(obj, "minimum", 0) or 0)
                            max_val = float(getattr(obj, "maximum", 100) or 100)
                            if max_val > min_val:
                                percent = (val_float - min_val) / (max_val - min_val)
                            else:
                                percent = val_float / 100.0
                            percent = max(0.0, min(1.0, percent))

                            pan_mode = cfg.get("progress_pan_mode", "progress")
                            pan_range = cfg.get("progress_pan_range", 180)
                            pitch_shift = cfg.get("progress_pitch_shift", True)

                            obj_info = self._snapshot_obj(
                                obj, want_location=(pan_mode == "screen")
                            )

                            if pan_mode == "screen":
                                loc = obj_info.get("location")
                                desktop = obj_info.get("desktop_location")
                                if loc and desktop and desktop[2] > 0:
                                    bar_left = loc[0]
                                    bar_width = loc[2]
                                    sound_x = bar_left + percent * bar_width
                                    angle_x = ((sound_x - desktop[2] / 2.0) / desktop[2]) * 180.0
                                    angle_x = max(-90.0, min(90.0, angle_x))
                                else:
                                    angle_x = -(pan_range / 2.0) + (percent * pan_range)
                            else:
                                angle_x = -(pan_range / 2.0) + (percent * pan_range)

                            obj_info['progress_angle'] = angle_x
                            obj_info['progress_percent'] = percent
                            obj_info['progress_pitch_shift'] = pitch_shift
                            utils.threadPool.add_task(self.playObject, obj_info)
                        except Exception as e:
                            log.debug(f"AudioThemes event_valueChange progress: {e}")
        except Exception as e:
            log.debug(f"AudioThemes event_valueChange: {e}")
        try:
            nextHandler()
        except StopIteration:
            raise
        except Exception as e:
            log.debugWarning(f"event_valueChange nextHandler: {e}")
    def _is_editable(self, obj: Any) -> Any:
        try:
            controls = (controlTypes.Role.EDITABLETEXT, controlTypes.Role.TERMINAL, controlTypes.Role.RICHEDIT)
            return (obj.role in controls or controlTypes.State.EDITABLE in obj.states) and controlTypes.State.READONLY not in obj.states
        except (_ctypes.COMError, Exception):  # type: ignore[attr-defined]  # private COM attribute, not in typeshed
            return False

    def _hook_keyboard(self) -> Any:
        if self._keyboard_hooked:
            return
        import keyboardHandler
        import winInputHook
        self._original_keyDownEvent = keyboardHandler.internal_keyDownEvent
        keyboardHandler.internal_keyDownEvent = self._new_keyDownEvent
        try:
            winInputHook.setCallbacks(keyDown=self._new_keyDownEvent, keyUp=keyboardHandler.internal_keyUpEvent)
            log.info("AUDIO_THEMES: keyboard hook registered with winInputHook.setCallbacks")
        except Exception as e:
            log.error(f"AUDIO_THEMES: Failed to set winInputHook callbacks: {e}", exc_info=True)
        self._keyboard_hooked = True

    def _unhook_keyboard(self) -> Any:
        if not self._keyboard_hooked:
            return
        import keyboardHandler
        import winInputHook
        # Identity check before restoring: if another add-on wrapped the key
        # handler after this one did, putting our original back would drop their
        # wrapper silently - their sounds would stop with no error anywhere.
        current_handler = getattr(keyboardHandler, "internal_keyDownEvent", None)
        if getattr(current_handler, "__func__", current_handler) is not type(self)._new_keyDownEvent:
            log.warning(
                "AudioThemes: the keyboard handler was wrapped by another add-on "
                "after this one; leaving the chain in place"
            )
            try:
                # The low-level hook still points at whatever the chain now
                # holds - which is the other add-on's wrapper, not ours.
                winInputHook.setCallbacks(
                    keyDown=keyboardHandler.internal_keyDownEvent,
                    keyUp=keyboardHandler.internal_keyUpEvent,
                )
            except Exception:
                log.debug("AudioThemes: could not restore the low-level hook", exc_info=True)
            self._keyboard_hooked = False
            return
        keyboardHandler.internal_keyDownEvent = self._original_keyDownEvent
        try:
            winInputHook.setCallbacks(keyDown=keyboardHandler.internal_keyDownEvent, keyUp=keyboardHandler.internal_keyUpEvent)
            log.info("AUDIO_THEMES: keyboard hook restored")
        except Exception as e:
            log.error(f"AUDIO_THEMES: Failed to restore winInputHook callbacks: {e}", exc_info=True)
        self._keyboard_hooked = False

    def _new_keyDownEvent(self, vkCode: Any, scanCode: Any, extended: Any, injected: Any) -> Any:
        """The low-level keyboard hook: look, queue, and get out of the way.

        Two rules, both learned from a report of a dialog where the second Tab
        never arrived:

        1. Nothing here may decide that a key the add-on does not own is
           consumed. Whatever happens above, the verdict is NVDA's - the hook
           returns exactly what NVDA's own callback returns, and True when there
           is no callback to ask (True is "pass it on": winInputHook's
           keyboardHook returns 1 only when the callback returns False).
        2. Nothing here may block. The sounds this feeds are queued to the main
           thread, because a low-level hook that runs long is dropped by
           Windows, and a dropped hook is not a lost sound - it is a keyboard
           that stops answering.
        """
        if getattr(self, "_terminated", False):
            # Same rule as the speech hook: if another add-on kept this wrapper
            # in its chain after this one closed, it must pass the key straight
            # through instead of running a terminated plugin's work.
            original = getattr(self, "_original_keyDownEvent", None)
            return original(vkCode, scanCode, extended, injected) if original is not None else True
        try:
            if not injected and vkCode not in (16, 17, 18, 20, 91, 92, 144, 160, 161, 162, 163, 164, 165):
                self._last_vkCode = vkCode
                self._last_extended = extended
            self._queue_key_work(vkCode, extended, injected)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in the keyboard hook", exc_info=True)
        verdict = True
        called_original = False
        try:
            original = self._original_keyDownEvent
            if original is not None:
                called_original = True
                verdict = original(vkCode, scanCode, extended, injected)
        except Exception:
            log.error("AudioThemes: NVDA's key handler failed; passing the key on", exc_info=True)
        finally:
            # The optional key trace: one append of a plain tuple, no formatting
            # and no window text here - a low-level hook that runs long is
            # dropped by Windows.  Off unless the user started it.
            try:
                if diagnostics.key_trace_active():
                    diagnostics.record_key(vkCode, verdict, called_original)
            except Exception:
                log.debug("AudioThemes: key trace write failed", exc_info=True)
        return verdict

    def _queue_key_work(self, vkCode: Any, extended: Any, injected: Any) -> None:
        """Queue the optional work of one key press, off the hook thread."""
        if injected:
            return
        handler = getattr(self, "handler", None)
        cfg = handler._cached_config if handler is not None else {}
        if not cfg:
            return
        wants = (
            cfg.get("typing_sounds", False)
            or cfg.get("clipboard_enabled", True)
            or cfg.get("save_sound_enabled", True)
        )
        if not wants:
            return
        try:
            wx.CallAfter(self._key_work, vkCode, extended, injected)
        except Exception:
            log.debug("AudioThemes: could not queue the key work", exc_info=True)

    def _key_work(self, vkCode: Any, extended: Any, injected: Any) -> None:
        """What one key press does for the add-on: typing, clipboard, save sounds."""
        handler = getattr(self, "handler", None)
        cfg = handler._cached_config if handler is not None else {}
        # Play advanced typing sounds for non-characters
        try:
            if not injected and cfg.get("typing_sounds", False):
                # Check edit only
                play = True
                if cfg.get("typing_sounds_edit_only", True):
                    play = getattr(self, "_last_focus_is_editable", True)

                if play:
                    # Specific keys
                    if vkCode in (0x0D, 0x08, 0x10, 0x11, 0x12, 0x5B, 0x5C): # Enter, Backspace, Shift, Ctrl, Alt, Win
                        self.handler.play_typing_sound(vkCode=vkCode, extended=extended)
                    # Note: printable characters will still be caught by event_typedCharacter
                    # We don't catch them here to avoid double playing, except if we want to bypass event_typedCharacter completely.
                    # Actually event_typedCharacter is safer for letters.
        except Exception as e:
            log.debug(f"AudioThemes Swallowed Exception: {e}", exc_info=True)
        # Clipboard shortcut detection
        if not injected:
            try:
                if cfg.get("clipboard_enabled", True):
                    if winUser.getAsyncKeyState(winUser.VK_CONTROL) & 0x8000:
                        shift = winUser.getAsyncKeyState(winUser.VK_SHIFT) & 0x8000
                        if vkCode == 0x43:  # C
                            self._clipboard_mgr.announce("copy")
                        elif vkCode == 0x58:  # X
                            self._clipboard_mgr.announce("cut")
                        elif vkCode == 0x56:  # V
                            self._clipboard_mgr.announce("pasteplain" if shift else "paste")
                        elif vkCode == 0x41:  # A
                            self._clipboard_mgr.announce("selectall")
                        elif vkCode == 0x5A:  # Z
                            self._clipboard_mgr.announce("redo2" if shift else "undo")
                        elif vkCode == 0x59:  # Y
                            self._clipboard_mgr.announce("redo")
            except Exception:
                log.debug("AudioThemes: swallowed Exception in _key_work (clipboard)")
        # Document save (Ctrl+S) sound
        if not injected and handler is not None:
            try:
                if cfg.get("save_sound_enabled", True):
                    if winUser.getAsyncKeyState(winUser.VK_CONTROL) & 0x8000:
                        if vkCode == 0x53:  # S
                            app = getattr(handler, "_current_app_name", "") or ""
                            try:
                                save_apps = json.loads(cfg.get("save_sound_apps", "{}"))
                            except Exception:
                                save_apps = {}
                            if save_apps.get(app, True):
                                now = time.monotonic()
                                if now - getattr(self, "_last_save_time", 0.0) >= 0.5:
                                    self._last_save_time = now
                                    try:
                                        handler.play(
                                            {"name": "document_saved", "role": 0},
                                            SpecialProps.document_saved,
                                        )
                                    except Exception:
                                        log.debug("AudioThemes: swallowed Exception playing document_saved sound")
            except Exception:
                log.debug("AudioThemes: swallowed Exception in _key_work (save)")

    @staticmethod
    def _drop_snapshot(obj: Any) -> Any:
        """Forget a cached snapshot of one object (it changed)."""
        try:
            _snapshot_cache.pop(obj, None)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in _drop_snapshot")

    def event_stateChange(self, obj: Any, nextHandler: Any, **kwargs: Any) -> Any:
        """A control changed state: its cached snapshot no longer matches.

        Without this the 50 ms duplicate guard and the state sounds kept
        playing the state the object had when it was first snapshotted (a
        checkbox that is ticked kept sounding "unchecked").
        """
        self._drop_snapshot(obj)
        nextHandler()

    def event_nameChange(self, obj: Any, nextHandler: Any, **kwargs: Any) -> Any:
        """The name changed: the player compares names, so refresh the snapshot."""
        self._drop_snapshot(obj)
        nextHandler()

    def event_typedCharacter(self, obj: Any, nextHandler: Any, ch: Any) -> Any:
        handler = getattr(self, 'handler', None)
        if handler is not None:
            try:
                cfg = handler._cached_config
                if cfg.get("typing_sounds", False):
                    vk = getattr(self, "_last_vkCode", None)
                    ext = getattr(self, "_last_extended", None)
                    if cfg.get("typing_sounds_edit_only", True):
                        if getattr(self, "_last_focus_is_editable", True):
                            handler.play_typing_sound(ch=ch, vkCode=vk, extended=ext)
                    else:
                        handler.play_typing_sound(ch=ch, vkCode=vk, extended=ext)
            except Exception as e:
                log.debugWarning(f"event_typedCharacter: {e}")
        try:
            nextHandler()
        except StopIteration:
            raise
        except Exception as e:
            log.debugWarning(f"event_typedCharacter nextHandler: {e}")
    @script(description=_("Switches to the next audio theme."), gestures=[])
    def script_nextAudioTheme(self, gesture: Any) -> Any:
        themes = self.handler.get_installed_themes()
        if not themes: return
        current_folder = config.conf["audiothemes"].get("active_theme", "Default")
        idx = next((i for i, t in enumerate(themes) if t.folder == current_folder), -1)
        next_idx = (idx + 1) % len(themes)
        new_theme = themes[next_idx]
        _theme_choice("active_theme", new_theme.folder)
        self.handler.configure()
        ui.message(new_theme.name)

    @script(description=_("Switches to the previous audio theme."), gestures=[])
    def script_previousAudioTheme(self, gesture: Any) -> Any:
        themes = self.handler.get_installed_themes()
        if not themes: return
        current_folder = config.conf["audiothemes"].get("active_theme", "Default")
        idx = next((i for i, t in enumerate(themes) if t.folder == current_folder), -1)
        prev_idx = (idx - 1) % len(themes)
        new_theme = themes[prev_idx]
        _theme_choice("active_theme", new_theme.folder)
        self.handler.configure()
        ui.message(new_theme.name)

    @script(description=_("Increases the audio themes volume by 5 percent."), gestures=[])
    def script_increaseAudioThemesVolume(self, gesture: Any) -> Any:
        vol = conf_int(config.conf["audiothemes"], "volume", 20)
        new_vol = min(100, vol + 5)
        config.conf["audiothemes"]["volume"] = new_vol
        self.handler.configure()
        ui.message(_("Volume {vol}").format(vol=new_vol))

    @script(description=_("Decreases the audio themes volume by 5 percent."), gestures=[])
    def script_decreaseAudioThemesVolume(self, gesture: Any) -> Any:
        vol = conf_int(config.conf["audiothemes"], "volume", 20)
        new_vol = max(0, vol - 5)
        config.conf["audiothemes"]["volume"] = new_vol
        self.handler.configure()
        ui.message(_("Volume {vol}").format(vol=new_vol))

    @script(gesture="kb:NVDA+alt+n")
    def script_toggleAudioThemes(self, gesture: Any) -> Any:
        from scriptHandler import getLastScriptRepeatCount
        import ui
        isSameScript = getLastScriptRepeatCount()
        if isSameScript == 0:
            enabled = conf_toggle(config.conf["audiothemes"], "enable_audio_themes", True)
            if hasattr(self, '_tray_toggle_item') and self._tray_toggle_item:
                self._tray_toggle_item.Check(enabled)
            self.handler.configure()
            if enabled:
                ui.message(_("Enable audio themes"))
            else:
                ui.message(_("Disable audio themes"))
        elif isSameScript == 1:
            typing_enabled = conf_toggle(config.conf["audiothemes"], "typing_sounds", False)
            self.handler.configure()
            if typing_enabled:
                ui.message(_("Enable typing sounds"))
            else:
                ui.message(_("Disable typing sounds"))
    script_toggleAudioThemes.__doc__ = _("Pressing it once toggles audio themes on and off. Pressing twice toggles typing sounds.")

    def event_mouseMove(self, obj: Any, nextHandler: Any, x: Any, y: Any) -> Any:
        if obj is not self._previous_mouse_object:
            self._previous_mouse_object = obj
            try:
                cfg = self.handler._cached_config
                if (cfg.get("enable_audio_themes", True)
                        and self.handler.active_theme
                        and cfg.get("mouse_sounds_enabled", True)):
                    obj_info = self._snapshot_obj(
                        obj,
                        foreground_app=self.handler._current_app_name,
                        want_location=self._wants_location(),
                    )
                    delay = cfg.get("mouse_hover_delay", 0) or 0
                    if delay > 0:
                        # Borrowed from NavigationSounds: only the object the
                        # pointer rests on for `delay` ms plays; every new object
                        # cancels the previous pending timer.
                        timer = getattr(self, "_mouse_hover_timer", None)
                        if timer is not None:
                            try:
                                timer.Stop()
                            except Exception:
                                log.debug("AudioThemes: swallowed Exception in __init__.event_mouseMove")
                        self._mouse_hover_obj = obj
                        self._mouse_hover_timer = wx.CallLater(delay, self._play_mouse_hover_sound, obj_info)
                    else:
                        # No delay: nothing is pending; drop any stale hover
                        # reference so a leftover timer from an earlier
                        # delay>0 configuration falls back to plain playback.
                        self._mouse_hover_obj = None
                        utils.threadPool.add_task(self.playObject, obj_info)
            except Exception as e:
                log.warning(f"event_mouseMove snapshot (theme sound dropped): {e}")
        try:
            nextHandler()
        except StopIteration:
            raise
        except Exception as e:
            log.debugWarning(f"event_mouseMove nextHandler: {e}")

    def _play_mouse_hover_sound(self, obj_info: Any) -> Any:
        """Play a deferred mouse-hover sound once the hover delay has elapsed."""
        self._mouse_hover_timer = None
        hover_obj = self._mouse_hover_obj
        self._mouse_hover_obj = None
        try:
            cfg = self.handler._cached_config
            if not cfg.get("mouse_sounds_enabled", True):
                return
            if not (cfg.get("enable_audio_themes", True) and self.handler.active_theme):
                return
            # Borrowed from NavigationSounds: re-check where the pointer is
            # NOW. If it has moved to another element during the delay, the
            # object we snapshotted is no longer what is under the mouse, so
            # its sound must not play.
            if hover_obj is not None:
                try:
                    current_mouse = api.getMouseObject()
                except Exception:
                    current_mouse = hover_obj
                if current_mouse is not None and current_mouse is not hover_obj:
                    return
            utils.threadPool.add_task(self.playObject, obj_info)
        except Exception as e:
            log.debug(f"AudioThemes: _play_mouse_hover_sound failed: {e}")
    def event_show(self, obj: Any, nextHandler: Any) -> Any:
        try:
            if getattr(obj, "role", None) == controlTypes.Role.HELPBALLOON:
                if self.handler._cached_config.get("enable_audio_themes", True) and self.handler.active_theme:
                    obj_info = self._snapshot_obj(
                        obj,
                        extra_snd=SpecialProps.notify,
                        foreground_app=self.handler._current_app_name,
                        want_location=self._wants_location(),
                    )
                    utils.threadPool.add_task(self.playObject, obj_info)
        except Exception as e:
            log.debugWarning(f"event_show: {e}")
        try:
            nextHandler()
        except StopIteration:
            raise
        except Exception as e:
            log.debugWarning(f"event_show nextHandler: {e}")
    def event_documentLoadComplete(self, obj: Any, nextHandler: Any) -> Any:
        # Cache app name on handler
        try:
            self.handler._current_app_name = obj.appModule.appName if obj.appModule else None
        except Exception:
            self.handler._current_app_name = None
        try:
            if self.handler._cached_config.get("enable_audio_themes", True) and self.handler.active_theme:
                try:
                    obj_info = self._snapshot_obj(
                        obj,
                        extra_snd=SpecialProps.loaded,
                        foreground_app=self.handler._current_app_name,
                        want_location=self._wants_location(),
                    )
                    utils.threadPool.add_task(self.playObject, obj_info)
                except Exception as e:
                    log.debug(f"AudioThemes event_documentLoadComplete: {e}")
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__.event_documentLoadComplete")
        try:
            nextHandler()
        except StopIteration:
            raise
        except Exception as e:
            log.debugWarning(f"event_documentLoadComplete nextHandler: {e}")
    def _is_same_object_duplicate(self, obj: Any) -> Any:
        """True when obj is the same element we last played a sound for within
        the configured dedup window (default 250ms). Electron/Chromium re-send
        focus and caret events for one element with 100-400ms spacing, so a
        plain time-only throttle let duplicates through while this window never
        blocks a genuinely different element. 0 disables the feature."""
        try:
            window = (self.handler._cached_config or {}).get("dedupe_same_object_ms", 250) or 0
            if window <= 0:
                self._last_dedup_obj = obj
                return False
            now = time.monotonic()
            if obj is not None and obj is getattr(self, "_last_dedup_obj", None):
                if now - getattr(self, "_last_dedup_time", 0.0) < window / 1000.0:
                    return True
            self._last_dedup_obj = obj
            self._last_dedup_time = now
            return False
        except Exception:
            return False

    def playObject(self, obj_info: Any) -> Any:
        """
        Resolve the sound for an object and play it.

        obj_info is a plain dict produced by _snapshot_obj() on the main
        thread.  It contains: role, states, name, location, windowClassName,
        parent_role, previous_role, next_role, snd.

        NO COM access occurs here -- everything was pre-extracted.
        """
        # A task queued before the add-on was unloaded must not play a sound
        # after it: the hook is restored, but the worker queue still drains.
        if getattr(self, "_terminated", False):
            return
        try:
            foreground_app = obj_info.get("foreground_app")
            theme = self.handler.get_theme_for_app(foreground_app)
            if log.isEnabledFor(log.DEBUG):
                log.debug(f"playObject app={foreground_app} theme={'present' if theme else 'None'} role={obj_info.get('role', 0)}")

            current_states = obj_info.get("states", frozenset())

            fl_cfg = getattr(self.handler, '_cached_config', None) or {}
            suppress_role = fl_cfg.get("state_sounds_suppress_role", True)

            # --- State-based sound ------------------------------------------
            state_played = False
            if theme and current_states:
                # Container roles never produce state sounds (borrowed from
                # NavigationSounds): a "focused"/"checked" sound for a
                # document/pane/window is noise, not navigation feedback.
                suppress_container = fl_cfg.get("suppress_container_role_sounds", True)
                if not (suppress_container and obj_info.get("role", 0) in _CONTAINER_ROLES):
                    # Deterministic order (borrowed from NavigationSounds):
                    # iterate states by _STATE_PRIORITY instead of relying on
                    # frozenset iteration order.
                    ordered_states = sorted(current_states, key=state_sort_key)
                    if suppress_role:
                        # Old behavior: first matching state sound breaks, role sound skipped
                        theme_sounds = theme.sounds
                        for state in ordered_states:
                            state_snd = state + STATE_OFFSET
                            has_state_snd = state_snd in theme_sounds
                            if has_state_snd:
                                self.handler.play(obj_info, state_snd, _pre_resolved_theme=theme)
                                state_played = True
                                break
                    else:
                        # New behavior: play ALL matching state sounds, then role sound
                        theme_sounds = theme.sounds
                        for state in ordered_states:
                            state_snd = state + STATE_OFFSET
                            has_state_snd = state_snd in theme_sounds
                            if has_state_snd:
                                self.handler.play(obj_info, state_snd, _pre_resolved_theme=theme)

            # The documentation has always said a state sound replaces the role
            # sound ("State sounds suppress the role sound"); the role sound used
            # to play on top of it, two sounds for one element.  Honour the option.
            if state_played and suppress_role:
                return

            # --- Emoji role sound suppression ---
            emoji_suppress = fl_cfg.get("emoji_suppress_role_sound", False)
            if emoji_suppress and (
                obj_info.get("suppress_role_sound") or
                _text_contains_emoji(obj_info.get("name", ""))
            ):
                return

            if obj_info.get("role_sound_seen"):
                # The other path already played this element's role sound; the
                # state sound above belongs to this path and stays.
                return

            # --- Role-based sound (always played unless suppress_role + a state played) ---
            # A role sound that came from the speech path is a role sound only:
            # first/last detection must not rewrite it (a solo list item used to
            # play the "first item" sound instead of its role sound).
            order = None if obj_info.get("from_role_sound") else self.getOrder(obj_info)
            snd = obj_info.get("snd")
            if snd is None:
                is_protected = (
                    controlTypes.State.PROTECTED in current_states
                )
                if is_protected:
                    snd = SpecialProps.protected
                elif order:
                    snd = order
                else:
                    snd = obj_info.get("role", 0)
                    if not snd and not obj_info.get("force_3d", False):
                        return

            self.handler.play(obj_info, snd, _pre_resolved_theme=theme)

        except Exception as e:
            log.warning(f"playObject failed (theme sound dropped): {e}")
            return

    def _role_sound_seen(self, role_val: Any, name: Any, obj_id: Any = None) -> bool:
        """Whether this element's role sound was just played by the other path.

        One element is described twice - by the focus or navigator event, and
        by the control field the speech hook sees - and each path played its
        role sound, so a focused button sounded twice.  The first path to ask
        marks the element; the second sees it.

        ``obj_id`` is the element's identity (``id(obj)``) when the caller has
        one.  It is what makes an element with no accessible name matchable
        across the two paths: without it two unnamed elements cannot be told
        apart, and they both played.  The identity of the last element a marker
        was set for is kept in ``_last_role_sound_obj_id`` so the speech path,
        which never sees an object, can name the element it is describing.
        """
        now = time.monotonic()
        # The event path carries the role object, the speech path its integer
        # value; one key for both.  A heading is one kind of element whatever
        # its level, so the level is not part of the key: the two paths can
        # describe the same heading at different levels.
        role_key = getattr(role_val, "value", role_val)
        try:
            # One key for every spelling of a heading: the speech path carries
            # the integer, the event path the enum member, and the level is not
            # part of the element.
            if (
                "heading" in str(getattr(role_val, "name", "")).lower()
                or role_key in _HEADING_ROLE_VALUES
            ):
                role_key = "heading"
        except Exception:
            log.debug("AudioThemes: could not normalise a heading role", exc_info=True)
        # A named element is identified by its role and its name.  An element
        # with no accessible name is identified by the object it is: the same
        # element described twice is one sound, and two different unnamed
        # elements stay two sounds.  Without an identity there is nothing to
        # match on, and the two paths both play (a lost sound is worse than a
        # duplicate one).
        key: tuple = (role_key, name)
        if not isinstance(name, str) or not name:
            if obj_id is None:
                return False
            key = (role_key, "object", obj_id)
        try:
            with _role_sound_shared_lock:
                seen: dict = getattr(self, "_role_sound_seen_times", None) or {}
                self._role_sound_seen_times = seen
                last = seen.get(key)
                if last is not None and (now - last) < _ROLE_SOUND_SHARED_WINDOW_S:
                    # Consumed on the match: one duplicate is blocked, not every
                    # repeat for the rest of the window.
                    seen.pop(key, None)
                    return True
                if len(seen) >= _ROLE_SOUND_SHARED_LIMIT:
                    # Constant-time eviction: dicts keep insertion order, so the
                    # first key is the oldest.  Scanning for expired keys here
                    # cost 80 us per field once the map was full.
                    seen.pop(next(iter(seen)), None)
                seen[key] = now
                if obj_id is not None:
                    # The speech path has no object of its own: remember which
                    # element this marker belongs to (see _unspoken_play_role).
                    self._last_role_sound_obj_id = obj_id
        except Exception:
            return False
        return False

    def _current_element_id(self) -> Any:
        """Identity of the element the speech path is describing, or None.

        The speech hook only sees a control field, never an object.  The field
        belongs to the element whose marker was set last, which is the same
        element the event path just played for - that is exactly the duplicate
        being prevented.  Before any event path has run there is no identity and
        no marker to match.
        """
        return getattr(self, "_last_role_sound_obj_id", None)

    def _unspoken_play_role(self, role_val: Any, states: Any, heading_level: Any=None, name: Any=None) -> Any:
        """Play a sound for a role encountered during speech output."""
        if getattr(self, "_terminated", False):
            return
        try:
            # Route heading levels 1-9 to SpecialProps heading1..9
            if heading_level is not None and heading_level >= 1:
                h_key = _HEADING_LEVEL_MAP.get(heading_level)
                if h_key is not None:
                    role_val = h_key.value
            if self._role_sound_seen(role_val, name, self._current_element_id()):
                # The focus or navigator event already played this element.
                return
            foreground_app = utils.getCurrentContext()[0]
            suppress_role = is_emoji_suppress_role_flag_set()
            obj_info = {
                "role": role_val,
                "states": frozenset(states) if isinstance(states, (list, set)) else frozenset(),
                "foreground_app": foreground_app,
                "snd": None,
                "force_3d": False,
                "suppress_role_sound": suppress_role,
                # A role sound has no object, so the player's same-name dedupe
                # treated every one of them as one sound and dropped all but one
                # within 50 ms.  Each request carries its own name; a repeated
                # field is the frenzy throttle's job, keyed by the field itself.
                "name": "role:%s:%d" % (role_val, next(_role_sound_serial)),
                # This request is a role sound only (see playObject).
                "from_role_sound": True,
            }
            utils.threadPool.add_task(self.playObject, obj_info)
        except Exception as e:
            log.warning(f"_unspoken_play_role failed (theme sound dropped): {e}")

    def getOrder(self, obj_info: Any, parrole: Any=None, chrole: Any=None) -> Any:
        """Determine first/last item in any container from pre-extracted dict.

        Supports universal first/last detection for ALL roles, configurable
        via ``universal_fl_enabled``, ``fl_enabled_roles``, and
        ``fl_solo_behavior`` in the Audio Themes config.
        """
        role = obj_info.get("role")
        if not role:
            return None

        # Cache FL config once per object (snapshot from last configure())
        try:
            fl_cfg = self.handler._cached_config
        except Exception:
            fl_cfg = {}

        # Legacy mode: only LISTITEM / TREEVIEWITEM
        if not fl_cfg.get("universal_fl_enabled", True):
            if parrole is None:
                if role == controlTypes.Role.TREEVIEWITEM:
                    parrole = controlTypes.Role.TREEVIEW.value
                else:
                    parrole = controlTypes.Role.LIST.value
            if chrole is None:
                if role == controlTypes.Role.TREEVIEWITEM:
                    chrole = controlTypes.Role.TREEVIEWITEM.value
                else:
                    chrole = controlTypes.Role.LISTITEM.value
            if role != chrole:
                return None
            parent_role = obj_info.get("parent_role")
            if parent_role is not None and parent_role != parrole:
                return None
            prev_role = obj_info.get("previous_role")
            if prev_role is None or prev_role != chrole:
                return SpecialProps.first
            next_role = obj_info.get("next_role")
            if next_role is None or next_role != chrole:
                return SpecialProps.last
            return None

        # --- Universal mode ------------------------------------------------
        # Check role filter – which roles are enabled for FL detection?
        fl_enabled_set = fl_cfg.get("fl_enabled_roles_set")
        if fl_enabled_set is not None:
            r_name = _role_name(role)
            if r_name and r_name not in fl_enabled_set:
                return None

        prev_role = obj_info.get("previous_role")
        next_role = obj_info.get("next_role")
        prev_same_role = obj_info.get("prev_same_role")
        next_same_role = obj_info.get("next_same_role")
        fl_mode = fl_cfg.get("fl_detection_mode", "strict")

        # Fast path using positionInfo if available
        idx = obj_info.get("indexInGroup")
        total = obj_info.get("similarItemsInGroup")
        if idx is not None and total is not None and idx > 0 and total > 0:
            is_first = (idx == 1)
            is_last = (idx == total)
        else:
            # Determine is_first / is_last based on detection mode (legacy fallback)
            if fl_mode == "strict":
                # Only same-role siblings count (ignores separators, headings, etc.)
                is_first = prev_same_role is None
                is_last = next_same_role is None
            elif fl_mode == "any_sibling":
                # Any adjacent item counts (current v9.31 behavior)
                is_first = prev_role is None
                is_last = next_role is None
            else:
                # "smart" (default) – same-role check with any-sibling fallback
                if prev_same_role is not None:
                    is_first = False
                elif prev_role is None:
                    is_first = True
                else:
                    # prev exists but different role, no same-role found → first
                    is_first = True
                if next_same_role is not None:
                    is_last = False
                elif next_role is None:
                    is_last = True
                else:
                    is_last = True

        # Solo items: no siblings at all (regardless of mode)
        has_any_adjacent = prev_role is not None or next_role is not None
        if is_first and is_last and not has_any_adjacent:
            solo = fl_cfg.get("fl_solo_behavior", "none")
            if solo == "first":
                return SpecialProps.first
            elif solo == "last":
                return SpecialProps.last
            return None  # "none" – skip solo items

        if is_first:
            return SpecialProps.first
        if is_last:
            return SpecialProps.last
        return None

    @script(description=_("Toggle Earcons and Speech Rules."), gestures=['kb:NVDA+Alt+p'])
    def script_togglePp(self, gesture: Any) -> Any:
        enabled = utils.getConfig("enabled")
        enabled = not enabled
        utils.setConfig("enabled", enabled)
        if enabled:
            msg = _("Earcons and Speech Rules on")
        else:
            msg = _("Earcons and Speech Rules off")
        ui.message(msg)

    @script(description=_("Toggle state verbosity reporting."), gestures=['kb:NVDA+Alt+['])
    def script_toggleStateVerbosity(self, gesture: Any) -> Any:
        verbose = utils.getConfig("stateVerbose")
        verbose = not verbose
        utils.setConfig("stateVerbose", verbose)
        if verbose:
            msg = _("Verbose state reporting")
        else:
            msg = _("Concise state reporting")
        ui.message(msg)
        frenzy.updateRules()

    @script(description=_("Rotates the global speech order format."), gestures=[])
    def script_rotateSpeechOrder(self, gesture: Any) -> Any:
        fmt = config.conf["audiothemes"].get("announceFormat", "0")
        
        if fmt == "0":
            new_fmt = "rsc"
            msg = _("Speech order: Role, State, Name")
        elif fmt == "rsc":
            new_fmt = "sc"
            msg = _("Speech order: State, Name")
        else:
            new_fmt = "0"
            msg = _("Speech order: Default (Name, Role, State)")
            
        config.conf["audiothemes"]["announceFormat"] = new_fmt
        try:
            self.handler.configure()
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__.script_rotateSpeechOrder")
        ui.message(msg)

    @script(description=_("Speak current heading level."), gestures=['kb:NVDA+h'])
    def script_speakHeadingLevel(self, gesture: Any) -> Any:
        count=scriptHandler.getLastScriptRepeatCount()
        focus  = api.getFocusObject()
        if focus is None:
            ui.message(_("No heading level information"))
            return
        try:
            if focus.treeInterceptor is not None:
                if not focus.treeInterceptor.passThrough:
                    focus = focus.treeInterceptor
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__.script_speakHeadingLevel")
        try:
            info = focus.makeTextInfo(textInfos.POSITION_CARET)
        except Exception:
            ui.message(_("No heading level information"))
            return
        info.expand(textInfos.UNIT_CHARACTER)
        fields = info.getTextWithFields()
        levelFound = False
        for field in fields:
            if(
                isinstance(field,textInfos.FieldCommand)
                and field.command == "controlStart"
            ):
                try:
                    role = field.field['role']
                    level = field.field['level']
                except KeyError:
                    continue
                if count == 0 and role != controlTypes.Role.HEADING:
                    continue
                roleText = role.displayString
                ui.message(_("{roleText} level {level}").format(**locals()))
                levelFound = True
        if not levelFound:
            ui.message(_("No heading level information"))

    @script(description=_("Cycles through available audio themes."), gestures=['kb:NVDA+alt+t'])
    def script_cycleAudioThemes(self, gesture: Any) -> Any:
        themes = self.handler.get_installed_themes()
        if not themes:
            ui.message(_("No audio themes available"))
            return

        # The active theme is stored as its folder name, and get_active_theme()
        # builds the path from that same value.  Writing the display name here
        # made the shortcut announce a theme it never activated: a name with a
        # space, or in another script, is not the folder it lives in, and every
        # theme in the store is named that way.
        current = conf_str(config.conf["audiothemes"], "active_theme", "Default")
        folders = [t.folder for t in themes]
        try:
            current_idx = folders.index(current)
        except ValueError:
            current_idx = -1

        next_idx = (current_idx + 1) % len(themes)
        next_theme = themes[next_idx]

        _theme_choice("active_theme", next_theme.folder)
        self.handler.configure()
        ui.message(_("Audio theme: {theme}").format(theme=next_theme.name))

    @script(description=_("Cycles through available typing sound packs."), gestures=['kb:NVDA+alt+y'])
    def script_cycleTypingSounds(self, gesture: Any) -> Any:
        from .handler import get_typing_sound_packs
        packs = get_typing_sound_packs()
        if not packs:
            ui.message(_("No typing sound packs available"))
            return
            
        current = conf_str(config.conf["audiothemes"], "typing_sound_pack", "1blueSwitch")
        try:
            current_idx = packs.index(current)
        except ValueError:
            current_idx = -1
            
        next_idx = (current_idx + 1) % len(packs)
        next_pack = packs[next_idx]
        
        config.conf["audiothemes"]["typing_sound_pack"] = next_pack
        self.handler.configure()
        ui.message(_("Typing sounds: {pack}").format(pack=next_pack))

    @script(description=_("Toggles typing sounds on and off."), gestures=['kb:NVDA+alt+k'])
    def script_toggleTypingSounds(self, gesture: Any) -> Any:
        typing_enabled = conf_toggle(config.conf["audiothemes"], "typing_sounds", False)
        self.handler.configure()
        if typing_enabled:
            ui.message(_("Typing sounds enabled"))
        else:
            ui.message(_("Typing sounds disabled"))

    @script(description=_("Sets an audio beacon at the current navigator object. Navigate around to hear a sonar ping relative to this beacon."), gestures=[])
    def script_toggleAudioBeacon(self, gesture: Any) -> Any:
        if self._audio_beacon_location:
            self._audio_beacon_location = None
            self._audio_beacon_desktop = None
            # Snapshots taken while the beacon was placed may carry no
            # location; with the beacon gone they must not be reused either
            # way (the next placement would read them back).
            self._drop_all_snapshots()
            ui.message(_("Audio beacon removed"))
            return
            
        obj = api.getNavigatorObject()
        if not obj or not obj.location:
            ui.message(_("Current object has no location"))
            return
            
        self._audio_beacon_location = tuple(obj.location)
        # From here on every sound needs the object's location, and the cache
        # holds snapshots taken without it: drop them, or the beacon reads a
        # stale snapshot and stays silent.
        self._drop_all_snapshots()
        desktop = api.getDesktopObject()
        if desktop and desktop.location:
            self._audio_beacon_desktop = tuple(desktop.location)
            
        ui.message(_("Audio beacon dropped at current location"))
        from .utils import is_sound_suppressed
        if is_sound_suppressed("ui_beeps"):
            return
        try:
            from . import frenzy
            df = frenzy.get_ducking_factor("ui_beeps")
            if df < 1.0:
                tones.beep(800, 100, left=int(25*df), right=int(25*df))
                tones.beep(1200, 100, left=int(25*df), right=int(25*df))
            else:
                tones.beep(800, 100)
                tones.beep(1200, 100)
        except Exception:
            tones.beep(800, 100)
            tones.beep(1200, 100)

    @script(description=_("Audio Sonar: Sweeps the active window to create an audio map of its elements."), gestures=['kb:NVDA+Alt+r'])
    def script_audioSonar(self, gesture: Any) -> Any:
        # A sweep is already running: ignore the repeat press instead of
        # interrupting it (and skip the COM collection work entirely).
        if self._sonar_sweep_active:
            return
        obj = api.getForegroundObject()
        if not obj:
            return
            
        children = []
        def collect_children(root: Any, depth: Any=0) -> Any:
            if depth > 1: return
            try:
                for child in root.children:
                    loc = child.location
                    if loc and loc[2] > 0 and loc[3] > 0:
                        children.append(child)
                    collect_children(child, depth + 1)
            except Exception as e:
                log.debug(f"AudioThemes Swallowed Exception: {e}", exc_info=True)
        collect_children(obj)
        # sort by X coordinate
        try:
            children.sort(key=lambda c: c.location[0] if c.location else 0)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in __init__.script_audioSonar")
        
        snapshots = []
        for child in children:
            try:
                obj_info = self._snapshot_obj(child, want_location=True)
                obj_info["force_3d"] = True
                # Force X pan based on screen position.  The location is read
                # with .get() on purpose: a missing key or a None here used to
                # raise inside the loop and drop the element from the map with
                # only a debug line, so part of the window went silent.
                desktop = obj_info.get("desktop_location")
                loc = obj_info.get("location")
                if loc is None:
                    log.debug("AudioThemes sonar: %r has no location; it is left out of the sweep", getattr(child, "name", ""))
                    continue
                if desktop and desktop[2] > 0:
                    c_x = loc[0] + (loc[2] / 2.0)
                    nx = (c_x / float(desktop[2])) - 0.5 # -0.5 to 0.5
                    obj_info["progress_angle"] = nx * 90.0 # -45 to 45
                snapshots.append(obj_info)
            except Exception as e:
                log.debug(f"AudioThemes Swallowed Exception: {e}", exc_info=True)
        # Claim the sweep slot now that we are about to dispatch the sounds
        # (guarded above, so a rapid double press can never start two sweeps).
        self._sonar_sweep_active = True

        def sweep() -> Any:
            try:
                for obj_info in snapshots:
                    try:
                        self.playObject(obj_info)
                        time.sleep(0.04)
                    except Exception as e:
                        log.debug(f"AudioThemes Swallowed Exception: {e}", exc_info=True)
            finally:
                self._sonar_sweep_active = False
        # Run on a short-lived daemon thread instead of the shared audio worker:
        # the 40ms-per-element pacing would otherwise block every theme sound
        # for up to N*40ms (e.g. ~1.2s for a 30-element window).
        try:
            threading.Thread(target=sweep, daemon=True, name="AudioThemesSonar").start()
        except Exception:
            # If the pool also refuses the task the sweep never runs, so release
            # the guard instead of leaving sonar permanently disabled.
            if not utils.threadPool.add_task(sweep):
                self._sonar_sweep_active = False

    @script(description=_("Toggles audio ducking on and off."))
    def script_toggleAudioDucking(self, gesture: Any) -> Any:
        enabled = conf_toggle(config.conf["audiothemes"], "audio_ducking_enabled", False)
        self.handler.configure()
        ui.message(_("Audio ducking enabled") if enabled else _("Audio ducking disabled"))

    @script(description=_("Toggles emoji enhancement sounds on and off."), gestures=['kb:NVDA+alt+e'])
    def script_toggleEmojiSounds(self, gesture: Any) -> Any:
        enabled = conf_toggle(config.conf["audiothemes"], "emoji_enabled", False)
        self.handler.configure()
        ui.message(_("Emoji sounds enabled") if enabled else _("Emoji sounds disabled"))

    @script(description=_("Toggles app-specific audio profiles on and off."))
    def script_toggleAppProfiles(self, gesture: Any) -> Any:
        enabled = conf_toggle(config.conf["audiothemes"], "app_profiles_enabled", True)
        self.handler.configure()
        ui.message(_("App profiles enabled") if enabled else _("App profiles disabled"))

    @script(description=_("Toggles 3D spatial audio mode on and off."))
    def script_toggle3DAudio(self, gesture: Any) -> Any:
        enabled = conf_toggle(config.conf["audiothemes"], "audio3d", False)
        self.handler.configure()
        ui.message(_("3D audio enabled") if enabled else _("3D audio disabled"))

    @script(description=_("Toggles clipboard announcement sounds on and off."), gestures=['kb:NVDA+alt+c'])
    def script_toggleClipboard(self, gesture: Any) -> Any:
        enabled = conf_toggle(config.conf["audiothemes"], "clipboard_enabled", True)
        self.handler.configure()
        ui.message(_("Clipboard announcements enabled") if enabled else _("Clipboard announcements disabled"))

    @script(description=_("Toggles system status monitoring sounds on and off."))
    def script_toggleSystemStatus(self, gesture: Any) -> Any:
        enabled = conf_toggle(config.conf["audiothemes"], "sys_status_enabled", False)
        self.handler.configure()
        ui.message(_("System status sounds enabled") if enabled else _("System status sounds disabled"))

    @script(description=_("Opens the Audio Themes Studio to create and edit themes."))
    def script_openStudio(self, gesture: Any) -> Any:
        if self._studioDialog is not None:
            try:
                self._studioDialog.Raise()
                return
            except Exception:
                self._studioDialog = None
        from .studio import AudioThemesStudioStartupDialog

        with AudioThemesStudioStartupDialog(self, _("Audio Themes Studio")) as dlg:
            self._studioDialog = dlg
            dlg.Raise()
            dlg.ShowModal()
        self._studioDialog = None

    @script(description=_("Toggles speaking of object roles on and off."))
    def script_toggleSpeakRoles(self, gesture: Any) -> Any:
        enabled = conf_toggle(config.conf["audiothemes"], "speak_roles", True)
        self.handler.configure()
        ui.message(_("Speak roles enabled") if enabled else _("Speak roles disabled"))

    @script(description=_("Opens the Audio Themes settings panel."))
    def script_openSettings(self, gesture: Any) -> Any:
        import wx
        from gui import mainFrame
        def do_open() -> Any:
            try:
                if hasattr(mainFrame, "popupSettingsDialog"):
                    from .settings import AudioThemesSettingsPanel

                    mainFrame.popupSettingsDialog(AudioThemesSettingsPanel)
                else:
                    from .settings import AudioThemesSettingsPanel

                    mainFrame._popupSettingsDialog(AudioThemesSettingsPanel)
            except Exception as e:
                log.error(f"Failed to open Audio Themes settings: {e}", exc_info=True)
                ui.message(_("Failed to open settings. Please open through NVDA Preferences."))
        wx.CallAfter(do_open)

    @script(description=_("Cycles the audio output mode between stereo and mono."))
    def script_toggleOutputMode(self, gesture: Any) -> Any:
        current = conf_str(config.conf["audiothemes"], "output_mode", "stereo")
        new_mode = "mono" if current == "stereo" else "stereo"
        config.conf["audiothemes"]["output_mode"] = new_mode
        self.handler.configure()
        ui.message(_("Output mode: {mode}").format(mode=new_mode))

    @script(description=_("Reports current system power status (battery and AC)."))
    def script_reportSystemStatus(self, gesture: Any) -> Any:
        try:
            class SYSTEM_POWER_STATUS(ctypes.Structure):
                # BatteryLifePercent is a BYTE in the Win32 struct and Windows
                # reports 255 for "unknown" (desktops, some VMs). A signed
                # c_byte read that back as -1, so the "unknown" branch below
                # never matched and the user heard "battery -1%".
                _fields_ = [
                    ("ACLineStatus", ctypes.c_ubyte),
                    ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte),
                    ("Reserved1", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.wintypes.DWORD),
                    ("BatteryFullLifeTime", ctypes.wintypes.DWORD),
                ]
            sps = SYSTEM_POWER_STATUS()
            ret = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps))  # type: ignore[attr-defined]  # Windows-only: absent from typeshed off Windows
            if ret:
                ac = _("Plugged in") if sps.ACLineStatus == 1 else _("On battery")
                if sps.BatteryLifePercent == 255:
                    msg = _("System status: {ac}, battery status unknown").format(ac=ac)
                else:
                    msg = _("System status: {ac}, battery {percent}%").format(ac=ac, percent=sps.BatteryLifePercent)
                ui.message(msg)
            else:
                ui.message(_("Unable to retrieve system power status"))
        except Exception:
            ui.message(_("Unable to retrieve system power status"))

    # ────────────────────────────────────────────────
    # SentenceNav scripts are inherited from SentenceNavMixin:
    #   Alt+DownArrow  → script_nextSentence
    #   Alt+UpArrow    → script_previousSentence
    #   NVDA+Alt+S     → script_currentSentence
    #   Alt+Win+Down   → script_nextPhrase
    #   Alt+Win+Up     → script_previousPhrase
    #
    # BrowserNav scripts are injected via injectBrowseModeKeystrokes():
    #   NVDA+Alt+DownArrow  → moveToNextSibling
    #   NVDA+Alt+UpArrow    → moveToPreviousSibling
    #   NVDA+Alt+LeftArrow  → moveToParent
    #   NVDA+Alt+RightArrow → moveToChild
    #   NVDA+O              → rotor
    #   J / Shift+J         → QuickJump
    #   etc.
    #
    # Plain DownArrow/UpArrow → NVDA built-in line navigation (no override!)
    # ────────────────────────────────────────────────

    # Clipboard detection is handled via keyboard hook in _new_keyDownEvent
    # to avoid breaking NVDA's built-in clipboard handling.
    # ────────────────────────────────────────────────
