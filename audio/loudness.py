import numpy as np


def normalize_loudness(bus, settings):
    try:
        import pyloudnorm as pyln
    except ImportError as exc:
        raise ValueError("LUFS normalization requires pyloudnorm. Install requirements-loudness.txt.") from exc
    frames = max(len(bus), int(settings.sample_rate * 0.4))
    measurement = np.pad(bus, ((0, frames - len(bus)), (0, 0)))
    loudness = pyln.Meter(settings.sample_rate).integrated_loudness(measurement)
    if np.isfinite(loudness):
        return bus * 10 ** ((settings.lufs_target - loudness) / 20)
    return bus
