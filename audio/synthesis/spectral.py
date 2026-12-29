"""Layers driven by time-varying curves: partial banks, shaped noise bands and waveshapers."""
import numpy as np
from numpy.polynomial import chebyshev
from scipy.signal import butter, istft, sosfilt, stft

SILENCE_DB = -119


def curve(points, t):
    return np.interp(t, [point.time for point in points], [point.value for point in points])


def amplitude(points, t):
    level = curve(points, t)
    return np.where(level <= SILENCE_DB, 0.0, 10 ** (level / 20))


def _phase(frequency, rate, start):
    return start + 2 * np.pi * np.cumsum(frequency) / rate


def partial_bank(layer, length, rate, rng):
    t = np.arange(length) / rate
    shift = 2 ** (layer.pitch / 12)
    output = np.zeros(length)
    for track in layer.tracks:
        frequency = curve(track.frequency, t) * shift
        audible = frequency < rate * 0.48
        output += amplitude(track.level_db, t) * audible * np.sin(_phase(frequency, rate, rng.uniform(0, 2 * np.pi)))
    return output


def band_noise(layer, length, rate, rng):
    """White noise shaped in the STFT domain so each band has its curve's RMS level."""
    shift = 2 ** (layer.pitch / 12)
    hop = layer.window // 8
    source = rng.standard_normal(length + layer.window)
    freq, t, spectrum = stft(source, rate, nperseg=layer.window, noverlap=layer.window - hop)
    nyquist = rate / 2
    bands = sorted(layer.bands, key=lambda band: band.low)
    centers = np.log(np.array([np.sqrt(band.low * band.high) * shift for band in bands]))
    gains = np.array([])
    for band in bands:
        # A band of unit-variance white noise has an RMS of sqrt(width / nyquist).
        width = max(min(band.high * shift, nyquist) - min(band.low * shift, nyquist), 1e-6)
        level = amplitude(band.level_db, t) * np.sqrt(nyquist / width)
        gains = level[None] if not gains.size else np.vstack((gains, level))
    position = np.interp(np.log(np.maximum(freq, 1e-6)), centers, np.arange(len(bands)))
    lower = np.floor(position).astype(int)
    upper = np.minimum(lower + 1, len(bands) - 1)
    blend = (position - lower)[:, None]
    # Geometric interpolation avoids dips between neighbouring bands.
    shaped = np.exp((1 - blend) * np.log(gains[lower] + 1e-7) + blend * np.log(gains[upper] + 1e-7))
    outside = (freq < bands[0].low * shift) | (freq > min(bands[-1].high * shift, nyquist))
    shaped[outside] = 0
    _, output = istft(spectrum * shaped, rate, nperseg=layer.window, noverlap=layer.window - hop)
    return output[:length] if len(output) >= length else np.pad(output, (0, length - len(output)))


def shaper(layer, length, rate, rng):
    t = np.arange(length) / rate
    frequency = np.maximum(curve(layer.frequency, t) * 2 ** (layer.pitch / 12), 1)
    drive = np.clip(curve(layer.drive, t), 0, 1)
    # Harmonics that could alias are left out, using the highest frequency this layer reaches.
    limit = int(rate * 0.48 / frequency.max())
    coefficients = [0.0, *layer.harmonics[:limit]]
    if limit < 1:
        return np.zeros(length)
    output = chebyshev.chebval(drive * np.sin(_phase(frequency, rate, rng.uniform(0, 2 * np.pi))), coefficients)
    # Even harmonics leave an offset that follows the drive.
    output = sosfilt(butter(2, 20, "highpass", fs=rate, output="sos"), output)
    return output * amplitude(layer.level_db, t)
