"""Take lanes: an open take folder shows every recording below its track. Swiping over a lane builds the comp."""

from math import floor

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPen

from app.theme import COLORS as C, palette_color
from gui.takes import take_view

TAKE_ROW = 34


class TakeLanes:
    """Mixin for ArrangementTimeline."""

    def take_count(self, row):
        track = self.arrangement.tracks[row]
        if not track.takes_open:
            return 0
        return max((len(clip.take_list) for clip in track.clips if not clip.is_midi), default=0)

    def row_height(self, row):
        return self.lane + self.take_count(row) * TAKE_ROW

    def take_at(self, point):
        """(track, take number) of the lane at a point, or None."""
        row = self.track_at(point.y())
        if not self.valid_row(row) or point.x() < self.header:
            return None
        number = floor((point.y() - self.y(row) - self.lane) / TAKE_ROW)
        return (row, number) if 0 <= number < self.take_count(row) else None

    def takes_handle(self, rect):
        """The disclosure triangle in the title of a region with takes."""
        return QRectF(rect.x(), rect.y(), 18, 16)

    def paint_take_lanes(self, painter, row, width):
        track = self.arrangement.tracks[row]
        shade = palette_color(row if track.color is None else track.color)
        for number in range(self.take_count(row)):
            y = self.y(row) + self.lane + number * TAKE_ROW
            painter.fillRect(QRectF(self.header, y, width - self.header, TAKE_ROW - 1), QColor("#202022"))
            for clip in track.clips:
                if clip.is_midi or number >= len(clip.take_list) or (view := take_view(self.arrangement, clip, number)) is None:
                    continue
                if view.source_key not in self.peaks and self.view is not None:
                    self.view.load_clip_peaks([view])
                heard = number == clip.take
                area = QRectF(self.x(view.beat), y + 2, max(4, self.arrangement.clip_beats(view) * self.scale), TAKE_ROW - 5)
                painter.setPen(QPen(QColor("#0e0e10"), 1))
                painter.setBrush(shade.darker(130) if heard else QColor("#3a3a3e"))
                painter.drawRoundedRect(area, 3, 3)
                if (peaks := self.peaks.get(view.source_key)) is not None and len(peaks):
                    self.paint_wave(painter, view, peaks, area.adjusted(1, 2, -1, -2),
                                    QColor("#f2f2f4" if heard else "#85858c"))
        gesture = self.gesture
        if gesture is not None and gesture.kind == "swipe" and gesture.row == row and gesture.target:
            first, last = gesture.target
            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.setBrush(QColor(255, 255, 255, 60))
            painter.drawRect(QRectF(self.x(first), self.y(row) + self.lane + gesture.index * TAKE_ROW + 1,
                                    (last - first) * self.scale, TAKE_ROW - 3))

    def paint_take_names(self, painter, row):
        clips = [clip for clip in self.arrangement.tracks[row].clips if not clip.is_midi and clip.take_list]
        for number in range(self.take_count(row)):
            y = self.y(row) + self.lane + number * TAKE_ROW
            name = next(clip.takes[number].name for clip in clips if number < len(clip.takes))
            painter.fillRect(QRectF(0, y, self.header, TAKE_ROW - 1), QColor("#303034"))
            painter.setPen(QColor(C["text_dim"]))
            painter.drawText(QRectF(34, y, self.header - 44, TAKE_ROW - 1), Qt.AlignmentFlag.AlignVCenter,
                             painter.fontMetrics().elidedText(f"{number + 1}   {name}", Qt.TextElideMode.ElideRight,
                                                              self.header - 46))
