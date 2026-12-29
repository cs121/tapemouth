"""Region commands of the tracks area: split, join, loop, copy, move, fade, mute, stretch and bounce."""

from collections import Counter

import numpy as np

from audio.engine_session import render_arrangement
from audio.renderer import wav_bytes
from audio.flex_time import source_audio
from audio.samples.stretch import stretch
from audio.tempo import estimate_tempo
from models.arrangement import (
    CONTROLS, MAX_ARRANGEMENT_SECONDS, MAX_CLIPS, MAX_NOTES, MAX_START_BEAT, MIN_EDIT_LENGTH, Arrangement, AudioTrack,
    MidiClip, control_points,
)
from models.preset import ExportSettings

EPSILON = 1e-6


def shortest(model, clip):
    return 1 / 64 if clip.is_midi else MIN_EDIT_LENGTH * model.clock.bpm_at(clip.beat) / 60


def crop(model, clip, first, last):
    """The part of one pass of a region between two project beats."""
    start, end = first - clip.beat, last - clip.beat
    if clip.is_midi:
        return clip.cropped(clip.offset + start, clip.offset + end, first)
    right = clip.end if end >= model.clip_beats(clip) - EPSILON else clip.source_start + model.clock.span(clip.beat, last)
    return clip.cropped(clip.source_start + model.clock.span(clip.beat, first), right, first).model_copy(update={"loop_beats": 0})


def unroll(model, clip):
    """Turn the repeats of a looped region into regions of their own."""
    length, total = model.clip_beats(clip), model.region_beats(clip)
    single = clip.model_copy(update={"loop_beats": 0})
    if total <= length + EPSILON:
        return [single]
    pieces, start = [], 0.0
    while start < total - shortest(model, clip):
        piece = single.model_copy(update={"beat": clip.beat + start})
        length = model.clip_beats(piece)
        if start + length > total + EPSILON:
            piece = crop(model, piece, piece.beat, clip.beat + total)
        pieces.append(piece)
        start += length
    return pieces


def cut(model, clip, beat):
    """Split a region at a project beat. Returns (left pieces, right pieces) or None."""
    margin = shortest(model, clip) - EPSILON
    if beat > MAX_START_BEAT or not clip.beat + margin <= beat <= clip.beat + model.region_beats(clip) - margin:
        return None
    left, right = [], []
    for piece in unroll(model, clip):
        end = piece.beat + model.clip_beats(piece)
        if end <= beat + margin:
            left.append(piece)
        elif piece.beat >= beat - margin:
            right.append(piece)
        else:
            left.append(crop(model, piece, piece.beat, beat))
            right.append(crop(model, piece, beat, end))
    return (left, right) if left and right else None


def carve(model, clip, first, last):
    """Return (pieces outside, pieces inside) of a beat range."""
    end = clip.beat + model.region_beats(clip)
    if end <= first + EPSILON or clip.beat >= last - EPSILON:
        return [clip], []
    outside, inside = [], [clip]
    if (parts := cut(model, clip, first)) is not None:
        outside, inside = list(parts[0]), list(parts[1])
    kept = []
    for piece in inside:
        if (parts := cut(model, piece, last)) is not None:
            kept += parts[0]
            outside += parts[1]
        elif piece.beat >= last - EPSILON:
            outside.append(piece)
        else:
            kept.append(piece)
    return outside, kept


def isolated(model, track, update, tail):
    """A project that renders one track alone, and the seconds to keep of it.

    Tracks that drive a side chain come along. They can be longer than the track itself, hence the limit.
    """
    own = track.model_copy(update=update, deep=True)
    source = Arrangement(bpm=model.bpm, bpm_ramp=model.bpm_ramp, tempos=model.tempos, tracks=[own])
    if not any(effect.sidechain for effect in own.every_effect):
        return source, MAX_ARRANGEMENT_SECONDS
    limit = source.duration + tail + (2 if track.kind == "instrument" else 0)
    source.tracks += [other.model_copy(deep=True) for other in model.tracks if other is not track]
    return source, min(MAX_ARRANGEMENT_SECONDS, limit)


class RegionEditing:
    """Mixin for ArrangementView."""

    clipboard = ()

    # ------------------------------------------------------------- selection
    def selected_regions(self):
        return [(row, index, self.model.tracks[row].clips[index]) for row, index in sorted(self.selected_clips)]

    def toggle_selection(self, row, index):
        clicked = row, index
        selected = self.selected_clips ^ {clicked}
        self.set_selection(clicked if clicked in selected else min(selected, default=(row, -1)), selected)

    def select_all(self):
        found = {(row, index) for row, track in enumerate(self.model.tracks) for index in range(len(track.clips))}
        if found:
            self.set_selection(min(found), found)

    def select_following(self):
        beat = min((clip.beat for _, _, clip in self.selected_regions()), default=self.timeline.cursor)
        found = {(row, index) for row, track in enumerate(self.model.tracks)
                 for index, clip in enumerate(track.clips) if clip.beat >= beat - EPSILON}
        if found:
            self.set_selection(min(found), found)

    def select_on_track(self):
        row = self.selection[0]
        if self.track() is not None and self.track().clips:
            found = {(row, index) for index in range(len(self.track().clips))}
            self.set_selection(min(found), found)

    def step_region(self, direction):
        """Select the previous or next region on the track."""
        track, (row, index) = self.track(), self.selection
        if track is None or not track.clips:
            return
        order = sorted(range(len(track.clips)), key=lambda item: track.clips[item].beat)
        position = order.index(index) + direction if index in order else 0
        self.select(row, order[max(0, min(len(order) - 1, position))])

    # --------------------------------------------------------------- helpers
    def room_for(self, additions):
        """Check the region limit; `additions` maps rows to the number of extra regions."""
        if any(len(self.model.tracks[row].clips) + count > MAX_CLIPS for row, count in additions.items()):
            self.window.fail(f"A track can hold up to {MAX_CLIPS} regions.")
            return False
        return True

    def replace_regions(self, replacements, chosen=None):
        """Replace regions: {(row, index): [regions]}. The first replacement keeps the place in the list.

        `chosen` picks the replacements that end up selected (all by default).
        """
        additions = Counter()
        for (row, _), pieces in replacements.items():
            additions[row] += len(pieces) - 1
        if not replacements or not self.room_for(additions):
            return False

        def apply():
            picked = []
            for row in {row for row, _ in replacements}:
                clips, result = self.model.tracks[row].clips, []
                extra = []
                for index, clip in enumerate(clips):
                    pieces = replacements.get((row, index))
                    if pieces is None:
                        result.append(clip)
                    elif pieces:
                        result.append(pieces[0])
                        extra += pieces[1:]
                clips[:] = result + extra
                wanted = [id(piece) for key, pieces in replacements.items() if key[0] == row for piece in pieces]
                if chosen is not None:
                    wanted = [id(piece) for piece in chosen]
                picked += [(row, index) for index, clip in enumerate(clips) if id(clip) in wanted]
            self.set_selection(min(picked, default=(self.selection[0], -1)), set(picked))

        self.change(apply)
        return True

    def map_regions(self, change, regions=None):
        """Apply `change(clip)` to each selected region in one undo step."""
        regions = self.selected_regions() if regions is None else regions
        updates = [(row, index, change(clip)) for row, index, clip in regions]
        if any(self.model.tracks[row].clips[index] != clip for row, index, clip in updates):
            def apply():
                for row, index, clip in updates:
                    self.model.tracks[row].clips[index] = clip
            self.change(apply)

    # ----------------------------------------------------------------- split
    def split_regions(self, beat, regions):
        """Split regions at a beat, selecting both halves."""
        replacements = {}
        for row, index, clip in regions:
            if (parts := cut(self.model, clip, beat)) is not None:
                replacements[row, index] = [*parts[0], *parts[1]]
        return self.replace_regions(replacements) if replacements else False

    def split_at_cursor(self):
        regions = self.selected_regions()
        if not regions and self.track() is not None:
            row = self.selection[0]
            regions = [(row, index, clip) for index, clip in enumerate(self.track().clips)]
        self.split_regions(self.playhead_beat(), regions)

    def replace_with_slices(self, row, index, pieces, first_slice):
        clips = self.model.tracks[row].clips
        if not self.room_for({row: len(pieces) - 1}):
            return

        def replace():
            clips[index:index + 1] = pieces
            self.select(row, index + first_slice)

        self.change(replace)

    def convert_loops(self):
        self.replace_regions({(row, index): unroll(self.model, clip)
                              for row, index, clip in self.selected_regions() if clip.loop_beats})

    # ------------------------------------------------------------------ join
    def join_regions(self):
        """Join the selected regions of each track. Neighbouring parts of one recording simply grow together."""
        by_row = {}
        for row, index, clip in self.selected_regions():
            by_row.setdefault(row, []).append((index, clip))
        for row, regions in by_row.items():
            if len(regions) < 2:
                continue
            regions.sort(key=lambda item: item[1].beat)
            clips = [clip for _, clip in regions]
            joined = self.joined_midi(clips) if clips[0].is_midi else self.joined_source(clips)
            if joined is None:
                self.bounce_regions(row, [index for index, _ in regions], clips[0].name, in_place=True)
                return
            replacements = {(row, index): [] for index, _ in regions}
            replacements[row, regions[0][0]] = [joined]
            self.replace_regions(replacements)

    def joined_midi(self, clips):
        start = clips[0].beat
        end = max(clip.beat + self.model.region_beats(clip) for clip in clips)
        notes = []
        changes = {name: [] for name in CONTROLS}
        for clip in clips:
            for piece in unroll(self.model, clip):
                for name, pairs in changes.items():
                    pairs += [(piece.beat - start + beat, value) for beat, value in piece.played_controls(name)]
                for note_start, length, pitch, velocity in piece.played_notes():
                    notes.append({"pitch": pitch, "start": piece.beat - start + note_start, "length": length,
                                  "velocity": velocity})
        return MidiClip(name=clips[0].name, beat=start, beats=end - start, color=clips[0].color,
                        notes=notes[:MAX_NOTES], **{name: control_points(pairs) for name, pairs in changes.items()})

    def joined_source(self, clips):
        model, first = self.model, clips[0]
        for left, right in zip(clips, clips[1:]):
            gap = model.clock.span(left.beat, right.beat) - left.length
            same = (left.source_key == right.source_key and left.effects == right.effects and left.flex_pitch == right.flex_pitch and not left.loop_beats
                    and (left.gain_db, left.transpose, left.mute) == (right.gain_db, right.transpose, right.mute))
            if not same or right.loop_beats or abs(gap) > 1e-4 or abs(right.source_start - left.end) > 1e-4:
                return None
        last = clips[-1]
        return first.model_copy(update={
            "source_end": last.end, "fade_out": last.fade_out, "fade_out_end": last.fade_out_end,
            "fade_out_curve": last.fade_out_curve, "loop": None})

    def bounce_regions(self, row, indices, name, in_place=False):
        """Render regions to a new audio file. In place replaces them, otherwise a new track receives the result."""
        track = self.model.tracks[row]
        chosen = [track.clips[index] for index in indices]
        if not chosen:
            return
        if not in_place and not self.track_room():
            return
        # Side chains and automation curves need every region at its own position, so nothing is moved to the start then.
        keyed = not in_place and any(effect.sidechain or effect.parameter_automation for effect in track.every_effect)
        first = min(clip.beat for clip in chosen)
        start = 0 if keyed or self.model.tempos else first
        shifted = [clip.model_copy(update={"beat": clip.beat - start, "mute": False}) for clip in chosen]
        update = {"clips": shifted, "volume": [], "pan_points": [], "sends": {}, "group": None, "reverb_send": 0,
                  "gain_db": 0, "pan": 0, "mute": False, "solo": False}
        if in_place:
            update["effects"] = []
            update["plugins"] = []
        samples = self.window.workstation.samples
        settings = ExportSettings(bit_depth=32, tail_seconds=0 if in_place else 1 if track.every_effect or track.plugins else 0)
        source, seconds = isolated(self.model, track, update, settings.tail_seconds)

        def render():
            data = render_arrangement(source, samples, settings, 0)[:round(seconds * settings.sample_rate)]
            sample_id = samples.import_bytes(wav_bytes(data, settings), name, arrangement=True)
            clip, peaks = self.load_clip(sample_id, name, start)
            return clip.cropped(source.clock.span(start, first), clip.duration, first), peaks

        def finished(result):
            clip, peaks = result
            self.timeline.peaks[clip.source_key] = peaks
            if in_place and track.kind == "audio":
                replacements = {(row, index): [] for index in indices}
                replacements[row, indices[0]] = [clip]
                self.replace_regions(replacements)
                return

            def apply():
                for index in indices:
                    clips = self.model.tracks[row].clips
                    clips[index] = clips[index].model_copy(update={"mute": True})
                self.model.tracks.insert(row + 1, AudioTrack(name=f"{name} bounced"[:100], clips=[clip]))
                self.select(row + 1, 0)

            self.change(apply)

        self.window.start("Bouncing regions…", render, finished)

    def bounce_in_place(self):
        rows = {row for row, _ in self.selected_clips}
        if len(rows) == 1:
            row = rows.pop()
            indices = [index for _, index in sorted(self.selected_clips)]
            self.bounce_regions(row, indices, self.model.tracks[row].clips[indices[0]].name)

    # ------------------------------------------------------------- clipboard
    def copy_clips(self):
        if self.timeline.marquee is not None:
            first, last, top, bottom = self.timeline.marquee
            parts = [(row, piece) for row in range(top, bottom + 1) for clip in self.model.tracks[row].clips
                     for piece in carve(self.model, clip, first, last)[1]]
        else:
            parts = [(row, clip) for row, _, clip in self.selected_regions()]
        if parts:
            top, start = min(row for row, _ in parts), min(clip.beat for _, clip in parts)
            self.clipboard = [(row - top, clip.beat - start, clip.model_copy(deep=True)) for row, clip in parts]

    def cut_clips(self):
        self.copy_clips()
        self.remove_clip()

    def paste_clips(self):
        if self.track() is None or not self.clipboard:
            return
        start_row, start_beat = self.selection[0], self.playhead_beat()
        self.insert_regions([(start_row + row, clip.model_copy(update={"beat": start_beat + beat}, deep=True))
                             for row, beat, clip in self.clipboard])

    def insert_regions(self, copies):
        """Add (row, region) pairs and select them."""
        tracks = self.model.tracks
        if any(row >= len(tracks) for row, _ in copies):
            self.window.fail("Select a track with enough tracks below it for the copied regions.")
        elif any(clip.is_midi != (tracks[row].kind == "instrument") for row, clip in copies):
            self.window.fail("MIDI regions belong on instrument tracks and audio regions on audio tracks.")
        elif any(clip.beat > MAX_START_BEAT for _, clip in copies):
            self.window.fail("The pasted regions exceed the arrangement's start range.")
        elif self.room_for(Counter(row for row, _ in copies)):
            def paste():
                selected = set()
                for row, clip in copies:
                    selected.add((row, len(tracks[row].clips)))
                    tracks[row].clips.append(clip)
                self.set_selection(min(selected), selected)
            self.change(paste)
            return True
        return False

    def duplicate_clip(self):
        """Repeat the selection once, directly after its end."""
        regions = self.selected_regions()
        if not regions:
            return
        start = min(clip.beat for _, _, clip in regions)
        end = max(self.model.beat_after(clip) for _, _, clip in regions)
        self.insert_regions([(row, clip.model_copy(update={"beat": clip.beat + end - start}, deep=True))
                             for row, _, clip in regions])

    def remove_clip(self):
        if self.timeline.marquee is not None:
            self.replace_marquee(keep_inside=False)
            return
        if not self.selected_clips:
            return

        def remove():
            for row, index in sorted(self.selected_clips, reverse=True):
                self.model.tracks[row].clips.pop(index)
            self.select(self.selection[0], -1)

        self.change(remove)

    # --------------------------------------------------------------- marquee
    def replace_marquee(self, keep_inside):
        first, last, top, bottom = self.timeline.marquee
        replacements, inside = {}, []
        for row in range(top, bottom + 1):
            for index, clip in enumerate(self.model.tracks[row].clips):
                outer, inner = carve(self.model, clip, first, last)
                if inner:
                    replacements[row, index] = [*outer, *inner] if keep_inside else outer
                    inside += inner
        self.timeline.marquee = None
        if replacements:
            self.replace_regions(replacements, chosen=inside)
        self.timeline.redraw()

    def cut_marquee(self):
        """Clicking inside a marquee selection splits the regions at its borders."""
        self.replace_marquee(keep_inside=True)

    def marquee_selected(self):
        first, last, *_ = self.timeline.marquee
        self.seek(first)
        self.window.statusBar().showMessage(
            f"Marquee {self.beat_text(first)} – {self.beat_text(last)}  ·  Delete removes the range, a click splits it")

    # ------------------------------------------------------------------ move
    def move_clip(self, row, index, target, beat):
        anchor = self.model.tracks[row].clips[index]
        row_delta, beat_delta = target - row, beat - anchor.beat
        if not row_delta and not beat_delta:
            return
        selected = self.selected_regions()
        if not selected or (row, index) not in self.selected_clips:
            selected = [(row, index, anchor)]
        tracks = self.model.tracks
        counts = Counter(r for r, _, _ in selected)
        if any(not 0 <= r + row_delta < len(tracks) for r in counts):
            return
        if any(tracks[r].kind != tracks[r + row_delta].kind for r in counts):
            self.window.statusBar().showMessage("MIDI regions stay on instrument tracks, audio regions on audio tracks.")
            return
        if row_delta and not self.room_for({r + row_delta: count - counts[r + row_delta]
                                            for r, count in counts.items()}):
            return

        def move():
            if row_delta:
                for old_row, old_index, _ in reversed(selected):
                    tracks[old_row].clips.pop(old_index)
            positions, active = set(), (row, index)
            for old_row, old_index, clip in selected:
                clip = clip.model_copy(update={"beat": max(0, min(MAX_START_BEAT, clip.beat + beat_delta))})
                clips = tracks[old_row + row_delta].clips
                new_index = len(clips) if row_delta else old_index
                if row_delta:
                    clips.append(clip)
                else:
                    clips[old_index] = clip
                positions.add((old_row + row_delta, new_index))
                if (old_row, old_index) == (row, index):
                    active = old_row + row_delta, new_index
            self.set_selection(active, positions)

        self.change(move)

    def copy_region_to(self, row, index, target, beat):
        anchor = self.model.tracks[row].clips[index]
        self.insert_regions([(r + target - row, clip.model_copy(update={"beat": max(0, clip.beat + beat - anchor.beat)},
                                                                deep=True))
                             for r, _, clip in self.selected_regions()])

    def nudge(self, direction):
        step = direction * (self.model.snap_step or 1 / 16)
        self.map_regions(lambda clip: clip.model_copy(update={"beat": max(0, min(MAX_START_BEAT, clip.beat + step))}))

    def move_to_playhead(self):
        if regions := self.selected_regions():
            shift = min(MAX_START_BEAT, self.playhead_beat()) - min(clip.beat for _, _, clip in regions)
            self.map_regions(lambda clip: clip.model_copy(update={"beat": min(MAX_START_BEAT, clip.beat + shift)}))

    # ----------------------------------------------------------- region edit
    def edit_clip(self, row, index, clip, peaks=None, processed=None, rerender=False):
        regions = self.model.tracks[row].clips
        if regions[index] == clip:
            self.refresh()
            return
        previous = regions[index]

        def update():
            regions[index] = clip
            if processed is not None and self.waveform_is_open():
                self.waveform_editor.refresh_audio(clip, processed)
            if peaks is not None:
                self.timeline.peaks[clip.source_key] = peaks

        # Only the played content needs a new mix; name and colour do not.
        silent = {"name", "color"}
        live = previous.model_dump(exclude=silent) == clip.model_dump(exclude=silent) and not rerender
        self.change(update, live=live)

    def set_region_values(self, update):
        """Set fields of every selected region that has them."""
        def change(clip):
            fields = {key: value for key, value in update.items() if key in type(clip).model_fields}
            if not clip.is_midi:
                for key, anchor in (("fade_in", "fade_in_start"), ("fade_out", "fade_out_end")):
                    if key in fields:
                        fields |= {key: min(clip.length, fields[key]), anchor: None}
            return clip.model_copy(update=fields)
        self.map_regions(change)

    def mute_regions(self):
        regions = self.selected_regions()
        if regions:
            muted = not all(clip.mute for _, _, clip in regions)
            self.map_regions(lambda clip: clip.model_copy(update={"mute": muted}))

    def loop_regions(self):
        """Loop up to the next region or the project end; press again to turn the loop off."""
        regions = self.selected_regions()
        if not regions:
            return
        model, updates = self.model, {}
        looped = all(clip.loop_beats for _, _, clip in regions)
        for row, index, clip in regions:
            length = 0.0
            if not looped:
                following = [other.beat for other in model.tracks[row].clips if other.beat > clip.beat + EPSILON]
                single = model.clip_beats(clip)
                length = (min(following) - clip.beat if following
                          else max(4 * single, model.clock.beat(model.duration) - clip.beat))
                if length <= single + EPSILON:
                    continue
            updates[id(clip)] = length
        self.map_regions(lambda clip: clip.model_copy(update={"loop_beats": updates.get(id(clip), clip.loop_beats)}))

    def trim_to_cursor(self, side):
        """Set the region start or end to the playhead."""
        beat, replacements = self.playhead_beat(), {}
        for row, index, clip in self.selected_regions():
            if (parts := cut(self.model, clip, beat)) is not None:
                replacements[row, index] = parts[1 if side == "start" else 0]
        if replacements:
            self.replace_regions(replacements)

    def color_regions(self, color):
        self.map_regions(lambda clip: clip.model_copy(update={"color": color}))

    def rename_region(self, name):
        if name.strip():
            self.map_regions(lambda clip: clip.model_copy(update={"name": name.strip()[:100]}))

    def crossfade_pair(self):
        if len(self.selected_clips) != 2:
            return None
        first, second = sorted(self.selected_regions(), key=lambda item: item[2].beat)
        if first[0] != second[0] or first[2].is_midi:
            return None
        left, right = first[2], second[2]
        offset = self.model.clock.span(left.beat, right.beat)
        overlap = left.length - offset
        return (first, second, overlap) if offset > 0 and 0 < overlap <= right.length else None

    def crossfade(self):
        pair = self.crossfade_pair()
        if pair is None:
            self.window.statusBar().showMessage("Select two overlapping audio regions on one track to crossfade them.")
            return
        (row, left_index, left), (_, right_index, right), overlap = pair

        def apply():
            clips = self.model.tracks[row].clips
            clips[left_index] = left.model_copy(update={"fade_out": overlap, "fade_out_end": None})
            clips[right_index] = right.model_copy(update={"fade_in": overlap, "fade_in_start": None})

        self.change(apply)

    def apply_fade_tool(self, row, first, last):
        """Fade every region edge inside the dragged range."""
        model, regions = self.model, []
        for index, clip in enumerate(model.tracks[row].clips):
            if not clip.is_midi:
                regions.append((row, index, clip))

        def change(clip):
            start, end = clip.beat, clip.beat + model.clip_beats(clip)
            update = {}
            if first <= start < last < end:
                update |= {"fade_in": model.clock.span(start, last), "fade_in_start": None}
            if start < first < end <= last:
                update |= {"fade_out": model.clock.span(first, end), "fade_out_end": None}
            return clip.model_copy(update=update)

        self.map_regions(change, regions)

    def normalize_gain(self):
        """Raise the region gain so that the loudest peak reaches 0 dBFS."""
        def change(clip):
            peaks = None if clip.is_midi else self.timeline.peaks.get(clip.source_key)
            level = 0 if peaks is None else float(np.abs(peaks).max())
            return clip if level < 1e-4 else clip.model_copy(
                update={"gain_db": round(max(-30, min(30, -20 * np.log10(level))), 1)})
        self.map_regions(change)

    def stretch_region(self, row, index, beats):
        """Change the length of a region: MIDI notes are scaled, audio is time-stretched without pitch change."""
        clip = self.model.tracks[row].clips[index]
        factor = beats / self.model.clip_beats(clip)
        if clip.is_midi:
            notes = [note.model_copy(update={"start": note.start * factor, "length": note.length * factor})
                     for note in clip.notes]
            curves = {name: control_points([(point.beat * factor, point.value) for point in getattr(clip, name)])
                      for name in CONTROLS}
            self.edit_clip(row, index, clip.model_copy(update={**curves, "notes": notes, "beats": beats, "loop_beats": 0,
                                                               "offset": clip.offset * factor}))
            return
        factor = self.model.clock.span(clip.beat, clip.beat + beats) / clip.length
        if not 0.25 <= factor <= 4:
            self.window.fail("Audio can be stretched to between a quarter and four times its length.")
            return
        samples = self.window.workstation.samples
        settings = ExportSettings(bit_depth=32)

        def render():
            source = Arrangement(bpm=self.model.bpm, tracks=[AudioTrack(name="Stretch", clips=[clip.model_copy(update={
                "beat": 0, "fade_in": 0, "fade_out": 0, "loop_beats": 0, "gain_db": 0, "mute": False, "effects": [],
                "transpose": 0, "delay_ms": 0})])])
            data = render_arrangement(source, samples, settings, 0)
            data = stretch(data, factor, settings.sample_rate, limit=round(len(data) * factor))
            sample_id = samples.import_bytes(wav_bytes(data, settings), clip.name, arrangement=True)
            duration, peaks = samples.arrangement_overview(sample_id)
            return clip.model_copy(update={
                "sample_id": sample_id, "duration": duration, "source_start": 0, "source_end": None, "sample_edits": [],
                "flex_pitch": [], "flex_time": [],
                "fade_in": clip.visible_fade("fade_in") * factor, "fade_in_start": None, "loop": None,
                "fade_out": clip.visible_fade("fade_out") * factor, "fade_out_end": None, "loop_beats": 0,
                "generator": None, "sampler_kit": None, "frozen": False}), peaks

        self.window.start("Stretching region…", render, lambda result: self.edit_clip(row, index, *result))

    def region_tempo(self, use):
        """Detect the tempo of the selected audio region in the background and call `use(row, index, bpm, first beat)`."""
        clip, (row, index) = self.clip(), self.selection
        if clip is None or clip.is_midi:
            self.window.fail("Select an audio region first.")
            return

        def analyse():
            data, rate = source_audio(self.window.workstation.samples, clip)
            return estimate_tempo(data[round(clip.source_start * rate):round(clip.end * rate)], rate)

        def show(result):
            if result is None:
                self.window.fail("No steady beat found in this region.")
            else:
                use(row, index, *result)

        self.window.start("Detecting tempo…", analyse, show)

    def tempo_from_region(self):
        """Set the project tempo to that of the region and put its first beat on the grid."""
        def use(row, index, bpm, first):
            def apply():
                clip = self.model.tracks[row].clips[index]
                if self.model.tempos:
                    self.model.tempos, self.model.bpm_ramp = [], False
                self.model.bpm = bpm
                lead = first * bpm / 60
                beat = round(clip.beat + lead) - lead
                self.model.tracks[row].clips[index] = clip.model_copy(
                    update={"beat": round(beat if beat >= 0 else beat + 1, 6)})

            self.change(apply)
            self.window.statusBar().showMessage(f"Project tempo {bpm:g} BPM")

        self.region_tempo(use)

    def region_to_tempo(self):
        """Stretch the region from its own tempo to the project tempo at its position."""
        def use(row, index, bpm, _):
            clip = self.model.tracks[row].clips[index]
            self.stretch_region(row, index, clip.length * bpm / 60)

        self.region_tempo(use)

    def strip_silence(self, threshold_db=-45.0, gap=0.2):
        """Remove silent passages from the selected audio regions."""
        model, replacements = self.model, {}
        for row, index, clip in self.selected_regions():
            peaks = None if clip.is_midi else self.timeline.peaks.get(clip.source_key)
            if peaks is None or clip.loop_beats:
                continue
            seconds = clip.duration / len(peaks)
            loud = np.flatnonzero(np.abs(peaks).max(axis=1) * 10 ** (clip.gain_db / 20) > 10 ** (threshold_db / 20))
            loud = loud[(loud * seconds >= clip.source_start) & (loud * seconds < clip.end)]
            if not len(loud):
                continue
            groups = np.split(loud, np.flatnonzero(np.diff(loud) * seconds > gap) + 1)
            pieces = []
            for group in groups:
                start = max(clip.source_start, group[0] * seconds - 0.01)
                end = min(clip.end, (group[-1] + 1) * seconds + 0.05)
                pieces.append(clip.cropped(start, end, model.clock.advance(clip.beat, start - clip.source_start)))
            if len(pieces) > 1 or pieces[0].length < clip.length - 0.02:
                replacements[row, index] = pieces
        if replacements:
            self.replace_regions(replacements)
        else:
            self.window.statusBar().showMessage("No silence found in the selected audio regions.")

    # ----------------------------------------------------------------- tools
    def apply_tool(self, tool, row, index, beat):
        clip = self.model.tracks[row].clips[index]
        chosen = self.selected_regions() if (row, index) in self.selected_clips else [(row, index, clip)]
        if tool == "scissors":
            self.split_regions(beat, chosen)
        elif tool == "mute":
            self.map_regions(lambda item: item.model_copy(update={"mute": not clip.mute}), chosen)
        elif tool == "eraser":
            self.set_selection((row, index), {(r, i) for r, i, _ in chosen})
            self.remove_clip()
        elif tool == "glue":
            if len(chosen) < 2:
                clips = self.model.tracks[row].clips
                following = [(other.beat, number) for number, other in enumerate(clips) if other.beat > clip.beat]
                if not following:
                    return
                self.set_selection((row, index), {(row, index), (row, min(following)[1])})
            self.join_regions()

    def draw_region(self, row, beat, target):
        """Create an empty MIDI region, or ask for a file on audio tracks."""
        track = self.model.tracks[row]
        if track.kind != "instrument":
            self.select(row, -1)
            self.choose_files(self.model.aligned_beat(beat))
            return
        clock = self.model.clock
        first, last = target or (clock.downbeat(clock.bar(beat)), clock.downbeat(clock.bar(beat) + 1))
        clip = MidiClip(name=track.name, beat=min(MAX_START_BEAT, first), beats=max(1 / 16, last - first))
        if self.insert_regions([(row, clip)]) and target is None:
            self.open_editor()

    def fit_to_bars(self):
        """Extend MIDI regions to whole bars."""
        clock = self.model.clock
        self.map_regions(lambda clip: clip.model_copy(update={"beats": clock.ceil_bar(clip.beat + clip.beats) - clip.beat})
                         if clip.is_midi else clip)
