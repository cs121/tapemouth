"""The page an empty project shows in place of its tracks: templates, demo songs and recent projects."""

from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget

from gui.icons import icon
from gui.starters import DEMOS, TEMPLATES

SHOWN_RECENT = 4


class StartPage(QWidget):
    """Lies over the timeline. Files can still be dropped anywhere on it."""

    def __init__(self, timeline, window):
        super().__init__(timeline.viewport())
        self.timeline, self.window = timeline, window
        self.setObjectName("StartPage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.sheet = QWidget()
        self.sheet.setMaximumWidth(760)
        column = QVBoxLayout(self.sheet)
        column.setContentsMargins(24, 16, 24, 16)
        column.setSpacing(8)
        outer.addStretch(1)
        outer.addWidget(self.sheet, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(1)

        column.addWidget(self.heading("New Project"))
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        tiles.addWidget(self.tile("new_track", "Empty", "Choose the tracks yourself (Ctrl+Alt+N)", window.arrangement_tracks))
        for name, (picture, tip, make) in TEMPLATES.items():
            tiles.addWidget(self.tile(picture, name, tip, partial(window.open_starter, name, make)))
        column.addLayout(tiles)

        columns = QGridLayout()
        columns.setHorizontalSpacing(24)
        columns.setVerticalSpacing(2)
        columns.setContentsMargins(0, 14, 0, 0)
        columns.setColumnStretch(0, 1)
        columns.setColumnStretch(1, 1)
        columns.addWidget(self.heading("Demo Songs"), 0, 0)
        columns.addWidget(self.heading("Recent Projects"), 0, 1)
        for row, (name, (about, make)) in enumerate(DEMOS.items(), 1):
            columns.addWidget(self.link(name, about, partial(window.open_starter, name, make)), row, 0)
        self.recent = [self.link("", "", partial(self.open_recent, index)) for index in range(SHOWN_RECENT)]
        self.none = QLabel("Saved projects appear here.")
        self.none.setProperty("hint", True)
        self.none.setContentsMargins(8, 4, 0, 0)
        columns.addWidget(self.none, 1, 1)
        for row, button in enumerate(self.recent, 1):
            columns.addWidget(button, row, 1)
        column.addLayout(columns)

        foot = QHBoxLayout()
        foot.setContentsMargins(0, 14, 0, 0)
        hint = QLabel("Or drop audio and MIDI files here.")
        hint.setProperty("hint", True)
        foot.addWidget(hint)
        foot.addStretch(1)
        for label, callback in (("Take the Tour", window.start_tour), ("Lessons", None), ("Manual", window.open_manual), ("Open…", window.open_project)):
            button = QPushButton(label)
            if callback is None:
                lessons = QMenu(button)
                window.fill_lessons(lessons)
                button.setMenu(lessons)
            else:
                button.clicked.connect(lambda _=False, callback=callback: callback())
            foot.addWidget(button)
        column.addLayout(foot)
        self.paths = []
        timeline.viewport().installEventFilter(self)
        self.hide()

    @staticmethod
    def heading(text):
        label = QLabel(text)
        label.setObjectName("StartHeading")
        return label

    @staticmethod
    def tile(picture, name, tip, callback):
        button = QToolButton()
        button.setObjectName("StartTile")
        button.setText(name)
        button.setToolTip(tip)
        button.setIcon(icon(picture))
        button.setIconSize(QSize(32, 32))
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setFixedSize(112, 82)
        button.clicked.connect(lambda *_: callback())
        return button

    @staticmethod
    def link(name, about, callback):
        button = QPushButton(f"{name}   ·   {about}" if about else name)
        button.setObjectName("StartLink")
        button.clicked.connect(lambda *_: callback())
        return button

    def open_recent(self, index):
        self.window.open_path(self.paths[index])

    def update_page(self):
        """Show the page while there are no tracks and enough room."""
        view = self.timeline.viewport()
        left, top = self.timeline.header, self.timeline.ruler
        width, height = view.width() - left, view.height() - top
        needed = self.sheet.sizeHint()
        model = self.timeline.arrangement
        show = model is not None and not model.tracks and width >= needed.width() and height >= needed.height()
        if show:
            self.setGeometry(left, top, width, height)
            if self.isHidden():
                self.show_recent()
        self.setVisible(show)

    def show_recent(self):
        self.paths = [path for path in map(Path, self.window.recent()) if path.is_file()][:SHOWN_RECENT]
        for index, button in enumerate(self.recent):
            button.setVisible(index < len(self.paths))
            if index < len(self.paths):
                button.setText(self.paths[index].stem)
                button.setToolTip(str(self.paths[index]))
        self.none.setVisible(not self.paths)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.update_page()
        return False
