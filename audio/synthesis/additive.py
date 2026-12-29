import numpy as np


def synthesize(layer, length, rate):
    t = np.arange(length) / rate
    base = layer.frequency * 2 ** (layer.pitch / 12)
    output = np.zeros(length)
    for partial in layer.partials:
        frequency = base * partial.harmonic * 2 ** (partial.detune / 1200)
        if frequency < rate * 0.48:
            mode = np.sin(2 * np.pi * (frequency * t + partial.phase))
            if partial.decay_seconds:
                mode *= np.exp(-t / partial.decay_seconds)
            output += partial.amplitude * mode
    return output / max(1, sum(partial.amplitude for partial in layer.partials))
