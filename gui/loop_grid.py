"""Live Loops launcher. Cells are snapshots independent of timeline edits."""

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QLabel, QTableWidgetItem

from audio.live_loops import SceneStream, render_scene, scene_regions
from gui.live_render import LiveRender
from gui.studio_dialogs import StudioDialog, row, spin, table
from models.arrangement import SCENES


class LoopGrid(StudioDialog):
    def __init__(self, view):
        super().__init__(view, "Live Loops",
                         "Select a scene column, then copy selected regions from Tracks. Double-click cells to "
                         "combine them or click a scene header to launch a whole column. Changes wait for the next cycle.",
                         970)
        self.resize(970, 500)
        self.bar = view.model.clock.bar(view.playhead_beat())
        self.length = spin(1, 16, 1)
        self.status = QLabel("Stopped")
        self.grid = table([f"▶  {i + 1}" for i in range(SCENES)])
        self.grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.grid.verticalHeader().show()
        self.grid.setRowCount(len(view.model.tracks))
        self.grid.setVerticalHeaderLabels([f"  {t.name[:22]}  " for t in view.model.tracks])
        self.grid.verticalHeader().setDefaultSectionSize(40)
        self.grid.setCurrentCell(max(0, view.selection[0]), 0)
        self.grid.horizontalHeader().setSectionsClickable(True)
        self.grid.horizontalHeader().sectionClicked.connect(self.launch_scene)
        self.grid.cellDoubleClicked.connect(self.toggle)
        self.body.addLayout(row(("Copy Selection to Column", self.capture), ("Clear Cell", self.clear_cell),
                                None, f"Start at bar {self.bar + 1}", "Cycle bars", self.length))
        self.body.addWidget(self.grid)
        self.body.addLayout(row(("Launch Scene", self.launch_current), ("Toggle Cell", self.toggle_current),
                                ("Stop", self.stop), self.status, None, ("Insert into Tracks", self.commit),
                                ("Close", self.accept)))
        self.active = {}
        self.stream = None
        self.render = LiveRender(self, view.window.pool, self.failed)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(150)
        self.last = None
        self.refresh()

    def refresh(self):
        playing = self.stream.cells if self.stream else {}
        state = (dict(self.active), dict(playing))
        if self.last == state:
            return
        self.last = state
        if self.stream and self.active == playing:
            self.status.setText("Playing")
        for i, track in enumerate(self.view.model.tracks):
            for col in range(SCENES):
                clip = track.cells.get(col)
                cell = QTableWidgetItem(clip.name if clip else "·")
                color = ("#227544" if playing.get(i) == col else "#926622" if self.active.get(i) == col
                         else "#304c72" if clip else "#27272a")
                cell.setBackground(QColor(color))
                self.grid.setItem(i, col, cell)

    def capture(self):
        selected = self.view.selected_regions()
        if not selected or len({i for i, _, _ in selected}) != len(selected):
            self.warn("Select one region per track in Tracks before opening Live Loops.")
            return
        col = self.grid.currentColumn()

        def apply():
            for i, _, clip in selected:
                self.view.model.tracks[i].cells[col] = clip.model_copy(deep=True)
        self.stop()
        self.view.change(apply)
        self.last = None
        self.refresh()

    def clear_cell(self):
        i, col = self.grid.currentRow(), self.grid.currentColumn()
        cells = self.view.model.tracks[i].cells
        self.stop()
        if col in cells:
            self.view.change(lambda: cells.pop(col))
            self.last = None
            self.refresh()

    def toggle_current(self):
        self.toggle(self.grid.currentRow(), self.grid.currentColumn())

    def toggle(self, i, col):
        if col not in self.view.model.tracks[i].cells:
            return
        if self.active.get(i) == col:
            del self.active[i]
        else:
            self.active[i] = col
        if self.active:
            self.queue()
        else:
            self.stop()

    def column(self, col):
        return {i: col for i, track in enumerate(self.view.model.tracks) if col in track.cells}

    def launch_current(self):
        self.launch_scene(self.grid.currentColumn())

    def launch_scene(self, col):
        self.grid.setCurrentCell(self.grid.currentRow(), col)
        if cells := self.column(col):
            self.active = cells
            self.queue()
        else:
            self.status.setText("Empty scene")

    def queue(self):
        self.status.setText("Preparing…")
        self.length.setEnabled(False)
        self.refresh()
        window = self.view.window
        model, cells = self.view.model.model_copy(deep=True), dict(self.active)
        bars = self.length.value()
        try:
            settings = window.preview.arrangement_settings(window.current()[1])
        except ValueError as exc:
            self.failed(exc)
            return

        def prepare(cancelled):
            return render_scene(model, cells, self.bar, bars, window.workstation.samples, settings, cancelled)

        def publish(audio):
            if self.stream:
                self.stream.pending.put((audio, cells))
                self.status.setText("Queued")
            else:
                self.stream = SceneStream(audio, cells)
                try:
                    window.preview.start_output(settings.sample_rate, settings.channels, self.stream.callback)
                except ValueError as exc:
                    self.failed(exc)
                    return
            self.refresh()

        self.render.request(prepare, publish)

    def failed(self, message):
        self.stop()
        self.warn(message)

    def stop(self):
        self.render.cancel()
        if self.stream:
            self.view.window.preview.stop()
        self.stream = None
        self.active = {}
        self.status.setText("Stopped")
        self.length.setEnabled(True)
        self.refresh()

    def commit(self):
        cells = self.active or self.column(self.grid.currentColumn())
        try:
            regions = scene_regions(self.view.model, cells, self.bar, self.length.value())
        except ValueError as exc:
            self.warn(exc)
            return
        self.stop()
        self.view.load_clip_peaks([clip for _, clip in regions])
        if self.view.insert_regions(regions):
            self.accept()

    def done(self, result):
        self.timer.stop()
        self.stop()
        super().done(result)
