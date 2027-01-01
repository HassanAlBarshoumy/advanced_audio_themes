# -*- coding: UTF-8 -*-
"""Sound packs that are downloaded on demand instead of shipped in the package.

Three packs used to travel inside every add-on download: a second theme, a
second browser navigation sound set and the ringtones. Together they were
6,636,727 of the 17,948,386 byte package. They are still available, but the
user downloads the one they want, in the quality they want, and the files land
in the NVDA configuration folder so an add-on update never deletes them.

Two rules shape this module:

* the add-on must work with nothing downloaded. Every pack here is extra; the
  Default theme and the packs the shipped rules use stay inside the package.
* a download either installs completely or changes nothing. The archive is
  verified against its published SHA-256 and extracted into a staging folder
  before the previous copy is touched.

Nothing in this module imports wx: the dialog lives in optional_packs_gui so
this logic can be tested, and run from the installer, without a GUI.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from typing import Any, Callable

import addonHandler
import config
import globalVars
from logHandler import log

from .handler import (
    THEMES_DIR,
    TYPING_SOUNDS_DIR,
    validate_archive,
    safe_extract_archive,
)

# Imported once, at package import: this runs after an install, on a worker
# thread, and a thread must never be the first importer of a submodule.
try:
    from .browserNavEngine import quickJump
    from .unspoken import sounds as _sounds
except Exception:  # pragma: no cover
    quickJump = None  # type: ignore[assignment]
    _sounds = None  # type: ignore[assignment]


try:
    addonHandler.initTranslation()
except AttributeError:
    log.debug("AudioThemes: swallowed AttributeError in optional_packs")


CATALOG_FILE = os.path.join(os.path.dirname(__file__), "optional_packs.json")

# The packs are installed next to the add-on's own settings, never inside the
# add-on folder: an add-on update replaces that folder, and a downloaded pack
# must survive it. The layout mirrors the packaged "sounds" folder, so
# "browsernav/pan-chimes/button.ogg" means the same thing in both places.
PACKS_SOUNDS_DIR = os.path.join(globalVars.appArgs.configPath, "audio-themes-sounds")

# Where the published manifest lives. The user can point this at a mirror, the
# same way the Themes Store lets its own address be edited.
DEFAULT_MANIFEST_URL = (
    "https://raw.githubusercontent.com/HassanAlBarshoumy/AudioThemesStore/main/packs.json"
)

MANIFEST_MAX_BYTES = 1024 * 1024
PACK_MAX_BYTES = 64 * 1024 * 1024
DOWNLOAD_TIMEOUT = 30
MARKER_NAME = ".pack.json"

# Ordered from the best quality to the smallest download. "small" is the
# default the user chose: the bundled audio uses the same quality.
QUALITIES = ("lossless", "high", "small")
DEFAULT_QUALITY = "small"

PACK_TEXT = {
    "theme-has-future": (
        # Translators: name of an optional, downloadable audio theme
        lambda: _("HAS Future theme"),
        # Translators: description of an optional, downloadable audio theme
        lambda: _("A second audio theme, by Hamza Abou Sleema."),
    ),
    "pack-pan-chimes": (
        # Translators: name of an optional, downloadable set of navigation sounds
        lambda: _("Pan Chimes sounds"),
        # Translators: description of an optional, downloadable set of navigation sounds
        lambda: _("A second set of browser navigation sounds."),
    ),
    "pack-ringtones": (
        # Translators: name of an optional, downloadable ringtone pack
        lambda: _("Ringtones"),
        # Translators: description of an optional, downloadable ringtone pack
        lambda: _("Two ringtone sounds for the built-in sound picker."),
    ),
}


class PackError(Exception):
    """A pack could not be downloaded or installed.

    ``code`` is a stable identifier so the dialog can speak the right sentence
    without parsing an English message.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code if not detail else "%s: %s" % (code, detail))
        self.code = code
        self.detail = detail


def quality_label(quality: str) -> str:
    """The spoken name of a quality tier. Never shows a bitrate or a code."""
    if quality == "lossless":
        # Translators: quality choice, the audio is identical to the original
        return _("Lossless, the same as the original")
    if quality == "high":
        # Translators: quality choice, a large but smaller-than-original file
        return _("High quality")
    # Translators: quality choice, the smallest download
    return _("Space saving")


def format_size(num_bytes: Any) -> str:
    """Human size for speech: kilobytes under a megabyte, otherwise megabytes."""
    try:
        value = float(num_bytes)
    except (TypeError, ValueError):
        return _("unknown size")
    if value < 1024 * 1024:
        # Translators: a file size, in kilobytes, announced to the user
        return _("{size} kilobytes").format(size=int(round(value / 1024.0)))
    # Translators: a file size, in megabytes, announced to the user
    return _("{size} megabytes").format(size=round(value / (1024.0 * 1024.0), 1))


# --- catalog -----------------------------------------------------------------


_catalog_cache: list[dict[str, Any]] | None = None


def catalog() -> list[dict[str, Any]]:
    """Every pack that can be downloaded, in the order the catalog lists them."""
    global _catalog_cache
    if _catalog_cache is None:
        try:
            with open(CATALOG_FILE, encoding="utf-8") as handle:
                data = json.load(handle)
            packs = data.get("packs") or []
        except Exception:
            log.error("AudioThemes: could not read the optional pack catalog", exc_info=True)
            packs = []
        _catalog_cache = [pack for pack in packs if pack.get("id")]
    return _catalog_cache


def reload_catalog() -> None:
    global _catalog_cache
    _catalog_cache = None


def pack_entry(pack_id: str) -> dict[str, Any] | None:
    for pack in catalog():
        if pack.get("id") == pack_id:
            return pack
    return None


def pack_name(pack_id: str) -> str:
    texts = PACK_TEXT.get(pack_id)
    if texts is not None:
        return texts[0]()
    return pack_id


def pack_summary(pack_id: str) -> str:
    texts = PACK_TEXT.get(pack_id)
    if texts is not None:
        return texts[1]()
    return ""


def catalog_bytes(pack: dict[str, Any], quality: str) -> int | None:
    """The size on disk of one pack at one quality, as published in the catalog."""
    tiers = pack.get("tiers") or {}
    value = tiers.get(quality)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


# --- settings ----------------------------------------------------------------


def _setting(key: str, fallback: Any) -> Any:
    try:
        return config.conf["audiothemes"][key]
    except Exception:
        return fallback


def global_quality() -> str:
    value = _setting("optional_quality", DEFAULT_QUALITY)
    return value if value in QUALITIES else DEFAULT_QUALITY


def set_global_quality(quality: str) -> None:
    if quality not in QUALITIES:
        raise ValueError(quality)
    config.conf["audiothemes"]["optional_quality"] = quality


def _overrides() -> dict[str, str]:
    raw = _setting("optional_pack_quality", "{}")
    try:
        data = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key): str(value) for key, value in data.items() if value in QUALITIES}


def quality_for(pack_id: str) -> str:
    return _overrides().get(pack_id) or global_quality()


def set_quality_for(pack_id: str, quality: str) -> None:
    if quality not in QUALITIES:
        raise ValueError(quality)
    overrides = _overrides()
    overrides[pack_id] = quality
    config.conf["audiothemes"]["optional_pack_quality"] = json.dumps(overrides)


def clear_quality_for(pack_id: str) -> None:
    overrides = _overrides()
    if overrides.pop(pack_id, None) is not None:
        config.conf["audiothemes"]["optional_pack_quality"] = json.dumps(overrides)


def manifest_url() -> str:
    value = _setting("optional_packs_url", DEFAULT_MANIFEST_URL)
    return value if isinstance(value, str) and value.strip() else DEFAULT_MANIFEST_URL


def set_manifest_url(url: str) -> None:
    config.conf["audiothemes"]["optional_packs_url"] = str(url or "").strip()


# --- where a pack lives ------------------------------------------------------


def _root_for(pack: dict[str, Any]) -> str:
    kind = pack.get("kind")
    if kind == "theme":
        return THEMES_DIR
    if kind == "browsernav":
        return PACKS_SOUNDS_DIR
    if kind == "typing":
        return TYPING_SOUNDS_DIR
    raise PackError("unknown", "unknown pack kind: %r" % (kind,))


def _folder_for(pack: dict[str, Any]) -> str:
    folder = str(pack.get("folder") or pack.get("id"))
    # A folder name must stay a single, safe path component.
    if not folder or folder in (".", "..") or "/" in folder or "\\" in folder:
        raise PackError("unknown", "unsafe pack folder: %r" % (folder,))
    return folder


def install_path(pack_id: str) -> str | None:
    """Absolute path of the installed pack folder, whether or not it exists."""
    pack = pack_entry(pack_id)
    if pack is None:
        return None
    root = _root_for(pack)
    folder = _folder_for(pack)
    if pack.get("kind") == "browsernav":
        return os.path.join(root, "browsernav", folder)
    return os.path.join(root, folder)


def folder_bytes(path: str) -> int:
    total = 0
    for base, _sub, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                log.debug("AudioThemes: could not size %s" % name, exc_info=True)
    return total


def installed(pack_id: str) -> dict[str, Any] | None:
    """``{"quality", "path", "bytes"}`` for an installed pack, or None."""
    path = install_path(pack_id)
    if not path or not os.path.isdir(path):
        return None
    quality = None
    marker = os.path.join(path, MARKER_NAME)
    try:
        with open(marker, encoding="utf-8") as handle:
            quality = (json.load(handle) or {}).get("quality")
    except Exception:
        quality = None
    return {"quality": quality, "path": path, "bytes": folder_bytes(path)}


def installed_count() -> int:
    return sum(1 for pack in catalog() if installed(pack["id"]))


def total_disk_bytes(quality: str) -> int:
    """Size on disk of every catalog pack at one quality, from the catalog."""
    total = 0
    for pack in catalog():
        size = catalog_bytes(pack, quality)
        if size:
            total += size
    return total


# --- the published manifest --------------------------------------------------


def fetch_manifest(url: str | None = None, timeout: int = DOWNLOAD_TIMEOUT) -> dict[str, Any]:
    """Read the published pack manifest (which URL, size and hash each tier has).

    Raises PackError with a code the dialog can speak: ``not_published`` when
    the manifest is not there yet, ``unreachable`` when the network failed.
    """
    target = url or manifest_url()
    if not str(target).lower().startswith("https://"):
        raise PackError("invalid_url", str(target))
    try:
        with _open(target, timeout) as response:
            raw = _read_capped(response, MANIFEST_MAX_BYTES)
    except urllib.error.HTTPError as error:
        if error.code in (403, 404):
            raise PackError("not_published", "%s: %s" % (target, error.code)) from error
        raise PackError("unreachable", "%s: %s" % (target, error.code)) from error
    except Exception as error:
        raise PackError("unreachable", "%s: %s" % (target, error)) from error
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as error:
        raise PackError("not_published", "manifest is not valid JSON: %s" % (error,)) from error
    packs = data.get("packs")
    if not isinstance(packs, dict):
        raise PackError("not_published", "manifest has no packs table")
    return packs


def plan(
    pack_id: str,
    quality: str,
    manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What a download of this pack at this quality would fetch."""
    if quality not in QUALITIES:
        raise PackError("unknown", "unknown quality: %r" % (quality,))
    packs = manifest if manifest is not None else fetch_manifest()
    entry = (packs or {}).get(pack_id) or {}
    tier = entry.get(quality) or {}
    url = tier.get("url") or ""
    if not url:
        raise PackError("not_published", "%s/%s" % (pack_id, quality))
    if not str(url).lower().startswith("https://"):
        raise PackError("invalid_url", str(url))
    try:
        size = int(tier.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    if size and size > PACK_MAX_BYTES:
        raise PackError("too_large", str(size))
    return {
        "url": url,
        "size": size,
        "sha256": str(tier.get("sha256") or "").strip().lower(),
    }


# --- downloading -------------------------------------------------------------


def _open(url: str, timeout: int) -> Any:
    request = urllib.request.Request(
        url, headers={"User-Agent": "AdvancedAudioThemes pack downloader"}
    )
    return urllib.request.urlopen(request, timeout=timeout)


def _read_capped(response: Any, max_bytes: int, chunk_size: int = 8192) -> bytes:
    data = bytearray()
    while True:
        chunk = response.read(chunk_size)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > max_bytes:
            raise PackError("too_large", "manifest is larger than %d bytes" % max_bytes)
    return bytes(data)


def _stream_to_file(
    response: Any,
    handle: Any,
    max_bytes: int,
    should_stop: Callable[[], bool] | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> tuple[int, bool]:
    """Stream a response to disk, capped, cancellable between chunks.

    Kept here rather than reused from the Themes Store on purpose: that module
    is a wx dialog module, and importing it would drag wx into a path that the
    installer and the tests also run.
    """
    total = 0
    expected = 0
    try:
        expected = int(response.headers.get("Content-Length") or 0)
    except Exception:
        expected = 0
    while True:
        if should_stop is not None and should_stop():
            return total, True
        chunk = response.read(8192)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PackError("too_large", "download is larger than %d bytes" % max_bytes)
        handle.write(chunk)
        if on_progress is not None:
            on_progress(total, expected)
    return total, False


def _sha256_of_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(
    pack_id: str,
    quality: str,
    should_stop: Callable[[], bool] | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    on_stage: Callable[[str], None] | None = None,
    manifest: dict[str, Any] | None = None,
    allow_replace: bool = False,
) -> dict[str, Any]:
    """Download and install one pack, returning the installed state.

    The previous copy is only removed after the new archive is downloaded,
    verified and extracted, so a failure at any point leaves the user with the
    pack they already had.
    """
    pack = pack_entry(pack_id)
    if pack is None:
        raise PackError("unknown", "no such pack: %r" % (pack_id,))
    target = plan(pack_id, quality, manifest)
    if on_stage is not None:
        on_stage("download")
    temp_dir = tempfile.mkdtemp(prefix="aat-pack-")
    archive_path = os.path.join(temp_dir, "%s.zip" % pack_id)
    try:
        try:
            with _open(target["url"], DOWNLOAD_TIMEOUT) as response, open(archive_path, "wb") as handle:
                _total, stopped = _stream_to_file(
                    response,
                    handle,
                    PACK_MAX_BYTES,
                    should_stop=should_stop,
                    on_progress=on_progress,
                )
        except PackError:
            raise
        except urllib.error.HTTPError as error:
            if error.code in (403, 404):
                raise PackError("not_published", "%s: %s" % (target["url"], error.code)) from error
            raise PackError("unreachable", str(error)) from error
        except Exception as error:
            raise PackError("unreachable", str(error)) from error
        if stopped:
            raise PackError("cancelled")
        if target["sha256"]:
            actual = _sha256_of_file(archive_path)
            if actual != target["sha256"]:
                raise PackError("checksum", "expected %s, got %s" % (target["sha256"], actual))
        if on_stage is not None:
            on_stage("install")
        install_from_zip(
            archive_path,
            pack_id,
            quality,
            target["sha256"],
            allow_replace=allow_replace,
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    state = installed(pack_id)
    refresh_sound_caches()
    return state or {"quality": quality, "path": install_path(pack_id), "bytes": 0}


def install_from_zip(
    archive_path: str,
    pack_id: str,
    quality: str,
    sha256: str = "",
    allow_replace: bool = False,
) -> str:
    """Extract a verified pack archive into place, replacing any previous copy.

    ``allow_replace`` must be True to overwrite a folder that is already there.
    A theme pack lands on a theme folder, so without this a download deleted a
    theme the user had made or edited there, with no question and no way back.
    """
    pack = pack_entry(pack_id)
    if pack is None:
        raise PackError("unknown", "no such pack: %r" % (pack_id,))
    root = _root_for(pack)
    folder = _folder_for(pack)
    os.makedirs(root, exist_ok=True)
    staging = os.path.join(root, ".staging-%s" % uuid.uuid4().hex)
    os.makedirs(staging, exist_ok=True)
    try:
        try:
            with zipfile.ZipFile(archive_path) as archive:
                validate_archive(archive)
                safe_extract_archive(archive, staging)
        except PackError:
            raise
        except Exception as error:
            raise PackError("extract", str(error)) from error
        staged = os.path.join(staging, folder)
        if pack.get("kind") == "browsernav":
            staged = os.path.join(staging, "browsernav", folder)
        if not os.path.isdir(staged):
            raise PackError("extract", "the archive does not contain %s" % folder)
        final = install_path(pack_id)
        assert final is not None
        try:
            with open(os.path.join(staged, MARKER_NAME), "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "id": pack_id,
                        "quality": quality,
                        "sha256": sha256,
                        "installed_at": int(time.time()),
                    },
                    handle,
                )
        except OSError:
            log.debug("AudioThemes: could not write the pack marker in %s", staged)
        parent = os.path.dirname(final)
        os.makedirs(parent, exist_ok=True)
        if os.path.isdir(final):
            if not allow_replace:
                raise PackError("exists", final)
            shutil.rmtree(final, ignore_errors=True)
        shutil.move(staged, final)
        return final
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def remove(pack_id: str) -> None:
    """Delete an installed pack, refusing to delete the theme in use."""
    state = installed(pack_id)
    if state is None:
        return
    pack = pack_entry(pack_id) or {}
    if pack.get("kind") == "theme":
        try:
            active = config.conf["audiothemes"].get("active_theme") or ""
        except Exception:
            active = ""
        if active and os.path.basename(state["path"]) == active:
            raise PackError("busy", "the active theme cannot be removed")
    shutil.rmtree(state["path"], ignore_errors=True)
    refresh_sound_caches()


def refresh_sound_caches() -> None:
    """Drop every decoded-sound cache so a new pack is heard immediately."""
    try:
        _sounds.clear()
    except Exception:
        log.debug("AudioThemes: no decoded sound cache to clear")
    try:
        quickJump._biw_wave_cache.clear()
    except Exception:
        log.debug("AudioThemes: no browser navigation cache to clear")
    # The theme cache keys its entries by folder and file signature, so a
    # replaced file reloads on its own; only the path-keyed PCM caches above
    # would otherwise keep serving the previous quality.
