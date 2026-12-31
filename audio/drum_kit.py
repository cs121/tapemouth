"""Playback of recorded drum kits, and the built-in synthetic kits as recordings to start from."""

from io import BytesIO
from fractions import Fraction

import numpy as np
from scipy.signal import resample_poly, sosfilt
import soundfile as sf

from audio.filters import biquad
from models.drum_kit import HATS, DrumHit, DrumKit, DrumLayer, DrumPiece
from models.instrument import DRUM_NAMES

CHOKE_SECONDS = 0.025
# Loudest velocity, brightness in Hz and length of the layers rendered from a synthetic kit.
STROKES = ((40, 3200, 0.8), (75, 6500, 0.88), (105, 12000, 0.95), (127, None, 1))
VARIANTS = 3


def drum_hit(kit, pitch, velocity, variant, tune, rate, samples):
    """Return one stroke without its velocity level. `variant` counts the strokes of this drum."""
    piece = kit.piece(pitch)
    if piece is None:
        return np.zeros((1, 2), dtype=np.float32)
    layer = piece.layer(velocity)
    hit = layer.hits[variant % len(layer.hits)]
    ratio = 2 ** ((piece.tune + tune) / 12)
    parts = []
    for sample_id, mic, gain in zip(hit.samples, layer.mics, layer.gains):
        level = gain * 10 ** ((kit.mics[mic].gain_db + piece.gain_db) / 20)
        if kit.mics[mic].gain_db <= -60:
            continue
        data, source_rate = samples.load_arrangement(sample_id)
        data = data[:, :2] if data.shape[1] > 1 else np.repeat(data, 2, axis=1)
        # A higher drum is the recording read faster, which one resampling step does together with the device rate.
        up, down = fraction(rate / (source_rate * ratio))
        if up != down:
            data = resample_poly(data, up, down, axis=0)
        parts.append(data * level)
    if not parts:
        return np.zeros((1, 2), dtype=np.float32)
    audio = np.zeros((max(map(len, parts)), 2))
    for part in parts:
        audio[:len(part)] += part
    if piece.damp:
        audio *= np.exp(-30 * piece.damp ** 2 * np.arange(len(audio)) / rate)[:, None]
        loud = np.flatnonzero(np.abs(audio).max(axis=1) > 1e-4)
        audio = audio[:loud[-1] + 1 if len(loud) else 1]
    return audio * np.minimum(1, (1 - piece.pan, 1 + piece.pan))


def stroke_key(piece, sample_id, tune, rate):
    return "stroke", sample_id, float(round(2 ** ((piece.tune + tune) / 12), 5)), float(round(piece.damp, 3)), rate


def drum_parts(kit, pitch, velocity, variant, tune, rate, samples):
    """The microphones of one stroke for the engine: (key, render, left, right) without the velocity level."""
    piece = kit.piece(pitch)
    if piece is None:
        return
    layer = piece.layer(velocity)
    hit = layer.hits[variant % len(layer.hits)]
    for sample_id, mic, gain in zip(hit.samples, layer.mics, layer.gains):
        if kit.mics[mic].gain_db <= -60:
            continue

        def render(_, sample_id=sample_id):
            alone = piece.model_copy(update={
                "gain_db": 0, "pan": 0, "layers": [DrumLayer(hits=[DrumHit(samples=[sample_id])])]})
            return drum_hit(DrumKit(pieces=[alone]), pitch, 127, 0, tune, rate, samples)

        level = gain * 10 ** ((kit.mics[mic].gain_db + piece.gain_db) / 20)
        yield (stroke_key(piece, sample_id, tune, rate), render,
               level * min(1, 1 - piece.pan), level * min(1, 1 + piece.pan))


def fraction(value):
    found = Fraction(value).limit_denominator(640)
    return found.numerator, found.denominator


def drum_level(kit, pitch, velocity):
    piece = kit.piece(pitch)
    return 0.0 if piece is None else piece.layer(velocity).level(velocity)


def flac(audio, rate):
    buffer = BytesIO()
    sf.write(buffer, audio, rate, format="FLAC", subtype="PCM_16")
    return buffer.getvalue()


def recorded_kit(instrument, samples, rate=48000):
    """Render a synthetic kit to files with velocity layers and alternating strokes."""
    from audio.instruments import DRUM_VOICES, drum_note

    plain = instrument.model_copy(update={"kit_decay": instrument.kit_decay, "tune": 0})
    title = f"{instrument.kit} kit".title()
    pieces = []
    for note, (_, _, _, pan) in DRUM_VOICES.items():
        layers = []
        for high, brightness, length in STROKES:
            strokes = []
            for variant in range(VARIANTS):
                shorter = plain.model_copy(update={"kit_decay": max(0.3, plain.kit_decay * length)})
                audio = drum_note(shorter, note, rate, variant, centred=True)
                if brightness is not None:
                    audio = sosfilt(biquad("lowpass", brightness, rate, 0.7), audio, axis=0)
                strokes.append(audio)
            peak = max(float(np.abs(audio).max()) for audio in strokes) / 0.99  # several drums exceed full scale
            hits = [DrumHit(samples=[samples.import_bytes(
                flac(audio / peak, rate), f"{title} {DRUM_NAMES[note]} v{high} r{variant}")])
                for variant, audio in enumerate(strokes, 1)]
            layers.append(DrumLayer(high=high, gains=[peak], hits=hits))
        pieces.append(DrumPiece(note=note, name=DRUM_NAMES[note], pan=pan, layers=layers,
                                stops=[other for other in HATS if other != note] if note in HATS else []))
    return DrumKit(name=title, pieces=pieces)
