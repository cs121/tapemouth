"""The Loops tab of the browser, and how loops are heard and placed."""


from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from audio.engine_session import render_mix
from gui.icons import icon
from gui.loops import BY_NAME, KINDS, LOOPS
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
        self.kind.addItems(("All", *KINDS))
        row.addWidget(self.search, 1)
        row.addWidget(self.kind)
        layout.addLayout(row)
        self.list = SoundList()
        self.list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.list.setToolTip("Click to hear a loop with the project, click again to stop.\n"
                             "Drag it to the tracks or double-click to add it at the playhead.")
        for loop in LOOPS:
            item = QListWidgetItem(icon(CATEGORY_ICONS.get(loop.patch[0], "notes")), loop.name, self.list)
            item.setData(Qt.ItemDataRole.UserRole, LOOP + loop.name)
            bars = round(loop.beats() / 4)
            item.setToolTip(f"{loop.genre}, {loop.kind}, {bars} {'bar' if bars == 1 else 'bars'}, {loop.patch[1]}")
        layout.addWidget(self.list, 1)
        self.search.textChanged.connect(self.filter)
        self.kind.currentTextChanged.connect(self.filter)
        self.list.itemClicked.connect(lambda item: view.audition_loop(item.text()))
        self.list.itemDoubleClicked.connect(lambda item: view.insert_loop(item.text(), view.selection[0], view.timeline.cursor))

    def filter(self):
        words, kind = self.search.text().casefold().split(), self.kind.currentText()
        for index in range(self.list.count()):
            item = self.list.item(index)
            loop = BY_NAME[item.text()]
            text = f"{loop.name} {loop.genre} {loop.kind} {loop.patch[1]}".casefold()
            item.setHidden(kind not in ("All", loop.kind) or not all(word in text for word in words))


class LoopEditing:
    """Mixin of the arrangement view."""

    auditioned = None  # name of the loop that is heard
    audition_track = None  # while it plays inside the running project

    def sounding_model(self):
        model = super().sounding_model()
        if self.audition_track is None:
            return model
        return model.model_copy(update={"tracks": [*model.tracks, self.audition_track]})

    def audition_loop(self, name):
        """Play a loop in time with the running project, or on its own while the project stands still."""
        if self.recording:
            return
        if name == self.auditioned:
            self.end_audition()
            return
        loop, model = BY_NAME[name], self.model
        if self.playback is not None:
            track = loop.track(model)
            clip, end = track.clips[0], model.clock.beat(model.duration)
            track.clips = [clip.model_copy(update={"loop_beats": max(clip.beats, end)})]
            track.solo = any(other.solo for other in model.tracks)
            self.audition_track, self.auditioned = track, name
            self.update_playing_effects()
            return
        self.end_audition()
        alone = Arrangement(bpm=model.bpm, key=model.key)
        alone.tracks = [loop.track(alone)]
        window, samples = self.window, self.window.workstation.samples

        def render():
            settings = ExportSettings(sample_rate=window.preview.arrangement_settings(ExportSettings()).sample_rate)
            frames = round(alone.clock.seconds(loop.beats()) * settings.sample_rate)
            data = render_mix(alone, samples, settings.model_copy(update={"tail_seconds": 1.0}))
            tail = data[frames:2 * frames]
            data = data[:frames].copy()
            data[:len(tail)] += tail  # what rings on is heard at the next start
            return data, settings.sample_rate

        def ready(result):
            if self.auditioned == name and self.playback is None:  # nothing else was chosen in the meantime
                window.play_audio(*result, loop=True)

        self.auditioned = name
        worker = self.audition_worker = Worker(render)
        worker.signals.result.connect(ready, Qt.ConnectionType.QueuedConnection)
        worker.signals.error.connect(window.fail, Qt.ConnectionType.QueuedConnection)
        window.pool.start(worker)

    def end_audition(self):
        """Silence the loop. The project plays on."""
        if self.auditioned is None:
            return
        within, self.audition_track, self.auditioned = self.audition_track is not None, None, None
        if within:
            self.update_playing_effects()
        else:
            self.window.preview.stop()

    def insert_loop(self, name, row, beat):
        """Add a loop to an instrument track, or to a new track with its own sound."""
        self.end_audition()
        loop, model = BY_NAME[name], self.model
        beat = model.clock.downbeat(model.clock.bar(beat))
        track = model.tracks[row] if 0 <= row < len(model.tracks) else None
        fits = track is not None and track.kind == "instrument" and not track.plugin_instrument and (
            (track.instrument.kind == "drums") == loop.drums) and not any(
            clip.beat < beat + loop.beats() and beat < clip.beat + max(clip.beats, clip.loop_beats) for clip in track.clips)
        if fits:
            self.insert_regions([(row, loop.clip(model, beat))])
        else:
            self.insert_tracks([loop.track(model, beat)])

    def browse_loops(self):
        """Show the Loops tab, or close the browser when it is already there."""
        browser = self.browser
        shown = not browser.isHidden() and browser.tabs.currentWidget() is browser.loops
        if shown or browser.isHidden():
            self.browser_toggle.click()
        if not shown:
            browser.tabs.setCurrentWidget(browser.loops)
            browser.loops.search.setFocus()
