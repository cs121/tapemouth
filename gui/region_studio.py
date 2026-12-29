"""Pitch and notation editors for the selected region."""

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import QFileDialog, QScrollArea, QTableWidgetItem, QVBoxLayout, QWidget

from audio.flex_time import source_audio
from audio.pitch import correct_pitch, detect_pitch
from audio.score import engrave, music_xml
from gui.inspector import number
from gui.studio_dialogs import StudioDialog, row, table
from models.instrument import note_name
from services.storage import atomic_write


def analyse(view, clip):
    data, rate = source_audio(view.window.workstation.samples, clip)
    first, last = round(rate * clip.source_start), round(rate * clip.end)
    audio = data[first:last]
    return audio, rate, first, clip.flex_pitch or detect_pitch(audio, rate, clip.source_start)


class PitchDialog(StudioDialog):
    def __init__(self, view, result):
        super().__init__(view, "Flex Pitch",
                         "Monophonic audio only. Adjust each detected note in semitones. "
                         "Audition plays the selected note before region effects and transpose.", 760)
        self.audio, self.rate, self.first, segments = result
        self.clip = view.clip()
        self.segments = [s.model_copy() for s in segments]
        self.grid = table(["Start (s)", "Length (s)", "Detected", "Shift (st)", "Result"])
        self.body.addWidget(self.grid)
        self.body.addLayout(row(("Nearest note", self.snap), ("Project key", lambda: self.snap(True)),
                                ("Reset all", self.reset), None, ("Audition", self.listen), ("Stop", self.stop)))
        self.footer()
        self.boxes = []
        for segment in self.segments:
            if segment.end <= self.clip.source_start or segment.start >= self.clip.end:
                continue
            index = self.grid.rowCount()
            self.grid.insertRow(index)
            for column, value in enumerate((f"{segment.start - self.clip.source_start:.3f}",
                                             f"{segment.end - segment.start:.3f}", self.label(segment.pitch))):
                self.grid.setItem(index, column, QTableWidgetItem(value))
            box = number(-12, 12, 3, 0.1)
            box.setValue(segment.shift)
            self.grid.setCellWidget(index, 3, box)
            self.boxes.append((segment, box))
            box.valueChanged.connect(lambda value, i=index: self.update_note(i, value))
            self.update_note(index, segment.shift)
        if self.boxes:
            self.grid.selectRow(0)
        else:
            self.hint.setText("No stable notes detected. Choose a dry vocal or a single melodic instrument.")

    @staticmethod
    def label(pitch):
        return f"{note_name(round(pitch))}   {round((pitch - round(pitch)) * 100):+d} ct"

    def update_note(self, index, shift):
        segment = self.boxes[index][0]
        segment.shift = shift
        self.grid.setItem(index, 4, QTableWidgetItem(self.label(segment.pitch + shift)))

    def snap(self, scale=False):
        pitches = [i for i in range(128) if not scale or i % 12 in self.view.model.scale_pitches]
        for segment, box in self.boxes:
            target = min(pitches, key=lambda p: abs(p - segment.pitch))
            box.setValue(target - segment.pitch)

    def reset(self):
        for _, box in self.boxes:
            box.setValue(0)

    def listen(self):
        index = self.grid.currentRow()
        if index < 0:
            return
        segment = self.boxes[index][0]
        left, right = max(0, round(segment.start * self.rate) - self.first), round(segment.end * self.rate) - self.first
        data = correct_pitch(self.audio[left:right], [segment], self.first + left, self.rate)
        try:
            self.stop()
            self.view.window.preview.play(data, self.rate)
        except ValueError as exc:
            self.warn(exc)

    def stop(self):
        self.view.window.preview.stop()

    def done(self, result):
        self.stop()
        super().done(result)

    def accept(self):
        segments = self.segments if any(item.shift for item in self.segments) else []
        self.view.edit_clip(*self.view.selection, self.clip.model_copy(update={"flex_pitch": segments}), rerender=True)
        super().accept()


class ScoreDialog(StudioDialog):
    def __init__(self, view, result):
        super().__init__(view, "Score",
                         "One pass of the selected region, rounded to 32nd notes for printing. "
                         "Edit notes in Piano Roll and reopen the score.", 960)
        self.xml, self.pages = result
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        sheet = QWidget()
        layout = QVBoxLayout(sheet)
        for data in self.pages:
            page = QSvgWidget()
            page.load(QByteArray(data))
            page.setStyleSheet("background: white")
            size = page.renderer().defaultSize()
            page.setFixedSize(size)
            layout.addWidget(page, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        scroll.setWidget(sheet)
        self.body.addWidget(scroll)
        self.body.addLayout(row(("Save MusicXML…", self.save_xml), ("Save PDF…", self.save_pdf), None,
                                ("Piano Roll", self.piano), ("Close", self.accept)))
        self.resize(1020, 670)

    def piano(self):
        self.accept()
        self.view.open_editor("piano")

    def save_xml(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Score", "Score.musicxml", "MusicXML (*.musicxml)")
        if path:
            try:
                atomic_write(Path(path), self.xml)
            except OSError as exc:
                self.warn(exc)

    def save_pdf(self):
        from PySide6.QtCore import QBuffer, QIODevice, QRectF
        from PySide6.QtGui import QPainter, QPdfWriter
        from PySide6.QtSvg import QSvgRenderer

        path, _ = QFileDialog.getSaveFileName(self, "Print Score", "Score.pdf", "PDF (*.pdf)")
        if not path:
            return
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        writer = QPdfWriter(buffer)
        painter = QPainter(writer)
        for index, data in enumerate(self.pages):
            if index:
                writer.newPage()
            renderer = QSvgRenderer(data)
            size = renderer.defaultSize()
            scale = min(writer.width() / size.width(), writer.height() / size.height())
            renderer.render(painter, QRectF(0, 0, size.width() * scale, size.height() * scale))
        painter.end()
        buffer.close()
        try:
            atomic_write(Path(path), bytes(buffer.data()))
        except OSError as exc:
            self.warn(exc)


def prepare_score(model, clip):
    xml = music_xml(model, clip)
    return xml, engrave(xml)
