import numpy as np


def grain_window(size, shape):
    if shape == "hann":
        return np.hanning(size)
    return 1 - np.abs(np.linspace(-1, 1, size))


def read_grain(source, source_frames, indices):
    indices = indices % (len(source) - 1)
    return np.column_stack([np.interp(indices, source_frames, channel) for channel in source.T])


def synthesize(layer, length, rate, rng, source=None, source_rate=None, position_lfo=None):
    output = np.zeros((length, 1 if source is None else source.shape[1]))
    size = max(2, round(layer.grain_size * rate))
    hop = max(1, round(rate / layer.density))
    frames = np.arange(size)
    window = grain_window(size, layer.grain_envelope)
    if source is not None:
        source_period = len(source)
        source_frames = np.arange(source_period + 1)
        source = np.concatenate((source, source[:1]), axis=0)
    for start in range(0, length, hop):
        pitch = 2 ** ((layer.pitch + rng.uniform(-layer.pitch_spread, layer.pitch_spread)) / 12)
        position = layer.position + rng.uniform(-layer.position_spread, layer.position_spread)
        if position_lfo is not None:
            speed, amount, phase = position_lfo
            position += amount * np.sin(2 * np.pi * speed * start / rate + phase)
        position = np.clip(position, 0, 1)
        count = min(size, length - start)
        if source is None:
            grain = np.sin(2 * np.pi * (position + frames[:count] * pitch * layer.frequency / rate))[:, None]
        else:
            indices = position * (source_period - 1) + frames[:count] * pitch * source_rate / rate
            grain = read_grain(source, source_frames, indices)
        output[start:start + count] += grain * window[:count, None]
    return output / max(1, size / hop)

