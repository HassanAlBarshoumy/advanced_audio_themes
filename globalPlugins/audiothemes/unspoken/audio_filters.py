# Audio filters for sound processing

import math
from array import array
from collections.abc import Sequence

# Fold-down weights for a mono mix of a multi-channel file: front left and
# right 0.707, centre 1.0, LFE 0.5, surrounds 0.707, anything beyond that 0.5.
# Every channel used to be averaged with the same weight, so content that lives
# in a single channel of a 5.1 file (the centre, typically) lost 15.6 dB.
_FOLD_DOWN_WEIGHTS = (0.7071, 0.7071, 1.0, 0.5, 0.7071, 0.7071)


def fold_down_to_mono(samples, channels):
    """Mix an interleaved multi-channel buffer down to one channel."""
    if channels <= 1:
        return samples, channels
    frames = len(samples) // channels
    if frames < 1:
        return samples, channels
    weights = [
        _FOLD_DOWN_WEIGHTS[c] if c < len(_FOLD_DOWN_WEIGHTS) else 0.5
        for c in range(channels)
    ]
    total = sum(weights)
    if total <= 0:
        return samples, channels
    out = array('f', [0.0]) * frames
    for c, weight in enumerate(weights):
        gain = weight / total
        offset = c
        for i in range(frames):
            out[i] += samples[offset + i * channels] * gain
    return out, 1


def apply_noise_gate(
    samples: Sequence[float],
    threshold: float = 0.02,
    attack_ms: float = 5,
    release_ms: float = 50,
    sample_rate: int = 44100,
) -> list[float]:
    attack_samples = max(1, int(attack_ms * sample_rate / 1000))
    release_samples = max(1, int(release_ms * sample_rate / 1000))
    decay = math.exp(-1.0 / (sample_rate * 0.01))
    result = list(samples)
    envelope = 0.0
    gate_open = False
    release_pos = -1
    attack_pos = -1
    for i in range(len(result)):
        raw = abs(samples[i])
        envelope = max(raw, envelope * decay)
        if envelope < threshold:
            if gate_open:
                gate_open = False
                release_pos = 0
            if release_pos >= 0:
                frac = 1.0 - release_pos / release_samples
                result[i] *= max(0.0, frac)
                release_pos += 1
            else:
                result[i] = 0.0
            attack_pos = -1
        else:
            if not gate_open:
                gate_open = True
                attack_pos = 0
            if attack_pos >= 0:
                frac = attack_pos / attack_samples
                result[i] *= min(1.0, frac)
                attack_pos += 1
            release_pos = -1
    return result

def apply_bass_boost(
    samples: Sequence[float],
    gain_db: float = 3.0,
    cutoff_hz: float = 200,
    sample_rate: int = 44100,
    channels: int = 1,
) -> list[float]:
    """Low-shelf boost.

    ``channels`` describes how the float samples are interleaved.  A stereo
    buffer holds left and right samples alternately, so it must be filtered
    with one independent filter state per channel: running a single state over
    the interleaved stream treats L/R as one channel at twice the rate, which
    halves the effective cutoff and leaks one channel into the other.
    """
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * cutoff_hz / sample_rate
    if w0 >= math.pi:
        return list(samples)
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 * math.sqrt(2.0) / 2.0
    sqrt_A = math.sqrt(A)
    b0 = A * ((A + 1.0) - (A - 1.0) * cos_w0 + 2.0 * sqrt_A * alpha)
    b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * cos_w0)
    b2 = A * ((A + 1.0) - (A - 1.0) * cos_w0 - 2.0 * sqrt_A * alpha)
    a0 = (A + 1.0) + (A - 1.0) * cos_w0 + 2.0 * sqrt_A * alpha
    a1 = -2.0 * ((A - 1.0) + (A + 1.0) * cos_w0)
    a2 = (A + 1.0) + (A - 1.0) * cos_w0 - 2.0 * sqrt_A * alpha
    b0 /= a0
    b1 /= a0
    b2 /= a0
    a1 /= a0
    a2 /= a0

    try:
        channel_count = int(channels)
    except (TypeError, ValueError):
        channel_count = 1
    if channel_count < 1:
        channel_count = 1

    result = [0.0] * len(samples)
    if channel_count == 1:
        x1 = x2 = y1 = y2 = 0.0
        for i, x in enumerate(samples):
            y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            result[i] = y
            x2, x1 = x1, x
            y2, y1 = y1, y
        return result

    # One pass per channel, each with its own history, over the strided slots.
    for c in range(channel_count):
        x1 = x2 = y1 = y2 = 0.0
        for i in range(c, len(samples), channel_count):
            x = samples[i]
            y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            result[i] = y
            x2, x1 = x1, x
            y2, y1 = y1, y
    return result
