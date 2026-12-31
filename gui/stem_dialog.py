"""Choose the stems of a recording and wait for them: fetches the trained model once, shows the progress and can be stopped."""

from threading import Event

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QLabel, QProgressBar, QVBoxLayout

from audio import stem_model, stems
from gui.worker import Worker


class StemDialog(QDialog):
    """`use(stems)` makes tracks in the background from an iterable of (name, recording) and returns them for `result`."""

    def __init__(self, parent, data, rate, use):
        super().__init__(parent)
        self.setWindowTitle("Separate into Stems")
        self.data, self.rate, self.use = data, rate, use
        self.result_tracks, self.worker, self.stopped = None, None, Event()
        self.share, self.step = 0.0, ""
        layout = QVBoxLayout(self)
        self.method = QComboBox()
        self.method.addItem("Trained model: best separation, six stems", True)
        self.method.addItem("Quick: four stems, more of the other instruments in each", False)
        self.method.currentIndexChanged.connect(self.show_method)
        layout.addWidget(self.method)
        grid, self.boxes = QGridLayout(), {}
        for index, name in enumerate(stem_model.STEMS):
            box = self.boxes[name] = QCheckBox(name)
            box.setChecked(True)
            box.toggled.connect(self.show_method)
            grid.addWidget(box, index // 3, index % 3)
        self.boxes["Other"].setToolTip("Everything that has no track of its own, also the stems that are switched off")
        layout.addLayout(grid)
        self.note = QLabel(wordWrap=True, openExternalLinks=True)
        self.note.setMinimumWidth(420)
        layout.addWidget(self.note)
        self.bar = QProgressBar(maximum=1000, visible=False)
        layout.addWidget(self.bar)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.buttons.accepted.connect(self.begin)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.clock = QTimer(self, interval=150)
        self.clock.timeout.connect(self.show_progress)
        self.show_method()

    @property
    def trained(self):
        return self.method.currentData()

    def chosen(self):
        return [name for name, box in self.boxes.items() if box.isEnabled() and box.isChecked()]

    def show_method(self):
        for name, box in self.boxes.items():
            box.setEnabled(self.trained or name in stems.STEMS)
        missing = self.trained and not stem_model.installed()
        self.ok.setText("Download and Separate" if missing else "Separate")
        self.ok.setEnabled(bool(self.chosen()))
        self.note.setText(f'Fetches the model once from <a href="{stem_model.PAGE}">Hugging Face</a> ({stem_model.SIZE // 10 ** 6} MB). '
                          f"{stem_model.CREDIT}" if missing else "The recording stays on this computer.")

    def separated(self, names):
        """(name, recording) of the wanted stems. What is switched off goes to Other."""
        if self.trained:
            if not stem_model.installed():
                self.step = "Downloading the model…"
                stem_model.install(self.progress, self.stopped.is_set)
            self.share, self.step = 0.0, "Separating…"
            found = stem_model.separate(self.data, self.rate, progress=self.progress, cancelled=self.stopped.is_set)
        else:
            self.step = "Separating…"
            found = zip(stems.STEMS, stems.separate(self.data, self.rate))
        rest = 0
        for name, stem in found:  # Other comes last
            if name == "Other":
                stem = stem + rest
            if name in names:
                yield name, stem
            else:
                rest = rest + stem

    def progress(self, share):
        self.share = share

    def begin(self):
        names = self.chosen()
        for widget in (self.method, self.ok, *self.boxes.values()):
            widget.setEnabled(False)
        self.bar.show()
        self.worker = Worker(lambda: self.use(self.separated(names)))
        self.worker.signals.result.connect(self.ready, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.error.connect(self.failed, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(self.worker)
        self.clock.start()

    def show_progress(self):
        self.note.setText("Stopping…" if self.stopped.is_set() else self.step)
        self.bar.setMaximum(1000 if self.share else 0)  # moves on its own until there is a number
        self.bar.setValue(round(1000 * self.share))

    def ready(self, tracks):
        self.clock.stop()
        self.worker = None
        if self.stopped.is_set():
            super().reject()
        else:
            self.result_tracks = tracks
            self.accept()

    def failed(self, message):
        self.clock.stop()
        self.worker = None
        if self.stopped.is_set():
            super().reject()
            return
        self.bar.hide()
        self.method.setEnabled(True)
        self.show_method()
        self.note.setText(message)

    def reject(self):
        """Cancel, Escape and the close button first end the work."""
        if self.worker is None:
            super().reject()
        else:
            self.stopped.set()
            self.show_progress()
