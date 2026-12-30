"""Draws the harmonics of an oscillator: 32 bars in four stages, between which the position of the wavetable moves."""

import numpy as np
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QToolTip, QVBoxLayout, QWidget

from models.instrument import DRAWN

BARS, STAGES, TOP = 32, 4, 15


def levels_of(table):
    """Digits [stage, harmonic] of a drawn table, always four stages."""
    rows = [[int(digit, 16) for digit in row] for row in table.removeprefix(DRAWN).split("-")]
    if len(rows) == STAGES:
        return np.array(rows)
    places = np.linspace(0, len(rows) - 1, STAGES)
    return np.array([[round(float(np.interp(place, range(len(rows)), column))) for column in zip(*rows)] for place in places])


def table_of(levels):
    return DRAWN + "-".join("".join(f"{int(level):x}" for level in row) for row in levels)


def table_like(spectra):
    """Four stages that sound like the harmonics [frame, harmonic] of another table."""
    picked = np.abs(spectra[np.linspace(0, len(spectra) - 1, STAGES).round().astype(int), :BARS])
    picked = np.pad(picked, ((0, 0), (0, BARS - picked.shape[1])))
    picked = picked / np.maximum(picked.max(axis=1, keepdims=True), 1e-9)
    digits = np.clip(np.round(TOP + 10 * np.log10(np.maximum(picked, 1e-9))), 0, TOP)
    digits[digits.max(axis=1) < 1, 0] = TOP
    return table_of(digits)


class Bars(QWidget):
    pressed, released = Signal(), Signal()
    drawn = Signal(object)

    def __init__(self, color):
        super().__init__()
        self.levels, self.color, self.last = np.zeros(BARS, int), QColor(color), None
        self.setFixedHeight(74)
        self.setMinimumWidth(BARS * 7)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Harmonics")
        self.setToolTip("Drag to draw the harmonics. The first bar is the pitch you play.")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#15181c"))
        step, floor = self.width() / BARS, self.height() - 2
        for index, level in enumerate(self.levels):
            height = max(1.0, level / TOP * (floor - 3))
            color = self.color if index in (0, 1, 3, 7, 15, 31) else self.color.darker(135)  # the octaves stand out
            painter.fillRect(QRectF(index * step + 1, floor - height, step - 2, height), color)
        painter.end()

    def place(self, event):
        point = event.position()
        index = min(BARS - 1, max(0, int(point.x() / self.width() * BARS)))
        return index, min(TOP, max(0, round((self.height() - 2 - point.y()) / (self.height() - 5) * TOP)))

    def draw_to(self, event):
        index, level = self.place(event)
        first, start = self.last or (index, level)
        self.levels = self.levels.copy()
        for at in range(min(first, index), max(first, index) + 1):
            self.levels[at] = level if first == index else round(start + (level - start) * (at - first) / (index - first))
        self.last = index, level
        QToolTip.showText(event.globalPosition().toPoint(), f"Harmonic {index + 1}: " + (f"{2 * (level - TOP)} dB" if level else "off"), self)
        self.update()
        self.drawn.emit(self.levels)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.last = None
            self.pressed.emit()
            self.draw_to(event)

    def mouseMoveEvent(self, event):
        if self.last is not None:
            self.draw_to(event)

    def mouseReleaseEvent(self, event):
        if self.last is not None:
            self.last = None
            self.released.emit()


class Harmonics(QWidget):
    """The bars of one stage and the buttons that choose it. The sound follows while the mouse still draws."""

    edited = Signal(str)

    def __init__(self, color):
        super().__init__()
        self.levels = np.zeros((STAGES, BARS), int)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.bars = Bars(color)
        layout.addWidget(self.bars)
        line = QHBoxLayout()
        line.setSpacing(4)
        layout.addLayout(line)
        self.stages = QButtonGroup(self)
        for index, name in enumerate("ABCD"):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedWidth(34)
            button.setToolTip(f"Harmonics at position {round(100 * index / (STAGES - 1))} %")
            self.stages.addButton(button, index)
            line.addWidget(button)
        self.stages.button(0).setChecked(True)
        self.stages.idToggled.connect(lambda _, on: on and self.show_stage())
        line.addStretch()
        self.everywhere = QPushButton("Copy to All")
        self.everywhere.setAutoDefault(False)
        self.everywhere.setToolTip("Use these harmonics at every position")
        self.everywhere.clicked.connect(self.copy)
        line.addWidget(self.everywhere)
        self.bars.drawn.connect(self.store)
        self.calm = QTimer(self, singleShot=True, interval=60)  # a table takes a moment to be made
        self.calm.timeout.connect(self.send)

    def send(self):
        self.calm.stop()
        self.edited.emit(table_of(self.levels))

    def show_table(self, table):
        if self.bars.last is None and not self.calm.isActive():
            self.levels = levels_of(table)
            self.show_stage()

    def show_stage(self):
        self.bars.levels = self.levels[self.stages.checkedId()]
        self.bars.update()

    def store(self, levels):
        self.levels = self.levels.copy()
        self.levels[self.stages.checkedId()] = levels
        if not self.calm.isActive():
            self.calm.start()

    def copy(self):
        self.levels = np.tile(self.levels[self.stages.checkedId()], (STAGES, 1))
        self.bars.pressed.emit()
        self.send()
        self.bars.released.emit()
