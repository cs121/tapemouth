"""Meters for the stereo output: loudness after ITU-R BS.1770, true peak, correlation, and the pitch of an input."""

import numpy as np
from scipy.signal import resample_poly, sosfilt

SILENCE = -120.0


def weighting(rate):
    """K-weighting as second-order sections: a high shelf followed by a high-pass."""
    k = np.tan(np.pi * 1681.974450955533 / rate)
    q, high = 0.7071752369554196, 10 ** (3.999843853973347 / 20)
    band = high ** 0.4996667741545416
    norm = 1 + k / q + k * k
    shelf = [(high + band * k / q + k * k) / norm, 2 * (k * k - high) / norm, (high - band * k / q + k * k) / norm,
             1, 2 * (k * k - 1) / norm, (1 - k / q + k * k) / norm]
    k, q = np.tan(np.pi * 38.13547087602444 / rate), 0.5003270373238773
    norm = 1 + k / q + k * k
    return np.array([shelf, [1, -2, 1, 1, 2 * (k * k - 1) / norm, (1 - k / q + k * k) / norm]])


def loudness(energy):
    return -0.691 + 10 * np.log10(energy) if energy > 1e-12 else SILENCE


class LoudnessMeter:
    def __init__(self, rate):
        self.rate = rate
        self.sections = weighting(rate)
        self.block = round(rate * 0.1)
        self.reset()

    def reset(self):
        self.state = np.zeros((len(self.sections), 2, 2))
        self.pending = np.zeros((0, 2))
        self.energies = []  # one per 100 ms
        self.peak = 0.0
        self.context = np.zeros((32, 2), dtype=np.float32)
        self.recent = np.zeros((8192, 2), dtype=np.float32)

    def add(self, data):
        if not len(data):
            return
        joined = np.concatenate((self.context, data))
        # The cut edges of a block ring when oversampled. They are measured with the next block instead.
        self.peak = max(self.peak, float(np.abs(resample_poly(joined, 4, 1, axis=0)[64:-64]).max(initial=0)))
        self.context = joined[-32:]
        self.recent = np.concatenate((self.recent, data))[-len(self.recent):]
        filtered, self.state = sosfilt(self.sections, data, axis=0, zi=self.state)
        self.pending = np.concatenate((self.pending, filtered))
        count = len(self.pending) // self.block
        if count:
            whole = self.pending[:count * self.block].reshape(count, self.block, 2)
            self.energies += np.mean(whole ** 2, axis=1).sum(axis=1).tolist()
            self.pending = self.pending[count * self.block:]

    def over(self, blocks):
        recent = self.energies[-blocks:]
        return loudness(sum(recent) / blocks) if recent else SILENCE

    @property
    def momentary(self):
        return self.over(4)

    @property
    def short_term(self):
        return self.over(30)

    @property
    def integrated(self):
        """Loudness since the start, without passages below −70 LUFS or 10 LU below the ungated mean."""
        if len(self.energies) < 4:
            return SILENCE
        windows = np.convolve(self.energies, np.full(4, 0.25), mode="valid")
        windows = windows[windows > 10 ** ((-70 + 0.691) / 10)]
        if not len(windows):
            return SILENCE
        return loudness(float(windows[windows > windows.mean() / 10].mean()))

    @property
    def true_peak(self):
        return 20 * np.log10(self.peak) if self.peak > 1e-6 else SILENCE

    @property
    def correlation(self):
        left, right = self.recent.astype(float).T
        power = np.sqrt(np.sum(left ** 2) * np.sum(right ** 2))
        return float(np.sum(left * right) / power) if power > 1e-9 else 0.0

    def spectrum(self, bands):
        """Peak level in decibels for frequency bands given by their edges."""
        window = np.hanning(len(self.recent))
        levels = np.abs(np.fft.rfft(self.recent.mean(axis=1) * window)) * 2 / window.sum()
        places = np.clip((np.asarray(bands) * len(self.recent) / self.rate).astype(int), 1, len(levels) - 1)
        return 20 * np.log10(np.maximum(np.maximum.reduceat(levels[:places[-1] + 1], places[:-1]), 1e-6))


def pitch_of(data, rate, low=27.0, high=1500.0):
    """Frequency of a single sustained note (YIN), or None."""
    data = np.asarray(data, dtype=float) - np.mean(data)
    longest = min(int(rate / low) + 2, len(data) // 2)
    width = len(data) - longest
    if width < 64 or np.sqrt(np.mean(data ** 2)) < 0.002:
        return None
    size = 1 << int(np.ceil(np.log2(len(data) + width)))
    product = np.fft.irfft(np.fft.rfft(data, size) * np.fft.rfft(data[:width], size).conj(), size)[:longest]
    energy = np.concatenate(([0], np.cumsum(data ** 2)))
    difference = energy[width] + energy[width:width + longest] - energy[:longest] - 2 * product
    difference = np.maximum(difference, 0)
    mean = np.cumsum(difference[1:]) / np.arange(1, longest)
    curve = np.concatenate(([1], difference[1:] / np.maximum(mean, 1e-12)))
    first = max(2, int(rate / high))
    dips = np.flatnonzero((curve[first:-1] < 0.15) & (curve[first:-1] <= curve[first + 1:])
                          & (curve[first:-1] < curve[first - 1:-2])) + first
    if not len(dips):
        return None
    lag = int(dips[0])
    before, middle, after = curve[lag - 1:lag + 2]
    bend = before - 2 * middle + after
    return rate / (lag + (0.5 * (before - after) / bend if bend > 1e-12 else 0))
