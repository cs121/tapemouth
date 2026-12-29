import numpy as np

from audio.loudness import normalize_loudness


def pan_gains(pan, channels):
    angle = (pan + 1) * np.pi / 4
    gains = np.array([np.cos(angle), np.sin(angle)])
    if channels == 2:
        gains *= np.sqrt(2)
        gains = np.minimum(gains, 1)
    return gains


def add_layer(bus, data, layer, start):
    if data.ndim == 1:
        data = data[:, None]
    bus[start:start + len(data)] += data * pan_gains(layer.pan, data.shape[1]) * 10 ** (layer.gain_db / 20)


def finalize(bus, settings):
    if settings.channels == 1:
        bus = bus.mean(axis=1, keepdims=True)
    fade_in = min(len(bus), round(settings.fade_in * settings.sample_rate))
    fade_out = min(len(bus), round(settings.fade_out * settings.sample_rate))
    if fade_in:
        bus[:fade_in] *= np.linspace(0, 1, fade_in, endpoint=False)[:, None]
    if fade_out:
        bus[-fade_out:] *= np.linspace(0, 1, fade_out, endpoint=False)[::-1, None]
    if settings.lufs:
        bus = normalize_loudness(bus, settings)
    peak = float(np.max(np.abs(bus)))
    ceiling = 10 ** ((-1 if settings.normalize else -3) / 20)
    if peak and (settings.normalize or peak > ceiling):
        bus *= ceiling / peak
    return bus.astype(np.float32)



