#A part of the BrowserNav addon for NVDA
#Copyright (C) 2017-2021 Tony Malykh
#This file is covered by the GNU General Public License.
#See the file LICENSE  for more details.

from __future__ import annotations

import config
import ctypes
import functools
import math
import NVDAHelper
import nvwave
import operator
import os
import re
import speech
import struct
import threading
import tones
import ui
from typing import Any

from . addonConfig import *
from ..utils import (
    decodeSoundToFloat,
    ensure_mono,
    is_sound_suppressed,
    resolveSoundsRelPath,
)
from logHandler import log

_beeper_output_device: Any = None

def _get_beeper_output_device() -> Any:
    global _beeper_output_device
    if _beeper_output_device is None:
        try:
            _beeper_output_device = config.conf["speech"]["outputDevice"]
        except KeyError:
            _beeper_output_device = config.conf["audio"]["outputDevice"]
    return _beeper_output_device

def refreshBeeperOutputDevice() -> None:
    """Re-read the configured output device so beepers use the current one.

    The device used to be cached forever; after an output-device change the
    beeper kept silent or played into the old (possibly gone) device.
    """
    global _beeper_output_device
    new_od = None
    try:
        new_od = config.conf["speech"]["outputDevice"]
    except KeyError:
        try:
            new_od = config.conf["audio"]["outputDevice"]
        except KeyError:
            new_od = None
    old_od = _beeper_output_device
    _beeper_output_device = new_od
    if old_od is None or new_od is None or old_od == new_od:
        return
    try:
        if getattr(beeper, "player", None) is not None:
            beeper.player.close()
            beeper.player = None
    except Exception:
        log.debug("AudioThemes: swallowed Exception in browserNavEngine.beeper.refreshBeeperOutputDevice")
    log.info(f"AudioThemes: output device changed ({old_od!r} -> {new_od!r}) for BrowserNav beeper")

class Beeper:
    BASE_FREQ = speech.IDT_BASE_FREQUENCY
    def getPitch(self, indent: int) -> float:
        return self.BASE_FREQ*2**(indent/24.0) #24 quarter tones per octave.

    BEEP_LEN = 10 # millis
    PAUSE_LEN = 5 # millis
    MAX_CRACKLE_LEN = 400 # millis
    #MAX_BEEP_COUNT = MAX_CRACKLE_LEN // (BEEP_LEN + PAUSE_LEN)
    MAX_BEEP_COUNT = 40 # Corresponds to about 500 paragraphs with the log formula

    def __init__(self) -> None:
        self.player: Any = None

    def _ensure_player(self) -> Any:
        if self.player is None:
            outputDevice = _get_beeper_output_device()
            self.player = nvwave.WavePlayer(
                channels=2,
                samplesPerSec=int(tones.SAMPLE_RATE),
                bitsPerSample=16,
                outputDevice=outputDevice,
                wantDucking=False,
                purpose=nvwave.AudioPurpose.SOUNDS,
            )
        return self.player

    def _feed_player(self, player: Any, data: bytes) -> None:
        try:
            from ..utils import threadPool
            threadPool.add_task(player.feed, data)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in browserNavEngine.beeper._feed_player")



    def fancyCrackle(
        self, levels: list[int], volume: int, initialDelay: int = 0, category: str = "browsernav"
    ) -> None:
        if is_sound_suppressed(category):
            return
        # Apply audio ducking
        try:
            from .. import frenzy
            df = frenzy.get_ducking_factor(category)
            if df < 1.0:
                volume = int(volume * df)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in browserNavEngine.beeper.fancyCrackle")
        l: float = len(levels)
        coef = 10
        l = coef * math.log(
            1 + l/coef
        )
        l = int(round(l))
        levels = self.uniformSample(levels, min(l, self.MAX_BEEP_COUNT ))
        beepLen = self.BEEP_LEN
        pauseLen = self.PAUSE_LEN
        initialDelaySize = 0 if initialDelay == 0 else NVDAHelper.localLib.generateBeep(None,self.BASE_FREQ,initialDelay,0, 0)
        pauseBufSize = NVDAHelper.localLib.generateBeep(None,self.BASE_FREQ,pauseLen,0, 0)
        beepBufSizes = [NVDAHelper.localLib.generateBeep(None,self.getPitch(l), beepLen, volume, volume) for l in levels]
        bufSize = initialDelaySize + sum(beepBufSizes) + len(levels) * pauseBufSize
        buf = ctypes.create_string_buffer(bufSize)
        bufPtr = 0
        bufPtr += initialDelaySize
        for l in levels:
            bufPtr += NVDAHelper.localLib.generateBeep(
                ctypes.cast(ctypes.byref(buf, bufPtr), ctypes.POINTER(ctypes.c_char)),
                self.getPitch(l), beepLen, volume, volume)
            bufPtr += pauseBufSize # add a short pause
        player = self._ensure_player()
        player.stop()
        self._feed_player(player, buf.raw)

    def simpleCrackle(
        self, n: int, volume: int, initialDelay: int = 0, category: str = "browsernav"
    ) -> None:
        return self.fancyCrackle([0] * n, volume, initialDelay=initialDelay, category=category)


    NOTES = "A,B,H,C,C#,D,D#,E,F,F#,G,G#".split(",")
    NOTE_RE = re.compile("[A-H][#]?")
    def getChordFrequencies(self, chord: str) -> list[int]:
        prev = -1
        result = []
        for m in self.NOTE_RE.finditer(chord):
            s = m.group()
            try:
                i =self.NOTES.index(s)
            except ValueError:
                continue
            while i < prev:
                i += 12
            result.append(int(self.BASE_FREQ * (2 ** (i / 12.0))))
            prev = i
        return result

    def fancyBeep(self, chord: str, length: int, left: int = 10, right: int = 10) -> None:
        if is_sound_suppressed("browsernav"):
            return
        # Apply audio ducking
        try:
            from .. import frenzy
            df = frenzy.get_ducking_factor("browsernav")
            if df < 1.0:
                left = int(left * df)
                right = int(right * df)
        except Exception:
            log.debug("AudioThemes: swallowed Exception in browserNavEngine.beeper.fancyBeep")
        beepLen = length
        freqs = self.getChordFrequencies(chord)
        intSize = 8 # bytes
        bufSize = max([NVDAHelper.localLib.generateBeep(None,freq, beepLen, right, left) for freq in freqs])
        if bufSize % intSize != 0:
            bufSize += intSize
            bufSize -= (bufSize % intSize)
        player = self._ensure_player()
        player.stop()
        result: Any = [0] * (bufSize//intSize)
        for freq in freqs:
            buf = ctypes.create_string_buffer(bufSize)
            NVDAHelper.localLib.generateBeep(buf, freq, beepLen, right, left)
            bytes = bytearray(buf)
            unpacked = struct.unpack("<%dQ" % (bufSize // intSize), bytes)
            result = map(operator.add, result, unpacked)
        maxInt = 1 << (8 * intSize)
        result = map(lambda x : x %maxInt, result)
        packed = struct.pack("<%dQ" % (bufSize // intSize), *result)
        self._feed_player(player, packed)

    def uniformSample(self, a: list[int], m: int) -> list[int]:
        n = len(a)
        if n <= m:
            return a
        # Here assume n > m
        result = []
        for i in range(0, m*n, n):
            result.append(a[i  // m])
        return result
    def stop(self) -> None:
        if self.player is not None:
            self.player.stop()


beeper = Beeper()

def endOfDocument(message: str) -> None:
    import globalPlugins.audiothemes as at
    handler = getattr(at.GlobalPlugin, "_instance_handler", None)
    if handler and handler.play_theme_sound("end_of_document"):
        pass # Played via theme
    else:
        volume = getConfig("noNextTextChimeVolume")
        beeper.fancyBeep("HF", 100, volume, volume)
        
    if getConfig("noNextTextMessage"):
        ui.message(message)
def getSoundsPath() -> str:
    # Navigate from browserNavEngine/ up to the addon root (audio_themes_NG/)
    # __file__ = .../audio_themes_NG/globalPlugins/audiothemes/browserNavEngine/beeper.py
    thisDir = os.path.abspath(os.path.dirname(__file__))  # browserNavEngine/
    audiothemesDir = os.path.dirname(thisDir)               # audiothemes/
    globalPluginsDir = os.path.dirname(audiothemesDir)      # globalPlugins/
    addonDir = os.path.dirname(globalPluginsDir)            # audio_themes_NG/
    soundsPath = os.path.join(addonDir, "sounds", "browsernav")
    return soundsPath

@functools.lru_cache(maxsize=64)
def adjustVolume(bb: bytes, volume: int) -> bytes:
    # Assuming bb is encoded 116 bits per value!
    n = len(bb) // 2
    format = f"<{n}h"
    unpacked: Any = struct.unpack(format, bb)
    unpacked = [int(x * volume / 100) for x in unpacked]
    result=  struct.pack(format, *unpacked)
    return result

spcPlayer=None
spcBuf = None
spcChannels = 2
_spc_lock = threading.Lock()
_spc_play_lock = threading.Lock()
def skippedParagraphChime() -> None:
    import globalPlugins.audiothemes as at
    handler = getattr(at.GlobalPlugin, "_instance_handler", None)
    if handler and handler.play_theme_sound("skip_paragraph"):
        return
        
    global spcPlayer, spcBuf, spcChannels
    with _spc_lock:
        if spcPlayer is not None:
            pass
        else:
            # The bundled packs ship OGG, so the chime is resolved by name stem
            # and decoded by format instead of being opened with the wave
            # module: a WAV-only reader would silently lose the chime.
            chimePath = resolveSoundsRelPath("classic/on.wav")
            if not chimePath:
                return
            decoded = decodeSoundToFloat(chimePath)
            if decoded is None:
                return
            float_samples, framerate, channels = decoded
            spcChannels = channels
            import array as _array
            samples = _array.array(
                'h', (max(-32768, min(32767, int(s * 32767))) for s in float_samples)
            )
            start = 100 * framerate // 1000
            spcBuf = samples[start * channels:].tobytes()
            outputDevice=_get_beeper_output_device()
            spcPlayer = nvwave.WavePlayer(
                channels=spcChannels,
                samplesPerSec=framerate,
                bitsPerSample=16,
                outputDevice=outputDevice,
                wantDucking=False,
                purpose=nvwave.AudioPurpose.SOUNDS,
            )
    def playSkipParagraphChime() -> None:
        with _spc_play_lock:
          try:
            spcPlayer.stop()
            # Apply audio ducking
            buf = spcBuf
            try:
                from .. import frenzy
                df = frenzy.get_ducking_factor("browsernav")
                if df < 1.0:
                    buf = frenzy.apply_ducking_to_pcm(buf, df)
            except Exception:
                log.debug("AudioThemes: swallowed Exception in browserNavEngine.beeper.playSkipParagraphChime")
            spcPlayer.feed(
                ensure_mono(
                    adjustVolume(
                        buf,
                        getConfig("skipChimeVolume")
                    ),
                    spcChannels,
                    0
                )
            )
            spcPlayer.idle()
          except Exception:
            log.debug("AudioThemes: swallowed Exception in browserNavEngine.beeper.playSkipParagraphChime")
    threading.Thread(target=playSkipParagraphChime, daemon=True).start()

