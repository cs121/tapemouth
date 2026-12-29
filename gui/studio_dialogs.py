"""Editors shared by Studio commands in the Tracks workspace."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from audio.engine_plugins import enlist, register, registered
from audio.plugin_catalog import PluginCatalog, standard_folders
from audio.session import PLAYERS, STYLES, session_tracks
from gui.inspector import number
from gui.plugin_manager import PluginManager, PluginPicker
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
                         "Checked tracks feed the selected summing bus and move together below its main row. "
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
        for i, track in enumerate(self.view.model.tracks):
            label = f"{i + 1}   {track.name}" + (f"    ·    Bus {track.group}" if track.group else "")
            item = QListWidgetItem(label, self.tracks)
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
        selected = {i for i in range(self.tracks.count()) if self.tracks.item(i).checkState() == Qt.CheckState.Checked}
        if not selected:
            self.warn("Check at least one track.")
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
            chosen = self.view.track()
            self.view.close_plugins()
            first = min(selected)
            members = [track for i, track in enumerate(model.tracks) if i in selected]
            after = [track for i, track in enumerate(model.tracks) if i > first and i not in selected]
            model.tracks[first:] = members + after
            self.view.select(next((i for i, track in enumerate(model.tracks) if track is chosen), -1), -1)
            if bus.collapsed:
                self.view.select(next(iter(self.view.timeline.shown_rows()), -1), -1)

        self.view.change(apply)
        super().accept()


class PluginsDialog(StudioDialog):
    """Changes apply at once, so a plug-in is heard while its own window is open."""

    def __init__(self, view):
        super().__init__(view, f"Plug-ins   ·   {view.track().name}",
                         "Add VST3 plug-ins that you trust. Double-click one to open its window.", 520)
        self.track = view.track()
        self.chain = QListWidget()
        self.chain.itemDoubleClicked.connect(lambda _: self.editor())
        self.body.addWidget(self.chain)
        self.body.addLayout(row(("Add…", self.add), ("Open", self.editor), ("On / Off", self.toggle),
                                ("Remove", self.remove), None, ("Manager…", self.manage)))
        self.resize(520, 360)
        self.refresh()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        self.body.addWidget(buttons)

    def refresh(self, selected=0):
        instrument = self.track.plugin_instrument
        self.items = ([instrument] if instrument else []) + self.track.plugins
        self.chain.clear()
        files = registered(self.view.window.workstation.samples)
        for spec in self.items:
            role = "Instrument" if spec is instrument else "Effect"
            path = files.get(spec.plugin_id)
            missing = ("    (not installed)" if not path or not Path(path).exists()
                       else "    (blocked)" if PluginCatalog.of(self.view.window.workstation.samples).blocked(path) else "")
            self.chain.addItem(f"{spec.name}    ·    {role}{missing}" + ("" if spec.enabled else "    (off)"))
        self.chain.setCurrentRow(min(selected, len(self.items) - 1))

    def current(self):
        index = self.chain.currentRow()
        return self.items[index] if index >= 0 else None

    def manage(self):
        PluginManager(self.view).exec()
        self.refresh(self.chain.currentRow())

    def add(self):
        """Choose from the scanned plug-ins, or a file."""
        picker = PluginPicker(self, self.view, self.track.kind == "instrument")
        picker.exec()
        if picker.chosen == "file":
            self.add_file()
        elif picker.chosen is not None:
            path, plugin = picker.chosen
            self.insert(lambda: (enlist(self.view.window.workstation.samples, path, plugin), plugin["instrument"]))

    def add_file(self):
        folder = next((folder for folder in standard_folders() if folder.is_dir()), Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Add a plug-in", str(folder), "Plug-ins (*.vst3 *.component)")
        if not path:
            return
        path = Path(path)
        # A bundle is a folder. The chosen file lies somewhere inside it.
        path = next((folder for folder in path.parents if folder.suffix == ".vst3"), path)
        self.insert(lambda: register(self.view.window.workstation.samples, path))

    def insert(self, find):
        try:
            spec, instrument = find()
            missing = self.current()
            if missing is not None and missing.name == spec.name and self.view.plugin_missing(missing):
                self.view.change(lambda: setattr(missing, "plugin_id", spec.plugin_id))
            elif instrument:
                if self.track.kind != "instrument":
                    raise ValueError("Select an instrument track to use a software instrument.")
                self.view.change(lambda: setattr(self.track, "plugin_instrument", spec))
            else:
                if len(self.track.plugins) >= 8:
                    raise ValueError("Remove a plug-in before adding another one.")
                self.view.change(lambda: self.track.plugins.append(spec))
            self.refresh(0 if instrument else len(self.items))
        except (ValueError, RuntimeError, OSError) as exc:
            self.warn(exc)

    def editor(self):
        spec = self.current()
        if spec is None:
            return
        try:
            self.view.attach_sound()
            loaded = self.view.running_plugin(self.track, spec)
            if loaded is None:
                raise ValueError(f"{spec.name} is off or still loading.")
            loaded.show_editor()
        except (ValueError, RuntimeError, OSError) as exc:
            self.warn(exc)

    def toggle(self):
        if (spec := self.current()) is not None:
            self.view.change(lambda: setattr(spec, "enabled", not spec.enabled))
            self.refresh(self.chain.currentRow())

    def remove(self):
        spec = self.current()
        if spec is None:
            return
        if spec is self.track.plugin_instrument:
            self.view.change(lambda: setattr(self.track, "plugin_instrument", None))
        else:
            self.view.change(lambda: setattr(self.track, "plugins", [p for p in self.track.plugins if p is not spec]))
        self.refresh()
