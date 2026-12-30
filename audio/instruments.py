"""The synthetic drum sounds. Synthesizers and samplers play in the engine, see native/synth.h."""

import numpy as np
from scipy.signal import sosfilt

from audio.filters import biquad

BEND_RANGE = 2  # semitones


def tone_sweep(time, low, high, sweep):
    """Phase of a pitch falling from `high` to `low` with time constant `sweep`."""
    return 2 * np.pi * (low * time + (high - low) * sweep * (1 - np.exp(-time / sweep)))


def band(data, mode, frequency, rate, q=0.8):
    return sosfilt(biquad(mode, frequency, rate, q), data, axis=0)


# pitch: (voice, relative tuning, decay in seconds, pan)
DRUM_VOICES = {
    35: ("kick", 0.86, 0.5, 0), 36: ("kick", 1, 0.42, 0), 37: ("rim", 1, 0.05, 0.1), 38: ("snare", 1, 0.2, 0),
    39: ("clap", 1, 0.2, 0.05), 40: ("snare", 1.16, 0.16, 0), 41: ("tom", 1, 0.42, -0.4), 42: ("hat", 1, 0.045, 0.25),
    43: ("tom", 1.12, 0.4, -0.3), 44: ("hat", 0.94, 0.06, 0.25), 45: ("tom", 1.36, 0.36, 0),
    46: ("hat", 1, 0.32, 0.25), 47: ("tom", 1.52, 0.34, 0.1), 48: ("tom", 1.8, 0.3, 0.3), 49: ("cymbal", 1, 1.1, -0.3),
    50: ("tom", 2.05, 0.28, 0.4), 51: ("ride", 1, 0.8, 0.35), 54: ("shaker", 1.4, 0.12, -0.2),
    56: ("cowbell", 1, 0.26, 0.15), 57: ("cymbal", 1.12, 0.95, 0.3), 59: ("ride", 1.1, 0.7, 0.35),
    70: ("shaker", 1, 0.07, -0.25), 75: ("rim", 1.7, 0.06, -0.1),
}
METAL = (2.0, 3.0, 4.16, 5.43, 6.79, 8.21)


def drum_note(instrument, pitch, rate, variant=0, centred=False):
    voice, tuning, decay, pan = DRUM_VOICES.get(pitch, ("blip", 2 ** ((pitch - 60) / 12), 0.12, 0))
    tuning *= 2 ** (instrument.tune / 12)
    decay *= instrument.kit_decay
    studio, industrial = instrument.kit == "studio", instrument.kit == "industrial"
    rng = np.random.default_rng([pitch, 36, variant] if variant else [pitch, 36])
    if variant:  # no two strokes of a drummer land on the same spot
        tuning *= 1 + rng.uniform(-0.008, 0.008)
    frames = round(rate * (decay * 5 + 0.03))
    time = np.arange(frames) / rate
    fall = np.exp(-time / decay)
    noise = rng.uniform(-1, 1, frames)
    if voice == "kick":
        low, high = (58, 190) if studio else (46, 210)
        body = np.sin(tone_sweep(time, low * tuning, high * tuning, 0.022 if studio else 0.03))
        click = band(noise, "bandpass", 3200, rate) * np.exp(-time / 0.004)
        audio = body * np.exp(-time / (decay * (0.55 if studio else 1))) + (0.8 if studio else 0.25) * click
    elif voice == "snare":
        tone = np.sin(tone_sweep(time, 182 * tuning, 330 * tuning, 0.012)) * np.exp(-time / (decay * 0.45))
        rattle = band(band(noise, "highpass", 1300, rate), "lowpass", 9500 if studio else 7500, rate) * fall
        audio = 0.65 * tone + (0.95 if studio else 0.7) * rattle
    elif voice == "clap":
        bursts = sum(np.where(time >= delay, np.exp(-np.maximum(time - delay, 0) / 0.007), 0)
                     for delay in (0, 0.011, 0.022))
        audio = band(noise, "bandpass", 1500 * tuning, rate, 1.2) * (bursts + 0.8 * fall * (time > 0.028)) * 1.8
    elif voice in ("hat", "cymbal", "ride"):
        base = {"hat": 205, "cymbal": 162, "ride": 245}[voice] * tuning * 2
        metal = sum(np.sign(np.sin(2 * np.pi * base * ratio * time + ratio)) for ratio in METAL) / len(METAL)
        blend = 0.75 if studio else 0.35
        audio = band(metal * (1 - blend) + noise * blend, "highpass", 5200 if voice == "ride" else 7000, rate) * fall
        if voice == "ride":
            audio += 0.16 * np.sin(2 * np.pi * 3150 * tuning * time) * fall
        audio *= 0.8
    elif voice == "tom":
        audio = np.sin(tone_sweep(time, 88 * tuning, 150 * tuning, 0.05)) * fall
        audio += 0.18 * band(noise, "bandpass", 900 * tuning, rate) * np.exp(-time / 0.03)
    elif voice == "rim":
        audio = (np.sin(2 * np.pi * 1720 * tuning * time) + 0.6 * np.sin(2 * np.pi * 480 * tuning * time)) * fall * 0.7
    elif voice == "cowbell":
        pulse = np.sign(np.sin(2 * np.pi * 540 * tuning * time)) + np.sign(np.sin(2 * np.pi * 800 * tuning * time))
        audio = 0.45 * band(pulse, "bandpass", 2000 * tuning, rate, 1) * (0.7 * fall + 0.6 * np.exp(-time / 0.02))
    elif voice == "shaker":
        audio = band(noise, "bandpass", 6500 * tuning, rate, 1) * fall * np.minimum(1, time / 0.008) * 1.4
    else:
        audio = np.sin(tone_sweep(time, 260 * tuning, 420 * tuning, 0.01)) * fall
    if industrial:
        ring = np.sin(2 * np.pi * 137 * tuning * time)
        audio = np.tanh(3.2 * (audio + 0.35 * audio * ring)) * 0.8
        audio += 0.12 * band(noise, "bandpass", 700 * tuning, rate, 3) * fall
    fade = min(frames, max(2, round(0.01 * rate)))
    audio[-fade:] *= np.linspace(1, 0, fade)
    if centred:
        return audio[:, None] * 0.8
    return audio[:, None] * np.minimum(1, (1 - pan, 1 + pan)) * 0.8
