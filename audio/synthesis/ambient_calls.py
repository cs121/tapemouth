from functools import lru_cache

import numpy as np
from scipy.signal import butter, sosfilt

from audio.cancellation import check_cancelled
from audio.filters import biquad, filter_blocks
from audio.synthesis import granular
from models.layer import GranularLayer


def synthetic_call(frequency, rate, length, rng):
    time = np.arange(length) / rate
    progress = np.arange(length) / max(1, length - 1)
    speed = frequency * (1.18 - 0.62 * progress + 0.09 * np.sin(12 * time + rng.uniform(0, 6)))
    phase = 2 * np.pi * np.cumsum(speed) / rate
    voice = np.sin(phase + 1.1 * np.sin(phase * 2.13)) + 0.31 * np.sin(phase * 3.84)
    breath = sosfilt(butter(2, [280, 1900], btype="bandpass", fs=rate, output="sos"), rng.normal(size=length))
    return (0.45 * voice * (0.6 + 0.4 * np.sin(33 * time) ** 2) + 0.25 * breath)[:, None]


def render_call(layer, frames, rate, rng, data=None, source_rate=None, cancelled=None):
    pitch = max(-24, min(24, layer.pitch + rng.uniform(-layer.event_detune, layer.event_detune)))
    if data is None:
        data = synthetic_call(layer.frequency, rate, frames, rng)
        source_rate = rate
    phase = rng.uniform(0, 2 * np.pi) if (layer.grain_lfo or layer.filter_lfo or layer.pan_lfo) else 0
    if layer.mode == "granular":
        grains = GranularLayer(grain_size=layer.grain_size, density=layer.grain_density, position=0.36,
                               position_spread=layer.grain_spray, pitch=pitch, pitch_spread=3)
        position_lfo = (layer.lfo_rate, 0.42 * layer.grain_lfo, phase) if layer.grain_lfo else None
        voice = granular.synthesize(grains, frames, rate, rng, data, source_rate, position_lfo)
    else:
        step = source_rate / rate * 2 ** (pitch / 12)
        indices = np.arange(min(frames, max(1, int(np.ceil(len(data) / step))))) * step
        source_frames = np.arange(len(data))
        voice = np.column_stack([np.interp(indices, source_frames, channel) for channel in data.T])
    cutoff = min(rate * 0.42, 4700 * (0.13 ** layer.distance) * rng.uniform(0.72, 1.17))
    if layer.filter_lfo:
        def coefficients(start):
            modulation = np.sin(2 * np.pi * layer.lfo_rate * start / rate + phase)
            return biquad("lowpass", cutoff * 2 ** (layer.filter_lfo * modulation), rate, 0.707)

        voice = filter_blocks(voice, coefficients, rate, cancelled=cancelled)
    else:
        voice = sosfilt(butter(2, cutoff, fs=rate, output="sos"), voice, axis=0)
    time = np.arange(len(voice)) / rate
    duration = len(voice) / rate
    attack = max(1 / rate, min(0.12 + layer.distance * 0.4, duration * 0.3))
    release = max(1 / rate, min(0.24, duration * 0.34))
    envelope = np.minimum(1, np.minimum(time / attack, time[::-1] / release))
    pan = np.clip(rng.uniform(-0.8, 0.8) + layer.pan_lfo * np.sin(2 * np.pi * layer.lfo_rate * time + phase),
                  -1, 1)
    balance = np.column_stack((1 - np.maximum(pan, 0), 1 + np.minimum(pan, 0)))
    return voice * envelope[:, None] * balance * (1 - 0.55 * layer.distance)


def synthesize(layer, length, rate, rng, samples, cancelled=None):
    output = np.zeros((length, 2))
    if not layer.events_per_minute:
        return output
    capacity = max(1, round(rate * layer.event_length))
    count = min(length, max(1, round(length / rate * layer.events_per_minute / 60)))
    span = max(0, length - min(capacity, max(1, length // 2)))
    starts = ((np.arange(count) + rng.uniform(0.12, 0.84, count)) * span / count).astype(int)
    ids = list(dict.fromkeys([sample for sample in (layer.sample_id, *layer.sample_pool) if sample]))
    load_sample = lru_cache(maxsize=4)(samples.load)
    for start in starts:
        check_cancelled(cancelled)
        frames = min(capacity, length - start)
        if ids:
            sample_id = ids[int(rng.integers(len(ids)))]
            data, source_rate = load_sample(sample_id)
        else:
            data, source_rate = None, None
        voice = render_call(layer, frames, rate, rng, data, source_rate, cancelled)
        output[start:start + len(voice)] += voice
    return output

