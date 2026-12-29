from io import BytesIO
from struct import unpack_from

import numpy as np
import soundfile as sf

from services.storage import atomic_write

SUBTYPES = {16: "PCM_16", 24: "PCM_24", 32: "FLOAT"}


def wav_bytes(data, settings, seed=0):
    if settings.dither and settings.bit_depth in (16, 24):
        rng = np.random.default_rng(seed)
        scale = 2 ** (settings.bit_depth - 1)
        tpdf = rng.random(data.shape) - rng.random(data.shape)
        quantized = np.rint(data * scale + tpdf)
        data = np.clip(quantized, -scale, scale - 1) / scale
    buffer = BytesIO()
    sf.write(buffer, data, settings.sample_rate, format="WAV", subtype=SUBTYPES[settings.bit_depth])
    wav = buffer.getvalue()
    return stable_float_header(wav) if settings.bit_depth == 32 else wav


def export_wav(path, data, settings, seed=0):
    wav = wav_bytes(data, settings, seed)
    atomic_write(path, wav)
    return wav


def stable_float_header(wav):
    # libsndfile writes wall-clock time into the optional PEAK chunk of float WAVs.
    offset = 12
    while offset + 8 <= len(wav):
        name, size = unpack_from("<4sI", wav, offset)
        if name == b"PEAK" and size >= 8:
            timestamp = offset + 12
            return wav[:timestamp] + bytes(4) + wav[timestamp + 4:]
        offset += 8 + size + (size % 2)
    return wav


def waveform(data, rate, limit=1600):
    block = max(1, (len(data) + limit - 1) // limit)
    starts = np.arange(0, len(data), block)
    low = np.minimum.reduceat(data, starts, axis=0).min(axis=1)
    high = np.maximum.reduceat(data, starts, axis=0).max(axis=1)
    return np.repeat(starts / rate, 2), np.column_stack((low, high)).ravel()


