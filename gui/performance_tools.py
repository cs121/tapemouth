from pathlib import Path

import numpy as np
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLabel, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from audio.samples.performance_edit import loop_cycle, loop_seam, transient_slices
from audio.samples.waveform_edit import nearby_zero_crossing
from gui.waveform_canvas import WaveformCanvas
from models.arrangement import ClipLoop
from models.slice_kit import PAD_COUNT


class AudioToolDialog(QDialog):
    def __init__(self, editor, title):
        super().__init__(editor)
        self.setWindowTitle(title)
        self.resize(760, 490)
        self.window = editor.view.window
        self.data = editor.canvas.data
        self.rate = editor.rate
        self.previewing = False
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.finished.connect(self.stop_preview)

    def play_preview(self, audio, loop=False):
        self.window.stop()
        try:
            peak = float(np.max(np.abs(audio)))
            self.window.play_audio(audio / peak if peak > 1 else audio, self.rate, loop=loop)
        except (OSError, RuntimeError, ValueError) as exc:
            self.message.setText(str(exc))
            self.previewing = False
            return False
        self.previewing = True
        return True

    def stop_preview(self):
        if self.previewing:
            self.window.preview.stop()
            self.previewing = False


class AutoSliceDialog(AudioToolDialog):
    def __init__(self, editor, capacity):
        super().__init__(editor, "Auto Slice")
        self.capacity = capacity
        self.to_sampler = False
        self.bounds = editor.canvas.selection
        self.proposals = []
        self.current_analysis = False
        self.truncated = False
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.settings = []
        for label, low, high, value, suffix in (
            ("Threshold below peak", 6, 60, 26, " dB"),
            ("Pre-roll", 0, 500, 15, " ms"),
            ("Post-roll", 0, 2000, 85, " ms"),
            ("Min. separation", 10, 2000, 85, " ms"),
        ):
            group = QVBoxLayout()
            group.addWidget(QLabel(label))
            field = QSpinBox()
            field.setAccessibleName(label)
            field.setRange(low, high)
            field.setValue(value)
            field.setSuffix(suffix)
            field.setKeyboardTracking(False)
            field.valueChanged.connect(self.mark_dirty)
            group.addWidget(field)
            controls.addLayout(group)
            self.settings.append(field)
        layout.addLayout(controls)
        self.wave = WaveformCanvas()
        self.wave.data = self.data
        self.wave.bounds = self.wave.view = self.bounds
        self.wave.setToolTip("Highlighted ranges are checked slices. Vertical lines mark detected onsets.")
        layout.addWidget(self.wave)
        self.rows = QTableWidget(0, 4)
        self.rows.setHorizontalHeaderLabels(("Keep", "Source start (s)", "Source end (s)", "Length (s)"))
        self.rows.verticalHeader().hide()
        self.rows.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.rows.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.rows.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.rows.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.rows.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.rows.itemChanged.connect(self.update_rows)
        self.rows.itemSelectionChanged.connect(self.update_rows)
        layout.addWidget(self.rows, 1)
        commands = QHBoxLayout()
        analyze = QPushButton("Analyze")
        analyze.clicked.connect(self.analyze)
        commands.addWidget(analyze)
        for label, checked in (("Check All", True), ("Uncheck All", False)):
            button = QPushButton(label)
            button.clicked.connect(lambda _pressed, state=checked: self.check_all(state))
            commands.addWidget(button)
        self.audition = QPushButton("Audition Row")
        self.audition.clicked.connect(self.audition_row)
        commands.addWidget(self.audition)
        commands.addStretch()
        self.create_button = QPushButton("Create Slices")
        self.create_button.setProperty("primary", True)
        self.create_button.clicked.connect(self.accept)
        commands.addWidget(self.create_button)
        self.sampler_button = QPushButton("Send to Sampler")
        self.sampler_button.clicked.connect(self.send_to_sampler)
        commands.addWidget(self.sampler_button)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        commands.addWidget(cancel)
        layout.addLayout(commands)
        layout.addWidget(self.message)
        self.analyze()

    def analyze(self):
        self.stop_preview()
        offset, end = self.bounds
        detected = transient_slices(self.data[offset:end], self.rate, *(field.value() for field in self.settings))
        self.truncated = len(detected) > 256
        self.proposals = [(first + offset, last + offset, attack + offset) for first, last, attack in detected[:256]]
        self.current_analysis = True
        with QSignalBlocker(self.rows):
            self.rows.setRowCount(len(self.proposals))
            for row, (first, last, _) in enumerate(self.proposals):
                item = QTableWidgetItem()
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                self.rows.setItem(row, 0, item)
                for column, time in enumerate((first, last, last - first), 1):
                    self.rows.setItem(row, column, QTableWidgetItem(f"{time / self.rate:.3f}"))
            if self.proposals:
                self.rows.selectRow(0)
        self.update_rows()

    def mark_dirty(self):
        self.current_analysis = False
        self.update_rows()

    def selected_ranges(self):
        return [(first, last) for row, (first, last, _) in enumerate(self.proposals)
                if self.rows.item(row, 0).checkState() == Qt.CheckState.Checked]

    def check_all(self, checked):
        with QSignalBlocker(self.rows):
            for row in range(len(self.proposals)):
                self.rows.item(row, 0).setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self.update_rows()

    def update_rows(self):
        chosen = self.selected_ranges()
        row = self.rows.currentRow()
        self.wave.ranges = chosen
        self.wave.markers = [attack for _, _, attack in self.proposals]
        self.wave.selection = self.proposals[row][:2] if 0 <= row < len(self.proposals) else (0, 0)
        self.wave.update()
        self.audition.setEnabled(0 <= row < len(self.proposals))
        self.create_button.setEnabled(self.current_analysis and not self.truncated and 0 < len(chosen) <= self.capacity)
        self.sampler_button.setEnabled(self.current_analysis and not self.truncated and 0 < len(chosen) <= PAD_COUNT)
        if not self.current_analysis:
            self.message.setText("Analyze again to update the suggestions.")
        elif self.truncated:
            self.message.setText("More than 256 onsets detected. Select a shorter range in the waveform editor.")
        elif not self.proposals:
            self.message.setText("No onsets found in the selected audio.")
        elif len(chosen) > self.capacity:
            self.message.setText(f"{len(chosen)} checked. This track has room for {self.capacity} slices.")
        else:
            self.message.setText(f"{len(chosen)} of {len(self.proposals)} checked. Checked slices replace the scanned range.")

    def audition_row(self):
        row = self.rows.currentRow()
        if 0 <= row < len(self.proposals):
            first, last, _ = self.proposals[row]
            self.play_preview(self.data[first:last])

    def send_to_sampler(self):
        self.to_sampler = True
        self.accept()


class LoopEditorDialog(AudioToolDialog):
    def __init__(self, editor):
        super().__init__(editor, "Loop Editor")
        self.bounds = editor.canvas.bounds
        self.result_loop = None
        self.export_path = None
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.start, self.end = QSpinBox(), QSpinBox()
        self.overlap = QDoubleSpinBox()
        self.overlap.setDecimals(3)
        self.overlap.setSuffix(" ms")
        self.overlap.setSingleStep(5)
        for label, control in (("Start sample", self.start), ("End boundary", self.end),
                               ("Crossfade", self.overlap)):
            controls.addWidget(QLabel(label))
            control.setAccessibleName(label)
            control.setKeyboardTracking(False)
            controls.addWidget(control)
        controls.addStretch()
        self.zero = QPushButton("Zero Crossing")
        self.zero.clicked.connect(self.align_crossings)
        controls.addWidget(self.zero)
        layout.addLayout(controls)
        self.wave = WaveformCanvas()
        self.wave.data = self.data
        self.wave.bounds = self.wave.view = self.bounds
        self.wave.selected.connect(self.set_range)
        self.wave.zoomed.connect(self.zoom_view)
        layout.addWidget(self.wave, 1)
        layout.addWidget(QLabel("Loop seam · end → start"))
        self.seam = WaveformCanvas()
        self.seam.setToolTip("The line shows the wrap point of the rendered loop.")
        layout.addWidget(self.seam, 1)
        commands = QHBoxLayout()
        self.preview = QPushButton("Preview Loop")
        self.preview.clicked.connect(self.preview_loop)
        commands.addWidget(self.preview)
        fit = QPushButton("Fit Clip")
        fit.clicked.connect(self.fit_clip)
        commands.addWidget(fit)
        export = QPushButton("Export Loop WAV…")
        export.clicked.connect(self.choose_export)
        commands.addWidget(export)
        commands.addStretch()
        if editor.clip.loop is not None:
            clear = QPushButton("Clear Saved Loop")
            clear.clicked.connect(self.accept)
            commands.addWidget(clear)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Save Loop")
        buttons.accepted.connect(self.store)
        buttons.rejected.connect(self.reject)
        commands.addWidget(buttons)
        layout.addLayout(commands)
        layout.addWidget(self.message)
        self.start.valueChanged.connect(lambda first: self.set_range(first, max(self.end.value(), first + 1)))
        self.end.valueChanged.connect(lambda last: self.set_range(min(self.start.value(), last - 1), last))
        self.overlap.valueChanged.connect(self.update_seam)
        initial = editor.clip.loop
        if initial is not None and initial.sample_rate == self.rate:
            self.set_range(initial.start, initial.end)
            self.overlap.setValue(initial.crossfade_frames * 1000 / self.rate)
        else:
            self.set_range(*editor.canvas.selection)
            self.overlap.setValue(30)

    def set_range(self, first, last):
        lo, hi = self.bounds
        first = max(lo, min(hi - 1, first))
        last = max(first + 1, min(hi, last))
        with QSignalBlocker(self.start), QSignalBlocker(self.end), QSignalBlocker(self.overlap):
            self.start.setRange(lo, hi - 1)
            self.end.setRange(lo + 1, hi)
            self.start.setValue(first)
            self.end.setValue(last)
            self.overlap.setRange(0, min(2000, ((last - first - 1) // 2) * 1000 / self.rate))
        self.wave.selection = first, last
        self.wave.update()
        self.update_seam()

    def loop_spec(self):
        first, last = self.start.value(), self.end.value()
        overlap = min((last - first - 1) // 2, round(self.overlap.value() * self.rate / 1000))
        return ClipLoop(sample_rate=self.rate, start=first, end=last, crossfade_frames=overlap)

    def update_seam(self):
        self.stop_preview()
        self.preview.setText("Preview Loop")
        loop = self.loop_spec()
        self.seam.data, boundary = loop_seam(self.data, loop, max(1, round(self.rate * 0.08)))
        self.seam.bounds = self.seam.view = 0, len(self.seam.data)
        self.seam.markers = [boundary]
        self.seam.invalidate()
        length = loop.end - loop.start - loop.crossfade_frames
        self.message.setText(f"Cycle length {length / self.rate:.3f} s  ·  {length:,} samples")

    def align_crossings(self):
        lo, hi = self.bounds
        first, last = self.start.value(), self.end.value()
        radius = max(1, round(self.rate * 0.005))
        first = nearby_zero_crossing(self.data, first, lo, last - 1, radius)
        last = nearby_zero_crossing(self.data, last, first + 1, hi, radius)
        self.set_range(first, last)

    def zoom_view(self, factor, center):
        lo, hi = self.bounds
        left, right = self.wave.view
        width = max(1, min(hi - lo, round((right - left) * factor)))
        left = max(lo, min(hi - width, round(center - (center - left) * factor)))
        self.wave.view = left, left + width
        self.wave.invalidate()

    def fit_clip(self):
        self.wave.view = self.bounds
        self.wave.invalidate()

    def preview_loop(self):
        if self.previewing:
            self.stop_preview()
            self.preview.setText("Preview Loop")
        elif self.play_preview(loop_cycle(self.data, self.loop_spec()), loop=True):
            self.preview.setText("Stop Loop")

    def store(self):
        self.result_loop = self.loop_spec()
        self.accept()

    def choose_export(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Export loop WAV", "Loop.wav", "WAV (*.wav)")
        if filename:
            path = Path(filename)
            self.export_path = path if path.suffix else path.with_suffix(".wav")
            self.store()
