"""Offline rendering of the software instruments: synth, sampler and drum kits."""

from collections import OrderedDict
from fractions import Fraction
from threading import Lock

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import resample_poly, sosfilt

from audio.drum_kit import drum_hit
from audio.filters import biquad, filter_blocks
from models.arrangement import CONTROLS

CACHE_BYTES = 256 * 1024 * 1024
VELOCITY_STEP = 8
BEND_RANGE = 2  # semitones
VIBRATO_DEPTH = 0.5  # semitones with the modulation wheel fully up
VIBRATO_HZ = 5.5


class NoteCache:
    """Rendered notes shared by playback, export and live input, limited by memory."""

    def __init__(self):
        self.entries = OrderedDict()
        self.size = 0
        self.lock = Lock()

    def get(self, key, render):
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
        audio = render()
        audio.setflags(write=False)
        with self.lock:
            if key not in self.entries:
                self.entries[key] = audio
                self.size += audio.nbytes
                while self.size > CACHE_BYTES and len(self.entries) > 1:
                    _, removed = self.entries.popitem(last=False)
                    self.size -= removed.nbytes
        return audio


CACHE = NoteCache()


def polyblep(phase, step):
    """Correction that rounds the jump of a naive saw so that it stays free of audible aliasing."""
    output = np.zeros_like(phase)
    step = np.broadcast_to(step, phase.shape)
    first = phase < step
    t = phase[first] / step[first]
    output[first] = 2 * t - t * t - 1
    last = phase > 1 - step
    t = (phase[last] - 1) / step[last]
    output[last] = t * t + 2 * t + 1
    return output


def oscillator(shape, cycles, step, rng):
    if shape == "noise":
        return rng.uniform(-1, 1, len(cycles))
    if shape == "sine":
        return np.sin(2 * np.pi * cycles)
    phase = cycles % 1
    if shape == "triangle":
        return 4 * np.abs(phase - 0.5) - 1
    saw = 2 * phase - 1 - polyblep(phase, step)
    if shape == "saw":
        return saw
    other = (phase + 0.5) % 1
    return saw - (2 * other - 1 - polyblep(other, step))


def amplitude(instrument, gate, frames, rate):
    """ADSR with exponential decay and release, measured from the note start."""
    time = np.arange(frames) / rate
    attack = max(instrument.attack, 0.0015)
    level = np.where(time < attack, time / attack,
                     instrument.sustain + (1 - instrument.sustain)
                     * np.exp(-4 * np.maximum(time - attack, 0) / instrument.decay))
    if gate < frames:
        held = level[gate]
        level[gate:] = held * np.exp(-5 * np.arange(frames - gate) / (instrument.release * rate))
    fade = min(frames, max(2, round(0.004 * rate)))
    level[-fade:] *= np.linspace(1, 0, fade)
    return level


def synth_note(instrument, pitch, velocity, gate, rate):
    frames = gate + max(1, round(instrument.release * rate * 1.2))
    rng = np.random.default_rng([pitch, 71])
    time = np.arange(frames) / rate
    base = 440 * 2 ** ((pitch - 69) / 12)
    bend = np.zeros(frames)
    if instrument.vibrato:
        onset = np.clip(time / 0.35, 0, 1)
        bend = instrument.vibrato * onset * np.sin(2 * np.pi * instrument.vibrato_rate * time)
    track = np.cumsum(2 ** (bend / 12)) / rate if instrument.vibrato else time
    output = np.zeros((frames, 2))
    voices = instrument.voices
    positions = np.linspace(-1, 1, voices) if voices > 1 else np.zeros(1)
    for position in positions:
        cents = position * instrument.detune
        start = rng.random() if voices > 1 else 0.0
        voice = np.zeros(frames)
        if instrument.osc_mix < 1:
            frequency = base * 2 ** (cents / 1200)
            cycles = frequency * track + start
            if instrument.fm:
                envelope = np.exp(-time / instrument.fm_decay)
                cycles = cycles + (instrument.fm * velocity * envelope / (2 * np.pi)
                                   * np.sin(2 * np.pi * frequency * instrument.fm_ratio * track))
            voice += (1 - instrument.osc_mix) * oscillator(instrument.osc1, cycles, frequency / rate, rng)
        if instrument.osc_mix > 0:
            frequency = base * 2 ** ((instrument.osc2_pitch + (instrument.detune - cents) / 100) / 12)
            voice += instrument.osc_mix * oscillator(instrument.osc2, frequency * track + start * 0.7,
                                                     frequency / rate, rng)
        angle = (1 + position * instrument.width) * np.pi / 4
        output += voice[:, None] * (np.cos(angle), np.sin(angle))
    output *= np.sqrt(2 / voices) * 0.5
    if instrument.sub:
        output += 0.5 * instrument.sub * np.sin(np.pi * base * track)[:, None]
    if instrument.noise:
        output += 0.35 * instrument.noise * rng.uniform(-1, 1, (frames, 2))
    cutoff = instrument.cutoff * 2 ** ((pitch - 60) / 24 + 1.5 * (velocity - 0.8))
    if instrument.env_amount:
        def coefficients(start):
            octaves = instrument.env_amount * velocity * np.exp(-start / (rate * instrument.filter_decay))
            return biquad("lowpass", np.clip(cutoff * 2 ** octaves, 20, 20000), rate, instrument.resonance)

        output = filter_blocks(output, coefficients, rate)
    elif cutoff < 18000:
        output = sosfilt(biquad("lowpass", max(20, cutoff), rate, instrument.resonance), output, axis=0)
    if instrument.drive:
        amount = 1 + 9 * instrument.drive
        output = np.tanh(output * amount) / np.sqrt(amount)
    return output * amplitude(instrument, gate, frames, rate)[:, None]


def pitched_sample(instrument, pitch, rate, samples, limit=None):
    """The recording at the pitch of a key, as stereo and without its envelope."""
    data, source_rate = samples.load_arrangement(instrument.sample_id)
    ratio = 2 ** ((pitch - instrument.root) / 12) * source_rate / rate
    frames = max(1, int(len(data) / ratio))
    if limit is not None:
        frames = min(frames, limit)
    if abs(ratio - 1) > 1e-6:
        if ratio > 1:
            # Band-limit before reading the source faster than it was recorded.
            fraction = Fraction(1 / ratio).limit_denominator(200)
            data = resample_poly(data, fraction.numerator, fraction.denominator, axis=0)
            ratio *= fraction.numerator / fraction.denominator
        positions = np.arange(frames) * ratio
        source = np.arange(len(data))
        data = np.column_stack([np.interp(positions, source, channel, right=0) for channel in data.T])
    data = data[:frames]
    return np.repeat(data, 2, axis=1) if data.shape[1] == 1 else data


def sampler_note(instrument, pitch, gate, rate, samples):
    data = pitched_sample(instrument, pitch, rate, samples,
                          None if instrument.one_shot else gate + max(1, round(instrument.release * rate * 1.2)))
    shape = instrument.model_copy(update={"sustain": 1, "attack": 0}) if instrument.one_shot else instrument
    return data * amplitude(shape, len(data) if instrument.one_shot else min(gate, len(data)), len(data), rate)[:, None]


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


def render_note(instrument, pitch, velocity, gate, rate, samples=None, variant=0):
    """Return one stereo note. `gate` is the number of frames the key stays down, `variant` counts drum strokes."""
    if instrument.recorded:
        return recorded_drum(instrument, pitch, velocity, rate, samples, variant)
    gate = max(1, int(gate))
    level = max(1, min(127, (velocity + VELOCITY_STEP // 2) // VELOCITY_STEP * VELOCITY_STEP)) / 127
    key = (instrument.model_dump_json(exclude={"patch", "volume_db"}), pitch,
           level if instrument.kind == "synth" else 0,
           0 if instrument.kind == "drums" or instrument.one_shot else gate, rate)

    def render():
        if instrument.kind == "drums":
            audio = drum_note(instrument, pitch, rate)
        elif instrument.kind == "sampler":
            audio = sampler_note(instrument, pitch, gate, rate, samples)
        else:
            audio = synth_note(instrument, pitch, level, gate, rate)
        return audio.astype(np.float32)

    return CACHE.get(key, render)


def recorded_drum(instrument, pitch, velocity, rate, samples, variant):
    kit, piece = instrument.drum_kit, instrument.drum_kit.piece(pitch)
    key = None
    if piece is not None:
        layer = piece.layer(velocity)
        key = (tuple(layer.hits[variant % len(layer.hits)].samples), tuple(layer.gains),
               tuple(kit.mics[mic].gain_db for mic in layer.mics),
               piece.gain_db, piece.pan, piece.tune + instrument.tune, piece.damp)
    return CACHE.get(("recorded drum", key, rate), lambda: drum_hit(
        kit, pitch, velocity, variant, instrument.tune, rate, samples).astype(np.float32))


def read_at(audio, positions):
    """Read stereo audio between its frames with cubic interpolation."""
    index = np.floor(positions).astype(np.int64)
    phase = (positions - index).astype(np.float32)[:, None]
    before, here, after, beyond = (audio[np.clip(index + step, 0, len(audio) - 1)] for step in (-1, 0, 1, 2))
    return here + 0.5 * phase * (after - before + phase * (
        2 * before - 5 * here + 4 * after - beyond + phase * (3 * (here - after) + beyond - before)))


def bend_curve(clip, frames, seconds, rate):
    """Pitch offset of a region in semitones per frame from pitch bend and modulation wheel, or None."""
    curves = []
    for points in map(clip.played_controls, CONTROLS):
        if not points:
            curves.append(0.0)
            continue
        edges = [round(seconds(beat) * rate) for beat, _ in points[:-1]]  # tails keep the last value
        held = np.searchsorted(edges, np.arange(frames), side="right") - 1
        values = np.array([value for _, value in points[:-1]])[np.maximum(0, held)]
        curves.append(uniform_filter1d(values, max(1, round(0.008 * rate)), mode="nearest"))
    if all(np.isscalar(curve) for curve in curves):
        return None
    bend, wheel, pressure = curves
    wheel = np.minimum(1, wheel + pressure)
    vibrato = np.sin(2 * np.pi * VIBRATO_HZ / rate * np.arange(frames))
    return BEND_RANGE * bend + VIBRATO_DEPTH * wheel * vibrato


def bent_note(render, curve, start, gate):
    """Play a note along the pitch curve. `render(gate)` returns it at constant pitch."""
    part = curve[min(start, len(curve) - 1):]
    if not np.any(part):
        return render(gate)

    def positions(frames):
        steps = np.exp2(np.pad(part[:frames], (0, max(0, frames - len(part))), mode="edge") / 12)
        return np.cumsum(steps) - steps[0]

    # The key stays down for the same time although the note is read faster or slower.
    audio = render(max(1, round(positions(gate + 1)[-1])))
    slowest = 2 ** (-(BEND_RANGE + VIBRATO_DEPTH) / 12)
    read = positions(int(len(audio) / slowest) + 2)
    return read_at(audio, read[read <= len(audio) - 1]).astype(np.float32)
