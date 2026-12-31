"""Changes length and pitch of recordings. Every kind of material has its own way: chords, drums, a single voice, tape."""

from fractions import Fraction

import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import resample_poly

from audio.samples.performance_edit import transient_slices
from audio.samples.stretch import stretch as similar_waves

MODES = ("", "polyphonic", "rhythmic", "monophonic", "tape")  # an empty mode is the method of earlier versions
CHUNK = 1024  # frames of a spectrogram that are separated at once
ATTACK = 0.045  # seconds behind a stroke that keep their speed


def window_size(rate, seconds):
    return 2 ** max(6, round(np.log2(rate * seconds)))


def frames_at(data, places, size, window):
    """Spectra [place, bin, channel] of windows that begin at `places`. Silence lies around the recording."""
    index = places[:, None] + np.arange(size)
    inside = (index >= 0) & (index < len(data))
    return np.fft.rfft(data[np.where(inside, index, 0)] * (inside * window)[..., None], axis=1)


def add_frames(output, weight, frames, places, window):
    size = len(window)
    for frame, place in zip(np.fft.irfft(frames, size, axis=1), places):
        first, last = max(0, -place), min(size, len(output) - place)
        if last > first:
            output[place + first:place + last] += frame[first:last] * window[first:last, None]
            weight[place + first:place + last] += window[first:last] ** 2


def masked(data, size, mask_of, count, overlap=17):
    """Split a recording into `count` parts that add up to it. `mask_of(levels)` returns [part, frame, bin]."""
    hop, window = size // 4, np.hanning(size + 1)[:-1]
    places = np.arange(-size + hop, len(data), hop)
    parts, weight = np.zeros((count, *data.shape)), np.zeros(len(data))
    for first in range(0, len(places), CHUNK):
        low, high = max(0, first - overlap), min(len(places), first + CHUNK + overlap)
        spectra = frames_at(data, places[low:high], size, window)
        masks = mask_of(spectra)[:, first - low:first - low + CHUNK]
        spectra = spectra[first - low:first - low + CHUNK]
        for index, mask in enumerate(masks):
            unused = np.zeros(len(data)) if index else weight
            add_frames(parts[index], unused, spectra * (mask[..., None] if mask.ndim == 2 else mask), places[first:first + CHUNK], window)
    return parts / np.maximum(weight, 1e-9)[None, :, None]


def tonal_mask(spectra, rate, size, seconds=0.2, hertz=1000, lead=2, softness=4):
    """How much of every bin belongs to a held tone: tones are lines along the time, strokes are lines across it.
    What is neither counts as a tone, unless the line across is `lead` times stronger."""
    levels = np.sqrt((np.abs(spectra) ** 2).sum(axis=2))
    along = median_filter(levels, size=(max(3, round(seconds * rate / (size // 4)) | 1), 1), mode="nearest")
    across = median_filter(levels, size=(1, max(3, round(hertz * size / rate) | 1)), mode="nearest")
    along, across = (lead * along) ** softness, across ** softness
    return along / np.maximum(along + across, 1e-20)


def tones_and_strokes(data, rate):
    size = window_size(rate, 0.043)

    def masks(spectra):
        tones = tonal_mask(spectra, rate, size)
        return np.stack((tones, 1 - tones))

    return masked(data, size, masks, 2)


def vocoder(data, places_of, rate, target):
    """Phase vocoder. `places_of` tells for frames of the output where they are in the recording. The bins around a peak keep their phases to each other, and both channels turn together."""
    size = window_size(rate, 0.085)
    hop, window = size // 4, np.hanning(size + 1)[:-1]
    places = np.arange(-size + hop, target, hop)
    middle = size // 2
    sources = np.rint(places_of(places + middle)).astype(int) - middle
    output, weight = np.zeros((target, data.shape[1])), np.zeros(target)
    turned, bins = None, np.arange(size // 2 + 1)
    for first in range(0, len(places), 256):
        now = frames_at(data, sources[first:first + 256], size, window)
        before = frames_at(data, sources[first:first + 256] - hop, size, window)
        level = (np.abs(now) ** 2).sum(axis=2)
        louder = np.abs(now).argmax(axis=2)
        result = np.empty_like(now)
        for index in range(len(now)):
            energy = level[index]
            if turned is None or energy.max() < 1e-12:
                turn = np.ones(len(energy), complex)
            else:
                inner = energy[2:-2]
                peaks = 2 + np.flatnonzero((inner > energy[1:-3]) & (inner >= energy[3:-1]) & (inner > energy[:-4]) & (inner >= energy[4:])
                                           & (inner > energy.max() * 1e-9))
                if len(peaks):
                    # The turn of a peak: where its phase went in the output, compared with where it is in the recording.
                    channel = louder[index, peaks]
                    step = turned[peaks, channel] * np.conj(before[index, peaks, channel])
                    turn = step / np.maximum(np.abs(step), 1e-30)
                    borders = (peaks[1:] + peaks[:-1] + 1) // 2
                    turn = turn[np.searchsorted(borders, bins, side="right")]
                else:
                    turn = np.ones(len(energy), complex)
            result[index] = now[index] * turn[:, None]
            turned = result[index]
        add_frames(output, weight, result, places[first:first + 256], window)
    return output / np.maximum(weight, 0.05)[:, None]


def strokes(data, factor, rate, target, limit=60):
    """Every stroke keeps its attack. Only what rings on between two of them changes its length."""
    slices = transient_slices(data, rate, 24, 2, 20, limit)
    marks = sorted({0, *(max(0, attack - round(0.002 * rate)) for _, _, attack in slices), len(data)})
    joint, output = round(0.004 * rate), np.zeros((target, data.shape[1]))
    for start, end in zip(marks, marks[1:]):
        begin, finish = round(start * factor), min(target, round(end * factor))
        length = finish - begin
        if length <= 0:
            continue
        extra = min(joint, target - finish)
        kept = min(end - start, length, round(ATTACK * rate)) if factor >= 1 else min(round(ATTACK * rate), length // 2, end - start)
        attack, rest = data[start:start + kept], data[start + kept:end]
        piece = np.zeros((length + extra, data.shape[1]))
        piece[:kept] = attack
        wanted = length + extra - kept
        if len(rest) > 8 and wanted > 0:
            overlap = min(joint, kept)
            source = data[start + kept - overlap:min(len(data), end + joint)]
            tail = similar_waves(source, (wanted + overlap) / len(source), rate)[:wanted + overlap]
            ramp = np.linspace(0, 1, overlap)[:, None] if overlap else 0
            if overlap:
                piece[kept - overlap:kept] = piece[kept - overlap:kept] * (1 - ramp) + tail[:overlap] * ramp
            piece[kept:kept + len(tail) - overlap] = tail[overlap:]
        fade = min(joint, len(piece)) if begin else 0
        ramp = np.linspace(0, 1, fade, endpoint=False)[:, None]
        output[begin:begin + fade] = output[begin:begin + fade] * (1 - ramp) + piece[:fade] * ramp
        output[begin + fade:begin + len(piece)] = piece[fade:]
    return output


def tape(data, target):
    """Faster and higher, or slower and lower."""
    ratio = Fraction(target, len(data)).limit_denominator(1000)
    result = resample_poly(data, ratio.numerator, ratio.denominator, axis=0)
    if len(result) != target:
        places = np.linspace(0, len(result) - 1, target)
        result = np.stack([np.interp(places, np.arange(len(result)), channel) for channel in result.T], axis=1)
    return result


def stretch(data, factor, rate, mode="", limit=None):
    """Change the length. The pitch stays, except on tape."""
    target = max(1, round(len(data) * factor))
    if target == len(data):
        return data[:limit]
    if not mode or mode == "monophonic" or len(data) < rate // 20:
        return similar_waves(data, factor, rate, limit)
    data = np.asarray(data, np.float64)
    if mode == "tape":
        return tape(data, target)[:limit]
    if mode == "rhythmic":
        return strokes(data, factor, rate, target)[:limit]
    tones, beats = tones_and_strokes(data, rate)
    return (vocoder(tones, lambda at: at / factor, rate, target) + strokes(beats, factor, rate, target))[:limit]


def restore_formants(data, ratio, rate):
    """Move the resonances of a transposed voice back to where they were."""
    size = window_size(rate, 0.043)
    kept = max(8, round(rate * 0.0022))
    bins = np.arange(size // 2 + 1)

    def masks(spectra):
        levels = np.log(np.sqrt((np.abs(spectra) ** 2).sum(axis=2)) + 1e-7)
        shape = levels
        for _ in range(6):  # raise the curve until it lies on the harmonics instead of between them
            quefrency = np.fft.irfft(np.maximum(levels, shape), size, axis=1)
            quefrency[:, kept:-kept + 1] = 0
            shape = np.fft.rfft(quefrency, axis=1).real
        wanted = np.minimum(bins * ratio, bins[-1])
        low = wanted.astype(int)
        high, part = np.minimum(low + 1, bins[-1]), wanted - low
        gain = shape[:, low] * (1 - part) + shape[:, high] * part - shape
        return np.exp(np.clip(gain, -3.2, 2.3))[None]

    result = masked(np.asarray(data, np.float64), size, masks, 1)[0]
    before, after = np.sqrt(np.mean(np.square(data))), np.sqrt(np.mean(np.square(result)))
    return result * (before / after if after > 1e-9 else 1)


def transpose(data, semitones, rate, mode=""):
    """Change the pitch at the same length. A single voice keeps its character."""
    if not semitones or not len(data):
        return data
    ratio = Fraction(2 ** (semitones / 12)).limit_denominator(2000 if abs(semitones) < 1 or mode else 160)
    if mode in ("polyphonic", "rhythmic"):
        longer = stretch(data, float(ratio), rate, mode)
        shifted = resample_poly(longer, ratio.denominator, ratio.numerator, axis=0)
        result = np.zeros((len(data), data.shape[1]))
        result[:min(len(data), len(shifted))] = shifted[:len(data)]
        return result.astype(data.dtype, copy=False)
    shifted = resample_poly(data, ratio.denominator, ratio.numerator, axis=0)
    result = similar_waves(shifted, len(data) / len(shifted), rate, limit=len(data))
    if mode == "monophonic":
        result = restore_formants(result, float(ratio), rate)
    return result.astype(data.dtype, copy=False)
