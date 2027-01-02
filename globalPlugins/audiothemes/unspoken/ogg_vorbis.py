from __future__ import annotations

import array
import ctypes
import ctypes.util
import os
from typing import cast

from logHandler import log

_X64_DIR = os.path.join(os.path.dirname(__file__), "lib", "x64")

# Load DLLs with full path to resolve dependencies.
# Guard each load: a missing/corrupt DLL must not crash the whole addon.
_ogg_lib: ctypes.CDLL | None
_vorbis_lib: ctypes.CDLL | None
_vorbisfile_lib: ctypes.CDLL | None
try:
    _ogg_lib = ctypes.CDLL(os.path.join(_X64_DIR, "libogg-0.dll"))
except Exception as e:
    log.error(f"Failed to load libogg-0.dll: {e}")
    _ogg_lib = None
try:
    _vorbis_lib = ctypes.CDLL(os.path.join(_X64_DIR, "libvorbis-0.dll"))
except Exception as e:
    log.error(f"Failed to load libvorbis-0.dll: {e}")
    _vorbis_lib = None
try:
    _vorbisfile_lib = ctypes.CDLL(os.path.join(_X64_DIR, "libvorbisfile-3.dll"))
except Exception as e:
    log.error(f"Failed to load libvorbisfile-3.dll: {e}")
    _vorbisfile_lib = None

# --- vorbis_info struct ---
class VorbisInfo(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_long),
        ("channels", ctypes.c_long),
        ("rate", ctypes.c_long),
        ("bitrate_upper", ctypes.c_long),
        ("bitrate_nominal", ctypes.c_long),
        ("bitrate_lower", ctypes.c_long),
        ("bitrate_window", ctypes.c_long),
    ]

# OggVorbis_File struct size varies by platform (~1952 on x64, ~1088 on x86).
# Use a generous fixed size that safely covers both.
OGG_VORBIS_FILE_SIZE = 4096

# --- ov_fopen ---
if _vorbisfile_lib is not None:
    _vorbisfile_lib.ov_fopen.argtypes = [ctypes.c_char_p, ctypes.c_void_p]
    _vorbisfile_lib.ov_fopen.restype = ctypes.c_int

def ov_fopen(path: str, vf_buffer: ctypes.Array[ctypes.c_char]) -> int:
    # Callers check the library loaded before they get here; cast keeps that
    # contract visible to the type checker without a runtime assertion.
    return cast(ctypes.CDLL, _vorbisfile_lib).ov_fopen(path.encode("utf-8"), vf_buffer)

# --- ov_info ---
if _vorbisfile_lib is not None:
    _vorbisfile_lib.ov_info.argtypes = [ctypes.c_void_p, ctypes.c_int]
    _vorbisfile_lib.ov_info.restype = ctypes.POINTER(VorbisInfo)

def ov_info(vf_buffer: ctypes.Array[ctypes.c_char]) -> VorbisInfo | None:
    ptr = cast(ctypes.CDLL, _vorbisfile_lib).ov_info(vf_buffer, 0)
    if ptr:
        return ptr.contents
    return None

# --- ov_read ---
if _vorbisfile_lib is not None:
    _vorbisfile_lib.ov_read.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_int),
    ]
    _vorbisfile_lib.ov_read.restype = ctypes.c_long

def ov_read(vf_buffer: ctypes.Array[ctypes.c_char]) -> bytes:
    buf_size = 4096
    buf = ctypes.create_string_buffer(buf_size)
    bitstream = ctypes.c_int(0)
    total_data = bytearray()
    lib = cast(ctypes.CDLL, _vorbisfile_lib)
    while True:
        ret = lib.ov_read(vf_buffer, buf, buf_size, 0, 2, 1, ctypes.byref(bitstream))
        if ret == 0:
            break
        if ret < 0:
            log.debugWarning(f"ov_read error: {ret} (OV_HOLE=OV_ENOTVORBIS?) — continuing with partial data")
            break
        total_data.extend(buf.raw[:ret])
    return bytes(total_data)

# --- ov_clear ---
if _vorbisfile_lib is not None:
    _vorbisfile_lib.ov_clear.argtypes = [ctypes.c_void_p]
    _vorbisfile_lib.ov_clear.restype = ctypes.c_int

def ov_clear(vf_buffer: ctypes.Array[ctypes.c_char]) -> int:
    return cast(ctypes.CDLL, _vorbisfile_lib).ov_clear(vf_buffer)

def available() -> bool:
	"""True when every library this decoder needs is loaded."""
	return _vorbisfile_lib is not None and _vorbis_lib is not None and _ogg_lib is not None


# --- Public API ---

def decode_ogg_to_float(path: str) -> tuple[array.array[float], int, int] | None:
    """Decode an OGG file to float32 PCM samples.
    Returns (float_array, sample_rate, channels) or None on failure.
    """
    if _vorbisfile_lib is None or _vorbis_lib is None or _ogg_lib is None:
        log.error("OGG decoder unavailable: vorbis DLLs failed to load")
        return None
    vf = ctypes.create_string_buffer(OGG_VORBIS_FILE_SIZE)
    try:
        ret = ov_fopen(path, vf)
        if ret != 0:
            log.error(f"ov_fopen failed for {path}: error {ret}")
            return None
        info = ov_info(vf)
        if not info:
            log.error(f"ov_info returned NULL for {path}")
            ov_clear(vf)
            return None
        sample_rate = info.rate
        channels = info.channels
        raw_pcm = ov_read(vf)
        if not raw_pcm:
            ov_clear(vf)
            return None
        arr = array.array('h')
        arr.frombytes(raw_pcm)
        float_samples = array.array('f', [s / 32768.0 for s in arr])
        ov_clear(vf)
        return (float_samples, sample_rate, channels)
    except Exception as e:
        try:
            ov_clear(vf)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in unspoken.ogg_vorbis.decode_ogg_to_float")
        log.error(f"Failed to decode OGG {path}: {e}")
        return None
