from pathlib import Path

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout,
    QLabel, QPushButton, QSpinBox, QVBoxLayout,
)

from audio.midi import MidiInput, input_ports, resolve_port
from audio.renderer import wav_bytes
from audio.slice_sampler import SlicePlayer, load_pads, render_pattern
from gui.midi_settings import MidiSettings
from models.layer import EuclideanRhythm
from models.preset import ExportSettings
from models.slice_kit import FIRST_NOTE, PAD_COUNT, SliceKit
from services.storage import atomic_write


class SliceSampler(QDialog):
    def __init__(self, host, kit, editing=False):
        super().__init__(host)
        self.host = host
        self.kit = kit
        self.samples = host.workstation.samples
        self.player = None
        self.midi = None
        self.playing = False
        self.result_audio = None
        self.as_instrument = False
        self.setWindowTitle("Slice Sampler")
        self.resize(590, 510)

        layout = QVBoxLayout(self)
        grid = QGridLayout()
        self.pads = []
        for index in range(PAD_COUNT):
            pad = QPushButton()
            pad.clicked.connect(lambda _checked, index=index: self.hit(index))
            grid.addWidget(pad, index // 4, index % 4)
            self.pads.append(pad)
        layout.addLayout(grid)
        form = QFormLayout()
        self.pad = QComboBox()
        self.pad.addItems([f"Pad {index + 1} · MIDI {FIRST_NOTE + index}" for index in range(PAD_COUNT)])
        self.pad.currentIndexChanged.connect(self.refresh)
        form.addRow("Edit pad", self.pad)
        self.variants = QComboBox()
        form.addRow("Variants", self.variants)
        self.steps = QSpinBox()
        self.steps.setRange(1, 32)
        self.hits = QSpinBox()
        self.rotation = QSpinBox()
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(40, 300)
        self.bars = QSpinBox()
        self.bars.setRange(1, 4)
        for label, control in (("Steps", self.steps), ("Hits", self.hits), ("Rotate", self.rotation),
                               ("BPM", self.bpm), ("Bars", self.bars)):
            form.addRow(label, control)
            control.valueChanged.connect(self.update_rhythm)
        layout.addLayout(form)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        for actions in (
            (("Add Variant…", self.add_variant), ("Remove Variant", self.remove_variant),
             ("Load Kit…", self.load_kit), ("Save Kit…", self.save_kit), ("New VST3 Track", self.instrument)),
            (("Enable MIDI In", self.enable_midi), ("Preview Pattern", self.preview),
             ("Stop", self.stop), ("Update Pattern" if editing else "Add Pattern to Tracks", self.bounce)),
        ):
            row = QHBoxLayout()
            for text, callback in actions:
                button = QPushButton(text)
                button.clicked.connect(callback)
                row.addWidget(button)
            layout.addLayout(row)
        self.refresh()

    def refresh(self):
        pad = self.kit.pads[self.pad.currentIndex()]
        self.variants.clear()
        for sample in pad.samples:
            self.variants.addItem(self.samples.label(sample))
        for index, control in enumerate(self.pads):
            count = len(self.kit.pads[index].samples)
            control.setText(f"{index + 1} · {count} {'sample' if count == 1 else 'samples'}")
        for control, value, maximum in (
            (self.steps, pad.rhythm.steps, 32), (self.hits, pad.rhythm.hits, pad.rhythm.steps),
            (self.rotation, pad.rhythm.rotation, pad.rhythm.steps - 1),
            (self.bpm, self.kit.bpm, 300), (self.bars, self.kit.bars, 4),
        ):
            with QSignalBlocker(control):
                control.setMaximum(maximum)
                control.setValue(value)

    def update_rhythm(self):
        pad = self.kit.pads[self.pad.currentIndex()]
        steps = self.steps.value()
        with QSignalBlocker(self.hits), QSignalBlocker(self.rotation):
            self.hits.setMaximum(steps)
            self.rotation.setMaximum(steps - 1)
        pad.rhythm = EuclideanRhythm(steps=steps, hits=self.hits.value(), rotation=self.rotation.value())
        self.kit.bpm = self.bpm.value()
        self.kit.bars = self.bars.value()

    def add_variant(self):
        pad = self.kit.pads[self.pad.currentIndex()]
        if len(pad.samples) == 8:
            self.status.setText("A pad holds up to eight variants.")
            return
        if choice := self.host.sample_selection(parent=self):
            self.stop()
            pad.samples.append(choice[0])
            self.refresh()

    def remove_variant(self):
        if (index := self.variants.currentIndex()) >= 0:
            self.stop()
            self.kit.pads[self.pad.currentIndex()].samples.pop(index)
            self.refresh()

    def load_kit(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Load Slice Kit", filter="Slice Kit (*.afkit)")
        if filename:
            try:
                kit = SliceKit.model_validate_json(Path(filename).read_bytes())
            except (ValueError, OSError) as exc:
                self.status.setText(str(exc))
                return
            self.stop()
            self.kit = kit
            self.refresh()

    def save_kit(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Save Slice Kit", f"{self.kit.name}.afkit",
                                                  "Slice Kit (*.afkit)")
        if filename:
            try:
                atomic_write(Path(filename), self.kit.model_dump_json(indent=2).encode())
                self.status.setText("Kit saved")
            except OSError as exc:
                self.status.setText(str(exc))

    def hit(self, index):
        self.pad.setCurrentIndex(index)
        if self.kit.pads[index].samples:
            try:
                if self.player is None:
                    self.start_player()
                self.player.trigger(index, 110)
            except (OSError, ValueError, RuntimeError) as exc:
                self.status.setText(str(exc))

    def start_player(self):
        self.stop()
        self.host.stop()
        settings = self.host.preview.arrangement_settings(ExportSettings())
        player = SlicePlayer(load_pads(self.kit, self.samples, settings.sample_rate, settings.channels))
        self.host.preview.start_output(settings.sample_rate, settings.channels, player.callback)
        self.player = player

    def enable_midi(self):
        if self.midi is not None:
            return
        try:
            config = MidiSettings.load(self.host.workstation.root / "midi.json")
            if config.input is None:
                self.status.setText("Choose a MIDI input in Settings → MIDI Devices.")
                return
            device = resolve_port(config.input, input_ports())
            if self.player is None:
                self.start_player()
            trigger = self.player.trigger
            self.midi = MidiInput(device, lambda _key, note, velocity: trigger(note - FIRST_NOTE, velocity))
            self.status.setText(f"{config.input} · MIDI notes 36–51")
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def render(self):
        if not any(pad.samples and pad.rhythm.hits for pad in self.kit.pads):
            raise ValueError("Set Hits on at least one populated pad.")
        settings = ExportSettings()
        audio = render_pattern(self.kit, load_pads(self.kit, self.samples, settings.sample_rate), settings.sample_rate)
        return audio, settings

    def preview(self):
        try:
            self.stop()
            self.host.stop()
            audio, settings = self.render()
            self.host.play_audio(audio, settings.sample_rate, loop=True)
            self.playing = True
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def instrument(self):
        self.as_instrument = True
        self.accept()

    def bounce(self):
        try:
            audio, settings = self.render()
            self.result_audio = wav_bytes(audio, settings), self.kit.model_copy(deep=True)
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))
            return
        self.accept()

    def stop(self):
        if self.midi is not None:
            self.midi.close()
            self.midi = None
        if self.player is not None or self.playing:
            self.player = None
            self.playing = False
            try:
                self.host.preview.stop()
            except ValueError as exc:
                self.status.setText(str(exc))

    def done(self, result):
        self.stop()
        super().done(result)
