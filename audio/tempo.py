"""Tempo and beats of a recording from its onsets."""

import numpy as np

from audio.flex_time import LEAD, detect_markers

SLOWEST, FASTEST = 70, 180
HOP = 0.01  # seconds between two values of the onset curve
DELAY = 0.0105  # seconds from the peak of the curve to the stroke
STEADY = 0.035  # seconds the beats of an even tempo may lie beside their line


def onset_curve(data, rate):
    """How much louder the spectrum gets, every 10 ms."""
    mono = np.asarray(data, np.float32).mean(axis=1)
    hop, size = round(rate * HOP), 2 ** round(np.log2(rate * 0.043))
    mono = np.pad(mono, (size // 2, size))
    window, before, curve = np.hanning(size), None, []
    edges = np.unique((np.geomspace(40, min(12000, rate * 0.45), 41) * size / rate).astype(int))
    weight = np.where(edges[:-1] * rate / size < 130, 4.0, 1.0)  # the kick tells the beat from the off-beat
    count = (len(mono) - size) // hop
    for first in range(0, count, 512):
        index = (first + np.arange(min(512, count - first)))[:, None] * hop + np.arange(size)
        bands = np.add.reduceat(np.abs(np.fft.rfft(mono[index] * window, axis=1)) ** 2, edges[:-1], axis=1)
        levels = np.log10(bands + 1e-6)
        rise = np.diff(np.concatenate((levels[:1] if before is None else before, levels)), axis=0)
        curve.append(np.maximum(rise, 0) @ weight)
        before = levels[-1:]
    curve = np.concatenate(curve) if curve else np.zeros(1)
    around = np.convolve(curve, np.ones(41) / 41, mode="same")
    return np.maximum(curve - around, 0) / (curve.std() + 1e-9)


def track_beats(data, rate, bpm=None):
    """Seconds of the beats of a recording whose tempo may drift, or None without a pulse.

    Dynamic programming (Ellis 2007): beats lie on onsets, and neighbouring distances resemble the usual one.
    """
    curve = onset_curve(data, rate)
    if len(curve) < 400 or curve.max() <= 0:
        return None
    reach, places = round(5 / HOP), np.arange(0, len(curve), 100)

    def repeats(place, lags):
        """How well the ten seconds around a place repeat after so many values."""
        part = curve[max(0, place - reach):place + reach]
        part = part - part.mean()
        return np.array([part[lag:] @ part[:-lag] + 0.5 * (part[2 * lag:] @ part[:-2 * lag]) for lag in lags]) / (part @ part + 1e-9)

    if bpm is None:
        lags = np.arange(round(60 / FASTEST / HOP), round(60 / 60 / HOP) + 1)
        prior = np.exp(-0.5 * (np.log2(60 / (lags * HOP) / 115) / 0.9) ** 2)
        scores = np.array([repeats(place, lags) for place in places[::3]])
        if np.median(scores.max(axis=1)) < 0.25:  # noise reaches 0.15
            return None
        period = float(np.median(lags[(scores * prior).argmax(axis=1)]))
    else:
        period = 60 / bpm / HOP
    near = np.arange(max(2, round(period * 0.7)), round(period * 1.42) + 1)
    scores = np.array([repeats(place, near) for place in places])
    # The path of the tempo that repeats best and moves least.
    jump = 6 * np.abs(np.log2(near[:, None] / near)) ** 2 * 60
    total, back = scores[0], []
    for score in scores[1:]:
        options = total - jump
        back.append(options.argmax(axis=1))
        total = score + options.max(axis=1)
    chosen = [int(total.argmax())]
    for row in reversed(back):
        chosen.append(int(row[chosen[-1]]))
    found = near[chosen[::-1]].astype(float)
    local = np.interp(np.arange(len(curve)), places, np.convolve(np.pad(found, 2, mode="edge"), np.ones(5) / 5, mode="valid"))
    smooth = np.convolve(curve, np.exp(-0.5 * (np.arange(-3, 4) / 1.2) ** 2), mode="same")
    steps = np.arange(round(period / 2), round(period * 2) + 1)
    best, link = smooth.copy(), np.full(len(curve), -1)
    for at in range(steps[0], len(curve)):
        choices = at - steps
        usable = choices >= 0
        values = best[choices[usable]] - 90 * np.log(steps[usable] / local[at]) ** 2
        chosen = values.argmax()
        if values[chosen] > 0:
            best[at] += values[chosen]
            link[at] = choices[usable][chosen]
    at = len(best) - round(period) + best[-round(period):].argmax()
    beats = []
    while at >= 0:
        beats.append(at)
        at = link[at]
    beats = np.array(beats[::-1])
    loud = np.flatnonzero(smooth > 0.15 * smooth.max())
    beats = beats[(beats >= loud[0] - period / 2) & (beats <= loud[-1] + period / 2)]
    if len(beats) < 8:
        return None
    # A peak between two values of the curve.
    inner = np.clip(beats, 1, len(smooth) - 2)
    a, b, c = smooth[inner - 1], smooth[inner], smooth[inner + 1]
    bend = a - 2 * b + c
    return (inner + np.where(bend < -1e-9, np.clip(0.5 * (a - c) / np.where(bend < -1e-9, bend, 1), -0.5, 0.5), 0)) * HOP + DELAY


def is_steady(beats):
    """Whether an even tempo describes the beats. Some of them may be missed or guessed."""
    distance = np.median(np.diff(beats))
    count = np.round((beats - beats[0]) / distance) if np.ptp(np.diff(beats)) < 0.2 * distance else np.arange(len(beats))
    line = np.polyfit(count, beats, 1)
    for _ in range(3):
        away = np.abs(beats - np.polyval(line, count))
        near = away <= max(STEADY / 2, np.percentile(away, 80))
        line = np.polyfit(count[near], beats[near], 1)
    return np.mean(np.abs(beats - np.polyval(line, count)) < STEADY) > 0.85


def tempo_map(beats, group=4):
    """[(number of the beat, tempo)] that puts every `group`-th beat on its grid line. Single beats may still breathe."""
    marks = list(range(0, len(beats) - 1, group))
    if len(marks) > 1 and len(beats) - 1 - marks[-1] < group / 2:
        marks.pop()
    marks.append(len(beats) - 1)
    return [(first, float(np.clip(60 * (last - first) / (beats[last] - beats[first]), 40, 300))) for first, last in zip(marks, marks[1:])]


def estimate_tempo(data, rate):
    """Return (beats per minute, seconds of the first beat), or None without a steady pulse.

    Onsets that repeat with a period add up in phase. Eighths and sixteenths are counted too, so that off-beats
    support a tempo instead of cancelling it.
    """
    markers = detect_markers(data, rate, 0.7)
    if len(markers) < 4:
        return None
    times = np.array([marker.source + LEAD for marker in markers])
    window = round(0.03 * rate)
    level = np.abs(data).max(axis=1)
    weights = np.sqrt([level[round(time * rate):round(time * rate) + window].max(initial=0) for time in times])
    weights /= weights.sum()

    def pulse(tempi, division):
        turns = 2j * np.pi * division * np.multiply.outer(np.asarray(tempi) / 60, times)
        return np.exp(turns) @ weights

    def strength(tempi):
        score = 1.2 * np.abs(pulse(tempi, 1)) + np.abs(pulse(tempi, 2)) + 0.6 * np.abs(pulse(tempi, 4))
        return score * np.exp(-0.5 * (np.log2(np.asarray(tempi) / 115) / 1.1) ** 2)

    span = max(times[-1] - times[0], 1)
    coarse = np.arange(SLOWEST, FASTEST, min(0.5, 3 / span))
    best = coarse[np.argmax(strength(coarse))]
    fine = np.arange(best - 1, best + 1, 0.01)
    bpm = float(fine[np.argmax(strength(fine))])
    beat, eighth = pulse([bpm], 1)[0], pulse([bpm], 2)[0]
    if max(abs(beat), abs(eighth)) < 0.6:
        return None
    if abs(bpm - round(bpm)) < 0.12:
        bpm = float(round(bpm))
        beat, eighth = pulse([bpm], 1)[0], pulse([bpm], 2)[0]
    if abs(beat) >= 0.35:
        phase = np.angle(beat) / (2 * np.pi)
    else:  # on-beats and off-beats are equally strong: the first onset decides
        phase = np.angle(eighth) / (4 * np.pi)
        first = (times[0] * bpm / 60 - phase) % 1
        phase += 0.5 if 0.25 < first < 0.75 else 0
    return round(bpm, 2), float(phase % 1 * 60 / bpm)
