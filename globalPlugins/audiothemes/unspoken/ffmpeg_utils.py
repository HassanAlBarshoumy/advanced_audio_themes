from __future__ import annotations

import array
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from typing import Any

from logHandler import log

# This module installs the add-on's own catalogue: ``initTranslation`` puts the
# translation function in ``builtins``, where every add-on that calls it later
# replaces that one name for the whole process.  A module that only reads ``_``
# gets whichever add-on installed it last, and its strings come out in English.
import addonHandler

try:
	addonHandler.initTranslation()
except AttributeError:
	log.debug("AudioThemes: swallowed AttributeError in ffmpeg_utils.py")

# Bound at import time, never imported inside decode_with_ffmpeg(): that
# function runs on the theme prefetch thread and on the play thread, and a
# relative import there is a first import of the package on that thread.  Two
# prefetch threads doing it at once deadlock on the package's module lock and
# NVDA stops (Round 96 in AGENTS-HISTORY.md; the FFmpeg fallback made it
# common, because every Ogg file took that path when the native decoder was
# unavailable).
try:
	from . import wav_decode as _wav_decode
except Exception:  # pragma: no cover - only a half-imported package
	_wav_decode = None  # type: ignore[assignment]


FFMPEG_DOWNLOAD_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
# The build site publishes the SHA-256 of every package next to it, as a bare
# 64-character digest.
FFMPEG_CHECKSUM_URL = FFMPEG_DOWNLOAD_URL + ".sha256"
# The essentials archive is about 110 MB today; these caps only exist so a
# broken or hostile server cannot fill the disk. They must stay above the real
# sizes: the archive expands to ~314 MB and ffmpeg.exe alone is ~100 MB.
FFMPEG_MAX_DOWNLOAD_BYTES = 160 * 1024 * 1024
FFMPEG_ARCHIVE_MAX_TOTAL_BYTES = 400 * 1024 * 1024
FFMPEG_ARCHIVE_MAX_FILE_BYTES = 160 * 1024 * 1024
_FFMPEG_SHA256_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")


def _is_https_url(url: object) -> bool:
    """Only an HTTPS address may be downloaded from."""
    return isinstance(url, str) and url.strip().lower().startswith("https://")


def _sha256_of_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _published_checksum(url: str, timeout: int = 20) -> str | None:
    """Return the lower-case SHA-256 published at ``url``, or None."""
    import urllib.request
    req = urllib.request.Request(
        url, method="GET", headers={"User-Agent": "advanced_audio_themes"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(4096)
    match = _FFMPEG_SHA256_RE.search(raw.decode("utf-8", "replace"))
    return match.group(1).lower() if match else None

def _get_tools_dir() -> str:
    """Return the directory where ffmpeg.exe should be stored."""
    try:
        import globalVars
        base = globalVars.appArgs.configPath
    except Exception:
        base = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "nvda")
    return os.path.join(base, "advanced_audio_themes", "ffmpeg")

def get_ffmpeg_path() -> str | None:
    """Return the path to ffmpeg.exe if available, else None.
    Checks: 1) config path, 2) tools dir, 3) system PATH.
    """
    from config import conf
    cfg_path = conf.get("audiothemes", {}).get("ffmpeg_path", "")
    if cfg_path and os.path.isfile(cfg_path):
        return cfg_path
    tool_exe = os.path.join(_get_tools_dir(), "ffmpeg.exe")
    if os.path.isfile(tool_exe):
        return tool_exe
    candidate = shutil.which("ffmpeg")
    if candidate:
        return candidate
    return None

_DURATION_RE = re.compile(rb"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
# Encoder padding and decoder flush can leave a file a few tens of milliseconds
# off the length its container declares.  A difference larger than this is not
# padding: the file is what it is, and guessing would risk cutting real audio.
_DURATION_SLACK = 0.1


def _declared_seconds(stderr: bytes) -> float | None:
    """Read the container duration out of FFmpeg's own input description."""
    match = _DURATION_RE.search(stderr or b"")
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    try:
        return int(hours) * 3600.0 + int(minutes) * 60.0 + float(seconds)
    except ValueError:
        return None


def _fit_declared_duration(
    samples: array.array[float], channels: int, rate: int, seconds: float | None
) -> array.array[float]:
    """Trim encoder padding or pad a short decode to the length the file declares.

    AAC in MP4 keeps its encoder padding in the decoded stream (a 0.5 s file
    came back 478 samples long), and FFmpeg's WMA decoder drops the last frame
    (the same file came back 1570 samples short).  Neither is something the
    add-on can invent or recreate, but the container says how long the sound is,
    so the decoded buffer is matched to it: trailing samples are only removed
    when they are silent, so a wrong duration can never cut audio.
    """
    if not seconds or seconds <= 0 or channels < 1 or rate <= 0 or not samples:
        return samples
    frames = len(samples) // channels
    declared = int(round(seconds * rate))
    slack = max(1, int(rate * _DURATION_SLACK))
    if declared <= 0 or abs(frames - declared) > slack or frames == declared:
        return samples
    if frames > declared:
        tail = samples[declared * channels:]
        for sample in tail:
            if sample > 1e-4 or sample < -1e-4:
                return samples
        return samples[: declared * channels]
    missing = (declared - frames) * channels
    return samples + array.array("f", [0.0]) * missing


def decode_with_ffmpeg(path: str) -> tuple[array.array[float], int, int] | None:
    """Decode any audio file to float32 PCM using FFmpeg only.

    FFmpeg writes a WAV stream to a pipe, so nothing reaches the disk: the old
    code decoded into a temp file under %TEMP% and read it back.  The source
    keeps its own sample rate and full float precision, where the old command
    forced 44100 Hz and 16 bits on every file.

    ``communicate()`` runs on a helper thread so both pipes are drained while
    the polling loop below yields to wx; a pipe nobody drains would block
    FFmpeg once its buffer filled.  Returns (float_array, sample_rate,
    channels) or None on failure.
    """
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        return None
    timeout = 5
    proc = None
    try:
        # "info" is what makes FFmpeg print the input's Duration, which is the
        # only statement of the sound's real length available without ffprobe.
        cmd = [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "info",
               "-i", path,
               "-f", "wav", "-acodec", "pcm_f32le", "-"]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
        )
        result: dict[str, Any] = {}

        def _drain() -> None:
            try:
                result["out"], result["err"] = proc.communicate()
            except Exception as exc:
                result["error"] = str(exc)

        reader = threading.Thread(
            target=_drain, name="AudioThemes ffmpeg decode", daemon=True
        )
        reader.start()
        start = time.time()
        while time.time() - start < timeout:
            if proc.poll() is not None:
                break
            time.sleep(0.02)
            try:
                import wx
                wx.YieldIfNeeded()
            except Exception:
                log.debug("AudioThemes: swallowed Exception in unspoken.ffmpeg_utils.decode_with_ffmpeg")
        else:
            proc.kill()
            proc.wait()
            reader.join(1.0)
            log.error(f"FFmpeg decode timed out (>={timeout}s) for {path}")
            return None
        reader.join(timeout)
        stderr = result.get("err") or b""
        if proc.returncode != 0:
            # The tail, not the head: at info level the banner comes first and
            # the actual error is last.
            err_text = stderr.decode("utf-8", errors="replace")[-300:] if stderr else "unknown error"
            log.error(f"FFmpeg decode failed for {path}: {err_text}")
            return None
        raw = result.get("out") or b""
        if not raw:
            return None
        if _wav_decode is None:
            log.error("AudioThemes: the WAV decoder is not available for the FFmpeg output")
            return None
        decoded = _wav_decode.decode_wav_bytes_to_float(raw)
        if decoded is None:
            return None
        samples, rate, channels = decoded
        return (
            _fit_declared_duration(samples, channels, rate, _declared_seconds(stderr)),
            rate,
            channels,
        )
    except Exception as e:
        log.error(f"FFmpeg decode error for {path}: {e}")
        return None
    finally:
        if proc is not None:
            for stream in (proc.stdout, proc.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except Exception:
                    log.debug("AudioThemes: swallowed Exception in unspoken.ffmpeg_utils.decode_with_ffmpeg")


def download_ffmpeg(
    progress_callback: Callable[[int, str], None] | None = None,
) -> str | None:
    """Download, verify and extract ffmpeg.exe.

    The archive is only accepted when its SHA-256 matches the digest published
    next to it; there is no unverified path. The download is capped, the archive
    is validated against dedicated (large) limits, and only ffmpeg.exe is
    written out. Returns the path to ffmpeg.exe or None on failure.
    """
    import urllib.request
    import zipfile
    target_dir = _get_tools_dir()
    zip_path = os.path.join(tempfile.gettempdir(), "ffmpeg-essentials.zip")

    def _fail(message: str) -> None:
        log.error("AudioThemes: FFmpeg download aborted: %s", message)
        if progress_callback:
            progress_callback(-1, message)
        return None

    try:
        if not _is_https_url(FFMPEG_DOWNLOAD_URL):
            _fail(_("The FFmpeg download address is not HTTPS."))
            return None
        if progress_callback:
            progress_callback(0, "Downloading FFmpeg...")

        # Fetch the published digest first, so an unverifiable package is
        # refused before a single byte of it is written to disk.
        try:
            expected = _published_checksum(FFMPEG_CHECKSUM_URL)
        except Exception as e:
            log.debug("AudioThemes: could not read the FFmpeg checksum: %s", e)
            expected = None
        if not expected:
            _fail(_("The published FFmpeg checksum could not be read, so the download was refused."))
            return None

        req = urllib.request.Request(FFMPEG_DOWNLOAD_URL, method="GET")
        with urllib.request.urlopen(req, timeout=120) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            chunk_size = 8192
            with open(zip_path, "wb") as f:
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > FFMPEG_MAX_DOWNLOAD_BYTES:
                        _fail(_("The FFmpeg archive is larger than the allowed size."))
                        return None
                    f.write(chunk)
                    if total and progress_callback:
                        pct = int(downloaded / total * 100)
                        progress_callback(pct, f"Downloading FFmpeg... {pct}%")

        if _sha256_of_file(zip_path) != expected:
            _fail(_("The downloaded FFmpeg archive failed its integrity check."))
            return None

        if progress_callback:
            progress_callback(50, "Extracting...")
        os.makedirs(target_dir, exist_ok=True)
        exe_path = os.path.join(target_dir, "ffmpeg.exe")
        with zipfile.ZipFile(zip_path, "r") as zf:
            # Same traversal / zip-bomb gate the theme and config importers use,
            # with limits sized for this particular archive.
            from ..handler import validate_archive, is_safe_archive_name
            validate_archive(
                zf,
                max_total_bytes=FFMPEG_ARCHIVE_MAX_TOTAL_BYTES,
                max_file_bytes=FFMPEG_ARCHIVE_MAX_FILE_BYTES,
            )
            member = None
            for name in zf.namelist():
                if name.replace("\\", "/").lower().endswith("/ffmpeg.exe"):
                    member = name
                    break
            if member is None or not is_safe_archive_name(member):
                _fail("ffmpeg.exe not found in the downloaded archive")
                return None
            info = zf.getinfo(member)
            written = 0
            with zf.open(info) as src, open(exe_path, "wb") as dst:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > FFMPEG_ARCHIVE_MAX_FILE_BYTES:
                        _fail("ffmpeg.exe is larger than the allowed size")
                        return None
                    dst.write(chunk)

        with open(exe_path, "rb") as exe_file:
            if exe_file.read(2) != b"MZ":
                _fail(_("The extracted ffmpeg.exe is not a valid Windows program."))
                return None
        os.chmod(exe_path, 0o755)

        from config import conf
        conf["audiothemes"]["ffmpeg_path"] = exe_path
        if progress_callback:
            progress_callback(100, "FFmpeg downloaded successfully.")
        return exe_path
    except Exception as e:
        log.error(f"Failed to download FFmpeg: {e}")
        if progress_callback:
            progress_callback(-1, f"Failed: {e}")
        return None
    finally:
        try:
            os.remove(zip_path)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in unspoken.ffmpeg_utils.download_ffmpeg")
