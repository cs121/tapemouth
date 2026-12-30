"""Takes a finished mix apart by calculation, without a trained model: drums, bass, voice and everything else.

What a stem gets is a share of the recording, so the four of them always add up to the original.
"""

import numpy as np
from scipy.ndimage import median_filter

from audio.samples.time_pitch import frames_at, masked, tonal_mask, window_size

STEMS = ("Drums", "Bass", "Voice", "Other")
BASS = 150  # Hz
LOW = 260  # Hz; below, tones lie too close together to be told from a stroke by their lines


def rise(bins, low, high):
    """0 below `low`, 1 above `high`, smooth between them."""
    x = np.clip((bins - low) / (high - low), 0, 1)
    return x * x * (3 - 2 * x)


def separate(data, rate):
    """Return the stems [stem, frame, channel]."""
    data = np.asarray(data, np.float64)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    short, long = window_size(rate, 0.043), window_size(rate, 0.17)

    def held(spectra):  # chords and pads stay on their lines even when the lines are fine; a voice glides and trembles
        tones = tonal_mask(spectra, rate, long, seconds=0.5, hertz=120, lead=1.2, softness=2)
        return np.stack((tones, 1 - tones))

    fine = np.fft.rfftfreq(short, 1 / rate)
    steady, moving = masked(data, long, held, 2)

    def share(spectra):
        """Masks from the spectra of the mix and of its moving part, laid side by side as channels."""
        mix, lively = spectra[..., :2], spectra[..., 2:]
        tones = tonal_mask(mix, rate, short, lead=1.2, softness=2)
        low = int(LOW * short / rate)
        deep = np.sqrt((np.abs(mix[:, :low]) ** 2).sum(axis=2))
        lasting = median_filter(deep, size=(round(0.7 * rate / (short // 4)) | 1, 1), mode="nearest")
        tones[:, :low] = np.minimum(1, lasting / np.maximum(deep, 1e-20))  # what lasts is bass, what rises above it a kick
        left, right = np.abs(mix[..., 0]), np.abs(mix[..., 1])
        centre = 2 * np.abs(mix[..., 0] * np.conj(mix[..., 1])) / np.maximum(left ** 2 + right ** 2, 1e-20)
        level = np.sqrt((np.abs(mix) ** 2).sum(axis=2))
        lively = np.minimum(1, np.sqrt((np.abs(lively) ** 2).sum(axis=2)) / np.maximum(level, 1e-20))
        above = rise(fine, BASS * 0.75, BASS * 1.35)
        voice = tones * above * rise(centre, 0.72, 0.97) * rise(lively, 0.3, 0.8) * (1 - rise(fine, 9000, 14000))
        bass = tones * (1 - above)
        return np.stack((1 - tones, bass, voice, tones - bass - voice))

    return masked_with(data, moving, short, share)


def masked_with(data, guide, size, share, overlap=35):
    """Split `data` by masks that are read from it and from a second recording of the same length."""
    hop, window, chunk = size // 4, np.hanning(size + 1)[:-1], 1024
    places = np.arange(-size + hop, len(data), hop)
    weight = np.zeros(len(data) + 2 * size)
    room = np.zeros((len(STEMS), len(data) + 2 * size, 2))
    for first in range(0, len(places), chunk):
        low, high = max(0, first - overlap), min(len(places), first + chunk + overlap)
        both = np.concatenate((frames_at(data, places[low:high], size, window), frames_at(guide, places[low:high], size, window)), axis=2)
        masks = share(both)[:, first - low:first - low + chunk]
        spectra = both[first - low:first - low + chunk, :, :2]
        for index, mask in enumerate(masks):
            for frame, place in zip(np.fft.irfft(spectra * mask[..., None], size, axis=1), places[first:first + chunk]):
                room[index, place + size:place + 2 * size] += frame * window[:, None]
                if not index:
                    weight[place + size:place + 2 * size] += window ** 2
    return room[:, size:size + len(data)] / np.maximum(weight[size:size + len(data)], 1e-9)[None, :, None]
