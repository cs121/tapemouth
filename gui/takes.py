"""Take folders and comping: a region can hold several recordings of the same passage and play one of them."""

from functools import partial

from gui.region_editing import EPSILON, carve, crop
from models.arrangement import MAX_TAKES, AudioClip, AudioTrack, Take

SEAM = 0.005  # seconds of fade where two takes meet
TOLERANCE = 0.02  # seconds a take may be shorter than the region


def take_of(clip, offset=0.0):
    return Take(name=clip.name, sample_id=clip.sample_id, duration=clip.duration, offset=offset,
                sample_edits=clip.sample_edits)


def switched(clip, index):
    """The region playing another take at the same song position, or None when that take does not cover it."""
    if index == clip.take:
        return clip
    takes = list(clip.take_list)
    takes[clip.take] = take_of(clip, takes[clip.take].offset)
    take = takes[index]
    shift = take.offset - takes[clip.take].offset
    start, end = clip.source_start + shift, clip.end + shift
    if start < -TOLERANCE or end > take.duration + TOLERANCE:
        return None
    return clip.model_copy(update={
        "name": take.name, "flex_pitch": [], "flex_time": [], "sample_id": take.sample_id,
        "duration": take.duration, "sample_edits": take.sample_edits, "source_start": max(0.0, start),
        "source_end": min(take.duration, end), "takes": takes, "take": index,
        "fade_in": clip.fade_duration("fade_in"), "fade_out": clip.fade_duration("fade_out"),
        "fade_in_start": None, "fade_out_end": None, "loop": None})


def take_view(model, clip, number):
    """What a take holds at the place of the region, as a region to draw. None when it holds nothing there."""
    if number == clip.take:
        return clip
    take = clip.takes[number]
    shift = take.offset - clip.takes[clip.take].offset
    start, end = max(0.0, clip.source_start + shift), min(take.duration, clip.end + shift)
    if end - start < SEAM:
        return None
    return AudioClip(name=take.name, sample_id=take.sample_id, duration=take.duration, sample_edits=take.sample_edits,
                     source_start=start, source_end=end, gain_db=clip.gain_db,
                     beat=max(0, model.clock.advance(clip.beat, start - shift - clip.source_start)))


def seamed(clip, left=True, right=True):
    """Short fades hide the jump between two recordings."""
    update = {}
    if left and not clip.fade_in:
        update |= {"fade_in": SEAM, "fade_in_start": None}
    if right and not clip.fade_out:
        update |= {"fade_out": SEAM, "fade_out_end": None}
    return clip.model_copy(update=update)


def record_over(model, clips, new):
    """Lay a new recording over a track. Where it meets older recordings, both become takes of one region."""
    result, gaps = [], [(new.beat, new.beat + model.region_beats(new))]
    for clip in clips:
        if clip.is_midi or clip.generated or clip.loop_beats or clip.mute:
            result.append(clip)
            continue
        outside, remaining = [clip], []
        for first, last in gaps:
            pieces, uncovered = [], [(first, last)]
            for part in outside:
                kept, inside = carve(model, part, first, last)
                pieces += kept
                for old in inside:
                    start, end = old.beat, old.beat + model.region_beats(old)
                    takes = list(old.take_list or [take_of(old)])
                    if len(takes) >= MAX_TAKES:
                        takes.pop(0 if old.take else 1)
                    active = min(old.take, len(takes) - 1)
                    fresh = crop(model, new, start, end)
                    offset = fresh.source_start - (old.source_start - takes[active].offset)
                    result.append(seamed(fresh.model_copy(update={
                        "takes": [*takes, take_of(new, offset)], "take": len(takes)})))
                    uncovered = [part for low, high in uncovered for part in ((low, min(high, start)), (max(low, end), high))
                                 if part[1] - part[0] > EPSILON]
            outside = pieces
            remaining += uncovered
        if len(outside) > 1 or outside[0:1] != [clip]:
            middle = new.beat
            outside = [seamed(piece, left=piece.beat > middle, right=piece.beat <= middle) for piece in outside]
        result += outside
        gaps = remaining
    result += [crop(model, new, first, last) for first, last in gaps if model.clock.span(first, last) > 0.01]
    return result


class TakeController:
    """Controller for ArrangementView take folders and comping."""

    def __init__(self, view):
        self.view = view

    def add_recording(self, row, passes):
        """Add recorded passes to a track. `passes` holds one region per run through the cycle."""
        return self.add_recordings({row: passes})

    def add_recordings(self, recordings):
        """Prepare all edits before committing one undo step for a synchronized take."""
        view = self.view
        updates = {}
        for row, passes in recordings.items():
            clips = list(view.model.tracks[row].clips)
            for clip in passes:
                clips = record_over(view.model, clips, clip)
            updates[row] = clips
        if not view.room_for({row: len(clips) - len(view.model.tracks[row].clips) for row, clips in updates.items()}):
            return False

        def apply():
            for row, clips in updates.items():
                view.model.tracks[row].clips[:] = clips
                self.load_clip_peaks(clips)
            row = next(iter(recordings))
            newest = recordings[row][-1].sample_id
            view.select(row, next((i for i, clip in enumerate(updates[row]) if clip.sample_id == newest), -1))

        view.change(apply)
        return all(view.model.tracks[row].clips == clips for row, clips in updates.items())

    def load_clip_peaks(self, clips):
        view = self.view
        for clip in clips:
            if not clip.is_midi and clip.source_key not in view.timeline.peaks:
                view.timeline.peaks[clip.source_key] = view.load_peaks(clip)

    def take_range(self, row, clip):
        """Beats of the marquee inside a region, or None for the whole region."""
        view = self.view
        marquee = view.timeline.marquee
        if marquee is None or not marquee[2] <= row <= marquee[3]:
            return None
        first = max(marquee[0], clip.beat)
        last = min(marquee[1], clip.beat + view.model.region_beats(clip))
        return (first, last) if last - first > EPSILON else None

    def choose_take(self, row, index, take):
        """Play another take in the region, or only in its marquee range (comping)."""
        view = self.view
        clip = view.model.tracks[row].clips[index]
        bounds = self.take_range(row, clip)
        outside, inside = carve(view.model, clip, *bounds) if bounds else ([], [clip])
        chosen = [switched(piece, take) for piece in inside]
        if any(piece is None for piece in chosen):
            view.window.fail("This take does not cover the whole range. Select a shorter one with the marquee.")
            return
        chosen = [seamed(piece, left=any(other.beat < piece.beat for other in outside),
                         right=any(other.beat > piece.beat for other in outside)) for piece in chosen]
        outside = [seamed(piece, left=piece.beat > chosen[0].beat, right=piece.beat < chosen[0].beat)
                   for piece in outside]
        self.load_clip_peaks(chosen)
        view.timeline.marquee = None
        view.replace_regions({(row, index): [*chosen, *outside]}, chosen)

    def toggle_take_lanes(self, row=None):
        """Open or close the take folder of a track."""
        view = self.view
        row = view.selection[0] if row is None else row
        if 0 <= row < len(view.model.tracks):
            track = view.model.tracks[row]
            view.change(lambda: setattr(track, "takes_open", not track.takes_open), live=True)

    def swipe_take(self, row, number, first, last):
        """Quick Swipe Comping: play a take between two beats. A click takes the whole passage below it."""
        view = self.view
        clips, result, fresh = view.model.tracks[row].clips, [], []
        for clip in clips:
            fits = not clip.is_midi and number < len(clip.take_list)
            end = clip.beat + view.model.region_beats(clip)
            if fits and first == last and clip.beat <= first < end:
                outside, inside = [], [clip]
            elif fits and first < last:
                outside, inside = carve(view.model, clip, first, last)
            else:
                outside, inside = [clip], []
            if not inside or number == clip.take:
                result.append(clip)
                continue
            pieces = [switched(piece, number) for piece in inside]
            if any(piece is None for piece in pieces):
                view.window.fail("This take does not cover the whole passage. Swipe over the part with a waveform.")
                return
            fresh += [seamed(piece) for piece in pieces]
            result += [seamed(piece) for piece in outside]
        if not fresh:
            return
        result, chosen = self.merged(result + fresh, fresh)
        if not view.room_for({row: len(result) - len(clips)}):
            return
        self.load_clip_peaks(fresh)

        def apply():
            clips[:] = result
            picked = {(row, index) for index, clip in enumerate(result) if any(clip is piece for piece in chosen)}
            view.set_selection(min(picked), picked)

        view.change(apply)

    def merged(self, clips, chosen):
        """Join neighbouring passages of the same take again. Returns all regions and the chosen ones."""
        view = self.view
        result, chosen = [], list(chosen)
        for clip in sorted(clips, key=lambda clip: clip.beat):
            last = result[-1] if result else None
            if (last is not None and not last.is_midi and not clip.is_midi and last.take_list and clip.take_list
                    and last.take == clip.take and (joined := view.joined_source([last, clip])) is not None):
                if any(piece is last or piece is clip for piece in chosen):
                    chosen.append(joined)
                result[-1] = joined
            else:
                result.append(clip)
        return result, chosen

    def step_take(self, direction):
        view = self.view
        clip = view.clip()
        if clip is not None and not clip.is_midi and clip.take_list:
            self.choose_take(*view.selection, (clip.take + direction) % len(clip.takes))

    def flatten_takes(self):
        """Keep only the takes that are heard."""
        self.view.map_regions(lambda clip: clip if clip.is_midi else clip.model_copy(update={"takes": [], "take": 0}))

    def unpack_takes(self, row, index):
        """Place every other take on a new muted track below."""
        view = self.view
        clip = view.model.tracks[row].clips[index]
        others = [piece for number in range(len(clip.takes)) if number != clip.take
                  and (piece := switched(clip, number)) is not None]
        if not others or not view.track_room(len(others)):
            return
        tracks = [AudioTrack(name=piece.name, mute=True, clips=[piece.model_copy(update={"takes": [], "take": 0})])
                  for piece in others]

        def apply():
            self.load_clip_peaks(others)
            view.model.tracks[row].clips[index] = clip.model_copy(update={"takes": [], "take": 0})
            view.model.tracks[row + 1:row + 1] = tracks

        view.change(apply)

    def fill_takes(self, menu, row, index):
        view = self.view
        clip = view.model.tracks[row].clips[index]
        section = menu.addMenu("Takes in Marquee" if self.take_range(row, clip) else "Takes")
        for number, take in enumerate(clip.takes):
            action = section.addAction(f"{number + 1}  {take.name}", partial(self.choose_take, row, index, number))
            action.setCheckable(True)
            action.setChecked(number == clip.take)
        section.addSeparator()
        section.addAction("Close Take Folder" if view.model.tracks[row].takes_open else "Open Take Folder",
                          partial(self.toggle_take_lanes, row))
        section.addAction("Flatten", self.flatten_takes)
        section.addAction("Unpack to New Tracks", partial(self.unpack_takes, row, index))


TakeEditing = TakeController
