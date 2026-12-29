from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QGridLayout, QLabel, QSpinBox, QWidget

from audio.synthesis.euclidean_drone import hit_steps
from models.layer import EuclideanRhythm


class DroneRhythmPanel(QWidget):
    def __init__(self, rhythms):
        super().__init__()
        self.controls = {}
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        for column, title in enumerate(("Modulation", "Steps", "Hits", "Rotate")):
            layout.addWidget(QLabel(title), 0, column)
        for row, (key, title) in enumerate((("filter", "A · Filter"), ("texture", "B · Texture"),
                                            ("bend", "C · Pitch bend"), ("transpose", "D · Intervals"))):
            rhythm = getattr(rhythms, key)
            row = 2 * row + 1
            layout.addWidget(QLabel(title), row, 0)
            spins = tuple(QSpinBox() for _ in range(3))
            for column, (spin, field, lower, upper) in enumerate(zip(
                    spins, ("steps", "hits", "rotation"), (1, 0, 0),
                    (32, rhythm.steps, rhythm.steps - 1)), 1):
                spin.setAccessibleName(f"{title}, {field}")
                spin.setRange(lower, upper)
                spin.setValue(getattr(rhythm, field))
                layout.addWidget(spin, row, column)
            pattern = QLabel()
            pattern.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            layout.addWidget(pattern, row + 1, 0, 1, 4)
            self.controls[key] = spins, pattern
            for spin in spins:
                spin.valueChanged.connect(lambda _, key=key: self.refresh_pattern(key))
            self.refresh_pattern(key)

    def rhythm(self, key):
        (steps, hits, rotation), _ = self.controls[key]
        return EuclideanRhythm(steps=steps.value(), hits=hits.value(), rotation=rotation.value())

    def refresh_pattern(self, key):
        (steps, hits, rotation), pattern = self.controls[key]
        for spin, maximum in ((hits, steps.value()), (rotation, steps.value() - 1)):
            previous = spin.blockSignals(True)
            spin.setMaximum(maximum)
            spin.blockSignals(previous)
        active = set(hit_steps(self.rhythm(key)))
        pattern.setText("".join("●" if step in active else "·" for step in range(steps.value())))
        pattern.setAccessibleName("Active steps: " + (", ".join(str(step + 1) for step in sorted(active)) or "none"))

    def values(self):
        return {key: self.rhythm(key).model_dump() for key in self.controls}
