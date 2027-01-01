"""Painted studio controls: knobs, faders, level meters and slot buttons."""

from math import cos, log10, pi, sin

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QInputDialog, QLabel, QMenu, QPushButton, QSlider, QVBoxLayout, QWidget

from app.theme import COLORS as C

FADER_LOW, FADER_HIGH = -80.0, 12.0
SCALE_MARKS = (12, 6, 3, 0, -3, -6, -10, -15, -20, -30, -40, -60)


def fader_position(db):
    """Travel of the fader (0 bottom, 1 top). The range around 0 dB gets most of the way."""
    points = ((-80, 0), (-60, 0.06), (-40, 0.17), (-20, 0.39), (-10, 0.57), (0, 0.78), (6, 0.9), (12, 1))
    db = max(FADER_LOW, min(FADER_HIGH, db))
    for (low, y0), (high, y1) in zip(points, points[1:]):
        if db <= high:
            return y0 + (db - low) / (high - low) * (y1 - y0)
    return 1


def fader_db(position):
    low, high = FADER_LOW, FADER_HIGH
    for _ in range(24):
        middle = (low + high) / 2
        if fader_position(middle) < position:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def db_text(value):
    return "-∞" if value <= FADER_LOW else f"{value:+.1f}" if value else "0.0"


def level_db(level):
    return 20 * log10(max(level, 1e-6))


def paint_knob(painter, center, radius, fraction, *, origin=0.0, color=C["knob"], enabled=True):
    """A dark cap with a value ring from `origin` to `fraction`; 0 and 1 sit at 7 and 5 o'clock."""
    start, sweep = 225, -270
    ring = QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    width = max(2.0, radius * 0.17)
    pen = QPen(QColor("#151515"), width)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    painter.setPen(pen)
    painter.drawArc(ring, start * 16, sweep * 16)
    if enabled:
        pen.setColor(QColor(color))
        painter.setPen(pen)
        painter.drawArc(ring, round((start + sweep * origin) * 16), round(sweep * (fraction - origin) * 16))
    cap = radius * 0.76
    shade = QLinearGradient(0, center.y() - cap, 0, center.y() + cap)
    shade.setColorAt(0, QColor("#6b6b6d"))
    shade.setColorAt(1, QColor("#3c3c3e"))
    painter.setPen(QPen(QColor("#111111"), 1))
    painter.setBrush(shade)
    painter.drawEllipse(center, cap, cap)
    angle = (start + sweep * fraction) * pi / 180
    direction = QPointF(cos(angle), -sin(angle))
    painter.setPen(QPen(QColor("#f4f4f4" if enabled else "#8a8a8a"), max(1.4, radius * 0.11),
                        Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(center + direction * cap * 0.35, center + direction * cap * 0.88)
    painter.restore()


def to_fraction(value, low, high, curve):
    if curve == "log":
        return log10(max(value, low) / low) / log10(high / low)
    linear = (value - low) / (high - low)
    return linear ** (1 / 3) if curve == "cubic" else linear


def from_fraction(fraction, low, high, curve):
    if curve == "log":
        return low * (high / low) ** fraction
    return low + (high - low) * (fraction ** 3 if curve == "cubic" else fraction)


class Assignable:
    """A control that a knob of a MIDI keyboard can move. `assign` opens the choice of that knob."""

    assign = None

    def contextMenuEvent(self, event):
        if self.assign is not None:
            menu = QMenu(self)
            menu.addAction("Assign MIDI Controller…", lambda: self.assign())
            menu.exec(event.globalPos())


class Knob(Assignable, QWidget):
    """Drag up or down, Shift for fine steps, double-click to type, Alt-click for the default value."""

    changed = Signal(float)
    pressed = Signal()
    released = Signal()

    def __init__(self, low, high, default, *, size=34, curve="linear", bipolar=False, color=C["knob"], integer=False):
        super().__init__()
        self.low, self.high, self.default = float(low), float(high), float(default)
        self.curve = curve
        self.bipolar = bipolar
        self.color = color
        self.integer = integer
        self.current = float(default)
        self.grip = None
        self.setFixedSize(size, size)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.SizeVerCursor)

    def value(self):
        return round(self.current) if self.integer else self.current

    def setValue(self, value):
        value = max(self.low, min(self.high, float(value)))
        if self.integer:
            value = float(round(value))
        if value != self.current:
            self.current = value
            self.update()
            self.changed.emit(self.value())

    def fraction(self, value=None):
        value = self.current if value is None else value
        return to_fraction(value, self.low, self.high, self.curve)

    def value_at(self, fraction):
        return from_fraction(max(0, min(1, fraction)), self.low, self.high, self.curve)

    def paintEvent(self, event):
        painter = QPainter(self)
        radius = min(self.width(), self.height()) / 2 - 3
        origin = self.fraction(0 if self.low < 0 < self.high else self.default) if self.bipolar else 0
        paint_knob(painter, QPointF(self.width() / 2, self.height() / 2), radius, self.fraction(),
                   origin=origin, color=self.color, enabled=self.isEnabled())

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.pressed.emit()
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.setValue(self.default)
            self.released.emit()
            return
        self.grip = event.position().y(), self.fraction()

    def mouseMoveEvent(self, event):
        if self.grip is None:
            return
        y, fraction = self.grip
        travel = 900 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 160
        fraction += (y - event.position().y()) / travel
        self.grip = event.position().y(), max(0, min(1, fraction))
        self.setValue(self.value_at(self.grip[1]))

    def mouseReleaseEvent(self, event):
        if self.grip is not None and event.button() == Qt.MouseButton.LeftButton:
            self.grip = None
            self.released.emit()

    def mouseDoubleClickEvent(self, event):
        self.grip = None
        value, ok = QInputDialog.getDouble(self, "Value", self.toolTip() or "Value", self.current, self.low, self.high,
                                           0 if self.integer else 3)
        if ok:
            self.setValue(value)
        self.released.emit()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if steps:
            self.pressed.emit()
            if self.integer:
                self.setValue(self.current + (1 if steps > 0 else -1))
            else:
                fine = 0.005 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 0.025
                self.setValue(self.value_at(self.fraction() + steps * fine))
            self.released.emit()
        event.accept()


class LabelledKnob(QWidget):
    """A knob between its name and its value."""

    def __init__(self, title, low, high, default, text=lambda value: f"{value:.2f}", *, size=44, **options):
        super().__init__()
        self.setProperty("clear", True)
        self.text = text
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(1)
        name = QLabel(title)
        name.setProperty("knob", True)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.knob = Knob(low, high, default, size=size, **options)
        self.knob.setToolTip(title)
        self.knob.setAccessibleName(title)
        self.readout = QLabel(text(default))
        self.readout.setProperty("knobValue", True)
        self.readout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.readout.setMinimumWidth(58)
        layout.addWidget(name)
        layout.addWidget(self.knob, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.readout)
        self.knob.changed.connect(lambda value: self.readout.setText(self.text(value)))

    def show_value(self, value):
        """Display a value that changed elsewhere, without reporting it back."""
        blocked = self.knob.blockSignals(True)
        self.knob.setValue(value)
        self.knob.blockSignals(blocked)
        self.readout.setText(self.text(self.knob.value()))


class Fader(Assignable, QSlider):
    """Vertical volume fader in tenths of a decibel with a mixing-desk taper."""

    CAP = 26

    def __init__(self):
        super().__init__(Qt.Orientation.Vertical)
        self.setRange(-800, 120)
        self.setSingleStep(5)
        self.setPageStep(30)
        self.setMinimumHeight(120)
        self.setFixedWidth(44)
        self.offset = None

    def track_span(self):
        return self.CAP / 2 + 2, self.height() - self.CAP / 2 - 2

    def cap_y(self):
        top, bottom = self.track_span()
        return bottom - fader_position(self.value() / 10) * (bottom - top)

    def value_from(self, y):
        top, bottom = self.track_span()
        return round(fader_db((bottom - y) / max(1, bottom - top)) * 10)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        top, bottom = self.track_span()
        center = self.width() - 14
        painter.setPen(QColor("#8a8a8c"))
        font = QFont(self.font())
        font.setPixelSize(8)
        painter.setFont(font)
        for mark in SCALE_MARKS:
            y = bottom - fader_position(mark) * (bottom - top)
            painter.drawLine(QPointF(center - 12, y), QPointF(center - 8, y))
            painter.drawText(QRectF(0, y - 6, center - 14, 12),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(abs(mark)))
        painter.setPen(QPen(QColor("#5a5a5c"), 1))
        painter.setBrush(QColor("#0c0c0c"))
        painter.drawRoundedRect(QRectF(center - 2.5, top - 6, 5, bottom - top + 12), 2.5, 2.5)
        y = self.cap_y()
        cap = QRectF(center - 10, y - self.CAP / 2, 20, self.CAP)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 90))
        painter.drawRoundedRect(cap.translated(0, 2), 3, 3)
        shade = QLinearGradient(0, cap.top(), 0, cap.bottom())
        for stop, tint in ((0, "#d8d8da"), (0.42, "#a9a9ac"), (0.5, "#6f6f72"), (0.58, "#b5b5b8"), (1, "#7c7c80")):
            shade.setColorAt(stop, QColor(tint))
        painter.setBrush(shade)
        painter.setPen(QPen(QColor("#1b1b1b"), 1))
        painter.drawRoundedRect(cap, 3, 3)
        painter.setPen(QPen(QColor("#ffffff"), 1.4))
        painter.drawLine(QPointF(cap.left() + 2, y), QPointF(cap.right() - 2, y))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.setSliderDown(True)
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.setValue(0)
            return
        distance = event.position().y() - self.cap_y()
        if abs(distance) > self.CAP / 2:
            distance = 0
            self.setValue(self.value_from(event.position().y()))
        self.offset = distance

    def mouseMoveEvent(self, event):
        if self.offset is not None:
            self.setValue(self.value_from(event.position().y() - self.offset))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.offset = None
            self.setSliderDown(False)

    def mouseDoubleClickEvent(self, event):
        self.setSliderDown(True)
        self.setValue(0)
        self.setSliderDown(False)

    def wheelEvent(self, event):
        self.setValue(self.value() + (5 if event.angleDelta().y() > 0 else -5))
        event.accept()


def meter_gradient(first, last, vertical=True):
    shade = QLinearGradient(0, first, 0, last) if vertical else QLinearGradient(first, 0, last, 0)
    for stop, tint in ((0, "#27a844"), (0.62, "#52cf4a"), (0.78, "#d8d33c"), (0.92, "#f29a2e"), (1, "#f0483e")):
        shade.setColorAt(stop, QColor(tint))
    return shade


class LevelMeter(QWidget):
    """Stereo peak meter on the fader's scale with peak hold and a clip light."""

    def __init__(self, width=18):
        super().__init__()
        self.setFixedWidth(width)
        self.setMinimumHeight(64)
        self.setToolTip("Stereo peak level. The light at the top stays red after a peak at or above 0 dBFS. "
                        "Click to reset it.")
        self.level = (0.0, 0.0)
        self.hold = [0.0, 0.0]
        self.maximum = 0.0

    def set_level(self, level):
        level = tuple(level)
        if level == tuple(self.level) and not any(self.hold):
            return
        self.level = level
        self.hold = [max(value, held * 0.96) if value or held > 1e-3 else 0.0 for value, held in zip(level, self.hold)]
        self.maximum = max(self.maximum, *level)
        self.update()

    def reset(self):
        self.hold = [0.0, 0.0]
        self.maximum = 0.0
        self.update()

    def mousePressEvent(self, event):
        self.reset()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#101010"))
        top, bottom = Fader.CAP / 2 + 2, self.height() - Fader.CAP / 2 - 2
        if bottom - top < 40:
            top, bottom = 6, self.height() - 2
        bar = (self.width() - 5) / 2
        shade = meter_gradient(bottom, bottom - fader_position(0) * (bottom - top))
        for channel, (peak, held) in enumerate(zip(self.level, self.hold)):
            x = 2 + channel * (bar + 1)
            painter.fillRect(QRectF(x, top, bar, bottom - top), QColor("#232325"))
            if peak > 1e-4:
                height = fader_position(level_db(peak)) * (bottom - top)
                painter.fillRect(QRectF(x, bottom - height, bar, height), shade)
            if held > 1e-3:
                y = bottom - fader_position(level_db(held)) * (bottom - top)
                painter.fillRect(QRectF(x, y, bar, 1.5), QColor("#f5f5f5"))
        painter.setPen(QColor("#101010"))
        for mark in range(1, int((bottom - top) / 3)):
            painter.drawLine(QPointF(0, bottom - mark * 3), QPointF(self.width(), bottom - mark * 3))
        painter.fillRect(QRectF(2, top - 5, self.width() - 4, 3), QColor("#ff3b30" if self.maximum >= 1 else "#3a3a3c"))


class Slot(QPushButton):
    """Insert, send or routing slot of a channel strip."""

    menu_requested = Signal()
    bypassed = Signal()

    def __init__(self, text="", role="empty"):
        super().__init__(text)
        self.setObjectName("Slot")
        self.setFixedHeight(17)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.role = None
        self.set_role(role)

    def set_role(self, role):
        if role != self.role:
            self.role = role
            self.setProperty("role", role)
            self.style().unpolish(self)
            self.style().polish(self)

    def sizeHint(self):
        return QSize(60, 17)

    def minimumSizeHint(self):
        return QSize(20, 17)

    def show_text(self, text):
        self.setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(20, self.width() - 8)))
        self.setToolTip(text)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit()
        elif event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.bypassed.emit()
        else:
            super().mousePressEvent(event)


class EqThumbnail(QWidget):
    """Miniature response curve; a click opens the Channel EQ."""

    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedHeight(34)
        self.setToolTip("Channel EQ. Click to open or insert it.")
        self.curve = None
        self.bypassed = False

    def show_curve(self, curve, bypassed=False):
        if (curve is None) != (self.curve is None) or bypassed != self.bypassed or (
                curve is not None and list(curve) != list(self.curve)):
            self.curve, self.bypassed = curve, bypassed
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QColor("#111111"))
        painter.setBrush(QColor("#1d2126" if self.curve is not None else "#2c2c2e"))
        painter.drawRoundedRect(box, 3, 3)
        if self.curve is None:
            painter.setPen(QColor("#77777a"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "EQ")
            return
        middle = box.center().y()
        path = QPainterPath(QPointF(box.left(), middle))
        for index, gain in enumerate(self.curve):
            path.lineTo(box.left() + index * box.width() / (len(self.curve) - 1),
                        middle - max(-15, min(15, gain)) * box.height() / 34)
        path.lineTo(box.right(), middle)
        tint = QColor("#8a8a8c" if self.bypassed else "#4fb0e8")
        fill = QColor(tint)
        fill.setAlpha(70)
        painter.setPen(QPen(tint, 1.3))
        painter.setBrush(fill)
        painter.drawPath(path)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


