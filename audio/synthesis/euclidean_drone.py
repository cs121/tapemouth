import numpy as np

from audio.cancellation import check_cancelled
from audio.samples.sample_processor import select_region
from audio.synthesis.granular import grain_window, read_grain


def hit_steps(rhythm):
    return sorted((hit * rhythm.steps // rhythm.hits + rhythm.rotation) % rhythm.steps
                  for hit in range(rhythm.hits))


def modulation(rhythm, length, rate, attack, hold=0, values=(1,)):
    curve = np.zeros(length)
    step_length = length / rhythm.steps
    attack = max(1, min(round(attack * rate), round(step_length / 2)))
    hold = round(hold * step_length)
    frames = np.arange(min(length, round(step_length) + attack))
    shape = np.minimum(frames / attack, 1) * np.clip(
        1 - (frames - attack - hold) / max(1, step_length - hold), 0, 1) ** 2
    for index, step in enumerate(hit_steps(rhythm)):
        start = round(step * step_length)
        curve[(start + frames) % length] += shape * values[index % len(values)]
    return np.clip(curve, -1, 1)


def pad_source(frequency, rate):
    t = np.arange(4 * rate) / rate
    phase = 2 * np.pi * (round(4 * frequency) / 4) * t
    movement = 2 * np.pi * t / 4
    pad = (0.4 * np.sin(phase + 0.18 * np.sin(movement))
           + 0.24 * np.sin(2 * phase)
           + (0.1 + 0.04 * np.cos(movement)) * np.sin(3 * phase + 0.4)
           + 0.1 * np.sin(4 * phase + 0.24 * np.cos(2 * movement))
           + 0.07 * np.sin(7 * phase) + 0.04 * np.sin(11 * phase))
    return pad[:, None]


def crossfade_source(source, rate, seconds):
    count = min(round(seconds * rate), len(source) // 4)
    if not count:
        return source
    blended = source[:-count].copy()
    mix = np.linspace(0, 1, count, endpoint=False)[:, None]
    blended[:count] = source[-count:] * (1 - mix) + source[:count] * mix
    return blended


def synthesize(layer, length, rate, rng, source=None, source_rate=None, cancelled=None):
    synthesized = source is None
    if source is None:
        source, source_rate = pad_source(layer.frequency, rate), rate
    source = select_region(source, layer.start, layer.end, layer.reverse)
    if not synthesized or layer.start or layer.end != 1:
        source = crossfade_source(source, source_rate, layer.crossfade)
    source_length = len(source)
    source = np.concatenate((source, source[:1]), axis=0)
    source_frames = np.arange(source_length + 1)

    rhythms = layer.rhythms
    texture = modulation(rhythms.texture, length, rate, 0.05, 0.15) * layer.texture_depth
    bend = modulation(rhythms.bend, length, rate, 0.12, 0.25, (-1, 1))
    speed = 2 ** (bend * layer.bend_depth / 12)
    step_length = length / rhythms.transpose.steps
    intervals = np.zeros(length)
    for index, step in enumerate(hit_steps(rhythms.transpose)):
        start = round(step * step_length)
        intervals[start:round((step + 0.45) * step_length)] = layer.intervals[index % len(layer.intervals)]

    density = layer.density * (1 + texture / 7)
    running = np.cumsum(density / rate)
    count = max(1, round(running[-1]))
    pulses = (np.arange(count) + rng.uniform(0.15, 0.85, count)) * running[-1] / count
    starts = np.searchsorted(running, pulses)
    output = np.zeros((length, 2))
    for start in starts:
        check_cancelled(cancelled)
        mix = texture[start]
        seconds = layer.grain_size * (1 - 14 / 15 * mix) * rng.uniform(0.75, 1.25)
        size = max(3, min(length, round(seconds * rate)))
        position = (layer.position + start / length) * source_length
        spray = layer.position_spread + 1.96 * mix
        position += rng.uniform(-spray, spray) * source_rate
        semitones = layer.pitch + intervals[start]
        if layer.pitch_spread:
            semitones += rng.uniform(-layer.pitch_spread, layer.pitch_spread)
        pitch = 2 ** (semitones / 12)
        frames = (start + np.arange(size)) % length
        advance = np.r_[0, np.cumsum(speed[frames[:-1]])] * (pitch * source_rate / rate)
        grain = read_grain(source, source_frames, position + advance)
        pan = rng.uniform(-1, 1) * (layer.pan_spread + (1 - layer.pan_spread) * mix)
        balance = np.array([1 - max(pan, 0), 1 + min(pan, 0)])
        gain = 1 / np.sqrt(max(0.1, density[start] * size / rate * 0.375))
        output[frames] += grain * grain_window(size, layer.grain_envelope)[:, None] * balance * gain
    return output
