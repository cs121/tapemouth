from math import sin

import numpy as np
from scipy.signal import resample_poly


def feedback_modulator(phase, feedback):
    output = np.empty_like(phase)
    previous = 0.0
    for index, angle in enumerate(phase):
        previous = sin(angle + feedback * previous)
        output[index] = previous
    return output


def synthesize(layer, length, rate):
    factor = layer.oversample
    output = _synthesize(layer, length * factor, rate * factor)
    return resample_poly(output, 1, factor) if factor > 1 else output


def _synthesize(layer, length, rate):
    t = np.arange(length) / rate
    pitch_envelope = layer.sweep * np.exp((-12 * (0.2 / layer.pitch_decay)) * t)
    frequency = layer.frequency * np.exp2((layer.pitch + pitch_envelope) / 12)
    phase = 2 * np.pi * np.cumsum(frequency) / rate
    modulator_phase = layer.ratio * phase
    if layer.feedback:
        modulator = feedback_modulator(modulator_phase, layer.feedback)
    else:
        modulator = np.sin(modulator_phase)
    return np.sin(phase + layer.index * np.exp(-6 * t) * modulator)

