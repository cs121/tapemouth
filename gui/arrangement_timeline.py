"""Tracks area: ruler with cycle strip, markers, track headers, regions, tools and automation curves."""

from dataclasses import dataclass, field
from math import ceil, floor

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QLineEdit

from app.theme import COLORS as C, palette_color
from audio.samples.sample_loader import AUDIO_SUFFIXES, OVERVIEW_BLOCKS
from gui.automation_writing import ControlScale, automation_mode, control_label, curve_of, device, device_kind, static_value
from gui.controls import fader_db, paint_knob
from gui.global_lanes import GLOBAL_LANES, MARKER_LANE, RULER_HEIGHT, GlobalLanes
from gui.icons import pixmap
from gui.take_lanes import TakeLanes
from gui.sound_list import SAMPLE_MIME
from gui.stack_rows import INDENT, STACK_COLOR, StackRows, paint_volume
from gui.track_icons import track_icon
from models.arrangement import MAX_AUTOMATION_BEAT, MAX_START_BEAT, MIN_EDIT_LENGTH

CYCLE_STRIP = 18
TITLE = 15
TOOLS = (
    ("pointer", "Pointer Tool", "Select, move, trim, loop and fade regions"),
    ("pencil", "Pencil Tool", "Draw MIDI regions, or click an audio track to add a file"),
    ("eraser", "Eraser Tool", "Delete regions"),
    ("scissors", "Scissors Tool", "Split regions at the grid"),
    ("glue", "Glue Tool", "Join a region with the next one"),
    ("mute", "Mute Tool", "Mute or unmute regions"),
    ("fade", "Fade Tool", "Drag over a region edge to fade, or over a joint to crossfade"),
    ("zoom", "Zoom Tool", "Drag to zoom into an area, click to zoom back"),
    ("marquee", "Marquee Tool", "Select a time range across tracks and regions"),
)


def mix(color, other, amount):
    a, b = QColor(color), QColor(other)
    return QColor(*(round(x + (y - x) * amount) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def track_color(track, row):
    return palette_color(row if track.color is None else track.color)


@dataclass
class Gesture:
    kind: str
    origin: QPointF
    row: int = -1
    index: int = -1
    target: object = None
    started: bool = False
    data: dict = field(default_factory=dict)


class ArrangementTimeline(GlobalLanes, StackRows, TakeLanes, QAbstractScrollArea):
    selected = Signal(int, int)
    selection_toggled = Signal(int, int)
    moved = Signal(int, int, int, float)
    edited = Signal(int, int, object)
    range_selected = Signal(object)
    seeked = Signal(float)
    switched = Signal(int, str)
    imported = Signal(object, int, float)
    automation_edited = Signal(int, object, object)
    waveform_requested = Signal(int, int)

    header = 262
    default_minimum_height = 148

    def __init__(self, view=None):
        super().__init__()
        self.view = view
        self.setAcceptDrops(True)
        self.setMinimumHeight(self.default_minimum_height)
        self.arrangement = None
        self.peaks = {}
        self.selection = (-1, -1)
        self.selected_clips = set()
        self.scale = 72.0
        self.lane = 76
        self.show_hidden = False
        self.global_tracks = False
        self.seconds_ruler = False
        self.catch = True
        self.tool = "pointer"
        self.command_tool = "marquee"
        self.cursor = 0.0
        self.playhead = None
        self.time_range = None
        self.loop = False
        self.marquee = None
        self.automation = False
        self.automation_param = "volume"
        self.lane_controls = {}  # {row: (slot, control, kind)} for tracks that show a plug-in control
        self.punch = False
        self.punch_bounds = None  # beats, shown while Autopunch is on
        self.recording_row = None
        self.recording_start = 0.0
        self.levels = None
        self._last_playhead_x = None
        self._last_levels = None
        self.gesture = None
        self.backing = None
        self.editor = None
        self.zoom_stack = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

    # -------------------------------------------------------------- geometry
    @property
    def ruler(self):
        return RULER_HEIGHT + (MARKER_LANE * GLOBAL_LANES if self.global_tracks else 0)

    def refresh(self):
        self.update_scrollbars()
        self.redraw()

    def redraw(self):
        self.backing = None
        self._last_playhead_x = None
        self.viewport().update()

    def content_beats(self):
        model = self.arrangement
        bar = model.bar_beats
        ends = [model.clock.beat(model.duration), self.cursor, (self.time_range or (0, 0))[1]]
        ends += [track.volume[-1].beat for track in model.tracks if track.volume]
        ends += [track.pan_points[-1].beat for track in model.tracks if track.pan_points]
        ends += [point.beat for point in (*model.tempos, *model.meters)]
        ends += [marker.beat for marker in model.markers]
        return max(16 * bar, (ceil(max(ends) / bar) + 8) * bar)

    def update_scrollbars(self):
        if self.arrangement is None:
            return
        for scrollbar, extent, visible in (
            (self.horizontalScrollBar(), self.content_beats() * self.scale, self.viewport().width() - self.header),
            (self.verticalScrollBar(), self.rows_height() + 40,
             self.viewport().height() - self.ruler),
        ):
            scrollbar.setPageStep(max(1, visible))
            scrollbar.setSingleStep(24)
            scrollbar.setRange(0, max(0, round(extent - visible)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_scrollbars()
        self.redraw()

    def scrollContentsBy(self, dx, dy):
        self.close_editor()
        self.redraw()

    def x(self, beat):
        return self.header + beat * self.scale - self.horizontalScrollBar().value()

    def beat(self, x):
        return (x - self.header + self.horizontalScrollBar().value()) / self.scale

    def track_title(self, track):
        return f"{track.name} · {track.alternatives[track.alternative].name}" if track.alternatives else track.name

    def valid_row(self, row):
        return 0 <= row < len(self.arrangement.tracks)

    def clip_rect(self, track, clip, beat=None):
        return QRectF(self.x(clip.beat if beat is None else beat), self.y(track) + 2,
                      max(4, self.arrangement.clip_beats(clip) * self.scale),
                      self.lane - 5 if not self.valid_row(track) or self.row_shown(track) else 0)

    def region_rect(self, track, clip, beat=None):
        """The region including its loops."""
        rect = self.clip_rect(track, clip, beat)
        rect.setWidth(max(rect.width(), clip.loop_beats * self.scale))
        return rect

    def region_at(self, point):
        row = self.track_at(point.y())
        if self.valid_row(row):
            for index, clip in reversed(list(enumerate(self.arrangement.tracks[row].clips))):
                if self.region_rect(row, clip).contains(point):
                    return row, index, clip
        return row, -1, None

    def keyPressEvent(self, event):
        steps = {Qt.Key.Key_Up: (self.view.step_track, -1), Qt.Key.Key_Down: (self.view.step_track, 1),
                 Qt.Key.Key_Left: (self.view.step_region, -1), Qt.Key.Key_Right: (self.view.step_region, 1)}
        if event.key() in steps and not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step, direction = steps[event.key()]
            step(direction)
        elif event.key() == Qt.Key.Key_Escape:
            self.view.choose_tool("pointer")
        else:
            super().keyPressEvent(event)

    def set_scale(self, scale, anchor_x=None):
        """Zoom horizontally around a viewport position."""
        anchor_x = self.header if anchor_x is None else max(self.header, anchor_x)
        beat = self.beat(anchor_x)
        self.scale = max(2.0, min(1200.0, float(scale)))
        self.update_scrollbars()
        self.horizontalScrollBar().setValue(round(beat * self.scale - (anchor_x - self.header)))
        self.redraw()
        if self.view is not None:
            self.view.show_zoom()

    def set_lane(self, height):
        self.lane = max(34, min(240, round(height)))
        self.refresh()
        if self.view is not None:
            self.view.show_zoom()

    def zoom_to(self, first, last):
        width = self.viewport().width() - self.header - 20
        self.scale = max(2.0, min(1200.0, width / max(0.05, last - first)))
        self.update_scrollbars()
        self.horizontalScrollBar().setValue(max(0, round(first * self.scale - 10)))
        self.redraw()
        if self.view is not None:
            self.view.show_zoom()

    # -------------------------------------------------------------- playback
    def reveal_beat(self, beat):
        if not self.header <= self.x(beat) < self.viewport().width():
            scrollbar = self.horizontalScrollBar()
            scrollbar.setValue(scrollbar.value() + round(self.x(beat) - self.header) - 18)

    def show_playhead(self, beat, levels=None):
        previous_x = self._last_playhead_x
        new_x = round(self.x(beat))
        self.playhead = beat
        viewport = self.viewport()
        height = viewport.height()
        if new_x != previous_x:
            if previous_x is not None:
                viewport.update(QRect(previous_x - 8, 0, 17, height))
            viewport.update(QRect(new_x - 8, 0, 17, height))
            self._last_playhead_x = new_x
        levels_changed = False
        if levels is None:
            levels_changed = self._last_levels is not None
            self._last_levels = None
        else:
            if self._last_levels is None or len(self._last_levels) != len(levels):
                levels_changed = True
            else:
                diff = float(np.max(np.abs(levels - self._last_levels))) if len(levels) else 0.0
                levels_changed = diff > 0.002
            if levels_changed:
                self._last_levels = np.array(levels, copy=True)
        self.levels = levels
        if levels_changed:
            # Narrow column covering track volume/meter sliders (x = 134..220)
            viewport.update(QRect(128, self.ruler, 100, height - self.ruler))
        if self.recording_row is not None:
            left = round(self.x(self.recording_start))
            viewport.update(QRect(left, self.ruler, new_x - left + 4, height))
        if self.catch and self.gesture is None:
            x = self.x(beat)
            if x < self.header or x >= viewport.width():
                scrollbar = self.horizontalScrollBar()
                scrollbar.setValue(scrollbar.value() + round(x - self.header) - 18)

    def paintEvent(self, event):
        viewport = self.viewport()
        ratio = viewport.devicePixelRatioF()
        size = viewport.size()
        if self.backing is None or self.backing.deviceIndependentSize().toSize() != size:
            self.backing = QPixmap(size * ratio)
            self.backing.setDevicePixelRatio(ratio)
            painter = QPainter(self.backing)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(self.font())
            self.paint_content(painter, size.width(), size.height())
            painter.end()
        painter = QPainter(viewport)
        painter.drawPixmap(0, 0, self.backing)
        if self.arrangement is None:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_meters(painter)
        painter.setClipRect(self.header, 0, size.width() - self.header, size.height())
        if self.recording_row is not None and self.playhead is not None:
            stop = self.playhead
            if self.punch and self.punch_bounds:
                stop = min(stop, self.punch_bounds[1])
            left, right = self.x(self.recording_start), self.x(stop)
            painter.setPen(QColor("#ff8a84"))
            painter.setBrush(QColor(226, 60, 52, 150))
            rows = self.view.armed_rows() if self.view else []
            for row in rows or [self.recording_row]:
                if self.valid_row(row) and self.row_shown(row):
                    painter.drawRoundedRect(QRectF(left, self.y(row) + 2, max(2, right - left), self.lane - 5), 4, 4)
        x = self.x(self.cursor if self.playhead is None else self.playhead)
        painter.setPen(QPen(QColor(0, 0, 0, 120), 3))
        painter.drawLine(QLineF(x, RULER_HEIGHT - 8, x, size.height()))
        painter.setPen(QPen(QColor(C["playhead"]), 1.2))
        painter.drawLine(QLineF(x, RULER_HEIGHT - 8, x, size.height()))
        painter.setPen(QPen(QColor("#222222"), 0.8))
        painter.setBrush(QColor(C["playhead"]))
        painter.drawPolygon([QPointF(x - 6, RULER_HEIGHT - 15), QPointF(x + 6, RULER_HEIGHT - 15),
                             QPointF(x + 6, RULER_HEIGHT - 9), QPointF(x, RULER_HEIGHT - 2),
                             QPointF(x - 6, RULER_HEIGHT - 9)])

    # -------------------------------------------------------------- painting
    def paint_content(self, painter, width, height):
        painter.fillRect(0, 0, width, height, QColor(C["content"]))
        if self.arrangement is None:
            return
        tracks = self.arrangement.tracks
        visible = [row for row in self.shown_rows() if self.y(row) + self.row_height(row) > self.ruler
                   and self.y(row) < height]
        painter.save()
        painter.setClipRect(self.header, self.ruler, width - self.header, height - self.ruler)
        for row in visible:
            tint = "lane_selected" if row == self.selection[0] else "lane_alternate" if row % 2 else "lane"
            painter.fillRect(self.header, self.y(row), width - self.header, self.lane, QColor(C[tint]))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for beat, level in self.grid_lines(width):
            painter.setPen(QColor(C[("grid_minor", "grid_beat", "grid_major")[level]]))
            x = round(self.x(beat))
            painter.drawLine(x, self.ruler, x, height)
        painter.setPen(QColor(C["border"]))
        for row in visible:
            painter.drawLine(self.header, self.y(row) + self.lane - 1, width, self.y(row) + self.lane - 1)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_stack_lanes(painter, width)
        self.paint_range(painter, self.ruler, height)
        hidden = self.hidden_regions()
        for row in visible:
            for index, clip in enumerate(tracks[row].clips):
                if (row, index) not in hidden:
                    self.paint_region(painter, row, clip, clip.beat, (row, index) in self.selected_clips)
            self.paint_take_lanes(painter, row, width)
        self.paint_gesture(painter)
        if self.automation:
            self.paint_automation(painter, width)
        if self.marquee is not None:
            first, last, top, bottom = self.marquee
            area = QRectF(self.x(first), self.y(top), (last - first) * self.scale, self.y(bottom) + self.lane - self.y(top) - 1)
            painter.setPen(QPen(QColor("#ffffff"), 1, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(255, 255, 255, 50))
            painter.drawRect(area)
        painter.restore()
        self.paint_ruler(painter, width)
        self.paint_headers(painter, visible, height)
        if not tracks and self.view.start_page.isHidden():
            self.paint_empty(painter, width, height)

    def paint_empty(self, painter, width, height):
        area = QRect(self.header, self.ruler, width - self.header, height - self.ruler)
        if area.isEmpty():
            return
        painter.save()
        painter.setClipRect(area)
        line = painter.fontMetrics().height() + 4
        logo = self.windowIcon()
        show_logo = not logo.isNull() and area.height() > 2 * line + 108
        top = area.center().y() - line
        if show_logo:
            top += 36
            logo.paint(painter, QRect(area.center().x() - 32, top - 76, 64, 64))
        painter.setPen(QColor(C["text"]))
        painter.drawText(QRect(area.x(), top, area.width(), line), Qt.AlignmentFlag.AlignCenter,
                         "Drop audio or MIDI files here")
        painter.setPen(QColor(C["text_dim"]))
        painter.drawText(QRect(area.x(), top + line, area.width(), line), Qt.AlignmentFlag.AlignCenter,
                         "Ctrl+Alt+N to create tracks")
        painter.restore()

    def paint_range(self, painter, top, bottom):
        for bounds, active, shade in ((self.shown_bounds("time_range"), self.loop, QColor(214, 164, 41, 18)),
                                      (self.shown_bounds("punch_bounds"), self.punch, QColor(226, 60, 52, 26))):
            if bounds and active:
                left, right = map(self.x, bounds)
                painter.fillRect(QRectF(left, top, right - left, bottom - top), shade)

    def shown_bounds(self, name):
        """The cycle or punch range, while it is dragged as well."""
        gesture = self.gesture
        dragged = gesture is not None and gesture.kind == "cycle" and gesture.data["range"] == name
        return gesture.target if dragged and gesture.target else getattr(self, name)

    def grid_lines(self, width):
        """Yield (beat, level) with level 2 for bars, 1 for beats and 0 for the division grid."""
        model = self.arrangement
        first, last = max(0, self.beat(self.header)), self.beat(width)
        last_bar = -100
        for _, left, right, unit in model.clock.bars(first, last):
            if model.snap != "bar" and (step := model.snap_step) and step < unit and self.scale * step >= 9:
                for tick in range(1, ceil((right - left) / step)):
                    yield left + tick * step, 0
            if self.scale * unit >= 9:
                for tick in range(1, ceil((right - left) / unit)):
                    yield left + tick * unit, 1
            if (left - last_bar) * self.scale >= 14:
                yield left, 2
                last_bar = left

    def paint_ruler(self, painter, width):
        painter.fillRect(0, 0, width, self.ruler, QColor("#2e2e30"))
        painter.save()
        painter.setClipRect(self.header, 0, width - self.header, self.ruler)
        painter.fillRect(self.header, 0, width - self.header, CYCLE_STRIP, QColor("#242426"))
        height = CYCLE_STRIP / 2 if self.punch else CYCLE_STRIP
        bounds = self.shown_bounds("time_range")
        active = self.loop or bounds is not self.time_range
        if bounds:
            left, right = map(self.x, bounds)
            painter.setPen(QPen(QColor("#6b5213" if active else "#55555a"), 1))
            painter.setBrush(QColor(C["cycle"] if active else "#4c4c50"))
            painter.drawRoundedRect(QRectF(left, 1.5, right - left, height - (2 if self.punch else 3)), 4, 4)
        if self.punch and (bounds := self.shown_bounds("punch_bounds")):
            left, right = map(self.x, bounds)
            painter.setPen(QPen(QColor("#6b1f1a"), 1))
            painter.setBrush(QColor("#d8453c"))
            painter.drawRoundedRect(QRectF(left, height + 0.5, right - left, height - 2), 3, 3)
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        for beat, label, height in self.ruler_ticks(width):
            x = self.x(beat)
            painter.setPen(QColor("#8d8d92" if label else "#58585c"))
            painter.drawLine(QLineF(x, RULER_HEIGHT - height, x, RULER_HEIGHT))
            if label:
                painter.setPen(QColor(C["text"]))
                painter.drawText(QPointF(x + 4, CYCLE_STRIP + 12), label)
        if self.global_tracks:
            self.paint_global_lanes(painter, width)
        painter.restore()
        painter.setPen(QColor(C["border"]))
        painter.drawLine(0, self.ruler - 1, width, self.ruler - 1)
        painter.drawLine(self.header, CYCLE_STRIP, width, CYCLE_STRIP)
        if self.global_tracks:
            self.paint_global_names(painter)

    def ruler_ticks(self, width):
        """Yield (beat, label or None, tick height)."""
        model = self.arrangement
        start, end = max(0, self.beat(self.header)), self.beat(width)
        if self.seconds_ruler:
            pixels = self.scale * min(model.clock.bpms) / 60
            step = next((step for step in (0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30) if step * pixels >= 62), 60)
            for index in range(floor(model.clock.seconds(start) / step),
                               ceil(model.clock.seconds(end) / step) + 1):
                seconds = index * step
                text = f"{seconds:g}s" if seconds < 60 else f"{int(seconds // 60)}:{seconds % 60:02g}"
                yield model.clock.beat(seconds), text, 14
            return
        label_x = -100
        for number, left, right, beat_step in model.clock.bars(start, end):
            if self.x(left) < label_x + 34:
                continue
            label_x = self.x(left)
            yield left, str(number + 1), 26
            fine = 4 if beat_step * self.scale >= 90 else 1
            if beat_step * self.scale < 7:
                continue
            for tick in range(1, ceil((right - left) * fine / beat_step)):
                on_beat = tick % fine == 0
                label = f"{number + 1}.{tick // fine + 1}" if on_beat and beat_step * self.scale >= 56 else None
                yield left + tick * beat_step / fine, label, 9 if on_beat else 5

    def header_rects(self, row):
        """Hit areas of a track header, shared by painting and mouse handling."""
        y, lane = self.y(row), self.lane
        compact = lane < 58
        top = y + (lane - 22) / 2 if compact else y + 8 + max(0, (lane - 76) / 6)
        rects = {"icon": QRectF(26, y + (lane - 26) / 2 - 1, 26, 26)}
        if compact:
            rects["name"] = QRectF(58, top, 112, 22)
            buttons, y2 = 176, top + 1
        else:
            rects["name"] = QRectF(60, top, self.header - 70, 20)
            buttons, y2 = 60, top + 28
            rects["volume"] = QRectF(134, y2 + 1, 86, 18)
            rects["pan"] = QRectF(228, y2 - 3, 25, 25)
        for offset, key in enumerate(("mute", "solo", "record")):
            rects[key] = QRectF(buttons + offset * 23, y2, 21, 20)
        if self.automation and not compact:
            rects["param"] = QRectF(60, y2 + 25, 92, 18) if lane >= 92 else QRectF(150, top, 74, 18)
            rects["read"] = QRectF(rects["param"].right() + 4, rects["param"].y(), 34 if lane >= 92 else 28, 18)
            if lane < 92:
                rects["name"].setWidth(86)
        return rects

    def paint_headers(self, painter, visible, height):
        painter.fillRect(0, self.ruler, self.header, height - self.ruler, QColor(C["panel"]))
        painter.save()
        painter.setClipRect(0, self.ruler, self.header, height - self.ruler)
        armed = self.view.armed_rows() if self.view is not None else []
        small = QFont(self.font())
        small.setPixelSize(11)
        bold = QFont(small)
        bold.setBold(True)
        for row in visible:
            track = self.arrangement.tracks[row]
            y = self.y(row)
            chosen = row == self.selection[0]
            color = track_color(track, row)
            painter.fillRect(0, y, self.header, self.lane - 1, QColor(C["header_selected" if chosen else "header"]))
            inset = INDENT * min(4, len(self.stack_path(row)))
            if inset:
                painter.fillRect(0, y, inset, self.lane, palette_color(STACK_COLOR).darker(190))
            painter.fillRect(inset, y, 4, self.lane - 1, color)
            rects = self.header_rects(row)
            painter.setFont(small)
            painter.setPen(QColor(C["text_dim"]))
            painter.drawText(QRectF(4 + inset * 0.6, y, 20, self.lane), Qt.AlignmentFlag.AlignCenter, str(row + 1))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color.darker(125))
            painter.drawRoundedRect(rects["icon"], 5, 5)
            target = rects["icon"].adjusted(3, 3, -3, -3).toRect()
            painter.drawPixmap(target, pixmap(track_icon(track), "#ffffff", target.width(), self.devicePixelRatioF()))
            font = QFont(self.font())
            font.setPixelSize(13)
            font.setBold(chosen)
            painter.setFont(font)
            painter.setPen(QColor("#ffffff" if chosen else C["text"]))
            painter.drawText(rects["name"], Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(
                self.track_title(track), Qt.TextElideMode.ElideRight, int(rects["name"].width())))
            painter.setFont(bold)
            for key, letter, active, tint in (("mute", "M", track.mute, C["mute"]), ("solo", "S", track.solo, C["solo"]),
                                              ("record", "R", row in armed, C["record"])):
                painter.setPen(QPen(QColor("#1c1c1e"), 1))
                painter.setBrush(QColor(tint if active else "#55555a"))
                painter.drawRoundedRect(rects[key], 4, 4)
                painter.setPen(QColor("#101010" if active and key != "record" else "#f0f0f0"))
                painter.drawText(rects[key], Qt.AlignmentFlag.AlignCenter, letter)
            if "pan" in rects:
                paint_knob(painter, rects["pan"].center(), 10.5, (self.shown(track, "pan") + 1) / 2, origin=0.5)
            if "param" in rects:
                painter.setFont(small)
                for key, text, active, tint in (
                        ("param", self.parameter_label(row) + "  ▾", True, "#2c2c2e"),
                        ("read", automation_mode(track).title(), track.automation,
                         C["read"] if track.automation_mode == "read" else "#c0762a")):
                    painter.setPen(QPen(QColor("#1c1c1e"), 1))
                    painter.setBrush(QColor(tint if active else "#55555a"))
                    painter.drawRoundedRect(rects[key], 4, 4)
                    painter.setPen(QColor("#ffffff"))
                    painter.drawText(rects[key], Qt.AlignmentFlag.AlignCenter, text)
            if track.hidden:
                painter.fillRect(0, y, self.header, self.lane - 1, QColor(0, 0, 0, 120))
            painter.setPen(QColor(C["border"]))
            painter.drawLine(0, y + self.lane - 1, self.header, y + self.lane - 1)
            self.paint_take_names(painter, row)
        self.paint_stack_headers(painter)
        gesture = self.gesture
        if gesture is not None and gesture.kind == "track" and gesture.target is not None:
            painter.setPen(QPen(QColor(C["accent"]), 3))
            y = self.y(gesture.target)
            painter.drawLine(0, y, self.header, y)
        painter.restore()
        painter.setPen(QColor(C["border"]))
        painter.drawLine(self.header - 1, 0, self.header - 1, height)

    def shown(self, track, field):
        return static_value(track, field) if self.view is None else self.view.shown_value(track, field)

    def paint_meters(self, painter):
        """Volume sliders with the live level behind them, drawn over the cached content."""
        painter.save()
        painter.setClipRect(0, self.ruler, self.header, self.viewport().height() - self.ruler)
        for row, track in enumerate(self.arrangement.tracks):
            if not self.row_shown(row) or self.y(row) + self.lane <= self.ruler or self.y(row) > self.viewport().height():
                continue
            rect = self.header_rects(row).get("volume")
            if rect is None:
                continue
            level = float(max(self.levels[row])) if self.levels is not None and row < len(self.levels) else 0
            paint_volume(painter, rect, level, self.shown(track, "volume"))
        self.paint_stack_meters(painter)
        painter.restore()

    def paint_region(self, painter, row, clip, beat, selected, ghost=False):
        rect = self.clip_rect(row, clip, beat)
        full = self.region_rect(row, clip, beat)
        width = self.viewport().width()
        if full.right() < self.header or full.left() > width:
            return
        track = self.arrangement.tracks[row] if self.valid_row(row) else None
        base = palette_color(clip.color) if clip.color is not None else track_color(track, row) if track else QColor("#777")
        if clip.mute:
            base = QColor("#6a6a6e")
        body = mix(base, "#101012", 0.18 if selected else 0.42)
        strip = mix(base, "#ffffff", 0.62) if selected else mix(base, "#101012", 0.12)
        ink = mix(base, "#ffffff", 0.86 if selected else 0.72)
        painter.save()
        if ghost:
            painter.setOpacity(0.8)
        if full.width() > rect.width() + 1:
            self.paint_loops(painter, row, clip, rect, full, body, ink)
        painter.setPen(QPen(QColor("#ffffff") if selected else QColor("#0e0e10"), 1.4 if selected else 1))
        painter.setBrush(body)
        painter.drawRoundedRect(rect, 4, 4)
        painter.setClipRect(rect.adjusted(1, 1, -1, -1), Qt.ClipOperation.IntersectClip)
        if self.lane >= 44:
            painter.fillRect(QRectF(rect.x(), rect.y(), rect.width(), TITLE), strip)
        self.paint_region_body(painter, clip, rect, ink)
        if rect.width() >= 14 and self.lane >= 44:
            font = QFont(self.font())
            font.setPixelSize(11)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#0d0d0f") if selected or strip.lightness() > 135 else QColor("#ffffff"))
            marks = "".join(mark for mark, shown in (("∞ ", clip.loop_beats), ("● ", clip.generated)) if shown)
            if not clip.is_midi and len(clip.take_list) > 1:
                marks += f"{'▾' if track is not None and track.takes_open else '▸'} [{clip.take + 1}/{len(clip.takes)}] "
            left = max(rect.x(), self.header) + 5
            painter.drawText(QPointF(left, rect.y() + 11.5), painter.fontMetrics().elidedText(
                marks + clip.name, Qt.TextElideMode.ElideRight, max(0, int(rect.right() - left - 4))))
        if not clip.is_midi:
            self.paint_fades(painter, clip, rect)
        painter.restore()
        if selected and not clip.is_midi and rect.width() >= 26 and not self.automation:
            painter.setPen(QPen(QColor("#303034"), 0.8))
            painter.setBrush(QColor("#ffffff"))
            for name in ("fade_in", "fade_out"):
                painter.drawEllipse(self.fade_handle(rect, clip, name), 3.2, 3.2)

    def paint_loops(self, painter, row, clip, rect, full, body, ink):
        shade = mix(body, "#1c1c1e", 0.35)
        left = rect.right()
        while left < full.right() - 0.5 and left <= self.viewport().width():
            width = rect.width()
            if not clip.is_midi and self.arrangement.tempos:
                width = self.scale * (self.arrangement.clock.advance(self.beat(left), clip.length) - self.beat(left))
            width = max(width, 0.5)
            piece = QRectF(left, rect.y(), min(width, full.right() - left), rect.height())
            left += width
            if piece.right() < self.header or piece.left() > self.viewport().width():
                continue
            painter.save()
            painter.setPen(QPen(QColor("#0e0e10"), 1))
            painter.setBrush(shade)
            painter.drawRoundedRect(piece, 7, 7)
            painter.setClipRect(piece.adjusted(1, 1, -1, -1), Qt.ClipOperation.IntersectClip)
            painter.setOpacity(painter.opacity() * 0.6)
            self.paint_region_body(painter, clip, QRectF(piece.left(), rect.y(), width, rect.height()), ink)
            painter.restore()

    def paint_region_body(self, painter, clip, rect, ink):
        top = rect.y() + (TITLE + 2 if self.lane >= 44 else 2)
        area = QRectF(rect.x(), top, rect.width(), rect.bottom() - top - 2)
        if clip.is_midi:
            self.paint_notes(painter, clip, area, ink)
        else:
            peaks = self.peaks.get(clip.source_key)
            if peaks is None:
                painter.setPen(ink)
                painter.drawText(area.adjusted(6, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, "Audio file missing")
            elif len(peaks):
                self.paint_wave(painter, clip, peaks, area, ink)

    def paint_wave(self, painter, clip, peaks, area, ink):
        count = len(peaks)
        first = count * clip.source_start / clip.duration
        last = max(first + 1e-6, count * clip.end / clip.duration)
        left = max(area.left(), self.header - 2)
        right = min(area.right(), self.viewport().width() + 2)
        columns = int(right - left)
        if columns < 1:
            return
        pixels = np.arange(columns + 1) + left - area.left()
        if self.arrangement.tempos:
            clock = self.arrangement.clock
            start = self.beat(area.left())
            beats = [start, *(b for b in clock.beats if start < b < self.beat(area.right())), self.beat(area.right())]
            positions = np.interp(start + pixels / self.scale, beats,
                                  [first + clock.span(start, b) * count / clip.duration for b in beats])
        else:
            positions = first + pixels / area.width() * (last - first)
        indices = np.clip(positions.astype(int), 0, count - 1)
        block = peaks[:indices[-1] + 1]
        gain = 10 ** (clip.gain_db / 20)
        low = np.clip(np.minimum.reduceat(block[:, 0], indices) * gain, -1, 1)
        high = np.clip(np.maximum.reduceat(block[:, 1], indices) * gain, -1, 1)
        middle, scale = area.center().y(), area.height() / 2
        x = left + np.arange(columns + 1)
        upper = middle - np.maximum(high * scale, 0.4)
        lower = middle - np.minimum(low * scale, -0.4)
        points = [QPointF(a, b) for a, b in zip(x.tolist(), upper.tolist())]
        points += [QPointF(a, b) for a, b in zip(x[::-1].tolist(), lower[::-1].tolist())]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawPolygon(QPolygonF(points))

    def paint_notes(self, painter, clip, area, ink):
        notes = clip.played_notes()
        if not notes:
            return
        pitches = [pitch for _, _, pitch, _ in notes]
        low, high = min(pitches), max(pitches)
        if high - low < 11:
            low, high = low - (11 - high + low) // 2, high + (12 - high + low) // 2
        row = area.height() / (high - low + 1)
        pixels = area.width() / clip.beats
        painter.setPen(Qt.PenStyle.NoPen)
        for start, length, pitch, velocity in notes:
            shade = QColor(ink)
            shade.setAlpha(110 + velocity)
            painter.setBrush(shade)
            painter.drawRect(QRectF(area.x() + start * pixels, area.y() + (high - pitch) * row,
                                    max(2, length * pixels - 1), max(1.6, row - 0.6)))

    def fade_fraction(self, clip, name):
        length = self.arrangement.clip_beats(clip)
        direction = 1 if name == "fade_in" else -1
        edge = clip.beat if direction == 1 else clip.beat + length
        end = self.arrangement.clock.advance(edge, direction * clip.visible_fade(name))
        return abs(edge - end) / length

    def paint_fades(self, painter, clip, rect):
        for name, from_left in (("fade_in", True), ("fade_out", False)):
            duration = clip.fade_duration(name)
            if not duration:
                continue
            direction = 1 if from_left else -1
            edge = rect.left() if from_left else rect.right()
            seconds = clip.visible_fade(name)
            distance = self.fade_fraction(clip, name) * rect.width()
            source_edge = clip.source_start if from_left else clip.end
            initial = (source_edge - clip.fade_anchor(name)) * direction / duration
            ramp = np.clip(initial + np.linspace(0, 1, 17) * seconds / duration, 0, 1)
            ramp = ramp ** (2.0 ** (-2 * getattr(clip, f"{name}_curve")))
            top = rect.y() + (TITLE if self.lane >= 44 else 1)
            height = rect.bottom() - top
            curve = [QPointF(edge + direction * distance * step / 16, rect.bottom() - value * height)
                     for step, value in enumerate(ramp.tolist())]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 95))
            painter.drawPolygon(QPolygonF([QPointF(edge, top), *curve, QPointF(edge + direction * distance, top)]))
            painter.setPen(QPen(QColor("#ffffff"), 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(QPolygonF(curve))

    def hidden_regions(self):
        """Regions drawn by the current gesture instead of at their stored place."""
        gesture = self.gesture
        if gesture is None or gesture.target is None or gesture.data.get("copy"):
            return set()
        if gesture.kind == "move":
            return set(self.selected_clips)
        return {(gesture.row, gesture.index)} if gesture.kind in ("trim_start", "trim_end", "fade_in", "fade_out",
                                                                  "loop", "stretch") else set()

    def paint_gesture(self, painter):
        gesture = self.gesture
        if gesture is None or gesture.target is None:
            return
        tracks = self.arrangement.tracks
        if gesture.kind == "move":
            target_row, beat = gesture.target
            anchor = tracks[gesture.row].clips[gesture.index]
            for row, index in self.selected_clips:
                destination = row + target_row - gesture.row
                if self.valid_row(destination):
                    clip = tracks[row].clips[index]
                    self.paint_region(painter, destination, clip, clip.beat + beat - anchor.beat, True, ghost=True)
        elif gesture.kind in ("trim_start", "trim_end", "fade_in", "fade_out", "loop"):
            self.paint_region(painter, gesture.row, gesture.target, gesture.target.beat, True)
        elif gesture.kind == "stretch":
            clip = tracks[gesture.row].clips[gesture.index]
            self.paint_region(painter, gesture.row, clip, clip.beat, True)
            outline = self.clip_rect(gesture.row, clip)
            outline.setWidth(gesture.target * self.scale)
            painter.setPen(QPen(QColor(C["automation"]), 2))
            painter.setBrush(QColor(245, 207, 69, 40))
            painter.drawRoundedRect(outline, 4, 4)
        elif gesture.kind == "draw":
            first, last = gesture.target
            painter.setPen(QPen(QColor("#ffffff"), 1.4))
            painter.setBrush(mix(track_color(tracks[gesture.row], gesture.row), "#101012", 0.25))
            painter.drawRoundedRect(QRectF(self.x(first), self.y(gesture.row) + 2, (last - first) * self.scale,
                                           self.lane - 5), 4, 4)
        elif gesture.kind in ("lasso", "zoom", "fade"):
            painter.setPen(QPen(QColor("#ffffff"), 1, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(120, 170, 255, 45))
            painter.drawRect(QRectF(gesture.origin, gesture.target).normalized())

    # ------------------------------------------------------------ automation
    def parameter(self, row):
        """The automation parameter shown on a track."""
        if row in self.lane_controls:
            slot, name, kind = self.lane_controls[row]
            if self.valid_row(row) and slot < len(self.arrangement.tracks[row].effects):
                effect = device(self.arrangement.tracks[row], slot)
                if effect is not None and device_kind(effect) == kind:
                    return slot, name
            del self.lane_controls[row]
        return self.automation_param

    def control_scale(self, row, parameter):
        return ControlScale(device(self.arrangement.tracks[row], parameter[0]), parameter[1])

    def parameter_label(self, row):
        parameter = self.parameter(row)
        if parameter in ("volume", "pan"):
            return parameter.title()
        return control_label(device(self.arrangement.tracks[row], parameter[0]), parameter[1])

    def point_y(self, row, value):
        parameter = self.parameter(row)
        if parameter not in ("volume", "pan"):
            return self.y(row) + 9 + (1 - self.control_scale(row, parameter).fraction(value)) * (self.lane - 20)
        if parameter == "pan":
            return self.y(row) + 9 + (1 - value) / 2 * (self.lane - 20)
        top = self.y(row) + 11
        if value >= -36:
            return top + (12 - value) * (self.lane - 34) / 48
        return top + self.lane - 34 + (-36 - value) * 12 / 44

    def automation_point(self, row, position):
        """(beat, value) under the mouse."""
        beat, parameter = min(MAX_AUTOMATION_BEAT, self.arrangement.grid_beat(self.beat(position.x()))), self.parameter(row)
        height = (position.y() - self.y(row) - 9) / (self.lane - 20)
        if parameter == "pan":
            return beat, max(-1, min(1, round(1 - 2 * height, 2)))
        if parameter != "volume":
            return beat, self.control_scale(row, parameter).value(1 - height)
        height = position.y() - self.y(row) - 11
        if height <= self.lane - 34:
            db = 12 - height * 48 / (self.lane - 34)
        else:
            db = -36 - (height - (self.lane - 34)) * 44 / 12
        return beat, max(-80, min(12, round(db, 1)))

    def paint_automation(self, painter, width):
        for row, track in enumerate(self.arrangement.tracks):
            y = self.y(row)
            if not self.row_shown(row) or y + self.lane < self.ruler or y > self.viewport().height():
                continue
            painter.fillRect(self.header, y, width - self.header, self.lane - 1, QColor(20, 20, 22, 130))
            painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
            parameter = self.parameter(row)
            tint = QColor({"volume": C["automation"], "pan": "#6fd36b"}.get(parameter, "#c58af9"))
            plugin = parameter not in ("volume", "pan")
            neutral = self.point_y(row, static_value(track, parameter) if plugin else 0)
            painter.drawLine(QLineF(self.header, neutral, width, neutral))
            points = curve_of(track, parameter)
            preview = None
            gesture = self.gesture
            if gesture is not None and gesture.kind == "automation" and gesture.row == row:
                old, preview = gesture.data["old"], gesture.target
                points = sorted([point for point in points if point[0] not in (old, preview[0])] + [preview])
            color = QColor(tint)
            if not track.automation or not points:
                color.setAlpha(110)
            painter.setPen(QPen(color, 1.6))
            painter.setBrush(color)
            if points:
                coords = [QPointF(self.x(beat), self.point_y(row, value)) for beat, value in points]
                painter.drawPolyline(QPolygonF([QPointF(self.header, coords[0].y()), *coords,
                                                QPointF(width, coords[-1].y())]))
                for point in coords:
                    painter.drawEllipse(point, 3.5, 3.5)
            elif parameter != "pan":
                painter.drawLine(QLineF(self.header, neutral, width, neutral))
            if preview is not None:
                beat, value = preview
                text = (self.control_scale(row, parameter).format(value) if plugin
                        else f"{value:+.1f} dB" if parameter == "volume" else f"{value * 64:+.0f}")
                place = QPointF(self.x(beat) + 8, max(y + 13, self.point_y(row, value) - 6))
                painter.setPen(QColor("#ffffff"))
                painter.drawText(place, text)

    def press_automation(self, row, point, mouse_button):
        if not self.valid_row(row):
            return
        nearby = next((key for key in curve_of(self.arrangement.tracks[row], self.parameter(row))
                       if (point - QPointF(self.x(key[0]), self.point_y(row, key[1]))).manhattanLength() <= 9), None)
        if mouse_button == Qt.MouseButton.RightButton:
            if nearby is not None:
                self.automation_edited.emit(row, nearby[0], None)
        elif mouse_button == Qt.MouseButton.LeftButton:
            self.selected.emit(row, -1)
            if self.tool == "eraser":
                if nearby is not None:
                    self.automation_edited.emit(row, nearby[0], None)
                return
            self.gesture = Gesture("automation", point, row, target=nearby or self.automation_point(row, point),
                                   started=True, data={"old": nearby[0] if nearby is not None else None})
            self.redraw()

    # ----------------------------------------------------------------- hints
    def fade_handle(self, rect, clip, field_name):
        distance = self.fade_fraction(clip, field_name) * (rect.width() - 12)
        x = rect.left() + 6 + distance if field_name == "fade_in" else rect.right() - 6 - distance
        return QPointF(x, rect.top() + (21 if field_name == "fade_in" else 29))

    def clip_gesture(self, point, rect, clip, selected):
        """Smart pointer: the place inside a region decides what a drag does."""
        full = self.region_rect(self.track_at(point.y()), clip)
        if full.right() - point.x() <= 8 and point.y() <= rect.top() + TITLE and rect.width() >= 18:
            return "loop"
        if point.x() > rect.right() + 1:
            return "loop" if full.right() - point.x() <= 8 else "move"
        if rect.width() < 18:
            return "move"
        if selected and not clip.is_midi:
            for name in ("fade_in", "fade_out"):
                if (point - self.fade_handle(rect, clip, name)).manhattanLength() <= 8:
                    return name
        if not clip.is_midi and rect.width() >= 36:
            if point.y() <= rect.top() + 14 and point.x() - rect.left() <= 12:
                return "fade_in"
            if rect.top() + TITLE < point.y() <= rect.top() + TITLE + 14 and rect.right() - point.x() <= 12:
                return "fade_out"
        if point.y() >= rect.top() + rect.height() * 0.4:
            if point.x() - rect.left() <= 7:
                return "trim_start"
            if rect.right() - point.x() <= 7:
                return "trim_end"
        return "move"

    def tool_cursor(self, name):
        if name == "pointer":
            return QCursor(Qt.CursorShape.ArrowCursor)
        if name == "marquee":
            return QCursor(Qt.CursorShape.CrossCursor)
        picture = pixmap(name, "#ffffff", 22, self.devicePixelRatioF())
        hot = {"pencil": (4, 18), "eraser": (6, 14), "scissors": (11, 4), "glue": (11, 3)}.get(name, (9, 9))
        return QCursor(picture, *hot)

    def update_cursor(self, point, modifiers):
        shape = Qt.CursorShape.ArrowCursor
        if point.x() >= self.header and point.y() >= self.ruler and not self.automation:
            tool = self.command_tool if modifiers & Qt.KeyboardModifier.ControlModifier else self.tool
            if tool != "pointer":
                self.viewport().setCursor(self.tool_cursor(tool))
                return
            row, index, clip = self.region_at(point)
            if clip is not None:
                mode = self.clip_gesture(point, self.clip_rect(row, clip), clip, (row, index) in self.selected_clips)
                shape = {"loop": Qt.CursorShape.PointingHandCursor, "trim_start": Qt.CursorShape.SplitHCursor,
                         "trim_end": Qt.CursorShape.SplitHCursor, "fade_in": Qt.CursorShape.SizeHorCursor,
                         "fade_out": Qt.CursorShape.SizeHorCursor}.get(mode, shape)
        elif point.x() >= self.header and point.y() < CYCLE_STRIP and self.time_range:
            if min(abs(point.x() - self.x(edge)) for edge in self.time_range) <= 6:
                shape = Qt.CursorShape.SplitHCursor
        self.viewport().setCursor(shape)

    # ----------------------------------------------------------------- mouse
    def mousePressEvent(self, event):
        self.close_editor(commit=True)
        point = event.position()
        if self.arrangement is None:
            return
        self.setFocus()
        if point.y() < self.ruler:
            if point.x() >= self.header:
                self.press_ruler(point, event)
            return
        row = self.track_at(point.y())
        if stack := self.stack_at(point.y()):
            hit = self.press_stack(stack, point, event)
            if hit == "volume":
                self.view.begin_mix_gesture(self)
                self.gesture = Gesture("stack", point, target=stack, started=True)
                self.drag_header(point)
            return
        if point.x() < self.header:
            self.press_header(row, point, event)
            return
        control = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self.automation and not control and not shift:
            self.press_automation(row, point, event.button())
            return
        hit_row, index, clip = self.region_at(point)
        if event.button() == Qt.MouseButton.RightButton:
            if clip is not None and (row, index) not in self.selected_clips:
                self.selected.emit(row, index)
            elif clip is None and self.valid_row(row):
                self.selected.emit(row, -1)
            self.view.region_menu(row, index, self.beat(point.x()), event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if (lane := self.take_at(point)) is not None:
            self.gesture = Gesture("swipe", point, *lane)
            return
        tool = self.command_tool if control else self.tool
        beat = self.arrangement.grid_beat(self.beat(point.x()))
        if tool == "zoom":
            self.gesture = Gesture("zoom", point)
            return
        if tool == "marquee":
            self.gesture = Gesture("marquee", point, row, index, data={"toggle": control and clip is not None})
            return
        if not self.valid_row(row):
            self.marquee = None
            self.gesture = Gesture("lasso", point)
            self.view.select(self.selection[0], -1)
            return
        if tool == "fade":
            self.gesture = Gesture("fade", point, row)
            return
        if tool in ("eraser", "mute", "scissors", "glue"):
            if clip is not None:
                self.view.apply_tool(tool, row, index, beat)
            return
        if self.marquee is not None:
            inside = self.marquee[0] <= self.beat(point.x()) <= self.marquee[1] and (
                self.marquee[2] <= row <= self.marquee[3])
            if inside and tool == "pointer":
                self.view.cut_marquee()
                return
            self.marquee = None
            self.redraw()
        if clip is None:
            if tool == "pencil":
                self.selected.emit(row, -1)
                self.gesture = Gesture("draw", point, row)
                return
            self.gesture = Gesture("lasso", point, row, data={"add": shift})
            if not shift:
                self.selected.emit(row, -1)
            return
        if shift:
            self.selection_toggled.emit(row, index)
            return
        if not clip.is_midi and clip.take_list and self.takes_handle(self.clip_rect(row, clip)).contains(point):
            self.view.toggle_take_lanes(row)
            return
        chosen = (row, index) in self.selected_clips
        mode = self.clip_gesture(point, self.clip_rect(row, clip), clip, chosen)
        if not chosen or mode != "move":
            self.selected.emit(row, index)
        copy = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        if copy and mode == "trim_end":
            mode = "stretch"
        self.gesture = Gesture(mode, point, row, index, data={"copy": copy and mode == "move", "chosen": chosen})

    def press_ruler(self, point, event):
        beat = self.arrangement.grid_beat(self.beat(point.x()))
        if event.button() == Qt.MouseButton.RightButton:
            self.view.ruler_menu(beat, event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if point.y() < CYCLE_STRIP:
            mode = "create"
            name = "punch_bounds" if self.punch and point.y() >= CYCLE_STRIP / 2 else "time_range"
            if bounds := getattr(self, name):
                left, right = map(self.x, bounds)
                if abs(point.x() - left) <= 6:
                    mode = "start"
                elif abs(point.x() - right) <= 6:
                    mode = "end"
                elif left < point.x() < right:
                    mode = "move"
            self.gesture = Gesture("cycle", point, data={"mode": mode, "range": name})
        elif point.y() < RULER_HEIGHT:
            self.gesture = Gesture("scrub", point, started=True)
            self.seeked.emit(beat)
        elif self.global_lane(point) != "tempo":
            if (marker := self.global_event(point)) is not None:
                self.gesture = Gesture("marker", point, data={"marker": marker})

    def press_header(self, row, point, event):
        if not self.valid_row(row):
            if event.button() == Qt.MouseButton.RightButton:
                self.view.header_menu(-1, event.globalPosition().toPoint())
            return
        track = self.arrangement.tracks[row]
        hit = next((key for key, rect in self.header_rects(row).items() if rect.contains(point)), None)
        if event.button() == Qt.MouseButton.RightButton:
            self.selected.emit(row, -1)
            self.view.header_menu(row, event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if row != self.selection[0] or hit not in ("mute", "solo", "record", "volume", "pan"):
            mods = event.modifiers()
            if mods & Qt.KeyboardModifier.ControlModifier:
                current = set(getattr(self.view, "selected_tracks", ()))
                if self.selection[0] >= 0:
                    current.add(self.selection[0])
                if row in current:
                    current.discard(row)
                else:
                    current.add(row)
                self.view.select_tracks(current, active=row)
            elif mods & Qt.KeyboardModifier.ShiftModifier and self.selection[0] >= 0:
                lo, hi = sorted((self.selection[0], row))
                self.view.select_tracks(set(range(lo, hi + 1)), active=row)
            else:
                self.view.select_track(row)
        if hit in ("mute", "solo"):
            self.switched.emit(row, hit)
        elif hit == "record":
            self.view.toggle_arm(row)
        elif hit == "param":
            self.view.automation_menu(self.viewport().mapToGlobal(point.toPoint()))
        elif hit == "read":
            corner = self.header_rects(row)["read"].bottomLeft().toPoint()
            self.view.automation_mode_menu(row, self.viewport().mapToGlobal(corner))
        elif hit in ("volume", "pan"):
            field_name = "gain_db" if hit == "volume" else "pan"
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                self.view.set_track_value(row, field_name, 0)
                return
            self.view.begin_mix_gesture(self)
            self.gesture = Gesture(hit, point, row, started=True, data={"value": self.shown(track, hit)})
            if hit == "volume":
                self.drag_header(point)
        else:
            self.gesture = Gesture("track", point, row)

    def drag_header(self, point):
        gesture = self.gesture
        if gesture.kind in ("volume", "stack"):
            stack = gesture.target
            rect = (self.stack_rects(stack) if stack else self.header_rects(gesture.row))["volume"]
            value = round(fader_db(max(0, min(1, (point.x() - rect.x() - 6) / (rect.width() - 12)))), 1)
            if abs(value) < 0.6:
                value = 0.0
            self.view.set_channel_value(("bus", stack) if stack else ("track", gesture.row), "gain_db", value, self)
        else:
            value = gesture.data["value"] + (gesture.origin.y() - point.y()) / 90
            value = 0.0 if abs(value) < 0.04 else round(max(-1, min(1, value)), 2)
            self.view.set_mix_value(gesture.row, "pan", value, self)
        self.redraw()

    def mouseMoveEvent(self, event):
        point = event.position()
        gesture = self.gesture
        if gesture is None:
            self.update_cursor(point, event.modifiers())
            return
        if not gesture.started:
            if (point - gesture.origin).manhattanLength() < QApplication.startDragDistance():
                return
            gesture.started = True
        self.scroll_at_edge(point)
        kind = gesture.kind
        model = self.arrangement
        if kind in ("volume", "pan", "stack"):
            self.drag_header(point)
            return
        if kind == "scrub":
            self.seeked.emit(model.grid_beat(self.beat(point.x())))
            return
        if kind == "automation":
            gesture.target = self.automation_point(gesture.row, point)
        elif kind == "cycle":
            gesture.target = self.cycle_target(gesture, point)
        elif kind == "marker":
            gesture.target = model.grid_beat(gesture.data["marker"].beat + (point.x() - gesture.origin.x()) / self.scale)
        elif kind == "track":
            gesture.target = self.gap_at(point.y())
        elif kind in ("lasso", "zoom", "fade"):
            gesture.target = QPointF(max(self.header, point.x()), max(self.ruler, point.y()))
        elif kind == "marquee":
            beats = sorted(model.grid_beat(self.beat(x)) for x in (gesture.origin.x(), point.x()))
            rows = sorted(max(0, min(len(model.tracks) - 1, self.track_at(y))) for y in (gesture.origin.y(), point.y()))
            self.marquee = (*beats, *rows) if beats[0] < beats[1] and model.tracks else None
            gesture.target = self.marquee
        elif kind == "swipe":
            gesture.target = tuple(sorted(max(0, self.beat(x)) for x in (gesture.origin.x(), point.x())))
        elif kind == "draw":
            step = model.snap_step or 0.25
            first = floor(self.beat(gesture.origin.x()) / step) * step
            gesture.target = first, max(first + step, model.grid_beat(self.beat(point.x())))
        else:
            self.drag_region(gesture, point)
        self.redraw()

    def scroll_at_edge(self, point):
        if self.gesture.kind in ("track", "volume", "pan", "stack"):
            return
        bar = self.horizontalScrollBar()
        if point.x() > self.viewport().width() - 14:
            if bar.value() >= bar.maximum() - 30:
                bar.setMaximum(bar.maximum() + 60)
            bar.setValue(bar.value() + 20)
            self.gesture.origin -= QPointF(20, 0)
        elif self.header < point.x() < self.header + 10 and bar.value() > 0:
            step = min(20, bar.value())
            bar.setValue(bar.value() - step)
            self.gesture.origin += QPointF(step, 0)

    def cycle_target(self, gesture, point):
        grid = self.arrangement.grid_beat
        mode, current = gesture.data["mode"], getattr(self, gesture.data["range"])
        beat = grid(self.beat(point.x()))
        if mode == "create":
            bounds = sorted((grid(self.beat(gesture.origin.x())), beat))
        elif mode == "start":
            bounds = sorted((beat, current[1]))
        elif mode == "end":
            bounds = sorted((current[0], beat))
        else:
            first, last = current
            start = grid(first + (point.x() - gesture.origin.x()) / self.scale)
            bounds = [start, start + last - first]
        return tuple(bounds) if bounds[0] < bounds[1] else None

    def drag_region(self, gesture, point):
        model = self.arrangement
        clip = model.tracks[gesture.row].clips[gesture.index]
        delta = (point.x() - gesture.origin.x()) / self.scale
        if gesture.kind == "move":
            rows = [row for row, _ in self.selected_clips]
            row = gesture.row
            target_row = max(row - min(rows), min(len(model.tracks) - 1 + row - max(rows), self.track_at(point.y())))
            beat = model.aligned_beat(clip.beat + delta)
            beats = [model.tracks[r].clips[i].beat for r, i in self.selected_clips]
            beat = max(clip.beat - min(beats), min(MAX_START_BEAT + clip.beat - max(beats), beat))
            gesture.target = target_row, beat
        elif gesture.kind == "loop":
            length = model.grid_beat(self.beat(point.x())) - clip.beat
            gesture.target = clip.model_copy(update={"loop_beats": length if length > model.clip_beats(clip) + 1e-6 else 0})
        elif gesture.kind == "stretch":
            gesture.target = max(0.02, model.grid_beat(clip.beat + model.clip_beats(clip) + delta) - clip.beat)
        else:
            gesture.target = self.edit_clip(clip, gesture.kind, delta, gesture.row)

    def edit_clip(self, clip, mode, delta, row):
        model = self.arrangement
        clock = model.clock
        if mode.startswith("fade"):
            direction = 1 if mode == "fade_in" else -1
            rect = self.clip_rect(row, clip)
            anchor = clip.beat if direction == 1 else clip.beat + model.clip_beats(clip)
            current = clock.advance(anchor, direction * clip.visible_fade(mode))
            seconds = direction * clock.span(current, current + delta * rect.width() / (rect.width() - 12))
            value = max(0, min(clip.length, clip.visible_fade(mode) + seconds))
            anchor = "fade_in_start" if mode == "fade_in" else "fade_out_end"
            return clip.model_copy(update={mode: value, anchor: None})
        if clip.is_midi:
            return trim_midi(model, clip, mode, delta)
        minimum = min(clip.length, MIN_EDIT_LENGTH)
        if mode == "trim_start":
            beat = model.aligned_beat(clip.beat + delta)
            start = clip.source_start + clock.span(clip.beat, beat)
            start = max(0, min(clip.end - minimum, start))
            position = max(0, min(MAX_START_BEAT, clock.advance(clip.beat, start - clip.source_start)))
            return clip.cropped(start, clip.end, position)
        end_beat = clip.beat + model.clip_beats(clip)
        end = clip.end + clock.span(end_beat, model.grid_beat(end_beat + delta))
        return clip.cropped(clip.source_start, min(clip.duration, max(clip.source_start + minimum, end)), clip.beat)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.gesture is None:
            return
        gesture, self.gesture = self.gesture, None
        kind, target, row, index = gesture.kind, gesture.target, gesture.row, gesture.index
        if kind in ("volume", "pan", "stack"):
            self.view.end_mix_gesture(self)
        elif kind == "automation":
            self.automation_edited.emit(row, gesture.data["old"], target)
        elif kind == "cycle":
            if gesture.data["range"] == "punch_bounds":
                if gesture.started and target is not None:
                    self.punch_bounds = target
                elif not gesture.started:
                    self.view.toggle_autopunch()
            elif gesture.started and target is not None:
                self.range_selected.emit(target)
            elif not gesture.started:
                self.view.toggle_cycle()
        elif kind == "marker":
            if target is None:
                self.seeked.emit(gesture.data["marker"].beat)
            else:
                self.view.move_marker(gesture.data["marker"], target)
        elif kind == "track":
            if target is not None:
                self.view.move_track(row, target)
        elif kind == "lasso":
            if target is not None:
                self.select_area(QRectF(gesture.origin, target).normalized(), gesture.data.get("add"))
        elif kind == "zoom":
            self.finish_zoom(gesture)
        elif kind == "fade":
            if target is not None:
                first, last = sorted((self.beat(gesture.origin.x()), self.beat(target.x())))
                self.view.apply_fade_tool(row, first, last)
        elif kind == "marquee":
            if not gesture.started:
                self.marquee = None
                if gesture.data["toggle"]:
                    self.selection_toggled.emit(row, index)
            elif self.marquee is not None:
                self.view.marquee_selected()
        elif kind == "swipe":
            beat = self.beat(gesture.origin.x())
            self.view.swipe_take(row, index, *(target or (beat, beat)))
        elif kind == "draw":
            self.view.draw_region(row, self.beat(gesture.origin.x()), target)
        elif kind == "scrub":
            pass
        elif target is None:
            if kind != "move" or gesture.data.get("chosen"):
                self.selected.emit(row, index)
        elif kind == "move":
            if gesture.data["copy"]:
                self.view.copy_region_to(row, index, *target)
            else:
                self.moved.emit(row, index, *target)
        elif kind == "stretch":
            self.view.stretch_region(row, index, target)
        else:
            self.edited.emit(row, index, target)
        self.redraw()

    def select_area(self, area, add):
        found = set(self.selected_clips) if add else set()
        for row, track in enumerate(self.arrangement.tracks):
            for index, clip in enumerate(track.clips):
                if self.region_rect(row, clip).intersects(area):
                    found.add((row, index))
        if found:
            self.view.set_selection(min(found), found)

    def finish_zoom(self, gesture):
        if gesture.target is None or abs(gesture.target.x() - gesture.origin.x()) < 8:
            if self.zoom_stack:
                self.scale, value = self.zoom_stack.pop()
                self.update_scrollbars()
                self.horizontalScrollBar().setValue(value)
                self.view.show_zoom()
            return
        self.zoom_stack.append((self.scale, self.horizontalScrollBar().value()))
        self.zoom_to(*sorted((self.beat(gesture.origin.x()), self.beat(gesture.target.x()))))

    def mouseDoubleClickEvent(self, event):
        point = event.position()
        if event.button() != Qt.MouseButton.LeftButton or self.arrangement is None:
            return
        self.gesture = None
        if point.y() < self.ruler:
            if point.x() < self.header:
                return
            if point.y() >= RULER_HEIGHT:
                beat, lane = self.arrangement.grid_beat(self.beat(point.x())), self.global_lane(point)
                if lane == "tempo":
                    self.view.edit_timing(beat)
                elif lane == "chord":
                    self.view.edit_chord(self.global_event(point), beat)
                else:
                    self.view.edit_marker(self.global_event(point), beat)
            elif point.y() >= CYCLE_STRIP:
                self.view.window.toggle_play()
            else:
                self.view.toggle_cycle()
            return
        row = self.track_at(point.y())
        if stack := self.stack_at(point.y()):
            hit = next((name for name, rect in self.stack_rects(stack).items() if rect.contains(point)), None)
            if hit == "name":
                self.view.rename_target(("bus", stack))
            elif hit == "volume":
                self.view.set_channel_value(("bus", stack), "gain_db", 0, None)
            elif hit is not None:
                self.press_stack(stack, point, event)
            return
        if point.x() < self.header:
            if not self.valid_row(row):
                self.view.new_tracks()
            elif (rects := self.header_rects(row))["name"].contains(point):
                self.edit_name(row, rects["name"])
            elif "volume" in rects and rects["volume"].contains(point):
                self.view.set_track_value(row, "gain_db", 0)
            elif "pan" in rects and rects["pan"].contains(point):
                self.view.set_track_value(row, "pan", 0)
            elif rects["icon"].contains(point):
                menu = self.view.icon_menu(row)
                menu.exec(event.globalPosition().toPoint())
                menu.deleteLater()
            return
        if self.automation:
            return
        row, index, clip = self.region_at(point)
        if clip is not None:
            self.waveform_requested.emit(row, index)
        elif self.valid_row(row) and self.arrangement.tracks[row].kind == "instrument":
            self.view.draw_region(row, self.beat(point.x()), None)

    def edit_name(self, row, rect):
        self.close_editor()
        self.editor = QLineEdit(self.arrangement.tracks[row].name, self.viewport())
        self.editor.setMaxLength(100)
        self.editor.setGeometry(rect.adjusted(-4, -2, 0, 2).toRect())
        self.editor.setProperty("row", row)
        self.editor.selectAll()
        self.editor.editingFinished.connect(lambda: self.close_editor(commit=True))
        self.editor.show()
        self.editor.setFocus()

    def close_editor(self, commit=False):
        editor, self.editor = self.editor, None
        if editor is None:
            return
        row, text = editor.property("row"), editor.text().strip()
        editor.hide()
        editor.deleteLater()
        if commit and text and self.valid_row(row):
            self.view.rename_track(row, text)
        self.setFocus()

    def wheelEvent(self, event):
        delta = event.angleDelta()
        steps = (delta.y() or delta.x()) / 120
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_scale(self.scale * 1.18 ** steps, event.position().x())
        elif event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.set_lane(self.lane + 8 * steps)
        elif event.modifiers() & Qt.KeyboardModifier.ShiftModifier or (delta.x() and not delta.y()):
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - round(steps * 90))
        else:
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() - round(steps * 60))
        event.accept()

    # ----------------------------------------------------------------- drops
    @staticmethod
    def dropped_files(mime):
        return [url.toLocalFile() for url in mime.urls()
                if url.isLocalFile() and url.toLocalFile().lower().endswith((*AUDIO_SUFFIXES, ".mid", ".midi"))]

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(SAMPLE_MIME) or self.dropped_files(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dropEvent(self, event):
        point = event.position()
        track = self.track_at(point.y()) if point.y() >= self.ruler else -1
        beat = self.arrangement.aligned_beat(max(0, self.beat(point.x())))
        mime = event.mimeData()
        if mime.hasFormat(SAMPLE_MIME):
            sample_id, _, name = bytes(mime.data(SAMPLE_MIME)).decode("utf-8").partition("\n")
            self.view.insert_sample(sample_id, name, track, beat)
            event.acceptProposedAction()
        elif paths := self.dropped_files(mime):
            self.imported.emit(paths, track, beat)
            event.acceptProposedAction()


def trim_midi(model, clip, mode, delta):
    minimum = 0.0625
    if mode == "trim_end":
        end = clip.beat + clip.beats
        return clip.model_copy(update={"beats": max(minimum, model.grid_beat(end + delta) - clip.beat), "loop_beats": 0})
    beat = min(clip.beat + clip.beats - minimum, model.aligned_beat(clip.beat + delta))
    shift = beat - clip.beat
    offset = clip.offset + shift
    update = {"beat": beat, "beats": clip.beats - shift, "offset": max(0, offset), "loop_beats": 0}
    if offset < 0:
        # Extending past the first note adds empty time in front of the content.
        update["notes"] = [note.model_copy(update={"start": note.start - offset}) for note in clip.notes]
    return clip.model_copy(update=update)


def clip_peaks(data, limit=OVERVIEW_BLOCKS):
    block = max(1, ceil(len(data) / limit))
    starts = np.arange(0, len(data), block)
    low = np.minimum.reduceat(data, starts, axis=0).min(axis=1)
    high = np.maximum.reduceat(data, starts, axis=0).max(axis=1)
    return np.clip(np.column_stack((low, high)), -1, 1)
