"""Tapemouth artwork and UI glyphs drawn on a 32-unit grid."""

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPixmapCache

SIZE = 32


def application_icon():
    return QIcon(str(Path(__file__).parent / "assets" / "tapemouth.ico"))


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
    _outline(painter, color, 2.6)
    for _ in range(2):
        path = QPainterPath(QPointF(5, 15))
        path.quadTo(5, 9, 11, 9)
        path.lineTo(24, 9)
        painter.drawPath(path)
        _lines(painter, (20, 5, 24, 9), (24, 9, 20, 13))
        painter.translate(32, 32)
        painter.rotate(180)


def _render(painter, color):
    _outline(painter, color, 2.6)
    path = QPainterPath(QPointF(3, 16))
    path.cubicTo(7, 16, 6, 6, 10, 6)
    path.cubicTo(15, 6, 13, 26, 18, 26)
    path.cubicTo(22, 26, 21, 12, 24, 12)
    path.cubicTo(26, 12, 26, 16, 29, 16)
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
    # Keep 1 2 3 legible at 16 px without relying on the system font.
    _outline(painter, color)
    _lines(painter, (3, 12, 6, 9), (6, 9, 6, 23))
    two = QPainterPath(QPointF(11, 12))
    two.cubicTo(11, 7, 18, 8, 18, 12)
    two.cubicTo(18, 16, 11, 18, 11, 23)
    two.lineTo(18, 23)
    painter.drawPath(two)
    three = QPainterPath(QPointF(23, 9))
    three.lineTo(29, 9)
    three.lineTo(24, 15)
    three.cubicTo(31, 14, 31, 25, 23, 23)
    painter.drawPath(three)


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
    _polygon(painter, [(4, 7), (13, 7), (16, 10), (28, 10), (28, 25), (4, 25)])
    _lines(painter, (4, 14, 28, 14))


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
    _polygon(painter, [(5, 27), (7, 19), (19, 7), (25, 13), (13, 25)])
    _polygon(painter, [(21, 5), (24, 2), (30, 8), (27, 11)])


def _eraser(painter, color):
    _outline(painter, color)
    _polygon(painter, [(4, 19), (18, 5), (27, 14), (15, 26), (11, 26)])
    _lines(painter, (15, 26, 28, 26))
    painter.setBrush(color)
    _polygon(painter, [(11, 12), (18, 5), (27, 14), (20, 21)])


def _scissors(painter, color):
    _outline(painter, color)
    painter.drawEllipse(QPointF(9, 24), 3.6, 3.6)
    painter.drawEllipse(QPointF(23, 24), 3.6, 3.6)
    _lines(painter, (11, 21, 22, 5), (21, 21, 10, 5))


def _glue(painter, color):
    _polygon(painter, [(11, 10), (21, 10), (18, 3), (14, 3)])
    _outline(painter, color)
    painter.drawRoundedRect(QRectF(9, 13, 14, 15), 3, 3)
    _lines(painter, (10, 20, 22, 20))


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
    _outline(painter, color)
    painter.translate(16, 16)
    for _ in range(4):
        _lines(painter, (-11, -6, -11, -11), (-11, -11, -6, -11), (-1, -11, 1, -11))
        painter.rotate(90)


def _new_track(painter, color):
    _outline(painter, color, 2.8)
    _lines(painter, (5, 16, 27, 16), (16, 5, 16, 27))


def _catch(painter, color):
    _polygon(painter, [(16, 4), (28, 4), (28, 10), (22, 16), (16, 10)])
    _outline(painter, color, 2.6)
    _lines(painter, (22, 14, 22, 27), (4, 19, 15, 19), (10, 14, 15, 19), (10, 24, 15, 19))


def _zoom_x(painter, color):
    _outline(painter, color)
    _lines(painter, (4, 16, 28, 16), (10, 10, 4, 16), (10, 22, 4, 16),
           (22, 10, 28, 16), (22, 22, 28, 16))


def _zoom_y(painter, color):
    painter.translate(32, 0)
    painter.rotate(90)
    _zoom_x(painter, color)


def _audio(painter, color):
    _outline(painter, color)
    heights = (3, 7, 11, 5, 9, 4)
    _lines(painter, *((6 + 4 * index, 16 - height, 6 + 4 * index, 16 + height) for index, height in enumerate(heights)))


def _drums(painter, color):
    _outline(painter, color)
    painter.drawEllipse(QRectF(6, 9, 20, 8))
    _lines(painter, (6, 13, 6, 22), (26, 13, 26, 22), (4, 3, 14, 11), (28, 3, 18, 11))
    painter.drawArc(QRectF(6, 18, 20, 8), 180 * 16, 180 * 16)


def _microphone(painter, color):
    painter.drawRoundedRect(QRectF(11, 3, 10, 16), 5, 5)
    _outline(painter, color)
    painter.drawArc(QRectF(7, 5, 18, 18), 180 * 16, 180 * 16)
    _lines(painter, (16, 23, 16, 28), (11, 28, 21, 28))


def _bass(painter, color):
    for x, y, radius in ((9, 13, 3.2), (25, 10, 1.9), (25, 17, 1.9)):
        painter.drawEllipse(QPointF(x, y), radius, radius)
    _outline(painter, color, 2.8)
    path = QPainterPath(QPointF(7, 13))
    path.cubicTo(6, 4, 20, 3, 20, 13)
    path.cubicTo(20, 20, 13, 25, 7, 27)
    painter.drawPath(path)


def _guitar(painter, color):
    painter.translate(16, 16)
    painter.rotate(45)
    body = QPainterPath(QPointF(0, -5))
    body.cubicTo(10, -5, 4, 1, 7, 4)
    body.cubicTo(12, 9, 9, 16, 0, 16)
    body.cubicTo(-9, 16, -12, 9, -7, 4)
    body.cubicTo(-4, 1, -10, -5, 0, -5)
    body.addEllipse(QPointF(0, 4), 3, 3)
    painter.drawPath(body)
    painter.drawRoundedRect(QRectF(-3.5, -17, 7, 7), 2, 2)
    _outline(painter, color, 3.5)
    _lines(painter, (0, -12, 0, -3))


def _synth(painter, color):
    _outline(painter, color, 2.8)
    painter.drawPolyline([QPointF(x, y) for x, y in (
        (3, 16), (6, 16), (6, 7), (16, 7), (16, 25), (26, 25), (26, 16), (29, 16))])


def _pad(painter, color):
    _polygon(painter, [(3, 11), (16, 4), (29, 11), (16, 18)])
    _outline(painter, color)
    for y in (16, 21):
        _lines(painter, (4, y, 16, y + 6), (16, y + 6, 28, y))


def _fx(painter, _):
    for x, y, r in ((12, 18, 11), (24, 7, 5.5), (25, 24, 4)):
        path = QPainterPath(QPointF(x, y - r))
        for dx, dy in ((r, 0), (0, r), (-r, 0), (0, -r)):
            path.quadTo(x, y, x + dx, y + dy)
        painter.drawPath(path)


def _sampler(painter, color):
    _outline(painter, color)
    for x, y in ((5, 5), (18, 5), (5, 18)):
        painter.drawRoundedRect(QRectF(x, y, 9, 9), 2, 2)
    painter.setBrush(color)
    painter.drawRoundedRect(QRectF(18, 18, 9, 9), 2, 2)


def _tape(painter, color):
    _outline(painter, color)
    painter.drawRoundedRect(QRectF(3, 7, 26, 18), 3, 3)
    for x in (11, 21):
        painter.drawEllipse(QPointF(x, 15), 3, 3)
    _lines(painter, (11, 22, 21, 22))


def _reverb(painter, color):
    _outline(painter, color, 2.6)
    for x, h in ((4, 3), (9, 11), (14, 8), (19, 5), (24, 3), (29, 1)):
        _lines(painter, (x, 16 - h, x, 16 + h))


def _output(painter, color):
    _polygon(painter, [(3, 11), (9, 11), (16, 5), (16, 27), (9, 21), (3, 21)])
    _outline(painter, color)
    for r in (8, 14):
        painter.drawArc(QRectF(14 - r, 16 - r, 2 * r, 2 * r), -42 * 16, 84 * 16)


def _download(painter, color):
    _outline(painter, color)
    _lines(painter, (16, 4, 16, 19), (10, 13, 16, 19), (22, 13, 16, 19),
           (5, 21, 5, 26), (5, 26, 27, 26), (27, 26, 27, 21))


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
    _lines(painter, (5, 9, 13, 16), (5, 23, 13, 16), (13, 16, 27, 16),
           (21, 10, 27, 16), (21, 22, 27, 16))


DRAWINGS = {
    "forward": _forward, "back": _back, "metronome": _metronome, "count_in": _count_in, "library": _library,
    "inspector": _inspector, "mixer": _mixer, "editors": _editors, "controls": _controls, "automation": _automation,
    "browser": _browser, "notes": _notes, "keyboard": _keyboard, "pointer": _pointer, "pencil": _pencil,
    "eraser": _eraser, "scissors": _scissors, "glue": _glue, "mute": _mute, "fade": _fade, "zoom": _zoom,
    "marquee": _marquee, "velocity": _velocity, "list": _list, "audio": _audio, "drums": _drums, "power": _power, "bus": _bus,
    "play": _play, "stop": _stop, "rewind": _rewind, "record": _record,
    "replay": _replay, "cycle": _cycle, "render": _render,
    "new_track": _new_track, "catch": _catch, "zoom_x": _zoom_x, "zoom_y": _zoom_y,
    "microphone": _microphone, "bass": _bass, "guitar": _guitar, "synth": _synth, "pad": _pad, "fx": _fx,
    "sampler": _sampler, "tape": _tape, "reverb": _reverb, "output": _output, "download": _download,
}


def pixmap(name, color="#e3e3e5", size=SIZE, ratio=1.0):
    """Render at the target pixel density and share the result across track headers and channel strips."""
    key = f"tapemouth/{name}/{color}/{size}/{ratio}"
    cached = QPixmapCache.find(key)
    if cached is not None:
        return cached
    pixels = round(size * ratio)
    result = QPixmap(pixels, pixels)
    result.fill(Qt.GlobalColor.transparent)
    with QPainter(result) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(pixels / SIZE, pixels / SIZE)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        DRAWINGS[name](painter, QColor(color))
    result.setDevicePixelRatio(ratio)
    QPixmapCache.insert(key, result)
    return result


def icon(name, color="#e3e3e5", active=None):
    """Return a QIcon; `active` is the colour used while the button is checked."""
    result = QIcon(pixmap(name, color, 80))
    if active:
        result.addPixmap(pixmap(name, active, 80), QIcon.Mode.Normal, QIcon.State.On)
    result.addPixmap(pixmap(name, "#6e6e6e", 80), QIcon.Mode.Disabled)
    return result
