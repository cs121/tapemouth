"""Repeats, inserts and removes sections of the whole song: regions, automation, markers, chords, tempo and time signatures."""

from gui.automation_moving import height, parameters
from gui.automation_writing import EDGE, curve_of, store_curve
from gui.region_editing import carve
from models.arrangement import MAX_AUTOMATION_POINTS, MAX_CLIPS, MAX_MARKERS, MAX_START_BEAT
from models.musical_time import MAX_EVENTS, MeterChange, TempoChange

END = 1e6  # beats, behind every song


def pieces(action, first, last):
    """The new song as parts of the old one: [(from, to, new place)]."""
    if action == "repeat":
        return [(0, last, 0), (first, last, last), (last, END, 2 * last - first)]
    if action == "silence":
        return [(0, first, 0), (first, END, last)]
    return [(0, first, 0), (last, END, first)]


def steps(events, parts, before):
    """Rebuild a list of (beat, value) in which every value holds until the next. `before` holds at the start."""
    result, held = [], before
    for start, end, place in parts:
        if end <= start:
            continue
        inside = [(start, next((value for beat, value in reversed(events) if beat <= start + 1e-6), before))]
        inside += [(beat, value) for beat, value in events if start + 1e-6 < beat < end - 1e-6]
        for beat, value in inside:
            if value != held:
                result.append((beat - start + place, value))
                held = value
    return result


def curve(points, parts):
    result = []
    for start, end, place in parts:
        if end <= start:
            continue
        inside = [(beat - start + place, value) for beat, value in points if start < beat < end]
        result.append((place, height(points, start)))
        result += inside
        if end < END:
            result.append((place + end - start - EDGE, height(points, end)))
    result = sorted({round(beat, 6): (beat, value) for beat, value in result}.values())
    kept = []
    for index, (beat, value) in enumerate(result):  # leave out what lies on the line between its neighbours
        if kept and index + 1 < len(result):
            (left, low), (right, high) = kept[-1], result[index + 1]
            if abs(low + (high - low) * (beat - left) / (right - left) - value) < 1e-6:
                continue
        kept.append((beat, value))
    return kept[:-1] if len(kept) > 1 and kept[-1][1] == kept[-2][1] else kept


def rearrange(model, action, first, last):
    """Change the project in place. Raises ValueError when the result would not fit."""
    parts = pieces(action, first, last)
    clips = []
    for track in model.tracks:
        placed = []
        for clip in track.clips:
            for start, end, place in parts:
                if end > start:
                    placed += [part.model_copy(update={"beat": part.beat - start + place}, deep=True) for part in carve(model, clip, start, end)[1]]
        if len(placed) > MAX_CLIPS:
            raise ValueError(f"{track.name} would hold more than {MAX_CLIPS} regions.")
        if any(clip.beat > MAX_START_BEAT for clip in placed):
            raise ValueError("The song would become too long.")
        clips.append(placed)
    curves = [{parameter: curve(curve_of(track, parameter), parts) for parameter in parameters(track)} for track in model.tracks]
    if any(len(points) > MAX_AUTOMATION_POINTS for found in curves for points in found.values()):
        raise ValueError("The automation would hold too many points.")
    tempos = steps([(p.beat, (p.bpm, p.ramp)) for p in model.tempos], parts, (model.bpm, model.bpm_ramp))
    meters = steps([(p.beat, (p.numerator, p.denominator)) for p in model.meters], parts, (model.numerator, model.denominator))
    clock = model.clock
    if action == "cut" and not first:  # the song begins with what was in the middle
        model.bpm, model.bpm_ramp = clock.bpm_at(last), next((p.ramp for p in reversed(model.tempos) if p.beat <= last + 1e-6), model.bpm_ramp)
        model.numerator, model.denominator = clock.meter(last)
    tempos, meters = [[event for event in events if event[0] > 1e-6] for events in (tempos, meters)]
    markers = [marker.model_copy(update={"beat": marker.beat - start + place}) for start, end, place in parts
               for marker in model.markers if start <= marker.beat < end]
    chords = steps([(chord.beat, chord.model_copy(update={"beat": 0})) for chord in model.chords], parts, None)
    if max(len(tempos), len(meters), len(chords)) > MAX_EVENTS or len(markers) > MAX_MARKERS:
        raise ValueError("The song would hold too many markers, chords or tempo changes.")
    for track, placed, found in zip(model.tracks, clips, curves):
        track.clips[:] = placed
        for parameter, points in found.items():
            store_curve(track, parameter, points)
    model.tempos = [TempoChange(beat=beat, bpm=bpm, ramp=ramp) for beat, (bpm, ramp) in tempos]
    model.meters = [MeterChange(beat=beat, numerator=numerator, denominator=denominator) for beat, (numerator, denominator) in meters]
    model.markers = sorted(markers, key=lambda marker: marker.beat)
    model.chords = [chord.model_copy(update={"beat": beat}) for beat, chord in chords if chord is not None]


class SectionController:
    """Controller for ArrangementView. A section is the cycle range."""

    def __init__(self, view):
        self.view = view

    def edit_section(self, action):
        view = self.view
        bounds = view.timeline.time_range
        if bounds is None:
            view.window.fail("Drag a cycle range in the ruler first. It marks the section.")
            return
        first, last = bounds
        draft = view.model.model_copy(deep=True)
        try:
            rearrange(draft, action, first, last)
        except ValueError as exc:
            view.window.fail(str(exc))
            return

        def apply():
            for name in ("bpm", "bpm_ramp", "numerator", "denominator", "tempos", "meters", "markers", "chords"):
                setattr(view.model, name, getattr(draft, name))
            for track, changed in zip(view.model.tracks, draft.tracks):
                for name in ("clips", "volume", "pan_points", "effects", "plugin_instrument"):
                    setattr(track, name, getattr(changed, name))
            view.set_selection((view.selection[0], -1), set())
            if action == "repeat":  # the copy can be repeated at once
                view.timeline.time_range = last, 2 * last - first

        view.change(apply)
        view.window.statusBar().showMessage({"repeat": "Section repeated", "silence": "Silence inserted", "cut": "Section removed"}[action])


SectionEditing = SectionController
