from math import ceil

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


class WaveformCanvas(QWidget):
    selected = Signal(int, int)
    zoomed = Signal(float, int)

    def __init__(self):
        super().__init__()
        self.setObjectName("WaveformCanvas")
        self.setMinimumHeight(78)
        self.setToolTip("Drag to select samples. Scroll to zoom at the pointer.")
        self.data = None
        self.selection = self.bounds = self.view = (0, 0)
        self.trace = None
        self.anchor = None
        self.playhead = None
        self.ranges = []
        self.markers = []

    def invalidate(self):
        self.trace = None
        self.update()

    def x(self, frame):
        first, last = self.view
        return (frame - first) * self.width() / max(1, last - first)

    def frame_at(self, x):
        first, last = self.view
        return max(first, min(last, first + round(x * (last - first) / max(1, self.width()))))

    def resizeEvent(self, event):
        self.invalidate()

    def build_trace(self):
        first, last = self.view
        path = QPainterPath()
        data = self.data[first:last]
        height = self.height() / data.shape[1]
        block = max(1, ceil(len(data) / max(1, self.width())))
        if block > 1:
            starts = np.arange(0, len(data), block)
            lows = np.clip(np.minimum.reduceat(data, starts, axis=0), -1, 1)
            highs = np.clip(np.maximum.reduceat(data, starts, axis=0), -1, 1)
        for channel in range(data.shape[1]):
            middle = height * (channel + 0.5)
            scale = height * 0.43
            if block > 1:
                centers = []
                for offset, low, high in zip(starts, lows[:, channel], highs[:, channel]):
                    x = self.x(first + offset + min(block, len(data) - offset) / 2)
                    path.moveTo(x, middle - high * scale)
                    path.lineTo(x, middle - low * scale)
                    centers.append(QPointF(x, middle - (high + low) * scale / 2))
                # Connect the envelope centers so quiet, slowly changing seams stay visible.
                path.moveTo(centers[0])
                for point in centers[1:]:
                    path.lineTo(point)
            else:
                for offset, value in enumerate(np.clip(data[:, channel], -1, 1)):
                    x = self.x(first + offset + 0.5)
                    y = middle - value * scale
                    if offset:
                        path.lineTo(x, y)
                    else:
                        path.moveTo(x, y)
                    if len(data) <= self.width() / 7:
                        path.addEllipse(QPointF(x, y), 2, 2)
                        path.moveTo(x, y)
        return path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1b1b1b"))
        if self.data is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for first, last in self.ranges:
            left, right = self.x(first), self.x(last)
            painter.fillRect(QRectF(left, 0, right - left, self.height()), QColor("#263f48"))
        left, right = map(self.x, self.selection)
        painter.fillRect(QRectF(left, 0, right - left, self.height()), QColor("#334f77"))
        painter.setPen(QColor("#3b3b3b"))
        height = self.height() / self.data.shape[1]
        for channel in range(self.data.shape[1]):
            middle = height * (channel + 0.5)
            painter.drawLine(QLineF(0, middle, self.width(), middle))
            if channel:
                painter.drawLine(QLineF(0, height, self.width(), height))
        if self.trace is None:
            self.trace = self.build_trace()
        painter.setPen(QPen(QColor("#7bcfe2"), 1))
        painter.drawPath(self.trace)
        painter.setPen(QColor("#e1b368"))
        for frame in self.markers:
            x = self.x(frame)
            painter.drawLine(QLineF(x, 0, x, self.height()))
        if self.playhead is not None:
            painter.setPen(QColor("#fff1b5"))
            x = self.x(self.playhead)
            painter.drawLine(QLineF(x, 0, x, self.height()))

    def mousePressEvent(self, event):
        if self.data is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self.anchor = self.frame_at(event.position().x())
        self.drag_selection(self.anchor)

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.drag_selection(self.frame_at(event.position().x()))

    def mouseReleaseEvent(self, event):
        if self.anchor is not None and event.button() == Qt.MouseButton.LeftButton:
            self.drag_selection(self.frame_at(event.position().x()))
            self.anchor = None

    def drag_selection(self, frame):
        first, last = sorted((self.anchor, frame))
        if first == last:
            first = min(first, self.bounds[1] - 1)
            last = first + 1
        self.selected.emit(first, last)

    def wheelEvent(self, event):
        if self.data is not None and event.angleDelta().y():
            self.zoomed.emit(0.5 if event.angleDelta().y() > 0 else 2, self.frame_at(event.position().x()))
            event.accept()
