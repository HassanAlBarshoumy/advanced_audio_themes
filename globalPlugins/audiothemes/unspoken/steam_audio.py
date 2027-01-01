"""
Python ctypes binding for Steam Audio DLL
Provides 3D audio positioning, reverb, and 16-bit sample output
"""

from __future__ import annotations

import array
import ctypes
import os
import platform
import threading
from ctypes import c_bool, c_int, c_float, POINTER, byref
from typing import Any

try:
	from logHandler import log
except ImportError:
	import logging as log

# Global mutex for thread-safe DLL access
_steam_audio_mutex = threading.Lock()


# Define ctypes for the DLL functions
class SteamAudio:
	def __init__(self, dll_path: str | None = None) -> None:
		"""Initialize Steam Audio wrapper

		Args:
		    dll_path: Path to steam_audio.dll. If None, looks in addon directory.
		"""
		self.dll: Any = None
		self.initialized = False

		paths_to_try = []
		if dll_path:
			paths_to_try.append(dll_path)
		else:
			addon_dir = os.path.dirname(__file__)
			arch = "x64" if "64" in platform.architecture()[0] else "x86"
			fallback_arch = "x86" if arch == "x64" else "x64"
			lib_name = "steam_audio.dll"
			
			# New paths
			paths_to_try.append(os.path.join(addon_dir, "lib", arch, lib_name))
			paths_to_try.append(os.path.join(addon_dir, "lib", fallback_arch, lib_name))
			# old path
			paths_to_try.append(os.path.join(addon_dir, lib_name))

		for path in paths_to_try:
			if not os.path.exists(path):
				log.debug(f"Steam Audio DLL not found at: {path}")
				continue
			try:
				self.dll = ctypes.CDLL(path)
				self._setup_function_signatures()
				log.debug(f"Steam Audio DLL loaded from: {path}")
				break # success
			except Exception as e:
				log.warning(f"Failed to load Steam Audio DLL from {path}: {e}")
				self.dll = None

		if not self.dll:
			raise FileNotFoundError(f"Steam Audio DLL not found in any of the attempted paths: {paths_to_try}")

	def _setup_function_signatures(self) -> None:
		"""Setup ctypes function signatures for all DLL functions"""

		# bool initialize_steam_audio(int samplingrate, int framesize)
		self.dll.initialize_steam_audio.argtypes = [c_int, c_int]
		self.dll.initialize_steam_audio.restype = c_bool

		# void cleanup_steam_audio()
		self.dll.cleanup_steam_audio.argtypes = []
		self.dll.cleanup_steam_audio.restype = None

		# bool set_reverb_settings(float room_size, float damping, float wet_level, float dry_level, float width)
		self.dll.set_reverb_settings.argtypes = [
			c_float,
			c_float,
			c_float,
			c_float,
			c_float,
		]
		self.dll.set_reverb_settings.restype = c_bool

		# bool process_sound(const float* input_buffer, int input_length, float angle_x, float angle_y, int16_t** output_buffer, int* output_length)
		self.dll.process_sound.argtypes = [
			POINTER(c_float),  # input_buffer
			c_int,  # input_length
			c_float,  # angle_x
			c_float,  # angle_y
			POINTER(POINTER(ctypes.c_int16)),  # output_buffer
			POINTER(c_int),  # output_length
		]
		self.dll.process_sound.restype = c_bool

		# bool apply_reverb(const int16_t* input_buffer, int input_length, int16_t** output_buffer, int* output_length)
		self.dll.apply_reverb.argtypes = [
			POINTER(ctypes.c_int16),  # input_buffer
			c_int,  # input_length
			POINTER(POINTER(ctypes.c_int16)),  # output_buffer
			POINTER(c_int),  # output_length
		]
		self.dll.apply_reverb.restype = c_bool

		# void free_output_sound(int16_t* buffer)
		self.dll.free_output_sound.argtypes = [POINTER(ctypes.c_int16)]
		self.dll.free_output_sound.restype = None

	def initialize(self, sample_rate: int = 44100, frame_size: int = 1024) -> bool:
		"""Initialize Steam Audio with given parameters

		Args:
		    sample_rate: Audio sample rate in Hz (default: 44100)
		    frame_size: Audio frame size in samples (default: 1024)

		Returns:
		    bool: True if initialization successful, False otherwise
		"""
		if self.initialized:
			log.debug("Steam Audio already initialized")
			return True

		with _steam_audio_mutex:
			success = self.dll.initialize_steam_audio(sample_rate, frame_size)
			if success:
				self.initialized = True
				self.sample_rate = sample_rate
				self.frame_size = frame_size
				log.debug(
					f"Steam Audio initialized: {sample_rate}Hz, {frame_size} samples"
				)
			else:
				log.error("Failed to initialize Steam Audio")

		return success

	def cleanup(self) -> None:
		"""Cleanup Steam Audio resources"""
		if self.initialized:
			with _steam_audio_mutex:
				self.dll.cleanup_steam_audio()
				self.initialized = False
			log.debug("Steam Audio cleaned up")

	def set_reverb_settings(
		self,
		room_size: float,
		damping: float,
		wet_level: float,
		dry_level: float,
		width: float,
	) -> bool:
		"""Configure verblib reverb settings

		Args:
		    room_size: Room size (0.0 to 1.0)
		    damping: Damping amount (0.0 to 1.0,)
		    wet_level: Wet signal level (0.0 to 1.0, default)
		    dry_level: Dry signal level (0.0 to 1.0)
		    width: Stereo width (0.0 to 1.0)

		Returns:
		    bool: True if successful
		"""
		if not self.initialized:
			log.error("Steam Audio not initialized")
			return False

		with _steam_audio_mutex:
			success = self.dll.set_reverb_settings(
				room_size, damping, wet_level, dry_level, width
			)
			if success:
				log.debug(
					f"Reverb settings updated: room_size={room_size}, damping={damping}, wet_level={wet_level}, dry_level={dry_level}, width={width}"
				)
			else:
				log.error("Failed to set reverb settings")

		return success

	def process_sound(self, input_buffer: Any, angle_x: float, angle_y: float) -> bytes | None:
		"""Process audio with 3D positioning (without reverb)

		Args:
		    input_buffer: list of float32 mono audio samples
		    angle_x: Horizontal angle in degrees (-90 to 90)
		    angle_y: Vertical angle in degrees (-90 to 90)

		Returns:
		    bytes: Stereo 16-bit audio samples as bytes, or None if failed
		"""
		if not self.initialized:
			log.error("Steam Audio not initialized")
			return None

		# Convert to ctypes array via array.array for ~100x faster bulk copy
		# (avoids Python argument-unpacking overhead for 44100+ samples)
		input_length = len(input_buffer)
		if input_length > 0:
			float_arr = array.array('f', input_buffer)
			input_array = (c_float * input_length).from_buffer(float_arr)
		else:
			input_array = (c_float * 0)()
		input_ptr = ctypes.cast(input_array, POINTER(c_float))

		# Prepare output parameters
		output_buffer_ptr = POINTER(ctypes.c_int16)()
		output_length = c_int()

		# Call the DLL function with timeout to prevent worker deadlocks
		if not _steam_audio_mutex.acquire(timeout=2):
			log.error("Steam Audio mutex timeout (process_sound)")
			return None
		try:
			success = self.dll.process_sound(
				input_ptr,
				input_length,
				c_float(angle_x),
				c_float(angle_y),
				byref(output_buffer_ptr),
				byref(output_length),
			)
		finally:
			_steam_audio_mutex.release()

		if not success or not output_buffer_ptr:
			log.error("Failed to process sound")
			return None

		try:
			# Convert output to bytes.  The buffer is freed on both branches: the
			# old code returned b"" for a zero-length output without calling
			# free_output_sound(), leaking whatever the DLL had allocated.
			output_samples = output_length.value
			if output_samples > 0:
				# Get raw bytes directly
				result = ctypes.string_at(output_buffer_ptr, output_samples * 2)
			else:
				result = b""

			# Free the output buffer
			if not _steam_audio_mutex.acquire(timeout=2):
				log.error("Steam Audio mutex timeout (free_output_sound)")
			else:
				try:
					self.dll.free_output_sound(output_buffer_ptr)
				finally:
					_steam_audio_mutex.release()

			return result

		except (OSError, MemoryError, ValueError) as e:
			log.error(f"Error processing output buffer: {e}")
			# Make sure to free the buffer even if there's an error
			if output_buffer_ptr:
				if _steam_audio_mutex.acquire(timeout=2):
					try:
						self.dll.free_output_sound(output_buffer_ptr)
					finally:
						_steam_audio_mutex.release()
			return None

	def apply_reverb(self, input_buffer: bytes) -> bytes | None:
		"""Apply reverb to stereo 16-bit audio

		Args:
		    input_buffer: bytes of stereo 16-bit audio samples

		Returns:
		    bytes: Stereo 16-bit audio samples with reverb, or None if failed
		"""
		if not self.initialized:
			log.error("Steam Audio not initialized")
			return None

		# Convert bytes to int16 array
		num_samples = len(input_buffer) // 2
		input_array = (ctypes.c_int16 * num_samples).from_buffer_copy(input_buffer)
		input_ptr = ctypes.cast(input_array, POINTER(ctypes.c_int16))
		input_length = num_samples

		# Prepare output parameters
		output_buffer_ptr = POINTER(ctypes.c_int16)()
		output_length = c_int()

		# Call the DLL function with timeout to prevent worker deadlocks
		if not _steam_audio_mutex.acquire(timeout=2):
			log.error("Steam Audio mutex timeout (apply_reverb)")
			return None
		try:
			success = self.dll.apply_reverb(
				input_ptr, input_length, byref(output_buffer_ptr), byref(output_length)
			)
		finally:
			_steam_audio_mutex.release()

		if not success or not output_buffer_ptr:
			log.error("Failed to apply reverb")
			return None

		try:
			# Convert output to bytes.  The buffer is freed on both branches: the
			# old code returned b"" for a zero-length output without calling
			# free_output_sound(), leaking whatever the DLL had allocated.
			output_samples = output_length.value
			if output_samples > 0:
				# Get raw bytes directly
				result = ctypes.string_at(output_buffer_ptr, output_samples * 2)
			else:
				result = b""

			# Free the output buffer
			if not _steam_audio_mutex.acquire(timeout=2):
				log.error("Steam Audio mutex timeout (free_output_sound reverb)")
			else:
				try:
					self.dll.free_output_sound(output_buffer_ptr)
				finally:
					_steam_audio_mutex.release()

			return result

		except (OSError, MemoryError, ValueError) as e:
			log.error(f"Error processing reverb output buffer: {e}")
			# Make sure to free the buffer even if there's an error
			if output_buffer_ptr:
				if _steam_audio_mutex.acquire(timeout=2):
					try:
						self.dll.free_output_sound(output_buffer_ptr)
					finally:
						_steam_audio_mutex.release()
			return None

	def __del__(self) -> None:
		"""Cleanup when object is destroyed"""
		if hasattr(self, "initialized") and self.initialized:
			self.cleanup()


# Global instance for easy access
_steam_audio_instance = None
_steam_audio_lock = threading.Lock()


def get_steam_audio() -> Any:
	"""Get the global Steam Audio instance"""
	global _steam_audio_instance
	if _steam_audio_instance is None:
		with _steam_audio_lock:
			if _steam_audio_instance is None:
				_steam_audio_instance = SteamAudio()
	return _steam_audio_instance


def initialize_steam_audio(sample_rate: int = 44100, frame_size: int = 1024) -> bool:
	"""Initialize the global Steam Audio instance"""
	steam_audio = get_steam_audio()
	return steam_audio.initialize(sample_rate, frame_size)


def cleanup_steam_audio() -> None:
	"""Cleanup the global Steam Audio instance"""
	global _steam_audio_instance
	with _steam_audio_lock:
		if _steam_audio_instance:
			_steam_audio_instance.cleanup()
			_steam_audio_instance = None
