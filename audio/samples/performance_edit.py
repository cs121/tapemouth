import numpy as np
from scipy.signal import resample

from audio.mixer import finalize


def transient_slices(data, rate, threshold_db, pre_ms, post_ms, separation_ms):
    """Return non-overlapping source-frame ranges with their onset frames."""
    if not len(data):
        return []
    hop = max(1, round(rate * 0.002))
    batch = hop * max(1, 262144 // hop)
    peaks = []
    for start in range(0, len(data), batch):
        block = data[start:start + batch]
        frames = np.max(np.abs(block), axis=1)
        peaks.append(np.maximum.reduceat(frames, np.arange(0, len(frames), hop)))
    envelope = np.concatenate(peaks)
    peak = float(envelope.max())
    if peak == 0:
        return []
    gate = peak * 10 ** (-threshold_db / 20)
    above = envelope >= gate
    previous = np.pad(above[:-1], (1, 0))
    # A new attack can also emerge above the gate before the preceding sound has decayed.
    recent = np.zeros_like(envelope)
    for delay in range(1, min(6, len(envelope))):
        np.maximum(recent[delay:], envelope[:-delay], out=recent[delay:])
    attacks = above & (~previous | (envelope >= 2.25 * recent))
    separation = max(1, round(rate * separation_ms / (1000 * hop)))
    onsets = []
    for index in np.flatnonzero(attacks):
        if not onsets or index - onsets[-1] >= separation:
            onsets.append(int(index))
    before = round(rate * pre_ms / 1000)
    after = round(rate * post_ms / 1000)
    starts = [max(0 if index == 0 else (onsets[index - 1] + attack) * hop // 2, attack * hop - before)
              for index, attack in enumerate(onsets)]
    hold = max(1, round(rate * 0.018 / hop))
    result = []
    for index, attack in enumerate(onsets):
        end_bin = onsets[index + 1] if index + 1 < len(onsets) else len(envelope)
        quiet = envelope[attack:end_bin] < gate * 0.5
        edges = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
        for first, last in zip(edges[::2], edges[1::2]):
            if last - first >= hold:
                end_bin = attack + first
                break
        next_start = starts[index + 1] if index + 1 < len(starts) else len(data)
        end = min(next_start, end_bin * hop + after)
        if end > starts[index]:
            result.append((starts[index], end, attack * hop))
    return result


def loop_segments(data, loop):
    if loop.end > len(data):
        raise ValueError("The loop exceeds its source.")
    region = data[loop.start:loop.end]
    count = loop.crossfade_frames
    if not count:
        return region[:0], region
    if count == 1:
        gain = np.array([0.5], dtype=np.float32)
    else:
        gain = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, count))).astype(np.float32)
    transition = region[-count:] * (1 - gain[:, None]) + region[:count] * gain[:, None]
    return transition, region[count:-count]


def loop_cycle(data, loop):
    transition, middle = loop_segments(data, loop)
    return np.concatenate((transition, middle)) if len(transition) else middle


def loop_seam(data, loop, frames):
    transition, middle = loop_segments(data, loop)
    left = middle[-frames:]
    if len(left) < frames:
        left = np.concatenate((transition[-(frames - len(left)):], left))
    right = transition[:frames]
    if len(right) < frames:
        right = np.concatenate((right, middle[:frames - len(right)]))
    return np.concatenate((left, right)), len(left)


def render_loop(data, loop, settings):
    cycle = loop_cycle(data, loop)
    if loop.sample_rate != settings.sample_rate:
        # Fourier resampling treats the cycle as periodic at both ends.
        length = max(1, round(len(cycle) * settings.sample_rate / loop.sample_rate))
        cycle = resample(cycle, length, axis=0)
    else:
        cycle = cycle.copy()
    if settings.channels == 2 and cycle.shape[1] == 1:
        cycle = np.repeat(cycle, 2, axis=1)
    return finalize(cycle, settings.model_copy(update={"fade_in": 0, "fade_out": 0, "tail_seconds": 0}))
