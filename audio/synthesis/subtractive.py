import numpy as np


def synthesize(layer, length, rate):
    frequency = layer.frequency * 2 ** (layer.pitch / 12)
    phase = np.arange(length) * (2 * np.pi * frequency / rate)
    if layer.waveform == "sine":
        return np.sin(phase)
    partials = min(32, int(rate * 0.48 / frequency))
    step = 2 if layer.waveform in ("square", "triangle") else 1
    output = np.zeros(length)
    for harmonic in range(1, partials + 1, step):
        gain = 1 / harmonic
        if layer.waveform == "triangle":
            gain = (-1) ** ((harmonic - 1) // 2) / harmonic ** 2
        output += gain * np.sin(harmonic * phase)
    return output / max(1, np.max(np.abs(output)))
