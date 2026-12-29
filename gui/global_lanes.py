"""Global tracks below the ruler: markers, tempo with signatures, and chords."""

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF

from app.theme import COLORS as C, palette_color

RULER_HEIGHT = 46
MARKER_LANE = 24
GLOBAL_LANES = 3
LANE_NAMES = {"marker": "Marker", "tempo": "Tempo  ·  Signature", "chord": "Chord"}


class GlobalLanes:
    def global_lane(self, point):
        index = int((point.y() - RULER_HEIGHT) // MARKER_LANE)
        return tuple(LANE_NAMES)[max(0, min(GLOBAL_LANES - 1, index))]

    def global_event(self, point):
        """The marker or chord at a point."""
        spans = self.marker_spans if self.global_lane(point) == "marker" else self.chord_spans
        return next((event for event, left, right in spans(self.viewport().width()) if left <= point.x() < right), None)

    def event_spans(self, events, width):
        events, gesture = list(events), self.gesture
        if gesture is not None and gesture.kind == "marker" and gesture.target is not None:
            events = [event if event is not gesture.data["marker"]
                      else event.model_copy(update={"beat": gesture.target}) for event in events]
        events.sort(key=lambda event: event.beat)
        for index, event in enumerate(events):
            right = self.x(events[index + 1].beat) if index + 1 < len(events) else width + 10
            if right > self.header and self.x(event.beat) < width:
                yield event, self.x(event.beat), right

    def marker_spans(self, width):
        return self.event_spans(self.arrangement.markers, width)

    def chord_spans(self, width):
        return self.event_spans(self.arrangement.chords, width)

    def paint_global_lanes(self, painter, width):
        painter.fillRect(self.header, RULER_HEIGHT, width - self.header, MARKER_LANE, QColor("#262628"))
        self.paint_tempo_lane(painter, RULER_HEIGHT + MARKER_LANE, width)
        for marker, left, right in self.marker_spans(width):
            self.paint_event(painter, marker.name, palette_color(marker.color), left, right, RULER_HEIGHT)
        top = RULER_HEIGHT + MARKER_LANE * 2
        painter.fillRect(self.header, top, width - self.header, MARKER_LANE, QColor("#262628"))
        for chord, left, right in self.chord_spans(width):
            # One hue per root, darker for minor thirds.
            minor = 3 in {pitch - chord.root for pitch in chord.pitches}
            self.paint_event(painter, chord.name, QColor.fromHsvF(chord.root * 7 % 12 / 12, 0.42, 0.56 if minor else 0.74),
                             left, right, top)

    def paint_event(self, painter, name, shade, left, right, top):
        painter.setPen(QPen(shade.darker(170), 1))
        painter.setBrush(shade.darker(120))
        box = QRectF(left, top + 2, max(6, right - left - 1), MARKER_LANE - 5)
        painter.drawRoundedRect(box, 3, 3)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(box.adjusted(6, 0, -3, 0), Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, max(0, int(box.width() - 9))))

    def paint_global_names(self, painter):
        painter.setPen(QColor(C["text_dim"]))
        for index, name in enumerate(LANE_NAMES.values()):
            painter.drawText(QRectF(12, RULER_HEIGHT + index * MARKER_LANE, self.header - 20, MARKER_LANE),
                             Qt.AlignmentFlag.AlignVCenter, name)

    def paint_tempo_lane(self, painter, top, width):
        clock = self.arrangement.clock
        events = sorted(set(clock.marks + clock.starts))
        painter.fillRect(self.header, top, width - self.header, MARKER_LANE, QColor("#203441"))
        self.paint_tempo_curve(painter, clock, top, width)
        for index, beat in enumerate(events):
            left = self.x(beat)
            right = self.x(events[index + 1]) if index + 1 < len(events) else width
            if right <= self.header or left >= width:
                continue
            n, d = clock.meter(beat)
            painter.setPen(QColor("#91d8f6"))
            painter.drawLine(QLineF(left, top, left, top + MARKER_LANE))
            x = max(left, self.header)
            painter.drawText(QRectF(x + 6, top, max(0, right - x - 8), MARKER_LANE), Qt.AlignmentFlag.AlignVCenter,
                             f"{clock.bpm_at(beat):g} BPM   ·   {n}/{d}")

    def paint_tempo_curve(self, painter, clock, top, width):
        low, high = min(clock.tempi), max(clock.tempi)
        if high == low:
            return

        def place(beat, bpm):
            return QPointF(self.x(beat), top + MARKER_LANE - 4 - (bpm - low) / (high - low) * (MARKER_LANE - 8))

        line = []
        for index, (beat, bpm) in enumerate(zip(clock.marks, clock.tempi)):
            line.append(place(beat, bpm))
            if index + 1 < len(clock.marks) and not clock.ramps[index]:
                line.append(place(clock.marks[index + 1], bpm))
        line.append(QPointF(max(width, line[-1].x()), line[-1].y()))
        painter.setPen(QPen(QColor("#3f7c99"), 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(QPolygonF(line))
