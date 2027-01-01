"""Physical models of instruments without free recordings. They run while the package is built and deliver recordings.

Every model returns (samples, loop): loop is None or the first and last frame of a seamless loop."""

import numpy as np

RATE = 44100
DRAWBARS = (-12, 7, 0, 12, 19, 24, 28, 31, 36)  # semitones of the nine drawbars from 16' to 1'
REGISTRATIONS = {"organ-full": "868600400", "organ-dark": "848000000", "organ-jazz": "888000000", "organ-rock": "888864568",
                 "organ-gospel": "888800008", "organ-ballad": "008530004"}


def hertz(key):
    return 440 * 2 ** ((key - 69) / 12)


def seconds(length):
    return np.arange(round(length * RATE)) / RATE


def noise(rng, length, shape):
    """Noise that repeats without a seam. `shape` gives the level at each frequency."""
    frames = round(length * RATE)
    bins = np.fft.rfftfreq(frames, 1 / RATE)
    sound = np.fft.irfft(shape(bins) * np.exp(2j * np.pi * rng.random(len(bins))), frames)
    return sound / (np.sqrt(np.mean(sound ** 2)) + 1e-12)


def band(center, width):
    return lambda bins: np.exp(-0.5 * ((bins - center) / width) ** 2)


def drift(rng, length, fastest):
    """A slow random movement that repeats without a seam, about -1 to 1."""
    return noise(rng, length, lambda bins: (bins > 0) * (bins <= fastest)) / 2


def whole(frequency, length):
    """The nearest frequency that fits the loop."""
    return max(1, round(frequency * length)) / length


def held(tile, attack=0.0, start=None):
    """A steady tone: the first pass carries the attack, the second is the loop."""
    sound = np.concatenate([tile, tile])
    if attack:
        rise = seconds(attack)
        sound[:len(rise)] *= np.sin(np.pi / 2 * rise / attack) ** 2
    if start is not None:
        sound[:len(start)] += start
    return sound, (len(tile), 2 * len(tile))


def ring(key, modes, rng, length, attack=0.0006):
    """Modes of a struck or plucked body: (ratio, level, seconds until -60 dB)."""
    time, sound = seconds(length), 0
    for ratio, level, fall in modes:
        frequency = hertz(key) * ratio
        if frequency < 0.45 * RATE:
            sound = sound + level * np.sin(2 * np.pi * frequency * time + rng.random() * 0.4) * np.exp(-6.91 * time / fall)
    return sound * np.minimum(1, time / attack)


def knock(rng, center, width, fall, length):
    """The short noise of a hammer, mallet or plectrum."""
    time = seconds(length)
    return noise(rng, length, band(center, width)) * np.exp(-6.91 * time / fall)


def string(key, rng, pluck, pickup, bright, sustain, stiffness, length):
    """A stiff string. The places where it is plucked and heard weaken some of its partials."""
    base, modes = hertz(key), []
    for number in range(1, int(min(90, 15000 / hertz(key))) + 1):
        level = np.sin(np.pi * number * pluck) * (np.sin(np.pi * number * pickup) if pickup else 1) / number ** 0.9
        level *= np.exp(-number * base / bright)
        fall = sustain * (110 / base) ** 0.5 / (1 + (number * base / 2600) ** 1.1)
        modes.append((number * np.sqrt(1 + stiffness * number ** 2), level, max(0.05, fall)))
    return ring(key, modes, rng, length)


# ------------------------------------------------------------------- keyboards
def organ(name):
    """Tonewheels: nine drawbars, foldback, crosstalk of the neighbouring wheels and contacts that close one after another."""
    def play(key, rng):
        length = 4.0 if key < 48 else 2.0
        time = seconds(length)
        tile, start = np.zeros(len(time)), np.zeros(len(time))
        for step, digit in zip(DRAWBARS, REGISTRATIONS[name]):
            wheel = key + step
            while hertz(wheel) > 5950:
                wheel -= 12
            while hertz(wheel) < 32:
                wheel += 12
            level = 10 ** (-3 * (8 - int(digit)) / 20) if digit != "0" else 0.003
            for shift, part in ((0, 1), (-1, 0.006), (1, 0.006), (12, 0.012), (19.02, 0.03 if hertz(wheel) < 65 else 0.006)):
                tone = level * part * np.sin(2 * np.pi * whole(hertz(wheel + shift), length) * time + 2 * np.pi * rng.random())
                tile += tone
                start -= tone * (time < 0.001 + 0.007 * rng.random())  # the contact has not closed yet
        return held(tile, start=start)
    return play


def clavinet(key, rng):
    sound = string(key, rng, 0.06, 0.17, 5200, 6, 1.5e-4, 3.5) + 0.35 * string(key, rng, 0.06, 0.07, 9000, 4, 1.5e-4, 3.5)
    tap = knock(rng, 1800, 900, 0.02, 0.06)
    sound[:len(tap)] += 0.02 * np.abs(sound).max() * tap
    return sound, None


def toy_piano(key, rng):
    sound = ring(key, ((1, 1, 1.9), (2.003, 0.12, 0.9), (6.27, 0.5, 0.5), (17.55, 0.2, 0.12)), rng, 2.2)
    tap = knock(rng, 1400, 700, 0.03, 0.08)
    sound[:len(tap)] += 0.09 * tap
    return sound, None


def music_box(key, rng):
    sound = ring(key, ((1, 1, 3.4), (1.0012, 0.35, 2.6), (6.27, 0.16, 0.5), (17.55, 0.05, 0.1)), rng, 3.4, 0.0003)
    tap = knock(rng, 5200, 2200, 0.008, 0.03)
    sound[:len(tap)] += 0.05 * tap
    return sound, None


# --------------------------------------------------------------- bars and strings
def gamelan(key, rng):
    beat = 1 + min(5 / hertz(key), 0.014)  # two instruments tuned a little apart
    modes = [(ratio * pair, level / 2, fall) for ratio, level, fall in ((1, 1, 4.5), (2.76, 0.4, 1.8), (5.4, 0.22, 0.8), (8.93, 0.1, 0.35))
             for pair in (beat ** -0.5, beat ** 0.5)]
    sound = ring(key, modes, rng, 4.5)
    tap = knock(rng, 2400, 1000, 0.02, 0.06)
    sound[:len(tap)] += 0.06 * tap
    return sound, None


def bells(key, rng):
    """Tuned hand bells: the twelfth is strong, every mode is a slightly split pair."""
    modes = [(ratio * pair, level / 2, fall) for ratio, level, fall in ((0.5, 0.08, 4), (1, 1, 5), (3, 0.45, 2.2), (4.2, 0.12, 1.2), (5.43, 0.16, 0.8),
                                                                        (8.1, 0.06, 0.4)) for pair in (0.9993, 1.0007)]
    return ring(key, modes, rng, 5.0), None


def metal_drops(key, rng):
    return ring(key, ((1, 1, 1.5), (1.007, 0.4, 1.2), (2.74, 0.55, 0.9), (5.37, 0.4, 0.5), (8.9, 0.2, 0.25)), rng, 1.8, 0.0003), None


def marimba(key, rng):
    fall = 1.5 * (262 / hertz(key)) ** 0.6
    sound = ring(key, ((1, 1, fall), (3.93, 0.25, fall / 4), (9.6, 0.08, fall / 10)), rng, 2.0, 0.001)
    tap = knock(rng, 500, 300, 0.03, 0.08)
    sound[:len(tap)] += 0.06 * tap
    return sound, None


def koto(key, rng):
    sound = string(key, rng, 0.07, None, 4200, 5, 4e-5, 3.5)
    tap = knock(rng, 3000, 1500, 0.012, 0.04)
    sound[:len(tap)] += 0.04 * np.abs(sound).max() * tap
    return sound, None


def harp(key, rng):
    return string(key, rng, 0.38, None, 2600, 7, 2e-5, 4.5), None


# ------------------------------------------------------------------------- winds
def blown(harmonics, air, width, chiff, wobble, attack):
    """A tone with breath around its partials, a noisy start and a pitch that never stands quite still."""
    def play(key, rng):
        length, base = 2.5, whole(hertz(key), 2.5)
        time = seconds(length)
        phase = 2 * np.pi * base * time + wobble * base / 60 * drift(rng, length, 5)
        swell = 1 + 0.06 * drift(rng, length, 4)
        tone = sum(level * np.sin(number * phase + number) for number, level in harmonics if number * base < 16000) * swell
        breath = sum(level * noise(rng, length, band(number * base, width * number * base)) for number, level in harmonics)
        hiss = noise(rng, length, lambda bins: (bins > 300) * np.exp(-bins / 3500))
        puff = knock(rng, 2.6 * base, base, chiff, 0.25)
        return held(tone + air * breath + 0.25 * air * hiss, attack, air * 2.5 * puff)
    return play


pan_flute = blown(((1, 1), (2, 0.03), (3, 0.16), (5, 0.05)), 0.16, 0.05, 0.12, 0.25, 0.045)
breath_lead = blown(((1, 1), (2, 0.42), (3, 0.3), (4, 0.1), (5, 0.07), (6, 0.03)), 0.12, 0.04, 0.16, 0.3, 0.06)
whistle = blown(((1, 1), (2, 0.02), (3, 0.006)), 0.05, 0.03, 0.05, 0.25, 0.05)
theremin = blown(((1, 1), (2, 0.5), (3, 0.24), (4, 0.15), (5, 0.07), (6, 0.04), (7, 0.02)), 0.004, 0.02, 0.02, 0.12, 0.02)


def sub(key, rng):
    """The ringing filter of an analog drum machine, slightly overdriven."""
    time = seconds(4.0)
    sound = np.tanh(1.5 * np.sin(2 * np.pi * hertz(key) * time) * np.exp(-6.91 * time / 7) + 0.06) - np.tanh(0.06)
    tap = knock(rng, 1500, 900, 0.008, 0.03)
    sound[:len(tap)] += 0.05 * tap
    sound[-4410:] *= np.linspace(1, 0, 4410)
    return sound, None


# ----------------------------------------------------------------------- effects
def sweep(frequency):
    return np.sin(2 * np.pi * np.cumsum(frequency) / RATE)


def moving_noise(rng, low, high, length, blocks=160):
    """Noise whose brightness moves from one frequency to another."""
    frames, hop = round(length * RATE), round(length * RATE) // blocks
    sound, window = np.zeros(frames + 2 * hop), np.hanning(2 * hop + 1)[:-1]
    for block in range(blocks):
        center = low * (high / low) ** (block / blocks)
        part = np.fft.irfft(np.fft.rfft(rng.standard_normal(2 * hop)) * band(center, 0.45 * center)(np.fft.rfftfreq(2 * hop, 1 / RATE)), 2 * hop)
        sound[block * hop:(block + 2) * hop] += window * part / (np.std(part) + 1e-9)
    return sound[:frames]


def blip(key, rng):
    return ring(key + 24, ((1, 1, 0.09), (2.76, 0.4, 0.05), (5.4, 0.15, 0.03)), rng, 0.14), None


def alarm(key, rng):
    """A horn that changes between two notes, twice a second."""
    time, sound = seconds(1.0), 0
    high = (time % 0.5) < 0.25
    edge = np.minimum(1, np.minimum(time % 0.25, 0.25 - time % 0.25) / 0.008)
    for number in range(1, 18):
        level = np.exp(-0.5 * ((number * hertz(key) - 1100) / 900) ** 2) + 0.15 / number
        for pitch, part in ((1.25, high), (1, ~high)):
            sound = sound + level * part * np.sin(2 * np.pi * whole(number * hertz(key) * pitch, 1.0) * time)
    return held(np.tanh(0.6 * sound * edge))


def laser(key, rng):
    time = seconds(0.45)
    path = hertz(key) * (0.8 + 13 * np.exp(-time / 0.055))
    return (sweep(path) + 0.5 * sweep(1.51 * path) + 0.12 * rng.standard_normal(len(time)) * np.exp(-time / 0.02)) * np.exp(-time / 0.1), None


def reactor(key, rng):
    time, base = seconds(4.0), hertz(key) / 4
    sound = sum(level * (1 + 0.4 * drift(rng, 4.0, 2)) * np.sin(2 * np.pi * whole(base * ratio, 4.0) * time + 6 * rng.random())
                for ratio, level in ((1, 1), (1.008, 0.7), (2, 0.6), (3, 0.35), (4.01, 0.3), (6, 0.14), (9.02, 0.08), (13.1, 0.04)))
    return held(sound + 0.35 * noise(rng, 4.0, lambda bins: np.exp(-bins / (3 * base)) * (bins > 20)))


def wind(key, rng):
    sound = sum(level * np.maximum(0, 1 + 1.6 * drift(rng, 6.0, 0.9)) * noise(rng, 6.0, band(center * hertz(key) / 262, width * center * hertz(key) / 262))
                for center, width, level in ((180, 0.5, 1), (420, 0.16, 0.8), (700, 0.1, 0.55), (1100, 0.1, 0.3), (2100, 0.3, 0.12)))
    return held(sound)


def coin(key, rng):
    modes = ((1, 1, 0.5), (2.005, 0.3, 0.3), (2.76, 0.25, 0.2), (5.4, 0.12, 0.1))
    first, second = ring(key + 11, modes, rng, 0.9), ring(key + 16, [(ratio, level, 1.6 * fall) for ratio, level, fall in modes], rng, 0.9)
    gap = round(0.075 * RATE)
    first[gap:] = first[gap:] * 0.25 + second[:-gap]
    return first, None


def power_up(key, rng):
    sound, modes = np.zeros(round(1.6 * RATE)), ((1, 1, 0.5), (2, 0.35, 0.35), (3, 0.2, 0.2), (5.4, 0.08, 0.1))
    for count, step in enumerate((0, 4, 7, 12, 16, 19, 24)):
        at, note = round(count * 0.085 * RATE), ring(key + step, modes, rng, 0.9)
        sound[at:at + len(note)] += note * (0.6 + 0.07 * count)
    time = seconds(0.65)
    sound[:len(time)] += 0.25 * sweep(hertz(key) * 2 ** (2 * time / 0.65)) * time / 0.65
    return sound, None


def servo(key, rng):
    length, base = 2.0, whole(hertz(key), 2.0)
    phase = 2 * np.pi * base * seconds(length) + 0.5 * drift(rng, length, 9)
    sound = sum(level * np.sin(number * phase + number) for number, level in ((1, 0.5), (2, 1), (3, 0.3), (6, 0.5), (11, 0.35), (12, 0.25), (23, 0.1))
                if number * base < 16000)
    return held(sound * (1 + 0.15 * np.sin(2 * np.pi * 24 * seconds(length))) + 0.12 * noise(rng, length, band(3200, 900)), 0.05)


def heartbeat(key, rng):
    time, sound = seconds(1.0), np.zeros(RATE)
    for at, level, depth in ((0.02, 1, 1), (0.31, 0.7, 1.25)):
        beat = np.maximum(0, time - at)
        thump = np.sin(2 * np.pi * hertz(key) / 5 * depth * (beat + 0.02 * (1 - np.exp(-beat / 0.02)))) * np.exp(-beat / 0.07) * (time > at)
        sound += level * (np.tanh(1.6 * thump) + 0.1 * np.exp(-beat / 0.02) * (time > at) * noise(rng, 1.0, band(140, 70)))
    return held(sound)


def rise(key, rng, falling=False):
    length = 6.0
    time = seconds(length) / length
    path = hertz(key) / 2 * 2 ** (2.6 * time ** 1.4)
    voices = sum(sweep(path * number * pitch) / number for pitch in (0.992, 1, 1.007) for number in (1, 2, 3, 4, 5, 6))
    sound = (0.35 * voices * time + moving_noise(rng, 250, 7000, length) * (0.15 + 0.85 * time)) * np.minimum(1, time * 20)
    sound = sound[::-1].copy() if falling else sound
    edge = round(0.03 * RATE)
    sound[-edge:] *= np.linspace(1, 0, edge)
    return sound, None


def fall(key, rng):
    return rise(key, rng, True)


def drop(key, rng):
    """A bubble under water: its tone climbs while it dies away."""
    time, sound = seconds(0.5), np.zeros(round(0.5 * RATE))
    for at, pitch, level in ((0, 1, 1), (0.05 + 0.05 * rng.random(), 1.3 + 0.5 * rng.random(), 0.35)):
        begin = round(at * RATE)
        rest = time[:len(time) - begin]
        sound[begin:] += level * sweep(hertz(key) * pitch * (1 + 7 * rest)) * np.exp(-rest / 0.035) * np.minimum(1, rest / 0.001)
    return sound, None


# name: (model, lowest and highest root, distance of the roots, takes)
MODELS = {name: (organ(name), 28, 96, 4, 1) for name in REGISTRATIONS} | {
    "clavinet": (clavinet, 29, 89, 3, 1), "toy-piano": (toy_piano, 53, 89, 3, 1), "music-box": (music_box, 48, 96, 4, 1),
    "gamelan": (gamelan, 36, 84, 4, 1), "bells": (bells, 48, 96, 4, 1), "metal-drops": (metal_drops, 48, 96, 4, 1),
    "marimba": (marimba, 36, 96, 4, 1), "koto": (koto, 36, 88, 4, 1), "harp": (harp, 24, 96, 4, 1),
    "pan-flute": (pan_flute, 48, 96, 4, 1), "breath-lead": (breath_lead, 36, 92, 4, 1), "whistle": (whistle, 60, 100, 5, 1),
    "theremin": (theremin, 36, 92, 4, 1), "sub": (sub, 24, 60, 6, 1),
    "blip": (blip, 60, 60, 1, 1), "alarm": (alarm, 48, 72, 12, 1), "laser": (laser, 60, 60, 1, 1), "reactor": (reactor, 48, 72, 12, 1),
    "wind": (wind, 60, 60, 1, 1), "coin": (coin, 60, 60, 1, 1), "power-up": (power_up, 48, 72, 12, 1), "servo": (servo, 48, 72, 12, 1),
    "heartbeat": (heartbeat, 60, 60, 1, 1), "riser": (rise, 60, 60, 1, 1), "downlifter": (fall, 60, 60, 1, 1),
    "water-drops": (drop, 60, 84, 12, 3),
}


def recordings_of(name):
    """(root, take, takes, samples, loop) for every recording of a model."""
    model, low, high, step, takes = MODELS[name]
    for root in range(low, high + 1, step):
        for take in range(takes):
            sound, loop = model(root, np.random.default_rng([root, take]))
            yield root, take, takes, 0.7 * sound / np.abs(sound).max(), loop
