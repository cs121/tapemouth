"""Flex Time window: transient markers over the waveform, moved by hand or quantized."""

import numpy as np
from PySide6.QtCore import QLineF, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSlider, QWidget

from audio.flex_time import CLOSEST, LEAD, anchors, detect_markers, quantize_markers, warp
from audio.region_stretch import method
from audio.samples.waveform_edit import apply_sample_edits
from gui.studio_dialogs import StudioDialog, choice, row, spin
from models.arrangement import QUANTIZE_STEPS, FlexMarker

HANDLE = 16


def prepare_flex(view, clip):
    data, rate = view.window.workstation.samples.load_arrangement(clip.sample_id)
    data = apply_sample_edits(data, clip.sample_edits)
    return clip, data, rate, list(clip.flex_time) or detect_markers(data, rate)


class FlexCanvas(QWidget):
    """Drag a marker to move its transient. Double-click adds or removes one."""

    changed = Signal()

    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.setMinimumHeight(210)
        self.setMouseTracking(True)
        self.drag = None

    @property
    def span(self):
        return self.dialog.clip.source_start, self.dialog.clip.end

    def x(self, second):
        first, last = self.span
        return (second - first) / (last - first) * self.width()

    def second(self, x):
        first, last = self.span
        return first + x / max(1, self.width()) * (last - first)

    def marker_at(self, x):
        distances = [(abs(self.x(marker.target) - x), index) for index, marker in enumerate(self.dialog.markers)]
        distance, index = min(distances, default=(99, None))
        return index if distance <= 6 else None

    def paintEvent(self, event):
        painter = QPainter(self)
        width, height = self.width(), self.height()
        painter.fillRect(self.rect(), QColor("#1f1f22"))
        for beat, strong in self.dialog.grid_lines(width):
            x = self.x(beat)
            painter.setPen(QColor("#5a5a60" if strong else "#38383c"))
            painter.drawLine(QLineF(x, HANDLE, x, height))
        high, low, block = self.dialog.high, self.dialog.low, self.dialog.block
        sources, targets = anchors(self.dialog.markers, self.dialog.duration)
        places = np.interp(self.second(np.arange(width + 1)), targets, sources) / block
        places = np.clip(places.astype(int), 0, len(high) - 1)
        last = places[-1] + 1
        middle, scale = (height + HANDLE) / 2, (height - HANDLE) / 2 - 4
        upper = middle - np.maximum(np.maximum.reduceat(high[:last], places) * scale, 0.5)
        lower = middle - np.minimum(np.minimum.reduceat(low[:last], places) * scale, -0.5)
        points = [QPointF(x, y) for x, y in enumerate(upper.tolist())]
        points += [QPointF(x, y) for x, y in reversed(list(enumerate(lower.tolist())))]
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#6fa8f5"))
        painter.drawPolygon(QPolygonF(points))
        for index, marker in enumerate(self.dialog.markers):
            x, moved = self.x(marker.target), abs(marker.target - marker.source) > 1e-4
            color = QColor("#ffffff" if index == self.drag else "#f2a33c" if moved else "#8d8d94")
            painter.setPen(QPen(color, 1.2))
            painter.drawLine(QLineF(x, HANDLE - 2, x, height))
            painter.setBrush(color)
            painter.drawPolygon(QPolygonF([QPointF(x - 5, 3), QPointF(x + 5, 3), QPointF(x, HANDLE - 2)]))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag = self.marker_at(event.position().x())
            self.update()

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if self.drag is None:
            near = self.marker_at(x) is not None
            self.setCursor(Qt.CursorShape.SizeHorCursor if near else Qt.CursorShape.ArrowCursor)
            return
        markers, index = self.dialog.markers, self.drag
        low = markers[index - 1].target if index else 0
        high = markers[index + 1].target if index + 1 < len(markers) else self.dialog.duration
        target = max(low + CLOSEST, min(high - CLOSEST, self.second(x)))
        if low + CLOSEST < high - CLOSEST:
            markers[index] = markers[index].model_copy(update={"target": target})
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is not None:
            self.drag = None
            self.changed.emit()
            self.update()

    def mouseDoubleClickEvent(self, event):
        self.drag = None
        index = self.marker_at(event.position().x())
        if index is not None:
            del self.dialog.markers[index]
        else:
            self.dialog.add_marker(self.second(event.position().x()))
        self.changed.emit()
        self.update()


class FlexTimeDialog(StudioDialog):
    def __init__(self, view, result):
        self.clip, self.data, self.rate, self.markers = result
        super().__init__(view, "Flex Time",
                         "Drag a marker to move a transient; the audio on both sides is stretched, the pitch stays. "
                         "Double-click adds or removes a marker. The recording itself is not changed.", 940)
        self.origin = view.model.clock.seconds(self.clip.beat) - self.clip.source_start
        self.duration = len(self.data) / self.rate
        frames = max(1, round(self.clip.length * self.rate / 8000))  # drawn from an overview of the samples
        starts = np.arange(0, len(self.data), frames)
        self.block = frames / self.rate
        self.high = np.maximum.reduceat(self.data.max(axis=1), starts)
        self.low = np.minimum.reduceat(self.data.min(axis=1), starts)
        self.canvas = FlexCanvas(self)
        self.canvas.changed.connect(self.describe)
        self.body.addWidget(self.canvas, 1)
        self.sensitivity = QSlider(Qt.Orientation.Horizontal)
        self.sensitivity.setRange(0, 100)
        self.sensitivity.setValue(60)
        self.sensitivity.setFixedWidth(120)
        self.sensitivity.sliderReleased.connect(self.detect)
        self.steps = choice(QUANTIZE_STEPS)
        self.steps.setCurrentText("1/16")
        self.steps.currentTextChanged.connect(self.canvas.update)
        self.strength = spin(0, 100, 100)
        self.body.addLayout(row("Transients", self.sensitivity, "   Quantize", self.steps, "Strength %", self.strength,
                                ("Quantize", self.quantize), ("Reset", self.reset), None, ("Audition", self.listen),
                                ("Stop", self.stop)))
        self.footer()
        self.resize(940, 440)
        self.describe()

    def grid_lines(self, width):
        """(second of the recording, True on a beat) for the quantize grid inside the region."""
        clock, step = self.view.model.clock, QUANTIZE_STEPS[self.steps.currentText()]
        first, last = (clock.beat(self.origin + second) for second in (self.clip.source_start, self.clip.end))
        while (last - first) / step > width / 5:
            step *= 2
        for index in range(int(first / step), int(last / step) + 1):
            yield clock.seconds(index * step) - self.origin, abs(index * step - round(index * step)) < 1e-6

    def describe(self):
        moved = sum(abs(marker.target - marker.source) > 1e-4 for marker in self.markers)
        self.setWindowTitle(f"Flex Time  ·  {len(self.markers)} transients, {moved} moved")

    def add_marker(self, second):
        duration = self.duration
        if any(abs(marker.target - second) < CLOSEST for marker in self.markers) or not CLOSEST < second < duration - CLOSEST:
            return
        sources, targets = anchors(self.markers, duration)
        source = float(np.interp(second, targets, sources))
        self.markers = sorted([*self.markers, FlexMarker(source=source, target=second)], key=lambda marker: marker.target)

    def detect(self):
        self.show_markers(detect_markers(self.data, self.rate, self.sensitivity.value() / 100))

    def show_markers(self, markers):
        self.markers = markers
        self.describe()
        self.canvas.update()

    def quantize(self):
        self.show_markers(quantize_markers(
            self.markers, self.view.model.clock, self.origin, QUANTIZE_STEPS[self.steps.currentText()],
            self.strength.value() / 100, (self.clip.source_start - LEAD, self.clip.end)))

    def reset(self):
        self.show_markers([marker.model_copy(update={"target": marker.source}) for marker in self.markers])

    def used(self):
        """Nothing to store while every transient is where it was played."""
        return self.markers if any(abs(marker.target - marker.source) > 1e-4 for marker in self.markers) else []

    def listen(self):
        first, last = (round(second * self.rate) for second in (self.clip.source_start, self.clip.end))
        try:
            self.stop()
            mode = method(self.clip, self.data, self.rate) if self.used() else ""
            if mode == "polyphonic" and len(self.data) > 20 * self.rate:
                mode = "rhythmic"  # the region itself uses the slower method
            self.view.window.preview.play(warp(self.data, self.used(), self.rate, mode)[first:last], self.rate)
        except ValueError as exc:
            self.warn(exc)

    def stop(self):
        self.view.window.preview.stop()

    def done(self, result):
        self.stop()
        super().done(result)

    def accept(self):
        clip = self.clip.model_copy(update={"flex_time": self.used()})
        self.view.edit_clip(*self.view.selection, clip, self.view.load_peaks(clip), rerender=True)
        super().accept()
