from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget


WHITE = (0, 2, 4, 5, 7, 9, 11, 12)
BLACK = ((0, 1), (1, 3), (3, 6), (4, 8), (5, 10))
KEYS = {
    Qt.Key.Key_A: 0, Qt.Key.Key_W: 1, Qt.Key.Key_S: 2, Qt.Key.Key_E: 3,
    Qt.Key.Key_D: 4, Qt.Key.Key_F: 5, Qt.Key.Key_T: 6, Qt.Key.Key_G: 7,
    Qt.Key.Key_Y: 8, Qt.Key.Key_H: 9, Qt.Key.Key_U: 10, Qt.Key.Key_J: 11, Qt.Key.Key_K: 12,
}
LABELS = "AWSEDFTGYHUJK"


class VaultKeys(QWidget):
    played = Signal(object, int, int)

    def __init__(self):
        super().__init__()
        self.octave = 3
        self.held = {}
        self.setMinimumHeight(114)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Vault keyboard, use A through K and the upper keys for accidentals")

    def set_octave(self, octave):
        self.release_keys()
        self.octave = octave

    def geometry_for_keys(self):
        width, height = self.width() / len(WHITE), self.height()
        white = [(note, QRectF(index * width, 0, width, height)) for index, note in enumerate(WHITE)]
        black = [(note, QRectF((index + 0.68) * width, 0, width * 0.64, height * 0.62))
                 for index, note in BLACK]
        return white, black

    def paintEvent(self, event):
        painter = QPainter(self)
        white, black = self.geometry_for_keys()
        pressed = set(self.held.values())
        base = (self.octave + 1) * 12
        for group, fill, ink in ((white, "#dbe2ed", "#303948"), (black, "#303747", "#dbe2ed")):
            for note, rect in group:
                painter.setPen(QColor("#171c26"))
                painter.setBrush(QColor("#62c9d0" if base + note in pressed else fill))
                painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 3, 3)
                painter.setPen(QColor(ink))
                painter.drawText(rect.adjusted(0, 0, 0, -7),
                                 Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, LABELS[note])

    def press(self, key, offset):
        note = (self.octave + 1) * 12 + offset
        self.held[key] = note
        self.played.emit(key, note, 100)
        self.update()

    def release(self, key):
        note = self.held.pop(key, None)
        if note is not None:
            self.played.emit(key, note, 0)
            self.update()

    def release_keys(self):
        for key in tuple(self.held):
            self.release(key)

    def keyPressEvent(self, event):
        key = event.key()
        if key in KEYS:
            if not event.isAutoRepeat() and key not in self.held:
                self.press(key, KEYS[key])
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() in KEYS:
            if not event.isAutoRepeat():
                self.release(event.key())
        else:
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.release_keys()
        super().focusOutEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            white, black = self.geometry_for_keys()
            for note, rect in black + white:
                if rect.contains(event.position()):
                    self.press("mouse", note)
                    break

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.release("mouse")
