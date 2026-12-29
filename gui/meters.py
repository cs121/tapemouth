"""Meter windows: spectrum and loudness of the stereo output, and a tuner for the recording input."""

from math import log2

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.theme import COLORS as C
from audio.metering import SILENCE, LoudnessMeter, pitch_of
from models.instrument import note_name

BANDS = np.geomspace(25, 20000, 121)
FLOOR = -84.0


def reading(value, unit):
    return "–∞" if value <= SILENCE else f"{value:.1f} {unit}"


class SpectrumView(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(430, 190)
        self.levels = np.full(len(BANDS) - 1, FLOOR)

    def show_levels(self, levels):
        """Rise at once, fall slowly."""
        self.levels = np.maximum(np.maximum(levels, FLOOR), self.levels - 2.2)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height() - 16
        painter.fillRect(self.rect(), QColor("#1a1a1d"))
        font = QFont(self.font())
        font.setPixelSize(10)
        painter.setFont(font)
        for frequency in (50, 100, 200, 500, 1000, 2000, 5000, 10000):
            x = np.log(frequency / BANDS[0]) / np.log(BANDS[-1] / BANDS[0]) * width
            painter.setPen(QColor("#333338"))
            painter.drawLine(QPointF(x, 0), QPointF(x, height))
            painter.setPen(QColor(C["text_dim"]))
            painter.drawText(QRectF(x - 20, height, 40, 16), Qt.AlignmentFlag.AlignCenter,
                             f"{frequency // 1000}k" if frequency >= 1000 else str(frequency))
        for level in range(-72, 0, 12):
            y = level / FLOOR * height
            painter.setPen(QColor("#2b2b30"))
            painter.drawLine(QPointF(0, y), QPointF(width, y))
            painter.setPen(QColor("#6d6d74"))
            painter.drawText(QPointF(3, y - 2), str(level))
        points = [QPointF((index + 0.5) / len(self.levels) * width, min(0, level) / FLOOR * height)
                  for index, level in enumerate(self.levels)]
        painter.setPen(QPen(QColor("#74b6ff"), 1.4))
        painter.setBrush(QColor(90, 160, 245, 90))
        painter.drawPolygon(QPolygonF([QPointF(0, height), *points, QPointF(width, height)]))


class CorrelationView(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(16)
        self.value = 0.0

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1a1a1d"))
        middle = self.width() / 2
        painter.setPen(QColor("#4a4a50"))
        painter.drawLine(QPointF(middle, 0), QPointF(middle, self.height()))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#48b45c" if self.value >= 0 else "#e0483e"))
        painter.drawRect(QRectF(middle + self.value * (middle - 4) - 3, 2, 6, self.height() - 4))


class MeterWindow(QWidget):
    """Measures what the engine sends to the output."""

    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Tool)
        self.setWindowTitle("Level and Loudness Meter")
        self.meter = None
        self.playback = None
        self.position = 0
        self.spectrum = SpectrumView()
        self.correlation = CorrelationView()
        self.values = {}
        layout = QVBoxLayout(self)
        layout.addWidget(self.spectrum, 1)
        row = QHBoxLayout()
        for name in ("Momentary", "Short-term", "Integrated", "True Peak"):
            box = QVBoxLayout()
            value, label = QLabel("–∞"), QLabel(name)
            value.setStyleSheet("font-size: 18px; font-weight: 600")
            label.setStyleSheet("color: #a8a8ae; font-size: 11px")
            for item in (value, label):
                item.setAlignment(Qt.AlignmentFlag.AlignCenter)
                box.addWidget(item)
            row.addLayout(box, 1)
            self.values[name] = value
        layout.addLayout(row)
        row = QHBoxLayout()
        for item in (QLabel("Correlation  −1"), self.correlation, QLabel("+1")):
            row.addWidget(item, 1 if item is self.correlation else 0)
        reset = QPushButton("Reset")
        reset.clicked.connect(self.reset)
        row.addWidget(reset)
        layout.addLayout(row)

    def reset(self):
        if self.meter is not None:
            self.meter.reset()
        self.show_values()

    def follow(self, playback):
        """Measure what was played since the last call. A new playback starts a new measurement."""
        session = playback.session
        if self.meter is None or self.meter.rate != session.rate:
            self.meter = LoudnessMeter(session.rate)
        if self.playback is not playback:
            self.playback = playback
            self.meter.reset()
            self.position, _ = session.listen(1 << 62)
        self.position, block = session.listen(self.position)
        if not len(block):
            return
        self.meter.add(block)
        self.spectrum.show_levels(self.meter.spectrum(BANDS))
        self.show_values()

    def show_values(self):
        if self.meter is None:
            return
        meter = self.meter
        for name, value, unit in (("Momentary", meter.momentary, "LUFS"), ("Short-term", meter.short_term, "LUFS"),
                                  ("Integrated", meter.integrated, "LUFS"), ("True Peak", meter.true_peak, "dBTP")):
            self.values[name].setText(reading(value, unit))
        self.values["True Peak"].setStyleSheet(
            f"font-size: 18px; font-weight: 600; color: {'#ff6a5e' if meter.true_peak > -1 else '#e8e8ea'}")
        self.correlation.value = meter.correlation
        self.correlation.update()


class TunerWindow(QWidget):
    """Shows the pitch at the input that is armed in the Recording panel."""

    def __init__(self, parent, source):
        super().__init__(parent, Qt.WindowType.Tool)
        self.setWindowTitle("Tuner")
        self.setFixedSize(360, 170)
        self.source = source  # returns (samples, rate) or None
        self.cents = None
        self.note = "–"
        self.hint = ""
        self.history = []
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.listen)

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def listen(self):
        heard = self.source()
        self.hint = "Arm an input in the Recording panel (Alt+R)." if heard is None else "Play one note at a time."
        frequency = pitch_of(*heard) if heard is not None else None
        if frequency is None:
            self.history.clear()
            self.cents, self.note = None, "–"
        else:
            # The median of the last readings ignores single jumps to another octave.
            self.history = [*self.history[-4:], 69 + 12 * log2(frequency / 440)]
            pitch = float(np.median(self.history))
            self.note, self.cents = note_name(round(pitch)), (pitch - round(pitch)) * 100
            self.hint = f"{440 * 2 ** ((pitch - 69) / 12):.1f} Hz   ·   {self.cents:+.0f} cents"
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#1f1f22"))
        middle = self.width() / 2
        tuned = self.cents is not None and abs(self.cents) <= 4
        color = QColor("#58c46c" if tuned else "#f0a53c" if self.cents is not None else "#77777d")
        font = QFont(self.font())
        font.setPixelSize(44)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(QRectF(0, 14, self.width(), 56), Qt.AlignmentFlag.AlignCenter, self.note)
        for cents in range(-50, 51, 10):
            x = middle + cents * 3
            painter.setPen(QPen(QColor("#d0d0d4" if not cents else "#56565c"), 2 if not cents else 1))
            painter.drawLine(QPointF(x, 88), QPointF(x, 112))
        if self.cents is not None:
            painter.setPen(QPen(color, 4))
            painter.drawLine(QPointF(middle + self.cents * 3, 82), QPointF(middle + self.cents * 3, 118))
        font.setPixelSize(12)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(C["text_dim"]))
        painter.drawText(QRectF(0, 130, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self.hint)
