"""Small painted icons for the control bar, so no image assets or symbol fonts are needed."""

from math import cos, pi, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap

SIZE = 32


def _paint(draw, color):
    pixmap = QPixmap(SIZE, SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    draw(painter, QColor(color))
    painter.end()
    return pixmap


def _polygon(painter, points):
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(*point))
    path.closeSubpath()
    painter.drawPath(path)


def _play(painter, _):
    _polygon(painter, [(10, 7), (25, 16), (10, 25)])


def _stop(painter, _):
    painter.drawRoundedRect(QRectF(9, 9, 14, 14), 1.5, 1.5)


def _rewind(painter, _):
    painter.drawRect(QRectF(7, 8, 3, 16))
    _polygon(painter, [(24, 8), (11, 16), (24, 24)])


def _record(painter, _):
    painter.drawEllipse(QPointF(16, 16), 7.5, 7.5)


def _replay(painter, color):
    pen = QPen(color, 2.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(QRectF(8, 8, 16, 16), 100 * 16, 290 * 16)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    _polygon(painter, [(13, 4), (19, 8.5), (13, 12)])


def _cycle(painter, color):
    pen = QPen(color, 2.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(QRectF(6, 9, 20, 14), 20 * 16, 140 * 16)
    painter.drawArc(QRectF(6, 9, 20, 14), 200 * 16, 140 * 16)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for angle, direction in ((20, -1), (200, 1)):
        x = 16 + 10 * cos(angle * pi / 180)
        y = 16 - 7 * sin(angle * pi / 180)
        _polygon(painter, [(x - 4, y), (x + 4, y), (x, y + 5 * direction)])


def _render(painter, color):
    painter.setBrush(Qt.BrushStyle.NoBrush)
    pen = QPen(color, 2.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    path = QPainterPath(QPointF(5, 16))
    for step in range(1, 23):
        x = 5 + step
        amplitude = 9 * (1 - step / 23)
        path.lineTo(QPointF(x, 16 + amplitude * sin(step * 1.25)))
    painter.drawPath(path)


def _outline(painter, color, width=2.4):
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _lines(painter, *lines):
    for x1, y1, x2, y2 in lines:
        painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _forward(painter, _):
    _polygon(painter, [(5, 8), (16, 16), (5, 24)])
    _polygon(painter, [(16, 8), (27, 16), (16, 24)])


def _back(painter, _):
    _polygon(painter, [(27, 8), (16, 16), (27, 24)])
    _polygon(painter, [(16, 8), (5, 16), (16, 24)])


def _metronome(painter, color):
    _outline(painter, color)
    painter.drawPolygon([QPointF(12, 5), QPointF(20, 5), QPointF(25, 27), QPointF(7, 27)])
    _lines(painter, (16, 21, 25, 8), (9, 21, 23, 21))


def _count_in(painter, color):
    font = QFont("Segoe UI")
    font.setPixelSize(15)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(color)
    painter.drawText(QRectF(0, 0, SIZE, SIZE), Qt.AlignmentFlag.AlignCenter, "1234"[:3])


def _library(painter, color):
    _outline(painter, color)
    _lines(painter, (8, 6, 8, 26), (13, 6, 13, 26), (18, 7, 24, 25))


def _inspector(painter, color):
    painter.drawEllipse(QPointF(16, 8), 2.6, 2.6)
    _outline(painter, color, 3)
    _lines(painter, (16, 14, 16, 25), (12, 25, 20, 25))


def _mixer(painter, color):
    _outline(painter, color)
    _lines(painter, (8, 5, 8, 27), (16, 5, 16, 27), (24, 5, 24, 27))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for x, y in ((4, 17), (12, 8), (20, 14)):
        painter.drawRoundedRect(QRectF(x, y, 8, 5), 1.5, 1.5)


def _editors(painter, color):
    _outline(painter, color, 2)
    painter.drawRoundedRect(QRectF(5, 7, 22, 18), 2, 2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for x, y, width in ((8, 11, 7), (14, 15, 8), (9, 19, 6)):
        painter.drawRect(QRectF(x, y, width, 2.6))


def _controls(painter, color):
    _outline(painter, color)
    painter.drawArc(QRectF(6, 7, 20, 20), -45 * 16, 270 * 16)
    _lines(painter, (16, 17, 21, 11))


def _automation(painter, color):
    _outline(painter, color)
    painter.drawPolyline([QPointF(5, 23), QPointF(12, 11), QPointF(19, 18), QPointF(27, 7)])
    painter.setBrush(color)
    painter.drawEllipse(QPointF(12, 11), 2, 2)
    painter.drawEllipse(QPointF(19, 18), 2, 2)


def _browser(painter, color):
    _outline(painter, color)
    painter.drawEllipse(QRectF(5, 9, 11, 14))
    painter.drawEllipse(QRectF(16, 9, 11, 14))


def _notes(painter, color):
    _outline(painter, color)
    painter.drawRoundedRect(QRectF(7, 5, 18, 22), 2, 2)
    _lines(painter, (11, 11, 21, 11), (11, 16, 21, 16), (11, 21, 17, 21))


def _keyboard(painter, color):
    _outline(painter, color, 2)
    painter.drawRoundedRect(QRectF(4, 8, 24, 16), 2, 2)
    _lines(painter, (12, 16, 12, 24), (20, 16, 20, 24))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawRect(QRectF(10, 8, 4, 9))
    painter.drawRect(QRectF(18, 8, 4, 9))


def _pointer(painter, _):
    _polygon(painter, [(9, 4), (9, 25), (14, 20), (17.5, 28), (21, 26.5), (17.5, 19), (24, 19)])


def _pencil(painter, _):
    _polygon(painter, [(6, 26), (8, 19), (22, 5), (27, 10), (13, 24)])


def _eraser(painter, color):
    _polygon(painter, [(4, 20), (16, 8), (25, 17), (17, 25), (9, 25)])
    _outline(painter, color)
    _lines(painter, (15, 26, 28, 26))


def _scissors(painter, color):
    _outline(painter, color)
    painter.drawEllipse(QPointF(9, 24), 3.6, 3.6)
    painter.drawEllipse(QPointF(23, 24), 3.6, 3.6)
    _lines(painter, (11, 21, 22, 5), (21, 21, 10, 5))


def _glue(painter, color):
    painter.drawRoundedRect(QRectF(10, 13, 12, 15), 2, 2)
    _polygon(painter, [(12, 12), (20, 12), (17, 4), (15, 4)])


def _mute(painter, color):
    _outline(painter, color)
    painter.drawEllipse(QPointF(16, 16), 10, 10)
    _lines(painter, (9, 23, 23, 9))


def _fade(painter, color):
    _polygon(painter, [(5, 25), (27, 25), (27, 7)])


def _zoom(painter, color):
    _outline(painter, color)
    painter.drawEllipse(QPointF(14, 13), 8, 8)
    _lines(painter, (20, 19, 27, 27))


def _marquee(painter, color):
    _outline(painter, color, 2)
    _lines(painter, (16, 4, 16, 28), (4, 16, 28, 16))


def _audio(painter, color):
    _outline(painter, color)
    heights = (3, 7, 11, 5, 9, 4)
    _lines(painter, *((6 + 4 * index, 16 - height, 6 + 4 * index, 16 + height) for index, height in enumerate(heights)))


def _drums(painter, color):
    _outline(painter, color)
    painter.drawEllipse(QRectF(6, 9, 20, 8))
    _lines(painter, (6, 13, 6, 22), (26, 13, 26, 22), (4, 3, 14, 11), (28, 3, 18, 11))
    painter.drawArc(QRectF(6, 18, 20, 8), 180 * 16, 180 * 16)


def _power(painter, color):
    _outline(painter, color, 3)
    painter.drawArc(QRectF(8, 8, 16, 16), 125 * 16, 290 * 16)
    _lines(painter, (16, 5, 16, 14))


def _velocity(painter, color):
    _outline(painter, color)
    _lines(painter, (6, 26, 6, 17), (13, 26, 13, 7), (20, 26, 20, 12), (27, 26, 27, 20))


def _list(painter, color):
    _outline(painter, color)
    _lines(painter, (5, 8, 27, 8), (5, 16, 27, 16), (5, 24, 27, 24))


def _bus(painter, color):
    _outline(painter, color)
    _lines(painter, (5, 9, 13, 16), (5, 23, 13, 16), (13, 16, 26, 16))
    _polygon(painter, [(22, 11), (28, 16), (22, 21)])


DRAWINGS = {
    "forward": _forward, "back": _back, "metronome": _metronome, "count_in": _count_in, "library": _library,
    "inspector": _inspector, "mixer": _mixer, "editors": _editors, "controls": _controls, "automation": _automation,
    "browser": _browser, "notes": _notes, "keyboard": _keyboard, "pointer": _pointer, "pencil": _pencil,
    "eraser": _eraser, "scissors": _scissors, "glue": _glue, "mute": _mute, "fade": _fade, "zoom": _zoom,
    "marquee": _marquee, "velocity": _velocity, "list": _list, "audio": _audio, "drums": _drums, "power": _power, "bus": _bus,
    "play": _play, "stop": _stop, "rewind": _rewind, "record": _record,
    "replay": _replay, "cycle": _cycle, "render": _render,
}


def pixmap(name, color="#e3e3e5"):
    return _paint(DRAWINGS[name], color)


def icon(name, color="#e3e3e5", active=None):
    """Return a QIcon; `active` is the colour used while the button is checked."""
    result = QIcon(_paint(DRAWINGS[name], color))
    if active:
        result.addPixmap(_paint(DRAWINGS[name], active), QIcon.Mode.Normal, QIcon.State.On)
    result.addPixmap(_paint(DRAWINGS[name], "#6e6e6e"), QIcon.Mode.Disabled)
    return result
