from fractions import Fraction
from math import gcd

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import resample_poly

from audio.samples.stretch import stretch
from audio.samples.time_pitch import transpose
from models.arrangement import MAX_ARRANGEMENT_SECONDS, PitchSegment


def pitch_shift(data, semitones, rate):
    """Transpose by resampling and restore the original length with overlap-add stretching."""
    if not semitones or not len(data):
        return data
    ratio = Fraction(2 ** (semitones / 12)).limit_denominator(2000 if abs(semitones) < 1 else 160)
    shifted = resample_poly(data, ratio.denominator, ratio.numerator, axis=0)
    result = stretch(shifted, len(data) / len(shifted), rate, limit=len(data))
    return result.astype(data.dtype, copy=False)


def detect_pitch(data, rate, origin=0):
    """Monophonic YIN estimate every 10 ms. Use a fixed integration window across lag candidates."""
    mono = data.mean(axis=1) if data.ndim > 1 else data
    divisor = gcd(rate, 8000)
    x = resample_poly(mono, 8000 // divisor, rate // divisor).astype(float)
    if len(x) < 400:
        return []
    windows = np.lib.stride_tricks.sliding_window_view(x, 400)[::80]
    contour = np.zeros(len(windows))
    for base in range(0, len(windows), 256):
        block = windows[base:base + 256]
        block = block - block.mean(axis=1, keepdims=True)
        reference = block[:, :240]
        energy = np.pad(np.cumsum(block ** 2, axis=1), ((0, 0), (1, 0)))
        ac = np.fft.irfft(np.fft.rfft(block, 512) * np.fft.rfft(reference, 512).conj(), 512)[:, 1:161]
        diff = np.maximum(0, energy[:, 240:241] + energy[:, 241:] - energy[:, 1:161] - 2 * ac)
        norm = diff * np.arange(1, 161) / np.maximum(1e-12, diff.cumsum(axis=1))
        minima = (norm[:, 1:-1] < norm[:, :-2]) & (norm[:, 1:-1] <= norm[:, 2:]) & (norm[:, 1:-1] < 0.18)
        minima[:, :3] = False
        for i in np.flatnonzero(minima.any(axis=1) & (energy[:, 240] > 240 * 0.003 ** 2)):
            j = minima[i].argmax() + 1
            a, b, c = norm[i, j - 1:j + 2]
            period = j + 1 + (a - c) / (2 * max(a - 2 * b + c, 1e-10))
            contour[base + i] = 69 + 12 * np.log2(8000 / period / 440)

    smoothed = median_filter(contour, size=5)
    segments = []
    start = 0
    for i in range(1, len(smoothed) + 1):
        if i < len(smoothed) and abs(smoothed[i] - smoothed[start]) < 0.75:
            continue
        if smoothed[start] and i - start >= 4:
            left = 0 if start == 0 else start * 0.01 + 0.02
            right = len(mono) / rate if i == len(smoothed) else i * 0.01 + 0.02
            segments.append(PitchSegment(start=origin + left, end=min(MAX_ARRANGEMENT_SECONDS, origin + right),
                                         pitch=float(np.median(smoothed[start:i]))))
        start = i
    return segments


def correct_pitch(data, segments, first, rate, keep_formants=False):
    """Apply local transpositions with short dry/wet transitions at note edges."""
    output = data.copy()
    for segment in segments:
        if not segment.shift:
            continue
        left = max(0, round(segment.start * rate) - first)
        right = min(len(data), round(segment.end * rate) - first)
        if right - left < 4:
            continue
        dry = data[left:right]
        wet = transpose(dry, segment.shift, rate, "monophonic") if keep_formants else pitch_shift(dry, segment.shift, rate)
        size = min(len(wet) // 2, max(1, round(0.006 * rate)))
        ramp = np.linspace(0, 1, size, dtype=data.dtype)[:, None]
        wet[:size] = dry[:size] * (1 - ramp) + wet[:size] * ramp
        wet[-size:] = dry[-size:] * ramp + wet[-size:] * (1 - ramp)
        output[left:right] = wet
    return output
