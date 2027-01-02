from __future__ import annotations

import logging
import textInfos
from browseMode import BrowseModeTreeInterceptor
from typing import Optional, Callable, Any, cast
from inputCore import InputGesture
import controlTypes
from . import utils
from .handler import role_name_to_int, SpecialProps

# Sound key for each heading level, so a heading plays its own level sound
# instead of the generic heading one.
_HEADING_SOUND_KEYS = {
    level: getattr(SpecialProps, "heading%d" % level).value for level in range(1, 10)
}


def _landed_heading_level(new_selection: Any) -> Any:
    """The heading level of the element the caret landed on, or None.

    Quick-nav "h" lands on a heading of any level, and "1".."6" can still land
    on another level in a page whose markup disagrees with the key. The sound
    should be that heading's own level.
    """
    if new_selection is None:
        return None
    try:
        obj = new_selection.NVDAObjectAtStart
    except Exception:
        return None
    if obj is None:
        return None
    for attr in ("headingLevel", "value", "description"):
        try:
            raw = getattr(obj, attr, None)
        except Exception:
            continue
        if raw is None:
            continue
        try:
            level = int(str(raw).strip())
        except (TypeError, ValueError):
            continue
        if 1 <= level <= 9:
            return level
    return None

log = logging.getLogger(__name__)

# Container/document roles that are never a form control we want a themed
# sound for. When the object at the caret is one of these, walk up to the
# nearest real control (e.g. an editable combo box that a quick-nav "edit"
# actually landed on).
_QUICKNAV_SKIP_ROLES = None


def _get_quicknav_skip_roles() -> set:
    global _QUICKNAV_SKIP_ROLES
    if _QUICKNAV_SKIP_ROLES is None:
        skip = set()
        for name in ("UNKNOWN", "DOCUMENT", "LANDMARK", "REGION", "GROUPING",
                     "PARAGRAPH", "PANE", "WINDOW", "FRAME", "APPLICATION",
                     "DIALOG", "ROOT_PANE", "TEXT_FRAME"):
            role = getattr(controlTypes.Role, name, None)
            if role is not None:
                skip.add(int(role))
        _QUICKNAV_SKIP_ROLES = skip
    return _QUICKNAV_SKIP_ROLES


def _actual_landed_role(new_selection: Any) -> Any:
    """Best-effort real role of the element the browse-mode caret landed on.

    A quick-nav "edit" (E) can land on an editable combo box, a search field,
    a multi-line edit, etc. This inspects the object at the new caret and walks
    up from generic containers until a concrete control role is found, so the
    correct themed sound plays. Returns None when no concrete control is found.
    """
    if new_selection is None:
        return None
    try:
        obj = new_selection.NVDAObjectAtStart
    except Exception:
        obj = None
    skip = _get_quicknav_skip_roles()
    doc_role = int(controlTypes.Role.DOCUMENT)
    depth = 0
    while obj is not None and depth < 8:
        try:
            role = getattr(obj, "role", None)
            role_int = int(role) if role is not None else None
        except Exception:
            return None
        if role_int is None or role_int in skip:
            if role_int == doc_role:
                return None
            try:
                obj = getattr(obj, "parent", None)
            except Exception:
                return None
            depth += 1
            continue
        try:
            return controlTypes.Role(role_int)
        except Exception:
            return None
    return None


# Roles that make up the "button" family for quick-nav. B is supposed to land on
# every kind of button (plain, toggle, menu, split, dropdown). A concrete
# role outside this family is NOT the button the user pressed B for, so fall
# back to the plain button sound instead of playing a container sound.
_QUICKNAV_BUTTON_ROLES = None


def _get_quicknav_button_roles() -> set:
    global _QUICKNAV_BUTTON_ROLES
    if _QUICKNAV_BUTTON_ROLES is None:
        roles = set()
        for name in ("BUTTON", "TOGGLEBUTTON", "MENUBUTTON", "SPLITBUTTON",
                     "DROPDOWNBUTTON", "DROPDOWNBUTTONGRID"):
            role = getattr(controlTypes.Role, name, None)
            if role is not None:
                roles.add(int(role))
        _QUICKNAV_BUTTON_ROLES = roles
    return _QUICKNAV_BUTTON_ROLES


def _default_quicknav_role(itemType: str) -> Any:
    """Fallback role for quick-nav types whose sound resolves via the real
    landed element: editable types default to EDITABLETEXT, button to BUTTON."""
    if itemType in ("formField", "edit", "editMultiline"):
        return controlTypes.Role.EDITABLETEXT
    if itemType == "button":
        return controlTypes.Role.BUTTON
    return None


class BrowseModeQuickNavInterceptor:
    def __init__(self, handler: Any) -> None:
        self.handler = handler
        self.orig_quick_nav_script: Optional[Callable] = None
        self._patched_script_ref: Optional[Callable] = None

    def patch(self) -> None:
        current = getattr(BrowseModeTreeInterceptor, "_quickNavScript", None)
        # A reload re-executes this module while the wrapper it installed is
        # still on NVDA's class, so the value that wrapper replaced is the one
        # to keep: capturing the wrapper itself would add a link to the chain
        # on every enable, and NVDA's own function would fall out of reach.
        stale = None
        if getattr(current, "_aat_load", None) is not utils.PATCH_LOAD:
            stale = getattr(current, "_aat_replaced", None)
        self.orig_quick_nav_script = stale if stale is not None else current

        def patched_quick_nav_script(
                instance: BrowseModeTreeInterceptor,
                gesture: Optional[InputGesture],
                *args: Any,
                **kwargs: Any
        ) -> None:
            if self.orig_quick_nav_script is None:
                return

            itemType = kwargs.get("itemType")
            if itemType is None and len(args) > 0:
                itemType = args[0]
            if itemType is None:
                itemType = ""


            try:
                selection = instance.selection
            except Exception:
                selection = None
                
            if not selection and hasattr(instance, "makeTextInfo"):
                try:
                    selection = instance.makeTextInfo(textInfos.POSITION_CARET)
                except Exception as e:
                    import logging
                    logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
            old_info = selection.copy() if selection else None

            # The original quick-nav script moves the caret via
            # document._set_selection, which fires post_browseModeMove *during*
            # this call (before last_quicknav_time is set below). Suppress the
            # browse-mode event for the duration so the quick-nav sound is not
            # played twice.
            try:
                self.handler._suppress_nav_event = True
                self.orig_quick_nav_script(
                    instance, gesture, *args, **kwargs
                )
            finally:
                self.handler._suppress_nav_event = False

            try:
                new_selection = instance.selection
            except Exception:
                new_selection = None
                
            if not new_selection and hasattr(instance, "makeTextInfo"):
                try:
                    new_selection = instance.makeTextInfo(textInfos.POSITION_CARET)
                except Exception as e:
                    import logging
                    logging.getLogger("audiothemes").error(f"AudioThemes Error: {e}", exc_info=True)
            if new_selection:
                if not old_info or old_info.compareEndPoints(new_selection, "startToStart") != 0:
                    # Borrowed from NavigationSounds: no sound when the move
                    # extends a selection (shift+arrows); sounds follow caret
                    # moves only.
                    suppress_select = (self.handler._cached_config or {}).get("suppress_sounds_while_selecting", True)
                    if suppress_select:
                        try:
                            if not new_selection.isCollapsed:
                                return
                        except Exception:
                            log.debug("AudioThemes: selection state probe failed in quicknav", exc_info=True)
                    self._check_and_play_nav(itemType, new_selection)

        self._patched_script_ref = patched_quick_nav_script
        try:
            patched_quick_nav_script._aat_replaced = self.orig_quick_nav_script  # type: ignore[attr-defined]
            patched_quick_nav_script._aat_load = utils.PATCH_LOAD  # type: ignore[attr-defined]
        except Exception:
            log.debug("AudioThemes: could not mark the quick-nav wrapper", exc_info=True)
        BrowseModeTreeInterceptor._quickNavScript = patched_quick_nav_script

    def terminate(self) -> None:
        """Put NVDA's own quick-nav script back, and only when ours is on top.

        Called after the BrowserNav layer has been taken down: that layer wraps
        this wrapper, so while it is installed the value on NVDA's class is not
        ours and there is nothing for this method to do.
        """
        if self.orig_quick_nav_script is None or self._patched_script_ref is None:
            return
        current_script = getattr(BrowseModeTreeInterceptor, "_quickNavScript", None)
        original = self.orig_quick_nav_script
        # Anything of ours left underneath by an earlier load is stepped over,
        # so the class ends at the function NVDA shipped.
        guard = 0
        while getattr(original, "_aat_load", None) is not utils.PATCH_LOAD and guard < 10:
            # Read through getattr: the wrapper is a plain function, and the
            # marker this add-on puts on it is not part of the Callable type.
            underneath = cast(Optional[Callable], getattr(original, "_aat_replaced", None))
            if underneath is None:
                break
            original = underneath
            guard += 1
        current_function = getattr(current_script, "__func__", current_script)
        if current_function is original:
            # Already restored: a repeat terminate is not a conflict.
            return
        if current_function is not self._patched_script_ref:
            log.warning(
                "AudioThemes: _quickNavScript was wrapped by another add-on after this "
                "one; leaving the chain in place"
            )
            return
        BrowseModeTreeInterceptor._quickNavScript = original

    def _check_and_play_nav(self, itemType: str, new_selection: Any = None) -> bool:
        played = False
        
        # 1. First check Audio Themes
        import time
        cfg = getattr(self.handler, '_cached_config', None) or {}
        if cfg.get("enable_audio_themes", True) and self.handler.active_theme:
            self.handler.last_quicknav_time = time.monotonic()
            theme = self.handler.active_theme
            role = None
            sound_key = None

            if itemType in ("formField", "edit", "editMultiline", "button"):
                # The element quick-nav actually landed on may be an editable
                # combo box, a search field, a checkbox, an editable combo box,
                # a toggle/menu/split button, etc. Prefer the REAL role of that
                # element so the matching themed sound plays. For "button" only
                # the button family is accepted; anything else falls back to the
                # plain button role.
                role = _actual_landed_role(new_selection)
                if itemType == "button" and role is not None and int(role) not in _get_quicknav_button_roles():
                    role = None
                if role is None:
                    role = _default_quicknav_role(itemType)
                sound_key = int(role)
            else:
                if itemType.startswith("heading"):
                    role = controlTypes.Role.HEADING
                    # The level of the heading actually landed on wins; the
                    # key's own level ("heading3") is the fallback.
                    level = _landed_heading_level(new_selection)
                    if level is None and itemType != "heading":
                        try:
                            level = int(itemType[len("heading"):])
                        except ValueError:
                            level = None
                    if level is not None:
                        sound_key = _HEADING_SOUND_KEYS.get(level)
                elif itemType in ("link", "visitedLink"):
                    role = controlTypes.Role.LINK
                elif itemType in ("table", "list"):
                    role = getattr(controlTypes.Role, itemType.upper())
                else:
                    try:
                        role = getattr(controlTypes.Role, itemType.upper())
                    except AttributeError:
                        role = None
                # Resolve the sound key: exact lowercase name first (covers the
                # pseudo quick-nav keys like unvisitedlink/nonheading/quote/annotation
                # and role names), then fall back to the resolved role int.
                if sound_key is None:
                    sound_key = role_name_to_int.get(itemType.lower())
                if sound_key is None and role is not None:
                    sound_key = role

            if sound_key is None:
                return played

            with theme._lock:
                sound_obj = theme.sounds.get(sound_key)

            if sound_obj is None and itemType.startswith("heading"):
                sound_key = role
                with theme._lock:
                    sound_obj = theme.sounds.get(sound_key)

            if sound_obj is None and itemType in ("formField", "edit", "editMultiline", "button"):
                # The landed element's own sound is missing from this theme:
                # use the default sound for this quick-nav family as a stable
                # fallback (plain edit for editable types, plain button for B).
                fallback_role = _default_quicknav_role(itemType)
                try:
                    fallback_key: Any = int(fallback_role)
                except Exception:
                    fallback_key = role_name_to_int.get(fallback_role.name.lower()) if getattr(fallback_role, "name", None) else None
                if fallback_key is not None and fallback_key != sound_key:
                    with theme._lock:
                        sound_obj = theme.sounds.get(fallback_key)
                    if sound_obj is not None:
                        sound_key = fallback_key

            if sound_obj is None:
                return played
            obj_info = {"role": role, "name": itemType, "is_quicknav": True}
            utils.threadPool.add_task(self.handler.play, obj_info, sound_key)
            played = True

        return played
