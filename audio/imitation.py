"""Measure sounds and rebuild them from synthetic layers.

No audio from the source enters the result: the blueprint holds only curves and numbers, and
every layer in it is generated. `Detail` sets how closely it can follow, from a rough sketch
to a close match. Averaging several sources with `morph` gives a sound that has their
character without being any one of them.
"""
from dataclasses import dataclass, replace

import numpy as np
from scipy.signal import find_peaks, medfilt

from audio.engine import AudioEngine
from models.preset import ExportSettings, SoundSpecification

BAND_COUNT = 32
BAND_EDGES = np.geomspace(40, 16000, BAND_COUNT + 1)
BAND_CENTERS = np.sqrt(BAND_EDGES[:-1] * BAND_EDGES[1:])
PRE_PEAK = 16
POST_PEAK = 48
GRID = PRE_PEAK + POST_PEAK
HARMONICS = 24
PARTIALS = 24
WINDOW_SECONDS = 0.046  # Resolves low bands and partials.
SHORT_WINDOW_SECONDS = 0.012  # Follows attacks in the bands above CROSSOVER_HZ.
CROSSOVER_HZ = 400
HOP_SECONDS = 0.003
FLOOR_DB = -60
SILENT_DB = -120
TONAL_THRESHOLD = 0.55
MIN_F0 = 50
MAX_F0 = 1000


@dataclass(frozen=True)
class Detail:
    blocks: int
    harmonics: int
    partials: int
    bands: int
    points: int


FULL = Detail(blocks=8, harmonics=24, partials=24, bands=32, points=32)
COARSE = Detail(blocks=3, harmonics=6, partials=4, bands=10, points=6)


@dataclass(frozen=True)
class SoundAnalysis:
    """A sound on a time grid aligned at its loudest moment, with peak level at 0 dB."""
    duration: float
    peak_time: float
    total_db: np.ndarray  # Bands x grid: RMS of everything in each band.
    f0: np.ndarray
    tonal: np.ndarray
    harmonics_db: np.ndarray  # Harmonics x grid.
    partial_frequency: np.ndarray  # Partials x grid.
    partial_db: np.ndarray

    @property
    def times(self):
        return grid_times(self.duration, self.peak_time)


def grid_times(duration, peak):
    return np.r_[np.linspace(0, peak, PRE_PEAK, endpoint=False), np.linspace(peak, duration, POST_PEAK)]


def _db(power):
    return 10 * np.log10(np.maximum(power, 1e-12))


def _to_grid(values, frame_times, grid):
    return np.array([np.interp(grid, frame_times, row) for row in values])


def _band_frames(power, freq, size, window, rate):
    """RMS of each band per frame, in dB, from one-sided power spectra (Parseval)."""
    to_rms = 2 / (size * (window ** 2).sum())
    bands = np.full((BAND_COUNT, len(power)), float(SILENT_DB))
    for band in range(BAND_COUNT):
        if BAND_EDGES[band] >= rate / 2:
            continue
        mask = (freq >= BAND_EDGES[band]) & (freq < BAND_EDGES[band + 1])
        if mask.any():
            bands[band] = _db(power[:, mask].sum(axis=1) * to_rms)
        else:  # The band falls between bins: take its share of the nearest one.
            nearest = np.argmin(np.abs(freq - BAND_CENTERS[band]))
            share = (BAND_EDGES[band + 1] - BAND_EDGES[band]) / freq[1]
            bands[band] = _db(power[:, nearest] * to_rms * share)
    return bands


def _frames(x, size, hop):
    window = np.hanning(size)
    padded = np.pad(x, size // 2)
    starts = np.arange(0, max(1, len(padded) - size + 1), hop)
    spectrum = np.fft.rfft(np.array([padded[start:start + size] for start in starts]) * window, axis=1)
    return spectrum, window, starts


def analyze(signal, rate, timeline=None):
    """Waveform, frequency and loudness over time, split into tonal parts and noise.

    `timeline` is a (duration, peak time) pair. It reads the sound on that grid instead of its
    own, so a render can be compared with its target moment by moment.
    """
    x = np.asarray(signal, dtype=float)
    x = x.mean(axis=1) if x.ndim == 2 else x
    x = x - np.median(x)  # Unlike the mean, leading silence stays exactly silent.
    peak = np.max(np.abs(x))
    if not peak:
        raise ValueError("Cannot analyze silence")
    x = x / peak

    if timeline is None:
        # Trim leading and trailing silence, measured on a 5 ms RMS envelope.
        step = max(1, rate // 200)
        envelope = np.sqrt(np.convolve(x ** 2, np.ones(step) / step, "same"))
        active = np.nonzero(envelope > envelope.max() * 10 ** (-50 / 20))[0]
        x = x[active[0]:active[-1] + 1]
    duration = len(x) / rate

    size = int(rate * WINDOW_SECONDS) // 2 * 2
    short_size = int(rate * SHORT_WINDOW_SECONDS) // 2 * 2
    hop = max(1, int(rate * HOP_SECONDS))
    spectrum, window, starts = _frames(x, size, hop)
    short_spectrum, short_window, _ = _frames(x, short_size, hop)
    power = np.abs(spectrum) ** 2
    magnitude = np.abs(spectrum) * 2 / window.sum()
    freq = np.fft.rfftfreq(size, 1 / rate)
    short_freq = np.fft.rfftfreq(short_size, 1 / rate)
    bin_width = freq[1]
    frame_times = starts / rate

    # Fundamental and how tonal each frame is, from a window-corrected autocorrelation.
    correlation = np.fft.irfft(power, axis=1)
    window_correlation = np.fft.irfft(np.abs(np.fft.rfft(window)) ** 2)
    low_lag, high_lag = int(rate / MAX_F0), min(int(rate / MIN_F0), size // 2)
    normalized = (correlation[:, low_lag:high_lag] / np.maximum(correlation[:, :1], 1e-12)
                  * window_correlation[0] / window_correlation[low_lag:high_lag])
    lags = low_lag + np.argmax(normalized, axis=1)
    frame_f0 = medfilt(rate / lags, 5)
    frame_tonal = np.clip(medfilt(normalized.max(axis=1), 5), 0, 1)

    harmonic_frames = np.full((HARMONICS, len(power)), float(SILENT_DB))
    for frame, f0 in enumerate(frame_f0):
        for harmonic in range(1, HARMONICS + 1):
            center = harmonic * f0 / bin_width
            if center >= len(freq) - 2:
                break
            low, high = max(0, round(center) - 1), round(center) + 2
            harmonic_frames[harmonic - 1, frame] = 20 * np.log10(max(magnitude[frame, low:high].max(), 1e-6))

    # Steady partials that are not simply harmonics: resonances, metal, stone.
    mean_db = (20 * np.log10(np.maximum(magnitude, 1e-6))).mean(axis=0)
    candidates, _ = find_peaks(mean_db, prominence=6)
    candidates = candidates[np.argsort(mean_db[candidates])[::-1]][:PARTIALS]
    partial_frames = np.full((PARTIALS, len(power)), float(SILENT_DB))
    partial_tracks = np.full((PARTIALS, len(power)), 100.0)
    for index, candidate in enumerate(candidates):
        reach = max(2, round(candidate * 0.03))
        low, high = max(0, candidate - reach), min(len(freq), candidate + reach + 1)
        local = magnitude[:, low:high]
        strongest = low + np.argmax(local, axis=1)
        partial_tracks[index] = medfilt(freq[strongest], 5)
        partial_frames[index] = 20 * np.log10(np.maximum(local.max(axis=1), 1e-6))

    # Above the crossover the short window sets the timing.
    long_total = _band_frames(power, freq, size, window, rate)
    short_total = _band_frames(np.abs(short_spectrum) ** 2, short_freq, short_size, short_window, rate)
    total_frames = np.where((BAND_CENTERS >= CROSSOVER_HZ)[:, None], short_total, long_total)

    if timeline is None:
        loudness = (10 ** (total_frames / 10)).sum(axis=0)
        peak_time = min(float(frame_times[np.argmax(loudness)]), duration * 0.9)
    else:
        duration, peak_time = timeline
    grid = grid_times(duration, peak_time)
    return SoundAnalysis(
        duration=duration, peak_time=peak_time,
        total_db=_to_grid(total_frames, frame_times, grid),
        f0=np.interp(grid, frame_times, frame_f0),
        tonal=np.interp(grid, frame_times, frame_tonal),
        harmonics_db=_to_grid(harmonic_frames, frame_times, grid),
        partial_frequency=_to_grid(partial_tracks, frame_times, grid),
        partial_db=_to_grid(partial_frames, frame_times, grid),
    )


def morph(analyses, weights=None):
    """Average sounds on their aligned grids. Levels mix in dB, pitch geometrically."""
    weights = np.full(len(analyses), 1 / len(analyses)) if weights is None else np.asarray(weights) / np.sum(weights)
    if len(analyses) != len(weights):
        raise ValueError("One weight per analysis")

    def mix(name):
        return np.tensordot(weights, np.array([getattr(item, name) for item in analyses]), axes=1)

    # A source only pulls on the pitch where it is tonal itself.
    tonal = np.array([item.tonal for item in analyses])
    pitch_weight = (weights[:, None] * np.maximum(tonal, 1e-3))
    pitch_weight /= pitch_weight.sum(axis=0)
    f0 = np.exp((pitch_weight * np.log(np.array([item.f0 for item in analyses]))).sum(axis=0))

    # Partials stay separate, weakened by their weight, and the strongest survive.
    partial_frequency = np.vstack([item.partial_frequency for item in analyses])
    partial_db = np.vstack([item.partial_db + 20 * np.log10(max(weight, 1e-3))
                            for item, weight in zip(analyses, weights)])
    keep = np.argsort(partial_db.max(axis=1))[::-1][:PARTIALS]
    return SoundAnalysis(
        duration=float(np.exp((weights * np.log([item.duration for item in analyses])).sum())),
        peak_time=float((weights * np.array([item.peak_time for item in analyses])).sum()),
        total_db=mix("total_db"), f0=f0, tonal=mix("tonal"),
        harmonics_db=mix("harmonics_db"), partial_frequency=partial_frequency[keep], partial_db=partial_db[keep],
    )


def distance(first, second):
    """RMS difference in dB between two spectrograms, ignoring overall level and silence."""
    a = np.maximum(first.total_db - first.total_db.max(), FLOOR_DB)
    b = np.maximum(second.total_db - second.total_db.max(), FLOOR_DB)
    audible = (a > FLOOR_DB) | (b > FLOOR_DB)
    if not audible.any():
        return 0.0
    difference = (a - b)[audible]
    return float(np.sqrt(((difference - difference.mean()) ** 2).mean()))


def _reduce(times, values, count, forced=()):
    """Keep the points of a curve that matter most, always keeping the forced times."""
    if count < GRID / 2:  # A rough curve should follow the shape, not chance peaks.
        padded = np.pad(values, 1, mode="edge")
        values = np.r_[values[0], (padded[:-2] + 2 * values + padded[2:])[1:-1] / 4, values[-1]]
    keep = {0, len(times) - 1, *(int(np.argmin(np.abs(times - time))) for time in forced)}
    while len(keep) < count:
        chosen = sorted(keep)
        error = np.abs(values - np.interp(times, times[chosen], values[chosen]))
        worst = int(np.argmax(error))
        if error[worst] < 0.25:
            break
        keep.add(worst)
    return [{"time": round(float(times[index]), 5), "value": round(max(float(values[index]), SILENT_DB), 2)}
            for index in sorted(keep)]


def _cut_blocks(analysis, count):
    """Block boundaries, as grid indices, at the sharpest changes in the spectrum."""
    change = np.maximum(np.diff(np.maximum(analysis.total_db, FLOOR_DB), axis=1), 0).mean(axis=0)
    cuts = {0, GRID}
    for index in np.argsort(change)[::-1]:
        if len(cuts) > count:
            break
        cut = int(index) + 1
        if all(abs(cut - other) >= 4 for other in cuts):
            cuts.add(cut)
    return sorted(cuts)


def _noise_layers(analysis, tonal_power, detail, forced):
    """Noise for all energy the tonal layers do not supply, so nothing they leave out goes missing."""
    times = analysis.times
    groups = np.array_split(np.arange(BAND_COUNT), detail.bands)
    total_power = 10 ** (analysis.total_db / 10)
    noise_db = 10 * np.log10(np.maximum(total_power - tonal_power, total_power * 0.03) + 1e-14)
    top = analysis.total_db.max()
    bands, attack = [], []
    attack_end = min(analysis.duration, analysis.peak_time + 0.03)
    for group in groups:
        group = group[analysis.total_db[group].max(axis=1) > top + FLOOR_DB]  # Stops where the source does.
        if not len(group):
            continue
        level = 10 * np.log10((10 ** (noise_db[group] / 10)).sum(axis=0))
        band = {"low": round(float(BAND_EDGES[group[0]]), 1), "high": round(float(BAND_EDGES[group[-1] + 1]), 1)}
        bands.append({**band, "level_db": _reduce(times, level, detail.points, forced)})
        # Peak-time energy again through a short window, so the attack keeps its edge.
        at_peak = float(np.interp(analysis.peak_time, times, level))
        attack.append({**band, "level_db": [{"time": 0, "value": round(at_peak - 3, 2)},
                                            {"time": round(attack_end - analysis.peak_time, 5), "value": -120.0}]})
    layers = []
    if bands:
        layers.append({"kind": "band_noise", "name": "Noise bands", "gain_db": 3.01, "bands": bands})
    if attack and analysis.peak_time < 0.03:
        layers.append({"kind": "band_noise", "name": "Attack", "gain_db": 3.01, "window": 256,
                       "offset": round(analysis.peak_time, 5), "bands": attack})
    return layers


def _add_tone(tonal_power, frequency, level_db, indices):
    """Add a tone's power to the bands it passes through. A sine of amplitude A has A^2/2."""
    bands = np.searchsorted(BAND_EDGES, frequency) - 1
    inside = (bands >= 0) & (bands < BAND_COUNT)
    np.add.at(tonal_power, (bands[inside], indices[inside]), 10 ** (level_db[inside] / 10) / 2)


def _shaper_layers(analysis, detail, cuts, gain_db, tonal_power):
    times = analysis.times
    gain = 10 ** (gain_db / 20)
    layers = []
    for number, (start, end) in enumerate(zip(cuts, cuts[1:]), 1):
        span = np.arange(start, min(end + 1, GRID))
        if len(span) < 2 or analysis.tonal[span].mean() < TONAL_THRESHOLD:
            continue
        harmonics_db = analysis.harmonics_db[:detail.harmonics][:, span]
        amplitudes = 10 ** (harmonics_db.mean(axis=1) / 20)
        level = harmonics_db.max(axis=0)
        if level.max() < analysis.total_db.max() + FLOOR_DB:
            continue
        local = times[span] - times[span[0]]
        drive = np.clip(10 ** ((level - level.max()) / 40), 0.3, 1)
        fade = min(0.005, float(local[-1]) / 4)
        inner = [point for point in _reduce(local, level, detail.points) if fade < point["time"] < local[-1] - fade]
        curve = [{"time": 0, "value": -120.0}, {"time": round(fade, 5), "value": round(float(level[0]), 2)}, *inner,
                 {"time": round(float(local[-1]), 5), "value": -120.0}]
        shape = amplitudes / amplitudes.max()
        layers.append({
            "kind": "shaper", "name": f"Block {number}", "gain_db": round(3.01 + gain_db, 2),
            "offset": round(float(times[span[0]]), 5),
            "frequency": _reduce(local, np.clip(analysis.f0[span], 20, 4000), detail.points),
            "level_db": curve, "drive": _reduce(local, drive, detail.points),
            "harmonics": [round(float(value), 4) for value in shape],
        })
        for harmonic, relative in enumerate(shape, 1):
            _add_tone(tonal_power, analysis.f0[span] * harmonic, level + 20 * np.log10(max(relative * gain, 1e-6)), span)
    return layers


def _partial_layer(analysis, detail, gain_db, tonal_power):
    times = analysis.times
    strength = analysis.partial_db.max(axis=1)
    tracks = []
    for index in np.argsort(strength)[::-1][:detail.partials]:
        if strength[index] < analysis.total_db.max() + FLOOR_DB:
            continue
        frequency = np.clip(analysis.partial_frequency[index], 20, 20000)
        level = np.maximum(analysis.partial_db[index], SILENT_DB)
        tracks.append({"frequency": _reduce(times, frequency, detail.points),
                       "level_db": _reduce(times, level, detail.points)})
        _add_tone(tonal_power, frequency, level + gain_db, np.arange(GRID))
    if not tracks:
        return []
    return [{"kind": "partial_bank", "name": "Partials", "gain_db": round(3.01 + gain_db, 2), "tracks": tracks}]


def blueprint(analysis, detail, *, name="Imitation", shaper_gain=0.0, partial_gain=0.0, cuts=None):
    """Turn an analysis into a sound made only of generated layers."""
    cuts = cuts or _cut_blocks(analysis, detail.blocks)
    forced = [analysis.peak_time, *(analysis.times[cut] for cut in cuts[1:-1])]
    tonal_power = np.zeros((BAND_COUNT, GRID))
    tonal = [*_shaper_layers(analysis, detail, cuts, shaper_gain, tonal_power),
             *_partial_layer(analysis, detail, partial_gain, tonal_power)]
    layers = [*_noise_layers(analysis, tonal_power, detail, forced), *tonal]
    if not layers:
        raise ValueError("Nothing audible to rebuild")
    return {"name": name, "category": "Imitation", "generator_type": "hybrid",
            "duration": round(max(0.05, analysis.duration), 4), "layers": layers}


def render_spec(spec, seed=1, rate=48000, engine=None):
    sound = SoundSpecification.model_validate({**spec, "seed": seed})
    settings = ExportSettings(sample_rate=rate, channels=1, normalize=True, fade_in=0.001, fade_out=0.01)
    return (engine or AudioEngine(None)).render(sound, settings)[:, 0]


def imitate(target, detail, *, name="Imitation", seed=1, iterations=5):
    """Rebuild a target, then render, compare and correct. Returns the closest spec and its distance."""
    engine = AudioEngine(None)
    shaper_gain, partial_gain = 0.0, 0.0
    work = target
    best, best_distance = None, float("inf")
    cuts = _cut_blocks(target, detail.blocks)

    def score(candidate, shaper, partial):
        spec = blueprint(candidate, detail, name=name, shaper_gain=shaper, partial_gain=partial, cuts=cuts)
        heard = analyze(render_spec(spec, seed, engine=engine), 48000, (target.duration, target.peak_time))
        return spec, heard, distance(heard, target)

    for _ in range(iterations):
        # The balance of tonal parts against noise, one step at a time.
        options = [(float(np.clip(shaper_gain + a, -24, 6)), float(np.clip(partial_gain + b, -24, 6)))
                   for a in (-3, 0, 3) for b in (-3, 0, 3)]
        results = [(score(work, *option), option) for option in options]
        (spec, heard, value), (shaper_gain, partial_gain) = min(results, key=lambda item: item[0][2])
        if value < best_distance:
            best, best_distance = spec, value
        # What is still missing or too loud corrects the energy the noise is built from.
        missing = np.maximum(target.total_db - target.total_db.max(), FLOOR_DB) \
            - np.maximum(heard.total_db - heard.total_db.max(), FLOOR_DB)
        audible = target.total_db - target.total_db.max() > FLOOR_DB
        missing -= missing[audible].mean() if audible.any() else 0
        correction = np.clip(missing * 0.6, -6, 6)
        work = replace(work, total_db=np.clip(work.total_db + correction, target.total_db - 18, target.total_db + 18))
    return best, best_distance
