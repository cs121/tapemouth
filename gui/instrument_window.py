"""Instrument window: every parameter of the synthesizer and the sampler of the selected track, with its keyboard map."""

from functools import partial
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from audio.sampler import MAPS, map_files, partner, with_loops, zone_file
from audio.wavetables import FRAMES, SIZE, harmonics_of, recorded, table_file
from gui.chrome import caption, clear, discard
from gui.controls import LabelledKnob
from gui.drum_designer import AUDIO_FILTER, Pad, import_sfz
from gui.harmonics import Harmonics, table_like
from gui.knob_panel import ModelKnobs, percent
from gui.studio_dialogs import row
from models.instrument import DRAWN, WAVETABLES, Modulation, Source, Target, note_name
from models.sample_map import SampleMap

BLUE, ORANGE, GREEN, RED, VIOLET, GREY = "#4fb0e8", "#e8a33d", "#57b85a", "#e2637f", "#a678e2", "#d2d2d5"
IMPORT, DRAW = "Import Wavetable…", "Draw Harmonics"
MAX_MODULATIONS = 8
# waveform: what its shape and its second control do
OSCILLATOR_KNOBS = {
    "square": (("Pulse Width", None),), "wavetable": (("Position", None), ("Warp", None)),
    "string": (("Brightness", None), ("Damping", None)), "body": (("Material", "material"), ("Damping", None)),
}
MATERIALS = ("Wood", "Metal", "Bell", "Glass")
SOURCE_NAMES = {name: name.title().replace("Lfo", "LFO").replace("Wheel", "Mod Wheel") for name in Source.__args__}
TARGET_NAMES = {name: name.title().replace("Fm", "FM") for name in Target.__args__} | {
    "pitch 2": "Osc 2 Pitch", "mix": "Osc Mix", "shape 1": "Osc 1 Shape / Grain Place", "shape 2": "Osc 2 Shape", "warp 1": "Osc 1 Warp",
    "warp 2": "Osc 2 Warp", "cutoff": "Cutoff 1", "resonance": "Resonance 1"}


def material(value):
    place = value * (len(MATERIALS) - 1)
    near = round(place)
    return MATERIALS[near] if abs(place - near) < 0.17 else f"{MATERIALS[int(place)]}–{MATERIALS[int(place) + 1]}"


def combo(options, value, changed):
    """A menu of {data: name} that reports the data of the choice."""
    box = QComboBox()
    for data, name in options.items():
        box.addItem(name, data)
    box.setCurrentIndex(max(0, box.findData(value)))
    box.activated.connect(lambda _: changed(box.currentData()))
    return box


class Drawing(QWidget):
    """A dark field for a curve."""

    def __init__(self, height=64, color=BLUE):
        super().__init__()
        self.color, self.points = color, np.zeros(0)
        self.setFixedHeight(height)
        self.setMinimumWidth(150)

    def show_points(self, points):
        self.points = np.asarray(points, float)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#1b1b1d"))
        if len(self.points) < 2:
            return
        width, height = self.width(), self.height() - 8
        steps = np.linspace(0, width, len(self.points))
        line = QPolygonF([QPointF(x, 4 + height * (0.5 - 0.5 * y)) for x, y in zip(steps, np.clip(self.points, -1, 1))])
        painter.setPen(QPen(QColor(self.color), 1.6))
        painter.drawPolyline(line)


class Envelope(Drawing):
    """Attack, decay, sustain and release as a curve."""

    def show_times(self, attack, decay, sustain, release):
        widths = np.array([attack, decay * 1.2, 0, release])
        widths = np.sqrt(widths / 8)
        widths[2] = 0.35
        attack_x, decay_x, hold_x, release_x = np.maximum(3, 150 * widths / widths.sum()).astype(int)
        fall = np.linspace(0, 1, decay_x)
        self.show_points(2 * np.concatenate((
            np.linspace(0, 1, attack_x), sustain + (1 - sustain) * np.exp(-4 * fall), np.full(hold_x, sustain),
            sustain * np.exp(-5 * np.linspace(0, 1, release_x)))) - 1)


class Oscillator(QFrame):
    """One oscillator with its waveform and the controls that this waveform has."""

    def __init__(self, window, number):
        super().__init__()
        self.window, self.number, self.shown, self.table = window, number, None, (None, None)
        self.setObjectName("KnobGroup")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        self.title = QLabel(f"OSCILLATOR {number}")
        self.title.setProperty("knobGroup", True)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title)
        self.drawing = Drawing()
        layout.addWidget(self.drawing)
        self.harmonics = Harmonics(BLUE)
        self.harmonics.bars.pressed.connect(window.press)
        self.harmonics.edited.connect(lambda table: window.edit({self.field("table"): table}))
        self.harmonics.bars.released.connect(self.harmonics.send)
        self.harmonics.bars.released.connect(window.release)
        self.harmonics.hide()
        layout.addWidget(self.harmonics)
        self.controls = QHBoxLayout()
        layout.addLayout(self.controls)
        self.body = None

    def field(self, name):
        return f"{name}{self.number}"

    def show_model(self, instrument):
        n = self.number
        kind, table = getattr(instrument, f"osc{n}"), getattr(instrument, f"table{n}")
        drawn = kind == "wavetable" and table.startswith(DRAWN)
        name = DRAWN if drawn else table
        if (kind, name) != self.shown:
            self.shown = kind, name
            self.build(instrument, kind, name)
        self.harmonics.setVisible(drawn)
        if drawn:
            self.harmonics.show_table(table)
        self.wave.show_model(instrument)
        for name, knob in self.knobs.items():
            if knob.knob.grip is None:
                knob.show_value(getattr(instrument, name))
        self.draw(instrument, kind, table)

    def build(self, instrument, kind, table):
        if self.body is not None:
            discard(self.body)
        self.body = clear(QWidget())
        line = QHBoxLayout(self.body)
        line.setContentsMargins(0, 0, 0, 0)
        fields = (self.field("osc"), *((self.field("warp_mode"),) if kind == "wavetable" else ()))
        self.wave = self.window.knobs("", fields, BLUE, texts={})
        self.wave.setProperty("clear", True)
        line.addWidget(self.wave)
        if kind == "wavetable":
            names = {name: name for name in WAVETABLES} | {DRAWN: DRAW}
            if table not in names:
                names[table] = self.window.samples.label(table).split("  ·  ")[0]
            box = clear(QWidget())
            column = QVBoxLayout(box)
            column.setContentsMargins(2, 0, 2, 0)
            label = QLabel("Wavetable")
            label.setProperty("knob", True)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(label)
            self.tables = combo(names | {"": IMPORT}, table, self.choose_table)
            self.tables.setAccessibleName(f"Wavetable {self.number}")
            column.addWidget(self.tables)
            column.addStretch()
            line.addWidget(box)
        self.knobs = {}
        for name, (label, special) in zip((self.field("shape"), self.field("warp")), OSCILLATOR_KNOBS.get(kind, ())):
            knob = LabelledKnob(label, 0, 1, 0, material if special else percent, size=42, color=BLUE)
            knob.knob.pressed.connect(self.window.press)
            knob.knob.released.connect(self.window.release)
            knob.knob.changed.connect(lambda value, name=name: self.window.edit({name: value}))
            knob.knob.assign = partial(self.window.view.assign_instrument, name)
            line.addWidget(knob)
            self.knobs[name] = knob
        line.addStretch()
        self.controls.addWidget(self.body)

    def choose_table(self, table):
        if table:
            if table == DRAWN:  # starts with the harmonics of the table before
                try:
                    table = table_like(harmonics_of(getattr(self.window.instrument, self.field("table")), self.window.samples))
                except (OSError, RuntimeError, ValueError) as exc:
                    self.window.fail(exc)
                    return
            self.window.edit({self.field("table"): table}, step=True)
            return
        with QSignalBlocker(self.tables):
            self.tables.setCurrentIndex(self.tables.findData(self.shown[1]))
        name, _ = QFileDialog.getOpenFileName(self, "Import Wavetable", "", "WAV (*.wav)")
        if name:
            self.import_table(name)

    def import_table(self, filename):
        samples = self.window.samples
        try:
            sample_id = samples.import_arrangement_file(Path(filename), Path(filename).stem)
            recorded(samples.load_arrangement(sample_id)[0])
        except (OSError, RuntimeError, ValueError) as exc:
            self.window.fail(exc)
            return
        self.window.edit({self.field("table"): sample_id}, step=True)

    def draw(self, instrument, kind, table):
        shape = getattr(instrument, self.field("shape"))
        time = np.linspace(0, 1, 150)
        if kind == "wavetable":
            if self.table[0] != table:
                try:
                    data = np.memmap(table_file(table, self.window.samples), "<f4", "r")
                    self.table = table, np.array(data[:data.size // 19].reshape(-1, SIZE)[:, ::14])
                except (OSError, ValueError):
                    self.table = table, np.zeros((FRAMES, 150))
            frames = self.table[1]
            points = frames[round(shape * (len(frames) - 1))] * 0.6
        elif kind == "string":
            points = np.exp(-(2 + 9 * getattr(instrument, self.field("warp"))) * time) * (
                np.sin(40 * np.pi * time) + shape * 0.5 * np.sin(120 * np.pi * time)) * 0.7
        elif kind == "body":
            ratio = np.interp(shape, [0, 1 / 3, 2 / 3, 1], [3.9, 6.3, 2.4, 2.7])
            points = np.exp(-(1.5 + 6 * getattr(instrument, self.field("warp"))) * time) * (
                np.sin(36 * np.pi * time) + 0.45 * np.sin(36 * np.pi * ratio * time)) * 0.65
        elif kind == "noise":
            points = np.random.default_rng(1).uniform(-0.8, 0.8, 150)
        else:
            phase = 2 * time % 1
            points = 0.8 * {"sine": np.sin(2 * np.pi * phase), "triangle": 1 - 4 * np.abs((phase + 0.25) % 1 - 0.5),
                            "saw": 1 - 2 * phase, "square": np.where(phase < 0.5 - 0.46 * shape, 1, -1)}[kind]
        self.drawing.show_points(points)


class Modulations(QFrame):
    """The connections: source, target and amount."""

    def __init__(self, window):
        super().__init__()
        self.window, self.shown, self.rows = window, None, []
        self.setObjectName("KnobGroup")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        title = QLabel("MODULATION")
        title.setProperty("knobGroup", True)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        layout.addLayout(self.grid)
        self.add = QPushButton("Add Modulation")
        self.add.setAutoDefault(False)
        self.add.clicked.connect(lambda: self.store([*self.items, Modulation(target="cutoff", amount=0.2)]))
        layout.addWidget(self.add, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

    def show_model(self, instrument):
        self.items = instrument.modulations
        if len(self.items) != self.shown:
            self.shown = len(self.items)
            for widgets in self.rows:
                discard(widgets)
            self.rows = [self.line(index) for index in range(self.shown)]
            for index, line in enumerate(self.rows):
                self.grid.addWidget(line, index // 2, index % 2)
        for line, item in zip(self.rows, self.items):
            line.source.setCurrentIndex(line.source.findData(item.source))
            line.target.setCurrentIndex(line.target.findData(item.target))
            if line.amount.knob.grip is None:
                line.amount.show_value(item.amount)
        self.add.setEnabled(self.shown < MAX_MODULATIONS)

    def line(self, index):
        box = clear(QWidget())
        layout = QHBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        box.source = combo(SOURCE_NAMES, "lfo 1", lambda value: self.change(index, source=value))
        names = TARGET_NAMES if self.window.instrument.kind == "sampler" else {key: name for key, name in TARGET_NAMES.items() if key != "morph"}
        box.target = combo(names, "pitch", lambda value: self.change(index, target=value))
        box.source.setAccessibleName(f"Modulation {index + 1} source")
        box.target.setAccessibleName(f"Modulation {index + 1} target")
        box.amount = LabelledKnob("", -1, 1, 0, lambda value: f"{value * 100:+.0f} %", size=30, bipolar=True, color=VIOLET)
        box.amount.knob.setAccessibleName(f"Modulation {index + 1} amount")
        box.amount.knob.setToolTip("Amount")
        box.amount.layout().itemAt(0).widget().hide()
        box.amount.knob.pressed.connect(self.window.press)
        box.amount.knob.released.connect(self.window.release)
        box.amount.knob.changed.connect(lambda value: self.change(index, step=False, amount=value))
        remove = QPushButton("✕")
        remove.setAutoDefault(False)
        remove.setFixedWidth(26)
        remove.setToolTip("Remove this modulation")
        remove.clicked.connect(lambda: self.store([item for number, item in enumerate(self.items) if number != index]))
        for widget in (box.source, QLabel("→"), box.target, box.amount, remove):
            layout.addWidget(widget)
        return box

    def change(self, index, step=True, **update):
        self.store([item.model_copy(update=update) if number == index else item for number, item in enumerate(self.items)], step)

    def store(self, items, step=True):
        self.window.edit({"modulations": items}, step=step)


class KeyMap(QWidget):
    """The recordings over keys and velocities. Click one to hear and select it, drop audio files to add them."""

    chosen = Signal(int, int)  # number of the zone, velocity
    struck = Signal(int, int)
    dropped = Signal(object)
    LOW, HIGH, KEYS = 12, 120, 26

    def __init__(self):
        super().__init__()
        self.zones, self.visible, self.selected, self.switches = [], [], -1, {}
        self.setMinimumHeight(190)
        self.setAcceptDrops(True)
        self.setToolTip("Click a recording to hear and select it, click again for the next one below it. Drop audio files to add them.")

    def show_zones(self, zones, articulation, selected, switches):
        self.zones, self.selected, self.switches = zones, selected, switches
        self.visible = [number for number, zone in enumerate(zones) if zone.articulation in (-1, articulation) and not zone.on_release]
        self.update()

    def x(self, key):
        return (key - self.LOW) * self.width() / (self.HIGH - self.LOW + 1)

    def area(self, zone):
        height = self.height() - self.KEYS
        top, bottom = height * (1 - zone.high_velocity / 127), height * (1 - (zone.low_velocity - 1) / 127)
        return QRectF(self.x(zone.low), top, self.x(zone.high + 1) - self.x(zone.low), bottom - top)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1b1b1d"))
        painter.setPen(QPen(QColor(79, 176, 232, 150), 1))
        painter.setBrush(QColor(79, 176, 232, 45))
        drawn = set()
        for number in self.visible:
            zone = self.zones[number]
            place = zone.low, zone.high, zone.low_velocity, zone.high_velocity
            if place not in drawn:  # alternating takes lie on top of each other
                drawn.add(place)
                painter.drawRect(self.area(zone))
        if 0 <= self.selected < len(self.zones):
            painter.setPen(QPen(QColor(ORANGE), 2))
            painter.setBrush(QColor(232, 163, 61, 70))
            painter.drawRect(self.area(self.zones[self.selected]))
        top = self.height() - self.KEYS
        width = self.width() / (self.HIGH - self.LOW + 1)
        for key in range(self.LOW, self.HIGH + 1):
            black = key % 12 in (1, 3, 6, 8, 10)
            color = QColor("#e8a33d") if key in self.switches else QColor("#2b2b2e") if black else QColor("#d8d8da")
            painter.fillRect(QRectF(self.x(key), top, width - 0.6, self.KEYS), color)
        painter.setPen(QColor("#1b1b1d"))
        for key in range(self.LOW, self.HIGH + 1, 12):
            painter.drawText(QPointF(self.x(key) + 1, self.height() - 4), note_name(key))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        place = event.position()
        key = int(place.x() / self.width() * (self.HIGH - self.LOW + 1)) + self.LOW
        height = self.height() - self.KEYS
        if place.y() >= height:
            self.struck.emit(key, 100)
            return
        velocity = max(1, min(127, round(127 * (1 - place.y() / height))))
        under = [number for number in self.visible if self.zones[number].low <= key <= self.zones[number].high
                 and self.zones[number].low_velocity <= velocity <= self.zones[number].high_velocity]
        self.struck.emit(key, velocity)
        if under:
            self.chosen.emit(under[(under.index(self.selected) + 1) % len(under)] if self.selected in under else under[0], velocity)

    def dragEnterEvent(self, event):
        if Pad.files(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        event.acceptProposedAction()
        self.dropped.emit(Pad.files(event))


class LoopView(QWidget):
    """The selected recording. Drag the four marks: start, end and the loop between them."""

    moved = Signal(object)
    MARKS = {"start": GREEN, "end": RED, "loop_start": ORANGE, "loop_end": ORANGE}

    def __init__(self):
        super().__init__()
        self.zone, self.key, self.peaks, self.frames, self.grip = None, None, None, 0, None
        self.setMinimumHeight(110)
        self.setMouseTracking(True)

    def show_zone(self, zone, samples):
        if self.grip is not None:
            return
        self.zone = zone
        if zone is not None and zone.sample_id != self.key:
            self.key = zone.sample_id
            path, self.frames = zone_file(samples, zone.sample_id)
            data = np.memmap(path, "<f4", "r").reshape(-1, 2)
            size = max(1, len(data) // 900)
            count = len(data) // size
            blocks = data[:count * size].reshape(count, -1)
            self.peaks = np.column_stack((blocks.min(axis=1), blocks.max(axis=1)))
        self.update()

    def places(self):
        marks = {"start": self.zone.start, "end": self.zone.end or self.frames}
        if self.zone.loop in ("on", "held"):
            marks |= {"loop_start": self.zone.loop_start, "loop_end": self.zone.loop_end}
        return marks

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1b1b1d"))
        if self.zone is None or self.peaks is None or not len(self.peaks):
            return
        width, middle = self.width(), self.height() / 2
        scale = 0.92 * middle / max(1e-4, float(np.abs(self.peaks).max()))
        marks = {name: frame / self.frames * width for name, frame in self.places().items()}
        if "loop_start" in marks:
            painter.fillRect(QRectF(marks["loop_start"], 0, marks["loop_end"] - marks["loop_start"], self.height()), QColor(232, 163, 61, 40))
        path = QPainterPath()
        for index, (low, high) in enumerate(self.peaks):
            x = index * width / len(self.peaks)
            path.moveTo(x, middle - high * scale)
            path.lineTo(x, middle - low * scale + 1)
        painter.setPen(QPen(QColor(BLUE), 1))
        painter.drawPath(path)
        for name, x in marks.items():
            painter.setPen(QPen(QColor(self.MARKS[name]), 2))
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def nearest(self, x):
        marks = {name: abs(frame / self.frames * self.width() - x) for name, frame in self.places().items()}
        name = min(marks, key=marks.get)
        return name if marks[name] < 8 else None

    def mousePressEvent(self, event):
        if self.zone is not None and self.frames and event.button() == Qt.MouseButton.LeftButton:
            self.grip = self.nearest(event.position().x())

    def mouseMoveEvent(self, event):
        if self.zone is None or not self.frames:
            return
        if self.grip is None:
            near = self.nearest(event.position().x())
            self.setCursor(Qt.CursorShape.SizeHorCursor if near else Qt.CursorShape.ArrowCursor)
            return
        frame = round(max(0, min(1, event.position().x() / self.width())) * self.frames)
        marks = self.places()
        ends = {"start": (0, marks["end"] - 64), "end": (marks["start"] + 64, self.frames),
                "loop_start": (marks["start"], marks.get("loop_end", 0) - 64), "loop_end": (marks.get("loop_start", 0) + 64, marks["end"])}
        low, high = ends[self.grip]
        self.zone = self.zone.model_copy(update={self.grip: max(low, min(high, frame))})
        self.update()

    def mouseReleaseEvent(self, event):
        if self.grip is not None:
            self.grip = None
            zone = self.zone
            self.moved.emit({"start": zone.start, "end": 0 if zone.end >= self.frames else zone.end, "loop_start": zone.loop_start,
                             "loop_end": zone.loop_end, "loop_fade": min(zone.loop_fade, zone.loop_start, zone.loop_end - zone.loop_start)})


class SamplePage(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window, self.selected = window, 0
        layout = QVBoxLayout(self)
        self.articulations = QComboBox()
        self.articulations.setAccessibleName("Articulation")
        self.articulations.activated.connect(lambda index: window.edit({"articulation": index}, step=True))
        self.summary = QLabel()
        layout.addLayout(row(self.articulations, self.summary, None, ("Add Samples…", self.add_samples), ("Import SFZ…", self.import_sfz),
                             ("Find Loops", self.find_loops)))
        self.map = KeyMap()
        self.map.chosen.connect(self.choose)
        self.map.struck.connect(window.play)
        self.map.dropped.connect(self.add_files)
        layout.addWidget(self.map, 3)
        self.wave = LoopView()
        self.wave.moved.connect(lambda update: self.edit_zone(update, step=True))
        layout.addWidget(self.wave, 2)
        self.side = QHBoxLayout()
        layout.addLayout(self.side)
        self.groups = []
        self.remove = QPushButton("Remove Recording")
        self.remove.setAutoDefault(False)
        self.remove.clicked.connect(self.remove_zone)
        self.credit = caption("")
        self.credit.setWordWrap(True)
        self.partner = QPushButton("Morph With…")
        self.partner.setAutoDefault(False)
        self.partner.setToolTip("Turn this recording into a second one with a knob, a modulation or a controller")
        self.partner.clicked.connect(self.change_partner)
        layout.addLayout(row(self.credit, None, self.partner, self.remove))

    @property
    def source(self):
        return self.window.instrument.zones

    @property
    def zone(self):
        return self.source.zones[min(self.selected, len(self.source.zones) - 1)]

    def show_model(self, instrument):
        source = self.source
        self.selected = min(self.selected, len(source.zones) - 1)
        names = [item.name for item in source.articulations]
        if names != [self.articulations.itemText(index) for index in range(self.articulations.count())]:
            self.articulations.clear()
            self.articulations.addItems(names)
        self.articulations.setVisible(bool(names))
        self.articulations.setCurrentIndex(instrument.articulation)
        count, takes = len({zone.sample_id for zone in source.zones}), max(zone.turns for zone in source.zones)
        self.summary.setText(f"{count} recording{'s' * (count != 1)}" + (f"  ·  {takes} alternating takes" if takes > 1 else ""))
        self.credit.setText(source.credit)
        self.map.show_zones(source.zones, instrument.articulation, self.selected, source.switches)
        self.remove.setEnabled(len(source.zones) > 1)
        zone = self.zone
        try:
            self.wave.show_zone(zone, self.window.samples)
        except (OSError, RuntimeError, ValueError) as exc:
            self.window.fail(exc)
        if not self.groups:
            for title, fields, color in (("Keys", ("root", "low", "high", "key_track"), BLUE),
                                         ("Velocity", ("low_velocity", "high_velocity"), GREEN),
                                         ("Level", ("gain_db", "pan"), GREY), ("Loop", ("loop",), ORANGE)):
                group = ModelKnobs(title, zone, fields, color=color, texts={
                    "root": lambda value: note_name(round(value)), "low": note_name, "high": note_name}, integers=("root",))
                group.setProperty("clear", False)
                group.pressed.connect(self.window.press)
                group.released.connect(self.window.release)
                group.edited.connect(self.edit_zone)
                self.groups.append(group)
                self.side.addWidget(group)
            self.side.addStretch()
            self.morph = self.window.knobs("Morph", ("morph",), VIOLET)
            self.side.insertWidget(self.side.count() - 1, self.morph)
        for group in self.groups:
            group.show_model(zone)
        self.morph.setVisible(instrument.morphs)
        self.morph.show_model(instrument)
        self.partner.setText(f"Remove Morph: {zone.morph.name}" if zone.morph else "Morph With…")

    def choose(self, number, velocity):
        self.selected = number
        self.show_model(self.window.instrument)

    def edit_zone(self, update, step=False):
        source, update = self.source, dict(update)
        zone = source.zones[self.selected]
        if "low" in update:
            update["high"] = max(zone.high, update["low"])
        elif "high" in update:
            update["low"] = min(zone.low, update["high"])
        if "low_velocity" in update:
            update["high_velocity"] = max(zone.high_velocity, update["low_velocity"])
        elif "high_velocity" in update:
            update["low_velocity"] = min(zone.low_velocity, update["high_velocity"])
        if update.get("loop") in ("on", "held") and zone.loop_end - zone.loop_start < 8:
            found = with_loops(source.with_zones([zone.model_copy(update={"loop": "off"})]), self.window.samples).zones[0]
            frames = self.wave.frames
            update = ({"loop_start": found.loop_start, "loop_end": found.loop_end, "loop_fade": found.loop_fade} if found.loop != "off"
                      else {"loop_start": frames // 4, "loop_end": frames - 1, "loop_fade": min(frames // 8, 4000)}) | update
        changed = zone.model_copy(update=update)
        if changed != zone:
            self.store(source.with_zones(changed if number == self.selected else other for number, other in enumerate(source.zones)),
                       step or "loop" in update)

    def remove_zone(self):
        self.store(self.source.with_zones(zone for number, zone in enumerate(self.source.zones) if number != self.selected))

    def change_partner(self):
        window, zone, source, number = self.window, self.zone, self.source, self.selected
        if zone.morph:
            return self.edit_zone({"morph": None}, step=True)
        name, _ = QFileDialog.getOpenFileName(self, "Morph With", "", AUDIO_FILTER)
        if not name or window.busy:
            return
        track, instrument = window.track, window.instrument

        def work():
            changed = zone.model_copy(update={"morph": partner(Path(name), zone, window.samples)})
            update = {"sample_map": source.with_zones(changed if place == number else other for place, other in enumerate(source.zones)),
                      "morph": instrument.morph if instrument.morphs else 0.5}
            MAPS.load(instrument.model_copy(update=update), window.samples)
            return update

        def finished(update):
            if window.track is track and window.instrument == instrument:
                window.edit(update, step=True)

        window.view.window.start("Preparing the morph…", work, finished)

    def store(self, source, step=True):
        self.window.edit({"sample_map": source}, step=step)

    def add_samples(self):
        names, _ = QFileDialog.getOpenFileNames(self, "Add Samples", "", AUDIO_FILTER)
        self.add_files([Path(name) for name in names])

    def add_files(self, files):
        """New recordings join the map. The first ones replace the single sample of a new sampler."""
        window = self.window
        if not files or window.busy:
            return
        old, track = window.instrument, window.track

        def finished(added):
            if window.track is not track:
                return
            if old.sample_map is not None:
                source = old.sample_map
                active = old.articulation if source.articulations else -1
                fresh = [zone.model_copy(update={"articulation": active}) for zone in added.zones]
                added = source.with_zones([*source.zones, *fresh])
            self.store(SampleMap.model_validate(added.model_dump()))

        window.view.window.start("Adding the recordings…", lambda: map_files(files, window.samples, old.patch), finished)

    def import_sfz(self):
        if not self.window.busy:
            import_sfz(self.window.view, self.window.row)

    def find_loops(self):
        window, source, track = self.window, self.source, self.window.track
        if window.busy:
            return

        def finished(looped):
            count = sum(zone.loop != old.loop for zone, old in zip(looped.zones, source.zones))
            if count and window.track is track:
                self.store(looped)
            window.view.window.statusBar().showMessage(f"Found {count} loops" if count else "Found no steady part to loop")

        window.view.window.start("Looking for loops…", lambda: with_loops(source, window.samples), finished)


class InstrumentWindow(QDialog):
    """Follows the selected track. It stays open beside the project, so the keyboard and the transport keep working."""

    def __init__(self, view):
        super().__init__(view.window)
        self.view, self.row, self.track, self.structure, self.parts = view, None, None, None, []
        self.resize(1264, 790)
        self.setStyleSheet("QLabel { background: transparent; }")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(12, 10, 12, 10)
        self.content = None

    @property
    def samples(self):
        return self.view.window.workstation.samples

    @property
    def instrument(self):
        return self.track.instrument

    @property
    def busy(self):
        return self.view.window.worker is not None

    def fail(self, error):
        self.view.window.fail(str(error))

    # ------------------------------------------------------------------ edits
    def press(self):
        self.view.begin_mix_gesture(self)

    def release(self):
        self.view.end_mix_gesture(self)

    def edit(self, update, step=False):
        """`step` makes an undo step of its own, knob moves belong to the gesture around them."""
        if step:
            instrument = self.instrument.model_copy(update=update)
            if instrument != self.instrument:
                track = self.track
                self.view.change(lambda: setattr(track, "instrument", instrument))
        else:
            self.view.edit_instrument(self.row, update, self)

    def play(self, pitch, velocity):
        self.view.sound(lambda: self.view.live.play_note(pitch, velocity, 1.0))

    # ---------------------------------------------------------------- display
    def show_track(self, row, track):
        """Called after every edit and selection."""
        plugin = track is not None and track.plugin_instrument is not None and track.plugin_instrument.enabled
        if track is None or track.instrument is None or track.instrument.kind == "drums" or plugin:
            self.hide()
            return
        self.row, self.track = row, track
        self.setWindowTitle(f"{track.name}  ·  {track.instrument.patch}")
        if track.instrument.kind != self.structure:
            self.structure = track.instrument.kind
            self.build()
        for part in self.parts:
            part.show_model(track.instrument)
        self.amplitude.show_times(*(getattr(track.instrument, name) for name in ("attack", "decay", "sustain", "release")))
        self.second.show_times(*(getattr(track.instrument, f"filter_{name}") for name in ("attack", "decay", "sustain", "release")))

    def knobs(self, title, fields, color, **options):
        group = ModelKnobs(title, self.instrument, fields, color=color, **options)
        group.setProperty("clear", False)
        group.pressed.connect(self.press)
        group.released.connect(self.release)
        group.edited.connect(self.edit)
        group.offer_assignment(self.view.assign_instrument)
        return group

    def part(self, widget):
        self.parts.append(widget)
        return widget

    def build(self):
        if self.content is not None:
            discard(self.content)
        self.parts = []
        if self.structure == "synth":
            self.content = self.page(self.oscillators, self.shaping, self.movement, self.modulation)
        else:
            self.content = QTabWidget()
            self.content.addTab(self.part(SamplePage(self)), "Samples")
            self.content.addTab(self.page(self.granular, self.shaping, self.movement, self.modulation), "Filter && Modulation")
            self.content.addTab(self.page(self.layer), "Synth Layer")
        self.body.addWidget(self.content)

    def page(self, *lines):
        scroll, body = QScrollArea(), clear(QWidget())
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        rows = QVBoxLayout(body)
        rows.setSpacing(8)
        for line in lines:
            layout = QHBoxLayout()
            layout.setSpacing(8)
            for widget in line():
                layout.addWidget(widget)
            layout.addStretch()
            rows.addLayout(layout)
        rows.addStretch()
        scroll.setWidget(body)
        return scroll

    def oscillators(self):
        yield self.part(Oscillator(self, 1))
        yield self.part(Oscillator(self, 2))
        yield self.part(self.knobs("Mix", ("osc_mix", "osc2_pitch", "sub", "noise"), BLUE))

    def layer(self):
        yield self.part(self.knobs("Layer", ("layer",), GREY))
        yield from self.oscillators()

    def granular(self):
        yield self.part(self.knobs("Granular", ("grains", "shape1", "grain_size", "grain_spray", "grain_speed", "width"), BLUE))

    def shaping(self):
        if self.structure == "synth":
            yield self.part(self.knobs("Unison", ("voices", "detune", "width"), BLUE))
            yield self.part(self.knobs("FM", ("fm", "fm_ratio", "fm_decay"), RED))
        yield self.part(self.knobs("Filter 1", ("filter1", "cutoff", "resonance", "drive"), ORANGE))
        yield self.part(self.knobs("Filter 2", ("filter2", "cutoff2", "resonance2", "parallel"), ORANGE))
        yield self.part(self.knobs("Both Filters", ("key_track", "velocity_track"), ORANGE))

    def framed(self, drawing, group):
        group.layout().insertWidget(1, drawing)
        return self.part(group)

    def movement(self):
        self.amplitude, self.second = Envelope(46, GREEN), Envelope(46, ORANGE)
        yield self.framed(self.amplitude, self.knobs("Volume Envelope", ("attack", "decay", "sustain", "release"), GREEN))
        yield self.framed(self.second, self.knobs("Envelope 2", (
            "env_amount", "filter_attack", "filter_decay", "filter_sustain", "filter_release"), ORANGE))
        yield self.part(self.knobs("Voice", ("mode", "glide", "vibrato", "vibrato_rate"), VIOLET))
        yield self.part(self.knobs("Output", ("volume_db",), GREY))

    def modulation(self):
        box = clear(QWidget())
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        for name in ("lfo1", "lfo2"):
            column.addWidget(self.part(self.knobs(name.upper().replace("O", "O "), [f"{name}_{field}" for field in ("shape", "rate", "sync", "fade")], VIOLET)))
        yield box
        yield self.part(Modulations(self))
