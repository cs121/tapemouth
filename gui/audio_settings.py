"""Desktop audio configuration, shared by Tracks and the Sound Designer."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSpinBox, QWidget)

from audio.calibration import measure
from audio.devices import AudioSettings, devices, split_label
from audio.engine_process import shared


class AudioDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.preview = window.preview
        prefs = self.preview.settings
        self.setWindowTitle("Audio")
        self.setMinimumWidth(480)
        self.setStyleSheet('QLabel { background: transparent; }')
        form = QFormLayout(self)
        self.output = QComboBox()
        self.output.addItem("System default", "")
        for label in devices("output"):
            self.output.addItem(label, label)
        selected = self.output.findData(prefs.output)
        self.output.setCurrentIndex(max(0, selected))
        form.addRow("Output device", self.output)
        self.pair = QComboBox()
        self.panel_button = QPushButton("Control Panel…")
        self.panel_button.setToolTip("Open the settings of the driver, for example its buffer size")
        self.panel_button.clicked.connect(self.open_control_panel)
        self.asio = QWidget()
        row = QHBoxLayout(self.asio)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.pair, 1)
        row.addWidget(self.panel_button)
        form.addRow("Outputs", self.asio)
        self.form = form
        self.driver = QLabel()
        form.addRow(self.driver)
        if selected < 0:
            form.addRow(QLabel("Previous output unavailable. Apply to switch devices."))
        self.hardware = QComboBox()
        self.hardware.addItem("Off", "")
        for label in devices("input"):
            self.hardware.addItem(label, label)
        if prefs.hardware_input and self.hardware.findData(prefs.hardware_input) < 0:
            self.hardware.addItem(f"{prefs.hardware_input} (unavailable)", prefs.hardware_input)
        self.hardware.setCurrentIndex(self.hardware.findData(prefs.hardware_input))
        self.hardware.setToolTip("Input that Hardware Inserts come back on. It stays open together with all outputs.")
        form.addRow("Hardware inserts", self.hardware)
        self.block = QComboBox()
        self.block.addItem("Driver default", 0)
        for size in (32, 64, 128, 256, 512, 1024, 2048):
            self.block.addItem(f"{size} samples  ·  {size / 48:.1f} ms at 48 kHz", size)
        self.block.setCurrentIndex(self.block.findData(prefs.blocksize))
        form.addRow("I/O buffer", self.block)
        self.offset = QSpinBox()
        self.offset.setRange(-48000, 48000)
        self.offset.setSuffix(" samples")
        self.offset.setValue(prefs.offset)
        row = QHBoxLayout()
        row.addWidget(self.offset, 1)
        self.measure_button = QPushButton("Measure…")
        self.measure_button.setToolTip("Play clicks, record them and work out the correction")
        self.measure_button.clicked.connect(self.measure)
        row.addWidget(self.measure_button)
        form.addRow("Recording correction", row)
        hint = QLabel("Positive values move the recorded audio earlier. Choose inputs and headphone "
                      "monitoring in the Recording Panel (Alt+R). Applying changes stops playback and disarms inputs.")
        hint.setWordWrap(True)
        form.addRow(hint)
        self.result = QLabel()
        form.addRow(self.result)
        self.activity = QLabel()
        form.addRow(self.activity)
        self.show_driver(prefs.first_output)
        self.output.currentIndexChanged.connect(lambda: self.show_driver(0))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(400)
        self.finished.connect(self.timer.stop)
        self.refresh()
        self.buttons = buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def show_driver(self, first):
        """Output pairs come from the driver of the chosen interface. A plain stereo output needs no choice."""
        self.pair.clear()
        label, info = self.output.currentData(), {}
        if label:
            try:
                info = shared().describe(*split_label(label))
            except (OSError, ValueError) as exc:
                self.driver.setText(str(exc))
        names = info.get("channels", [])
        for left in range(0, len(names) - 1, 2):
            self.pair.addItem(f"{left + 1}–{left + 2}  ·  {names[left]} / {names[left + 1]}", left)
        self.pair.setCurrentIndex(max(0, self.pair.findData(first)))
        self.panel_button.setVisible(info.get("panel", False))
        self.form.setRowVisible(self.asio, len(names) > 2 or info.get("panel", False))
        self.form.setRowVisible(self.driver, bool(label) and not info)

    def release_device(self):
        self.window.stop()
        self.window.arrangement.recording_panel.disarm()
        self.preview.close()

    def open_control_panel(self):
        self.release_device()
        try:
            shared().describe(*split_label(self.output.currentData()), panel=True)
        except (OSError, ValueError) as exc:
            self.window.fail(str(exc))
            return
        self.show_driver(self.pair.currentData() or 0)

    def measure(self):
        """Measure with the settings shown here and the input chosen in the Recording Panel."""
        panel = self.window.arrangement.recording_panel
        if not panel.devices.count():
            panel.refresh_devices()
        if panel.devices.currentData() is None or panel.channels.currentData() is None:
            self.window.fail("Choose an input in the Recording Panel (Alt+R) first.")
            return
        name = panel.devices.currentText()
        answer = QMessageBox.question(self, "Measure recording correction", (
            f"This plays clicks for about 15 seconds and records them with\n{name}.\n\n"
            "Use a moderate speaker level and keep the room quiet. With headphones, hold them against the "
            "microphone. The recording is deleted afterwards."),
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Ok:
            return
        settings = self.settings()
        self.release_device()
        source, channels = panel.devices.currentData(), panel.channels.currentData()

        def operation():
            try:
                return measure(settings, source, channels)
            except (OSError, ValueError) as exc:
                return str(exc)

        self.measuring(True)
        self.window.start("Measuring the recording correction…", operation, self.measured)

    def measuring(self, busy):
        for widget in (self.measure_button, self.buttons, self.output, self.asio, self.hardware, self.block, self.offset):
            widget.setEnabled(not busy)
        self.measure_button.setText("Measuring…" if busy else "Measure…")

    def measured(self, result):
        self.measuring(False)
        if isinstance(result, str):
            self.window.fail(result)
            return
        correction, spread = result
        self.offset.setValue(correction)
        self.result.setText(f"Measured {correction} samples, runs differ by {spread * 1000:.1f} ms. "
                            "Press OK to keep it.")

    def reject(self):
        if self.measure_button.isEnabled():
            super().reject()

    def refresh(self):
        device, playback = self.preview.device, self.preview.playback
        if device is None:
            self.activity.setText("The output is closed.")
            return
        text = f"{device['name']}   ·   {device['rate']:g} Hz   ·   {device['buffer']} samples"
        text += f"   ·   {1000 * self.preview.latency():.1f} ms"
        if playback is not None and (reading := playback.session.reading()) is not None:
            text += f"   ·   Load {reading['load']:.0%}"
        self.activity.setText(f"{text}\nDropouts  {self.preview.underruns}")

    def settings(self):
        return AudioSettings(output=self.output.currentData(), blocksize=self.block.currentData(),
                             offset=self.offset.value(), first_output=self.pair.currentData() or 0,
                             hardware_input=self.hardware.currentData())


def configure_audio(window):
    if window.arrangement.recording:
        return
    try:
        dialog = AudioDialog(window)
        if dialog.exec():
            prefs = dialog.settings()
            prefs.output_id()
            window.stop()
            window.arrangement.recording_panel.disarm()
            window.preview.close()
            prefs.save(window.workstation.root)
            window.preview.settings = prefs
            window.statusBar().showMessage("Audio settings saved")
    except (OSError, ValueError) as exc:
        window.fail(str(exc))
