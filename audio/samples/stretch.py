import numpy as np
from scipy.signal import correlate


def stretch(data, factor, rate, limit=None):
    """Change duration with waveform-similarity overlap-add."""
    target = max(1, round(len(data) * factor))
    if target == len(data):
        return data[:limit]
    if limit is not None:
        target = min(target, limit)

    window = min(len(data), max(8, round(rate * 0.02)))
    hop = window // 2
    if hop < 2:
        return data[np.arange(target) % len(data)]
    overlap = window - hop
    radius = max(1, round(rate * 0.005))
    ramp = np.linspace(0, 1, overlap + 2)[1:-1, None]
    output = np.empty((target + window, data.shape[1]), dtype=np.float64)
    output[:window] = data[:window]
    for position in range(hop, target, hop):
        expected = min(round(position / factor), len(data) - window)
        low = max(0, expected - radius)
        high = min(len(data) - window, expected + radius)
        reference = output[position:position + overlap]
        candidates = data[low:high + overlap].astype(np.float64, copy=False)
        scores = sum(correlate(channel, template, mode="valid")
                     for channel, template in zip(candidates.T, reference.T))
        power = np.r_[0, np.cumsum(np.sum(candidates * candidates, axis=1))]
        energy = power[overlap:] - power[:-overlap]
        scores /= np.sqrt(np.maximum(energy, 1e-12))
        score_max = scores.max()
        best = np.flatnonzero(scores >= score_max - max(1e-9, abs(score_max) * 0.005))
        chosen = low + best[np.argmin(np.abs(low + best - expected))]
        output[position:position + overlap] = (1 - ramp) * reference + ramp * data[chosen:chosen + overlap]
        output[position + overlap:position + window] = data[chosen + overlap:chosen + window]
    return output[:target]

