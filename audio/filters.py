import numpy as np
from scipy.signal import sosfilt

from audio.cancellation import check_cancelled
from audio.modulation import cycle_rate


def biquad(mode, frequency, rate, q, gain_db=0):
    angle = 2 * np.pi * min(frequency, rate * 0.45) / rate
    cosine = np.cos(angle)
    alpha = np.sin(angle) / (2 * q)
    a = [1 + alpha, -2 * cosine, 1 - alpha]
    if mode == "lowpass":
        b = [(1 - cosine) / 2, 1 - cosine, (1 - cosine) / 2]
    elif mode == "highpass":
        b = [(1 + cosine) / 2, -(1 + cosine), (1 + cosine) / 2]
    elif mode == "bandpass":
        b = [alpha, 0, -alpha]
    elif mode == "allpass":
        b = a[::-1]
    else:
        gain = 10 ** (gain_db / 40)
        b = [1 + alpha * gain, -2 * cosine, 1 - alpha * gain]
        a = [1 + alpha / gain, -2 * cosine, 1 - alpha / gain]
    return np.array([b + a]) / a[0]


def filter_blocks(data, coefficients_at, rate, loop=False, cancelled=None):
    output = np.empty(data.shape, dtype=np.float64)
    state = np.zeros((1, 2) + data.shape[1:])
    block = 128
    starts = range(0, len(data), block)
    if loop:
        # Run the last blocks first to initialize the filter with periodic history.
        warmup = round(rate * 0.8)
        passes = max(1, (warmup + len(data) - 1) // len(data))
        first_block = max(0, (len(data) - warmup) // block)
        if passes > 1:
            first_block = 0
        for _ in range(passes):
            for start in starts[first_block:]:
                _, state = sosfilt(coefficients_at(start), data[start:start + block], axis=0, zi=state)
    for index, start in enumerate(starts):
        if index % 64 == 0:
            check_cancelled(cancelled)
        output[start:start + block], state = sosfilt(
            coefficients_at(start), data[start:start + block], axis=0, zi=state)
    return output


def apply_filter(data, settings, rate, cutoff_octaves=None, loop=False, cancelled=None):
    if settings.mode == "off":
        return data
    if cutoff_octaves is None and not settings.modulation_depth and not loop:
        return sosfilt(biquad(settings.mode, settings.cutoff, rate, settings.resonance), data, axis=0)
    lfo_rate = cycle_rate(settings.modulation_rate, len(data), rate, loop)

    def coefficients(start):
        phase = 2 * np.pi * lfo_rate * start / rate
        depth = settings.modulation_depth * np.sin(phase)
        if cutoff_octaves is not None and start < len(cutoff_octaves):
            depth += cutoff_octaves[start]
        frequency = max(5, settings.cutoff * 2 ** depth)
        return biquad(settings.mode, frequency, rate, settings.resonance)

    return filter_blocks(data, coefficients, rate, loop, cancelled)
