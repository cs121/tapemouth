import numpy as np
from scipy.signal import sosfilt

from audio.filters import biquad


def apply_motion(data, layer, event, rate, source_frames, start):
    role = layer.modulation.motion
    if event.kind == "off" or role == "off":
        return data
    position = (start + np.arange(len(data))) / max(1, source_frames - 1)
    if event.kind == "impact":
        contour = np.exp(-position * 6)
        return _gain(data, 0.4 + 0.6 * contour)
    progress = np.where(position < event.peak,
                        position / event.peak,
                        (1 - position) / (1 - event.peak))
    velocity = np.sin(np.pi / 2 * np.clip(progress, 0, 1))
    if role == "follow":
        return _gain(data, 0.48 + 0.52 * velocity ** 2)
    if role == "edge":
        frequency = event.edge_hz * (0.42 + 0.58 * velocity)
        phase = np.cumsum(frequency) * (2 * np.pi / rate)
        edge = np.sin(phase) * velocity ** 7 * event.edge_tone
        return _gain(data, velocity ** 2.5) + edge.reshape((len(data),) + (1,) * (data.ndim - 1))
    cutoff = layer.filter.cutoff
    low = sosfilt(biquad("bandpass", cutoff * 0.48, rate, layer.filter.resonance), data, axis=0)
    high = sosfilt(biquad("bandpass", cutoff * 1.7, rate, layer.filter.resonance), data, axis=0)
    return _gain(low, (1 - velocity) * velocity ** 3) + _gain(high, velocity ** 4)


def _gain(data, envelope):
    return data * envelope.reshape((len(data),) + (1,) * (data.ndim - 1))
