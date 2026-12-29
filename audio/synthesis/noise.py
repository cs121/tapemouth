import numpy as np
from scipy.signal import butter, sosfilt


def synthesize(layer, length, rate, rng):
    samples = rng.standard_normal(length)
    if layer.color != "white":
        spectrum = np.fft.rfft(samples)
        bins = np.arange(len(spectrum))
        exponent = 0.5 if layer.color == "pink" else 1
        spectrum /= np.maximum(bins, 1) ** exponent
        spectrum[0] = 0
        samples = np.fft.irfft(spectrum, n=length)
    cutoff = min(layer.cutoff * np.exp2(layer.pitch / 12), rate * 0.45)
    samples = sosfilt(butter(2, cutoff, fs=rate, output="sos"), samples)
    return samples / max(float(np.max(np.abs(samples))), 1e-12)
