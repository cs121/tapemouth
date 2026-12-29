import numpy as np
from scipy.signal import fftconvolve


def mode_response(rate, frequency, material, damping, size):
    """Impulse response of decaying, progressively inharmonic modes."""
    profiles = np.array([
        [1, 2.02, 3.08, 4.16, 5.31, 6.49],
        [1, 1.48, 2.45, 3.93, 5.56, 8.20],
        [1, 2.36, 4.37, 6.63, 9.22, 12.2],
        [1, 2.61, 4.14, 6.79, 8.49, 11.09],
    ])
    blend = material * 3
    low = min(2, int(blend))
    frequencies = profiles[low] + (blend - low) * (profiles[low + 1] - profiles[low])
    frequencies *= frequency * (1.5 - size)
    tail = 0.07 + 1.5 * (1 - damping) ** 2
    time = np.arange(max(1, round(rate * tail))) / rate
    response = np.zeros(len(time))
    for index, pitch in enumerate(frequencies):
        if pitch < rate * 0.48:
            decay = np.exp(-time * (5 + index * (2.8 - 2.2 * material)) / tail)
            response += np.sin(2 * np.pi * pitch * time) * decay / (1 + 0.55 * index)
    return response / max(1, np.linalg.norm(response))


def resonate(data, rate, frequency, material, damping, size, loop=False):
    """Convolve an excitation with the modes of a struck body."""
    response = mode_response(rate, frequency, material, damping, size)
    if loop:
        folded = np.zeros(len(data))
        np.add.at(folded, np.arange(len(response)) % len(data), response)
        return np.fft.irfft(np.fft.rfft(data, axis=0) * np.fft.rfft(folded)[:, None], n=len(data), axis=0)
    return fftconvolve(data, response[:, None], axes=0)[:len(data)]
