"""The Loops tab of the browser, and how loops are heard and placed."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget,
)

from audio.engine_session import render_mix
from audio.plugin_patches import library_sound
from gui.icons import icon
from gui.loops import BY_NAME, KINDS, LOOPS, Loop
from gui.own_loops import FILE, MY_LOOPS, OWN, LoopStore, kept
from gui.sound_list import SoundList
from gui.track_icons import CATEGORY_ICONS
from gui.worker import Worker
from models.arrangement import Arrangement
from models.preset import ExportSettings

LOOP = "loop:"  # marks a loop where the browser hands over the id of a sample


class LoopPage(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search loops or styles")
        self.search.setClearButtonEnabled(True)
        self.kind = QComboBox()
        self.kind.addItems(("All", *KINDS, MY_LOOPS))
        row.addWidget(self.search, 1)
        row.addWidget(self.kind)
        layout.addLayout(row)
        self.list = SoundList()
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setToolTip("Click to hear a loop with the project, click again to stop.\n"
                             "Drag it to the tracks or double-click to add it at the playhead.")
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.menu)
        self.store, self.own, self.loading = LoopStore(view.window.workstation.root), None, None
        for loop in LOOPS:
            item = QListWidgetItem(icon(CATEGORY_ICONS.get(loop.patch[0], "notes")), loop.name, self.list)
            item.setData(Qt.ItemDataRole.UserRole, LOOP + loop.name)
            bars = round(loop.beats() / 4)
            item.setToolTip(f"{loop.genre}, {loop.kind}, {bars} {'bar' if bars == 1 else 'bars'}, {loop.patch[1]}")
        layout.addWidget(self.list, 1)
        self.folder = QPushButton("Add Folder…")
        self.folder.setToolTip("Show the audio files of a folder here. They follow the tempo of the project,\n"
                               "and its key when their name holds one, such as Keys_120bpm_F#min.wav.\n"
                               "To keep a region of your own: right-click it, Add to My Loops.")
        self.folder.clicked.connect(self.add_folder)
        layout.addWidget(self.folder, 0, Qt.AlignmentFlag.AlignLeft)
        self.search.textChanged.connect(self.filter)
        self.kind.currentTextChanged.connect(self.filter)
        self.list.itemClicked.connect(lambda item: view.audition_loop(self.key(item)))
        self.list.itemDoubleClicked.connect(lambda item: view.insert_loop(self.key(item), view.selection[0], view.timeline.cursor))

    @staticmethod
    def key(item):
        return item.data(Qt.ItemDataRole.UserRole).removeprefix(LOOP)

    def find(self, key):
        return BY_NAME.get(key) or (self.own or {}).get(key)

    def showEvent(self, event):
        super().showEvent(event)
        if self.own is None and self.loading is None:
            self.reload()

    def reload(self):
        """Read the loops of the user in the background, folders may be large."""
        worker = self.loading = Worker(self.store.load)

        def show(found):
            if self.loading is worker:
                self.loading = None
                self.fill_own(found)

        worker.signals.result.connect(show, Qt.ConnectionType.QueuedConnection)
        worker.signals.error.connect(self.view.window.fail, Qt.ConnectionType.QueuedConnection)
        self.view.window.pool.start(worker)

    def fill_own(self, found):
        self.own = found
        while self.list.count() > len(LOOPS):
            self.list.takeItem(self.list.count() - 1)
        for key, loop in found.items():
            sound = "audio" if key.startswith(FILE) or loop.content.kind == "audio" else "drums" if loop.drums else "notes"
            item = QListWidgetItem(icon(sound), loop.name, self.list)
            item.setData(Qt.ItemDataRole.UserRole, LOOP + key)
            item.setToolTip(key.removeprefix(FILE) if key.startswith(FILE) else f"{MY_LOOPS}, {loop.beats():g} beats")
        self.filter()

    def add_folder(self):
        if folder := QFileDialog.getExistingDirectory(self, "Add Loop Folder"):
            folders = self.store.folders()
            if folder not in folders:
                self.change_store(lambda: self.store.set_folders([*folders, folder]))
            self.kind.setCurrentText(MY_LOOPS)

    def change_store(self, change):
        try:
            change()
        except OSError as exc:
            self.view.window.fail(str(exc))
        self.reload()

    def menu(self, position):
        menu, item = QMenu(self), self.list.itemAt(position)
        if item is not None and self.key(item).startswith(OWN):
            menu.addAction("Remove from My Loops", lambda: self.change_store(lambda: self.store.remove(self.key(item))))
        folders = self.store.folders()
        for folder in folders:
            menu.addAction(f"Remove Folder {folder}", lambda folder=folder: self.change_store(
                lambda: self.store.set_folders([other for other in folders if other != folder])))
        menu.addAction("Read Folders Again", self.reload)
        menu.exec(self.list.viewport().mapToGlobal(position))

    def filter(self):
        words, kind = self.search.text().casefold().split(), self.kind.currentText()
        for index in range(self.list.count()):
            item = self.list.item(index)
            key = self.key(item)
            if key in BY_NAME:
                loop = BY_NAME[key]
                group, text = loop.kind, f"{loop.name} {loop.genre} {loop.kind} {loop.patch[1]}".casefold()
            else:
                group, text = MY_LOOPS, f"{self.own[key].name} {self.own[key].genre}".casefold()
            item.setHidden(kind not in ("All", group) or not all(word in text for word in words))


class LoopController:
    """Controller for ArrangementView loop auditioning and insertion."""

    def __init__(self, view):
        self.view = view
        self.auditioned = None  # name of the loop that is heard
        self.audition_track = None  # while it plays inside the running project
        self.audition_worker = None

    def audition_loop(self, name):
        """Play a loop in time with the running project, or on its own while the project stands still."""
        view = self.view
        if view.recording:
            return
        if name == self.auditioned:
            self.end_audition()
            return
        loop, model = view.browser.loops.find(name), view.model
        if loop is None:
            return
        if view.playback is not None:
            def join(result):
                if view.playback is None or self.auditioned != name:
                    return
                track, _ = result
                clip, end = track.clips[0], view.model.clock.beat(view.model.duration)
                track.clips = [clip.model_copy(update={"loop_beats": max(loop.beats(), end)})]
                track.solo = any(other.solo for other in view.model.tracks)
                self.audition_track = track
                view.update_playing_effects()

            self.end_audition()
            self.auditioned = name
            self.prepare_loop(loop, join)
            return
        self.end_audition()
        alone = Arrangement(bpm=model.bpm, key=model.key)
        window, samples = view.window, view.window.workstation.samples

        def render():
            alone.tracks = [self.loop_track(loop, alone)[0]]
            settings = ExportSettings(sample_rate=window.preview.arrangement_settings(ExportSettings()).sample_rate)
            frames = round(alone.clock.seconds(loop.beats()) * settings.sample_rate)
            data = render_mix(alone, samples, settings.model_copy(update={"tail_seconds": 1.0}))
            tail = data[frames:2 * frames]
            data = data[:frames].copy()
            data[:len(tail)] += tail  # what rings on is heard at the next start
            return data, settings.sample_rate

        def ready(result):
            if self.auditioned == name and view.playback is None:  # nothing else was chosen in the meantime
                window.play_audio(*result, loop=True)

        self.auditioned = name
        worker = self.audition_worker = Worker(render)
        worker.signals.result.connect(ready, Qt.ConnectionType.QueuedConnection)
        worker.signals.error.connect(window.fail, Qt.ConnectionType.QueuedConnection)
        window.pool.start(worker)

    def loop_track(self, loop, model, beat=0):
        """The track of a loop and the overview of its audio."""
        if isinstance(loop, Loop):
            return loop.track(model, beat), None
        return loop.track(model, self.view.window.workstation.samples, beat)

    def prepare_loop(self, loop, use, beat=0):
        """Call `use` with the track: at once for notes, after work in the background for audio."""
        view = self.view
        if isinstance(loop, Loop):
            use(self.loop_track(loop, view.model, beat))
            return
        model = view.model.model_copy(update={"tracks": []})
        worker = self.audition_worker = Worker(lambda: self.loop_track(loop, model, beat))
        worker.signals.result.connect(use, Qt.ConnectionType.QueuedConnection)
        worker.signals.error.connect(view.window.fail, Qt.ConnectionType.QueuedConnection)
        view.window.pool.start(worker)

    def end_audition(self):
        """Silence the loop. The project plays on."""
        if self.auditioned is None:
            return
        within, self.audition_track, self.auditioned = self.audition_track is not None, None, None
        if within:
            self.view.update_playing_effects()
        else:
            self.view.window.preview.stop()

    def insert_loop(self, name, row, beat):
        """Add a loop to an instrument track, or to a new track with its own sound."""
        view = self.view
        self.end_audition()
        loop, model = view.browser.loops.find(name), view.model
        if loop is None:
            return
        beat = model.clock.downbeat(model.clock.bar(beat))

        def place(result):
            new, peaks = result
            clip, model = new.clips[0], view.model
            if peaks is not None:
                view.timeline.peaks[clip.source_key] = peaks
            track = model.tracks[row] if 0 <= row < len(model.tracks) else None
            if track is None or track.kind != new.kind:
                fits = False
            elif track.kind == "instrument":
                fits = library_sound(track) and library_sound(new) and track.is_drums == loop.drums
            else:
                fits = not new.effects
            if fits and not any(other.beat < beat + loop.beats() and beat < other.beat + model.region_beats(other)
                                for other in track.clips):
                view.insert_regions([(row, clip)])
            else:
                view.insert_tracks([new])

        if name in BY_NAME:
            self.prepare_loop(loop, place, beat)
        else:
            alone = model.model_copy(update={"tracks": []})
            view.window.start("Fitting loop to the project…", lambda: self.loop_track(loop, alone, beat), place)

    def keep_loop(self):
        """Keep the selected region with the sound of its track for all projects."""
        view = self.view
        clip, (row, _) = view.clip(), view.selection
        if clip is None:
            view.window.fail("Select a region first.")
            return
        view.collect_plugins(("track", row))
        page, model, track = view.browser.loops, view.model.model_copy(update={"tracks": []}), view.model.tracks[row].model_copy(deep=True)
        samples = view.window.workstation.samples

        def show(name):
            page.reload()
            view.window.statusBar().showMessage(f"{name} is now in the Loop Browser under {MY_LOOPS}.")

        view.window.start("Keeping the region as a loop…",
                          lambda: page.store.save(clip.name, kept(model, track, clip, samples)), show)

    def browse_loops(self):
        """Show the Loops tab, or close the browser when it is already there."""
        view = self.view
        browser = view.browser
        shown = not browser.isHidden() and browser.tabs.currentWidget() is browser.loops
        if shown or browser.isHidden():
            view.browser_toggle.click()
        if not shown:
            browser.tabs.setCurrentWidget(browser.loops)
            browser.loops.search.setFocus()


LoopEditing = LoopController
