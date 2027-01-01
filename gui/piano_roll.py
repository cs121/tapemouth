"""Piano Roll editor for the selected MIDI region, with a velocity lane below the notes."""

from math import ceil, floor
from random import Random

from PySide6.QtCore import QLineF, QPointF, QRect, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractScrollArea, QApplication, QComboBox, QFrame, QLabel, QMenu, QSlider, QToolButton, QVBoxLayout,
)

from app.theme import COLORS as C, palette_color
from gui.chrome import caption, editor_tabs, info_label, local_bar, menu_button, tool_buttons
from gui.midi_transform import TransformDialog
from models.arrangement import (
    NEUTRAL, MAX_NOTES, QUANTIZE_STEPS, TOUCH_RANGE, TOUCH_REST, TOUCHES, MidiNote, NoteTouch, overlaid,
)
from models.instrument import note_name

RULER = 24
VELOCITY_LANE = 70
BLACK = {1, 3, 6, 8, 10}
SHORTEST = 1 / 64
CELLS = 48  # drawn controller values per beat
LANES = {"velocity": "Velocity", "pitch_bend": "Pitch Bend", "modulation": "Modulation", "aftertouch": "Aftertouch",
         "expression": "Expression", "breath": "Breath", "cc_64": "Sustain (CC 64)", "cc_7": "Volume (CC 7)",
         "cc_10": "Pan (CC 10)", "cc_74": "Filter Cutoff (CC 74)",
         "note_bend": "Note Bend", "note_pressure": "Note Pressure", "note_slide": "Note Slide"}
TOUCH_LANES = {"note_bend": "bend", "note_pressure": "pressure", "note_slide": "slide"}  # of each note alone
BEND_SHOWN = 12 / TOUCH_RANGE  # the lane of the note bend reaches an octave up and down
TOOLS = (("pointer", "Pointer: select, move and resize notes"), ("pencil", "Pencil: draw notes"),
         ("eraser", "Eraser: delete notes"), ("velocity", "Velocity: drag notes up or down"))

BENDS = ("pitch_bend", "note_bend")


def velocity_color(velocity):
    """Blue for soft notes over green and yellow to red for loud notes."""
    return QColor.fromHsvF(max(0, 0.66 - velocity / 127 * 0.66), 0.62, 0.9)


class PianoCanvas(QAbstractScrollArea):
    committed = Signal(object, object)
    curve_drawn = Signal(str, object)
    seeked = Signal(float)
    auditioned = Signal(int, int)
    keyed = Signal(int, bool)
    selection_changed = Signal()

    def __init__(self, roll):
        super().__init__()
        self.roll = roll
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.scale = 96.0
        self.row_height = 15
        self.selected = set()
        self.draft = None
        self.drag = None
        self.lasso = None
        self.tool = "pointer"
        self.lane = "velocity"
        self.stroke = {}  # {cell: value} while a controller curve is drawn
        self.backing = None
        self.playhead = None
        self.pressed_key = None
        self.last_length = 0.25
        self.last_velocity = 96

    # -------------------------------------------------------------- geometry
    @property
    def keys(self):
        return 112 if self.roll.drums else 58

    @property
    def grid_bottom(self):
        return self.viewport().height() - VELOCITY_LANE

    def refresh(self):
        viewport, clip = self.viewport(), self.roll.clip
        if clip is not None:
            length = (clip.beat + clip.beats + 4 * self.roll.model.bar_beats) * self.scale
            bar = self.horizontalScrollBar()
            bar.setPageStep(max(1, viewport.width() - self.keys))
            bar.setSingleStep(24)
            bar.setRange(0, max(0, round(length - viewport.width() + self.keys)))
            bar = self.verticalScrollBar()
            bar.setPageStep(max(1, self.grid_bottom - RULER))
            bar.setSingleStep(self.row_height)
            bar.setRange(0, max(0, 128 * self.row_height - self.grid_bottom + RULER))
        self.redraw()

    def redraw(self):
        self.backing = None
        self.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def scrollContentsBy(self, dx, dy):
        self.redraw()

    def x(self, beat):
        return self.keys + beat * self.scale - self.horizontalScrollBar().value()

    def beat(self, x):
        return (x - self.keys + self.horizontalScrollBar().value()) / self.scale

    def y(self, pitch):
        return RULER + (127 - pitch) * self.row_height - self.verticalScrollBar().value()

    def pitch(self, y):
        return max(0, min(127, 127 - floor((y - RULER + self.verticalScrollBar().value()) / self.row_height)))

    def notes(self):
        return self.roll.clip.notes if self.draft is None else self.draft

    def project_beat(self, start):
        clip = self.roll.clip
        return clip.beat + clip.quantized(start) - clip.offset

    def note_rect(self, note):
        return QRectF(self.x(self.project_beat(note.start)), self.y(note.pitch), max(3, note.length * self.scale),
                      self.row_height - 1)

    def grid(self, beat):
        step = self.roll.step
        return beat if step is None else floor(beat / step + 0.5) * step

    def frame_region(self):
        """Scroll to the region and to the middle of its notes."""
        clip = self.roll.clip
        width = self.viewport().width() - self.keys
        if width > 100:
            self.scale = max(24, min(260, (width - 40) / max(1, min(clip.beats, 16))))
        self.refresh()
        self.horizontalScrollBar().setValue(max(0, round(clip.beat * self.scale - 16)))
        pitches = [note.pitch for note in clip.notes] or [42 if self.roll.drums else 60]
        middle = (min(pitches) + max(pitches)) / 2
        self.verticalScrollBar().setValue(round((127 - middle) * self.row_height - (self.grid_bottom - RULER) / 2))

    # -------------------------------------------------------------- painting
    def paintEvent(self, event):
        viewport = self.viewport()
        ratio = viewport.devicePixelRatioF()
        if self.backing is None:
            self.backing = QPixmap(viewport.size() * ratio)
            self.backing.setDevicePixelRatio(ratio)
            painter = QPainter(self.backing)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            font = QFont(self.font())
            font.setPixelSize(10)
            painter.setFont(font)
            self.paint_content(painter, viewport.width(), viewport.height())
            painter.end()
        painter = QPainter(viewport)
        painter.drawPixmap(0, 0, self.backing)
        if self.playhead is not None and self.roll.clip is not None and self.x(self.playhead) >= self.keys:
            painter.setPen(QPen(QColor(C["playhead"]), 1.2))
            painter.drawLine(QLineF(self.x(self.playhead), 0, self.x(self.playhead), viewport.height()))

    def paint_content(self, painter, width, height):
        painter.fillRect(0, 0, width, height, QColor(C["content"]))
        clip = self.roll.clip
        if clip is None:
            painter.setPen(QColor(C["text_dim"]))
            painter.drawText(QRectF(0, 0, width, height), Qt.AlignmentFlag.AlignCenter,
                             "Select a MIDI region, or double-click an instrument track to create one.")
            return
        bottom = self.grid_bottom
        painter.save()
        painter.setClipRect(self.keys, RULER, width - self.keys, bottom - RULER)
        scale = self.roll.model.scale_pitches if self.roll.show_scale else None
        first, last = self.pitch(bottom), self.pitch(RULER)
        for pitch in range(first, last + 1):
            shade = "#2f2f33" if pitch % 12 not in BLACK else "#28282b"
            if scale is not None and pitch % 12 not in scale:
                shade = "#1d1d1f"
            y = self.y(pitch)
            painter.fillRect(QRectF(self.keys, y, width, self.row_height), QColor(shade))
            painter.setPen(QColor("#45454a" if pitch % 12 == 0 else "#232325"))
            painter.drawLine(QPointF(self.keys, y + self.row_height), QPointF(width, y + self.row_height))
        self.paint_grid(painter, width, RULER, bottom)
        left, right = self.x(clip.beat), self.x(clip.beat + clip.beats)
        painter.fillRect(QRectF(self.keys, RULER, max(0, left - self.keys), bottom), QColor(0, 0, 0, 90))
        painter.fillRect(QRectF(right, RULER, max(0, width - right), bottom), QColor(0, 0, 0, 90))
        if self.roll.show_ghosts and self.roll.position is not None:
            self.paint_ghosts(painter, width)
        for index, note in enumerate(self.notes()):
            self.paint_note(painter, note, index in self.selected, left, right)
        if self.lasso is not None:
            painter.setPen(QPen(QColor("#ffffff"), 1, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(120, 170, 255, 45))
            painter.drawRect(self.lasso)
        painter.restore()
        self.paint_lane(painter, width, bottom, height)
        self.paint_ruler(painter, width, left, right)
        self.paint_keys(painter, first, last, bottom)

    def paint_grid(self, painter, width, top, bottom):
        model = self.roll.model
        start, end = max(0, self.beat(self.keys)), self.beat(width)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for _, first, last, step in model.clock.bars(start, end):
            for size, tint in ((self.roll.step, "#333337"), (step, "#3d3d42"), (last - first, "#5e5e65")):
                if not size or (self.scale * size < 7 and size != last - first):
                    continue
                painter.setPen(QColor(tint))
                for tick in range(ceil((last - first) / size)):
                    x = round(self.x(first + tick * size))
                    painter.drawLine(x, round(top), x, round(bottom))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    def paint_ghosts(self, painter, width):
        """Draw translucent background notes from other unmuted, visible MIDI tracks."""
        active_row = self.roll.position[0]
        start_beat, end_beat = max(0.0, self.beat(self.keys)), self.beat(width)
        for row, track in enumerate(self.roll.model.tracks):
            if row == active_row or track.mute or track.hidden or track.kind != "instrument":
                continue
            base = palette_color(row if track.color is None else track.color)
            fill = QColor(base.red(), base.green(), base.blue(), 42)
            border = QColor(base.red(), base.green(), base.blue(), 75)
            painter.setBrush(fill)
            painter.setPen(QPen(border, 0.8))
            for other in track.clips:
                if not other.is_midi or other.mute:
                    continue
                if other.beat + other.beats < start_beat or other.beat > end_beat:
                    continue
                for note in other.notes:
                    nb = other.beat + other.quantized(note.start) - other.offset
                    rect = QRectF(self.x(nb), self.y(note.pitch), max(3, note.length * self.scale), self.row_height - 1)
                    if rect.right() >= self.keys and rect.left() <= width:
                        painter.drawRoundedRect(rect, 2.0, 2.0)

    def paint_note(self, painter, note, selected, left, right):
        rect = self.note_rect(note)
        tint = velocity_color(note.velocity)
        if rect.left() < left - 1 or rect.left() >= right:
            tint.setAlpha(70)
        painter.setPen(QPen(QColor("#ffffff") if selected else tint.darker(210), 1.4 if selected else 1))
        painter.setBrush(tint.lighter(118) if selected else tint)
        painter.drawRoundedRect(rect, 2.5, 2.5)
        if rect.width() > 12:
            painter.setPen(QPen(tint.darker(170), 1.2))
            middle = rect.center().y()
            painter.drawLine(QPointF(rect.left() + 3, middle),
                             QPointF(rect.left() + 3 + (rect.width() - 6) * note.velocity / 127, middle))
        if rect.width() > 30 and self.row_height >= 13:
            painter.setPen(QColor("#141416"))
            painter.drawText(rect.adjusted(4, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, note_name(note.pitch))

        if note.touch is not None and note.touch.bend:
            line, level = [QPointF(rect.left(), rect.center().y())], rect.center().y()
            for point in note.touch.bend:
                if point.beat >= note.length:
                    break
                x = rect.left() + point.beat * self.scale
                line.append(QPointF(x, level))
                level = rect.center().y() - point.value * TOUCH_RANGE * self.row_height
                line.append(QPointF(x, level))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#c58af9"), 1.8))
            painter.drawPolyline(QPolygonF([*line, QPointF(rect.right(), level)]))

    def paint_lane(self, painter, width, top, height):
        painter.fillRect(0, top, width, height - top, QColor("#232326"))
        painter.setPen(QColor(C["border"]))
        painter.drawLine(0, top, width, top)
        painter.setPen(QColor(C["text_dim"]))
        painter.drawText(QRectF(4, top + 4, self.keys, 14), Qt.AlignmentFlag.AlignLeft, LANES[self.lane])
        painter.drawText(QRectF(4, top + 18, self.keys, 14), Qt.AlignmentFlag.AlignLeft, "▾")
        painter.save()
        painter.setClipRect(self.keys, top + 1, width - self.keys, height - top)
        self.paint_grid(painter, width, top + 1, height)
        if self.lane != "velocity":
            self.paint_touches(painter, width) if self.lane in TOUCH_LANES else self.paint_curve(painter, width)
            painter.restore()
            return
        span = height - top - 12
        for index, note in enumerate(self.notes()):
            x = self.x(self.project_beat(note.start))
            y = height - 4 - note.velocity / 127 * span
            tint = QColor("#ffffff") if index in self.selected else velocity_color(note.velocity)
            painter.setPen(QPen(tint, 2))
            painter.drawLine(QPointF(x + 1, height - 4), QPointF(x + 1, y))
            painter.setBrush(tint)
            painter.drawEllipse(QPointF(x + 1, y), 3, 3)
        painter.restore()

    def curve(self):
        """The controller curve of the lane, including the stroke that is being drawn."""
        if self.lane.startswith("cc_"):
            points = self.roll.clip.cc.get(int(self.lane[3:]), [])
        else:
            points = getattr(self.roll.clip, self.lane)
        if not self.stroke:
            return points
        cells = sorted(self.stroke)
        return overlaid(points, [(cell / CELLS, self.stroke[cell]) for cell in cells], (cells[-1] + 1) / CELLS,
                        self.neutral)

    @property
    def neutral(self):
        return TOUCH_REST[TOUCH_LANES[self.lane]] if self.lane in TOUCH_LANES else NEUTRAL.get(self.lane, 0.0)

    def value_y(self, value):
        if self.lane == "note_bend":
            value = max(-1, min(1, value / BEND_SHOWN))
        low, high = self.grid_bottom + 7, self.viewport().height() - 5
        return high - (high - low) * ((value + 1) / 2 if self.lane in BENDS else value)

    def curve_value(self, y):
        low, high = self.value_y(-1 if self.lane in BENDS else 0), self.value_y(1)
        share = max(0, min(1, (low - y) / (low - high)))
        if self.lane == "note_bend":  # whole semitones are easy to hit
            steps = (share * 2 - 1) * BEND_SHOWN * TOUCH_RANGE
            return (round(steps) if abs(steps - round(steps)) < 0.2 else steps) / TOUCH_RANGE
        if self.lane != "pitch_bend":
            return share
        return 0.0 if abs(share - 0.5) < 0.04 else share * 2 - 1

    def paint_touches(self, painter, width):
        """A curve for every note, the selected ones in front."""
        neutral, name = self.value_y(self.neutral), TOUCH_LANES[self.lane]
        painter.setPen(QPen(QColor(255, 255, 255, 50), 1))
        painter.drawLine(QLineF(self.keys, neutral, width, neutral))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for index, note in sorted(enumerate(self.notes()), key=lambda item: item[0] in self.selected):
            left = self.x(self.project_beat(note.start))
            right = left + note.length * self.scale
            if right < self.keys or left > width:
                continue
            line, level = [QPointF(left, neutral)], neutral
            for point in getattr(note.touch, name) if note.touch is not None else ():
                if point.beat >= note.length:
                    break
                x = left + point.beat * self.scale
                line += [QPointF(x, level), QPointF(x, level := self.value_y(point.value))]
            painter.setPen(QPen(QColor("#ffffff") if index in self.selected else velocity_color(note.velocity), 1.8))
            painter.drawPolyline(QPolygonF([*line, QPointF(right, level)]))

    def touched(self, note):
        """The note with the stroke that is being drawn over it."""
        name = TOUCH_LANES[self.lane]
        cells = [cell for cell in sorted(self.stroke) if note.start - 1 / CELLS < cell / CELLS < note.start + note.length]
        if not cells:
            return note
        curves = {other: getattr(note.touch, other) if note.touch is not None else [] for other in TOUCHES}
        curves[name] = overlaid(curves[name], [(max(0, cell / CELLS - note.start), self.stroke[cell]) for cell in cells],
                                (cells[-1] + 1) / CELLS - note.start, self.neutral)
        return note.model_copy(update={"touch": NoteTouch(**curves) if any(curves.values()) else None})

    def paint_curve(self, painter, width):
        neutral = self.value_y(self.neutral)
        painter.setPen(QPen(QColor(255, 255, 255, 50), 1))
        painter.drawLine(QLineF(self.keys, neutral, width, neutral))
        clip = self.roll.clip
        level, corners = neutral, [QPointF(self.keys, neutral)]
        for point in self.curve():
            x = self.x(clip.beat + point.beat - clip.offset)
            corners += [QPointF(x, level), QPointF(x, level := self.value_y(point.value))]
        corners.append(QPointF(max(width, corners[-1].x()), level))
        tint = QColor({"pitch_bend": "#c58af9", "modulation": "#5ac8d8", "expression": "#7bc96f", "breath": "#8fb4ff"}.get(self.lane, "#e59a5c"))
        shade = QColor(tint)
        shade.setAlpha(60)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(shade)
        painter.drawPolygon(QPolygonF([QPointF(corners[0].x(), neutral), *corners, QPointF(corners[-1].x(), neutral)]))
        painter.setPen(QPen(tint, 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(QPolygonF(corners))

    def paint_ruler(self, painter, width, left, right):
        model = self.roll.model
        painter.fillRect(0, 0, width, RULER, QColor("#2e2e30"))
        painter.save()
        painter.setClipRect(self.keys, 0, width - self.keys, RULER)
        painter.fillRect(QRectF(left, RULER - 5, right - left, 5), QColor(C["read"]))
        label_x = -100
        for number, first, last, beat_step in model.clock.bars(max(0, self.beat(self.keys)), self.beat(width)):
            x = self.x(first)
            if x < label_x + 40:
                continue
            label_x = x
            painter.setPen(QColor("#8d8d92"))
            painter.drawLine(QPointF(x, 4), QPointF(x, RULER))
            painter.setPen(QColor(C["text"]))
            painter.drawText(QPointF(x + 4, 14), str(number + 1))
            if beat_step * self.scale > 42:
                for tick in range(1, ceil((last - first) / beat_step)):
                    painter.setPen(QColor(C["text_dim"]))
                    painter.drawText(QPointF(x + tick * beat_step * self.scale + 4, 14), f"{number + 1}.{tick + 1}")
        painter.restore()
        painter.setPen(QColor(C["border"]))
        painter.drawLine(0, RULER - 1, width, RULER - 1)

    def paint_keys(self, painter, first, last, bottom):
        painter.save()
        painter.setClipRect(0, RULER, self.keys, bottom - RULER)
        painter.fillRect(0, RULER, self.keys, bottom - RULER, QColor("#e9e9ea"))
        names = self.roll.drum_names
        for pitch in range(first, last + 1):
            rect = QRectF(0, self.y(pitch), self.keys - 1, self.row_height)
            if self.roll.drums:
                painter.fillRect(rect, QColor("#3a3a3d" if pitch % 2 else "#333336"))
                painter.setPen(QColor(C["text"] if pitch in names else C["text_faint"]))
                painter.drawText(rect.adjusted(6, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter,
                                 names.get(pitch, note_name(pitch)))
            elif pitch % 12 in BLACK:
                painter.fillRect(rect.adjusted(0, 0, -20, 0), QColor("#1c1c1e"))
                painter.setPen(QColor("#a8a8aa"))
                painter.drawLine(QPointF(self.keys - 20, rect.center().y()), QPointF(self.keys, rect.center().y()))
            else:
                if pitch % 12 in (0, 5):
                    painter.setPen(QColor("#a8a8aa"))
                    painter.drawLine(rect.bottomLeft(), rect.bottomRight())
                if pitch % 12 == 0:
                    painter.setPen(QColor("#3b3b3d"))
                    painter.drawText(rect.adjusted(0, 0, -5, 0),
                                     Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, note_name(pitch))
            if pitch == self.pressed_key:
                painter.fillRect(rect, QColor(59, 130, 240, 150))
        painter.restore()

    # ----------------------------------------------------------------- mouse
    def note_at(self, point):
        if point.y() >= self.grid_bottom:
            candidates = [(abs(self.x(self.project_beat(note.start)) - point.x()), index)
                          for index, note in enumerate(self.notes())]
            distance, index = min(candidates, default=(99, None))
            return index if distance <= 6 else None
        return next((index for index, note in reversed(list(enumerate(self.notes())))
                     if self.note_rect(note).adjusted(-1, 0, 2, 0).contains(point)), None)

    def edge(self, index, point):
        rect = self.note_rect(self.notes()[index])
        reach = min(7, rect.width() / 3)
        return "end" if rect.right() - point.x() <= reach else "start" if point.x() - rect.left() <= reach / 1.6 else "move"

    def choose(self, indices):
        self.selected = set(indices)
        self.selection_changed.emit()
        self.redraw()

    def mousePressEvent(self, event):
        self.setFocus()
        point, modifiers = event.position(), event.modifiers()
        if self.roll.clip is None:
            return
        if point.y() < RULER:
            if point.x() >= self.keys and event.button() == Qt.MouseButton.LeftButton:
                self.drag = {"mode": "seek"}
                self.seeked.emit(max(0, self.grid(self.beat(point.x()))))
            return
        if point.x() < self.keys:
            if point.y() < self.grid_bottom:
                self.pressed_key = self.pitch(point.y())
                self.keyed.emit(self.pressed_key, True)
                self.drag = {"mode": "key"}
                self.redraw()
            else:
                self.roll.lane_menu(event.globalPosition().toPoint())
            return
        if self.lane != "velocity" and point.y() >= self.grid_bottom:
            if event.button() == Qt.MouseButton.RightButton:
                self.roll.lane_menu(event.globalPosition().toPoint())
            elif event.button() == Qt.MouseButton.LeftButton:
                self.drag = {"mode": "curve", "last": point}
                step = self.roll.step or 1 / CELLS
                first = floor(self.content_beat(point.x()) / step + 1e-6) * step
                self.draw_cells(first, first + step - 1 / CELLS, self.pen_value(point), self.pen_value(point))
            return
        index = self.note_at(point)
        if event.button() == Qt.MouseButton.RightButton:
            if index is not None and index not in self.selected:
                self.choose({index})
            self.roll.context_menu(event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        control = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        in_lane = point.y() >= self.grid_bottom
        if index is None:
            if not in_lane and (self.tool == "pencil" or control):
                self.create_note(point)
                return
            self.drag = {"mode": "lane" if in_lane else "lasso", "origin": point,
                         "before": set(self.selected) if shift else set()}
            if not shift and not in_lane:
                self.choose(())
            return
        if self.tool == "eraser":
            self.commit([note for number, note in enumerate(self.notes()) if number != index], ())
            return
        if shift:
            self.choose(self.selected ^ {index})
            return
        if index not in self.selected:
            self.choose({index})
        note = self.notes()[index]
        self.last_length, self.last_velocity = note.length, note.velocity
        mode = "velocity" if in_lane or self.tool == "velocity" else self.edge(index, point)
        self.drag = {"mode": mode, "origin": point, "index": index, "notes": list(self.roll.clip.notes),
                     "copy": bool(modifiers & Qt.KeyboardModifier.AltModifier) and mode == "move", "moved": False}
        if not in_lane:
            self.auditioned.emit(note.pitch, note.velocity)

    def create_note(self, point):
        clip = self.roll.clip
        if len(clip.notes) >= MAX_NOTES:
            return
        step = self.roll.step or 0.25
        beat = max(clip.beat, floor(self.beat(point.x()) / step + 1e-6) * step)
        note = MidiNote(pitch=self.pitch(point.y()), start=beat - clip.beat + clip.offset,
                        length=self.last_length, velocity=self.last_velocity)
        notes = [*clip.notes, note]
        self.selected = {len(notes) - 1}
        self.draft = notes
        self.drag = {"mode": "draw", "origin": point, "index": len(notes) - 1, "notes": notes, "moved": True}
        self.auditioned.emit(note.pitch, note.velocity)
        self.redraw()

    def mouseMoveEvent(self, event):
        point, drag = event.position(), self.drag
        if drag is None:
            self.hover(point)
            return
        mode = drag["mode"]
        if mode == "seek":
            self.seeked.emit(max(0, self.grid(self.beat(point.x()))))
            return
        if mode == "key":
            pitch = self.pitch(point.y())
            if pitch != self.pressed_key:
                self.keyed.emit(self.pressed_key, False)
                self.pressed_key = pitch
                self.keyed.emit(pitch, True)
                self.redraw()
            return
        if mode == "lasso":
            self.lasso = QRectF(drag["origin"], point).normalized()
            inside = {index for index, note in enumerate(self.notes()) if self.note_rect(note).intersects(self.lasso)}
            self.choose(drag["before"] | inside)
            return
        if mode == "lane":
            self.draw_velocity(point)
            return
        if mode == "curve":
            if drag["last"] is not None and not drag.get("moved"):
                self.stroke, drag["moved"] = {}, True  # a click sets one grid step, a drag draws freely
            last, drag["last"] = drag["last"], point
            self.draw_cells(self.content_beat(last.x()), self.content_beat(point.x()),
                            self.pen_value(last), self.pen_value(point))
            return
        if not drag["moved"]:
            if (point - drag["origin"]).manhattanLength() < QApplication.startDragDistance():
                return
            drag["moved"] = True
            if drag["copy"]:
                copies = [drag["notes"][index] for index in sorted(self.selected)]
                offset = len(drag["notes"])
                drag["index"] = offset + sorted(self.selected).index(drag["index"])
                drag["notes"] = [*drag["notes"], *copies]
                self.selected = set(range(offset, offset + len(copies)))
        self.draft = self.dragged_notes(drag, point)
        self.redraw()

    def hover(self, point):
        shape = Qt.CursorShape.ArrowCursor
        if self.roll.clip is not None and point.x() >= self.keys and RULER <= point.y() < self.grid_bottom:
            index = self.note_at(point)
            if self.tool == "pencil" and index is None:
                shape = Qt.CursorShape.CrossCursor
            elif index is not None and self.edge(index, point) != "move":
                shape = Qt.CursorShape.SizeHorCursor
        elif point.y() >= self.grid_bottom:
            shape = Qt.CursorShape.SizeVerCursor
        self.viewport().setCursor(shape)

    def dragged_notes(self, drag, point):
        notes, mode = list(drag["notes"]), drag["mode"]
        anchor = notes[drag["index"]]
        delta = (point.x() - drag["origin"].x()) / self.scale
        clip = self.roll.clip
        if mode == "velocity":
            change = round((drag["origin"].y() - point.y()) * (1.6 if self.tool == "velocity" else 127 / (VELOCITY_LANE - 12)))
            for index in self.selected:
                velocity = max(1, min(127, notes[index].velocity + change))
                notes[index] = notes[index].model_copy(update={"velocity": velocity})
            self.last_velocity = notes[drag["index"]].velocity
            return notes
        if mode in ("end", "draw"):
            end = anchor.start + anchor.length
            if mode == "draw":
                target = max(self.roll.step or SHORTEST,
                             self.grid(self.beat(point.x()) + (self.roll.step or 0) / 2) - self.project_beat(anchor.start))
                change = target - anchor.length if abs(point.x() - drag["origin"].x()) > 4 else 0
            else:
                change = self.grid(end + delta) - end if self.roll.step else delta
            for index in self.selected:
                length = max(SHORTEST, notes[index].length + change)
                notes[index] = notes[index].model_copy(update={"length": length})
            self.last_length = notes[drag["index"]].length
            return notes
        # Keep the distance to the grid unless the note already sits on it.
        change = self.grid(anchor.start + delta) - anchor.start if self.roll.step else delta
        change = max(change, clip.offset - min(notes[index].start for index in self.selected))
        if mode == "start":
            for index in self.selected:
                note = notes[index]
                shift = min(change, note.length - SHORTEST)
                notes[index] = note.model_copy(update={"start": note.start + shift, "length": note.length - shift,
                                                       "touch": note.touch and note.touch.later(shift)})
            return notes
        steps = self.pitch(point.y()) - self.pitch(drag["origin"].y())
        pitches = [notes[index].pitch for index in self.selected]
        steps = max(-min(pitches), min(127 - max(pitches), steps))
        for index in self.selected:
            note = notes[index]
            notes[index] = note.model_copy(update={"start": note.start + change, "pitch": note.pitch + steps})
        if notes[drag["index"]].pitch != self.notes()[drag["index"]].pitch if self.draft else steps:
            self.auditioned.emit(notes[drag["index"]].pitch, anchor.velocity)
        return notes

    def content_beat(self, x):
        clip = self.roll.clip
        return max(0, self.beat(x) - clip.beat + clip.offset)

    def pen_value(self, point):
        return self.neutral if self.tool == "eraser" else self.curve_value(point.y())

    def draw_cells(self, start, end, first, last):
        """Draw a straight line of controller values between two beats."""
        start, end = round(start * CELLS), round(end * CELLS)
        for cell in range(min(start, end), max(start, end) + 1):
            phase = (cell - start) / (end - start) if end != start else 1
            self.stroke[cell] = first + (last - first) * phase
        if self.lane in TOUCH_LANES:
            chosen = self.selected or range(len(self.roll.clip.notes))
            self.draft = [self.touched(note) if index in chosen else note for index, note in enumerate(self.roll.clip.notes)]
        self.redraw()

    def draw_velocity(self, point):
        """Drag across the velocity lane to draw a ramp."""
        origin = self.drag["origin"]
        low, high = sorted((origin.x(), point.x()))
        height = self.viewport().height()
        notes = list(self.roll.clip.notes)
        for index, note in enumerate(notes):
            x = self.x(self.project_beat(note.start))
            if low - 2 <= x <= high + 2:
                phase = (x - origin.x()) / (point.x() - origin.x()) if point.x() != origin.x() else 0
                y = origin.y() + (point.y() - origin.y()) * phase
                velocity = max(1, min(127, round((height - 4 - y) / (VELOCITY_LANE - 12) * 127)))
                notes[index] = note.model_copy(update={"velocity": velocity})
        self.draft = notes
        self.redraw()

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag is None:
            return
        if drag["mode"] == "key":
            self.keyed.emit(self.pressed_key, False)
            self.pressed_key = None
        self.lasso = None
        if drag["mode"] == "curve":
            if self.lane in TOUCH_LANES:
                self.stroke = {}
            else:
                curve, self.stroke = self.curve(), {}
                self.curve_drawn.emit(self.lane, curve)
        if self.draft is not None:
            self.commit(self.draft, self.selected)
        self.redraw()

    def mouseDoubleClickEvent(self, event):
        point = event.position()
        if self.roll.clip is None or point.x() < self.keys or not RULER <= point.y() < self.grid_bottom:
            return
        index = self.note_at(point)
        if index is None:
            self.create_note(point)
        else:
            self.drag = None
            self.commit([note for number, note in enumerate(self.notes()) if number != index], ())

    def commit(self, notes, selected):
        self.draft = None
        self.selected = set(selected)
        self.committed.emit(notes, self.selected)

    def wheelEvent(self, event):
        steps = (event.angleDelta().y() or event.angleDelta().x()) / 120
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            x = event.position().x()
            beat = self.beat(x)
            self.scale = max(12, min(900, self.scale * 1.18 ** steps))
            self.refresh()
            self.horizontalScrollBar().setValue(round(beat * self.scale - x + self.keys))
        elif event.modifiers() & Qt.KeyboardModifier.AltModifier:
            pitch = self.pitch(event.position().y())
            self.row_height = max(7, min(32, round(self.row_height + steps)))
            self.refresh()
            self.verticalScrollBar().setValue(round((127 - pitch) * self.row_height - event.position().y() + RULER))
        elif event.modifiers() & Qt.KeyboardModifier.ShiftModifier or not event.angleDelta().y():
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - round(steps * 90))
        else:
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - round(steps * 3 * self.row_height))
        event.accept()

    def keyPressEvent(self, event):
        key, modifiers = event.key(), event.modifiers()
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if self.roll.clip is None or key not in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right):
            super().keyPressEvent(event)
            return
        direction = 1 if key in (Qt.Key.Key_Up, Qt.Key.Key_Right) else -1
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and (alt or shift):
            self.roll.transpose(direction * (12 if alt and shift else 1))
        elif alt:
            self.roll.nudge(direction * (self.roll.step or 1 / 16))
        else:
            self.step_selection(direction if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) else -direction)

    def step_selection(self, direction):
        order = sorted(range(len(self.notes())), key=lambda index: (self.notes()[index].start, self.notes()[index].pitch))
        if order:
            current = order.index(min(self.selected)) + direction if self.selected else 0
            index = order[max(0, min(len(order) - 1, current))]
            self.choose({index})
            self.auditioned.emit(self.notes()[index].pitch, self.notes()[index].velocity)

    def show_playhead(self, beat):
        before, self.playhead = self.playhead, beat
        for position in (before, beat):
            if position is not None:
                self.viewport().update(QRect(round(self.x(position)) - 2, 0, 5, self.viewport().height()))


class PianoRoll(QFrame):
    """Toolbar, menus and note functions around the canvas."""

    clipboard = ()

    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setObjectName("PianoRoll")
        self.clip = None
        self.position = None
        self.show_scale = False
        self.show_ghosts = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.canvas = PianoCanvas(self)
        self.canvas.committed.connect(self.store)
        self.canvas.curve_drawn.connect(self.store_curve)
        self.canvas.seeked.connect(view.seek)
        self.canvas.auditioned.connect(view.audition_note)
        self.canvas.keyed.connect(view.play_key)
        self.canvas.selection_changed.connect(self.show_selection)
        self.tools = tool_buttons(TOOLS, self.choose_tool)
        self.snap = QComboBox()
        self.snap.addItem("Off", None)
        for label, step in QUANTIZE_STEPS.items():
            self.snap.addItem(label, step)
        self.snap.setCurrentIndex(self.snap.findText("1/16"))
        self.snap.setToolTip("Grid for drawing, moving and Time Quantize (Q)")
        self.snap.currentIndexChanged.connect(lambda _: self.canvas.redraw())
        self.velocity = QSlider(Qt.Orientation.Horizontal)
        self.velocity.setRange(1, 127)
        self.velocity.setFixedWidth(110)
        self.velocity.setToolTip("Velocity of the selected notes")
        self.velocity.valueChanged.connect(self.preview_velocity)
        self.velocity.sliderReleased.connect(self.commit_velocity)
        self.velocity_text = QLabel("96")
        self.velocity_text.setMinimumWidth(24)
        self.info = info_label()
        self.ghost_button = QToolButton()
        self.ghost_button.setText("Ghosts")
        self.ghost_button.setCheckable(True)
        self.ghost_button.setAutoRaise(True)
        self.ghost_button.setToolTip("Show notes from other MIDI tracks in the background")
        self.ghost_button.toggled.connect(self.toggle_ghosts)
        self.detach_button = QToolButton()
        self.detach_button.setText("Pop Out")
        self.detach_button.setAutoRaise(True)
        self.detach_button.setToolTip("Detach Piano Roll into a separate window")
        self.detach_button.clicked.connect(lambda: self.view.toggle_detach_panel("piano"))
        layout.addWidget(local_bar(
            editor_tabs(view, "piano"), menu_button("Edit", self.fill_edit), menu_button("Functions", self.fill_functions),
            menu_button("View", self.fill_view), None, self.tools, None, self.info,
            trailing=(self.ghost_button, caption("Velocity"), self.velocity, self.velocity_text, None,
                      caption("Quantize"), self.snap, self.detach_button)))
        layout.addWidget(self.canvas, 1)

    @property
    def model(self):
        return self.view.model

    @property
    def step(self):
        return self.snap.currentData()

    @property
    def drum_names(self):
        return self.model.tracks[self.position[0]].instrument.drum_names() if self.drums else {}

    @property
    def drums(self):
        if self.position is None or self.position[0] >= len(self.model.tracks):
            return False
        track = self.model.tracks[self.position[0]]
        return track.kind == "instrument" and track.instrument.kind == "drums"

    def set_region(self, position, clip):
        moved = position != self.position or (clip is None) != (self.clip is None)
        self.position, self.clip = position, clip
        if moved:
            self.canvas.drag = self.canvas.lasso = None
            self.canvas.stroke = {}
        if self.canvas.drag is None:
            self.canvas.draft = None
        if moved:
            self.canvas.selected = set()
        if clip is not None:
            self.canvas.selected = {index for index in self.canvas.selected if index < len(clip.notes)}
        if moved and clip is not None:
            self.canvas.frame_region()
        self.canvas.refresh()
        self.show_selection()

    def show_selection(self):
        notes = self.selected_notes()
        if self.clip is None:
            self.info.setText("")
        elif not notes:
            self.info.setText(f"{self.clip.name}  ·  {len(self.clip.notes)} notes")
        elif len(notes) == 1:
            note = notes[0]
            self.info.setText(f"{note_name(note.pitch)}  ·  {self.view.beat_text(self.canvas.project_beat(note.start))}"
                              f"  ·  velocity {note.velocity}")
        else:
            self.info.setText(f"{len(notes)} notes selected")
        if self.view.step_input:
            self.info.setText(f"Step Input  ·  {self.info.text()}")
        self.velocity.setEnabled(bool(notes))
        if notes and not self.velocity.isSliderDown():
            with QSignalBlocker(self.velocity):
                self.velocity.setValue(round(sum(note.velocity for note in notes) / len(notes)))
            self.velocity_text.setText(str(self.velocity.value()))

    def selected_notes(self):
        return [self.canvas.notes()[index] for index in sorted(self.canvas.selected)] if self.clip is not None else []

    def store(self, notes, selected):
        """Write edited notes back; the region grows to the next bar when a note starts past its end."""
        clip = self.clip
        update = {"notes": notes}
        last = max((note.start for note in notes), default=0) - clip.offset
        if last >= clip.beats:
            update["beats"] = self.model.clock.ceil_bar(clip.beat + last + 1e-6) - clip.beat
        self.canvas.selected = set(selected)
        self.view.edit_clip(*self.position, clip.model_copy(update=update))

    def store_curve(self, name, points):
        if self.clip is None:
            return
        if name.startswith("cc_"):
            cc_num = int(name[3:])
            if points == self.clip.cc.get(cc_num, []):
                return
            new_cc = dict(self.clip.cc)
            if points:
                new_cc[cc_num] = points
            else:
                new_cc.pop(cc_num, None)
            self.view.edit_clip(*self.position, self.clip.model_copy(update={"cc": new_cc}))
        elif points != getattr(self.clip, name):
            self.view.edit_clip(*self.position, self.clip.model_copy(update={name: points}))

    def choose_lane(self, name):
        self.canvas.lane = name
        self.canvas.redraw()

    def fill_lanes(self, menu):
        """The kinds of values shown below the notes."""
        for name, label in LANES.items():
            action = menu.addAction(label, lambda name=name: self.choose_lane(name))
            action.setCheckable(True)
            action.setChecked(name == self.canvas.lane)
        name = self.canvas.lane
        if self.clip is not None and name in TOUCH_LANES:
            menu.addSeparator()
            part = TOUCH_LANES[name]
            menu.addAction(f"Delete {LANES[name]}", lambda: self.update_notes(lambda note: note if note.touch is None else note.model_copy(
                update={"touch": NoteTouch.of({other: [(p.beat, p.value) for p in getattr(note.touch, other)] for other in TOUCHES if other != part})}))
                           ).setEnabled(any(note.touch and getattr(note.touch, part) for note in self.clip.notes))
        elif self.clip is not None and name != "velocity":
            has_points = bool(self.clip.cc.get(int(name[3:]))) if name.startswith("cc_") else bool(getattr(self.clip, name))
            menu.addSeparator()
            menu.addAction(f"Delete {LANES[name]}", lambda: self.store_curve(name, [])).setEnabled(has_points)

    def lane_menu(self, position):
        menu = QMenu(self)
        self.fill_lanes(menu)
        menu.exec(position)

    def update_notes(self, change, everything=True):
        """Apply `change(note)` to the selection, or to all notes when nothing is selected."""
        if self.clip is None or not self.clip.notes:
            return
        chosen = self.canvas.selected or (set(range(len(self.clip.notes))) if everything else set())
        notes = [change(note) if index in chosen else note for index, note in enumerate(self.clip.notes)]
        if notes != self.clip.notes:
            self.store(notes, self.canvas.selected)

    # ------------------------------------------------------------- functions
    def quantize(self):
        step = self.step or 0.25
        self.update_notes(lambda note: note.model_copy(update={"start": floor(note.start / step + 0.5) * step}))

    def quantize_length(self):
        step = self.step or 0.25
        self.update_notes(lambda note: note.model_copy(
            update={"length": max(step, floor(note.length / step + 0.5) * step)}))

    def transpose(self, steps):
        self.update_notes(lambda note: note.model_copy(update={"pitch": max(0, min(127, note.pitch + steps))}),
                          everything=False)
        for note in self.selected_notes()[:1]:
            self.view.audition_note(note.pitch, note.velocity)

    def nudge(self, beats):
        self.update_notes(lambda note: note.model_copy(update={"start": max(0, note.start + beats)}), everything=False)

    def scale_quantize(self):
        allowed = self.model.scale_pitches

        def snap(note):
            pitch = min(range(max(0, note.pitch - 3), min(127, note.pitch + 3) + 1),
                        key=lambda candidate: (candidate % 12 not in allowed, abs(candidate - note.pitch)))
            return note.model_copy(update={"pitch": pitch})

        self.update_notes(snap)

    def match_chords(self):
        """Move notes to the nearest tone of the chord that is heard when they start."""
        def match(note):
            chord = self.model.chord_at(self.canvas.project_beat(note.start))
            if chord is None:
                return note
            tones = {pitch % 12 for pitch in chord.pitches}
            return note.model_copy(update={"pitch": min(
                (pitch for pitch in range(128) if pitch % 12 in tones), key=lambda pitch: abs(pitch - note.pitch))})

        self.update_notes(match)

    def transform(self):
        if self.clip is not None and self.clip.notes:
            self.view.open_studio(TransformDialog)

    def legato(self):
        if self.clip is None:
            return
        starts = sorted({note.start for note in self.clip.notes})
        end = self.clip.offset + self.clip.beats

        def extend(note):
            following = next((start for start in starts if start > note.start + 1e-6), max(end, note.start + SHORTEST))
            return note.model_copy(update={"length": max(SHORTEST, following - note.start)})

        self.update_notes(extend)

    def humanize(self):
        random = Random()
        self.update_notes(lambda note: note.model_copy(update={
            "start": max(0, note.start + random.uniform(-0.02, 0.02)),
            "velocity": max(1, min(127, note.velocity + random.randint(-10, 10)))}))

    def scale_velocity(self, factor):
        self.update_notes(lambda note: note.model_copy(update={
            "velocity": max(1, min(127, round(note.velocity * factor)))}))

    def half_time(self, factor):
        if self.clip is not None:
            self.update_notes(lambda note: note.model_copy(update={
                "start": self.clip.offset + (note.start - self.clip.offset) * factor,
                "length": max(SHORTEST, note.length * factor), **note.stretched(factor)}))

    def reverse(self):
        chosen = self.selected_notes() or (self.clip.notes if self.clip is not None else [])
        if chosen:
            first, last = min(note.start for note in chosen), max(note.start + note.length for note in chosen)
            self.update_notes(lambda note: note.model_copy(update={"start": first + last - note.start - note.length}))

    def remove_duplicates(self):
        if self.clip is not None:
            unique = {(note.pitch, round(note.start, 3)): note for note in self.clip.notes}
            if len(unique) < len(self.clip.notes):
                self.store(list(unique.values()), ())

    def preview_velocity(self, value):
        self.velocity_text.setText(str(value))
        if self.clip is None:
            return
        self.canvas.draft = [note.model_copy(update={"velocity": value}) if index in self.canvas.selected else note
                             for index, note in enumerate(self.clip.notes)]
        self.canvas.redraw()
        if not self.velocity.isSliderDown():
            self.commit_velocity()

    def commit_velocity(self):
        if self.canvas.draft is not None:
            self.canvas.commit(self.canvas.draft, self.canvas.selected)

    # ------------------------------------------------------------- clipboard
    def delete(self):
        if self.clip is not None and self.canvas.selected:
            self.store([note for index, note in enumerate(self.clip.notes) if index not in self.canvas.selected], ())

    def select_all(self):
        if self.clip is not None:
            self.canvas.choose(range(len(self.clip.notes)))

    def copy(self):
        if notes := self.selected_notes():
            first = min(note.start for note in notes)
            PianoRoll.clipboard = tuple(note.model_copy(update={"start": note.start - first}) for note in notes)

    def cut(self):
        self.copy()
        self.delete()

    def paste(self):
        if self.clip is None or not self.clipboard:
            return
        start = max(self.clip.offset, self.view.timeline.cursor - self.clip.beat + self.clip.offset)
        self.add_notes([note.model_copy(update={"start": note.start + start}) for note in self.clipboard])

    def repeat(self):
        if notes := self.selected_notes():
            first, last = min(note.start for note in notes), max(note.start + note.length for note in notes)
            step = self.step or 0.25
            shift = max(step, ceil((last - first) / step - 1e-6) * step)
            self.add_notes([note.model_copy(update={"start": note.start + shift}) for note in notes])

    def add_notes(self, added):
        notes = [*self.clip.notes, *added]
        if len(notes) > MAX_NOTES:
            self.view.window.fail(f"A region can hold up to {MAX_NOTES} notes.")
            return
        self.store(notes, range(len(self.clip.notes), len(notes)))

    # ----------------------------------------------------------------- menus
    def choose_tool(self, name):
        self.canvas.tool = name

    def fill_edit(self, menu):
        for label, action in (("Select All", self.select_all), ("Cut", self.cut), ("Copy", self.copy),
                              ("Paste at Playhead", self.paste), ("Repeat Selection", self.repeat),
                              ("Delete", self.delete)):
            menu.addAction(label, action)

    def fill_functions(self, menu):
        menu.addAction("Time Quantize\tQ", self.quantize)
        menu.addAction("Quantize Note Length", self.quantize_length)
        menu.addAction(f"Scale Quantize to {self.model.key}", self.scale_quantize)
        menu.addAction("Match Chord Track", self.match_chords).setEnabled(bool(self.model.chords))
        menu.addSeparator()
        for label, steps in (("Transpose +1", 1), ("Transpose −1", -1), ("Octave Up", 12), ("Octave Down", -12)):
            menu.addAction(label, lambda steps=steps: self.transpose(steps))
        menu.addSeparator()
        menu.addAction("Force Legato", self.legato)
        menu.addAction("Humanize", self.humanize)
        menu.addAction("Reverse", self.reverse)
        menu.addAction("Half Speed", lambda: self.half_time(2))
        menu.addAction("Double Speed", lambda: self.half_time(0.5))
        menu.addAction("Crescendo Up 10 %", lambda: self.scale_velocity(1.1))
        menu.addAction("Velocity Down 10 %", lambda: self.scale_velocity(0.9))
        menu.addAction("Delete Duplicates", self.remove_duplicates)
        menu.addSeparator()
        menu.addAction("MIDI Transform…", self.transform)

    def fill_view(self, menu):
        action = menu.addAction(f"Show Scale ({self.model.key})", self.toggle_scale)
        action.setCheckable(True)
        action.setChecked(self.show_scale)
        ghosts = menu.addAction("Show Ghost Notes", lambda: self.toggle_ghosts(not self.show_ghosts))
        ghosts.setCheckable(True)
        ghosts.setChecked(self.show_ghosts)
        menu.addAction("Zoom to Region", self.canvas.frame_region)
        menu.addSeparator()
        self.fill_lanes(menu)

    def toggle_scale(self):
        self.show_scale = not self.show_scale
        self.canvas.redraw()

    def toggle_ghosts(self, on=None):
        self.show_ghosts = (not self.show_ghosts) if on is None else bool(on)
        with QSignalBlocker(self.ghost_button):
            self.ghost_button.setChecked(self.show_ghosts)
        self.canvas.redraw()

    def context_menu(self, position):
        menu = QMenu(self)
        self.fill_edit(menu)
        self.fill_functions(menu.addMenu("Functions"))
        menu.exec(position)
