import numpy as np
from scipy.signal import istft, stft

NORMALIZE_PEAK = 10 ** (-1 / 20)


def apply_sample_edits(data, edits):
    if not edits:
        return data
    output = data.copy()
    for edit in edits:
        if edit.end > len(output):
            raise ValueError("A waveform edit exceeds the end of its source.")
        region = output[edit.start:edit.end]
        if edit.kind == "silence":
            region.fill(0)
        elif edit.kind == "reverse":
            region[:] = region[::-1]
        elif edit.kind == "normalize":
            peak = np.max(np.abs(region))
            if peak:
                region *= NORMALIZE_PEAK / peak
        else:
            if edit.profile_end > len(output):
                raise ValueError("The noise profile exceeds the end of its source.")
            profile = output[edit.profile_start:edit.profile_end]
            region[:] = reduce_noise(region, profile, edit.reduction_db)
    return output


def reduce_noise(data, profile, reduction_db):
    window, overlap = 1024, 768
    bins = stft(np.pad(profile.T, ((0, 0), (0, max(0, window - len(profile))))),
                nperseg=window, noverlap=overlap, boundary=None, padded=False)[2]
    noise_power = np.median(np.abs(bins) ** 2, axis=-1, keepdims=True)
    floor = 10 ** (-reduction_db / 20)
    output = np.empty_like(data)
    block_size = 65536
    for first in range(0, len(data), block_size):
        last = min(len(data), first + block_size)
        left, right = max(0, first - window), min(len(data), last + window)
        block = np.pad(data[left:right].T, ((0, 0), (0, max(0, window - right + left))))
        spectrum = stft(block, nperseg=window, noverlap=overlap)[2]
        power = np.abs(spectrum) ** 2
        mask = np.maximum(floor, 1 - noise_power / np.maximum(power, 1e-12))
        restored = istft(spectrum * mask, nperseg=window, noverlap=overlap)[1].T
        output[first:last] = restored[first - left:last - left]
    return output


def nearby_zero_crossing(data, boundary, minimum, maximum, radius):
    """Find a nearby cut between samples, preferring crossings shared by all channels."""
    start = max(1, minimum, boundary - radius)
    end = min(len(data) - 1, maximum, boundary + radius)
    if start > end or boundary in (0, len(data)):
        return boundary
    before, after = data[start - 1:end], data[start:end + 1]
    crossings = np.count_nonzero((np.signbit(before) != np.signbit(after)) | (before == 0) | (after == 0), axis=1)
    candidates = np.flatnonzero(crossings == crossings.max())
    if not crossings.max():
        return boundary
    distances = np.abs(start + candidates - boundary)
    if data.shape[1] > 1 and crossings.max() < data.shape[1]:
        # Favor the least discontinuity in the channel that does not cross.
        magnitude = np.maximum(np.abs(before[candidates]), np.abs(after[candidates])).max(axis=1)
        best = np.lexsort((distances, magnitude))[0]
    else:
        best = distances.argmin()
    return start + int(candidates[best])
