from functools import partial
from threading import Event

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from audio.renderer import waveform
from audio.buffer_playback import BufferPlayback
from gui.drone_rhythm_panel import DroneRhythmPanel
from gui.live_render import LiveRender
from gui.parameter_panel import ParameterPanel
from gui.waveform_view import WaveformView
from gui.worker import Worker
from models.layer import EuclideanDroneLayer
from models.preset import SoundSpecification


class EuclideanDronePanel(QDialog):
    def __init__(self, host, sound, layer_index, settings):
        super().__init__(host)
        self.host = host
        self.sound = sound
        self.layer_index = layer_index
        self.settings = settings
        self.result_sound = None
        self.worker = None
        self.cancelled = None
        self.playing = False
        self.player = None
        self.closing = False
        self.setWindowTitle("Euclidean Drone")
        self.resize(660, 570)

        layout = QVBoxLayout(self)
        layer = sound.layers[layer_index]
        self.tabs = QTabWidget()
        rhythm_page = QWidget()
        rhythm_layout = QVBoxLayout(rhythm_page)
        self.cycle = None
        if sound.generator_type == "euclidean-drone":
            self.cycle = QDoubleSpinBox()
            self.cycle.setDecimals(6)
            self.cycle.setRange(0.05, 30)
            self.cycle.setSingleStep(0.25)
            self.cycle.setSuffix(" s")
            self.cycle.setValue(sound.duration)
            self.cycle.valueChanged.connect(self.update_preview)
            timing = QFormLayout()
            timing.addRow("Cycle length", self.cycle)
            rhythm_layout.addLayout(timing)
        self.rhythms = DroneRhythmPanel(layer.rhythms)
        for spin in self.rhythms.findChildren(QSpinBox):
            spin.valueChanged.connect(self.update_preview)
        rhythm_layout.addWidget(self.rhythms)
        rhythm_layout.addStretch()
        self.tabs.addTab(rhythm_page, "Rhythms")
        self.layer = ParameterPanel(layer, excluded=("kind", "rhythms"))
        self.layer.changed.connect(self.update_preview)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.layer)
        self.tabs.addTab(scroll, "Drone layer")
        layout.addWidget(QLabel(layer.name))
        layout.addWidget(self.tabs)

        self.wave = WaveformView()
        self.wave.setMinimumHeight(110)
        layout.addWidget(self.wave)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.live_render = LiveRender(self, host.pool, self.status.setText)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.preview_button = QPushButton("Preview Loop")
        self.stop_button = QPushButton("Stop")
        self.apply_button = QPushButton("Use in Sound Designer")
        close = QPushButton("Cancel")
        for button, callback in ((self.preview_button, self.preview), (self.stop_button, self.stop),
                                 (self.apply_button, self.apply), (close, self.reject)):
            button.clicked.connect(callback)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.refresh_controls()

    def make_sound(self):
        sound = self.sound.model_copy(deep=True)
        sound.layers[self.layer_index] = EuclideanDroneLayer.model_validate(
            self.layer.values() | {"rhythms": self.rhythms.values()})
        if self.cycle is not None:
            sound.duration = self.cycle.value()
        return SoundSpecification.model_validate(sound.model_dump())

    def validated_sound(self):
        try:
            return self.make_sound()
        except ValueError as exc:
            self.status.setText(str(exc))
            return None

    def preview(self):
        if self.worker is not None or (sound := self.validated_sound()) is None:
            return
        self.stop()
        self.host.stop()
        self.cancelled = Event()

        def render():
            settings = self.host.preview.arrangement_settings(self.settings)
            return self.render_loop(sound, settings, self.cancelled.is_set)

        self.worker = Worker(render)
        self.worker.signals.result.connect(partial(self.finish_preview, None), Qt.ConnectionType.QueuedConnection)
        self.worker.signals.error.connect(self.finish_preview, Qt.ConnectionType.QueuedConnection)
        self.status.setText("Rendering loop…")
        self.refresh_controls()
        self.host.pool.start(self.worker)

    def render_loop(self, sound, settings, cancelled):
        if sound.generator_type != "euclidean-drone":
            sound = SoundSpecification(generator_type="euclidean-drone", duration=sound.duration,
                                       seed=sound.seed, layers=[sound.layers[self.layer_index]])
        settings = settings.model_copy(update={"tail_seconds": 0})
        data = self.host.workstation.engine.render(sound, settings, cancelled)
        return data, waveform(data, settings.sample_rate), settings.sample_rate

    def update_preview(self):
        player = self.player
        if player is None or (sound := self.validated_sound()) is None:
            return
        settings = self.settings.model_copy(update={"sample_rate": player.rate, "channels": player.audio.shape[1]})

        def publish(result):
            if self.player is player:
                data, trace, rate = result
                player.update(data)
                self.wave.display(trace, len(data) / rate)

        self.live_render.request(lambda cancelled: self.render_loop(sound, settings, cancelled), publish)

    def finish_preview(self, error, result=None):
        cancelled = self.cancelled.is_set()
        self.worker = self.cancelled = None
        if self.closing:
            super().reject()
            return
        if cancelled:
            self.status.setText("Preview stopped")
        elif error is not None:
            self.status.setText(error)
        else:
            data, trace, rate = result
            self.wave.display(trace, len(data) / rate)
            player = BufferPlayback(data, rate, loop=True)
            try:
                self.host.preview.start_output(rate, data.shape[1], player.callback, player.mark_finished)
            except (OSError, RuntimeError, ValueError) as exc:
                self.status.setText(str(exc))
            else:
                self.player = player
                self.playing = True
                self.status.setText("Playing loop")
        self.refresh_controls()

    def refresh_controls(self):
        busy = self.worker is not None
        for control in (self.tabs, self.preview_button, self.apply_button):
            control.setEnabled(not busy)
        self.stop_button.setEnabled(busy or self.playing)

    def stop(self):
        self.live_render.cancel()
        if self.cancelled is not None:
            self.cancelled.set()
            self.status.setText("Stopping…")
        elif self.playing:
            self.host.preview.stop()
            self.player = None
            self.playing = False
            self.status.setText("Preview stopped")
        self.refresh_controls()

    def apply(self):
        if self.worker is None and (sound := self.validated_sound()) is not None:
            self.result_sound = sound
            self.stop()
            self.accept()

    def reject(self):
        self.stop()
        if self.worker is not None:
            self.closing = True
        else:
            super().reject()
