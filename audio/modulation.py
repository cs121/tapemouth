import numpy as np


def cycle_rate(frequency, length, rate, loop):
    if not loop:
        return frequency
    return round(frequency * length / rate) * rate / length


def tremolo(data, settings, rate, loop=False):
    if not settings.tremolo:
        return data
    frequency = cycle_rate(settings.rate, len(data), rate, loop)
    phase = np.arange(len(data)) * (2 * np.pi * frequency / rate)
    shape = (len(data),) + (1,) * (data.ndim - 1)
    return data * (1 - settings.tremolo * (1 - np.cos(phase)) / 2).reshape(shape)
