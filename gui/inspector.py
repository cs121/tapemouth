"""Track inspector: region parameters, track parameters and the channel strips of the track and its output."""

from math import ceil

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
)

from app.theme import PALETTE
from gui.channel_strip import ChannelStrip, strip_rows
from gui.chrome import clear, discard
from gui.parameter_panel import NumberBox
from gui.region_stretching import ALGORITHMS
from models.arrangement import MAX_ARRANGEMENT_SECONDS, MAX_START_BEAT, QUANTIZE_STEPS


def number(low, high, decimals, step, suffix=""):
    control = NumberBox()
    control.setAlignment(Qt.AlignmentFlag.AlignRight)
    control.setRange(low, high)
    control.setDecimals(decimals)
    control.setSingleStep(step)
    control.setSuffix(suffix)
    control.setKeyboardTracking(False)
    return control


class Section(QWidget):
    """Collapsible block with a disclosure triangle."""

    def __init__(self, title):
        super().__init__()
        clear(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.header = QToolButton()
        self.header.setObjectName("Disclosure")
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setChecked(True)
        self.header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header.setArrowType(Qt.ArrowType.DownArrow)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.toggled.connect(self.expand)
        layout.addWidget(self.header)
        self.body = clear(QWidget())
        self.form = QFormLayout(self.body)
        self.form.setContentsMargins(10, 2, 8, 6)
        self.form.setVerticalSpacing(2)
        self.form.setHorizontalSpacing(8)
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.body)

    def expand(self, opened):
        self.header.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
        self.body.setVisible(opened)


class TrackInspector(QFrame):
    def __init__(self, view):
        super().__init__()
        self.setObjectName("SidePanel")
        self.setFixedWidth(224)
        self.view = view
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("Inspector")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("InspectorBody")
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 4, 0, 0)
        column.setSpacing(2)
        column.addWidget(self.build_region())
        column.addWidget(self.build_track())
        column.addStretch()
        self.strips = clear(QWidget())
        row = QHBoxLayout(self.strips)
        row.setContentsMargins(18, 0, 18, 0)
        row.setSpacing(0)
        self.strip_box = row
        self.track_strip = None
        self.output_strip = None
        column.addWidget(self.strips)
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll)

    # --------------------------------------------------------------- regions
    def build_region(self):
        self.region = Section("Region")
        form = self.region.form
        self.region_name = QLineEdit()
        self.region_name.setMaxLength(100)
        self.region_name.editingFinished.connect(self.rename_region)
        form.addRow("Name", self.region_name)
        self.fields = {}
        self.numbers = {}
        self.kinds = {}

        def add(key, label, control, kind=None):
            form.addRow(label, control)
            self.fields[key] = control
            self.kinds[key] = kind

        def add_number(key, label, control, kind=None):
            add(key, label, control, kind)
            self.numbers[key] = control
            control.valueChanged.connect(lambda value: self.edit_region(key, value))

        for key, label, callback in (("mute", "Mute", self.view.mute_regions), ("loop", "Loop", self.view.loop_regions)):
            control = QCheckBox()
            control.clicked.connect(callback)
            add(key, label, control)
        self.quantize = QComboBox()
        self.quantize.addItems(["off", *QUANTIZE_STEPS])
        self.quantize.setToolTip("Non-destructive quantization of the region")
        self.quantize.currentTextChanged.connect(lambda text: self.edit_region("quantize", text))
        add("quantize", "Quantize", self.quantize, "midi")
        add_number("quantize_strength", "Q-Strength", number(0, 100, 0, 5, " %"), "midi")
        add_number("swing", "Q-Swing", number(0, 100, 0, 5, " %"), "midi")
        add_number("velocity", "Velocity", number(-99, 99, 0, 1), "midi")
        add_number("transpose", "Transpose", number(-48, 48, 2, 1))
        self.algorithm = QComboBox()
        for name, label in ALGORITHMS.items():
            self.algorithm.addItem(label, name)
        self.algorithm.setToolTip("How length and pitch are changed: chords, drums, a single voice or tape")
        self.algorithm.activated.connect(lambda: self.view.set_algorithm(self.algorithm.currentData()))
        add("algorithm", "Flex Mode", self.algorithm, "audio")
        follow = QCheckBox()
        follow.setToolTip("Stretch the region when the project tempo changes")
        follow.clicked.connect(lambda on: self.view.follow_tempo(on))
        add("follow", "Follow Tempo", follow, "audio")
        add_number("gain_db", "Gain", number(-30, 30, 1, 0.5, " dB"), "audio")
        add_number("beat", "Position", number(1, MAX_START_BEAT + 1, 4, 0.25))
        self.numbers["beat"].setToolTip("Start in beats, counted from 1")
        add_number("delay_ms", "Delay", number(-500, 500, 1, 1, " ms"))
        add_number("fade_in", "Fade In", number(0, 30, 3, 0.05, " s"), "audio")
        add_number("fade_in_curve", "Curve", number(-1, 1, 2, 0.1), "audio")
        add_number("fade_out", "Fade Out", number(0, 30, 3, 0.05, " s"), "audio")
        add_number("fade_out_curve", "Curve", number(-1, 1, 2, 0.1), "audio")
        view = self.view
        self.region_fx = self.push("Region Effects…", view.edit_clip_effects)
        self.generator_edit = self.push("Open in Sound Designer", view.open_generator_clip)
        self.generator_update = self.push("Update from Sound Designer", view.update_generator_clip)
        self.generator_freeze = self.push("Freeze Generator", view.toggle_generator_freeze)
        for control in (self.region_fx, self.generator_edit, self.generator_update, self.generator_freeze):
            form.addRow(control)
        return self.region

    @staticmethod
    def push(label, callback):
        control = QPushButton(label)
        control.setProperty("wide", True)
        control.clicked.connect(lambda: callback())
        return control

    def rename_region(self):
        clip = self.view.clip()
        if clip is not None and self.region_name.text().strip() != clip.name:
            self.view.rename_region(self.region_name.text())

    def edit_region(self, key, value):
        if key == "beat":
            clip = self.view.clip()
            if clip is not None:
                self.view.move_clip(*self.view.selection, self.view.selection[0], self.view.model.aligned_beat(value - 1))
            return
        if key in ("quantize_strength", "swing"):
            value /= 100
        elif key == "velocity" or (key == "transpose" and self.view.clip() is not None and self.view.clip().is_midi):
            value = round(value)
        self.view.set_region_values({key: value})

    def show_region(self, clip, count):
        self.region.body.setVisible(clip is not None and self.region.header.isChecked())
        self.region.header.setText("Region: No Selection" if clip is None else
                                   f"Region: {count} selected" if count > 1 else
                                   "Region: MIDI" if clip.is_midi else "Region: Audio")
        if clip is None:
            return
        form = self.region.form
        kind = "midi" if clip.is_midi else "audio"
        for key, control in self.fields.items():
            form.setRowVisible(control, self.kinds[key] in (None, kind))
        if not self.region_name.hasFocus():
            self.region_name.setText(clip.name)
        self.fields["mute"].setChecked(clip.mute)
        self.fields["loop"].setChecked(bool(clip.loop_beats))
        if not clip.is_midi:
            self.algorithm.setCurrentIndex(self.algorithm.findData(clip.algorithm))
            self.fields["follow"].setChecked(bool(clip.follow_bpm))
        if clip.is_midi:
            with QSignalBlocker(self.quantize):
                self.quantize.setCurrentText(clip.quantize)
        for key, control in self.numbers.items():
            if self.kinds[key] not in (None, kind):
                continue
            with QSignalBlocker(control):
                if key in ("fade_in", "fade_out"):
                    control.setMaximum(ceil(clip.length * 1000) / 1000 if clip.length else MAX_ARRANGEMENT_SECONDS)
                    control.setValue(clip.visible_fade(key))
                elif key == "beat":
                    control.setSingleStep(self.view.model.snap_step or 0.25)
                    control.setValue(clip.beat + 1)
                elif key in ("quantize_strength", "swing"):
                    control.setValue(getattr(clip, key) * 100)
                elif key == "transpose":
                    control.setRange(*((-48, 48) if clip.is_midi else (-24, 24)))
                    control.setDecimals(0 if clip.is_midi else 2)
                    control.setValue(clip.transpose)
                else:
                    control.setValue(getattr(clip, key))
        single = count == 1
        form.setRowVisible(self.region_fx, single and not clip.is_midi)
        if not clip.is_midi:
            self.region_fx.setText(f"Region Effects ({len(clip.effects)})…" if clip.effects else "Region Effects…")
        generated = single and clip.generated
        form.setRowVisible(self.generator_edit, generated)
        form.setRowVisible(self.generator_freeze, generated)
        form.setRowVisible(self.generator_update, generated and clip.generator is not None)
        if generated:
            self.generator_edit.setEnabled(not clip.frozen)
            self.generator_update.setEnabled(not clip.frozen)
            self.generator_edit.setText("Open Slice Sampler…" if clip.sampler_kit is not None
                                        else "Open in Sound Designer")
            self.generator_freeze.setText("Unfreeze Generator" if clip.frozen else "Freeze Generator")

    # ---------------------------------------------------------------- tracks
    def build_track(self):
        self.track = Section("Track")
        form = self.track.form
        self.track_name = QLineEdit()
        self.track_name.setMaxLength(100)
        self.track_name.editingFinished.connect(
            lambda: self.view.track() and self.view.rename_track(self.view.selection[0], self.track_name.text()))
        form.addRow("Name", self.track_name)
        self.color = QComboBox()
        self.color.addItem("Automatic", None)
        for index, tint in enumerate(PALETTE):
            swatch = QPixmap(14, 14)
            swatch.fill(QColor(tint))
            self.color.addItem(QIcon(swatch), f"Color {index + 1}", index)
        self.color.activated.connect(self.edit_color)
        form.addRow("Color", self.color)
        self.midi_channel = QComboBox()
        for channel in range(1, 17):
            self.midi_channel.addItem(f"Channel {channel}", channel)
        self.midi_channel.setToolTip("MIDI channel sent to the software instrument and routed MIDI inserts")
        self.midi_channel.activated.connect(self.edit_midi_channel)
        form.addRow("MIDI Channel", self.midi_channel)
        return self.track

    def edit_midi_channel(self):
        track = self.view.track()
        channel = self.midi_channel.currentData()
        if track is not None and track.kind == "instrument" and track.midi_channel != channel:
            self.view.change(lambda: setattr(track, "midi_channel", channel), live=True)

    def edit_color(self):
        track = self.view.track()
        if track is not None and track.color != self.color.currentData():
            self.view.change(lambda: setattr(track, "color", self.color.currentData()), live=True)

    # --------------------------------------------------------------- refresh
    def refresh(self):
        view = self.view
        track, clip = view.track(), view.clip()
        self.show_region(clip, len(view.selected_clips))
        self.track.body.setVisible(track is not None and self.track.header.isChecked())
        self.track.header.setText(f"Track: {track.name}" if track is not None else "Track: No Selection")
        if track is not None:
            if not self.track_name.hasFocus():
                self.track_name.setText(track.name)
            self.color.setCurrentIndex(max(0, self.color.findData(track.color)))
            self.track.form.setRowVisible(self.midi_channel, track.kind == "instrument")
            if track.kind == "instrument":
                self.midi_channel.setCurrentIndex(max(0, self.midi_channel.findData(track.midi_channel)))
        self.refresh_strips()

    def refresh_strips(self):
        view, track = self.view, self.view.track()
        targets = [("track", view.selection[0])] if track is not None else []
        targets.append(("bus", track.group) if track is not None and track.group else ("master", None))
        current = [strip.target for strip in (self.track_strip, self.output_strip) if strip is not None]
        if current != targets:
            for strip in (self.track_strip, self.output_strip):
                if strip is not None:
                    discard(strip)
            strips = [ChannelStrip(view, target, fader_height=130) for target in targets]
            for strip in strips:
                self.strip_box.addWidget(strip)
            self.track_strip = strips[0] if track is not None else None
            self.output_strip = strips[-1]
        strips = [strip for strip in (self.track_strip, self.output_strip) if strip is not None]
        rows = strip_rows(view.model, [view.effects_of(strip.target) for strip in strips],
                          [track] if track is not None else [])
        for strip in strips:
            strip.refresh(*rows)

    def set_levels(self, level_of):
        for strip in (self.track_strip, self.output_strip):
            if strip is not None:
                strip.set_level(level_of(strip.target))
                strip.follow_automation()
