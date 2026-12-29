"""Right-hand panels: Browser (sounds and files), Lists (markers and events) and Project Notes."""

from pathlib import Path

from PySide6.QtCore import QDir, QMimeData, QSize, Qt
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QFileSystemModel, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QTabWidget, QTreeView, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from audio.samples.sample_loader import AUDIO_SUFFIXES
from gui.arrangement_timeline import SAMPLE_MIME
from models.instrument import note_name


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


class BrowserPanel(QFrame):
    def __init__(self, view):
        super().__init__()
        self.setObjectName("SidePanel")
        self.view = view
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 6)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("BrowserTabs")
        self.tabs.setUsesScrollButtons(False)
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs)
        self.tabs.addTab(self.build_sounds(), "Sounds")
        self.tabs.addTab(self.build_files(), "Files")
        self.tabs.addTab(self.build_lists(), "Lists")
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText("Project notes")
        self.notes.textChanged.connect(self.store_notes)
        self.tabs.addTab(self.notes, "Notes")
        self.tabs.currentChanged.connect(lambda _: self.refresh())

    # ---------------------------------------------------------------- sounds
    def build_sounds(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search project sounds")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_sounds)
        layout.addWidget(self.search)
        self.sounds = SoundList()
        self.sounds.setToolTip("Drag a sound to the tracks. Double-click adds it at the playhead.")
        self.sounds.itemDoubleClicked.connect(lambda item: self.view.insert_sample(
            item.data(Qt.ItemDataRole.UserRole), item.text(), self.view.selection[0], self.view.timeline.cursor))
        layout.addWidget(self.sounds, 1)
        row = QHBoxLayout()
        for text, callback, tip in (("Play", self.preview, "Preview the selected sound"),
                                    ("To Sampler", self.to_sampler, "Create a sampler instrument track from the sound"),
                                    ("Refresh", self.load_sounds, "Read the sample library again")):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        return page

    def load_sounds(self):
        samples = self.view.window.workstation.samples
        entries = sorted(((samples.label(key).split("  ·  ")[0], key) for key in samples.list_ids(arrangement=True)),
                         key=lambda entry: entry[0].casefold())
        self.sounds.clear()
        for name, key in entries:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.sounds.addItem(item)
        self.filter_sounds()

    def filter_sounds(self):
        needle = self.search.text().strip().casefold()
        for index in range(self.sounds.count()):
            item = self.sounds.item(index)
            item.setHidden(needle not in item.text().casefold())

    def preview(self):
        if (item := self.sounds.currentItem()) is not None:
            self.view.preview_sample(item.data(Qt.ItemDataRole.UserRole))

    def to_sampler(self):
        if (item := self.sounds.currentItem()) is not None:
            self.view.sampler_track(item.data(Qt.ItemDataRole.UserRole), item.text())

    # ----------------------------------------------------------------- files
    def build_files(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        self.file_model = None
        self.files = QTreeView()
        self.files.setHeaderHidden(True)
        self.files.setDragEnabled(True)
        self.files.setToolTip("Audio and MIDI files. Drag them to the tracks or double-click to import.")
        self.files.doubleClicked.connect(self.open_file)
        layout.addWidget(self.files)
        return page

    def load_files(self):
        # The file model starts a watcher thread, so it is created when the tab is first shown.
        self.file_model = QFileSystemModel(self)
        self.file_model.setNameFilters([f"*{suffix}" for suffix in (*AUDIO_SUFFIXES, ".mid", ".midi")])
        self.file_model.setNameFilterDisables(False)
        self.file_model.setRootPath(QDir.homePath())
        self.files.setModel(self.file_model)
        for column in (1, 2, 3):
            self.files.hideColumn(column)
        home = self.file_model.index(QDir.homePath())
        self.files.expand(home)
        self.files.scrollTo(home)

    def open_file(self, index):
        path = Path(self.file_model.filePath(index))
        if path.is_file():
            self.view.import_files([str(path)], self.view.selection[0], self.view.timeline.cursor)

    # ----------------------------------------------------------------- lists
    def build_lists(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.addWidget(QLabel("Markers"))
        self.markers = QTreeWidget()
        self.markers.setHeaderLabels(("Position", "Name"))
        self.markers.setRootIsDecorated(False)
        self.markers.setMaximumHeight(170)
        self.markers.itemClicked.connect(lambda item: self.view.seek(item.data(0, Qt.ItemDataRole.UserRole)))
        layout.addWidget(self.markers)
        layout.addWidget(QLabel("Events"))
        self.events = QTreeWidget()
        self.events.setRootIsDecorated(False)
        self.events.setUniformRowHeights(True)
        self.events.itemDoubleClicked.connect(self.open_event)
        layout.addWidget(self.events, 1)
        return page

    def fill_lists(self):
        view, model = self.view, self.view.model
        self.markers.clear()
        for marker in sorted(model.markers, key=lambda marker: marker.beat):
            item = QTreeWidgetItem((view.beat_text(marker.beat), marker.name))
            item.setData(0, Qt.ItemDataRole.UserRole, marker.beat)
            self.markers.addTopLevelItem(item)
        self.events.clear()
        clip, rows = view.clip(), []
        if clip is not None and clip.is_midi:
            self.events.setHeaderLabels(("Position", "Note", "Velocity", "Length"))
            for start, length, pitch, velocity in sorted(clip.played_notes()):
                rows.append(QTreeWidgetItem((view.beat_text(clip.beat + start), note_name(pitch), str(velocity),
                                             f"{length:.2f}")))
        else:
            self.events.setHeaderLabels(("Position", "Region", "Track", "Length"))
            regions = sorted((region.beat, row, index) for row, track in enumerate(model.tracks)
                             for index, region in enumerate(track.clips))
            for beat, row, index in regions:
                region = model.tracks[row].clips[index]
                item = QTreeWidgetItem((view.beat_text(beat), region.name, str(row + 1),
                                        f"{model.region_beats(region):.2f}"))
                item.setData(0, Qt.ItemDataRole.UserRole, (row, index))
                rows.append(item)
        self.events.addTopLevelItems(rows)
        for column in range(4):
            self.events.resizeColumnToContents(column)

    def open_event(self, item):
        if position := item.data(0, Qt.ItemDataRole.UserRole):
            self.view.select(*position)

    # ----------------------------------------------------------------- notes
    def store_notes(self):
        if self.notes.toPlainText() != self.view.model.notes:
            self.view.model.notes = self.notes.toPlainText()[:20000]

    def refresh(self):
        if self.isHidden():
            return
        page = self.tabs.currentIndex()
        if page == 0 and not self.sounds.count():
            self.load_sounds()
        elif page == 1 and self.file_model is None:
            self.load_files()
        elif page == 2:
            self.fill_lists()
        if self.notes.toPlainText() != self.view.model.notes:
            self.notes.setPlainText(self.view.model.notes)

    def sizeHint(self):
        return QSize(270, 400)
