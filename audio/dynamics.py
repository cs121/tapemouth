"""Dynamics and equaliser processors behind the mixer's plug-in windows."""

import numpy as np
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import sosfilt, sosfreqz

from audio.filters import biquad

BLOCK = 32


def shelf(shape, frequency, rate, gain_db, q):
    """RBJ shelving filter; q acts as the shelf slope control."""
    gain = 10 ** (gain_db / 40)
    angle = 2 * np.pi * min(frequency, rate * 0.45) / rate
    cosine = np.cos(angle) if shape == "lowshelf" else -np.cos(angle)
    alpha = np.sin(angle) / (2 * min(q, 2))
    root = 2 * np.sqrt(gain) * alpha
    b0 = gain * ((gain + 1) - (gain - 1) * cosine + root)
    b1 = 2 * gain * ((gain - 1) - (gain + 1) * cosine)
    b2 = gain * ((gain + 1) - (gain - 1) * cosine - root)
    a0 = (gain + 1) + (gain - 1) * cosine + root
    a1 = -2 * ((gain - 1) + (gain + 1) * cosine)
    a2 = (gain + 1) + (gain - 1) * cosine - root
    if shape == "highshelf":
        b1, a1 = -b1, -a1
    return np.array([[b0, b1, b2, a0, a1, a2]]) / a0


def eq_sections(bands, rate):
    sections = []
    for band in bands:
        if not band.enabled:
            continue
        if band.shape in ("lowshelf", "highshelf"):
            if band.gain_db:
                sections.append(shelf(band.shape, band.frequency, rate, band.gain_db, band.q))
        elif band.shape == "peak":
            if band.gain_db:
                sections.append(biquad("eq", band.frequency, rate, band.q, band.gain_db))
        else:
            # Two cascaded sections give the 24 dB/oct slope of the Channel EQ's cut filters.
            sections += [biquad(band.shape, band.frequency, rate, band.q)] * 2
    return np.concatenate(sections) if sections else None


def eq_response(bands, frequencies, rate=48000):
    sections = eq_sections(bands, rate)
    if sections is None:
        return np.zeros(len(frequencies))
    _, response = sosfreqz(sections, worN=frequencies, fs=rate)
    return 20 * np.log10(np.maximum(np.abs(response), 1e-6))


def channel_eq(data, effect, rate):
    sections = eq_sections(effect.bands, rate)
    output = data if sections is None else sosfilt(sections, data, axis=0)
    return output * 10 ** (effect.makeup_db / 20)


def block_peaks(data):
    starts = np.arange(0, len(data), BLOCK)
    return np.maximum.reduceat(np.max(np.abs(data), axis=1), starts)


def smooth(target, attack, release):
    """One-pole follower over blocks: `attack` applies while the gain falls, `release` while it recovers."""
    output = np.empty_like(target)
    value = 0.0
    for index, goal in enumerate(target.tolist()):
        value = goal + (value - goal) * (attack if goal < value else release)
        output[index] = value
    return output


def coefficient(milliseconds, rate):
    return float(np.exp(-BLOCK / (rate * milliseconds / 1000)))


def spread(block_db, frames):
    positions = np.arange(len(block_db)) * BLOCK + BLOCK / 2
    return np.interp(np.arange(frames), positions, block_db)


def compressor_curve(level_db, threshold, ratio, knee):
    """Static gain change in dB for an input level."""
    over = level_db - threshold
    slope = 1 / ratio - 1
    if knee <= 0:
        return np.maximum(over, 0) * slope
    bent = np.clip(over + knee / 2, 0, knee) ** 2 / (2 * knee)
    return np.where(over > knee / 2, over, bent) * slope


def compressor_reduction(data, effect, rate):
    levels = 20 * np.log10(np.maximum(block_peaks(data), 1e-6))
    target = compressor_curve(levels, effect.threshold, effect.ratio, effect.knee)
    return smooth(target, coefficient(effect.attack_ms, rate), coefficient(effect.release_ms, rate))


def compressor(data, effect, rate, key=None):
    gain = spread(compressor_reduction(data if key is None else key, effect, rate), len(data)) + effect.makeup_db
    return data * (10 ** (gain / 20))[:, None]


def limiter(data, effect, rate):
    """Look-ahead brickwall limiter. `threshold` is the output ceiling, `makeup_db` the input gain."""
    data = data * 10 ** (effect.makeup_db / 20)
    ceiling = 10 ** (effect.threshold / 20)
    needed = np.minimum(1, ceiling / np.maximum(np.max(np.abs(data), axis=1), 1e-9))
    if needed.min() >= 1:
        return data
    window = max(3, round(rate * 0.003)) | 1
    # Release in dB per block, then hold the minimum over the look-ahead so smoothing never exceeds the ceiling.
    starts = np.arange(0, len(needed), BLOCK)
    lowest = 20 * np.log10(np.minimum.reduceat(needed, starts))
    slow = smooth(lowest, 0.0, coefficient(effect.release_ms, rate))
    slow = np.minimum(lowest, slow)
    held = np.minimum(needed, np.repeat(10 ** (slow / 20), BLOCK)[:len(needed)])
    gain = uniform_filter1d(minimum_filter1d(held, window, mode="nearest"), window, mode="nearest")
    return np.clip(data * gain[:, None], -ceiling, ceiling)


def noise_gate(data, effect, rate, key=None):
    levels = 20 * np.log10(np.maximum(block_peaks(data if key is None else key), 1e-6))
    target = np.where(levels >= effect.threshold, 0.0, -80.0)
    # The follower falls with the release time and opens with the attack time.
    gain = smooth(target, coefficient(effect.release_ms, rate), coefficient(effect.attack_ms, rate))
    return data * (10 ** (spread(gain, len(data)) / 20))[:, None]


def tremolo(data, effect, rate):
    phase = 2 * np.pi * effect.rate * np.arange(len(data)) / rate
    return data * (1 - effect.amount * (0.5 - 0.5 * np.cos(phase)))[:, None]


def gain_stage(data, effect):
    level = 10 ** (effect.makeup_db / 20) * (-1 if effect.phase_invert else 1)
    if data.shape[1] == 1:
        return data * level
    return data * level * np.minimum(1, [1 - effect.pan, 1 + effect.pan])
