from collections import deque
from functools import partial
from pathlib import Path
from queue import Empty, SimpleQueue
from secrets import randbits
from threading import Event
from time import monotonic

from pydantic import ValidationError
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QHBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from audio.cancellation import check_cancelled
from audio.buffer_playback import BufferPlayback
from audio.midi import MidiInput, MidiOutput, input_ports, output_ports, resolve_port, take_events
from audio.renderer import waveform
from audio.synthesis.vault_performance import VaultPlayer, prepare_calls
from gui.parameter_panel import ParameterPanel
from gui.live_render import LiveRender
from gui.midi_settings import MidiSettings
from gui.vault_keys import VaultKeys
from gui.waveform_view import WaveformView
from gui.worker import Worker
from models.preset import with_vault_notes
from models.vault import VaultParameters


PROFILES = {
    "Stone Resonance": {},
    "Glacial Chamber": {"note": 45, "space": 0.82, "activity": 0.18, "overtone": 0.72, "movement": 0.25},
    "Fractured Air": {"note": 41, "texture": 0.9, "activity": 0.72, "granular_calls": True,
                      "grain_size": 0.075, "grain_density": 42, "grain_spray": 0.7, "distance": 0.35},
    "Below the Floor": {"note": 36, "overtone": 0.18, "texture": 0.34, "distance": 0.78, "call_length": 3.4},
}
CALL_FIELDS = {"activity", "distance", "call_length", "call_detune",
               "granular_calls", "grain_size", "grain_density", "grain_spray", "call_probability", "call_min_gap"}
MOTION_FIELDS = {"attack", "hold", "decay", "sustain", "release", "call_lfo_rate",
                 "call_filter_lfo", "call_grain_lfo", "call_pan_lfo"}
MAX_CALL_SAMPLES = 16


def button(label, callback):
    control = QPushButton(label)
    control.clicked.connect(callback)
    return control


class VaultPanel(QDialog):
    def __init__(self, window, generator, original, settings):
        super().__init__(window)
        self.host = window
        self.generator = generator
        self.original = original
        self.settings = settings
        self.result_sound = None
        self.comparison = None
        self.worker = None
        self.cancelled = None
        self.closing = False
        self.playing = False
        self.preview_player = None
        self.audition_updates = LiveRender(self, window.pool, self.show_live_error)
        self.call_snapshot = None
        self.player = None
        self.midi = None
        self.midi_output = None
        self.midi_thru = None
        self.midi_events = deque()
        self.midi_started = None
        self.midi_timer = QTimer(self)
        self.midi_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.midi_timer.setInterval(4)
        self.midi_timer.timeout.connect(self.poll_midi)
        self.notes = original.vault_notes if original else None
        self.parameter_pages = []
        self.parameter_panels = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.preview_finished)
        call = next((layer for layer in original.layers if layer.kind == "ambient_calls"), None) if original else None
        self.bank = tuple(dict.fromkeys(sample for sample in (call.sample_id, *call.sample_pool) if sample)) if call else ()
        self.parameters = original.vault_parameters if original and original.vault_parameters else VaultParameters()
        if original:
            self.parameters = self.parameters.model_copy(update={
                "duration": self.parameters.duration if original.vault_notes else max(2, original.duration),
                **({"granular_calls": call.mode == "granular", "call_length": call.event_length,
                    "call_detune": call.event_detune, "grain_size": call.grain_size,
                    "grain_density": call.grain_density, "grain_spray": call.grain_spray,
                    "call_lfo_rate": call.lfo_rate, "call_filter_lfo": call.filter_lfo,
                    "call_grain_lfo": call.grain_lfo, "call_pan_lfo": call.pan_lfo} if call else {}),
            })
        self.base_state = self.parameters, original.seed if original else 0, self.bank
        self.setWindowTitle("Vault Resonance")
        self.resize(790, 580)
        self.build()

    def build(self):
        layout = QVBoxLayout(self)
        self.controls = QWidget()
        controls = QVBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(QLabel("Starting point"))
        self.profiles = QComboBox()
        self.profiles.addItem("Current settings")
        self.profiles.addItems(PROFILES)
        self.profiles.activated.connect(self.select_profile)
        top.addWidget(self.profiles, 1)
        top.addWidget(QLabel("Seed"))
        self.seed = QDoubleSpinBox()
        self.seed.setDecimals(0)
        self.seed.setRange(0, 2**32 - 1)
        self.seed.setValue(self.base_state[1])
        self.seed.valueChanged.connect(self.update_playing_sound)
        top.addWidget(self.seed)
        self.seed_button = button("New Seed", lambda: self.seed.setValue(randbits(32)))
        top.addWidget(self.seed_button)
        controls.addLayout(top)

        middle = QHBoxLayout()
        self.parameters_tabs = QTabWidget()
        middle.addWidget(self.parameters_tabs, 3)
        self.build_parameters(self.parameters)
        self.parameters_tabs.addTab(self.build_play_panel(), "Play")
        self.bank_controls = QWidget()
        bank = QVBoxLayout(self.bank_controls)
        bank.setContentsMargins(0, 0, 0, 0)
        bank.addWidget(QLabel("Call bank"))
        self.bank_list = QListWidget()
        bank.addWidget(self.bank_list, 1)
        actions = QHBoxLayout()
        actions.addWidget(button("Import…", self.import_bank))
        actions.addWidget(button("Library…", self.add_library_sample))
        self.remove_button = button("Remove", self.remove_sample)
        actions.addWidget(self.remove_button)
        bank.addLayout(actions)
        middle.addWidget(self.bank_controls, 2)
        controls.addLayout(middle, 1)
        layout.addWidget(self.controls, 3)
        self.wave = WaveformView()
        self.wave.setMinimumHeight(104)
        layout.addWidget(self.wave, 2)

        transport = QHBoxLayout()
        self.preview_button = button("Preview Current", self.preview_current)
        transport.addWidget(self.preview_button)
        self.stop_button = button("Stop", self.stop)
        transport.addWidget(self.stop_button)
        self.capture_button = button("Capture A", self.capture_a)
        transport.addWidget(self.capture_button)
        self.play_a_button = button("Play A", self.play_a)
        transport.addWidget(self.play_a_button)
        transport.addStretch()
        commands = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = commands.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Use in Sound Designer")
        self.apply_button.setDefault(False)
        commands.accepted.connect(self.apply)
        commands.rejected.connect(self.reject)
        transport.addWidget(commands)
        layout.addLayout(transport)
        self.status = QLabel("Ready")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.refresh_bank()
        self.refresh_controls()

    def build_parameters(self, parameters):
        active = self.parameters_tabs.currentIndex()
        for page in self.parameter_pages:
            self.parameters_tabs.removeTab(self.parameters_tabs.indexOf(page))
            page.deleteLater()
        fields = set(VaultParameters.model_fields)
        self.parameter_pages.clear()
        self.parameter_panels.clear()
        for index, (label, included) in enumerate((
            ("Atmosphere", fields - CALL_FIELDS - MOTION_FIELDS),
            ("Calls and Grains", CALL_FIELDS),
            ("Envelope and LFO", MOTION_FIELDS),
        )):
            page = QScrollArea()
            page.setWidgetResizable(True)
            panel = ParameterPanel(parameters, excluded=fields - included)
            panel.changed.connect(self.update_playing_sound)
            page.setWidget(panel)
            self.parameters_tabs.insertTab(index, page, label)
            self.parameter_pages.append(page)
            self.parameter_panels.append(panel)
        self.parameters_tabs.setCurrentIndex(max(0, active))

    def build_play_panel(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        devices = QHBoxLayout()
        self.midi_devices = QLabel()
        self.midi_devices.setWordWrap(True)
        devices.addWidget(self.midi_devices, 1)
        self.midi_settings_button = button("MIDI Devices…", self.configure_midi)
        devices.addWidget(self.midi_settings_button)
        layout.addLayout(devices)
        transport = QHBoxLayout()
        self.live_button = button("Start Playing", self.toggle_live)
        transport.addWidget(self.live_button)
        self.record = QCheckBox("Record Notes")
        transport.addWidget(self.record)
        self.clear_take = button("Clear Take", self.clear_notes)
        transport.addWidget(self.clear_take)
        layout.addLayout(transport)
        self.take_label = QLabel()
        take = QHBoxLayout()
        take.addWidget(self.take_label, 1)
        self.send_take_button = button("Send Take to MIDI", self.send_take)
        take.addWidget(self.send_take_button)
        layout.addLayout(take)
        octave = QHBoxLayout()
        octave.addWidget(QLabel("Keyboard octave"))
        self.octave = QSpinBox()
        self.octave.setRange(1, 7)
        self.octave.setValue(3)
        octave.addWidget(self.octave)
        octave.addStretch()
        layout.addLayout(octave)
        self.keys = VaultKeys()
        self.keys.played.connect(self.note_input)
        self.octave.valueChanged.connect(self.keys.set_octave)
        layout.addWidget(self.keys, 1)
        self.refresh_midi_devices()
        self.refresh_take()
        return page

    def configure_midi(self):
        self.host.configure_midi()
        self.refresh_midi_devices()
        self.refresh_controls()

    def refresh_midi_devices(self):
        try:
            self.midi_settings = MidiSettings.load(self.host.workstation.root / "midi.json")
        except (OSError, ValidationError):
            self.midi_settings = MidiSettings()
            self.midi_devices.setText("Could not load MIDI settings")
        else:
            settings = self.midi_settings
            destination = f"{settings.output} (Ch. {settings.channel})" if settings.output else "Disabled"
            self.midi_devices.setText(f"In: {settings.input or 'Disabled'} · Out: {destination}")

    def refresh_take(self):
        self.take_label.setText(f"{len(self.notes)} notes in take" if self.notes else "Take is empty")
        idle = self.worker is None and self.player is None and self.midi_started is None
        self.clear_take.setEnabled(idle and self.notes is not None)
        self.send_take_button.setEnabled(idle and bool(self.notes) and bool(self.midi_settings.output))

    def clear_notes(self):
        self.notes = None
        self.refresh_take()

    def note_input(self, key, note, velocity):
        if self.player is not None:
            source = ("screen", key)
            self.player.enqueue(source, note, velocity)
            self.send_midi_note(source, note, velocity)

    def toggle_live(self):
        if self.player is not None:
            self.stop_live()
            return
        sound = self.validated_sound()
        if sound is None:
            return
        capture = self.record.isChecked()
        self.stop()
        self.host.stop()

        def prepare(cancelled):
            # Use 48 kHz for interactive monitoring where the device supports it.
            settings = self.host.preview.arrangement_settings(self.settings.model_copy(update={"sample_rate": 48000}))
            bank = prepare_calls(sound, settings.sample_rate, self.host.workstation.samples, cancelled)
            return VaultPlayer(sound, settings.sample_rate, bank, capture), settings.channels

        self.run("Preparing instrument…", prepare, self.start_live)

    def start_live(self, result):
        player, channels = result
        try:
            self.host.preview.start_output(player.rate, channels, player.callback)
        except (OSError, RuntimeError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.player = player
        self.call_snapshot = self.call_signature(self.make_sound())
        messages = ["Playing live"]
        settings = self.midi_settings
        if settings.output is not None:
            try:
                self.open_midi_output()
                messages.append(f"MIDI out: {settings.output}")
            except OSError as exc:
                messages.append(str(exc))
        if settings.input is not None:
            try:
                device = resolve_port(settings.input, input_ports())
                enqueue = player.enqueue
                if settings.thru and self.midi_output is not None:
                    queue = SimpleQueue()

                    def enqueue(source, note, velocity):
                        player.enqueue(source, note, velocity)
                        queue.put((source, note, velocity))

                    self.midi_thru = queue
                self.midi = MidiInput(device, enqueue)
                messages.append(f"MIDI in: {settings.input}")
                if self.midi_thru is not None:
                    self.midi_timer.start()
            except OSError as exc:
                self.midi_thru = None
                messages.append(str(exc))
        self.status.setText(" · ".join(messages))
        self.refresh_controls()
        self.keys.setFocus()

    def open_midi_output(self):
        settings = self.midi_settings
        device = resolve_port(settings.output, output_ports())
        self.midi_output = MidiOutput(device, settings.channel)

    def send_take(self):
        if not self.send_take_button.isEnabled():
            return
        self.stop()
        try:
            self.open_midi_output()
        except OSError as exc:
            self.status.setText(str(exc))
            return
        self.midi_events.extend(take_events(self.notes))
        self.midi_started = monotonic()
        self.status.setText(f"Sending take to {self.midi_settings.output}")
        self.refresh_controls()
        self.midi_timer.start()
        self.poll_midi()

    def poll_midi(self):
        if self.midi_thru is not None:
            # WinMM callbacks only queue events. Send from the Qt thread.
            for _ in range(256):
                try:
                    event = self.midi_thru.get_nowait()
                except Empty:
                    break
                self.send_midi_note(*event)
        if self.midi_started is not None:
            elapsed = monotonic() - self.midi_started
            while self.midi_events and self.midi_events[0][0] <= elapsed:
                _, velocity, source, note = self.midi_events.popleft()
                self.send_midi_note(source, note, velocity)
            if self.midi_started is not None and not self.midi_events:
                self.stop_midi_output()
                self.status.setText("MIDI take sent")
                self.refresh_controls()

    def send_midi_note(self, source, note, velocity):
        if self.midi_output is not None:
            try:
                self.midi_output.note(source, note, velocity)
            except OSError as exc:
                self.stop_midi_output()
                if self.midi_thru is not None:
                    self.midi_timer.start()
                self.status.setText(str(exc))
                self.refresh_controls()

    def stop_midi_output(self):
        self.midi_timer.stop()
        self.midi_events.clear()
        self.midi_started = None
        if self.midi_output is not None:
            self.midi_output.close()
            self.midi_output = None

    def stop_live(self):
        player = self.player
        if player is None:
            return
        self.audition_updates.cancel()
        self.keys.release_keys()
        if self.midi is not None:
            self.midi.close()
            self.midi = None
        self.midi_thru = None
        self.stop_midi_output()
        self.player = None
        error = None
        try:
            self.host.preview.stop()
        except ValueError as exc:
            error = str(exc)
        if player.capture and (take := player.take()):
            self.notes = take
            self.status.setText(f"Recorded {len(take)} notes. Preview or use the take in Sound Designer.")
        else:
            self.status.setText("Instrument stopped")
        if error:
            self.status.setText(f"{self.status.text()} Audio device: {error}")
        self.refresh_controls()

    def select_profile(self, index):
        name = self.profiles.itemText(index)
        if name in PROFILES:
            self.build_parameters(VaultParameters(**PROFILES[name]))
            self.update_playing_sound()
            self.status.setText(f"Loaded {name}")
            self.profiles.setCurrentIndex(0)

    def refresh_bank(self):
        self.bank_list.clear()
        if not self.bank:
            item = QListWidgetItem("Synthesized calls")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.bank_list.addItem(item)
        for sample_id in self.bank:
            label = self.host.workstation.samples.label(sample_id)
            item = QListWidgetItem(label.rsplit("  ·  ", 1)[0])
            item.setToolTip(label)
            self.bank_list.addItem(item)
        self.remove_button.setEnabled(bool(self.bank))

    def add_samples(self, sample_ids):
        bank = tuple(dict.fromkeys((*self.bank, *sample_ids)))
        if len(bank) > MAX_CALL_SAMPLES:
            self.status.setText(f"The call bank holds up to {MAX_CALL_SAMPLES} recordings.")
            return
        self.bank = bank
        self.refresh_bank()
        self.update_playing_sound()
        self.status.setText(f"{len(self.bank)} recordings in the call bank")

    def add_library_sample(self):
        choice = self.host.sample_selection()
        if choice:
            self.add_samples([choice[0]])

    def remove_sample(self):
        index = self.bank_list.currentRow()
        if 0 <= index < len(self.bank):
            self.bank = self.bank[:index] + self.bank[index + 1:]
            self.refresh_bank()
            self.update_playing_sound()

    def import_bank(self):
        filenames, _ = QFileDialog.getOpenFileNames(self, "Import call recordings",
                                                    filter="Audio (*.wav *.aiff *.aif *.flac)")
        if not filenames:
            return
        if len(self.bank) + len(filenames) > MAX_CALL_SAMPLES:
            self.status.setText(f"The call bank holds up to {MAX_CALL_SAMPLES} recordings.")
            return

        def load(cancelled):
            imported = []
            for filename in filenames:
                check_cancelled(cancelled)
                imported.append(self.host.workstation.samples.import_file(Path(filename)))
            return imported

        self.run("Importing recordings…", load, self.add_samples)

    def make_sound(self):
        params = VaultParameters.model_validate({key: value for panel in self.parameter_panels
                                                 for key, value in panel.values().items()})
        seed = round(self.seed.value())
        same_recipe = self.original is not None and params == self.base_state[0]
        if same_recipe:
            sound = self.original.model_copy(deep=True)
        else:
            sound = self.generator.create(params)
            if self.original is not None:
                sound.name = self.original.name
                sound.category = self.original.category
        sound.seed = seed
        sound.vault_notes = self.notes
        if self.notes is not None:
            sound = with_vault_notes(sound, self.notes)
        elif same_recipe and self.original.vault_notes is not None:
            sound.duration = params.duration
        if same_recipe and self.bank == self.base_state[2]:
            return sound
        call = next((layer for layer in sound.layers if layer.kind == "ambient_calls"), None)
        if call is None and self.bank:
            call = self.generator.create(params).layers[-1]
            if len(sound.layers) == 16:
                raise ValueError("Free one layer before adding the call bank.")
            sound.layers.append(call)
        if call is not None:
            call.sample_id = self.bank[0] if len(self.bank) > MAX_CALL_SAMPLES else ""
            call.sample_pool = list(self.bank[-MAX_CALL_SAMPLES:])
        return sound

    def validated_sound(self):
        try:
            return self.make_sound()
        except ValueError as exc:
            self.status.setText(str(exc))
            return None

    def capture_a(self):
        if sound := self.validated_sound():
            self.comparison = sound
            self.status.setText("Captured A")
            self.refresh_controls()

    def preview_current(self):
        if sound := self.validated_sound():
            self.audition(sound, "current")

    def play_a(self):
        if self.comparison is not None:
            self.audition(self.comparison, "A")

    def audition(self, sound, label):
        self.stop()
        self.host.stop()
        def render(cancelled):
            settings = self.host.preview.arrangement_settings(self.settings)
            data = self.host.workstation.engine.render(sound, settings, cancelled)
            return data, waveform(data, settings.sample_rate), settings.sample_rate

        self.run(f"Rendering {label}…", render, partial(self.start_audio, label))

    def start_audio(self, label, result):
        data, trace, rate = result
        self.wave.display(trace, len(data) / rate)
        player = BufferPlayback(data, rate)
        try:
            self.host.preview.start_output(rate, data.shape[1], player.callback, player.mark_finished)
        except (OSError, RuntimeError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.preview_player = player
        self.preview_label = label
        self.playing = True
        self.timer.start(30)
        self.status.setText(f"Playing {label}")
        self.refresh_controls()

    def preview_finished(self):
        if self.preview_player is None or not self.preview_player.finished:
            return
        self.stop_preview()
        self.status.setText("Preview finished")
        self.refresh_controls()

    def stop_preview(self):
        self.audition_updates.cancel()
        self.host.preview.stop()
        self.timer.stop()
        self.preview_player = None
        self.playing = False

    @staticmethod
    def call_signature(sound):
        layer = next((layer for layer in sound.layers if layer.kind == "ambient_calls"), None)
        return sound.seed, layer

    def show_live_error(self, error):
        self.status.setText(error)

    def update_playing_sound(self):
        player = self.player
        preview = self.preview_player
        if player is None and (preview is None or self.preview_label != "current" or preview.finished):
            return
        try:
            sound = self.make_sound()
        except ValueError:
            return
        if player is not None:
            player.update_parameters(sound.vault_parameters)
            signature = self.call_signature(sound)
            if signature != self.call_snapshot:
                self.call_snapshot = signature

                def publish_calls(calls):
                    if self.player is player:
                        player.update_calls(calls)

                self.audition_updates.request(
                    lambda cancelled: prepare_calls(sound, player.rate, self.host.workstation.samples, cancelled),
                    publish_calls)
            return

        settings = self.settings.model_copy(update={"sample_rate": preview.rate, "channels": preview.audio.shape[1]})

        def render(cancelled):
            data = self.host.workstation.engine.render(sound, settings, cancelled)
            return data, waveform(data, preview.rate)

        def publish(result):
            if self.preview_player is preview and not preview.finished:
                data, trace = result
                preview.update(data)
                self.wave.display(trace, len(data) / preview.rate)

        self.audition_updates.request(render, publish)

    def run(self, status, operation, ready):
        if self.worker is not None:
            return
        self.cancelled = Event()
        self.worker = Worker(partial(operation, self.cancelled.is_set))
        self.worker.signals.result.connect(partial(self.finish_work, ready, None), Qt.ConnectionType.QueuedConnection)
        self.worker.signals.error.connect(partial(self.finish_work, ready), Qt.ConnectionType.QueuedConnection)
        self.status.setText(status)
        self.refresh_controls()
        self.host.pool.start(self.worker)

    def finish_work(self, ready, error=None, result=None):
        cancelled = self.cancelled.is_set()
        self.worker = self.cancelled = None
        self.refresh_controls()
        if self.closing:
            super().reject()
        elif cancelled:
            self.status.setText("Stopped")
        elif error is not None:
            self.status.setText(error)
        else:
            ready(result)

    def refresh_controls(self):
        busy = self.worker is not None
        live = self.player is not None
        sending = self.midi_started is not None
        self.controls.setEnabled(not busy)
        for control in (*self.parameter_panels, self.profiles, self.seed, self.seed_button):
            control.setEnabled(not busy and not sending)
        for control in (self.bank_controls, self.midi_settings_button, self.record,
                        self.preview_button, self.capture_button, self.apply_button):
            control.setEnabled(not busy and not live and not sending)
        self.live_button.setText("Stop Playing" if live else "Start Playing")
        self.live_button.setEnabled(not busy and not sending)
        self.keys.setEnabled(live)
        self.play_a_button.setEnabled(not busy and not live and not sending and self.comparison is not None)
        self.stop_button.setEnabled(busy or self.playing or live or sending)
        self.refresh_take()

    def stop(self):
        if self.cancelled is not None:
            self.cancelled.set()
            self.status.setText("Stopping…")
        elif self.player is not None:
            self.stop_live()
        elif self.midi_started is not None:
            self.stop_midi_output()
            self.status.setText("MIDI take stopped")
        elif self.playing:
            self.stop_preview()
            self.status.setText("Stopped")
        self.refresh_controls()

    def apply(self):
        if self.worker is None and (sound := self.validated_sound()):
            self.result_sound = sound
            self.stop()
            self.accept()

    def reject(self):
        self.stop()
        if self.worker is not None:
            self.closing = True
        else:
            super().reject()
