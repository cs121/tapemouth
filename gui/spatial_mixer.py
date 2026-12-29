"""Spatial routing on a copy of the project, including a top-down object panner."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFileDialog, QTableWidgetItem, QWidget

from audio.spatial import BED, write_spatial
from gui.inspector import number
from gui.studio_dialogs import StudioDialog, choice, row, table
from models.arrangement import SpatialPosition


class Room(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setFixedSize(236, 236)
        self.setToolTip("Click or drag to position the selected object. Front is at the top.")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor("#16222f"))
        painter.setPen(QPen(QColor("#6284a2"), 1))
        painter.drawRoundedRect(QRectF(18, 18, 200, 200), 7, 7)
        painter.drawLine(18, 118, 218, 118)
        painter.drawLine(118, 18, 118, 218)
        painter.drawText(QRectF(0, 0, 236, 18), Qt.AlignmentFlag.AlignCenter, "FRONT")
        painter.drawText(QRectF(0, 218, 236, 18), Qt.AlignmentFlag.AlignCenter, "REAR")
        for i, (mode, x, y, z) in enumerate(self.editor.routes):
            if mode.currentIndex() != 1:
                continue
            center = QPointF(118 + 100 * x.value(), 118 - 100 * y.value())
            color = "#efb74c" if i == self.editor.grid.currentRow() else "#7dbce7"
            painter.setBrush(QColor(color))
            radius = 9 + z.value() * 5
            painter.drawEllipse(center, radius, radius)
            painter.setPen(QColor("#0c1421"))
            painter.drawText(QRectF(center.x() - 11, center.y() - 10, 22, 20), Qt.AlignmentFlag.AlignCenter, str(i + 1))

    def mousePressEvent(self, event):
        index = self.editor.grid.currentRow()
        if index >= 0:
            mode, x, y, _ = self.editor.routes[index]
            mode.setCurrentIndex(1)
            x.setValue((event.position().x() - 118) / 100)
            y.setValue((118 - event.position().y()) / 100)

    mouseMoveEvent = mousePressEvent


class SpatialDialog(StudioDialog):
    def __init__(self, view):
        super().__init__(view, "Spatial Audio   ·   Atmos / ADM",
                         "Click the room to place the selected track. Objects and individual bed channels use a mono "
                         "sum after the track fader. Stereo tracks, buses and sends pass through Stereo Out to L/R. "
                         "Use direct outputs for objects.", 1010)
        self.grid = table(["Track", "Route", "Left / Right", "Rear / Front", "Height"])
        self.grid.setRowCount(len(view.model.tracks))
        self.routes = []
        self.room = Room(self)
        for i, track in enumerate(view.model.tracks):
            self.grid.setItem(i, 0, QTableWidgetItem(f"{i + 1}   {track.name}"))
            mode = choice(["Stereo", "Object", *BED])
            mode.setCurrentText("Object" if track.spatial else track.bed_channel or "Stereo")
            self.grid.setCellWidget(i, 1, mode)
            coords = []
            position = track.spatial or SpatialPosition()
            for col, value in enumerate((position.x, position.y, position.z), 2):
                box = number(0 if col == 4 else -1, 1, 2, 0.05)
                box.setValue(value)
                box.valueChanged.connect(self.room.update)
                self.grid.setCellWidget(i, col, box)
                coords.append(box)
            self.routes.append((mode, *coords))
            mode.currentIndexChanged.connect(self.refresh)
        self.grid.currentCellChanged.connect(self.room.update)
        self.grid.selectRow(max(0, view.selection[0]))
        self.body.addLayout(row(self.grid, self.room), 1)
        self.body.addLayout(row("48 kHz   ·   24-bit PCM   ·   No normalization", None,
                                ("Export 7.1.4…", lambda: self.export(False)),
                                ("Export ADM BWF…", lambda: self.export(True))))
        self.footer("Save Routing")
        self.refresh()

    def refresh(self):
        for mode, *coords in self.routes:
            for box in coords:
                box.setEnabled(mode.currentIndex() == 1)
        self.room.update()

    def apply(self, model):
        for track, (mode, x, y, z) in zip(model.tracks, self.routes):
            track.spatial = SpatialPosition(x=x.value(), y=y.value(), z=z.value()) if mode.currentIndex() == 1 else None
            track.bed_channel = mode.currentText() if mode.currentIndex() >= 2 else None

    def accept(self):
        self.view.change(lambda: self.apply(self.view.model), live=True)
        super().accept()

    def export(self, adm):
        path, _ = QFileDialog.getSaveFileName(self, "Spatial Export", "Mix_ADM.wav" if adm else "Mix_714.wav",
                                              "WAV (*.wav)")
        if not path:
            return
        self.accept()
        window = self.view.window
        self.view.run_render("Rendering spatial mix…",
                             lambda model, settings: write_spatial(path, model, window.workstation.samples, settings, adm),
                             lambda saved: window.statusBar().showMessage(f"Saved {saved}"))
