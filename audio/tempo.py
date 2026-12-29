"""Tempo of a recording from its onsets."""

import numpy as np

from audio.flex_time import LEAD, detect_markers

SLOWEST, FASTEST = 70, 180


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
