import numpy as np
from scipy.signal import resample

from audio.samples.stretch import stretch


def select_region(data, start, end, reverse=False, random_start=0, rng=None):
    start_frame = min(int(start * len(data)), len(data) - 1)
    end_frame = max(start_frame + 1, int(end * len(data)))
    if random_start and end_frame - start_frame > 1:
        start_frame += int(rng.integers(0, 1 + int((end_frame - start_frame - 1) * random_start)))
    data = data[start_frame:end_frame]
    return data[::-1] if reverse else data


def process(data, source_rate, layer, length, rate, rng):
    data = select_region(data, layer.start, layer.end, layer.reverse, layer.random_start, rng)
    target_frames = max(1, round(len(data) * rate / source_rate / 2 ** (layer.pitch / 12)))
    if len(data) != target_frames:
        data = resample(data, target_frames, axis=0)
    if layer.stretch != 1:
        data = stretch(data, layer.stretch, rate, limit=length)
    if layer.loop:
        data = data[np.arange(length) % len(data)]
    else:
        data = data[:length]
    if layer.fade_in or layer.fade_out:
        data = data.copy()
        for seconds, fade_out in ((layer.fade_in, False), (layer.fade_out, True)):
            count = min(len(data), round(seconds * rate))
            if count:
                segment = data[::-1] if fade_out else data
                segment[:count] *= (np.arange(count) / count)[:, None]
    return data



