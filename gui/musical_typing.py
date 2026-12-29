"""Musical Typing: plays and records the selected instrument with the computer keyboard."""

import ctypes
import sys

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from models.instrument import note_name

# Physical key positions, so the piano layout also fits QWERTZ and AZERTY keyboards: (scan code, US key, semitone).
KEYS = (
    (0x1E, Qt.Key.Key_A, 0), (0x11, Qt.Key.Key_W, 1), (0x1F, Qt.Key.Key_S, 2), (0x12, Qt.Key.Key_E, 3),
    (0x20, Qt.Key.Key_D, 4), (0x21, Qt.Key.Key_F, 5), (0x14, Qt.Key.Key_T, 6), (0x22, Qt.Key.Key_G, 7),
    (0x15, Qt.Key.Key_Y, 8), (0x23, Qt.Key.Key_H, 9), (0x16, Qt.Key.Key_U, 10), (0x24, Qt.Key.Key_J, 11),
    (0x25, Qt.Key.Key_K, 12), (0x18, Qt.Key.Key_O, 13), (0x26, Qt.Key.Key_L, 14), (0x19, Qt.Key.Key_P, 15),
    (0x27, Qt.Key.Key_Semicolon, 16), (0x28, Qt.Key.Key_Apostrophe, 17),
)
CONTROLS = ((0x2C, Qt.Key.Key_Z, "octave", -1), (0x2D, Qt.Key.Key_X, "octave", 1),
            (0x2E, Qt.Key.Key_C, "velocity", -16), (0x2F, Qt.Key.Key_V, "velocity", 16))
BLACK = {1, 3, 6, 8, 10}


def key_label(scan, key):
    """Name of a key on the active keyboard layout."""
    if sys.platform == "win32":
        buffer = ctypes.create_unicode_buffer(16)
        if ctypes.windll.user32.GetKeyNameTextW(scan << 16, buffer, 16):
            return buffer.value
    return chr(key)


class KeyboardView(QWidget):
    def __init__(self, typing):
        super().__init__()
        self.typing = typing
        self.setFixedSize(560, 130)
        self.labels = {semitone: key_label(scan, key) for scan, key, semitone in KEYS}
        self.mouse_pitch = None

    def rects(self):
        whites = [semitone for semitone in range(18) if semitone % 12 not in BLACK]
        width = self.width() / len(whites)
        rects = {semitone: QRectF(index * width, 0, width - 1, self.height()) for index, semitone in enumerate(whites)}
        for semitone in range(18):
            if semitone % 12 in BLACK:
                left = rects[semitone - 1].right()
                rects[semitone] = QRectF(left - width * 0.3, 0, width * 0.6, self.height() * 0.6)
        return rects

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        for semitone, rect in sorted(self.rects().items(), key=lambda item: item[0] % 12 in BLACK):
            black = semitone % 12 in BLACK
            down = self.typing.base + semitone in self.typing.sounding
            painter.setPen(QPen(QColor("#1a1a1c"), 1))
            painter.setBrush(QColor("#3b82f0") if down else QColor("#222224" if black else "#ececee"))
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(QColor("#ffffff" if black or down else "#3a3a3c"))
            painter.drawText(rect.adjusted(0, 0, 0, -8), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                             self.labels.get(semitone, ""))

    def pitch_at(self, point):
        hits = [semitone for semitone, rect in self.rects().items() if rect.contains(point)]
        return self.typing.base + max(hits, key=lambda semitone: semitone % 12 in BLACK) if hits else None

    def mousePressEvent(self, event):
        self.mouse_pitch = self.pitch_at(event.position())
        if self.mouse_pitch is not None:
            self.typing.press(("mouse", 0), self.mouse_pitch)

    def mouseReleaseEvent(self, event):
        if self.mouse_pitch is not None:
            self.typing.release(("mouse", 0))
            self.mouse_pitch = None


class MusicalTyping(QWidget):
    played = Signal(object, int, int)

    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.Tool)
        self.setWindowTitle("Musical Typing")
        self.octave = 3
        self.velocity = 96
        self.active = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        row = QHBoxLayout()
        self.info = QLabel()
        row.addWidget(self.info)
        row.addStretch()
        self.controls = {}
        for scan, key, kind, change in CONTROLS:
            button = QPushButton(f"{kind.title()} {'−' if change < 0 else '+'}  ({key_label(scan, key)})")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _=False, kind=kind, change=change: self.adjust(kind, change))
            row.addWidget(button)
        layout.addLayout(row)
        self.keyboard = KeyboardView(self)
        layout.addWidget(self.keyboard)
        self.show_state()

    @property
    def base(self):
        return (self.octave + 2) * 12

    @property
    def sounding(self):
        return set(self.active.values())

    def show_state(self):
        self.info.setText(f"{note_name(self.base)}–{note_name(self.base + 17)}   ·   Velocity {self.velocity}")
        self.keyboard.update()

    def adjust(self, kind, change):
        self.release_all()
        if kind == "octave":
            self.octave = max(-2, min(7, self.octave + change))
        else:
            self.velocity = max(1, min(127, self.velocity + change))
        self.show_state()

    def press(self, key, pitch):
        if key not in self.active and pitch <= 127:
            self.active[key] = pitch
            self.played.emit(key, pitch, self.velocity)
            self.keyboard.update()

    def release(self, key):
        if key in self.active:
            self.played.emit(key, self.active.pop(key), 0)
            self.keyboard.update()

    def release_all(self):
        for key in tuple(self.active):
            self.release(key)

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        self.release_all()
        super().hideEvent(event)

    @staticmethod
    def lookup(event):
        scan = event.nativeScanCode()
        for table in (KEYS, CONTROLS):
            for entry in table:
                if scan == entry[0] or (not scan and event.key() == entry[1]):
                    return entry
        return None

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.ApplicationDeactivate:
            self.release_all()
        if kind not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        entry = self.lookup(event)
        if entry is None:
            return False
        key = "key", entry[0]
        if kind == QEvent.Type.KeyRelease:
            if not event.isAutoRepeat():
                self.release(key)
            return False
        focus = QApplication.focusWidget()
        busy = isinstance(focus, (QLineEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox))
        if busy or event.modifiers() or QApplication.activeModalWidget() is not None:
            return False
        if kind == QEvent.Type.ShortcutOverride:
            # Claims the key, so that the Tracks key commands do not take it.
            event.accept()
            return True
        if not event.isAutoRepeat():
            if len(entry) == 4:
                self.adjust(entry[2], entry[3])
            else:
                self.press(key, self.base + entry[2])
        return True
