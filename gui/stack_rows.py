"""Main rows of track stacks in the tracks area: disclosure triangle, switches, volume and an overview of the regions."""

from math import floor

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen, QPolygonF

from app.theme import COLORS as C, palette_color
from gui.controls import fader_position, level_db, meter_gradient

STACK_ROW = 44
STACK_COLOR = 3
INDENT = 9


def paint_volume(painter, rect, level, value):
    """Volume slider of a track header with the live level behind it."""
    groove = QRectF(rect.x(), rect.center().y() - 4, rect.width(), 8)
    painter.setPen(QPen(QColor("#111111"), 1))
    painter.setBrush(QColor("#1d1d1f"))
    painter.drawRoundedRect(groove, 4, 4)
    if level > 1e-4:
        bar = groove.adjusted(1, 1, -1, -1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(meter_gradient(bar.left(), bar.left() + bar.width() * fader_position(0), vertical=False))
        painter.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * fader_position(level_db(level)), bar.height()), 3, 3)
    painter.setPen(QPen(QColor("#1b1b1b"), 1))
    painter.setBrush(QColor("#d2d2d5"))
    painter.drawEllipse(QPointF(groove.x() + 6 + (groove.width() - 12) * fader_position(value), groove.center().y()), 7, 7)


class StackRows:
    """Mixin for ArrangementTimeline. The main row of a stack lies above its first track."""

    def stack_path(self, row):
        """The stacks around a track, the outermost first."""
        groups = self.arrangement.groups
        return [key for key in reversed(self.arrangement.bus_path(self.arrangement.tracks[row].group))
                if key in groups and groups[key].stack]

    def stack_of(self, row):
        """The bus of the innermost stack that holds a track, or None."""
        return next(reversed(self.stack_path(row)), None)

    def stack_heads(self):
        """Return {bus: (first track row, depth)} of the main rows that show, from top to bottom."""
        heads, groups = {}, self.arrangement.groups
        for row in range(len(self.arrangement.tracks)):
            for depth, key in enumerate(self.stack_path(row)):
                heads.setdefault(key, (row, depth))
                if groups[key].collapsed:
                    break
        return heads

    def row_shown(self, row):
        collapsed = any(self.arrangement.groups[key].collapsed for key in self.stack_path(row))
        return self.show_hidden or not (self.arrangement.tracks[row].hidden or collapsed)

    def shown_rows(self):
        return [row for row in range(len(self.arrangement.tracks)) if self.row_shown(row)]

    def places(self):
        """Yield (offset, row, bus) from top to bottom. `bus` is set for the main row of a stack."""
        offset, heads = 0, self.stack_heads()
        for row in range(len(self.arrangement.tracks)):
            for key in [key for key, (first, _) in heads.items() if first == row]:
                yield offset, row, key
                offset += STACK_ROW
            if self.row_shown(row):
                yield offset, row, None
                offset += self.row_height(row)

    def rows_height(self):
        return sum(map(self.row_height, self.shown_rows())) + len(self.stack_heads()) * STACK_ROW

    def y(self, track):
        """Top of a track. A hidden track takes no room."""
        offset = track * self.lane
        if self.arrangement is not None:
            rows = range(min(track, len(self.arrangement.tracks)))
            offset += sum(self.row_height(row) - self.lane if self.row_shown(row) else -self.lane for row in rows)
            offset += sum(row <= track for row, _ in self.stack_heads().values()) * STACK_ROW
        return self.ruler + offset - self.verticalScrollBar().value()

    def track_at(self, y):
        """The track at a height. The main row of a stack counts as the shown track below it."""
        offset = y - self.ruler + self.verticalScrollBar().value()
        if offset < 0:
            return floor(offset / self.lane)
        for top, row, bus in self.places():
            if bus is None and offset < top + self.row_height(row):
                return row
        return len(self.arrangement.tracks) + floor((offset - self.rows_height()) / self.lane)

    def gap_at(self, y):
        """The row in front of which a dragged track would land."""
        return next((row for row in self.shown_rows() if y < self.y(row) + self.lane / 2), len(self.arrangement.tracks))

    def stack_top(self, key):
        offset = next(top for top, _, bus in self.places() if bus == key)
        return self.ruler + offset - self.verticalScrollBar().value()

    def stack_at(self, y):
        """The bus whose main row lies at a height, or None."""
        offset = y - self.ruler + self.verticalScrollBar().value()
        return next((bus for top, _, bus in self.places() if bus is not None and top <= offset < top + STACK_ROW), None)

    def stack_rects(self, key):
        y, inset = self.stack_top(key), min(4, self.stack_heads()[key][1]) * INDENT
        rects = {"fold": QRectF(6 + inset, y + 11, 20, 20), "name": QRectF(30 + inset, y, 100 - inset, STACK_ROW),
                 "volume": QRectF(178, y + 12, 76, 18)}
        for index, switch in enumerate(("mute", "solo")):
            rects[switch] = QRectF(130 + index * 23, y + 12, 21, 20)
        return rects

    # -------------------------------------------------------------- painting
    def paint_stack_lanes(self, painter, width):
        """The regions of all members, drawn small as in a closed folder."""
        model = self.arrangement
        for key in self.stack_heads():
            y = self.stack_top(key)
            painter.fillRect(QRectF(self.header, y, width - self.header, STACK_ROW - 1), QColor("#29292c"))
            members = [(row, track) for row, track in enumerate(model.tracks) if key in model.bus_path(track.group)]
            height = min(9, (STACK_ROW - 10) / len(members))
            painter.setPen(Qt.PenStyle.NoPen)
            for index, (row, track) in enumerate(members):
                shade = palette_color(row if track.color is None else track.color)
                for clip in track.clips:
                    painter.setBrush(QColor("#6a6a6e") if clip.mute else shade.darker(115))
                    painter.drawRoundedRect(QRectF(self.x(clip.beat), y + 5 + index * height,
                                                   max(2, model.region_beats(clip) * self.scale - 1),
                                                   max(1.5, height - 1.5)), 2, 2)
            painter.setPen(QColor(C["border"]))
            painter.drawLine(QLineF(self.header, y + STACK_ROW - 1, width, y + STACK_ROW - 1))

    def paint_stack_headers(self, painter):
        for key in self.stack_heads():
            bus, rects, y = self.arrangement.groups[key], self.stack_rects(key), self.stack_top(key)
            painter.fillRect(QRectF(0, y, self.header, STACK_ROW - 1), QColor("#434348"))
            inset = rects["fold"].x() - 6
            painter.fillRect(QRectF(0, y, inset, STACK_ROW), palette_color(STACK_COLOR).darker(190))
            painter.fillRect(QRectF(inset, y, 4, STACK_ROW - 1), palette_color(STACK_COLOR))
            middle = rects["fold"].center()
            points = ((-3, -5), (4, 0), (-3, 5)) if bus.collapsed else ((-5, -3), (5, -3), (0, 4))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#d6d6da"))
            painter.drawPolygon(QPolygonF([middle + QPointF(*point) for point in points]))
            font = QFont(self.font())
            font.setPixelSize(13)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(rects["name"], Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                self.stack_name(key), Qt.TextElideMode.ElideRight, int(rects["name"].width()) - 6))
            font.setPixelSize(11)
            painter.setFont(font)
            for switch, active in (("mute", bus.mute), ("solo", self.stack_soloed(key))):
                painter.setPen(QPen(QColor("#1c1c1e"), 1))
                painter.setBrush(QColor(C[switch] if active else "#55555a"))
                painter.drawRoundedRect(rects[switch], 4, 4)
                painter.setPen(QColor("#101010" if active else "#f0f0f0"))
                painter.drawText(rects[switch], Qt.AlignmentFlag.AlignCenter, switch[0].upper())
            painter.setPen(QColor(C["border"]))
            painter.drawLine(QLineF(0, y + STACK_ROW - 1, self.header, y + STACK_ROW - 1))

    def paint_stack_meters(self, painter):
        for key in self.stack_heads():
            level = self.view.stack_level(key) if self.view is not None and self.levels is not None else 0
            paint_volume(painter, self.stack_rects(key)["volume"], level, self.arrangement.groups[key].gain_db)

    def stack_name(self, key):
        return self.arrangement.groups[key].name or f"Stack {key}"

    def stack_soloed(self, key):
        return all(track.solo for track in self.arrangement.tracks if key in self.arrangement.bus_path(track.group))

    # ----------------------------------------------------------------- mouse
    def press_stack(self, key, point, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.view.stack_menu(key, event.globalPosition().toPoint())
            return None
        if event.button() != Qt.MouseButton.LeftButton:
            return None
        hit = next((name for name, rect in self.stack_rects(key).items() if rect.contains(point)), None)
        if hit == "fold":
            self.view.toggle_stack(key)
        elif hit == "mute":
            self.view.set_bus(key, {"mute": not self.arrangement.groups[key].mute})
        elif hit == "solo":
            self.view.solo_stack(key, not self.stack_soloed(key))
        return hit
