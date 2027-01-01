# -*- coding: UTF-8 -*-
"""Where typing sound packs live, and which folder plays them.

Typing sound packs used to be installed inside the add-on folder.  NVDA
replaces that folder on every update, so every imported pack was lost after
updating.  Packs now live in the user configuration folder, and the install
tasks copy the old ones over.

This module deliberately imports nothing from NVDA: ``installTasks.py`` (which
runs before the add-on is loaded) and ``handler.py`` (which needs NVDA) share
these rules, and the tests can exercise them directly.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Sequence

DEFAULT_PACK = "1blueSwitch"
# Stored in the "typing_sound_pack" setting (per-app profiles only) when the
# user wants the active theme's own typingSounds folder for that app.
THEME_SENTINEL = "__theme__"

# The three modes of the "typing_sound_source" setting.  They are stored as
# these stable strings, never as the translated label shown in the dialog.
SOURCE_PACK = "pack"    # the selected pack plays (default, old behaviour)
SOURCE_THEME = "theme"  # the active theme's typingSounds folder plays
SOURCE_MIX = "mix"      # the theme's own sounds first, the pack fills the rest
TYPING_SOUND_SOURCES = (SOURCE_PACK, SOURCE_THEME, SOURCE_MIX)

# Reasons resolve_typing_dirs() can return alongside the folders.
PACK = "pack"
THEME = "theme"
MIX = "mix"
THEME_MISSING = "theme-missing"
FALLBACK_THEME = "fallback-theme"
FALLBACK_DEFAULT = "fallback-default"
NONE = "none"


def list_packs(roots: Sequence[str]) -> list[str]:
    """Every installed pack name, in root priority order, without duplicates."""
    names = []
    for root in roots:
        try:
            entries = sorted(os.listdir(root))
        except OSError:
            continue
        for entry in entries:
            if entry in names:
                continue
            if entry.startswith("."):
                # Our own staging and replaced-copy folders, never a pack.
                continue
            if os.path.isdir(os.path.join(root, entry)):
                names.append(entry)
    return names


def pack_path(name: str, roots: Sequence[str]) -> str | None:
    """Folder of the named pack, or None when it is not installed anywhere."""
    if not name:
        return None
    for root in roots:
        candidate = os.path.join(root, name)
        if os.path.isdir(candidate):
            return candidate
    return None


def resolve_typing_dirs(
    selected: str,
    roots: Sequence[str],
    theme_dir: str | None = None,
    source: str = SOURCE_PACK,
    default_pack: str = DEFAULT_PACK,
) -> tuple[list[str], str]:
    """Folders to play typing sounds from, in priority order, plus the reason.

    Three modes, chosen by the user in the settings (``typing_sound_source``):

    - ``pack``: the selected pack always wins, even when the theme ships its
      own typingSounds folder.  This is the default.
    - ``theme``: the theme's own sounds win.
    - ``mix``: the theme's sounds first, then the selected pack for anything
      the theme has no sound for.

    A pack that is no longer installed falls back to the theme folder, then to
    the bundled default pack, so typing sounds never go silent without a
    reason the caller can report.  A per-app profile that stores the
    THEME_SENTINEL forces the theme mode for that app.

    Returns ``(directories, reason)`` where directories is a list of folders in
    the order they must be tried.
    """
    if theme_dir and not os.path.isdir(theme_dir):
        theme_dir = None
    if selected == THEME_SENTINEL:
        selected = ""
        source = SOURCE_THEME
    pack = pack_path(selected, roots) if selected else None

    if source == SOURCE_THEME:
        if theme_dir:
            return [theme_dir], THEME
        fallback = pack or pack_path(default_pack, roots)
        return ([fallback] if fallback else []), THEME_MISSING

    if source == SOURCE_MIX:
        chosen = pack or pack_path(default_pack, roots)
        directories = []
        if theme_dir:
            directories.append(theme_dir)
        if chosen and chosen not in directories:
            directories.append(chosen)
        if not directories:
            return [], NONE
        if theme_dir and chosen:
            return directories, MIX
        return directories, (THEME if theme_dir else PACK)

    if pack:
        return [pack], PACK
    if theme_dir:
        return [theme_dir], FALLBACK_THEME
    fallback = pack_path(default_pack, roots)
    return ([fallback] if fallback else []), (FALLBACK_DEFAULT if fallback else NONE)


def migrate_packs(
    source_dirs: Sequence[str],
    target_dir: str,
    bundled_dir: str | None = None,
) -> list[str]:
    """Copy packs from old add-on folders into the permanent user folder.

    Returns the names copied.  A pack that already exists in the target is
    never overwritten, and a pack that ships with the add-on is never copied:
    it is always present in the new install, so copying it would only shadow
    the shipped version.
    """
    bundled = set()
    if bundled_dir and os.path.isdir(bundled_dir):
        try:
            bundled = {
                name
                for name in os.listdir(bundled_dir)
                if os.path.isdir(os.path.join(bundled_dir, name))
            }
        except OSError:
            bundled = set()
    copied = []
    for source in source_dirs:
        if not source or not os.path.isdir(source):
            continue
        if os.path.abspath(source) == os.path.abspath(target_dir):
            continue
        try:
            entries = sorted(os.listdir(source))
        except OSError:
            continue
        for entry in entries:
            if entry in bundled:
                continue
            source_path = os.path.join(source, entry)
            if not os.path.isdir(source_path):
                continue
            target_path = os.path.join(target_dir, entry)
            if os.path.exists(target_path):
                continue
            try:
                os.makedirs(target_dir, exist_ok=True)
                shutil.copytree(source_path, target_path)
            except (OSError, shutil.Error):
                continue
            copied.append(entry)
    return copied
