from __future__ import annotations

import array
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable

from logHandler import log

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

def decode_with_ffmpeg(path: str) -> tuple[array.array[float], int, int] | None:
    """Decode any audio file to float32 PCM using FFmpeg only.
    Runs FFmpeg via Popen with a polling loop that yields to wx events,
    preventing main-thread freeze. Timeout is 5 seconds.
    Returns (float_array, sample_rate, channels) or None on failure.
    """
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg:
        return None
    out_path = None
    try:
        # Decode to a temp file instead of a pipe: the polling loop below never
        # drains stdout, so a pipe would fill up and deadlock ffmpeg for any
        # real audio file (the pipe buffer fills in a few KB).
        fd, out_path = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        cmd = [ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
               "-i", path,
               "-f", "wav", "-acodec", "pcm_s16le",
               "-ar", "44100", out_path]
        with open(out_path, "wb") as out_f:
            proc = subprocess.Popen(
                cmd,
                stdout=out_f,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
            )
            start = time.time()
            timeout = 5
            while time.time() - start < timeout:
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
                try:
                    import wx
                    wx.YieldIfNeeded()
                except Exception:
                    log.debug("AudioThemes: swallowed Exception in unspoken.ffmpeg_utils.decode_with_ffmpeg")
            else:
                proc.kill()
                proc.wait()
                log.error(f"FFmpeg decode timed out (>={timeout}s) for {path}")
                return None
            stderr = proc.communicate()[1]
            if proc.returncode != 0:
                err_text = stderr.decode('utf-8', errors='replace')[:200] if stderr else "unknown error"
                log.error(f"FFmpeg decode failed for {path}: {err_text}")
                return None
        if not os.path.getsize(out_path):
            return None
        import wave
        with wave.open(out_path, "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            sample_rate = wf.getframerate()
            channels = wf.getnchannels()
            arr = array.array('h')
            arr.frombytes(frames)
            float_samples = array.array('f', [s / 32768.0 for s in arr])
            return (float_samples, sample_rate, channels)
    except Exception as e:
        log.error(f"FFmpeg decode error for {path}: {e}")
        return None
    finally:
        try:
            if out_path and os.path.exists(out_path):
                os.remove(out_path)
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
