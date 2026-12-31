"""A list whose entries can be dragged to the tracks."""

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QListWidget

SAMPLE_MIME = "application/x-aetherforge-sample"


class SoundList(QListWidget):
    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)

    def startDrag(self, actions):
        item = self.currentItem()
        if item is not None:
            data = QMimeData()
            data.setData(SAMPLE_MIME, f"{item.data(Qt.ItemDataRole.UserRole)}\n{item.text()}".encode())
            drag = QDrag(self)
            drag.setMimeData(data)
            drag.exec(Qt.DropAction.CopyAction)
