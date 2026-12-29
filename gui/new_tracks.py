"""New Tracks dialog."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QSpinBox, QToolButton, QVBoxLayout,
)

from gui.icons import icon
from gui.track_icons import CATEGORY_ICONS
from models.arrangement import MAX_TRACKS, AudioTrack
from services.sound_library import available_patches

KINDS = (("instrument", "keyboard", "Software Instrument"), ("audio", "audio", "Audio"), ("drums", "drums", "Drum Kit"))


class NewTracksDialog(QDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setWindowTitle("New Tracks")
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.kinds = QButtonGroup(self)
        for index, (_, picture, label) in enumerate(KINDS):
            button = QToolButton()
            button.setText(label)
            button.setIcon(icon(picture))
            button.setIconSize(QSize(40, 40))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setCheckable(True)
            button.setFixedSize(150, 92)
            self.kinds.addButton(button, index)
            row.addWidget(button)
        self.kinds.button(0).setChecked(True)
        self.kinds.idClicked.connect(self.refresh)
        layout.addLayout(row)
        form = QFormLayout()
        self.patches = available_patches()
        self.patch = QComboBox()
        self.patch.setMinimumWidth(240)
        form.addRow("Patch", self.patch)
        self.count = QSpinBox()
        self.count.setRange(1, max(1, min(16, MAX_TRACKS - len(view.model.tracks))))
        form.addRow("Number of tracks", self.count)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton("Create", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    @property
    def kind(self):
        return KINDS[self.kinds.checkedId()][0]

    def refresh(self):
        self.patch.clear()
        self.patch.setEnabled(self.kind != "audio")
        for category, patches in self.patches.items():
            picture = icon(CATEGORY_ICONS.get(category, "keyboard"))
            for instrument, effects in patches:
                if (instrument.kind == "drums") == (self.kind == "drums") and self.kind != "audio":
                    self.patch.addItem(picture, f"{category}  ·  {instrument.patch}", (instrument, effects))

    def tracks(self):
        count = self.count.value()
        if self.kind == "audio":
            first = 1 + sum(track.kind == "audio" for track in self.view.model.tracks)
            return [AudioTrack(name=f"Audio {first + index}") for index in range(count)]
        instrument, effects = self.patch.currentData()
        return [AudioTrack(name=instrument.patch, kind="instrument", instrument=instrument.model_copy(deep=True),
                           effects=[effect.model_copy(deep=True) for effect in effects]) for _ in range(count)]
