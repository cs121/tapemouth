import numpy as np


def spectrum(data, rate):
    return _spectrum(data[:16384], rate)


def _spectrum(data, rate):
    length = data.shape[-2]
    window = np.hanning(length)[:, None]
    magnitude = np.abs(np.fft.rfft(data * window, axis=-2))
    level = np.max(magnitude, axis=-1) * 2 / max(1, window.sum())
    frequencies = np.fft.rfftfreq(length, 1 / rate)
    return frequencies[1:], 20 * np.log10(np.maximum(level[..., 1:], 1e-6))


def playback_spectra(data, rate, refresh=24, size=2048):
    hop = max(1, round(rate / refresh))
    starts = np.arange(0, len(data), hop)
    if not len(starts):
        return hop, np.fft.rfftfreq(size, 1 / rate)[1:], np.empty((0, size // 2))
    padded = np.pad(data, ((size // 2, size // 2), (0, 0)))
    offsets = np.arange(size)
    levels = []
    for start in range(0, len(starts), 256):
        windows = padded[starts[start:start + 256, None] + offsets]
        frequencies, block = _spectrum(windows, rate)
        levels.append(block)
    return hop, frequencies, np.concatenate(levels)
