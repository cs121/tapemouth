"""Editors shared by Studio commands in the Tracks workspace."""


from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from audio.session import PLAYERS, STYLES, session_tracks
from gui.inspector import number
from models.arrangement import BUSES, GroupBus, MAX_AUTOMATION_BEAT
from models.musical_time import MAX_EVENTS, MeterChange, TempoChange


def spin(low, high, value):
    box = QSpinBox()
    box.setRange(low, high)
    box.setValue(value)
    return box


def choice(items):
    box = QComboBox()
    box.addItems(items)
    return box


def table(labels):
    grid = QTableWidget(0, len(labels))
    grid.setHorizontalHeaderLabels(labels)
    grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    grid.verticalHeader().hide()
    grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    grid.setAlternatingRowColors(True)
    return grid


def row(*items):
    layout = QHBoxLayout()
    for item in items:
        if item is None:
            layout.addStretch()
        elif isinstance(item, tuple):
            button = QPushButton(item[0])
            button.setAutoDefault(False)
            button.clicked.connect(item[1])
            layout.addWidget(button)
        elif isinstance(item, str):
            layout.addWidget(QLabel(item))
        else:
            layout.addWidget(item)
    return layout


class StudioDialog(QDialog):
    def __init__(self, view, title, hint, width=590):
        super().__init__(view)
        self.view = view
        self.setWindowTitle(title)
        self.setStyleSheet("""
            QLabel, QCheckBox { background: transparent; }
            QTableWidget { alternate-background-color: #29292d; gridline-color: #414145; }
            QTableWidget::item { padding: 3px; }
            QTableWidget::item:selected { background: #315886; color: white; }
        """)
        self.resize(width, 420)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(12)
        heading = QLabel(title)
        heading.setStyleSheet("font-size: 17px; font-weight: 600")
        self.body.addWidget(heading)
        self.hint = QLabel(hint)
        self.hint.setStyleSheet("color: #b6bcc6")
        self.hint.setWordWrap(True)
        self.body.addWidget(self.hint)

    def footer(self, action="Apply"):
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(action)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.body.addWidget(buttons)

    def warn(self, message):
        QMessageBox.warning(self, self.windowTitle(), str(message))


class TimingDialog(StudioDialog):
    def __init__(self, view, beat):
        super().__init__(view, "Tempo Track & Time Signatures",
                         "Select a change to edit it. Positions are in quarter notes from zero. "
                         "A signature change starts a new bar. Glide moves evenly to the next tempo. "
                         "Uncheck an event to remove it.", 760)
        self.draft = view.model.model_copy()
        self.grid = table(["Position", "Quarter notes", "Tempo", "Signature"])
        self.grid.cellClicked.connect(self.select)
        self.body.addWidget(self.grid)
        self.at = number(0, MAX_AUTOMATION_BEAT, 4, 0.25)
        self.tempo, self.meter, self.glide = QCheckBox("BPM"), QCheckBox("Meter"), QCheckBox("Glide")
        self.bpm, self.n = number(40, 300, 2, 1), spin(1, 16, 4)
        self.d = choice(["2", "4", "8", "16"])
        self.body.addLayout(row("At", self.at, self.tempo, self.bpm, self.glide, self.meter, self.n, "/", self.d))
        self.body.addLayout(row(("Set change", self.set_change), ("Remove both", self.remove), None))
        self.footer("Save Map")
        self.refresh()
        self.populate(beat)
        self.at.valueChanged.connect(self.populate)

    def refresh(self):
        clock = self.draft.clock
        self.positions = sorted(set(clock.marks + clock.starts))
        self.grid.setRowCount(len(self.positions))
        for i, beat in enumerate(self.positions):
            bar = clock.bar(beat)
            measure = f"Bar {bar + 1}" + (" +" if beat > clock.downbeat(bar) else "")
            n, d = clock.meter(beat)
            values = (measure, f"{beat:.4f}", f"{clock.bpm_at(beat):g}{'  ↝' if clock.ramps[clock.marks.index(beat)] else ''}"
                      if beat in clock.marks else "",
                      f"{n}/{d}" if beat in clock.starts else "")
            for col, value in enumerate(values):
                self.grid.setItem(i, col, QTableWidgetItem(value))

    def select(self, index, col):
        self.populate(self.positions[index])

    def populate(self, beat):
        self.at.setValue(beat)
        clock = self.draft.clock
        self.tempo.setChecked(beat in clock.marks or beat not in clock.starts)
        self.glide.setChecked(beat in clock.marks and self.ramp_at(beat))
        self.meter.setChecked(beat in clock.starts)
        self.tempo.setEnabled(bool(beat))
        self.meter.setEnabled(bool(beat))
        self.bpm.setValue(clock.bpm_at(beat))
        n, d = clock.meter(beat)
        self.n.setValue(n)
        self.d.setCurrentText(str(d))
        self.baseline = self.inputs()

    def ramp_at(self, beat):
        return next((point.ramp for point in self.draft.tempos if point.beat == beat), not beat and self.draft.bpm_ramp)

    def inputs(self):
        return (self.at.value(), self.tempo.isChecked(), self.bpm.value(), self.meter.isChecked(),
                self.n.value(), int(self.d.currentText()), self.glide.isChecked())

    def set_change(self):
        at, tempo, bpm, meter, n, d, glide = self.inputs()
        model = self.draft
        if at == 0:
            model.bpm, model.bpm_ramp, model.numerator, model.denominator = bpm, glide, n, d
        else:
            tempos = [p for p in model.tempos if round(p.beat, 4) != at]
            meters = [p for p in model.meters if round(p.beat, 4) != at]
            if tempo:
                tempos.append(TempoChange(beat=at, bpm=bpm, ramp=glide))
            if meter:
                meters.append(MeterChange(beat=at, numerator=n, denominator=d))
            if max(len(tempos), len(meters)) > MAX_EVENTS:
                self.warn("The map is full.")
                return False
            model.tempos = sorted(tempos, key=lambda p: p.beat)
            model.meters = sorted(meters, key=lambda p: p.beat)
        self.refresh()
        self.populate(at)
        return True

    def remove(self):
        if self.at.value():
            self.tempo.setChecked(False)
            self.meter.setChecked(False)
            self.set_change()

    def accept(self):
        if self.inputs() != self.baseline and not self.set_change():
            return

        def apply():
            for field in ("bpm", "bpm_ramp", "numerator", "denominator", "tempos", "meters"):
                setattr(self.view.model, field, getattr(self.draft, field))
            self.view.timeline.global_tracks = True

        self.view.change(apply)
        super().accept()


class PlayersDialog(StudioDialog):
    def __init__(self, view):
        super().__init__(view, "Session Players",
                         f"Generate MIDI in {view.model.key} from the start of the current bar. "
                         "One scale degree per bar. The progression repeats.")
        self.players = [QCheckBox(name) for name in PLAYERS]
        for player in self.players:
            player.setChecked(True)
        self.body.addLayout(row(*self.players))
        self.style = choice(STYLES)
        self.bars = spin(1, 32, 4)
        self.intensity = spin(0, 100, 65)
        self.seed = spin(0, 99999, 1)
        self.degrees = QLineEdit("1 5 6 4")
        form = QFormLayout()
        for label, item in (("Style", self.style), ("Bars", self.bars), ("Scale degrees", self.degrees),
                            ("Intensity", self.intensity), ("Variation", self.seed)):
            form.addRow(label, item)
        self.follow = QCheckBox("Follow the chord track")
        self.follow.setEnabled(bool(view.model.chords))
        self.follow.setChecked(bool(view.model.chords))
        form.addRow("", self.follow)
        self.body.addLayout(form)
        self.body.addStretch()
        self.footer("Create Tracks")

    def accept(self):
        model = self.view.model
        try:
            tracks = session_tracks(model, model.clock.bar(self.view.playhead_beat()), self.bars.value(),
                                    [int(x) for x in self.degrees.text().split()],
                                    [p.text() for p in self.players if p.isChecked()], self.style.currentText(),
                                    self.intensity.value(), self.seed.value(), self.follow.isChecked())
        except ValueError as exc:
            self.warn(exc)
            return
        if self.view.track_room(len(tracks)):
            self.view.insert_tracks(tracks)
            self.view.select(self.view.selection[0], 0)
            super().accept()


class StackDialog(StudioDialog):
    def __init__(self, view, key=None):
        super().__init__(view, "Track Stacks",
                         "Checked tracks and stacks feed the selected summing bus and move together below its main row. "
                         "A closed stack hides them in Tracks and Mixer.")
        self.bus = choice([f"Bus {key}   {view.bus(key).name}" for key in BUSES])
        self.name = QLineEdit()
        self.name.setMaxLength(40)
        self.collapsed = QCheckBox("Collapse")
        self.body.addLayout(row(self.bus, self.name, self.collapsed))
        self.tracks = QListWidget()
        self.body.addWidget(self.tracks)
        self.body.addLayout(row(("Dissolve Stack", self.dissolve), None))
        self.footer()
        used = {track.group for track in view.model.tracks} | set(view.model.groups)
        used.update(bus for track in view.model.tracks for bus in track.sends)
        current = key or (view.track().group if view.track() else None)
        self.bus.setCurrentIndex(BUSES.index(current or next((b for b in BUSES if b not in used), BUSES[0])))
        self.bus.currentIndexChanged.connect(self.populate)
        self.populate()

    def populate(self):
        bus = BUSES[self.bus.currentIndex()]
        config = self.view.bus(bus)
        self.name.setText(config.name or f"Stack {bus}")
        self.collapsed.setChecked(config.collapsed)
        self.tracks.clear()
        model = self.view.model
        outside = [key for key, group in model.groups.items() if group.stack and key not in model.bus_path(bus)]
        for key in outside:
            item = QListWidgetItem(f"▾   {self.view.timeline.stack_name(key)}    ·    Track Stack", self.tracks)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setCheckState(Qt.CheckState.Checked if model.groups[key].output_bus == bus else Qt.CheckState.Unchecked)
        for i, track in enumerate(model.tracks):
            label = f"{i + 1}   {track.name}" + (f"    ·    Bus {track.group}" if track.group else "")
            item = QListWidgetItem(label, self.tracks)
            item.setData(Qt.ItemDataRole.UserRole, i)
            checked = track.group == bus or (not config.stack and i == self.view.selection[0])
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)

    def dissolve(self):
        key = BUSES[self.bus.currentIndex()]
        if not self.view.bus(key).stack:
            return

        self.view.change(lambda: self.view.dissolve_stack(key))
        super().accept()

    def accept(self):
        key = BUSES[self.bus.currentIndex()]
        items = [self.tracks.item(i) for i in range(self.tracks.count())]
        offered = {item.data(Qt.ItemDataRole.UserRole) for item in items}
        selected = {item.data(Qt.ItemDataRole.UserRole) for item in items if item.checkState() == Qt.CheckState.Checked}
        if not selected:
            self.warn("Check at least one track or stack.")
            return

        def apply():
            model = self.view.model
            bus = model.groups.setdefault(key, GroupBus())
            bus.name = self.name.text().strip() or f"Stack {key}"
            bus.stack, bus.collapsed = True, self.collapsed.isChecked()
            for i, track in enumerate(model.tracks):
                if i in selected:
                    track.group = key
                elif track.group == key:
                    track.group = None
            for other, group in model.groups.items():
                if other in selected:
                    group.output_bus = key
                elif other in offered and group.output_bus == key:
                    group.output_bus = None
            chosen = self.view.track()
            self.view.close_plugins()
            self.view.gather_stacks()
            self.view.select(next((i for i, track in enumerate(model.tracks) if track is chosen), -1), -1)
            if bus.collapsed:
                self.view.select(next(iter(self.view.timeline.shown_rows()), -1), -1)

        self.view.change(apply)
        super().accept()
