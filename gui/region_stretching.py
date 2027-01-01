"""Length, tempo and method of audio regions. The work happens in the background, always from the first recording."""

from math import ceil

import numpy as np
from PySide6.QtCore import QTimer

from audio.flex_time import source_audio
from audio.region_stretch import restretched, tempo_factor
from audio.renderer import wav_bytes
from audio.tempo import estimate_tempo, is_steady, tempo_map, track_beats
from gui.stem_dialog import StemDialog
from models.arrangement import CONTROLS, NEUTRAL, FlexMarker, control_points
from models.musical_time import MAX_EVENTS, TempoChange
from models.preset import ExportSettings

ALGORITHMS = {"auto": "Automatic", "polyphonic": "Polyphonic", "rhythmic": "Rhythmic", "monophonic": "Monophonic",
              "tape": "Tape (Pitch Follows)", "classic": "Classic"}

MAX_SEPARATED = 600  # seconds


class StretchController:
    """Controller for ArrangementView region stretching, stem separation and tempo fitting."""

    def __init__(self, view):
        self.view = view
        self.tempo_rest = None

    def stretch_region(self, row, index, beats):
        """Change the length of a region: MIDI notes are scaled, audio is time-stretched without pitch change."""
        view = self.view
        clip = view.model.tracks[row].clips[index]
        if clip.is_midi:
            factor = beats / view.model.clip_beats(clip)
            notes = [note.model_copy(update={"start": note.start * factor, "length": note.length * factor,
                                             **note.stretched(factor)})
                     for note in clip.notes]
            curves = {name: control_points([(point.beat * factor, point.value) for point in getattr(clip, name)],
                                           NEUTRAL.get(name, 0.0))
                      for name in CONTROLS}
            view.edit_clip(row, index, clip.model_copy(update={**curves, "notes": notes, "beats": beats, "loop_beats": 0,
                                                               "offset": clip.offset * factor}))
            return
        factor = view.model.clock.span(clip.beat, clip.beat + beats) / clip.length
        self.restretch({(row, index): factor}, lambda clip: clip.model_copy(update={"loop_beats": 0}))

    def place_of(self, clip, row, index):
        """Where a region is after work in the background, or None when it was changed or removed meanwhile."""
        tracks = self.view.model.tracks
        if row < len(tracks) and index < len(tracks[row].clips) and tracks[row].clips[index] == clip:
            return row, index
        return next(((r, i) for r, track in enumerate(tracks) for i, other in enumerate(track.clips) if other == clip), None)

    def restretch(self, factors, finish=lambda clip: clip, message="Stretching region…", update=None, joined=False):
        """Stretch the regions {(row, index): factor} and lay the results of `finish` in their places.

        `update` holds fields that change before. `joined` makes one undo step of this and the change before.
        """
        view = self.view
        samples, tracks = view.window.workstation.samples, view.model.tracks
        before = {(row, index): tracks[row].clips[index] for row, index in factors}
        clips = {place: clip.model_copy(update=update or {}) for place, clip in before.items()}

        def work():
            return {place: restretched(clip, factors[place], samples) for place, clip in clips.items()}

        def finished(results):
            found = {place: self.place_of(clip, *place) for place, clip in before.items()}
            if not any(found.values()):
                self.check_tempo()
                return

            def apply():
                for place, (clip, peaks) in results.items():
                    if found[place] is None:
                        continue
                    (row, index), clip = found[place], finish(clip)
                    view.timeline.peaks[clip.source_key] = peaks
                    view.model.tracks[row].clips[index] = clip
            steps = len(view.window.history)
            view.change(apply)
            if joined and len(view.window.history) > max(steps, 2):
                del view.window.history[-2]

        view.window.start(message, work, finished)

    def set_algorithm(self, name):
        """Choose how the selected audio regions change length and pitch."""
        view = self.view
        chosen = [(row, index, clip) for row, index, clip in view.selected_regions() if not clip.is_midi and clip.algorithm != name]
        stretched = {(row, index): 1.0 for row, index, clip in chosen if clip.origin is not None and clip.origin.factor != 1}

        def change(clip):
            return clip if clip.is_midi else clip.model_copy(update={"algorithm": name})

        if stretched:
            self.restretch(stretched, update={"algorithm": name})
        elif chosen:
            view.map_regions(change)

    def separate_stems(self):
        """Lay the instruments of the selected region on tracks of their own and mute the region."""
        view = self.view
        clip, (row, index) = view.clip(), view.selection
        if clip is None or clip.is_midi:
            view.window.fail("Select an audio region first.")
            return
        if clip.length > MAX_SEPARATED:
            view.window.fail(f"Separate regions of up to {MAX_SEPARATED // 60} minutes.")
            return
        samples = view.window.workstation.samples
        data, rate = source_audio(samples, clip)
        data = data[round(clip.source_start * rate):round(clip.end * rate)]
        loudest = np.abs(data).max()

        def tracks_of(stems):
            tracks = []
            for name, stem in stems:
                if np.abs(stem).max() < 0.004 * loudest:
                    continue
                title = f"{clip.name} · {name}"[:100]
                sample_id = samples.import_bytes(wav_bytes(stem.astype(np.float32), ExportSettings(bit_depth=32, sample_rate=rate)),
                                                 title, arrangement=True)
                region, peaks = view.load_clip(sample_id, title, clip.beat)
                tracks.append((name, region.model_copy(update={
                    "beat": clip.beat, "delay_ms": clip.delay_ms, "gain_db": clip.gain_db, "transpose": clip.transpose, "effects": clip.effects,
                    "fade_in": clip.visible_fade("fade_in"), "fade_out": clip.visible_fade("fade_out"), "loop_beats": clip.loop_beats}), peaks))
            return tracks

        dialog = StemDialog(view.window, data, rate, tracks_of)
        if dialog.exec() == StemDialog.DialogCode.Accepted:
            self.lay_stems(clip, row, index, dialog.result_tracks)

    def lay_stems(self, clip, row, index, tracks):
        view = self.view
        if (place := self.place_of(clip, row, index)) is None or not tracks or not view.track_room(len(tracks)):
            return

        def apply():
            row, index = place
            source = view.model.tracks[row]
            source.clips[index] = clip.model_copy(update={"mute": True})
            for number, (name, region, peaks) in enumerate(tracks, 1):
                view.timeline.peaks[region.source_key] = peaks
                view.model.tracks.insert(row + number, source.model_copy(deep=True, update={
                    "uid": "", "name": name, "clips": [region], "cells": {}, "alternatives": [], "alternative": 0, "color": None}))
            view.select(row + 1, 0)
        view.change(apply)

    # ----------------------------------------------------------- the project tempo
    def follow_tempo(self, on=None):
        """Let the selected audio regions keep their length in beats when the project tempo changes."""
        view = self.view
        regions = [(row, index, clip) for row, index, clip in view.selected_regions() if not clip.is_midi]
        if not regions:
            view.window.fail("Select an audio region first.")
            return
        if on is None:
            on = not all(clip.follow_bpm for _, _, clip in regions)
        model = view.model
        view.map_regions(lambda clip: clip if clip.is_midi else clip.model_copy(update={
            "follow_bpm": 60 * model.clip_beats(clip) / clip.length if on else 0}))
        view.window.statusBar().showMessage("The region follows the project tempo." if on else "The region keeps its own tempo.")

    def check_tempo(self):
        """Called after every change: stretch what follows the tempo, once it has come to rest."""
        view = self.view
        if any(not clip.is_midi and tempo_factor(clip, view.model.clock) != 1 for track in view.model.tracks for clip in track.clips):
            if self.tempo_rest is None:
                self.tempo_rest = QTimer(view, singleShot=True, interval=350)
                self.tempo_rest.timeout.connect(self.fit_followers)
            self.tempo_rest.start()

    def fit_followers(self):
        view = self.view
        if view.window.worker is not None or view.recording:
            self.tempo_rest.start()
            return
        clock = view.model.clock
        factors = {(row, index): factor for row, track in enumerate(view.model.tracks) for index, clip in enumerate(track.clips)
                   if not clip.is_midi and (factor := tempo_factor(clip, clock)) != 1}
        if factors:
            self.restretch(factors, message="Fitting regions to the tempo…", joined=True)

    def region_beats_of(self, use):
        """Find the beats of the selected audio region in the background and call `use(row, index, tempo, beats)`.

        An even pulse gives its tempo and the first beat, a drifting one the seconds of all beats.
        """
        view = self.view
        clip, (row, index) = view.clip(), view.selection
        if clip is None or clip.is_midi:
            view.window.fail("Select an audio region first.")
            return

        def analyse():
            data, rate = source_audio(view.window.workstation.samples, clip)
            data = data[round(clip.source_start * rate):round(clip.end * rate)]
            even, beats = estimate_tempo(data, rate), track_beats(data, rate)
            if beats is not None and (even is None or not is_steady(beats)):
                return 60 * (len(beats) - 1) / (beats[-1] - beats[0]), beats
            return None if even is None else (even[0], [even[1]])

        def show(result):
            if result is None:
                view.window.fail("No beat found in this region.")
            elif (place := self.place_of(clip, row, index)) is not None:
                use(*place, *result)

        view.window.start("Detecting tempo…", analyse, show)

    def tempo_from_region(self):
        """Set the project tempo to that of the region and put its beats on the grid."""
        view = self.view

        def use(row, index, bpm, beats):
            changes = tempo_map(beats, max(4, 4 * ceil(len(beats) / 4 / (MAX_EVENTS - 1)))) if len(beats) > 1 else [(0, bpm)]

            def apply():
                clip = view.model.tracks[row].clips[index]
                first = changes[0][1]
                lead = beats[0] * first / 60
                beat = round(clip.beat + lead) - lead
                beat = beat if beat >= 0 else beat + 1
                start = round(beat + lead)
                view.model.tempos, view.model.bpm_ramp = [], False
                view.model.bpm = round(first, 3)
                view.model.tempos = [TempoChange(beat=start + number, bpm=round(tempo, 3)) for number, tempo in changes[1:]]
                view.model.tracks[row].clips[index] = clip.model_copy(update={"beat": round(beat, 6)})

            view.change(apply)
            tempi = [tempo for _, tempo in changes]
            view.window.statusBar().showMessage(
                f"Project tempo {bpm:g} BPM" if len(changes) == 1 else
                f"Project tempo follows the region: {min(tempi):.1f} to {max(tempi):.1f} BPM")

        self.region_beats_of(use)

    def region_to_tempo(self):
        """Stretch the region from its own tempo to the project tempo. Beats that drift are moved to the grid."""
        view = self.view

        def use(row, index, bpm, beats):
            clip, clock = view.model.tracks[row].clips[index], view.model.clock
            factor = clock.span(clip.beat, clip.beat + clip.length * bpm / 60) / clip.length

            def finish(done):
                done = done.model_copy(update={"loop_beats": 0})
                if len(beats) < 2:
                    return done
                first = clip.beat + clock.advance(clip.beat, beats[0] * factor) - clip.beat
                markers, last = [], 0.0
                for number, second in enumerate(beats):
                    source = done.source_start + second * factor
                    target = done.source_start + clock.span(clip.beat, first + number)
                    if source - last > 0.03 and target > (markers[-1].target if markers else 0) and max(source, target) < done.duration - 0.03:
                        markers.append(FlexMarker(source=source, target=target))
                        last = source
                return done.model_copy(update={"flex_time": markers})

            self.restretch({(row, index): factor}, finish)

        self.region_beats_of(use)


RegionStretching = StretchController
