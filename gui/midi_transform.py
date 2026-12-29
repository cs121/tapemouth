"""MIDI Transform window for the region in the Piano Roll."""

from PySide6.QtWidgets import QGridLayout, QLabel

from audio.midi_transform import OPERATIONS, PLACES, PRESETS, TICKS, Transform, matching, transformed
from gui.studio_dialogs import StudioDialog, choice, row, spin

UNITS = {"position": f"ticks ({TICKS} per quarter note)", "pitch": "semitones or note number", "velocity": "1 to 127",
         "length": f"ticks ({TICKS} per quarter note)"}


class TransformDialog(StudioDialog):
    def __init__(self, view):
        self.roll = view.piano
        self.chosen = set(self.roll.canvas.selected)
        super().__init__(view, "MIDI Transform", "", 640)
        self.preset = choice(["Custom", *PRESETS])
        self.preset.currentTextChanged.connect(self.load)
        self.body.addLayout(row("Preset", self.preset, None))
        self.low, self.high, self.soft, self.loud = spin(0, 127, 0), spin(0, 127, 127), spin(1, 127, 1), spin(1, 127, 127)
        self.place = choice(PLACES)
        self.body.addLayout(row("Choose notes:  Pitch", self.low, "to", self.high, "   Velocity", self.soft, "to",
                                self.loud, self.place, None))
        grid = QGridLayout()
        self.rows = {}
        for index, (name, kinds) in enumerate(OPERATIONS.items()):
            kind, value, end = choice(kinds), spin(-9600, 9600, 0), spin(1, 127, 127)
            unit = QLabel(UNITS[name])
            for column, item in enumerate((QLabel(name.title()), kind, value, end, unit)):
                grid.addWidget(item, index, column)
            grid.setColumnStretch(4, 1)
            self.rows[name] = kind, value, end
            kind.currentTextChanged.connect(self.show_fields)
        self.body.addLayout(grid)
        self.body.addStretch()
        self.body.addLayout(row(("Select Only", self.select), ("Delete Notes", self.delete), None))
        self.footer("Transform")
        for box in (self.low, self.high, self.soft, self.loud):
            box.valueChanged.connect(self.count)
        self.place.currentTextChanged.connect(self.count)
        self.show_fields()
        self.count()

    def show_fields(self, *_):
        for kind, value, end in self.rows.values():
            value.setEnabled(kind.currentText() != "Keep")
            end.setVisible(kind.currentText() == "Ramp")

    def load(self, name):
        preset = PRESETS.get(name, Transform())
        for box, value in zip((self.low, self.high, self.soft, self.loud), (*preset.pitches, *preset.velocities)):
            box.setValue(value)
        self.place.setCurrentText(preset.place)
        for name, (kind, value, end) in self.rows.items():
            operation, amount, last = preset.operations.get(name, ("Keep", 0, 127))
            kind.setCurrentText(operation)
            value.setValue(amount)
            end.setValue(last)

    @property
    def transform(self):
        return Transform((self.low.value(), self.high.value()), (self.soft.value(), self.loud.value()),
                         self.place.currentText(),
                         {name: (kind.currentText(), value.value(), end.value())
                          for name, (kind, value, end) in self.rows.items()})

    def distance(self, note):
        """Distance in quarter notes from the nearest beat of the bar."""
        beat, clock = self.roll.canvas.project_beat(note.start), self.view.model.clock
        first = clock.downbeat(clock.bar(beat))
        unit = 4 / clock.meter(first)[1]
        phase = (beat - first) % unit
        return min(phase, unit - phase)

    def indices(self):
        """Matching notes, inside the selection if there was one."""
        found = matching(self.roll.clip.notes, self.transform, self.distance)
        return [index for index in found if not self.chosen or index in self.chosen]

    def count(self, *_):
        scope = "the selection" if self.chosen else "the region"
        self.hint.setText(f"{len(self.indices())} of {len(self.chosen) or len(self.roll.clip.notes)} notes in {scope} "
                          "meet the conditions.")

    def select(self):
        self.roll.canvas.choose(self.indices())
        super().accept()

    def delete(self):
        gone = set(self.indices())
        if gone:
            self.roll.store([note for index, note in enumerate(self.roll.clip.notes) if index not in gone], ())
        super().accept()

    def accept(self):
        indices = self.indices()
        notes = transformed(self.roll.clip.notes, indices, self.transform)
        if notes != self.roll.clip.notes:
            self.roll.store(notes, indices if self.chosen else ())
        super().accept()
