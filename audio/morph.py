"""Steps between two recordings. Neighbouring steps swing together, so the engine only has to fade between two of them."""

from math import ceil, log2

import numpy as np
from scipy.signal import istft, resample, stft

STEPS = 9
MAX_SECONDS = 30
FLOOR = 1e-4  # of the loudest partial, -80 dB
DRIFT, RETURN = 1.5 * np.pi, 0.6  # how far two partials may run apart, and how fast they come back per window
REACH = 3  # bins on either side of a peak that decide how far apart the two sounds are there


def first_sound(audio):
    level = np.abs(audio).max(axis=1)
    return int(np.argmax(level > 0.01 * level.max())) if len(level) and level.max() > 0 else 0


def matched(other, factor, begin):
    """The second recording read `factor` times as fast. Its sound begins at frame `begin`."""
    size = max(2, round(len(other) / factor))
    padded = np.pad(other, ((0, 2 ** ceil(log2(len(other) + 1024)) - len(other)), (0, 0)))  # the end must not touch the beginning
    other = resample(padded, max(2, round(len(padded) / factor)), axis=0)[:size]
    late = begin - first_sound(other)
    return np.pad(other, ((late, 0), (0, 0))) if late > 0 else other[-late:]


def filled(audio, frames, rate):
    """Silence behind the end. A recording that stops abruptly does so without a click."""
    audio = audio[:frames].copy()
    if len(audio) < frames and (fade := min(len(audio), rate // 200)):
        audio[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return np.pad(audio, ((0, frames - len(audio)), (0, 0)))


def turns(a, b):
    """How far the partials of `b` are ahead of those of `a`, followed through time. All bins of a partial turn alike.
    Partials that differ in pitch run apart. They lose whole turns on the way, or neighbouring steps would cancel out."""
    cross = (b * a.conj()).sum(axis=0)
    level = np.sqrt((np.abs(a) ** 2).sum(axis=0) * (np.abs(b) ** 2).sum(axis=0))
    both = (np.abs(a) ** 2).sum(axis=0) + (np.abs(b) ** 2).sum(axis=0) + level
    kernel = np.ones(2 * REACH + 1)
    lost, goal = np.zeros(len(cross)), np.zeros(len(cross))
    bins, before, result = np.arange(len(cross)), np.zeros(len(cross)), np.empty(cross.shape)
    for t in range(cross.shape[1]):
        near = np.convolve(cross[:, t], kernel, mode="same")
        height = np.pad(both[:, t], 2)
        peak = height[2:-2]
        peaks = np.flatnonzero((peak > height[1:-3]) & (peak >= height[3:-1]) & (peak > height[:-4]) & (peak >= height[4:]))
        if len(peaks):
            owner = peaks[np.searchsorted((peaks[1:] + peaks[:-1]) / 2, bins)]
            before = (before + np.angle(near * np.exp(-1j * before)))[owner]
        goal = np.where(np.abs(before - goal) > DRIFT, 2 * np.pi * np.round(before / (2 * np.pi)), goal)
        lost += np.clip(goal - lost, -RETURN, RETURN)
        result[:, t] = before - lost
    return result


def morph_steps(first, second, rate, factor):
    """[audio] from the first recording to the second one, all of the same length. `factor` tunes the second to the first."""
    begin = first_sound(first)
    second = matched(second, factor, begin)
    frames = max(len(first), len(second))
    first, second = filled(first, frames, rate), filled(second, frames, rate)
    size = 2 ** round(log2(rate * 0.043))
    options = dict(nperseg=size, noverlap=size - size // 8)
    a, b = (stft(x.T, **options)[2] for x in (first, second))
    ahead = turns(a, b)
    left, right = np.abs(a), np.abs(b)
    floor = FLOOR * max(left.max(), right.max(), 1e-9)
    from_first = (left ** 2).sum(axis=0) >= (right ** 2).sum(axis=0)
    unit_a, unit_b = a / np.maximum(left, 1e-12), b / np.maximum(right, 1e-12)
    low, high = np.log(left + floor), np.log(right + floor)
    power_a, power_b = ((x ** 2).sum(axis=(0, 1)) + floor ** 2 for x in (left, right))
    place = np.arange(frames)
    heard = np.clip((place - begin) / max(1, rate // 500) + 1, 0, 1)[:, None]  # the window would let an attack be heard early
    steps = [first]
    for m in np.linspace(0, 1, STEPS)[1:-1]:
        level = np.exp((1 - m) * low + m * high) - floor ** (1 - m) * floor ** m
        turn = np.where(from_first, unit_a * np.exp(1j * m * ahead), unit_b * np.exp(1j * (m - 1) * ahead))
        wanted = np.exp((1 - m) * np.log(power_a) + m * np.log(power_b))
        gain = np.sqrt(np.minimum(wanted / np.maximum((level ** 2).sum(axis=(0, 1)), 1e-20), 16))
        audio = istft(level * gain * turn, **options)[1].T[:frames]
        audio = np.pad(audio, ((0, frames - len(audio)), (0, 0)))
        steps.append(audio * heard + ((1 - m) * first + m * second) * (1 - heard))
    return [np.asarray(step, np.float32) for step in (*steps, second)]
