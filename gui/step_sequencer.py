"""Step Sequencer: the notes of a MIDI region as a grid of steps."""

from math import ceil, floor

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QFrame, QScrollArea, QVBoxLayout, QWidget

from app.theme import COLORS as C
from gui.chrome import caption, editor_tabs, info_label, local_bar, menu_button
from gui.piano_roll import velocity_color
from models.arrangement import MidiNote
from models.instrument import note_name

STEPS = {"1/4": 1, "1/8": 0.5, "1/8T": 1 / 3, "1/16": 0.25, "1/16T": 1 / 6, "1/32": 0.125}
DRUM_ROWS = (36, 38, 37, 39, 42, 46, 41, 45, 48, 49, 51, 56, 54, 70)
HEADER = 116
ROW = 30
TOP = 18


class StepGrid(QWidget):
    """Click turns steps on or off, a horizontal drag paints them, a vertical drag sets the velocity."""

    def __init__(self, sequencer):
        super().__init__()
        self.sequencer = sequencer
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.drag = None
        self.current = None
        self.cell = 30

    def layout_size(self):
        count = self.sequencer.count
        width = max(20, min(46, (self.sequencer.scroll.viewport().width() - HEADER - 12) / max(1, count)))
        self.cell = width
        self.setMinimumSize(round(HEADER + count * width + 8), TOP + ROW * len(self.sequencer.rows) + 6)
        self.update()

    def rect_of(self, row, step):
        return QRectF(HEADER + step * self.cell + 1.5, TOP + row * ROW + 3, self.cell - 3, ROW - 6)

    def cell_at(self, point):
        row, step = floor((point.y() - TOP) / ROW), floor((point.x() - HEADER) / self.cell)
        return (row, step) if 0 <= row < len(self.sequencer.rows) and 0 <= step < self.sequencer.count else None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(C["content"]))
        sequencer = self.sequencer
        if sequencer.clip is None:
            painter.setPen(QColor(C["text_dim"]))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Select a MIDI region to edit its steps.")
            return
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        active = sequencer.active_steps()
        per_beat = max(1, round(1 / sequencer.step))
        for step in range(sequencer.count):
            if step % per_beat == 0:
                painter.setPen(QColor(C["text_dim"]))
                painter.drawText(QPointF(HEADER + step * self.cell + 3, 13), str(step // per_beat + 1))
        for row, pitch in enumerate(sequencer.rows):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(C["header"]))
            painter.drawRoundedRect(QRectF(4, TOP + row * ROW + 3, HEADER - 12, ROW - 6), 4, 4)
            painter.setPen(QColor(C["text"]))
            painter.drawText(QRectF(12, TOP + row * ROW, HEADER - 20, ROW), Qt.AlignmentFlag.AlignVCenter,
                             sequencer.row_name(pitch))
            for step in range(sequencer.count):
                rect = self.rect_of(row, step)
                velocity = active.get((pitch, step))
                painter.setPen(QPen(QColor("#ffffff" if step == self.current else "#111113"), 1))
                painter.setBrush(QColor("#46464b" if step // per_beat % 2 == 0 else "#38383c"))
                painter.drawRoundedRect(rect, 4, 4)
                if velocity:
                    tint = velocity_color(velocity)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(tint.darker(230))
                    painter.drawRoundedRect(rect, 4, 4)
                    painter.setBrush(tint)
                    height = rect.height() * (0.2 + 0.8 * velocity / 127)
                    painter.drawRoundedRect(QRectF(rect.x(), rect.bottom() - height, rect.width(), height), 4, 4)

    def mousePressEvent(self, event):
        sequencer, point = self.sequencer, event.position()
        if sequencer.clip is None or event.button() != Qt.MouseButton.LeftButton:
            return
        if point.x() < HEADER:
            row = floor((point.y() - TOP) / ROW)
            if 0 <= row < len(sequencer.rows):
                sequencer.view.audition_note(sequencer.rows[row], 100)
            return
        cell = self.cell_at(point)
        if cell is None:
            return
        pitch = sequencer.rows[cell[0]]
        velocity = sequencer.active_steps().get((pitch, cell[1]))
        self.drag = {"cell": cell, "y": point.y(), "on": velocity is None, "velocity": velocity or 100, "mode": None}
        if velocity is None:
            sequencer.set_steps({(pitch, cell[1]): 100})
            sequencer.view.audition_note(pitch, 100)
            self.drag["mode"] = "new"

    def mouseMoveEvent(self, event):
        drag = self.drag
        if drag is None:
            return
        point, sequencer = event.position(), self.sequencer
        cell = self.cell_at(point)
        if drag["mode"] in (None, "new") and abs(point.y() - drag["y"]) > 6 and cell and cell[1] == drag["cell"][1]:
            drag["mode"] = "velocity"
        elif drag["mode"] in (None, "new") and cell and cell[1] != drag["cell"][1]:
            drag["mode"] = "paint"
            if not drag["on"]:
                sequencer.set_steps({(sequencer.rows[drag["cell"][0]], drag["cell"][1]): None})
        if drag["mode"] == "velocity":
            velocity = max(1, min(127, round(drag["velocity"] + (drag["y"] - point.y()) * 1.2)))
            sequencer.set_steps({(sequencer.rows[drag["cell"][0]], drag["cell"][1]): velocity}, draft=True)
        elif drag["mode"] == "paint" and cell:
            sequencer.set_steps({(sequencer.rows[drag["cell"][0]], cell[1]): 100 if drag["on"] else None})

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag is None:
            return
        if drag["mode"] == "velocity":
            self.sequencer.commit()
        elif drag["mode"] is None:
            row, step = drag["cell"]
            self.sequencer.set_steps({(self.sequencer.rows[row], step): None})


class StepSequencer(QFrame):
    def __init__(self, view):
        super().__init__()
        self.setObjectName("StepSequencer")
        self.view = view
        self.clip = None
        self.position = None
        self.rows = ()
        self.drums = False
        self.names = {}
        self.draft = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.rate = QComboBox()
        for label, step in STEPS.items():
            self.rate.addItem(label, step)
        self.rate.setCurrentIndex(self.rate.findText("1/16"))
        self.rate.setToolTip("Step rate")
        self.rate.currentIndexChanged.connect(lambda _: self.grid.layout_size())
        self.length = QComboBox()
        for bars in (1, 2, 4, 8):
            self.length.addItem(f"{bars} Bar{'s' if bars > 1 else ''}", bars)
        self.length.setToolTip("Pattern length")
        self.length.currentIndexChanged.connect(self.set_length)
        self.info = info_label()
        layout.addWidget(local_bar(editor_tabs(view, "steps"), menu_button("Functions", self.fill_functions), None,
                                   self.info, trailing=(caption("Step Rate"), self.rate, None, caption("Length"), self.length)))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.grid = StepGrid(self)
        self.scroll.setWidget(self.grid)
        layout.addWidget(self.scroll, 1)

    @property
    def step(self):
        return self.rate.currentData()

    @property
    def count(self):
        return 16 if self.clip is None else max(1, min(256, ceil(self.clip.beats / self.step - 1e-6)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.grid.layout_size()

    def row_name(self, pitch):
        return self.names.get(pitch, note_name(pitch))

    def set_region(self, position, clip):
        same = position == self.position and self.clip is not None
        self.position, self.clip, self.draft = position, clip, None
        if clip is None:
            self.rows = ()
        else:
            track = self.view.model.tracks[position[0]]
            self.drums = track.instrument.kind == "drums"
            used = {note.pitch for note in clip.notes}
            self.names = track.instrument.drum_names() if self.drums else {}
            if self.drums:
                rows = [pitch for pitch in DRUM_ROWS if pitch in self.names]
                extra = set(self.names) if track.instrument.recorded else set()
                self.rows = (*rows, *sorted((used | extra) - set(rows)))
            elif not same or not used <= set(self.rows):
                self.rows = self.scale_rows(used)
            with QSignalBlocker(self.length):
                clock = self.view.model.clock
                first = clock.bar(clip.beat)
                count = clock.bar(clip.beat + clip.beats) - first
                size = clock.downbeat(first + count) - clock.downbeat(first)
                self.length.setCurrentIndex(self.length.findData(count) if abs(size - clip.beats) < 1e-6 else -1)
        self.info.setText(clip.name if clip is not None else "")
        self.grid.layout_size()

    def scale_rows(self, used):
        center = round(sum(used) / len(used)) if used else 60
        base = center - center % 12
        rows = {pitch for pitch in range(max(0, base - 5), min(127, base + 17) + 1)
                if pitch % 12 in self.view.model.scale_pitches}
        return tuple(sorted(rows | used, reverse=True))

    def notes(self):
        return self.clip.notes if self.draft is None else self.draft

    def step_of(self, note):
        return floor((self.clip.quantized(note.start) - self.clip.offset) / self.step + 0.5)

    def active_steps(self):
        result = {}
        for note in self.notes():
            key = note.pitch, self.step_of(note)
            result[key] = max(note.velocity, result.get(key, 0))
        return result

    def set_steps(self, changes, draft=False):
        """`changes` maps (pitch, step) to a velocity or None to clear the step."""
        clip, notes = self.clip, []
        pending = dict(changes)
        for note in self.notes():
            key = note.pitch, self.step_of(note)
            if key not in changes:
                notes.append(note)
            elif changes[key] is not None:
                notes.append(note.model_copy(update={"velocity": changes[key]}))
                pending.pop(key, None)
        for (pitch, step), velocity in pending.items():
            if velocity is not None:
                notes.append(MidiNote(pitch=pitch, start=clip.offset + step * self.step, length=self.step,
                                      velocity=velocity))
        self.draft = notes
        self.grid.update()
        if not draft:
            self.commit()

    def commit(self):
        notes, self.draft = self.draft, None
        if notes is not None and notes != self.clip.notes:
            self.view.edit_clip(*self.position, self.clip.model_copy(update={"notes": notes}))

    def set_length(self):
        bars = self.length.currentData()
        if self.clip is not None and bars:
            clock = self.view.model.clock
            first = clock.bar(self.clip.beat)
            beats = clock.downbeat(first + bars) - clock.downbeat(first)
            self.view.edit_clip(*self.position, self.clip.model_copy(update={"beats": beats, "loop_beats": 0}))

    def rotate(self, direction):
        clip = self.clip
        if clip is None:
            return
        notes = [note.model_copy(update={"start": clip.offset + (note.start - clip.offset + direction * self.step)
                                         % clip.beats}) for note in clip.notes]
        self.view.edit_clip(*self.position, clip.model_copy(update={"notes": notes}))

    def clear_steps(self):
        if self.clip is not None:
            self.view.edit_clip(*self.position, self.clip.model_copy(update={"notes": []}))

    def fill_functions(self, menu):
        menu.addAction("Rotate Left", lambda: self.rotate(-1))
        menu.addAction("Rotate Right", lambda: self.rotate(1))
        menu.addSeparator()
        menu.addAction("Clear Pattern", self.clear_steps)

    def show_playhead(self, beat):
        current = None
        if beat is not None and self.clip is not None:
            offset = beat - self.clip.beat
            if 0 <= offset < max(self.clip.beats, self.clip.loop_beats):
                current = floor(offset % self.clip.beats / self.step)
        if current != self.grid.current:
            self.grid.current = current
            self.grid.update()
