"""Lets automation curves travel with the regions they belong to."""

from gui.automation_writing import EDGE, INSTRUMENT, curve_of, device, device_kind, store_curve
from models.arrangement import MAX_AUTOMATION_POINTS


def parameters(track):
    """Every parameter of a track that has a curve."""
    found = [name for name in ("volume", "pan") if curve_of(track, name)]
    slots = [*range(len(track.effects)), *([INSTRUMENT] if track.plugin_instrument is not None else [])]
    return found + [(slot, name) for slot in slots for name, points in device(track, slot).parameter_automation.items() if points]


def height(curve, beat):
    """The value of a curve at a beat, read along the straight lines between its points."""
    before = next(((at, value) for at, value in reversed(curve) if at <= beat), None)
    after = next(((at, value) for at, value in curve if at > beat), None)
    if before is None or after is None:
        return (before or after)[1]
    return before[1] + (after[1] - before[1]) * (beat - before[0]) / (after[0] - before[0])


def lifted(track, first, last):
    """{parameter: (kind of its plug-in, points from `first` on)} of the curves that move between two beats."""
    result = {}
    for parameter in parameters(track):
        curve = curve_of(track, parameter)
        inside = [(beat - first, value) for beat, value in curve if first + EDGE < beat < last - EDGE]
        ends = height(curve, first), height(curve, last)
        if inside or abs(ends[0] - ends[1]) > 1e-9:
            kind = None if isinstance(parameter, str) else device_kind(device(track, parameter[0]))
            result[parameter] = kind, [(0.0, ends[0]), *inside, (last - first, ends[1])]
    return result


def cleared(track, first, last):
    """Take the points between two beats away. What lies outside keeps its shape."""
    for parameter in parameters(track):
        curve = curve_of(track, parameter)
        kept = [point for point in curve if not first + EDGE < point[0] < last - EDGE]
        if len(kept) < len(curve):
            edges = [(beat, height(curve, beat)) for beat in (first, last) if all(abs(beat - at) > EDGE for at, _ in kept)]
            store_curve(track, parameter, [*kept, *edges])


def laid(track, curves, beat):
    """Write lifted curves at another place. Those of a plug-in need the same plug-in in the same slot."""
    for parameter, (kind, points) in curves.items():
        if not isinstance(parameter, str):
            slot = parameter[0]
            there = track.plugin_instrument if slot == INSTRUMENT else track.effects[slot] if slot < len(track.effects) else None
            if there is None or device_kind(there) != kind:
                continue
        curve, last = curve_of(track, parameter), beat + points[-1][0]
        moved = [(beat + at, value) for at, value in points]
        outside = [point for point in curve if point[0] < beat - EDGE or point[0] > last + EDGE]
        if curve:  # the old curve goes on where the region ends
            outside += [(at, height(curve, at)) for at in (beat - EDGE, last + EDGE) if at >= 0]
        result = sorted({round(at, 6): (at, value) for at, value in [*outside, *moved]}.values())
        if len(result) <= MAX_AUTOMATION_POINTS:
            store_curve(track, parameter, result)
