from __future__ import annotations

import array
import ctypes
import os
import time

from logHandler import log

_X64_DIR = os.path.join(os.path.dirname(__file__), "lib", "x64")

_mpg123: ctypes.CDLL | None
try:
    _mpg123 = ctypes.CDLL(os.path.join(_X64_DIR, "libmpg123-0.dll"))
except Exception as e:
    log.error(f"Failed to load libmpg123-0.dll: {e}")
    _mpg123 = None

MPG123_OK = 0
MPG123_DONE = -11
MPG123_NEW_FORMAT = -12

# Bounds for the read loop.  mpg123 returns MPG123_DONE with no bytes at the end
# of the stream, and the old loop answered that with ``continue``: on a stream
# that ends before a single sample came out (a truncated file whose ID3v2 tag
# declares more bytes than the file holds) it never made progress again and
# spun forever on whatever thread called the decoder - the NVDA main thread for
# a theme sound.  A read that produces nothing is therefore counted, and the
# loop also has a total read ceiling and a wall-clock ceiling as backstops.
MPG123_MAX_IDLE_READS = 64
MPG123_MAX_READS = 200000
MPG123_MAX_SECONDS = 60.0

if _mpg123 is not None:
    _mpg123.mpg123_new.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
    _mpg123.mpg123_new.restype = ctypes.c_void_p

    _mpg123.mpg123_delete.argtypes = [ctypes.c_void_p]
    _mpg123.mpg123_delete.restype = None

    _mpg123.mpg123_open.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    _mpg123.mpg123_open.restype = ctypes.c_int

    _mpg123.mpg123_close.argtypes = [ctypes.c_void_p]
    _mpg123.mpg123_close.restype = ctypes.c_int

    _mpg123.mpg123_read.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    _mpg123.mpg123_read.restype = ctypes.c_int

    _mpg123.mpg123_getformat.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_long),
        ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(ctypes.c_int),
    ]
    _mpg123.mpg123_getformat.restype = ctypes.c_int


def available() -> bool:
    """True when the library this decoder needs is loaded."""
    return _mpg123 is not None


def decode_mp3_to_float(path: str) -> tuple[array.array[float], int, int] | None:
    if _mpg123 is None:
        log.error("MP3 decoder unavailable: libmpg123-0.dll failed to load")
        return None
    mh = _mpg123.mpg123_new(None, None)
    if not mh:
        log.error("mpg123_new failed")
        return None

    try:
        ret = _mpg123.mpg123_open(mh, path.encode('utf-8'))
        if ret != MPG123_OK:
            log.error(f"mpg123_open failed for {path}: {ret}")
            return None

        rate = ctypes.c_long(0)
        channels = ctypes.c_int(0)
        encoding = ctypes.c_int(0)
        ret = _mpg123.mpg123_getformat(mh, ctypes.byref(rate), ctypes.byref(channels), ctypes.byref(encoding))
        if ret != MPG123_OK:
            log.error(f"mpg123_getformat failed: {ret}")
            return None

        buf_size = 8192
        buf = ctypes.create_string_buffer(buf_size)
        done = ctypes.c_size_t(0)
        all_pcm = bytearray()
        new_fmt_idle = 0
        idle_reads = 0
        reads = 0
        deadline = time.monotonic() + MPG123_MAX_SECONDS

        while True:
            if reads >= MPG123_MAX_READS or time.monotonic() > deadline:
                log.error(
                    f"MP3 decode stopped after {reads} reads without finishing: {path}"
                )
                break
            reads += 1
            ret = _mpg123.mpg123_read(mh, buf, buf_size, ctypes.byref(done))
            if done.value > 0:
                all_pcm.extend(buf.raw[:done.value])
                idle_reads = 0
            else:
                idle_reads += 1
                if idle_reads > MPG123_MAX_IDLE_READS:
                    log.error(
                        f"MP3 decode stopped: {idle_reads} reads in a row produced no "
                        f"audio (truncated or corrupt stream): {path}"
                    )
                    break
            if ret == MPG123_DONE:
                if all_pcm:
                    break
                continue
            if ret == MPG123_NEW_FORMAT:
                new_fmt_idle += 1
                if new_fmt_idle > 10:
                    break
                continue
            if ret != MPG123_OK:
                if all_pcm:
                    break
                log.error(f"mpg123_read failed: {ret}")
                return None

        if not all_pcm:
            log.error(f"No PCM data decoded from {path}")
            return None

        arr = array.array('h')
        arr.frombytes(bytes(all_pcm))

        # Preserve the original channel layout: stereo MP3s stay stereo.
        float_samples = array.array('f', (s / 32768.0 for s in arr))
        return (float_samples, rate.value, channels.value)

    except Exception as e:
        log.error(f"Failed to decode MP3 {path}: {e}")
        return None
    finally:
        try:
            _mpg123.mpg123_close(mh)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in unspoken.mp3_decode.decode_mp3_to_float")
        try:
            _mpg123.mpg123_delete(mh)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in unspoken.mp3_decode.decode_mp3_to_float")
