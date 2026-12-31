"""Wavetables: 64 single cycles each, drawn as spectra, and stored with fewer harmonics for higher notes."""

import numpy as np

from audio.stream_cache import cache_for
from models.instrument import DRAWN, WAVETABLES

SIZE, FRAMES, HARMONICS, LEVELS = 2048, 64, 512, 19  # as in native/oscillators.h
VERSION = 1
NUMBER = np.arange(1, HARMONICS + 1)
VOWELS = ((730, 1090, 2440), (530, 1840, 2480), (270, 2290, 3010), (570, 840, 2410), (300, 870, 2240))  # a e i o u


def positions():
    return np.linspace(0, 1, FRAMES)[:, None]


def between(stages, at):
    """Blend a list of spectra along the positions."""
    place = at * (len(stages) - 1)
    first = np.minimum(place.astype(int), len(stages) - 2)
    part = place - first
    stages = np.stack(stages)
    return stages[first[:, 0]] * (1 - part) + stages[first[:, 0] + 1] * part


def peaks(centers, width, levels, tilt=1.0):
    """Formants on a falling spectrum. Centers are harmonics."""
    shape = sum(level * np.exp(-((NUMBER - center) / (width * np.sqrt(center))) ** 2) for center, level in zip(centers, levels))
    return shape / NUMBER ** tilt


def shapes():
    odd = NUMBER % 2 == 1
    sine = (NUMBER == 1) * 1.0
    triangle = np.where(odd, np.where(NUMBER % 4 == 1, 1.0, -1.0) * 0.81 / NUMBER ** 2, 0)
    saw = np.where(odd, 1.0, -1.0) * 0.64 / NUMBER
    square = np.where(odd, 1.27 / NUMBER, 0)
    return between([sine, triangle, saw, square], positions()) * -1j


def spectra(name):
    """Complex amplitudes [frame, harmonic] of a factory table."""
    at, rng = positions(), np.random.default_rng(WAVETABLES.index(name) + 1)
    phases = np.exp(2j * np.pi * rng.random(HARMONICS))
    saw = -1j / NUMBER
    if name == "Basic Shapes":
        return shapes()
    if name == "Pulse Width":
        width = 0.5 - 0.46 * at
        return saw * (1 - np.exp(-2j * np.pi * NUMBER * width))
    if name == "Harmonic Sweep":
        edge = 2 ** (at * 7)
        return saw * np.clip(edge + 1 - NUMBER, 0, 1)
    if name == "Resonant Saw":
        peak = 1.5 * 2 ** (at * 6)
        return saw / np.sqrt(1 + (NUMBER / peak) ** 6) * (1 + 6 * np.exp(-((NUMBER - peak) / (0.4 + 0.12 * peak)) ** 2))
    if name == "Vowels":
        return -1j * between([peaks([f / 110 for f in vowel], 0.42, (1, 0.7, 0.5), 0.5) + 0.05 / NUMBER for vowel in VOWELS], at)
    if name == "Choir":
        stages = [peaks([f / 130 for f in vowel], 0.6, (1, 0.6, 0.35), 0.6) + 0.12 / NUMBER ** 1.3 for vowel in (VOWELS[4], VOWELS[3], VOWELS[0])]
        return between(stages, at) * phases
    if name in ("Digital FM", "Metal"):
        time, ratio = np.arange(SIZE) / SIZE, 2 if name == "Digital FM" else 7
        index = 6 * at if name == "Digital FM" else 4 * at
        extra = 0 if name == "Digital FM" else 0.8 * at * np.sin(2 * np.pi * 11 * time)
        return from_cycles(np.sin(2 * np.pi * time + index * np.sin(2 * np.pi * ratio * time) + extra))
    if name == "Organ":
        bars = np.zeros((4, HARMONICS))
        for row, levels in enumerate(({1: 1}, {1: 1, 2: 0.8, 3: 0.5}, {1: 0.9, 2: 0.9, 3: 0.7, 4: 0.6, 6: 0.4},
                                      {1: 0.8, 2: 0.8, 3: 0.8, 4: 0.7, 5: 0.5, 6: 0.6, 8: 0.6, 12: 0.3, 16: 0.3})):
            for number, level in levels.items():
                bars[row, number - 1] = level
        return between(list(bars), at) * -1j
    if name == "Glass":
        stages = [np.isin(NUMBER, picks) / NUMBER ** 0.55 for picks in ((1, 5), (1, 5, 9, 14), (1, 4, 9, 16, 25), (1, 6, 13, 22, 33, 46))]
        return between(stages, at) * phases
    if name == "Growl":
        stages = [peaks([c, 2.7 * c, 6.1 * c], 0.35, (1, 0.9, 0.6), 0.35) + 0.25 / NUMBER for c in (2, 4, 7, 5, 11, 8, 16)]
        return between(stages, at) * np.exp(1j * 0.03 * NUMBER ** 1.5)
    if name == "Sync Sweep":
        time, ratio = np.arange(SIZE) / SIZE, 1 + 5 * at
        return from_cycles((2 * ((time * ratio) % 1) - 1) * np.minimum(1, 14 * (1 - time)))
    if name == "Hollow":
        return np.where(NUMBER % 2 == 1, 1 / NUMBER ** (2.4 - 1.5 * at), 0.4 * at / NUMBER ** 1.5) * phases
    if name == "Spectral":
        comb = 0.5 + 0.5 * np.cos(2 * np.pi * NUMBER / (3 + 14 * at))
        return comb ** 3 / NUMBER ** 0.7 * phases * np.exp(-NUMBER / 90)
    if name == "Digital Dust":
        stages = [rng.random(HARMONICS) ** 5 / NUMBER ** (1.1 - 0.12 * row) for row in range(6)]
        stages[0] = (NUMBER <= 3) / NUMBER
        return between(stages, at) * phases
    # Bright Stack: octaves and fifths of a saw that enter one by one
    stages = [np.where(NUMBER % step == 0, step / NUMBER, 0) for step in (1, 2, 3, 4, 8)]
    levels = np.clip(at * 5 - np.arange(5) + 1, 0, 1) / np.arange(1, 6) ** 0.5
    return (levels @ np.stack(stages)) * -1j


def drawn(name):
    """Spectra a player has drawn. A digit is a level from silence over -28 dB to full, in steps of 2 dB."""
    digits = np.array([[int(digit, 16) for digit in row] for row in name.removeprefix(DRAWN).split("-")])
    levels = np.where(digits > 0, 10.0 ** ((digits - 15) / 10), 0)
    stages = np.pad(levels, ((0, 0), (0, HARMONICS - levels.shape[1])))
    return (stages if len(stages) == 1 else between(list(stages), positions())) * -1j


def from_cycles(cycles):
    """The harmonics of drawn or recorded cycles of any length."""
    cycles = np.atleast_2d(np.asarray(cycles, float))
    found = np.fft.rfft(cycles, axis=1)[:, 1:HARMONICS + 1] / cycles.shape[1] * 2
    return np.pad(found, ((0, 0), (0, HARMONICS - found.shape[1])))


def pack(harmonics):
    """All levels of the table, each frame as loud as the others: float32 [level, frame, sample]."""
    power = np.sqrt((np.abs(harmonics) ** 2).sum(axis=1, keepdims=True) / 2)
    full = np.zeros((len(harmonics), SIZE // 2 + 1), complex)
    full[:, 1:HARMONICS + 1] = harmonics * 0.45 / np.maximum(power, 1e-9) * (power > 1e-6)
    loudest = np.abs(np.fft.irfft(full, SIZE, axis=1) * SIZE / 2).max(axis=1, keepdims=True)
    full *= np.minimum(1, 1.6 / np.maximum(loudest, 1e-9))
    table = np.empty((LEVELS, len(harmonics), SIZE), np.float32)
    for level in range(LEVELS):
        part = full.copy()
        part[:, int(HARMONICS / 2 ** (level / 2)) + 1:] = 0
        table[level] = np.fft.irfft(part, SIZE, axis=1) * SIZE / 2
    return table


def recorded(audio):
    """Cut an imported file into cycles. Tables have 2048 or 256 samples per cycle, everything else is one cycle."""
    mono = np.asarray(audio, float).reshape(len(audio), -1).mean(axis=1)
    if len(mono) < 8:
        raise ValueError("The file is too short for a wavetable.")
    length = next((size for size in (2048, 1024, 512, 256) if len(mono) % size == 0), None)
    if length is None or len(mono) < length:
        if len(mono) > 8192:
            raise ValueError("A wavetable is a single cycle, or cycles of 2048 samples behind each other.")
        length = len(mono)
    cycles = mono.reshape(-1, length)
    if len(cycles) > 256:
        cycles = cycles[np.linspace(0, len(cycles) - 1, 256).round().astype(int)]
    return from_cycles(cycles)


def harmonics_of(name, samples=None):
    if name in WAVETABLES:
        return spectra(name)
    return drawn(name) if name.startswith(DRAWN) else recorded(samples.load_arrangement(name)[0])


def table(name, samples=None):
    return pack(harmonics_of(name, samples))


def table_file(name, samples):
    """The path of the finished table. The engine reads the numbers in their order, whatever the file calls them."""
    return cache_for(samples).file(("wavetable", VERSION, name), lambda _: table(name, samples).reshape(-1, 2))[0]
