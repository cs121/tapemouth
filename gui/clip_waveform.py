from io import BytesIO
from time import monotonic

import numpy as np
import soundfile as sf
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QPushButton, QScrollBar, QSizePolicy, QSpinBox,
    QToolButton, QVBoxLayout,
)

from audio.renderer import export_wav
from audio.flex_time import warp
from audio.region_stretch import method
from audio.samples.performance_edit import render_loop
from audio.samples.waveform_edit import apply_sample_edits, nearby_zero_crossing, reduce_noise
from gui.arrangement_timeline import clip_peaks
from gui.performance_tools import AutoSliceDialog, LoopEditorDialog
from gui.waveform_canvas import WaveformCanvas
from models.arrangement import MAX_CLIPS, MAX_SAMPLE_EDITS, MAX_START_BEAT, SampleEdit
from models.layer import EuclideanRhythm
from models.slice_kit import SliceKit


class ClipWaveformEditor(QFrame):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setObjectName("ClipWaveformEditor")
        self.setMinimumHeight(190)
        self.loaded = None
        self.original = None
        self.source_key = None
        self.clip = None
        self.preview = None
        self.noise_profile = None
        self.noise_db = 12.0
        self.rate = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        toolbar = QHBoxLayout()
        self.title = QLabel("Waveform Editor")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(self.title, 1)
        self.audition = QPushButton("Audition")
        self.audition.setToolTip("Play the edited source selection before the clip fades and track effects.")
        self.audition.clicked.connect(self.audition_selection)
        toolbar.addWidget(self.audition)
        self.actions = [self.audition]
        for label, action, tip in (
            ("Zero Crossing", self.align_crossings, "Move both boundaries to nearby zero crossings."),
            ("Trim", self.trim, "Keep the selection at its current project position."),
            ("Silence", lambda: self.process("silence"), "Mute the selected source samples."),
            ("Reverse", lambda: self.process("reverse"), "Reverse the selected source samples."),
            ("Normalize", lambda: self.process("normalize"), "Set the selection's peak to −1 dBFS."),
        ):
            action_button = QPushButton(label)
            action_button.clicked.connect(action)
            action_button.setToolTip(tip)
            toolbar.addWidget(action_button)
            self.actions.append(action_button)
        noise = QToolButton()
        noise.setText("Noise Reduction")
        noise.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(noise)
        menu.addAction("Use Selection as Noise Profile", self.learn_noise)
        self.noise_amount = menu.addAction("Amount…", self.set_noise_amount)
        self.noise_preview = menu.addAction("Preview Reduction", self.preview_noise)
        self.noise_apply = menu.addAction("Apply to Selection", self.apply_noise)
        menu.aboutToShow.connect(self.refresh_noise_menu)
        noise.setMenu(menu)
        toolbar.addWidget(noise)
        self.actions.append(noise)
        tools = QToolButton()
        tools.setText("Slice / Loop")
        tools.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        performance = QMenu(tools)
        performance.addAction("Auto Slice…", self.open_auto_slice)
        performance.addAction("Loop Editor…", self.open_loop_editor)
        tools.setMenu(performance)
        toolbar.addWidget(tools)
        self.actions.append(tools)
        self.sample_edits = self.actions[3:]
        close = QPushButton("Close")
        close.clicked.connect(self.view.close_waveform)
        toolbar.addWidget(close)
        layout.addLayout(toolbar)

        self.canvas = WaveformCanvas()
        self.canvas.selected.connect(self.set_selection)
        self.canvas.zoomed.connect(self.zoom)
        layout.addWidget(self.canvas, 1)
        self.scrollbar = QScrollBar(Qt.Orientation.Horizontal)
        self.scrollbar.valueChanged.connect(self.scroll_to)
        layout.addWidget(self.scrollbar)

        controls = QHBoxLayout()
        self.start, self.end = QSpinBox(), QSpinBox()
        for label, field in (("Start sample", self.start), ("End boundary", self.end)):
            field.setKeyboardTracking(False)
            field.setAccessibleName(label)
            controls.addWidget(QLabel(label))
            controls.addWidget(field)
        self.start.valueChanged.connect(lambda first: self.set_selection(first, max(self.end.value(), first + 1)))
        self.end.valueChanged.connect(lambda last: self.set_selection(min(self.start.value(), last - 1), last))
        self.info = QLabel()
        controls.addWidget(self.info)
        controls.addStretch()
        for label, action in (("Zoom In", lambda: self.zoom(0.5, self.selection_center())),
                              ("Zoom Out", lambda: self.zoom(2, self.selection_center())),
                              ("Fit Selection", lambda: self.set_view(*self.canvas.selection)),
                              ("Fit Clip", lambda: self.set_view(*self.canvas.bounds))):
            control = QPushButton(label)
            control.clicked.connect(action)
            controls.addWidget(control)
            self.actions.append(control)
        layout.addLayout(controls)
        self.set_clip(None)

    def set_clip(self, clip):
        self.clip = clip
        if clip is None:
            self.title.setText("Select a region to edit its waveform.")
            self.info.clear()
            self.loaded = self.original = self.source_key = self.canvas.data = None
            self.noise_profile = None
            self.canvas.bounds = self.canvas.view = self.canvas.selection = (0, 0)
            self.canvas.invalidate()
            self.set_available(False)
            return
        self.title.setText(f"Waveform · {clip.name}")
        same_source = clip.sample_id == self.loaded
        try:
            if not same_source:
                self.original, self.rate = self.view.window.workstation.samples.load_arrangement(clip.sample_id)
                self.loaded = clip.sample_id
                self.noise_profile = None
            changed = clip.source_key != self.source_key or self.canvas.data is None
            if changed:
                data = apply_sample_edits(self.original, clip.sample_edits)
                self.canvas.data = warp(data, clip.flex_time, self.rate, method(clip, data, self.rate) if clip.flex_time else "")
                self.source_key = clip.source_key
        except (OSError, RuntimeError, ValueError) as exc:
            self.set_clip(None)
            self.title.setText(str(exc))
            return
        first = min(len(self.original) - 1, round(clip.source_start * self.rate))
        last = max(first + 1, min(len(self.original), round(clip.end * self.rate)))
        bounds = (first, last)
        if not same_source or bounds != self.canvas.bounds:
            self.canvas.bounds = bounds
            self.set_view(*bounds)
            self.set_selection(*bounds)
        elif changed:
            self.canvas.invalidate()
        self.set_available(True)

    def refresh_audio(self, clip, processed):
        self.source_key = clip.source_key
        self.canvas.data = processed
        self.canvas.invalidate()

    def set_available(self, available):
        for control in self.actions + [self.start, self.end, self.scrollbar]:
            control.setEnabled(available)
        if available and self.clip.flex_time:
            # Waveform edits count samples of the recording, not of the stretched audio shown here.
            self.title.setText(f"{self.title.text()} · Flex Time, bounce in place to edit samples")
            for control in self.sample_edits:
                control.setEnabled(False)

    def set_selection(self, first, last):
        lower, upper = self.canvas.bounds
        first = max(lower, min(first, upper - 1))
        last = min(upper, max(last, first + 1))
        self.canvas.selection = first, last
        with QSignalBlocker(self.start), QSignalBlocker(self.end):
            self.start.setRange(lower, upper - 1)
            self.end.setRange(lower + 1, upper)
            self.start.setValue(first)
            self.end.setValue(last)
        self.info.setText(f"{last - first:,} samples  /  {(last - first) * 1000 / self.rate:.3f} ms")
        self.canvas.update()

    def set_view(self, first, last):
        lower, upper = self.canvas.bounds
        width = min(upper - lower, max(1, last - first))
        first = max(lower, min(first, upper - width))
        self.canvas.view = (first, first + width)
        with QSignalBlocker(self.scrollbar):
            self.scrollbar.setRange(lower, upper - width)
            self.scrollbar.setPageStep(width)
            self.scrollbar.setValue(first)
        self.canvas.invalidate()

    def scroll_to(self, first):
        left, right = self.canvas.view
        self.set_view(first, first + right - left)

    def selection_center(self):
        return sum(self.canvas.selection) // 2

    def zoom(self, factor, center):
        first, last = self.canvas.view
        length = last - first
        width = max(1, round(length * factor))
        center = max(first, min(last, center))
        start = round(center - (center - first) * width / max(1, length))
        self.set_view(start, start + width)

    def align_crossings(self):
        data = self.canvas.data
        first, last = self.canvas.selection
        lower, upper = self.canvas.bounds
        radius = max(1, round(self.rate * 0.005))
        first = nearby_zero_crossing(data, first, lower, last - 1, radius)
        last = nearby_zero_crossing(data, last, first + 1, upper, radius)
        self.set_selection(first, last)
        left, right = self.canvas.view
        if first < left or last > right:
            self.set_view(min(left, first), max(right, last))

    def trim(self):
        if self.clip is None or self.canvas.selection == self.canvas.bounds:
            return
        try:
            clip = self.crop_region(*self.canvas.selection)
        except ValueError as exc:
            self.view.window.fail(str(exc))
            return
        self.view.edit_clip(*self.view.selection, clip)

    def crop_region(self, first, last):
        lower, upper = self.canvas.bounds
        start = self.clip.source_start if first == lower else first / self.rate
        end = self.clip.end if last == upper else last / self.rate
        beat = self.view.model.clock.advance(self.clip.beat, start - self.clip.source_start)
        if beat > MAX_START_BEAT:
            raise ValueError("The region would start beyond the arrangement's start range.")
        return self.clip.cropped(start, end, max(0, beat))

    def open_auto_slice(self):
        if self.clip is None:
            return
        first, last = self.canvas.selection
        lower, upper = self.canvas.bounds
        capacity = MAX_CLIPS - len(self.view.track().clips) + 1 - (first > lower) - (last < upper)
        dialog = AutoSliceDialog(self, max(0, capacity))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.to_sampler:
                self.send_slices(dialog.selected_ranges())
            else:
                self.apply_slices(dialog.bounds, dialog.selected_ranges())
        dialog.deleteLater()

    def send_slices(self, ranges):
        host = self.view.window
        kit = SliceKit(name=self.clip.name[:80], bpm=self.view.model.clock.bpm_at(self.clip.beat))
        audio, rate = self.canvas.data, self.rate

        def prepare():
            for index, (pad, (first, last)) in enumerate(zip(kit.pads, ranges, strict=False)):
                if last - first > 30 * rate:
                    raise ValueError("A sampler slice must be at most 30 seconds.")
                buffer = BytesIO()
                sf.write(buffer, audio[first:last], rate, format="WAV", subtype="PCM_24")
                pad.samples.append(host.workstation.samples.import_bytes(buffer.getvalue(), f"{kit.name} {index + 1:02}"))
                pad.rhythm = EuclideanRhythm(steps=16, hits=1, rotation=index)
            return kit

        host.start("Preparing sampler pads…", prepare, host.open_slice_sampler)

    def apply_slices(self, bounds, ranges):
        if self.clip is None or not ranges:
            return
        lo, hi = self.canvas.bounds
        first, last = bounds
        try:
            pieces = [self.crop_region(lo, first)] if first > lo else []
            first_slice = len(pieces)
            for ordinal, (start, end) in enumerate(ranges, 1):
                clip = self.crop_region(start, end)
                pieces.append(clip.model_copy(update={"name": f"{self.clip.name[:95]} {ordinal:02}"}))
            if last < hi:
                pieces.append(self.crop_region(last, hi))
        except ValueError as exc:
            self.view.window.fail(str(exc))
            return
        self.view.replace_with_slices(*self.view.selection, pieces, first_slice)

    def open_loop_editor(self):
        if self.clip is None:
            return
        dialog = LoopEditorDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.store_loop(dialog.result_loop, dialog.export_path)
        dialog.deleteLater()

    def store_loop(self, loop, path=None):
        clip = self.clip.model_copy(update={"loop": loop})
        data = self.canvas.data
        self.view.edit_clip(*self.view.selection, clip)
        if path is not None:
            def write(_model, settings):
                export_wav(path, render_loop(data, loop, settings), settings)
            self.view.run_render("Exporting loop WAV…", write,
                                 lambda _: self.view.window.statusBar().showMessage(f"Exported {path}"))

    def process(self, kind):
        if self.clip is None:
            return
        if len(self.clip.sample_edits) >= MAX_SAMPLE_EDITS:
            self.view.window.fail(f"A region can hold up to {MAX_SAMPLE_EDITS} waveform edits.")
            return
        first, last = self.canvas.selection
        edit = SampleEdit(kind=kind, start=first, end=last)
        edited = self.clip.model_copy(update={"sample_edits": [*self.clip.sample_edits, edit]})
        processed = apply_sample_edits(self.canvas.data, [edit])
        self.view.edit_clip(*self.view.selection, edited, peaks=clip_peaks(processed), processed=processed)

    def refresh_noise_menu(self):
        available = self.clip is not None and self.noise_profile is not None
        self.noise_amount.setText(f"Amount… ({self.noise_db:g} dB)")
        self.noise_preview.setEnabled(available)
        self.noise_apply.setEnabled(available)

    def learn_noise(self):
        first, last = self.canvas.selection
        if not self.rate * 0.05 <= last - first <= self.rate * 10:
            self.view.window.fail("Select 50 milliseconds to 10 seconds of background noise.")
            return
        self.noise_profile = first, last
        self.view.window.statusBar().showMessage(f"Noise profile set · {(last - first) / self.rate:.3f} s")

    def set_noise_amount(self):
        amount, ok = QInputDialog.getDouble(self, "Noise reduction", "Maximum reduction (dB)",
                                            self.noise_db, 3, 30, 1)
        if ok:
            self.noise_db = amount

    def preview_noise(self):
        if self.noise_profile is None:
            return
        first, last = self.canvas.selection
        start, end = self.noise_profile
        rate, amount, data = self.rate, self.noise_db, self.canvas.data
        last = min(last, first + rate * 8)
        self.view.window.stop()

        def preview():
            cleaned = reduce_noise(data[first:last], data[start:end], amount)
            started = self.view.window.play_audio(np.clip(cleaned, -1, 1), rate)
            return started, first, last, rate

        def started(result):
            self.begin_preview(result)
            self.view.window.statusBar().showMessage("Previewing noise reduction")

        self.view.window.start("Preparing noise reduction preview…", preview, started)

    def apply_noise(self):
        if self.noise_profile is None or self.clip is None:
            return
        if len(self.clip.sample_edits) >= MAX_SAMPLE_EDITS:
            self.view.window.fail(f"A region can hold up to {MAX_SAMPLE_EDITS} waveform edits.")
            return
        first, last = self.canvas.selection
        start, end = self.noise_profile
        edit = SampleEdit(kind="denoise", start=first, end=last, profile_start=start,
                          profile_end=end, reduction_db=self.noise_db)
        position = self.view.selection
        clip = self.clip.model_copy(update={"sample_edits": [*self.clip.sample_edits, edit]})
        data = self.canvas.data
        self.view.window.stop()

        def clean():
            processed = apply_sample_edits(data, [edit])
            return processed, clip_peaks(processed)

        def applied(result):
            processed, peaks = result
            self.view.edit_clip(*position, clip, peaks=peaks, processed=processed)
            self.view.window.statusBar().showMessage("Noise reduction added to region")

        self.view.window.start("Reducing noise…", clean, applied)

    def audition_selection(self):
        if self.preview is not None:
            self.view.window.stop()
            return
        first, last = self.canvas.selection
        rate = self.rate
        audio = np.clip(self.canvas.data[first:last], -1, 1)
        self.view.window.stop()

        def play():
            return self.view.window.play_audio(audio, rate), first, last, rate

        self.view.window.start("Opening waveform audition…", play, self.begin_preview)

    def begin_preview(self, preview):
        self.preview = preview
        self.audition.setText("Stop Audition")
        self.view.window.statusBar().showMessage("Auditioning waveform selection")

    def tick(self):
        if self.preview is None:
            return
        started, first, last, rate = self.preview
        frame = first + int((monotonic() - started) * rate)
        if frame >= last:
            self.stop()
            self.view.window.statusBar().showMessage("Audition finished")
        else:
            self.canvas.playhead = frame
            self.canvas.update()

    def stop(self):
        self.preview = None
        self.canvas.playhead = None
        self.audition.setText("Audition")
        self.canvas.update()
