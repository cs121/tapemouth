"""Flex Time: moves transients of a recording by stretching the audio between them. Pitch stays the same."""

import numpy as np

from audio.region_stretch import method
from audio.samples.performance_edit import transient_slices
from audio.samples.time_pitch import stretch, tones_and_strokes, vocoder
from audio.samples.waveform_edit import apply_sample_edits
from models.arrangement import FlexMarker

LEAD = 0.003  # seconds a marker sits before its transient
JOINT = 0.005  # seconds of crossfade between stretched passages
CLOSEST = 0.02  # seconds between two markers


def anchors(markers, duration):
    """Matching source and target times. Both ends of the recording stay where they are."""
    inside = [(marker.source, marker.target) for marker in markers
              if 0 < marker.source < duration and 0 < marker.target < duration]
    return tuple(np.array(axis) for axis in zip((0.0, 0.0), *inside, (duration, duration)))


def warp(data, markers, rate, mode=""):
    if not markers:
        return data
    sources, targets = (np.rint(axis * rate).astype(int) for axis in anchors(markers, len(data) / rate))
    if mode == "polyphonic":  # tones glide from one speed to the next, strokes stay sharp
        tones, beats = tones_and_strokes(np.asarray(data, np.float64), rate)
        moved = vocoder(tones, lambda at: np.interp(at, targets, sources), rate, len(data))
        return (moved + passages(beats, sources, targets, rate, "rhythmic")).astype(data.dtype, copy=False)
    return passages(data, sources, targets, rate, mode)


def passages(data, sources, targets, rate, mode):
    """Stretch what lies between the markers, one passage after the other."""
    joint = round(JOINT * rate)
    output = np.zeros_like(data)
    shifts = targets - sources
    # Neighbours that move together stay one untouched passage.
    edges = [0, *(index for index in range(1, len(shifts) - 1)
                  if not shifts[index - 1] == shifts[index] == shifts[index + 1]), len(shifts) - 1]
    for start, stop in zip(edges, edges[1:]):
        first, last = sources[start], sources[stop]
        begin, end = targets[start], targets[stop]
        if last <= first or end <= begin:
            continue
        tail = min(joint, len(data) - last, len(data) - end)
        passage = data[first:last + tail]
        length = end - begin + tail
        if length != len(passage):
            passage = stretch(passage, length / len(passage), rate, mode).astype(data.dtype, copy=False)
        passage = passage[:length]
        fade = min(joint, len(passage)) if begin else 0
        ramp = np.linspace(0, 1, fade, endpoint=False, dtype=data.dtype)[:, None]
        output[begin:begin + fade] = output[begin:begin + fade] * (1 - ramp) + passage[:fade] * ramp
        output[begin + fade:begin + len(passage)] = passage[fade:]
    return output


def warp_peaks(peaks, markers, duration):
    """The waveform overview of the warped recording, taken from the overview of the source."""
    if not markers or peaks is None or not len(peaks):
        return peaks
    count = len(peaks)
    sources, targets = anchors(markers, duration)
    places = np.interp(np.arange(count) * duration / count, targets, sources) * count / duration
    indices = np.clip(places.astype(int), 0, count - 1)
    return np.stack((np.minimum.reduceat(peaks[:, 0], indices), np.maximum.reduceat(peaks[:, 1], indices)), axis=1)


def source_audio(samples, clip):
    """The complete recording of a region with its waveform edits and Flex Time."""
    data, rate = samples.load_arrangement(clip.sample_id)
    data = apply_sample_edits(data, clip.sample_edits)
    return warp(data, clip.flex_time, rate, method(clip, data, rate) if clip.flex_time else ""), rate


def detect_markers(data, rate, sensitivity=0.6):
    """One unmoved marker per transient. `sensitivity` from 0 to 1 also finds quieter ones."""
    markers, last = [], 0.0
    for _, _, attack in transient_slices(data, rate, 6 + 36 * sensitivity, 2, 20, 60):
        place = attack / rate - LEAD
        if place - last >= CLOSEST and len(data) / rate - place >= CLOSEST:
            markers.append(FlexMarker(source=place, target=place))
            last = place
    return markers


def quantize_markers(markers, clock, origin, step, strength=1.0, bounds=(0, float("inf"))):
    """Move transients to the grid. `origin` is the project time in seconds of the recording's start.

    Every grid line takes its nearest transient. The others keep their place between their neighbours.
    """
    slots = {}
    for index, marker in enumerate(markers):
        if not bounds[0] <= marker.target < bounds[1]:
            continue
        beat = clock.beat(origin + marker.target + LEAD)
        line = clock.seconds(round(beat / step) * step) - origin - LEAD
        distance = abs(line - marker.target)
        key = round(beat / step)
        if line > CLOSEST and (key not in slots or distance < slots[key][0]):
            slots[key] = distance, index, line
    moved = {index: markers[index].target + (line - markers[index].target) * strength
             for _, index, line in slots.values()}
    fixed = [index for index, marker in enumerate(markers) if not bounds[0] <= marker.target < bounds[1]]
    moved |= {index: markers[index].target for index in fixed}
    return arranged(markers, moved)


def arranged(markers, moved):
    """Give the markers named in `moved` new targets and keep all targets in order."""
    if not moved:
        return list(markers)
    end = markers[-1].target + 1e6
    known = sorted(moved)
    before = [0.0, *(markers[index].target for index in known), end]
    after = [0.0, *(moved[index] for index in known), end + moved[known[-1]] - markers[known[-1]].target]
    result, last = [], 0.0
    for index, marker in enumerate(markers):
        target = moved.get(index, float(np.interp(marker.target, before, after)))
        last = max(target, last + CLOSEST / 2)
        result.append(marker.model_copy(update={"target": last}))
    return result
