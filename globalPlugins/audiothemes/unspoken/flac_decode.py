from __future__ import annotations

import array
import ctypes
import os
from typing import Any

from logHandler import log

_X64_DIR = os.path.join(os.path.dirname(__file__), "lib", "x64")

_flac: ctypes.CDLL | None
try:
    _flac = ctypes.CDLL(os.path.join(_X64_DIR, "libFLAC.dll"))
except Exception as e:
    log.error(f"Failed to load libFLAC.dll: {e}")
    _flac = None

FLAC__STREAM_DECODER_WRITE_CONTINUE = 0
FLAC__STREAM_DECODER_END_OF_STREAM = 4
FLAC__STREAM_DECODER_UNINITIALIZED = 9

if _flac is not None:
    _flac.FLAC__stream_decoder_new.restype = ctypes.c_void_p
    _flac.FLAC__stream_decoder_new.argtypes = []

    _flac.FLAC__stream_decoder_delete.restype = None
    _flac.FLAC__stream_decoder_delete.argtypes = [ctypes.c_void_p]

    _flac.FLAC__stream_decoder_finish.restype = ctypes.c_int
    _flac.FLAC__stream_decoder_finish.argtypes = [ctypes.c_void_p]

    _flac.FLAC__stream_decoder_init_file.restype = ctypes.c_int
    _flac.FLAC__stream_decoder_init_file.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]

    _flac.FLAC__stream_decoder_process_single.restype = ctypes.c_int
    _flac.FLAC__stream_decoder_process_single.argtypes = [ctypes.c_void_p]

    _flac.FLAC__stream_decoder_get_state.restype = ctypes.c_int
    _flac.FLAC__stream_decoder_get_state.argtypes = [ctypes.c_void_p]

    _flac.FLAC__stream_decoder_get_blocksize.restype = ctypes.c_uint
    _flac.FLAC__stream_decoder_get_blocksize.argtypes = [ctypes.c_void_p]

    _flac.FLAC__stream_decoder_get_channels.restype = ctypes.c_uint
    _flac.FLAC__stream_decoder_get_channels.argtypes = [ctypes.c_void_p]

    _flac.FLAC__stream_decoder_get_sample_rate.restype = ctypes.c_uint
    _flac.FLAC__stream_decoder_get_sample_rate.argtypes = [ctypes.c_void_p]

    _flac.FLAC__stream_decoder_get_bits_per_sample.restype = ctypes.c_uint
    _flac.FLAC__stream_decoder_get_bits_per_sample.argtypes = [ctypes.c_void_p]


class _WriteContext:
	def __init__(self) -> None:
		self.all_pcm: array.array[int] = array.array('i')
		self.channels: int = 0
		self.bits_per_sample: int = 0
		self.sample_rate: int = 0


WRITE_CALLBACK = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

METADATA_CALLBACK = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
)

ERROR_CALLBACK = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p
)


def _make_write_callback(ctx: _WriteContext) -> Any:
	@WRITE_CALLBACK
	def _write_cb(decoder: int, frame: int, buffer: int, client_data: int) -> int:
		# The callback is only registered after decode_flac_to_float() proved
		# the library loaded, so the local binding is the loaded library.
		flac = _flac
		assert flac is not None
		blocksize = flac.FLAC__stream_decoder_get_blocksize(decoder)
		channels = flac.FLAC__stream_decoder_get_channels(decoder)
		if not ctx.channels:
			ctx.channels = channels
			ctx.bits_per_sample = flac.FLAC__stream_decoder_get_bits_per_sample(decoder)
			ctx.sample_rate = flac.FLAC__stream_decoder_get_sample_rate(decoder)
		buf_array = ctypes.cast(buffer, ctypes.POINTER(ctypes.POINTER(ctypes.c_int32)))
		flat = (ctypes.c_int32 * (blocksize * channels))()
		for ch in range(channels):
			src = buf_array[ch]
			for i in range(blocksize):
				flat[i * channels + ch] = src[i]
		ctx.all_pcm.frombytes(bytes(flat))
		return FLAC__STREAM_DECODER_WRITE_CONTINUE
	return _write_cb


def _make_metadata_callback(ctx: _WriteContext) -> Any:
    @METADATA_CALLBACK
    def _metadata_cb(decoder: int, metadata: int, client_data: int) -> None:
        pass
    return _metadata_cb


def _make_error_callback(ctx: _WriteContext) -> Any:
    @ERROR_CALLBACK
    def _error_cb(decoder: int, status: int, client_data: int) -> None:
        pass
    return _error_cb


def available() -> bool:
    """True when the library this decoder needs is loaded."""
    return _flac is not None


def decode_flac_to_float(path: str) -> tuple[array.array[float], int, int] | None:
    if _flac is None:
        log.error("FLAC decoder unavailable: libFLAC.dll failed to load")
        return None
    dec = _flac.FLAC__stream_decoder_new()
    if not dec:
        log.error("FLAC__stream_decoder_new failed")
        return None

    try:
        ctx = _WriteContext()
        write_cb = _make_write_callback(ctx)
        metadata_cb = _make_metadata_callback(ctx)
        error_cb = _make_error_callback(ctx)

        ret = _flac.FLAC__stream_decoder_init_file(
            dec, path.encode('utf-8'),
            write_cb, metadata_cb, error_cb, None
        )
        if ret != 0:
            log.error(f"FLAC init_file failed for {path}: error {ret}")
            return None

        while True:
            state = _flac.FLAC__stream_decoder_get_state(dec)
            if state >= FLAC__STREAM_DECODER_END_OF_STREAM:
                break
            ret = _flac.FLAC__stream_decoder_process_single(dec)
            if not ret:
                break

        _flac.FLAC__stream_decoder_finish(dec)

        if not ctx.all_pcm:
            log.error(f"No PCM data decoded from FLAC: {path}")
            return None

        rate = ctx.sample_rate
        channels = ctx.channels

        bps = ctx.bits_per_sample or 16
        if bps < 2:
            bps = 16
        scale = 1.0 / (1 << (bps - 1))
        float_samples = array.array('f', (s * scale for s in ctx.all_pcm))
        # Preserve the original channel layout: stereo FLACs stay stereo.
        return (float_samples, rate, channels)

    except Exception as e:
        log.error(f"Failed to decode FLAC {path}: {e}")
        return None
    finally:
        _flac.FLAC__stream_decoder_delete(dec)
