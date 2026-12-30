"""Stretches regions, always from the first recording, so that nothing is lost when the length changes again."""

import numpy as np

from audio.renderer import wav_bytes
from audio.samples.performance_edit import transient_slices
from audio.samples.time_pitch import stretch, tones_and_strokes
from audio.samples.waveform_edit import apply_sample_edits
from models.arrangement import FlexMarker, StretchOrigin
from models.preset import ExportSettings

SHORTEST, LONGEST = 0.2, 5.0
MARGIN = 5.0  # seconds of a long file that stay around a short region
PROBE = 20  # seconds that are heard to tell the material


def material(data, rate):
    """The method that suits a recording: drums, a single voice or everything else."""
    from audio.pitch import detect_pitch
    if len(data) > PROBE * rate:
        first = (len(data) - PROBE * rate) // 2
        data = data[first:first + PROBE * rate]
    data = np.asarray(data, np.float64)
    power = float(np.sum(data ** 2))
    if len(data) < rate // 10 or power < 1e-9:
        return "polyphonic"
    _, strokes = tones_and_strokes(data, rate)
    if float(np.sum(strokes ** 2)) > 0.45 * power:
        return "rhythmic"
    level = np.sqrt(np.mean(data ** 2))
    windows = data[:len(data) // 480 * 480].reshape(-1, 480, data.shape[1])
    loud = np.sqrt((windows ** 2).mean(axis=(1, 2))) > 0.25 * level
    segments = detect_pitch(data, rate)
    pitched = sum(segment.end - segment.start for segment in segments)
    if pitched > 0.75 * loud.sum() * 480 / rate and has_fundamental(data, rate, segments):
        return "monophonic"
    return "rhythmic" if float(np.sum(strokes ** 2)) > 0.3 * power and len(transient_slices(data, rate, 24, 2, 20, 60)) > 8 else "polyphonic"


def has_fundamental(data, rate, segments):
    """A chord repeats like a single tone too, but nothing sounds at the pitch that this seems to have."""
    mono, found, total = data.mean(axis=1), 0, 0
    for segment in segments:
        part = mono[round(segment.start * rate):round(segment.end * rate)]
        pitch = 440 * 2 ** ((segment.pitch - 69) / 12)
        power = np.abs(np.fft.rfft(part * np.hanning(len(part)))) ** 2
        near = lambda f: slice(int(f * 0.95 * len(part) / rate), int(f * 1.05 * len(part) / rate) + 2)  # noqa: E731
        if power[near(pitch)].sum() > 0.003 * power[:near(6 * pitch).stop].sum():
            found += len(part)
        total += len(part)
    return found > 0.6 * total


def method(clip, data, rate):
    """The name for audio.samples.time_pitch."""
    if clip.algorithm == "auto":
        return material(data, rate)
    return "" if clip.algorithm == "classic" else clip.algorithm


def restretched(clip, factor, samples):
    """Return the region at `factor` times its length, and the overview of its new file."""
    if clip.sample_edits:  # a region with edits in its waveform starts anew with them
        data, rate = samples.load_arrangement(clip.sample_id)
        data = apply_sample_edits(data, clip.sample_edits)
        edited = samples.import_bytes(wav_bytes(data, ExportSettings(bit_depth=32, sample_rate=rate)), clip.name, arrangement=True)
        clip = clip.model_copy(update={"sample_id": edited, "sample_edits": [], "origin": None})
    origin = clip.origin if clip.origin is not None and clip.origin.result == clip.sample_id else None
    if origin is None:
        start, end = 0.0, clip.duration
        if clip.duration > 60 and clip.length < clip.duration / 2:
            start, end = max(0.0, clip.source_start - MARGIN), min(clip.duration, clip.end + MARGIN)
        origin = StretchOrigin(sample_id=clip.sample_id, start=start, end=end, factor=1, result=clip.sample_id)
        shift = start
    else:
        shift = 0.0
    total = origin.factor * factor
    if not SHORTEST <= total <= LONGEST:
        raise ValueError("Audio can be stretched to between a fifth and five times its length.")
    data, rate = samples.load_arrangement(origin.sample_id)
    data = data[round(origin.start * rate):round(origin.end * rate)]
    if abs(total - 1) < 1e-6 and origin.start == 0 and origin.end >= len(data) / rate - 1e-6:
        sample_id = origin.sample_id
    else:
        settings = ExportSettings(bit_depth=32, sample_rate=rate)
        result = stretch(data, total, rate, method(clip, data, rate)).astype(np.float32)
        sample_id = samples.import_bytes(wav_bytes(result, settings), clip.name, arrangement=True)
    duration, peaks = samples.arrangement_overview(sample_id)

    def moved(seconds):
        return None if seconds is None else min(duration, max(0.0, (seconds - shift) * factor))

    start, end = moved(clip.source_start), moved(clip.end)
    update = {
        "sample_id": sample_id, "duration": duration, "source_start": start, "source_end": None if duration - end < 1e-4 else end,
        "fade_in": clip.fade_in * factor, "fade_out": clip.fade_out * factor, "fade_in_start": moved(clip.fade_in_start),
        "fade_out_end": moved(clip.fade_out_end), "loop": None, "sample_edits": [], "generator": None, "sampler_kit": None, "frozen": False,
        "flex_time": [FlexMarker(source=moved(m.source), target=moved(m.target)) for m in clip.flex_time],
        "flex_pitch": [p.model_copy(update={"start": moved(p.start), "end": moved(p.end)}) for p in clip.flex_pitch
                       if moved(p.end) - moved(p.start) > 1e-3],
        "origin": origin.model_copy(update={"factor": total, "result": sample_id}),
        "follow_bpm": clip.follow_bpm / factor if clip.follow_bpm else 0,
    }
    return clip.model_copy(update=update), peaks


def tempo_factor(clip, clock):
    """How much longer a region has to get that follows the tempo, 1 while it fits or cannot follow any further."""
    if not clip.follow_bpm:
        return 1.0
    beats = clip.length * clip.follow_bpm / 60
    factor = clock.span(clip.beat, clip.beat + beats) / clip.length
    stretched = clip.origin.factor if clip.origin is not None and clip.origin.result == clip.sample_id else 1
    return factor if abs(factor - 1) > 1e-4 and SHORTEST <= stretched * factor <= LONGEST else 1.0
