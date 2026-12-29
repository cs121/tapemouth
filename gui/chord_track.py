"""Editing of the chord track."""

from PySide6.QtWidgets import QInputDialog

from models.chords import detect_chord, parse_chord
from models.musical_time import MAX_EVENTS


class ChordEditing:
    def fill_chords(self, menu, beat):
        clip = self.clip()
        menu.addAction("Create Chord…", lambda: self.edit_chord(None, beat))
        menu.addAction("Analyze Selected MIDI Region", self.analyze_chords).setEnabled(clip is not None and clip.is_midi)
        menu.addAction("Delete All Chords", lambda: self.store_chords([])).setEnabled(bool(self.model.chords))

    def store_chords(self, chords):
        """Keep one chord per position, in order. The later entry wins."""
        chords = sorted({round(chord.beat, 4): chord for chord in chords}.values(), key=lambda chord: chord.beat)
        if len(chords) > MAX_EVENTS:
            self.window.fail(f"The chord track holds up to {MAX_EVENTS} chords.")
            return
        self.timeline.global_tracks = True
        self.change(lambda: setattr(self.model, "chords", chords), live=True)

    def edit_chord(self, chord, beat):
        """Double-click in the chord lane: create, change, or delete with an empty name."""
        text, ok = QInputDialog.getText(self, "Chord", "Chord, for example Dm7 (empty deletes it)",
                                        text=chord.name if chord is not None else "")
        if not ok or (chord is None and not text.strip()):
            return
        others = [other for other in self.model.chords if other is not chord]
        try:
            new = [parse_chord(text, chord.beat if chord is not None else beat)] if text.strip() else []
        except ValueError as exc:
            self.window.fail(str(exc))
            return
        self.store_chords(others + new)

    def move_chord(self, chord, beat):
        self.store_chords([*(other for other in self.model.chords if other is not chord),
                           chord.model_copy(update={"beat": beat})])

    def analyze_chords(self):
        """Write the chords of the selected MIDI region, one per bar or per half bar where they differ."""
        clip, model = self.clip(), self.model
        if clip is None or not clip.is_midi:
            return
        clock, end = model.clock, clip.beat + clip.beats
        notes = [(clip.beat + start, clip.beat + start + length, pitch, velocity)
                 for start, length, pitch, velocity in clip.played_notes()]
        found = []
        for _, left, right, unit in clock.bars(clip.beat, end):
            pulses = round((right - left) / unit)
            parts = 2 if pulses >= 4 and not pulses % 2 else 1
            for part in range(parts):
                first = max(clip.beat, left + part * (right - left) / parts)
                last = min(end, left + (part + 1) * (right - left) / parts)
                if last - first < 1e-6:
                    continue
                sounding = [((min(stop, last) - max(start, first)) * velocity, pitch)
                            for start, stop, pitch, velocity in notes if start < last - 0.05 and stop > first + 0.05]
                chord = detect_chord(sounding, round(first, 4))
                if chord is not None and (not found or (found[-1].root, found[-1].quality) != (chord.root, chord.quality)):
                    found.append(chord)
        if not found:
            self.window.fail("No chords found. Select a MIDI region with chords.")
            return
        self.store_chords([*(chord for chord in model.chords if not clip.beat <= chord.beat < end), *found])
        self.window.statusBar().showMessage(f"{len(found)} chords written to the chord track")
