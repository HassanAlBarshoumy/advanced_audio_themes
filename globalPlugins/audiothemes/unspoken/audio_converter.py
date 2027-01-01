# audio_converter.py
"""Permanent audio conversion without external FFmpeg for the ENCODE step.

WAV output is written in pure Python (RIFF PCM 16-bit). FLAC output uses the
bundled libFLAC encoder DLL. FFmpeg.exe (when present and enabled) is only
used to DECODE source formats that have no bundled native decoder
(m4a/aac/opus/wma/mp2/ac3).

Every conversion is safe-by-default:
  1. The source is decoded first.
  2. The output is written to a temporary ".part" file next to the target.
  3. The output is decoded back and verified before anything is replaced.
  4. Only then is the target atomically installed (os.replace) and the source
     deleted.

If the target file already exists, the source is left untouched (skipped) so
an existing file that already maps to the same filename stem keeps winning.
"""

from __future__ import annotations

import array
import ctypes
import os
import struct
from collections.abc import Callable, Sequence

from logHandler import log

# Every audio format the addon understands. Used by the manual "Convert all
# theme sounds now" button so that ALL theme audio is rewritten to the
# selected target format (e.g. every WAV becomes FLAC when FLAC is chosen).
ALL_AUDIO_EXTS = {
	".wav", ".ogg", ".mp3", ".flac",
	".m4a", ".aac", ".opus", ".wma", ".mp2", ".ac3",
}

# Source extensions that have NO bundled native decoder. This is the default
# scope for the background auto-convert: only these FFmpeg-only files are
# rewritten, so bundled WAV stores and natively-supported formats are never
# touched without an explicit user action.
CONVERTIBLE_EXTS = {".m4a", ".aac", ".opus", ".wma", ".mp2", ".ac3"}

_flac_enc_lib: ctypes.CDLL | None = None


def _get_flac_encoder_lib() -> ctypes.CDLL | None:
	global _flac_enc_lib
	if _flac_enc_lib is None:
		try:
			dll_path = os.path.join(os.path.dirname(__file__), "lib", "x64", "libFLAC.dll")
			lib = ctypes.CDLL(dll_path)
			lib.FLAC__stream_encoder_new.restype = ctypes.c_void_p
			lib.FLAC__stream_encoder_new.argtypes = []
			lib.FLAC__stream_encoder_delete.restype = None
			lib.FLAC__stream_encoder_delete.argtypes = [ctypes.c_void_p]
			lib.FLAC__stream_encoder_set_channels.restype = ctypes.c_int
			lib.FLAC__stream_encoder_set_channels.argtypes = [ctypes.c_void_p, ctypes.c_uint]
			lib.FLAC__stream_encoder_set_bits_per_sample.restype = ctypes.c_int
			lib.FLAC__stream_encoder_set_bits_per_sample.argtypes = [ctypes.c_void_p, ctypes.c_uint]
			lib.FLAC__stream_encoder_set_sample_rate.restype = ctypes.c_int
			lib.FLAC__stream_encoder_set_sample_rate.argtypes = [ctypes.c_void_p, ctypes.c_uint]
			lib.FLAC__stream_encoder_set_compression_level.restype = ctypes.c_int
			lib.FLAC__stream_encoder_set_compression_level.argtypes = [ctypes.c_void_p, ctypes.c_uint]
			lib.FLAC__stream_encoder_init_file.restype = ctypes.c_int
			lib.FLAC__stream_encoder_init_file.argtypes = [
				ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p
			]
			lib.FLAC__stream_encoder_process_interleaved.restype = ctypes.c_int
			lib.FLAC__stream_encoder_process_interleaved.argtypes = [
				ctypes.c_void_p, ctypes.POINTER(ctypes.c_int32), ctypes.c_uint
			]
			lib.FLAC__stream_encoder_finish.restype = ctypes.c_int
			lib.FLAC__stream_encoder_finish.argtypes = [ctypes.c_void_p]
			lib.FLAC__stream_encoder_get_state.restype = ctypes.c_int
			lib.FLAC__stream_encoder_get_state.argtypes = [ctypes.c_void_p]
			_flac_enc_lib = lib
		except Exception as e:
			log.error(f"Failed to load libFLAC.dll for encoding: {e}")
			_flac_enc_lib = None
	return _flac_enc_lib


def _decode_any(
	path: str, allow_ffmpeg: bool = True
) -> tuple[array.array[float], int, int] | None:
	"""Decode any audio file to (float_array, sample_rate, channels) or None."""
	ext = os.path.splitext(path)[1].lower()
	decoded = None
	try:
		if ext == ".wav":
			from . import wav_decode
			decoded = wav_decode.decode_wav_to_float(path)
		elif ext == ".ogg":
			from . import ogg_vorbis
			decoded = ogg_vorbis.decode_ogg_to_float(path)
		elif ext == ".mp3":
			from . import mp3_decode
			decoded = mp3_decode.decode_mp3_to_float(path)
		elif ext == ".flac":
			from . import flac_decode
			decoded = flac_decode.decode_flac_to_float(path)
	except Exception as e:
		log.error(f"Native decode failed for {path}: {e}")
		decoded = None
	# A file whose extension has a bundled decoder but whose contents it cannot
	# read (an IMA ADPCM WAV, an Ogg Opus stream, a damaged file) must still
	# reach FFmpeg when FFmpeg is enabled.  This used to return straight out of
	# the branch above, so the fallback was unreachable for every native
	# extension and a convertible file was reported as "decode failed".
	if decoded is None and allow_ffmpeg:
		try:
			from . import ffmpeg_utils
			decoded = ffmpeg_utils.decode_with_ffmpeg(path)
		except Exception as e:
			log.error(f"FFmpeg decode failed for {path}: {e}")
			decoded = None
	return decoded


def _normalize_channels(
	samples: array.array[float], channels: int
) -> tuple[array.array[float], int]:
	"""Collapse multi-channel audio to mono (matches the addon's convention)."""
	if channels <= 2:
		return samples, channels
	from . import audio_filters
	return audio_filters.fold_down_to_mono(samples, channels)


def _pcm16_values(samples: Sequence[float]) -> list[int]:
	"""Float samples to 16-bit codes: peak-limited, rounded, then clamped.

	``int(s * 32767.0)`` truncated towards zero and used 32767 as the scale, so
	every sample that came from a 16-bit source landed exactly one code low (a
	WAV to FLAC null test read -90.3 dBFS where a lossless path must read -inf),
	and a float sample above full scale reached libFLAC wider than the 16 bits
	the stream declares: the decoded file then held samples up to +96 dBFS.
	Scaling the whole buffer by one factor is the rule the playback path already
	uses (unspoken._limit_peak): the waveform keeps its shape and nothing can
	leave the 16-bit range.
	"""
	peak = 0.0
	for sample in samples:
		if sample < 0.0:
			if -sample > peak:
				peak = -sample
		elif sample > peak:
			peak = sample
	scale = 1.0 if peak <= 1.0 else 1.0 / peak
	return [max(-32768, min(32767, int(round(s * scale * 32768.0)))) for s in samples]


def _remove_quietly(path: str) -> None:
	try:
		os.remove(path)
	except Exception:
		log.debug("AudioThemes: swallowed Exception in unspoken.audio_converter._remove_quietly")


def _write_wav(
	path: str, samples: array.array[float], sample_rate: int, channels: int
) -> None:
	"""Write float samples as a 16-bit PCM WAV file."""
	data = array.array('h', _pcm16_values(samples)).tobytes()
	byte_rate = sample_rate * channels * 2
	with open(path, "wb") as f:
		f.write(b"RIFF")
		f.write(struct.pack("<I", 36 + len(data)))
		f.write(b"WAVE")
		f.write(b"fmt ")
		f.write(struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, byte_rate, channels * 2, 16))
		f.write(b"data")
		f.write(struct.pack("<I", len(data)))
		f.write(data)


def _encode_flac(
	path: str,
	samples: array.array[float],
	sample_rate: int,
	channels: int,
	compression: int = 5,
) -> bool:
	"""Encode float samples to a FLAC file using the bundled libFLAC encoder."""
	lib = _get_flac_encoder_lib()
	if lib is None:
		log.error("FLAC encoder unavailable: libFLAC.dll failed to load")
		return False
	enc = lib.FLAC__stream_encoder_new()
	if not enc:
		log.error("FLAC__stream_encoder_new failed")
		return False
	try:
		lib.FLAC__stream_encoder_set_channels(enc, channels)
		lib.FLAC__stream_encoder_set_bits_per_sample(enc, 16)
		lib.FLAC__stream_encoder_set_sample_rate(enc, sample_rate)
		lib.FLAC__stream_encoder_set_compression_level(enc, compression)
		ret = lib.FLAC__stream_encoder_init_file(enc, path.encode("utf-8"), None, None)
		if ret != 0:
			log.error(f"FLAC encoder init_file failed: status {ret}")
			return False
		n = len(samples) // channels
		int_arr = array.array('i', _pcm16_values(samples))
		buf = (ctypes.c_int32 * len(int_arr)).from_buffer(int_arr)
		ok = lib.FLAC__stream_encoder_process_interleaved(enc, buf, n)
		fin = lib.FLAC__stream_encoder_finish(enc)
		if not ok or not fin:
			log.error(
				f"FLAC encode failed: process={ok} finish={fin} "
				f"state={lib.FLAC__stream_encoder_get_state(enc)}"
			)
			return False
		return True
	except Exception as e:
		log.error(f"FLAC encode error: {e}")
		return False
	finally:
		try:
			lib.FLAC__stream_encoder_delete(enc)
		except Exception:
			log.debug("AudioThemes: swallowed Exception in unspoken.audio_converter._encode_flac")


def _verify_file(
	path: str,
	fmt_ext: str = ".wav",
	expected_frames: int | None = None,
	strict: bool = False,
) -> bool:
	"""Re-decode an output file natively to confirm it is valid.

	The temp file carries a ".part" suffix (unknown extension), so the decoder
	is selected from the target format rather than the file extension.

	``strict`` is used for a file this module has just written: it also demands a
	usable sample rate and channel count, every sample inside full scale (a FLAC
	written from an over-full-scale float source used to decode to samples of
	+96 dBFS and still pass), and the expected frame count.
	"""
	try:
		if fmt_ext == ".flac":
			from . import flac_decode
			decoded = flac_decode.decode_flac_to_float(path)
		else:
			from . import wav_decode
			decoded = wav_decode.decode_wav_to_float(path)
		if decoded is None or len(decoded[0]) == 0:
			return False
		if not strict:
			return True
		samples, sample_rate, channels = decoded
		if sample_rate <= 0 or channels < 1:
			return False
		for sample in samples:
			if sample != sample or sample > 1.0 or sample < -1.0:
				return False
		if expected_frames is not None and len(samples) // channels != expected_frames:
			return False
		return True
	except Exception:
		return False


def convert_file(
	src_path: str,
	target_ext: str = ".wav",
	# Never delete a user's file by default: a caller that really wants the
	# source gone has to ask for it explicitly.
	delete_original: bool = False,
	allow_ffmpeg: bool = True,
	compression: int = 5,
) -> tuple[bool, str]:
	"""Convert one audio file. Returns (ok, message)."""
	target_ext = target_ext.lower()
	if not target_ext.startswith("."):
		target_ext = "." + target_ext
	src_ext = os.path.splitext(src_path)[1].lower()
	if src_ext == target_ext:
		return (True, "skipped (already target)")
	if not os.path.isfile(src_path):
		return (False, "source not found")
	target_path = os.path.splitext(src_path)[0] + target_ext
	if os.path.exists(target_path):
		# A file with the same stem already exists in the target format. Verify
		# it is a valid, non-empty file of the target format, then remove the
		# redundant source so an explicit "convert everything" run leaves no
		# duplicate stems behind (e.g. checkbox.wav + checkbox.flac).
		try:
			if _verify_file(target_path, target_ext):
				if delete_original:
					try:
						os.remove(src_path)
					except Exception as e:
						return (True, "skipped (target exists), original delete failed: %s" % e)
				return (True, "converted (target already existed)")
		except Exception:
			log.debug("AudioThemes: swallowed Exception in unspoken.audio_converter.convert_file")
		return (True, "skipped (target already exists)")
	decoded = _decode_any(src_path, allow_ffmpeg=allow_ffmpeg)
	if decoded is None:
		return (False, "decode failed")
	samples, sample_rate, channels = decoded
	samples, channels = _normalize_channels(samples, channels)
	if not samples or sample_rate <= 0:
		return (False, "empty audio")
	tmp_path = target_path + ".part"
	try:
		if os.path.exists(tmp_path):
			os.remove(tmp_path)
		if target_ext == ".wav":
			_write_wav(tmp_path, samples, sample_rate, channels)
		elif target_ext == ".flac":
			if not _encode_flac(tmp_path, samples, sample_rate, channels, compression):
				# Returning here used to leave the ".part" file behind: only the
				# except branch below removed it.
				_remove_quietly(tmp_path)
				return (False, "FLAC encode failed")
		else:
			return (False, "unsupported target: %s" % target_ext)
		if not _verify_file(
			tmp_path, target_ext, expected_frames=len(samples) // channels, strict=True
		):
			_remove_quietly(tmp_path)
			return (False, "output verification failed")
		os.replace(tmp_path, target_path)
	except Exception as e:
		try:
			os.remove(tmp_path)
		except Exception:
			log.debug("AudioThemes: swallowed Exception in unspoken.audio_converter.convert_file")
		return (False, "conversion error: %s" % e)
	if delete_original:
		try:
			os.remove(src_path)
		except Exception as e:
			return (True, "converted but original delete failed: %s" % e)
	return (True, "converted")


def convert_folder(
	root: str,
	target_ext: str = ".wav",
	candidate_exts: set[str] | None = None,
	delete_original: bool = False,
	allow_ffmpeg: bool = True,
	report: Callable[[str, bool, str], None] | None = None,
) -> tuple[int, int, int, list[tuple[str, str]]]:
	"""Convert all candidate files under root.

	Returns (converted, skipped, failed, errors). `report(src, ok, msg)` is
	called for every candidate when provided.
	"""
	if candidate_exts is None:
		candidate_exts = CONVERTIBLE_EXTS
	converted = 0
	skipped = 0
	failed = 0
	errors = []
	for dirpath, _dirs, files in os.walk(root):
		for name in files:
			ext = os.path.splitext(name)[1].lower()
			if ext not in candidate_exts:
				continue
			src = os.path.join(dirpath, name)
			ok, msg = convert_file(src, target_ext, delete_original, allow_ffmpeg, compression=5)
			if report is not None:
				try:
					report(src, ok, msg)
				except Exception:
					log.debug("AudioThemes: swallowed Exception in unspoken.audio_converter.convert_folder")
			if ok:
				if msg.startswith("skipped"):
					skipped += 1
				else:
					converted += 1
			else:
				failed += 1
				errors.append((src, msg))
	return (converted, skipped, failed, errors)


def convert_all(
	roots: Sequence[str],
	target_ext: str = ".wav",
	candidate_exts: set[str] | None = None,
	delete_original: bool = False,
	allow_ffmpeg: bool = True,
	report: Callable[[str, bool, str], None] | None = None,
) -> tuple[int, int, int, list[tuple[str, str]]]:
	"""Convert all candidate files across multiple roots."""
	converted = 0
	skipped = 0
	failed = 0
	errors = []
	for root in roots:
		if not os.path.isdir(root):
			continue
		c, s, f, e = convert_folder(root, target_ext, candidate_exts, delete_original, allow_ffmpeg, report)
		converted += c
		skipped += s
		failed += f
		errors.extend(e)
	return (converted, skipped, failed, errors)
