"""The inner part of an effect window: model buttons, a picture of what the effect does, and groups of knobs."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from app.theme import COLORS as C
from audio.dynamics import compressor_curve
from audio.engine_effects import DECAY, note_seconds
from gui.chrome import clear
from gui.knob_panel import ModelKnobs
from models.processing import STYLES, shown_fields

STYLE_NAMES = {
    "compressor": {"clean": ("Clean", "Follows the level exactly and adds nothing"),
                   "fet": ("FET", "Very fast, with bite: drums, vocals, bass"),
                   "opto": ("Opto", "Slow and soft, lets go in two stages: vocals, bass, guitars"),
                   "bus": ("Bus", "Holds a group or a whole mix together")},
    "reverb": {"classic": ("Classic", "The reverb of earlier versions"), "room": ("Room", "Small, with clear first reflections"),
               "hall": ("Hall", "Wide and slow to build"), "plate": ("Plate", "Dense and bright from the first moment"),
               "chamber": ("Chamber", "Smooth, between room and hall")},
    "phaser": {"classic": ("Classic", "One gentle stage"), "vintage": ("Vintage", "Four stages"),
               "deep": ("Deep", "Eight stages with feedback")},
    "vintage_eq": {"british": ("British", "Broad and firm"), "american": ("American", "Gets narrower the more it is turned"),
                   "tube": ("Tube", "Very wide, with a dip above the bass")},
    "stereo_delay": {"digital": ("Digital", "Repeats exactly"), "tape": ("Tape", "Loses treble and saturates"),
                     "analog": ("Analog", "Dark, for repeats behind the sound")},
    "auto_filter": {"lowpass": ("Low Pass", "24 dB per octave"), "bandpass": ("Band Pass", "Like a wah pedal"),
                    "highpass": ("High Pass", "12 dB per octave")},
    "amp": {"clean": ("Clean", ""), "crunch": ("Crunch", ""), "lead": ("Lead", ""), "bass": ("Bass", "")},
}
LAYOUTS = {  # rows of (title, fields)
    "compressor": ((("Level", ("threshold", "ratio", "knee")), ("Time", ("attack_ms", "release_ms"))),
                   (("Detector", ("detector_hz",)), ("Output", ("makeup_db", "mix")))),
    "reverb": ((("Room", ("time", "predelay_ms", "size", "damping")),),
               (("Tone", ("low_cut", "high_cut")), ("Output", ("motion", "width", "mix")))),
    "stereo_delay": ((("Left", ("sync", "time")), ("Right", ("sync_right", "time_right")), ("Repeats", ("amount", "ping_pong"))),
                     (("Tone", ("low_cut", "high_cut")), ("Character", ("motion", "drive")), ("Output", ("mix",)))),
    "vintage_eq": ((("Low", ("low_db", "low_hz")), ("Mid", ("mid_db", "mid_hz")), ("High", ("high_db", "high_hz")),
                    ("Output", ("drive", "mix"))),),
    "multiband": ((("Crossover", ("low_split", "mid_split", "high_split")), ("All Bands", ("ratio", "attack_ms", "release_ms", "mix"))),
                  (("Low", ("low_threshold", "low_db")), ("Low Mid", ("low_mid_threshold", "low_mid_db")),
                   ("High Mid", ("high_mid_threshold", "high_mid_db")), ("High", ("high_threshold", "high_db")))),
    "auto_filter": ((("Filter", ("frequency", "emphasis", "drive")), ("Envelope", ("sweep", "attack_ms", "release_ms"))),
                    (("LFO", ("motion", "rate")), ("Output", ("mix",)))),
    "rotary": ((("Rotor", ("motion", "amount", "width")), ("Cabinet", ("tone", "drive", "mix"))),),
    "amp": ((("Amplifier", ("amount", "low_db", "mid_db", "high_db")), ("Output", ("speaker", "makeup_db", "mix"))),),
}
REDUCING = {"compressor": 1, "limiter": 1, "noise_gate": 1, "de_esser": 1, "multiband": 4}  # bands with a meter
DARK, GRID, AXIS, TEXT = "#15181c", "#2a3037", "#48515b", "#7b8794"


def small_font(widget):
    font = QFont(widget.font())
    font.setPixelSize(10)
    return font


class CompressorGraph(QWidget):
    """Static curve of a compressor, limiter or gate: output over input level."""

    def __init__(self, effect):
        super().__init__()
        self.effect = effect
        self.setFixedSize(190, 190)

    def show_model(self, effect):
        self.effect = effect
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(DARK))
        size = self.height()

        def place(level, output):
            return QPointF((level + 60) / 66 * self.width(), size - (output + 60) / 66 * size)

        for mark in range(-60, 1, 12):
            painter.setPen(QColor(GRID))
            painter.drawLine(place(mark, -60), place(mark, 6))
            painter.drawLine(place(-60, mark), place(6, mark))
        painter.setPen(QPen(QColor(AXIS), 1, Qt.PenStyle.DashLine))
        painter.drawLine(place(-60, -60), place(6, 6))
        effect = self.effect
        levels = np.linspace(-60, 6, 120)
        if effect.kind == "limiter":
            output = np.minimum(levels + effect.makeup_db, effect.threshold)
        elif effect.kind == "noise_gate":
            output = np.where(levels >= effect.threshold, levels, -90)
        else:
            knee = {"fet": effect.knee / 2, "opto": effect.knee + 8}.get(effect.model, effect.knee)
            output = levels + compressor_curve(levels, effect.threshold, effect.ratio, knee) + effect.makeup_db
        path = QPainterPath(place(levels[0], output[0]))
        for level, value in zip(levels.tolist(), output.tolist()):
            path.lineTo(place(level, value))
        painter.setPen(QPen(QColor(C["knob"]), 2))
        painter.drawPath(path)
        painter.setPen(QPen(QColor(C["automation"]), 1, Qt.PenStyle.DotLine))
        painter.drawLine(place(effect.threshold, -60), place(effect.threshold, 6))


class ReductionMeter(QWidget):
    """How far an effect turns the sound down right now. Bars hang from the top, one for each band."""

    MARKS = (0, 3, 6, 10, 15, 20)
    RANGE = 24

    def __init__(self, bands):
        super().__init__()
        self.values = [0.0] * bands
        self.setFixedSize(30 + 18 * bands, 190)
        self.setToolTip("Gain reduction in dB")
        self.setAccessibleName("Gain reduction")

    def follow(self, values):
        values = [max(-60.0, float(value)) for value in values[:len(self.values)]]
        if any(abs(a - b) > 0.05 for a, b in zip(values, self.values)):
            self.values = values
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(DARK))
        painter.setFont(small_font(self))
        top, bottom = 8, self.height() - 22

        def y(level):
            return top + min(1, level / self.RANGE) ** 0.7 * (bottom - top)

        for mark in self.MARKS:
            painter.setPen(QColor(GRID))
            painter.drawLine(QPointF(24, y(mark)), QPointF(self.width() - 4, y(mark)))
            painter.setPen(QColor(TEXT))
            painter.drawText(QRectF(0, y(mark) - 7, 20, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(mark))
        for index, value in enumerate(self.values):
            painter.fillRect(QRectF(26 + 18 * index, top, 12, bottom - top), QColor(255, 255, 255, 14))
            painter.fillRect(QRectF(26 + 18 * index, top, 12, y(-value) - top), QColor("#e8a33d"))
        painter.setPen(QColor("#d6dde4"))
        painter.drawText(QRectF(0, bottom + 4, self.width(), 16), Qt.AlignmentFlag.AlignCenter, f"{min(self.values):.1f} dB")


class EchoGraph(QWidget):
    """The repeats of a delay, or how a room fades, over time. Left is above the line and right below it."""

    def __init__(self, effect, bpm=120.0):
        super().__init__()
        self.effect, self.bpm = effect, bpm
        self.setMinimumSize(200, 190)
        self.setMaximumWidth(260)

    def show_model(self, effect):
        self.effect = effect
        self.update()

    def repeats(self):
        """[(seconds, level, side)] with -1 for left and 1 for right."""
        effect, back = self.effect, 0.95 * self.effect.amount
        times = [getattr(effect, field) if note == "off" else note_seconds(note, self.bpm)
                 for field, note in (("time", effect.sync), ("time_right", effect.sync_right))]
        if effect.ping_pong:
            turn = sum(times)
            return [(number * turn + part, back ** number, side) for number in range(24)
                    for part, side in ((times[0], -1), (turn, 1))]
        return [((number + 1) * time, back ** number, side) for number in range(24) for time, side in zip(times, (-1, 1))]

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(DARK))
        painter.setFont(small_font(self))
        middle, reach = (self.height() - 14) / 2, (self.height() - 34) / 2
        room = self.effect.kind == "reverb"
        decay = DECAY * self.effect.time
        repeats = [] if room else [item for item in self.repeats() if item[1] > 0.02]
        length = max(0.2, 1.1 * (self.effect.predelay_ms / 1000 + decay if room else max(time for time, _, _ in repeats)))
        step = next(step for step in (0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50) if length / step <= 6)
        for number in range(int(length / step) + 1):
            x = number * step / length * self.width()
            painter.setPen(QColor(GRID))
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height() - 14))
            painter.setPen(QColor(TEXT))
            painter.drawText(QPointF(x + 3, self.height() - 3), f"{number * step:g} s")
        painter.setPen(QColor(AXIS))
        painter.drawLine(QPointF(0, middle), QPointF(self.width(), middle))
        tint = QColor(C["knob"])
        if room:
            start = self.effect.predelay_ms / 1000
            times = np.linspace(start, length, 120)
            shape = reach * np.exp(-6.9 * (times - start) / decay) ** 0.6 * np.minimum(1, (times - start) / (0.02 + 0.05 * self.effect.size) + 0.15)
            path = QPainterPath(QPointF(start / length * self.width(), middle))
            for time, value in zip(times.tolist(), shape.tolist()):
                path.lineTo(time / length * self.width(), middle - value)
            for time, value in zip(times[::-1].tolist(), shape[::-1].tolist()):
                path.lineTo(time / length * self.width(), middle + value)
            path.closeSubpath()
            tint.setAlpha(110)
            painter.fillPath(path, tint)
            return
        for time, level, side in repeats:
            x = time / length * self.width()
            painter.setPen(QPen(tint, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(x, middle), QPointF(x, middle + side * reach * level))


class ModelBar(QWidget):
    """One button for each model of an effect."""

    chosen = Signal(str)

    def __init__(self, kind):
        super().__init__()
        clear(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addStretch()
        self.buttons, group = {}, QButtonGroup(self)
        for style in STYLES[kind]:
            name, tip = STYLE_NAMES[kind][style]
            button = QPushButton(name)
            button.setObjectName("ModelButton")
            button.setCheckable(True)
            button.setToolTip(tip or name)
            button.clicked.connect(lambda _=False, style=style: self.chosen.emit(style))
            group.addButton(button)
            row.addWidget(button)
            self.buttons[style] = button
        row.addStretch()

    def show_model(self, effect):
        self.buttons[effect.model].setChecked(True)


class EffectBody(QWidget):
    """Edits every effect except the Channel EQ. `edited` carries {field: value}."""

    edited = Signal(object)
    pressed = Signal()
    released = Signal()
    frames = 0  # of sound the picture needs
    assign = None  # see ModelKnobs.offer_assignment

    def __init__(self, effect, bpm=120.0):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(8)
        self.models = None
        if effect.kind in STYLES:
            self.models = ModelBar(effect.kind)
            self.models.chosen.connect(self.choose_model)
            layout.addWidget(self.models)
        self.row = QHBoxLayout()
        self.row.setSpacing(8)
        layout.addLayout(self.row)
        layout.addStretch()
        self.graph = self.meter = None
        if effect.kind in ("compressor", "limiter", "noise_gate"):
            self.graph = CompressorGraph(effect)
        elif effect.kind in ("reverb", "stereo_delay"):
            self.graph = EchoGraph(effect, bpm)
        if self.graph is not None:
            self.row.addWidget(self.graph, 0, Qt.AlignmentFlag.AlignTop)
        if effect.kind in REDUCING:
            self.meter = ReductionMeter(REDUCING[effect.kind])
            self.row.addWidget(self.meter, 0, Qt.AlignmentFlag.AlignTop)
        self.panel, self.groups = None, []
        self.build(effect)

    def choose_model(self, style):
        self.pressed.emit()
        self.edited.emit({"style": style})
        self.released.emit()

    @staticmethod
    def rows(effect):
        fields = [field for field in shown_fields(effect) if field not in ("ir_sample_id", "bands", "style")] + ["mix"]
        rows = [[(title, [name for name in names if name in fields]) for title, names in row] for row in LAYOUTS.get(effect.kind, ())]
        rows = [[group for group in row if group[1]] for row in rows]
        placed = {name for row in rows for _, names in row for name in names}
        return [row for row in rows if row] if placed == set(fields) else [[("", fields)]]

    def build(self, effect):
        self.shape = self.rows(effect)
        if self.panel is not None:
            self.row.removeWidget(self.panel)
            self.panel.hide()
            self.panel.deleteLater()
        self.panel, self.groups = clear(QWidget()), []
        column = QVBoxLayout(self.panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        for groups in self.shape:
            line = QHBoxLayout()
            line.setSpacing(6)
            for title, names in groups:
                knobs = ModelKnobs(title, effect, names, size=58 if len(self.shape) == 1 and not title else 42)
                knobs.setProperty("clear", not title)
                for signal in ("edited", "pressed", "released"):
                    getattr(knobs, signal).connect(getattr(self, signal))
                line.addWidget(knobs)
                self.groups.append(knobs)
                if self.assign is not None:
                    knobs.offer_assignment(self.assign)
            line.addStretch()
            column.addLayout(line)
        column.addStretch()
        self.row.addWidget(self.panel, 1)
        self.show_model(effect)

    def offer_assignment(self, assign):
        self.assign = assign
        for group in self.groups:
            group.offer_assignment(assign)

    @property
    def controls(self):
        return {name: control for group in self.groups for name, control in group.controls.items()}

    def show_model(self, effect):
        if self.rows(effect) != self.shape:
            self.build(effect)
            return
        for group in self.groups:
            group.show_model(effect)
        for time, note in (("time", "sync"), ("time_right", "sync_right")):
            if note in self.controls:
                self.controls[time].setEnabled(getattr(effect, note) == "off")
        if self.models is not None:
            self.models.show_model(effect)
        if self.graph is not None:
            self.graph.show_model(effect)

    @property
    def watches(self):
        return self.meter is not None

    def follow(self, reduction, sound, rate):
        self.meter.follow(reduction)
