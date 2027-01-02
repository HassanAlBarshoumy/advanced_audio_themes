# Unspoken user interface feedback for NVDA
# By Bryan Smart (bryansmart@bryansmart.com) and Austin Hicks (camlorn38@gmail.com)
# Updated to use Synthizer by Mason Armstrong (mason@masonasons.me)

from __future__ import annotations

import math
import os
import os.path
import random
import time
import threading
import queue
import sys
import wave
from array import array
from collections import OrderedDict
from operator import mul
from typing import Any
import ctypes
import config
import speech
from logHandler import log
import nvwave

# Imported once, at package import.  The audio worker thread, the decode path
# and the sound-cache refresh all run on their own threads, and a thread that
# imports a submodule while another thread is still importing the package
# deadlocks on the module lock: NVDA stops, it does not slow down.
try:
	from . import audio_filters, ffmpeg_utils, flac_decode, mp3_decode, ogg_vorbis, wav_decode
except Exception:  # pragma: no cover - only if the package is half imported
	audio_filters = ffmpeg_utils = flac_decode = mp3_decode = ogg_vorbis = wav_decode = None  # type: ignore[assignment]
	log.debug("AudioThemes: the audio decoders are not available", exc_info=True)
try:
	from .. import diagnostics as _diagnostics_module
	from .. import frenzy as _frenzy_module
	from .. import utils as _utils_module
except Exception:  # pragma: no cover
	_diagnostics_module = _frenzy_module = _utils_module = None  # type: ignore[assignment]

from synthDriverHandler import synthChanged

# Import Steam Audio
try:
	from . import steam_audio
except ImportError as e:
	log.error(f"Failed to load Steam Audio: {e}")
	raise

sounds: dict[str, object] = dict()  # For holding instances in RAM.
sounds_lock = threading.Lock()  # Protects `sounds` from concurrent access across threads.
# Used only for a sound dict that was built without its own lock; every dict
# make_sound_object builds carries one (see UnspokenPlayer._ensure_processed).
_processing_lock = threading.Lock()

# Decoded audio kept in RAM, in bytes.  Nothing here is ever written to disk: the
# cache holds only what was decoded from the theme files, and a sound that is
# evicted is decoded again from its file the next time it is needed.  The
# shipped theme is about 6.8 MB decoded, so this holds several themes at once.
SOUNDS_CACHE_MAX_BYTES = 48 * 1024 * 1024
SOUNDS_CACHE_MAX_ENTRIES = 256
PLAY_CACHE_MAX_BYTES = 32 * 1024 * 1024
# The by-path cache (typing sounds, previews, theme sounds played by name) used
# to be capped by entry count only: fifty long sounds - a ten-second "loaded"
# or "shutdown" file is 1.8 MB of 16-bit stereo at 44.1 kHz - could hold ninety
# megabytes.
PLAY_FILE_CACHE_MAX_BYTES = 16 * 1024 * 1024
PLAY_FILE_CACHE_MAX_ENTRIES = 50


# The native decoders, by extension.  A module whose library did not load can
# decode nothing at all, and that is a fact about the format, not about each
# file (see native_decoder_available).
_NATIVE_DECODERS: dict[str, Any] = {
	"ogg": ogg_vorbis,
	"mp3": mp3_decode,
	"flac": flac_decode,
	"wav": wav_decode,
}
NATIVE_DECODER_FORMATS = frozenset(_NATIVE_DECODERS)
_reported_missing_decoders: set[str] = set()


def native_decoder_available(ext: str) -> bool:
	"""Whether this build can decode this extension natively right now.

	False means the decoder module is missing or its library failed to load (an
	antivirus quarantine, a damaged DLL, a half-extracted package), which is why
	every file of that format fails the same way.  An extension with no native
	decoder at all is not "available" either.
	"""
	module = _NATIVE_DECODERS.get(str(ext).lower().lstrip("."))
	if module is None:
		return False
	try:
		return bool(module.available())
	except Exception:
		# A decoder that cannot answer is treated as present: the decode attempt
		# will fail on its own and be reported per file.
		return True


def _entry_bytes(entry: Any) -> int:
	"""Rough RAM footprint of one decoded sound or one processed buffer."""
	try:
		if isinstance(entry, dict):
			for key in ("data", "raw_data"):
				data = entry.get(key)
				if data is not None:
					return sys.getsizeof(data)
			return sys.getsizeof(entry)
		return sys.getsizeof(entry)
	except Exception:
		return 0


def _trim_sounds_cache(keep: Any = None) -> None:
	"""Drop the least recently used decoded sounds until the cache fits.

	The caller holds ``sounds_lock``.  ``keep`` is the path just inserted, so the
	sound being requested is never the one evicted.
	"""
	total = sum(_entry_bytes(value) for value in sounds.values())
	while (
		total > SOUNDS_CACHE_MAX_BYTES or len(sounds) > SOUNDS_CACHE_MAX_ENTRIES
	) and len(sounds) > 1:
		for path in list(sounds):
			if path == keep:
				continue
			total -= _entry_bytes(sounds.pop(path, None))
			break
		else:
			break


def _trim_play_cache(cache: Any) -> None:
	"""Drop the least recently used processed buffers until the cache fits.

	The caller holds the cache's own lock.
	"""
	total = sum(_entry_bytes(value) for value in cache.values())
	while total > PLAY_CACHE_MAX_BYTES and len(cache) > 1:
		_key, dropped = cache.popitem(last=False)
		total -= _entry_bytes(dropped)


def _trim_play_file_cache(cache: Any) -> None:
	"""Drop the least recently used processed files until the cache fits.

	Same rule as _trim_play_cache, for the by-path cache: a cap on entries alone
	does not bound the memory, because the entries are whole sounds.  The caller
	holds the cache's own lock.
	"""
	total = sum(_entry_bytes(value) for value in cache.values())
	while (
		total > PLAY_FILE_CACHE_MAX_BYTES or len(cache) > PLAY_FILE_CACHE_MAX_ENTRIES
	) and len(cache) > 1:
		_key, dropped = cache.popitem(last=False)
		total -= _entry_bytes(dropped)

# Physical keyboard position map.
# Key: vkCode, or (vkCode, extended) for keys that share a vkCode.
# Value: (angle_x, angle_y) — left-to-right pan, top-to-bottom elevation.
# Positions approximate a standard 104-key QWERTY layout.
KEY_POS_MAP = \
{27: (-55, 35),
 112: (-45, 45),
 113: (-40, 45),
 114: (-35, 45),
 115: (-30, 45),
 116: (-22, 45),
 117: (-17, 45),
 118: (-12, 45),
 119: (-7, 45),
 120: (0, 45),
 121: (5, 45),
 122: (10, 45),
 123: (15, 45),
 44: (22, 35),
 145: (27, 35),
 19: (32, 35),
 192: (-55, 25),
 49: (-50, 25),
 50: (-45, 25),
 51: (-40, 25),
 52: (-35, 25),
 53: (-30, 25),
 54: (-25, 25),
 55: (-20, 25),
 56: (-15, 25),
 57: (-10, 25),
 48: (-5, 25),
 189: (0, 25),
 187: (5, 25),
 8: (12, 25),
 9: (-53, 10),
 81: (-47, 10),
 87: (-42, 10),
 69: (-37, 10),
 82: (-32, 10),
 84: (-27, 10),
 89: (-22, 10),
 85: (-17, 10),
 73: (-12, 10),
 79: (-7, 10),
 80: (-2, 10),
 219: (2, 10),
 221: (7, 10),
 220: (13, 10),
 20: (-53, -5),
 65: (-46, -5),
 83: (-41, -5),
 68: (-36, -5),
 70: (-31, -5),
 71: (-26, -5),
 72: (-21, -5),
 74: (-16, -5),
 75: (-11, -5),
 76: (-6, -5),
 186: (-1, -5),
 222: (3, -5),
 13: (11, -5),
 90: (-43, -20),
 88: (-38, -20),
 67: (-33, -20),
 86: (-28, -20),
 66: (-23, -20),
 78: (-18, -20),
 77: (-13, -20),
 188: (-8, -20),
 190: (-3, -20),
 191: (1, -20),
 160: (-51, -20),
 161: (10, -20),
 17: (-54, -35),
 91: (-48, -35),
 18: (-41, -35),
 32: (0, -35),
 162: (-4, -35),
 92: (1, -35),
 93: (8, -35),
 163: (14, -35),
 45: (22, 15),
 36: (27, 15),
 33: (32, 15),
 46: (22, -5),
 35: (27, -5),
 34: (32, -5),
 38: (27, -20),
 40: (27, -35),
 37: (22, -35),
 39: (32, -35),
 144: (40, 35),
 111: (45, 35),
 106: (50, 35),
 109: (55, 35),
 103: (40, 18),
 104: (45, 18),
 105: (50, 18),
 107: (55, 6),
 100: (40, -2),
 101: (45, -2),
 102: (50, -2),
 97: (40, -22),
 98: (45, -22),
 99: (50, -22),
 96: (42, -40),
 110: (50, -40),
 (13, 1): (55, -31)}



def pitch_shift(
	audio_data: array[float], pitch_factor: float
) -> array[float]:
	if pitch_factor == 1.0 or pitch_factor <= 0:
		return audio_data
	old_len = len(audio_data)
	new_len = int(old_len / pitch_factor)
	if new_len < 2:
		return audio_data
	
	max_idx = old_len - 1
	# Linear interpolation.  Nearest neighbour picked one source sample per
	# output sample, which folds the source spectrum back into the audible band:
	# measured THD+N -28 dB at a 0.75/1.25/1.5 factor, with spurs only 35-38 dB
	# down inside the audible band.  Linear costs one extra read and one
	# multiply per sample.
	out = array('f', [0.0]) * new_len
	for i in range(new_len):
		pos = i * pitch_factor
		idx = int(pos)
		if idx >= max_idx:
			out[i] = audio_data[max_idx]
			continue
		frac = pos - idx
		first = audio_data[idx]
		out[i] = first + (audio_data[idx + 1] - first) * frac
	return out

def trim_silence_array(
	audio_data: array[float], threshold: float = 0.01
) -> array[float] | list[float]:
	"""Trim silence from the start and end of a float PCM array."""
	data_len = len(audio_data)
	if data_len == 0:
		return audio_data
	start = 0
	for i in range(data_len):
		if abs(audio_data[i]) > threshold:
			start = i
			break
	else:
		return []
	start &= ~1
	end = data_len
	for i in range(data_len - 1, -1, -1):
		if abs(audio_data[i]) > threshold:
			end = i + 1
			break
	if end & 1:
		end += 1
	if end > data_len:
		end = data_len & ~1
	return audio_data[start:end]

# taken from Stackoverflow. Don't ask.
def clamp(my_value: float, min_value: float, max_value: float) -> float:
	return max(min(my_value, max_value), min_value)

# All WavePlayers and Steam Audio are hardcoded to 44100 Hz. Decoders return the
# file's native rate (e.g. 22050/48000/96000), which would otherwise play at the
# wrong speed. Resample once to 44100 with a tabulated Kaiser-windowed sinc.
#
# Plain linear interpolation (what this used to do) has a sinc^2 response: on a
# 22.05 kHz source it lost 3 dB at 8 kHz and 6 dB at 11 kHz and mirrored every
# image back at up to 0 dB, and on a 48/96 kHz source it folded everything above
# 22.05 kHz straight into the audible band (a 30 kHz tone came out at 14.1 kHz
# only 8.9 dB down).  Measured cost of the table kernel: about 3.4 ms per 100 ms
# of mono audio, 7.8 ms per 100 ms of stereo, once per sound (the result is
# cached), plus a one-off 7 ms to build the table for a new rate pair.
_RESAMPLE_TAPS = 33        # odd, so the kernel is symmetric around a sample
_RESAMPLE_PHASES = 1024    # fractional-delay resolution of the table
_RESAMPLE_BETA = 9.0       # Kaiser beta, about -90 dB of stopband
# Rows are array('f'), not lists of Python floats: 33 coefficients per row and
# 1025 rows would otherwise be about 1 MB of Python objects per rate pair.
_resample_tables: dict[tuple[int, float], list[array[float]]] = {}
_RESAMPLE_TABLE_LIMIT = 8


def _bessel_i0(value: float) -> float:
	"""Modified Bessel function I0, by its power series (window maths only)."""
	total = 1.0
	term = 1.0
	k = 1
	while k < 64:
		term *= (value / (2.0 * k)) ** 2
		total += term
		if term < 1e-14 * total:
			break
		k += 1
	return total


def _resample_table(taps: int, cutoff: float) -> list[array[float]]:
	"""One windowed-sinc row per fractional delay, each with unity DC gain."""
	key = (taps, round(cutoff, 6))
	cached = _resample_tables.get(key)
	if cached is not None:
		# Least-recently-used last: move this one to the end of the queue.
		_resample_tables[key] = _resample_tables.pop(key)
		return cached
	half = (taps - 1) / 2.0
	normaliser = _bessel_i0(_RESAMPLE_BETA)
	window = []
	for i in range(taps):
		ratio = (i - half) / half if half else 0.0
		window.append(_bessel_i0(_RESAMPLE_BETA * math.sqrt(max(0.0, 1.0 - ratio * ratio))) / normaliser)
	left = taps // 2
	two_cutoff = 2.0 * cutoff
	rows = []
	for phase in range(_RESAMPLE_PHASES + 1):
		frac = phase / float(_RESAMPLE_PHASES)
		row = []
		total = 0.0
		for i in range(taps):
			distance = frac + left - i
			if distance == 0.0:
				value = two_cutoff
			else:
				value = math.sin(math.pi * two_cutoff * distance) / (math.pi * distance)
			value *= window[i]
			row.append(value)
			total += value
		if total:
			# A per-phase gain that differs from 1.0 would modulate the signal
			# at the phase rate, which is audible as a buzz.
			row = [value / total for value in row]
		rows.append(array('f', row))
	while len(_resample_tables) >= _RESAMPLE_TABLE_LIMIT:
		# Evict the least recently used table, not the whole cache.
		_resample_tables.pop(next(iter(_resample_tables)))
	_resample_tables[key] = rows
	return rows


def resample_audio(
	float_samples: array[float], src_rate: int, dst_rate: int, channels: int
) -> array[float]:
	if src_rate == dst_rate or not float_samples or channels < 1:
		return float_samples
	if src_rate <= 0 or dst_rate <= 0:
		return float_samples
	frames_in = len(float_samples) // channels
	if frames_in < 2:
		return float_samples
	frames_out = max(1, int(frames_in * dst_rate / src_rate))
	ratio = float(src_rate) / dst_rate
	cutoff = 0.5 * min(1.0, float(dst_rate) / src_rate) * 0.94
	rows = _resample_table(_RESAMPLE_TAPS, cutoff)
	left = _RESAMPLE_TAPS // 2
	# Repeat the first and last frame so the kernel never reads past the buffer
	# (zero padding would fade every sound in and out by half a kernel).
	buffer = (
		(array('f', float_samples[:channels]) * left)
		+ float_samples
		+ (array('f', float_samples[-channels:]) * left)
	)
	out = array('f', [0.0]) * (frames_out * channels)
	taps = _RESAMPLE_TAPS
	phases = _RESAMPLE_PHASES
	# Split the channels once: a strided slice per channel per output sample
	# would copy the same data thousands of times over.
	lanes = [buffer[c::channels] for c in range(channels)]
	if channels == 1:
		lane = lanes[0]
		for f in range(frames_out):
			position = f * ratio
			base = int(position)
			row = rows[int((position - base) * phases)]
			out[f] = sum(map(mul, lane[base:base + taps], row))
		return out
	for f in range(frames_out):
		position = f * ratio
		base = int(position)
		row = rows[int((position - base) * phases)]
		target = f * channels
		for c in range(channels):
			out[target + c] = sum(map(mul, lanes[c][base:base + taps], row))
	return out


def _limit_peak(float_samples: array[float]) -> array[float]:
	"""Scale a float buffer down when it goes past full scale.

	The 16-bit conversion can only represent -1.0..1.0; anything beyond it used
	to be clipped sample by sample, which flattens the peaks into a square wave
	(audible distortion) as soon as Bass Boost or a volume above 100% pushes
	the signal over full scale. Scaling the whole buffer by one factor keeps
	the waveform shape intact, so the sound just gets a little quieter instead
	of crackling.
	"""
	try:
		peak = max(max(float_samples), -min(float_samples))
	except ValueError:
		return float_samples
	if peak <= 1.0:
		return float_samples
	# peaking above full scale means the factor is always below 1.0.
	return array('f', [s / peak for s in float_samples])

def _pcm16(sample: float) -> int:
	"""One float sample to a 16-bit code: rounded, then clamped.

	The old conversion was ``int(sample * 32767.0)``: it truncated towards zero
	instead of rounding and used 32767 as the scale, so a sample that came from a
	16-bit source always landed exactly one code low.  Rounding against 32768
	reproduces the original code exactly, which is what a lossless path needs.
	"""
	return max(-32768, min(32767, int(round(sample * 32768.0))))


def floats_to_pcm_bytes(float_samples: array[float]) -> bytes:
	return array('h', (_pcm16(s) for s in _limit_peak(float_samples))).tobytes()

def _mono_to_stereo_bytes(mono_float_samples: array[float]) -> bytes:
	"""Duplicate mono float samples to interleaved stereo 16-bit bytes."""
	samples = _limit_peak(mono_float_samples)
	return array('h', (_pcm16(s) for s in samples for _ in range(2))).tobytes()

def _downmix_to_mono_bytes(stereo_bytes: bytes) -> bytes:
	"""Convert interleaved stereo 16-bit bytes to centered mono (L==R)."""
	try:
		arr = array('h')
		arr.frombytes(stereo_bytes)
	except Exception:
		return stereo_bytes
	n = len(arr) // 2
	if n == 0:
		return stereo_bytes
	return array('h', (int((arr[i * 2] + arr[i * 2 + 1]) * 0.5) for i in range(n) for _ in range(2))).tobytes()

#: How long the ducking gain takes to reach its level at the start of a sound.
_DUCK_FADE_MS = 5.0


def apply_gain_with_fade(pcm_bytes: bytes, gain: float, fade_ms: float = _DUCK_FADE_MS) -> bytes:
	"""Scale 16-bit stereo PCM by ``gain``, ramping in over ``fade_ms``.

	The ducking level is decided when the buffer is about to be fed, not when the
	processed buffer was cached, so a sound takes the level of the moment it
	plays.  The ramp keeps the first samples from starting with a step, which is
	audible as a click on a short sound.
	"""
	if gain >= 1.0 or not pcm_bytes:
		return pcm_bytes
	# The ramp is counted in frames of the playback format (PLAYER_CHANNELS
	# samples each), so a mono or a 3-channel buffer is never treated as stereo
	# and the fade lasts fade_ms whatever the rate is.  A buffer that is not a
	# whole number of frames of this width is not the format the players were
	# opened with: leave it alone rather than scale it wrongly.
	if PLAYER_BYTES_PER_SAMPLE != 2:
		return pcm_bytes
	if len(pcm_bytes) % _PLAYER_BYTES_PER_FRAME:
		return pcm_bytes
	try:
		samples = array('h')
		samples.frombytes(pcm_bytes)
	except Exception:
		return pcm_bytes
	if not samples:
		return pcm_bytes
	scaled = array('h', (int(sample * gain) for sample in samples))
	frames = len(samples) // PLAYER_CHANNELS
	fade = min(frames, int(PLAYER_SAMPLE_RATE * max(0.0, fade_ms) / 1000.0))
	if fade > 1:
		for frame in range(fade):
			# 1.0 at the first frame, the full gain at the last one.
			ramp = gain + (1.0 - gain) * (1.0 - frame / float(fade - 1))
			base = frame * PLAYER_CHANNELS
			for channel in range(PLAYER_CHANNELS):
				scaled[base + channel] = max(
					-32768, min(32767, int(samples[base + channel] * ramp))
				)
	return scaled.tobytes()


def _apply_volume(
	float_samples: array[float], volume: float
) -> array[float]:
	"""Multiply all samples by volume factor. Returns new array."""
	if volume == 1.0:
		return float_samples
	return array('f', [s * volume for s in float_samples])


unspoken_config_defaults = {
		"sayAll": "boolean(default=False)",
		"speakRoles": "boolean(default=False)",
		"noSounds": "boolean(default=False)",
		"HRTF": "boolean(default=True)",
		"volumeAdjust": "boolean(default=True)",
		"Reverb": "boolean(default=False)",
		"AdaptiveReverb": "boolean(default=True)",
		"RoomSize": "integer(default=100, min=0, max=100)",
		"Damping": "integer(default=0, min=0, max=100)",
		"WetLevel": "integer(default=0, min=0, max=100)",
		"DryLevel": "integer(default=30, min=0, max=100)",
		"Width": "integer(default=100, min=0, max=100)",
		"AudioCache": "boolean(default=True)",
		"SmartVolume": "boolean(default=False)",
		"SmartVolumePeak": "float(default=0.8)",
		"SmoothEnvelope": "boolean(default=False)",
		"SmoothEnvelopeAttack": "integer(default=5, min=0, max=100)",
		"SmoothEnvelopeRelease": "integer(default=50, min=0, max=500)",
		"SmoothPanning": "boolean(default=False)",
		"TrimSilence": "boolean(default=False)",
		"TrimSilenceThreshold": "float(default=0.01)",
		"NoiseGate": "boolean(default=False)",
		"NoiseGateThreshold": "float(default=0.02)",
		"NoiseGateAttack": "integer(default=5, min=0, max=100)",
		"NoiseGateRelease": "integer(default=50, min=0, max=500)",
		"BassBoost": "boolean(default=False)",
		"BassBoostGain": "integer(default=3, min=0, max=12)",
		"BassBoostCutoff": "integer(default=200, min=50, max=500)",
	}


def registerUnspokenConfigSpec() -> None:
	"""Publish the [unspoken] section spec to NVDA as early as possible.

	NVDA's AggregatedSection remembers a section it could not find by caching the
	KeyError itself, and only a profile switch ever clears that cache. Registering
	the spec later - which is what UnspokenPlayer.__init__ used to do on its own -
	is therefore useless as soon as anything has already tried, and failed, to read
	config.conf["unspoken"]: every later read keeps raising, and that is exactly
	what crashed the settings dialog. Running this at import time happens before
	any such read (handler imports this module well before configure() runs), so
	the poisoned cache entry can never be created in the first place.
	"""
	try:
		if config.conf is None:
			return
		# A copy, so configobj validation cannot mutate the shared constant.
		config.conf.spec["unspoken"] = dict(unspoken_config_defaults)
	except Exception:
		log.debug("AudioThemes: swallowed Exception in registerUnspokenConfigSpec")


registerUnspokenConfigSpec()


def _say_all_is_running() -> bool:
    """Say All really running (a crashed Say All no longer counts)."""
    try:
        _at_utils = _utils_module
        return _at_utils.say_all_running()
    except Exception:
        try:
            from speech.sayAll import SayAllHandler
            return SayAllHandler.isRunning()
        except Exception:
            return False


class PreviewHold:
	"""Keeps navigation sounds out of the way while a sound preview plays.

	The preview and the theme sounds share one wave player, and playing a
	theme sound stops whatever that player is playing.  So a preview started
	from the theme editor was cut off as soon as the user moved the selection:
	the list item's own sound replaced it.  While a preview is playing the
	theme sounds are dropped instead; the hold ends when the preview's audio
	is over, or at once when the user leaves the preview.
	"""

	def __init__(self, clock: Any = None) -> None:
		self._clock = clock or time.monotonic
		self._until = 0.0

	def hold(self, seconds: float) -> None:
		"""Keep navigation sounds away for this long; never shortens a hold."""
		try:
			seconds = float(seconds)
		except (TypeError, ValueError):
			return
		until = self._clock() + max(0.0, seconds)
		if until > self._until:
			self._until = until

	def release(self) -> None:
		self._until = 0.0

	def active(self) -> bool:
		if self._until <= 0.0:
			return False
		if self._clock() >= self._until:
			self._until = 0.0
			return False
		return True


#: The playback format, in one place.  Every wave player is opened with these
#: three values, every decoder is resampled to this rate (_process_sound_locked)
#: and every buffer handed to a player is 16-bit interleaved PCM in this format
#: (floats_to_pcm_bytes, _mono_to_stereo_bytes, _downmix_to_mono_bytes and the
#: Steam Audio DLL all produce it).  Anything that needs to know the frame size
#: reads these, so a future change of format is one edit and not a silent
#: mis-scaling in the ducking ramp.
PLAYER_SAMPLE_RATE = 44100
PLAYER_CHANNELS = 2
PLAYER_BYTES_PER_SAMPLE = 2
_PLAYER_BYTES_PER_FRAME = PLAYER_CHANNELS * PLAYER_BYTES_PER_SAMPLE
_PLAYER_BYTES_PER_SECOND = PLAYER_SAMPLE_RATE * _PLAYER_BYTES_PER_FRAME


def _preview_seconds(audio_bytes: Any) -> float:
	"""How long the player will be busy with this audio, plus a small margin."""
	try:
		size = len(audio_bytes)
	except TypeError:
		return 0.5
	return (size / float(_PLAYER_BYTES_PER_SECOND)) + 0.25


#: How many theme sounds may sound at the same time.  One player with a stop()
#: before every play meant a second sound always cut the first: two role sounds
#: that belong together (a list item and its state, two quick navigations) came
#: out as one clipped sound, and the user heard it as a stutter.  Two lanes, and
#: a third sound stops the oldest of them - which is what a listener expects.
ROLE_SOUND_LANES = 2


class UnspokenPlayer:
	def __init__(self, *args: Any, **kwargs: Any) -> None:
		super(UnspokenPlayer, self).__init__(*args, **kwargs)
		# Re-assert the schema; idempotent, and it keeps a player created later
		# working even if something replaced the spec in the meantime.
		registerUnspokenConfigSpec()
		log.debug("Initializing Steam Audio")
		# A missing or unusable steam_audio.dll must cost the 3D features only, not
		# every theme sound.  get_steam_audio() raises when no candidate path could
		# be loaded (no x86 build ships, an antivirus may quarantine the DLL, an
		# interrupted extraction leaves it truncated), and that used to escape the
		# fallback below and kill the whole player.
		try:
			self.steam_audio = steam_audio.get_steam_audio()
		except Exception as e:
			log.warning(f"Steam Audio unavailable ({e}). Theme sounds will play in plain stereo.")
			self.steam_audio = None
		self.steam_audio_active = self.steam_audio is not None
		try:
			if self.steam_audio_active and not self.steam_audio.initialize():
				log.warning("Steam Audio initialization returned False. Falling back to simple stereo.")
				self.steam_audio_active = False
		except Exception as e:
			log.warning(f"Failed to initialize Steam Audio: {e}. Falling back to simple stereo.")
			self.steam_audio_active = False

		# Configure reverb settings
		if self.steam_audio_active:
			try:
				unspoken_cfg = config.conf["unspoken"]
				self.steam_audio.set_reverb_settings(
					room_size=unspoken_cfg["RoomSize"] / 100.0,
					damping=unspoken_cfg["Damping"] / 100.0,
					wet_level=unspoken_cfg["WetLevel"] / 100.0,
					dry_level=unspoken_cfg["DryLevel"] / 100.0,
					width=unspoken_cfg["Width"] / 100.0,
				)
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken.__init__")

		try:
			self.create_wave_player()
		except Exception:
			# Invisible at NVDA's default INFO level before: the addon would
			# then stay loaded with self.wave_player missing and every theme
			# sound silently dropped until the next configure().
			log.error(
				"AudioThemes: could not create the audio players - "
				"theme sounds will stay silent until they are recreated",
				exc_info=True,
			)
		self._last_played_object: dict[str, Any] | None = None
		self._last_played_time: float = 0.0
		self._preview_hold = PreviewHold()
		self._last_played_lock = threading.Lock()
		self._last_navigator_object = None

		self._audio_queue: queue.Queue[Any] = queue.Queue(maxsize=32)
		self._generation = 0
		self._generation_lock = threading.Lock()
		self._play_cache: OrderedDict[Any, Any] = OrderedDict()
		self._play_cache_lock = threading.Lock()
		self._play_file_cache: OrderedDict[Any, Any] = OrderedDict()
		self._cache_lock = threading.Lock()
		self._last_typing_time = 0.0
		self._cached_config: dict[str, Any] = {}  # overwritten by handler.configure()
		# Processing config defaults; overwritten by handler.configure()
		self._trim_silence = False
		self._trim_silence_threshold = 0.01
		self._smart_volume = False
		self._smooth_envelope = False
		self._noise_gate = False
		self._noise_gate_threshold = 0.02
		self._noise_gate_attack = 5
		self._noise_gate_release = 50
		self._bass_boost = False
		self._bass_boost_gain = 3.0
		self._bass_boost_cutoff = 200.0
		self._terminated = False
		# --- Playback health / self-repair state -------------------------
		# The audio worker talks to a native WASAPI device from a background
		# thread.  If feed() starts failing (device hiccup, driver restart) or
		# the players were never created, nothing used to repair them: theme
		# sounds vanished with only an invisible log.debug line.  These fields
		# let the main thread notice and rebuild the players, and let
		# check_playback_health() report a genuine stall visibly.
		self._playback_guard = threading.Lock()
		self._feeding = False
		self._repairing = False
		self._feed_failed = False
		self._last_repair_time = 0.0
		self._last_request_time = 0.0
		self._last_queue_time = 0.0
		self._last_fed_time = 0.0
		self._last_gate = ""
		self._last_health_warn = 0.0
		self._audio_worker_thread = threading.Thread(target=self._audio_worker, daemon=True)
		self._audio_worker_thread.start()

		# these are in degrees.
		self._display_width = 180.0
		self._display_height_min = -40.0
		self._display_height_magnitude = 50.0
		synthChanged.register(self.on_synthChanged)
		self.audio3d = True
		self.use_in_say_all = True
		self.speak_roles = False
		self.use_synth_volume = True
		self.volume = 100
		try:
			unspoken_cfg = config.conf["unspoken"]
			self._reverb = unspoken_cfg["Reverb"]
			self._room_size = unspoken_cfg["RoomSize"]
			self._damping = unspoken_cfg["Damping"]
			self._wet_level = unspoken_cfg["WetLevel"]
			self._dry_level = unspoken_cfg["DryLevel"]
			self._width = unspoken_cfg["Width"]
		except Exception:
			self._reverb = 0
			self._room_size = 100
			self._damping = 0
			self._wet_level = 0
			self._dry_level = 30
			self._width = 100

	def _audio_worker(self) -> None:
		"""Persistent worker thread for playing audio data without spawning new threads."""
		while True:
			task = self._audio_queue.get()
			if task is None:
				self._audio_queue.task_done()
				break
				
			player, data, generation, lane, duration, duck_category = task
			with self._generation_lock:
				if generation != self._generation:
					self._audio_queue.task_done()
					continue
			# Claim the right to touch the native player.  The main thread only
			# ever rebuilds a player while _repairing is set, so a player is
			# never closed underneath feed() (and vice versa).
			with self._playback_guard:
				if self._repairing:
					self._audio_queue.task_done()
					continue
				self._feeding = True
			try:
				if duck_category is not None:
					# The level is decided here, at the moment the sound plays, and
					# not when the buffer was cached (see _compute_volume).
					gain = self._ducking_gain(duck_category)
					if gain < 1.0:
						data = apply_gain_with_fade(data, gain)
				if lane is not None:
					# The lane is busy from the moment the sound really starts,
					# not from the moment play() queued it.  The estimate used to
					# be taken on the main thread, so a worker that was behind by
					# one sound left every lane marked free while it was still
					# playing - and the next sound stopped it halfway.
					with self._lane_lock:
						if 0 <= lane < len(self._lane_busy_until):
							self._lane_busy_until[lane] = time.monotonic() + duration
				player.feed(data)
				self._last_fed_time = time.monotonic()
			except Exception as e:
				# WARNING (visible at NVDA's default INFO level) because this is
				# exactly the "sound requested, nothing comes out" case.
				log.warning(
					f"AudioThemes: audio feed failed ({e}); the audio device "
					f"players will be rebuilt before the next sound",
					exc_info=True,
				)
				with self._playback_guard:
					self._feed_failed = True
			finally:
				with self._playback_guard:
					self._feeding = False
			self._audio_queue.task_done()

	@property
	def reverb(self) -> float:
		return self._reverb

	@reverb.setter
	def reverb(self, value: float) -> None:
		if self._reverb != value:
			self._reverb = value
			self._update_reverb_settings()

	@property
	def room_size(self) -> float:
		return self._room_size

	@room_size.setter
	def room_size(self, value: float) -> None:
		if self._room_size != value:
			self._room_size = value
			self._update_reverb_settings()

	@property
	def damping(self) -> float:
		return self._damping

	@damping.setter
	def damping(self, value: float) -> None:
		if self._damping != value:
			self._damping = value
			self._update_reverb_settings()

	@property
	def wet_level(self) -> float:
		return self._wet_level

	@wet_level.setter
	def wet_level(self, value: float) -> None:
		if self._wet_level != value:
			self._wet_level = value
			self._update_reverb_settings()

	@property
	def dry_level(self) -> float:
		return self._dry_level

	@dry_level.setter
	def dry_level(self, value: float) -> None:
		if self._dry_level != value:
			self._dry_level = value
			self._update_reverb_settings()

	@property
	def width(self) -> float:
		return self._width

	@width.setter
	def width(self, value: float) -> None:
		if self._width != value:
			self._width = value
			self._update_reverb_settings()

	def _update_reverb_settings(self) -> None:
		if not getattr(self, 'steam_audio_active', False):
			return
		self.steam_audio.set_reverb_settings(
			room_size=self._room_size / 100.0,
			damping=self._damping / 100.0,
			wet_level=self._wet_level / 100.0,
			dry_level=self._dry_level / 100.0,
			width=self._width / 100.0,
		)

	def _configured_output_device(self) -> Any:
		"""The output device NVDA is set to right now, or None for the default."""
		try:
			return config.conf["speech"].get("outputDevice") or config.conf["audio"].get("outputDevice", None)
		except Exception:
			log.debug("AudioThemes: could not read the output device", exc_info=True)
			return None

	def _retire_players(self) -> None:
		"""Stop and close the players being replaced, in that order.

		Stopping first means nothing is cut mid-sound by a close; closing after
		means the native handles do not leak.  Called only from the main thread
		while the audio worker is held out by _repairing.
		"""
		retired: list[Any] = []
		for _name in ("wave_player", "typing_players", "_lane_players"):
			players = getattr(self, _name, None)
			if not players:
				continue
			if not isinstance(players, (list, tuple)):
				players = [players]
			retired.extend(players)
		for player in retired:
			try:
				player.stop()
			except Exception:
				log.debug("AudioThemes: could not stop a retiring player", exc_info=True)
		for player in retired:
			try:
				player.close()
			except Exception:
				log.debug("AudioThemes: could not close a retiring player", exc_info=True)

	def check_output_device(self) -> bool:
		"""Rebuild the players when the user changed NVDA's output device.

		The device used to be read once, when the player was created, so a user
		who switched device mid-session kept hearing the old one until NVDA was
		restarted.  Returns True when the players were rebuilt.
		"""
		current = self._configured_output_device()
		if current == getattr(self, "_output_device", current):
			return False
		now = time.monotonic()
		if now - getattr(self, "_last_device_check", 0.0) < 1.0:
			return False
		self._last_device_check = now
		log.info(
			"AudioThemes: the output device changed (%r -> %r); rebuilding the players"
			% (getattr(self, "_output_device", None), current)
		)
		# Hand over to the path that already knows how to rebuild safely: it
		# waits until the audio worker is not inside feed(), stops and closes
		# the old players, and only then creates the new ones.
		try:
			with self._generation_lock:
				# Anything already queued was for the old device.
				self._generation += 1
			with self._playback_guard:
				self._feed_failed = True
				self._last_repair_time = 0.0
			self._repair_player_if_needed()
		except Exception:
			log.warning("AudioThemes: could not rebuild the players after a device change", exc_info=True)
			return False
		return True

	def create_wave_player(self) -> None:
		outputDevice = config.conf["speech"].get("outputDevice") or config.conf["audio"].get("outputDevice", None)
		self._output_device = outputDevice
		self.wave_player = nvwave.WavePlayer(
			channels=PLAYER_CHANNELS,
			samplesPerSec=PLAYER_SAMPLE_RATE,
			bitsPerSample=PLAYER_BYTES_PER_SAMPLE * 8,
			outputDevice=outputDevice,
		)
		self.typing_players = [
			nvwave.WavePlayer(
				channels=PLAYER_CHANNELS,
				samplesPerSec=PLAYER_SAMPLE_RATE,
				bitsPerSample=PLAYER_BYTES_PER_SAMPLE * 8,
				outputDevice=outputDevice,
			) for _ in range(5)
		]
		# The extra lanes: same format as the main player, same rule about
		# leading-silence trimming, created once and reused.
		self._lane_players = [
			nvwave.WavePlayer(
				channels=PLAYER_CHANNELS,
				samplesPerSec=PLAYER_SAMPLE_RATE,
				bitsPerSample=PLAYER_BYTES_PER_SAMPLE * 8,
				outputDevice=outputDevice,
			)
			for _lane in range(max(0, ROLE_SOUND_LANES - 1))
		]
		self._lane_busy_until = [0.0] * ROLE_SOUND_LANES
		self._lane_lock = threading.Lock()
		# What every one of these players was opened on, so a later change of the
		# configured device can be noticed (see refresh_output_device).
		self._output_device = outputDevice
		self._typing_player_index = 0
		self._typing_player_lock = threading.Lock()
		# NVDA's WavePlayer defaults to purpose=SPEECH, which arms
		# leading-silence trimming.  NVDA documents that trimming "is by default
		# enabled for speech audio, and disabled for non-speech audio", and it is
		# toggled from NVDA's own speech events (_onPreSpeak).  So unrelated
		# speech could arm/disarm trimming on these effect players and swallow
		# whole sounds - intermittently, during ordinary navigation, and only for
		# theme sounds (PP/beeper/browsernav players use purpose=SOUNDS and are
		# unaffected).  These are effect players: never trim them.  purpose=SOUNDS
		# is deliberately NOT used instead, because that would also apply NVDA's
		# soundVolume (currently 10) to theme sounds.
		for _p in list(self.typing_players) + [self.wave_player] + list(
			getattr(self, "_lane_players", [])
		):
			try:
				_p.enableTrimmingLeadingSilence(False)
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken.create_wave_player")

	# Gates that suppress a sound on purpose.  check_playback_health() stays
	# quiet for these; any other recorded gate means a sound was wanted but
	# dropped.
	#: Gates that mean "this silence is the design", so the health check must
	#: not report them as a stall: no sound was wanted in the first place.
	_DESIGN_GATES = frozenset({
		"themes-disabled", "no-sounds", "say-all", "app-disabled",
		"typing-fast", "preview",
	})

	#: The gate for "this theme has no file for this role".  It is a fact about
	#: the theme, not about the audio device: the shipped Default theme has no
	#: sound for 27 roles, and every one of them used to be reported as "sounds
	#: are requested but none reached the audio device".  It keeps the check
	#: quiet only while the device is demonstrably healthy - a missing player or
	#: a failed feed is still reported, because a lost device is the one thing
	#: this check exists to catch.
	_THEME_HAS_NO_SOUND = "missing-sound"

	def _repair_player_if_needed(self) -> None:
		"""Rebuild the wave players after a failed feed(), or if they are missing.

		Called from the main thread just before queueing a sound.  It never
		runs while the audio worker is inside feed(), so the native player is
		never closed underneath it.  Throttled to one attempt per few seconds.
		"""
		try:
			if self._terminated:
				return
			with self._playback_guard:
				missing = (
					getattr(self, "wave_player", None) is None
					or getattr(self, "typing_players", None) is None
				)
				if not missing and not self._feed_failed:
					return
				if self._feeding:
					return
				now = time.monotonic()
				if now - self._last_repair_time < 5.0:
					return
				self._last_repair_time = now
				self._feed_failed = False
				self._repairing = True
			try:
				self._retire_players()
				self.create_wave_player()
				log.warning(
					"AudioThemes: rebuilt the audio device players after a "
					"playback failure - theme sounds resume"
				)
			except Exception:
				log.error(
					"AudioThemes: failed to rebuild the audio device players; "
					"theme sounds will stay silent",
					exc_info=True,
				)
				with self._playback_guard:
					self._feed_failed = True
			finally:
				with self._playback_guard:
					self._repairing = False
		except Exception:
			log.debug("AudioThemes: swallowed Exception in unspoken._repair_player_if_needed")

	def check_playback_health(self) -> None:
		"""Report a genuine playback stall in one throttled WARNING line.

		Every silent-return path in this addon used to log at DEBUG/DEBUGWARNING,
		which NVDA hides at its default INFO level - that is why "all theme
		sounds went silent" could never be diagnosed.  This fires only when sounds
		are actively being requested, none has been queued for a while, and we
		are not sitting in a designed suppression gate.
		"""
		try:
			if self._terminated:
				return
			now = time.monotonic()
			with self._playback_guard:
				feeding = self._feeding
				feed_failed = self._feed_failed
				repairing = self._repairing
			player_missing = getattr(self, "wave_player", None) is None
			# The device is gone when there is no player to feed or the last
			# feed failed.  A role the theme has no sound for says nothing about
			# either, so it must not be able to hide them.
			device_lost = player_missing or feed_failed
			if self._last_gate in self._DESIGN_GATES:
				return
			# Nothing has been asked for in the last few seconds, so the silence
			# is not about the device.
			if now - self._last_request_time > 3.0:
				return
			if self._last_gate == self._THEME_HAS_NO_SOUND and not device_lost:
				return
			if not device_lost:
				if self._last_queue_time and (now - self._last_queue_time) < 10.0:
					return
			if now - self._last_health_warn < 30.0:
				return
			self._last_health_warn = now
			try:
				from speech.sayAll import SayAllHandler
				say_all = SayAllHandler.isRunning()
			except Exception:
				say_all = False
			log.warning(
				"AudioThemes: sounds are requested but none reached the audio device "
				f"(last gate={self._last_gate!r}, queued={self._audio_queue.qsize()}, "
				f"player={'ok' if getattr(self, 'wave_player', None) else 'missing'}, "
				f"feeding={feeding}, feed_failed={feed_failed}, repairing={repairing}, "
				f"sayAllRunning={say_all})"
			)
		except Exception:
			log.debug("AudioThemes: swallowed Exception in unspoken.check_playback_health")

	def prepare_sound(self, sound: Any) -> None:
		"""Decode and process a sound now, so its first play is cheap.

		Called from the handler's prefetch thread.  The resampler and the optional
		processing filters are pure Python and cost up to 0.3 s for one sound
		(48 kHz to 44.1 kHz), which must not happen on the play path or on NVDA's
		main thread.
		"""
		try:
			if isinstance(sound, dict):
				self._ensure_processed(sound)
		except Exception:
			log.debug("AudioThemes: swallowed Exception in unspoken.prepare_sound")

	def _limit_with_peak(
		self, samples: array[float], peak: float
	) -> array[float]:
		"""Scale a buffer that the cached peak says is past full scale.

		Identical to _limit_peak(samples) whenever ``peak`` really is the
		buffer's largest absolute sample - same factor, same waveform - but it
		skips the two full scans that _limit_peak needs to find it.
		"""
		if peak <= 1.0:
			return samples
		factor = 1.0 / peak
		return array('f', [s * factor for s in samples])

	def _source_peak(self, sound_data: dict[str, Any]) -> float:
		"""The largest absolute sample of a processed sound, measured once.

		_limit_peak() rescans the whole buffer on every cache miss only to learn
		whether the volume pushed it past full scale.  The processed buffer does
		not change between plays and the only thing applied on top is a positive
		gain, so its peak is measured once and multiplied instead: a sound that
		stays under full scale at the current volume then costs no scan at all.
		"""
		peak = sound_data.get("_peak")
		if peak is None:
			samples = sound_data.get("data")
			try:
				peak = max(max(samples), -min(samples)) if samples else 0.0
			except (TypeError, ValueError):
				peak = 0.0
			sound_data["_peak"] = peak
		if peak != peak:
			# A NaN sample: _limit_peak() already turns such a buffer into
			# silence, so leave that decision to it rather than skip it.
			return float("inf")
		return peak

	def _ensure_processed(self, sound_data: dict[str, Any]) -> dict[str, Any]:
		if sound_data.get("_processed"):
			return sound_data
		# One lock per sound: the prefetch thread may be processing this sound
		# when a play arrives for it.  The second caller waits for the result
		# instead of processing (and allocating) the same samples twice.
		#
		# The lock is created with the sound dict itself, never here: a
		# check-then-set let both threads build their own and both process the
		# same buffer.  A dict built elsewhere falls back to one shared lock.
		lock = sound_data.get("_lock") or _processing_lock
		with lock:
			if sound_data.get("_processed"):
				return sound_data
			return self._process_sound_locked(sound_data)

	def _process_sound_locked(self, sound_data: dict[str, Any]) -> dict[str, Any]:
		_audio_filters = audio_filters
		float_samples = sound_data.get("raw_data")
		if float_samples is None:
			# Nothing was decoded for this sound (play() refuses those), so
			# there is no buffer to process and no "data" key to build.
			return sound_data
		sample_rate = sound_data["sample_rate"]
		channels = sound_data.get("channels", 1)
		# Convert to the fixed 44100 Hz playback rate once (cached afterwards).
		if sample_rate != PLAYER_SAMPLE_RATE:
			float_samples = resample_audio(
				float_samples, sample_rate, PLAYER_SAMPLE_RATE, channels
			)
			sample_rate = PLAYER_SAMPLE_RATE
			sound_data["sample_rate"] = 44100
		if self._trim_silence:
			float_samples = trim_silence_array(float_samples, threshold=self._trim_silence_threshold)
		if not float_samples:
			float_samples = array('f', [0.0]) * 1024
		if self._smart_volume:
			if float_samples:
				peak = max((abs(s) for s in float_samples), default=0.0)
				if peak > 0.01:
					target_peak = 0.8
					ratio = target_peak / peak
					float_samples = array('f', [s * ratio for s in float_samples])
		if self._smooth_envelope:
			fade_samples = int(sample_rate * 0.01)
			num_samples = len(float_samples)
			fade_samples = min(fade_samples, num_samples // 2)
			for i in range(fade_samples):
				multiplier = i / float(fade_samples)
				float_samples[i] *= multiplier
				float_samples[num_samples - 1 - i] *= multiplier
		if self._noise_gate:
			float_samples = array('f', _audio_filters.apply_noise_gate(
				float_samples, threshold=self._noise_gate_threshold,
				attack_ms=self._noise_gate_attack, release_ms=self._noise_gate_release,
				sample_rate=sample_rate))
		if self._bass_boost:
			float_samples = array('f', _audio_filters.apply_bass_boost(
				float_samples, gain_db=self._bass_boost_gain,
				cutoff_hz=self._bass_boost_cutoff, sample_rate=sample_rate,
				channels=channels))
		# Frame-align the buffer only.  It used to be padded to a multiple of
		# 1024 samples, which appended up to 23 ms of silence to every sound.
		# Steam Audio is the one consumer that wants 1024-sample blocks and it
		# gets that padding where it is used (see play()).
		if channels > 0 and len(float_samples) % channels:
			float_samples.extend(array('f', [0.0]) * (channels - len(float_samples) % channels))
		sound_data["data"] = float_samples
		sound_data.pop("raw_data", None)
		sound_data["_processed"] = True
		return sound_data

	def make_sound_object(self, path: str) -> Any:
		use_cache = self._cached_config.get("AudioCache", True)
		# Fallback: if the file vanished (e.g. converted to another format on
		# startup), use the same filename stem with any supported extension.
		if not os.path.isfile(path):
			_stem, _ext = os.path.splitext(path)
			for _alt_ext in (".wav", ".flac", ".ogg", ".mp3", ".m4a", ".aac", ".opus", ".wma", ".mp2", ".ac3"):
				if _ext.lower() == _alt_ext:
					continue
				_alt = _stem + _alt_ext
				if os.path.isfile(_alt):
					path = _alt
					break
		with sounds_lock:
			if use_cache and path in sounds:
				sound = sounds.pop(path)
				sounds[path] = sound
				return sound

		# Load raw PCM data from native decoders first, then FFmpeg as fallback
		loaded = None
		ext = path.lower().split('.')[-1] if '.' in path else ''

		# Try native decoders first
		if ext == 'ogg':
			try:
				_ogg_vorbis = ogg_vorbis
				loaded = ogg_vorbis.decode_ogg_to_float(path)
			except Exception as e:
				log.error(f"OGG decode failed for {path}: {e}")
		elif ext == 'flac':
			try:
				_flac_decode = flac_decode
				loaded = flac_decode.decode_flac_to_float(path)
			except Exception as e:
				log.error(f"FLAC decode failed for {path}: {e}")
		elif ext == 'mp3':
			try:
				_mp3_decode = mp3_decode
				loaded = mp3_decode.decode_mp3_to_float(path)
			except Exception as e:
				log.error(f"MP3 decode failed for {path}: {e}")
		elif ext == 'wav':
			try:
				_wav_decode = wav_decode
				loaded = wav_decode.decode_wav_to_float(path)
				if loaded is None:
					raise wave.Error("unsupported WAV format")
			except wave.Error:
				log.debug("AudioThemes: swallowed Exception in unspoken.make_sound_object")  # compressed WAV — FFmpeg fallback if enabled
			except Exception as e:
				log.error(f"Failed to load {path}: {e}")

		# A decoder whose library failed to load cannot decode one file better
		# than another, so every file of that format used to come back as "could
		# not be decoded" and the theme went silent with one sentence listing
		# them all.  For that case FFmpeg is tried even when the user has not
		# enabled it: a working binary is the difference between a theme and
		# silence, and a missing one costs nothing.
		native_missing = ext in NATIVE_DECODER_FORMATS and not native_decoder_available(ext)
		if native_missing and ext not in _reported_missing_decoders:
			_reported_missing_decoders.add(ext)
			log.error(
				"AudioThemes: the %s decoder is not available (its library did not "
				"load); files of that format are tried through FFmpeg",
				ext,
			)
		# Fall back to FFmpeg if native decode failed (when enabled, or when the
		# native decoder for this format is not there at all)
		if loaded is None and (
			self._cached_config.get("enable_ffmpeg", False) or native_missing
		):
			try:
				_ffmpeg_utils = ffmpeg_utils
				loaded = ffmpeg_utils.decode_with_ffmpeg(path)
			except Exception as e:
				log.error(f"FFmpeg fallback decode failed for {path}: {e}")

		if loaded is None:
			log.error(f"Failed to decode audio: {path}")
			return None

		float_samples, sample_rate, channels = loaded

		# Normalize channel count: downstream assumes mono (1) or stereo (2).
		if channels > 2:
			_audio_filters = audio_filters
			float_samples, channels = _audio_filters.fold_down_to_mono(float_samples, channels)

		# Store raw float data; optional processing (trim, normalize, etc.)
		# is deferred to first play via _ensure_processed().
		result = {
			"raw_data": float_samples,
			"sample_rate": sample_rate,
			"path": path,
			"channels": channels,
			"_processed": False,
			# Built here so that _ensure_processed never has to create one:
			# two threads racing to create it could each get their own.
			"_lock": threading.Lock(),
		}

		if use_cache:
			with sounds_lock:
				sounds[path] = result
				_trim_sounds_cache(keep=path)
		return result

	def _preview_hold_active(self) -> bool:
		"""True while a preview owns the wave player (see PreviewHold)."""
		hold = getattr(self, "_preview_hold", None)
		if hold is None:
			hold = self._preview_hold = PreviewHold()
		return hold.active()

	def hold_for_preview(self, seconds: float) -> None:
		"""Keep navigation sounds away while a preview plays."""
		self._preview_hold_active()  # make sure the holder exists
		self._preview_hold.hold(seconds)

	def release_preview_hold(self) -> None:
		"""Let navigation sounds through again the moment the preview is left."""
		hold = getattr(self, "_preview_hold", None)
		if hold is not None:
			hold.release()

	def _compute_volume(self, volume_override: float | None = None) -> float:
		if volume_override is not None:
			return clamp(volume_override, 0.0, 1.5)
		_frenzy = _frenzy_module
		if not self.use_synth_volume:
			base_vol = self.volume / 100.0
		else:
			driver = speech.speech.getSynth()
			base_vol = getattr(driver, "volume", 100) / 100.0  # nvda reports as percent.
			base_vol = clamp(base_vol, 0.0, 1.0)
			if self._cached_config.get("HRTF", True):
				base_vol += 0.25
				
		# Ducking is deliberately NOT applied here: this value is baked into the
		# processed buffer and cached, so a sound kept the level it had when it
		# was first played (a sound started before NVDA spoke was never ducked,
		# one started during speech stayed at 30% for its whole length, and every
		# state doubled the cache).  The worker applies the current ducking gain
		# to the buffer it is about to feed (see _ducking_gain).
		return clamp(base_vol, 0.0, 1.5)

	def _ducking_gain(self, category: Any) -> float:
		"""The ducking gain for this category right now (1.0 when not ducking)."""
		if not category:
			return 1.0
		try:
			return float(_frenzy_module.get_ducking_factor(category, self._cached_config))
		except Exception:
			return 1.0

	def _play_audio_data(
		self,
		audio_bytes: bytes,
		player: Any = None,
		lane: Any = None,
		duration: float = 0.0,
		duck_category: Any = None,
	) -> None:
		"""Queue processed audio data for the persistent worker thread."""
		with self._generation_lock:
			gen = self._generation
		try:
			self._audio_queue.put_nowait(
				(
					player or self.wave_player,
					audio_bytes,
					gen,
					lane,
					duration,
					duck_category,
				)
			)
			self._last_queue_time = time.monotonic()
		except queue.Full:
			# The single audio worker cannot keep up (or playback is stalled): the
			# buffer is dropped.  Report it at WARNING so this never stays invisible.
			try:
				_at_utils = _utils_module
				_at_utils.report_dropped_task("AudioThemes audio queue", None, self._audio_queue)
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken._play_audio_data")

	def _choose_lane(self, audio_bytes: bytes) -> Any:
		"""Pick the lane this sound plays on: (index, player, seconds), or None.

		A lane is free once the sound it started has finished.  When both are
		busy the oldest is stopped and reused, so two sounds overlap and the
		third replaces the one that started first.

		``seconds`` is measured on the buffer that is actually fed, so it covers
		the HRTF block padding and any reverb tail the DLL appends to it.  The
		busy mark set here is provisional - it assumes the sound starts now -
		and the audio worker replaces it with the real start time when it feeds
		the buffer (see _audio_worker).
		"""
		players = [self.wave_player] + list(getattr(self, "_lane_players", []) or [])
		busy = getattr(self, "_lane_busy_until", None)
		lock = getattr(self, "_lane_lock", None)
		if not players or busy is None or lock is None or len(players) < 2:
			return None
		try:
			# The playback format: _PLAYER_BYTES_PER_FRAME bytes per frame.
			duration = max(0.05, len(audio_bytes) / float(_PLAYER_BYTES_PER_SECOND))
			now = time.monotonic()
			with lock:
				free = [index for index, until in enumerate(busy) if until <= now]
				if free:
					index = free[0]
				else:
					index = min(range(len(busy)), key=lambda position: busy[position])
					try:
						players[index].stop()
					except Exception:
						log.debug("AudioThemes: could not stop the oldest sound lane")
				busy[index] = now + duration
			return (index, players[index], duration)
		except Exception:
			log.debug("AudioThemes: could not choose a sound lane", exc_info=True)
			return None

	def _dedup_key(self, obj_info: Any) -> Any:
		"""What makes two sound requests the same request.

		The element's identity when the caller has one (the snapshot carries
		``obj_id``), otherwise its name, plus the role: the same element asking
		for the same role twice within 50 ms is one event, while two different
		elements are two sounds however they are named.
		"""
		if not isinstance(obj_info, dict):
			return None
		identity = obj_info.get("obj_id")
		if identity is None:
			identity = obj_info.get("name") or None
		if identity is None:
			return None
		return (identity, obj_info.get("role", 0))

	def play(self, obj_info: dict[str, Any], sound: dict[str, Any]) -> None:
		"""
		Play a sound with optional 3D positioning.
		obj_info is a plain dict with keys: name, role, location, etc.
		No COM objects are accessed here -- everything was pre-extracted.
		"""
		cfg = self._cached_config
		self._last_request_time = time.monotonic()
		# A device change mid-session: rebuild once, then carry on.
		try:
			self.check_output_device()
		except Exception:
			log.debug("AudioThemes: output device check failed", exc_info=True)
		if not cfg.get("enable_audio_themes", True):
			self._last_gate = "themes-disabled"
			return
		if cfg.get("noSounds", False):
			self._last_gate = "no-sounds"
			return
		# The "Speak roles during say all" option (use_in_say_all) mirrors the
		# handler role-speech gates: True keeps announcements during say-all, so
		# it must also KEEP theme sounds. Only a user who explicitly cleared it
		# (False) gets theme sounds muted while say-all is genuinely running.
		is_system = obj_info.get("system_sound") if isinstance(obj_info, dict) else False
		if not is_system and not getattr(self, "use_in_say_all", True) and _say_all_is_running():
			self._last_gate = "say-all"
			return
		self._last_gate = ""
		if self._preview_hold_active():
			# A preview from the theme editor owns the wave player until its
			# audio is over; a navigation sound here would stop it halfway.
			self._last_gate = "preview"
			return

		curtime = time.time()
		# De-duplicate: the same element asking for the same role's sound within
		# 50 ms is one event that fired twice.  The key is the element's identity
		# and its role, not its accessible name: two different elements that share
		# a name (two "OK" buttons, two cells reading "0", a row of identical
		# links) are two sounds, and the old name key silently swallowed the
		# second one whenever the user moved faster than 50 ms.
		is_progress = "progress_angle" in obj_info if isinstance(obj_info, dict) else False
		dedup_key = self._dedup_key(obj_info)
		with self._last_played_lock:
			if (
				not is_progress
				and self._last_played_object is not None
				and dedup_key is not None
				and dedup_key == getattr(self, "_last_played_key", None)
				and (curtime - self._last_played_time < 0.05)
			):
				return
			self._last_played_key = dedup_key
			self._last_played_object = obj_info
			self._last_played_time = curtime
		obj_location = obj_info.get("location") if isinstance(obj_info, dict) else None
		desktop_loc = obj_info.get("desktop_location") if isinstance(obj_info, dict) else None
		force_3d = obj_info.get("force_3d", False) if isinstance(obj_info, dict) else False
		if self.audio3d or force_3d:
			# Get coordinate bounds of desktop from pre-extracted snapshot.
			# This avoids a COM call on the worker thread.
			if desktop_loc:
				desktop_max_x = desktop_loc[2]
				desktop_max_y = desktop_loc[3]
			else:
				# Fallback: assume Full HD if desktop location unavailable.
				desktop_max_x = 1920
				desktop_max_y = 1080
			# Get location of the object.
			if obj_location is not None:
				# Object has a location. Get its center.
				obj_x = obj_location[0] + (obj_location[2] / 2.0)
				obj_y = obj_location[1] + (obj_location[3] / 2.0)
			else:
				# Objects without location are assumed in the center of the screen.
				obj_x = desktop_max_x / 2.0
				obj_y = desktop_max_y / 2.0
			# Scale object position to audio display.
			angle_x = (
				(obj_x - desktop_max_x / 2.0) / desktop_max_x
			) * self._display_width
			# angle_y is a bit more involved.
			percent = (desktop_max_y - obj_y) / desktop_max_y
			angle_y = (
				self._display_height_magnitude * percent + self._display_height_min
			)
			# clamp these to Libaudioverse's internal ranges.
			angle_x = clamp(angle_x, -90.0, 90.0)
			angle_y = clamp(angle_y, -90.0, 90.0)
			
			if "progress_angle" in obj_info:
				angle_x = obj_info["progress_angle"]
				angle_y = 0.0
			elif cfg.get("SmoothPanning", False) and hasattr(self, '_last_angle_x'):
				dx = abs(angle_x - self._last_angle_x)
				dy = abs(angle_y - self._last_angle_y)
				if max(dx, dy) < 30.0:
					angle_x = (angle_x + self._last_angle_x) * 0.5
					angle_y = (angle_y + self._last_angle_y) * 0.5

			self._last_angle_x: float = angle_x
			self._last_angle_y: float = angle_y
		else:
			angle_x = 0
			angle_y = 0

		# Cache output mode once for this call
		out_mode = cfg.get("output_mode", "stereo")
		# 3D audio overrides mono mode — spatialization requires stereo output
		is_mono = out_mode == "mono" and not force_3d and not self.audio3d
		if is_mono:
			angle_x = 0
			angle_y = 0
			
		# Process audio with Steam Audio
		sound_data: dict[str, Any] = sound
		# Adjust volume
		volume_override = obj_info.get("volume_override") if isinstance(obj_info, dict) else None
		volume = self._compute_volume(volume_override=volume_override)
		# A volume override (system status sounds) was never ducked, and it still
		# is not: no category means the worker leaves the buffer alone.
		duck_category = None if volume_override is not None else "theme_sounds"
		
		# Pitch shifting based on progress (up to 2x pitch/speed at 100%)
		pitch_factor: float = 1.0
		if "progress_percent" in obj_info:
			enable_pitch = obj_info.get("progress_pitch_shift", True)
			if enable_pitch:
				percent = clamp(obj_info["progress_percent"], 0.0, 1.0)
				pitch_factor = 1.0 + percent

		reverb_on = cfg.get("UnspokenReverb", False)

		if not isinstance(sound, dict) or "path" not in sound:
			return
		# Decode now if this sound is still lazy.  A theme is scanned without
		# decoding (see handler._LazySound), so its dict holds only the path
		# until something reads it.  The emptiness check below used to run
		# first: it asked for "raw_data", which is absent before decoding, and
		# then for "data", which materialising does not produce (processing is
		# deferred to _ensure_processed).  The first play of every sound that
		# had not been decoded yet therefore returned here in silence - no
		# audio, and no gate recorded, so nothing in the log said why.  Reading
		# the sound is what decodes it, so read it before asking whether it is
		# empty.
		materialise = getattr(sound, "materialise", None)
		if materialise is not None:
			try:
				materialise()
			except Exception:
				log.debug(
					"AudioThemes: could not decode a lazy sound before playing it",
					exc_info=True,
				)
		# A theme sound whose file the decoder refused carries its path and
		# nothing else.  Playing it used to raise KeyError("raw_data") out of
		# every navigation event; there is simply nothing to play.
		if "raw_data" not in sound and not sound.get("data"):
			return

		# Use an LRU cache for processed audio to reduce Steam Audio overhead.
		# Include the 3D state: it changes is_mono (mono output mode is bypassed
		# when 3D audio is active), so toggling audio3d must invalidate entries.
		cache_key = (
			sound.get("path"),
			round(angle_x, 1),
			round(angle_y, 1),
			round(volume, 2),
			reverb_on,
			round(pitch_factor, 2),
			out_mode,
			bool(self.audio3d or force_3d)
		)
		
		final_audio = None
		with self._play_cache_lock:
			if cache_key in self._play_cache:
				final_audio = self._play_cache[cache_key]
				self._play_cache.move_to_end(cache_key)

		if final_audio is None:
			# Decoding, processing and encoding are the expensive part of a play
			# on a cache miss, and they run on whatever thread asked for the
			# sound.  Timed so the diagnostic report can name them instead of
			# leaving a stall as "during unknown".
			_t_process = _diagnostics_module.now_ms() if _diagnostics_module is not None else 0.0
			sound_data = self._ensure_processed(sound_data)
			audio_data = sound_data["data"]
			if pitch_factor != 1.0:
				audio_data = pitch_shift(audio_data, pitch_factor)
			adjusted_audio = _apply_volume(audio_data, volume)

			# Determine if HRTF repositioning is needed (only for non-centered angles).
			# Reverb alone never forces repositioning, so stereo separation is preserved.
			channels = sound_data.get("channels", 1)
			is_centered = (angle_x == 0 and angle_y == 0)
			needs_hrtf = (self.audio3d or force_3d) and not is_centered and self.steam_audio_active
			reverb_ok = bool(reverb_on) and self.steam_audio_active

			# Downmix stereo to mono only for HRTF positioning or mono output mode
			if channels == 2 and (needs_hrtf or is_mono):
				n = len(adjusted_audio) // 2
				adjusted_audio = array('f', ((adjusted_audio[i * 2] + adjusted_audio[i * 2 + 1]) * 0.5 for i in range(n)))
				channels = 1

			if needs_hrtf:
				# The DLL converts to 16 bit itself, and the non-HRTF paths below all
				# go through _limit_peak first.  Doing it here too stops a boosted
				# sound (volume above 100%, plus the 0.25 the HRTF option adds) from
				# being clipped sample by sample inside the DLL.
				#
				# The peak of the processed buffer is measured once and cached,
				# so the usual case (nothing to scale) costs nothing instead of a
				# full rescan on every cache miss.  A pitch shift interpolates,
				# which can only lower the peak, so the buffer is rescanned then
				# to keep the factor exactly the one _limit_peak would pick.
				peak = self._source_peak(sound_data) * volume
				if peak > 1.0:
					if pitch_factor == 1.0:
						adjusted_audio = self._limit_with_peak(adjusted_audio, peak)
					else:
						adjusted_audio = _limit_peak(adjusted_audio)
				# Steam Audio works in 1024-sample blocks.
				padding = (-len(adjusted_audio)) % 1024
				padded_audio = adjusted_audio
				if padding:
					padded_audio = adjusted_audio + array('f', [0.0]) * padding
				# Reposition the sound at the given angle, then add reverb if enabled
				processed_audio = self.steam_audio.process_sound(
					padded_audio, angle_x, angle_y
				)
				if not processed_audio:
					# The DLL refused this buffer (a mutex timeout, a device error,
					# an instance another player cleaned up).  Play the sound in plain
					# stereo: a navigation sound that vanishes is worse than one that
					# is not positioned.
					log.debug("AudioThemes: Steam Audio refused the sound; playing it in stereo")
					final_audio = _mono_to_stereo_bytes(adjusted_audio)
				else:
					final_audio = processed_audio
					if reverb_ok:
						reverb_audio = self.steam_audio.apply_reverb(processed_audio)
						if reverb_audio:
							final_audio = reverb_audio
			elif reverb_ok:
				# Centered sound with reverb: add reverb directly to the stereo PCM,
				# preserving the original channel separation.
				if channels == 2:
					stereo_pcm = floats_to_pcm_bytes(adjusted_audio)
				else:
					stereo_pcm = _mono_to_stereo_bytes(adjusted_audio)
				reverb_audio = self.steam_audio.apply_reverb(stereo_pcm)
				final_audio = reverb_audio if reverb_audio else stereo_pcm
			else:
				# No HRTF, no reverb: keep original stereo or duplicate mono to L/R
				if channels == 2:
					final_audio = floats_to_pcm_bytes(adjusted_audio)
				else:
					final_audio = _mono_to_stereo_bytes(adjusted_audio)

			# Mono output mode applies to the sound FILE (dry signal) only:
			# the dry signal was already centered above. Do NOT downmix the
			# reverbed output -- reverb must stay stereo.
			if is_mono and final_audio and not reverb_ok:
				final_audio = _downmix_to_mono_bytes(final_audio)

			with self._play_cache_lock:
				self._play_cache[cache_key] = final_audio
				_trim_play_cache(self._play_cache)
			if _diagnostics_module is not None:
				_diagnostics_module.record(
					"play: decode+process+encode",
					_diagnostics_module.now_ms() - _t_process,
					warn=False,
				)

		# Play the final audio
		self._repair_player_if_needed()
		if getattr(self, "wave_player", None) is None:
			# Nothing to feed.  check_playback_health() reports the stall.
			self._last_gate = "no-player"
			return
		_t_feed = _diagnostics_module.now_ms() if _diagnostics_module is not None else 0.0
		lane = self._choose_lane(final_audio)
		if lane is None:
			try:
				self.wave_player.stop()
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken.play")
			self._play_audio_data(final_audio, duck_category=duck_category)
		else:
			index, lane_player, duration = lane
			self._play_audio_data(
				final_audio,
				player=lane_player,
				lane=index,
				duration=duration,
				duck_category=duck_category,
			)
		if _diagnostics_module is not None:
			_diagnostics_module.record(
				"play: hand to the audio worker",
				_diagnostics_module.now_ms() - _t_feed,
				warn=False,
			)



	def play_file(
		self,
		path: str,
		volume: int | None = None,
		audio3d: bool = False,
		ch: Any = None,
		vkCode: int | None = None,
		angle_x: float = 0,
		angle_y: float = 0,
		extended: Any = None,
		preview: bool = False,
		theme_sound: bool = False,
	) -> None:
		"""Play one audio file by path.

		``volume`` marks a typing sound: absolute level, the typing velocity
		modulation, dropped while the user types faster than one key per 40 ms,
		and played on one of the typing players.

		``theme_sound`` marks a theme sound requested by name (the audio beacon,
		end of document, paragraph chime).  It keeps the caller's angle so the
		spatial position reaches Steam Audio, takes its level from the theme
		volume like every other theme sound, and takes a role-sound lane so it
		neither stops the element's own sound nor is stopped by it.  It used to
		be passed a volume, which silently turned it into a typing sound: the
		angle was zeroed (so a beacon had no direction), the velocity multiplier
		moved its level, a keystroke 40 ms earlier dropped it, and it played on a
		typing player.
		"""
		cfg = self._cached_config
		self._last_request_time = time.monotonic()
		self._last_gate = ""
		if not preview and self._preview_hold_active():
			self._last_gate = "preview"
			return
		_frenzy = _frenzy_module
		if volume is not None and not theme_sound:
			# Typing sounds use absolute volume
			base_vol = clamp(volume / 100.0, 0.0, 1.0)
			
			# Dynamic typing velocity simulation
			now = time.monotonic()
			dt = now - self._last_typing_time
			self._last_typing_time = now
			
			# If typing fast (< 150ms per stroke), hit keys slightly harder (up to +20% volume)
			# If typing slow (> 500ms), hit keys softer (up to -10% volume)
			velocity_multiplier = 1.0
			if dt < 0.04:
				# Drop sound if typing faster than 25 strokes/sec to prevent lag
				self._last_gate = "typing-fast"
				return
			elif dt < 0.15:
				velocity_multiplier = 1.2
			elif dt < 0.3:
				velocity_multiplier = 1.05
			elif dt > 0.6:
				velocity_multiplier = 0.9
				
			final_volume = clamp(base_vol * velocity_multiplier, 0.0, 1.0)
			is_typing_sound = True
			
			# Apply Audio Ducking to typing sounds
			try:
				final_volume *= _frenzy.get_ducking_factor("typing_sounds", self._cached_config)
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken.play_file")
		else:
			final_volume = self._compute_volume()
			is_typing_sound = False

		reverb_enabled = cfg.get("UnspokenReverb", False)
		out_mode = cfg.get("output_mode", "stereo")
		# audio3d overrides mono mode — spatialization requires stereo output
		is_mono = out_mode == "mono" and not audio3d
		
		# For non-typing sounds, keep the caller-provided angle values (e.g. beacon).
		# For typing sounds, calculate spatial positioning below or default to center.
		if not is_typing_sound:
			pass
		else:
			angle_x = 0
			angle_y = 0
		if is_typing_sound and not is_mono:
			is_spatial = cfg.get("typing_sounds_spatial", False)
			is_smart = cfg.get("typing_sounds_spatial_smart", False)
			if is_spatial:
				if is_smart and (ch or vkCode is not None):
					if vkCode is not None:
						vk = vkCode
					else:
						cur_tid = ctypes.windll.user32.GetWindowThreadProcessId(  # type: ignore[attr-defined]  # Windows-only: absent from typeshed off Windows
							ctypes.windll.user32.GetForegroundWindow(), 0)  # type: ignore[attr-defined]
						if cur_tid != getattr(self, "_last_kbd_tid", None):
							self._last_kbd_tid = cur_tid
							self._last_kbd_layout = ctypes.windll.user32.GetKeyboardLayout(cur_tid)  # type: ignore[attr-defined]  # Windows-only: absent from typeshed off Windows
						vk = ctypes.windll.user32.VkKeyScanExW(ord(ch), self._last_kbd_layout) & 0xFF  # type: ignore[attr-defined]  # Windows-only: absent from typeshed off Windows
					if extended is not None:
						pos = KEY_POS_MAP.get((vk, extended))
					else:
						pos = None
					if not pos:
						pos = KEY_POS_MAP.get(vk)
					if pos:
						angle_x, angle_y = pos
				else:
					angle_x = random.uniform(-10.0, 10.0)
					
		cache_key = (path, round(final_volume, 2), audio3d, reverb_enabled, is_typing_sound, round(angle_x, 1), round(angle_y, 1), out_mode)

		final_audio = None
		with self._cache_lock:
			if cache_key in self._play_file_cache:
				final_audio = self._play_file_cache[cache_key]
				self._play_file_cache.move_to_end(cache_key)

		if final_audio is not None:
			if is_typing_sound:
				with self._typing_player_lock:
					player = self.typing_players[self._typing_player_index]
					self._typing_player_index = (self._typing_player_index + 1) % len(self.typing_players)
				player.stop()
				self._play_typing_audio(player, final_audio)
			else:
				self._play_theme_or_preview_audio(final_audio, theme_sound)
				if preview:
					self.hold_for_preview(_preview_seconds(final_audio))
			return

		sound = self.make_sound_object(path)
		if not sound:
			return
		sound = self._ensure_processed(sound)
		adjusted_audio = _apply_volume(sound["data"], final_volume)

		# Determine if HRTF repositioning is needed (only for non-centered angles).
		# Reverb alone never forces repositioning, so stereo separation is preserved.
		channels = sound.get("channels", 1)
		is_centered = (angle_x == 0 and angle_y == 0)
		needs_hrtf = (audio3d or (is_typing_sound and not is_mono)) and not is_centered and self.steam_audio_active
		reverb_ok = bool(reverb_enabled) and self.steam_audio_active

		# Downmix stereo to mono only for HRTF positioning or mono output mode
		if channels == 2 and (needs_hrtf or is_mono):
			n = len(adjusted_audio) // 2
			adjusted_audio = array('f', ((adjusted_audio[i * 2] + adjusted_audio[i * 2 + 1]) * 0.5 for i in range(n)))
			channels = 1

		if needs_hrtf:
			# Same two rules as play(): peak-limit before the DLL sees the buffer,
			# and pad to the 1024-sample blocks the DLL is initialized with.  The
			# theme path always did both; this one did neither, so a short typing
			# sound handed the DLL a partial block.
			# No pitch shift here, so the cached peak times the volume is the
			# buffer's exact peak and no rescan is needed.
			peak = self._source_peak(sound) * final_volume
			if peak > 1.0:
				adjusted_audio = self._limit_with_peak(adjusted_audio, peak)
			padding = (-len(adjusted_audio)) % 1024
			padded_audio = adjusted_audio
			if padding:
				padded_audio = adjusted_audio + array('f', [0.0]) * padding
			# Reposition the sound at the given angle, then add reverb if enabled
			processed_audio = self.steam_audio.process_sound(padded_audio, angle_x, angle_y)
			if not processed_audio:
				# Same stereo fallback as play(): never drop the sound outright.
				log.debug("AudioThemes: Steam Audio refused the sound; playing it in stereo")
				final_audio = _mono_to_stereo_bytes(adjusted_audio)
			else:
				final_audio = processed_audio
				if reverb_ok:
					reverb_audio = self.steam_audio.apply_reverb(processed_audio)
					if reverb_audio:
						final_audio = reverb_audio
		elif reverb_ok:
			# Centered sound with reverb: add reverb directly to the stereo PCM,
			# preserving the original channel separation.
			if channels == 2:
				stereo_pcm = floats_to_pcm_bytes(adjusted_audio)
			else:
				stereo_pcm = _mono_to_stereo_bytes(adjusted_audio)
			reverb_audio = self.steam_audio.apply_reverb(stereo_pcm)
			final_audio = reverb_audio if reverb_audio else stereo_pcm
		else:
			# No HRTF, no reverb: keep original stereo or duplicate mono to L/R
			if channels == 2:
				final_audio = floats_to_pcm_bytes(adjusted_audio)
			else:
				final_audio = _mono_to_stereo_bytes(adjusted_audio)

		# Mono output mode applies to the sound FILE (dry signal) only:
		# the dry signal was already centered above. Do NOT downmix the
		# reverbed output -- reverb must stay stereo.
		if is_mono and final_audio and not reverb_ok:
			final_audio = _downmix_to_mono_bytes(final_audio)

		with self._cache_lock:
			self._play_file_cache[cache_key] = final_audio
			_trim_play_file_cache(self._play_file_cache)

		self._repair_player_if_needed()
		if is_typing_sound:
			if not getattr(self, "typing_players", None):
				self._last_gate = "no-player"
				return
			with self._typing_player_lock:
				player = self.typing_players[self._typing_player_index]
				self._typing_player_index = (self._typing_player_index + 1) % len(self.typing_players)
			try:
				player.stop()
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken.play_file")
			self._play_typing_audio(player, final_audio)
		else:
			if getattr(self, "wave_player", None) is None:
				self._last_gate = "no-player"
				return
			self._play_theme_or_preview_audio(final_audio, theme_sound)
			if preview:
				self.hold_for_preview(_preview_seconds(final_audio))

	def _play_theme_or_preview_audio(self, audio_bytes: bytes, theme_sound: bool) -> None:
		"""Play a non-typing file: a theme sound on a lane, a preview on the main player.

		A theme sound requested by name (the audio beacon) is one of the element's
		sounds, so it takes a lane like every other theme sound.  A preview keeps
		the old behaviour and takes the main player, because PreviewHold already
		keeps navigation sounds out of its way (see PreviewHold).
		"""
		lane = self._choose_lane(audio_bytes) if theme_sound else None
		if lane is None:
			try:
				self.wave_player.stop()
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken.play_file")
			self._play_audio_data(audio_bytes, duck_category="theme_sounds")
		else:
			index, lane_player, duration = lane
			self._play_audio_data(
				audio_bytes,
				player=lane_player,
				lane=index,
				duration=duration,
				duck_category="theme_sounds",
			)

	def _play_typing_audio(self, player: Any, audio_bytes: bytes) -> None:
		"""Queue typing audio data for the persistent worker thread"""
		with self._generation_lock:
			gen = self._generation
		try:
			self._audio_queue.put_nowait(
				(player, audio_bytes, gen, None, 0.0, "typing_sounds")
			)
			self._last_queue_time = time.monotonic()
		except queue.Full:
			# Same visibility rule as _play_audio_data: a dropped buffer must
			# never be invisible at NVDA's default INFO log level.
			try:
				_at_utils = _utils_module
				_at_utils.report_dropped_task("AudioThemes audio queue", None, self._audio_queue)
			except Exception:
				log.debug("AudioThemes: swallowed Exception in unspoken._play_typing_audio")

	def terminate(self) -> None:
		# Signal termination FIRST — prevents on_synthChanged from creating new
		# WavePlayers during NVDA shutdown (which triggers the Windows error beep
		# when the audio device is being released).
		self._terminated = True
		# Unregister synthChanged early so it cannot fire during cleanup.
		try:
			synthChanged.unregister(self.on_synthChanged)
		except Exception:
			log.debug("AudioThemes: swallowed Exception in unspoken.terminate")
		# Stop worker thread
		if hasattr(self, "_audio_queue"):
			# Bounded: a worker stalled inside feed() leaves the queue full, and a
			# blocking put() would then hold NVDA's shutdown open forever.  Losing
			# the sentinel only costs the worker's own exit; the thread is a daemon.
			try:
				self._audio_queue.put(None, timeout=0.1)
			except queue.Full:
				log.warning(
					"AudioThemes: audio worker did not drain its queue before shutdown; "
					"closing the players without it"
				)
			if hasattr(self, "_audio_worker_thread"):
				self._audio_worker_thread.join(timeout=1.0)
				
		# Close WavePlayer
		if hasattr(self, "wave_player"):
			try:
				self.wave_player.close()
			except Exception as e:
			    log.error(f"AudioThemes Error: {e}", exc_info=True)
		if getattr(self, "typing_players", None):
			for p in self.typing_players:
				try:
					p.close()
				except Exception as e:
				    log.error(f"AudioThemes Error: {e}", exc_info=True)
		# The extra role-sound lanes hold their own native stream and thread:
		# they were never closed here, so every unload, every synth change and
		# every repair leaked one player for the life of the NVDA process.
		if getattr(self, "_lane_players", None):
			for p in self._lane_players:
				try:
					p.close()
				except Exception as e:
				    log.error(f"AudioThemes Error: {e}", exc_info=True)
		# Cleanup Steam Audio
		if getattr(self, "steam_audio", None) is not None:
			try:
				self.steam_audio.cleanup()
			except Exception as e:
				log.error(f"AudioThemes Error cleaning up Steam Audio: {e}", exc_info=True)

	def refresh_output_device(self) -> bool:
		"""Reopen the players when the configured output device has changed.

		The players are opened once, on the device that was configured when they
		were created, and nothing here used to notice a later change: a
		synthesizer change rebuilds them and a failed feed rebuilds them, but
		switching from speakers to headphones while both devices exist left the
		speech on the new device and every theme sound on the old one.  The
		BrowserNav beeper and quickJump already re-read the device
		(refreshBeeperOutputDevice, refreshQjOutputDevice); this is the same rule
		for the theme player.  Returns True when it reopened the players.
		"""
		if self._terminated:
			return False
		device = self._configured_output_device()
		if device == getattr(self, "_output_device", None):
			return False
		# Wait before claiming the guard: _wait_for_feed_to_finish() takes the
		# same non-reentrant lock (see on_synthChanged, which orders it the same
		# way).  A worker inside feed() must finish before a player is closed.
		fed = self._wait_for_feed_to_finish()
		with self._playback_guard:
			if self._repairing:
				return False
			self._repairing = True
		old_device = getattr(self, "_output_device", None)
		try:
			for _name in ("wave_player", "typing_players", "_lane_players"):
				players = getattr(self, _name, None)
				if not players:
					continue
				if not isinstance(players, (list, tuple)):
					players = [players]
				for _p in players:
					try:
						_p.close()
					except Exception:
						log.debug("AudioThemes: swallowed Exception in unspoken.refresh_output_device")
			self.create_wave_player()
			log.info(
				"AudioThemes: output device changed (%r -> %r); the theme sound "
				"players were reopened" % (old_device, device)
			)
			if not fed:
				log.warning(
					"AudioThemes: a theme sound was still being written to the audio "
					"device when the output device changed; the players were rebuilt anyway"
				)
			return True
		except Exception:
			log.error(
				"AudioThemes: failed to reopen the theme sound players after an "
				"output device change; theme sounds will stay silent",
				exc_info=True,
			)
			return False
		finally:
			with self._playback_guard:
				self._repairing = False

	def _wait_for_feed_to_finish(self, timeout: float = 0.05) -> bool:
		"""Wait (bounded) until the audio worker is out of ``feed()``.

		The main thread may only close or rebuild a wave player while no thread is
		inside ``feed()`` - that is the invariant ``_repair_player_if_needed``
		relies on.  A feed call is a short buffer write, so this normally returns
		on the first check; the timeout only bounds a device that has stalled.
		"""
		deadline = time.monotonic() + max(0.0, timeout)
		while True:
			with self._playback_guard:
				if not self._feeding:
					return True
			if time.monotonic() >= deadline:
				return False
			time.sleep(0.001)

	def on_synthChanged(self, **kwargs: Any) -> None:
		if self._terminated:
			return
		with self._generation_lock:
			self._generation += 1
		try:
			while True:
				self._audio_queue.get_nowait()
				self._audio_queue.task_done()
		except queue.Empty:
			log.debug("AudioThemes: swallowed Exception in unspoken.on_synthChanged")
		# Closing a WavePlayer while the worker is inside feed() is exactly the
		# hazard _repair_player_if_needed avoids by setting _repairing; a synth
		# change closed the same players with no guard at all, so switching voice
		# during a theme sound could close a native player underneath feed().
		fed = self._wait_for_feed_to_finish()
		with self._playback_guard:
			self._repairing = True
		try:
			try:
				self.wave_player.close()
			except Exception as e:
				log.error(f"AudioThemes Error closing wave player: {e}", exc_info=True)
			if getattr(self, "typing_players", None):
				for p in self.typing_players:
					try: p.close()
					except Exception as e:
					    log.error(f"AudioThemes Error: {e}", exc_info=True)
			# Same leak as terminate(): create_wave_player() builds a fresh lane
			# list below, so the old lanes must be closed here or their streams
			# outlive the change.
			if getattr(self, "_lane_players", None):
				for p in self._lane_players:
					try: p.close()
					except Exception as e:
					    log.error(f"AudioThemes Error: {e}", exc_info=True)
		finally:
			with self._playback_guard:
				self._repairing = False
		if not fed:
			log.warning(
				"AudioThemes: a theme sound was still being written to the audio "
				"device when the synthesizer changed; the players were rebuilt anyway"
			)
		if self._terminated:
			return
		try:
			self.create_wave_player()
		except Exception as e:
			log.error(f"AudioThemes Error creating wave player on synth change: {e}", exc_info=True)


