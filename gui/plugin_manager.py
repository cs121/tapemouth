"""Plug-in Manager and the list from which plug-ins are added to a track."""

from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from audio.plugin_catalog import PluginCatalog
from gui.worker import Worker


def button_row(*items):
    layout = QHBoxLayout()
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            button = QPushButton(item[0])
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, action=item[1]: action())
            layout.addWidget(button)
    return layout


def search_line(changed):
    line = QLineEdit()
    line.setPlaceholderText("Search Plug-ins")
    line.setClearButtonEnabled(True)
    line.textChanged.connect(changed)
    return line


class PluginManager(QDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view, self.catalog = view, PluginCatalog.of(view.window.workstation.samples)
        self.setWindowTitle("Plug-in Manager")
        self.resize(760, 480)
        self.setStyleSheet("QLabel { background: transparent; }")
        self.pool = QThreadPool(self)
        self.worker = None
        self.cancelled = Event()
        self.state = None
        self.clock = QTimer(self)
        self.clock.setInterval(100)
        self.clock.timeout.connect(self.show_progress)
        layout = QVBoxLayout(self)
        hint = QLabel("Scan finds the VST3 plug-ins of this computer. Each one is opened once in a separate process. "
                      "Unchecked plug-ins are never loaded.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.search = search_line(self.refresh)
        layout.addWidget(self.search)
        self.grid = QTableWidget(0, 4)
        self.grid.setHorizontalHeaderLabels(["Plug-in", "Maker", "Type", "Status"])
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.grid.verticalHeader().hide()
        self.grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.grid.itemChanged.connect(self.allow)
        layout.addWidget(self.grid, 1)
        self.status = QLabel()
        layout.addWidget(self.status)
        row = button_row(("Scan", self.scan), ("Add Folder…", self.add_folder), None, ("Close", self.accept))
        self.scan_button = row.itemAt(0).widget()
        self.folder_button = row.itemAt(1).widget()
        layout.addLayout(row)
        self.refresh()

    def refresh(self):
        needle = self.search.text().strip().casefold()
        rows = []
        for path, entry in list(self.catalog.entries.items()):
            plugins = entry["plugins"] or [{"name": Path(path).stem, "maker": "", "instrument": None}]
            for plugin in plugins:
                if needle in f"{plugin['name']} {plugin['maker']}".casefold():
                    rows.append((plugin["name"], plugin["maker"], plugin["instrument"], path, entry))
        rows.sort(key=lambda row: (row[0].casefold(), row[3]))
        self.grid.blockSignals(True)
        self.grid.setRowCount(len(rows))
        for index, (name, maker, instrument, path, entry) in enumerate(rows):
            blocked = entry.get("blocked", False)
            kind = {True: "Instrument", False: "Effect", None: ""}[instrument]
            problem = entry.get("problem") or ("Blocked" if blocked else "Ready")
            for column, text in enumerate((name, maker, kind, problem)):
                item = QTableWidgetItem(text)
                item.setToolTip(path)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, path)
                    item.setCheckState(Qt.CheckState.Unchecked if blocked else Qt.CheckState.Checked)
                self.grid.setItem(index, column, item)
        self.grid.blockSignals(False)
        if self.worker is None:
            self.status.setText(f"{len(rows)} plug-ins" if rows else "No plug-ins yet. Press Scan.")

    def allow(self, item):
        if item.column() == 0:
            self.catalog.block(item.data(Qt.ItemDataRole.UserRole), item.checkState() != Qt.CheckState.Checked)
            self.refresh()

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Folder with plug-ins")
        if folder:
            self.catalog.add_folder(folder)
            self.scan()

    # ------------------------------------------------------------------ scan
    def scan(self):
        if self.worker is not None:
            self.cancelled.set()
            return
        self.cancelled.clear()
        self.state = None
        self.worker = Worker(lambda: self.catalog.scan(self.progress, self.cancelled.is_set))
        self.worker.signals.result.connect(self.scanned, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.error.connect(self.failed, Qt.ConnectionType.QueuedConnection)
        self.scan_button.setText("Stop")
        self.folder_button.setEnabled(False)
        self.status.setText("Looking for plug-ins…")
        self.pool.start(self.worker)
        self.clock.start()

    def progress(self, *state):
        self.state = state

    def show_progress(self):
        if self.state is not None:
            number, total, name = self.state
            self.status.setText(f"{number + 1} of {total}: {name}")

    def finish(self):
        self.worker = None
        self.clock.stop()
        self.scan_button.setText("Scan")
        self.folder_button.setEnabled(True)
        self.refresh()

    def scanned(self, _):
        self.finish()

    def failed(self, message):
        self.finish()
        QMessageBox.warning(self, self.windowTitle(), message)

    def done(self, result):
        self.cancelled.set()
        self.pool.waitForDone()  # at most until the plug-in in hand has answered
        super().done(result)


class PluginPicker(QDialog):
    """`chosen` is (path, plug-in), "file" or None."""

    def __init__(self, parent, view, instruments):
        super().__init__(parent)
        self.view, self.instruments, self.chosen = view, instruments, None
        self.setWindowTitle("Add Plug-in")
        self.resize(420, 420)
        self.setStyleSheet("QLabel { background: transparent; }")
        layout = QVBoxLayout(self)
        self.search = search_line(self.refresh)
        self.search.returnPressed.connect(self.choose)
        layout.addWidget(self.search)
        self.entries = QListWidget()
        self.entries.itemActivated.connect(lambda _: self.choose())
        layout.addWidget(self.entries, 1)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        layout.addLayout(button_row(("File…", self.choose_file), ("Manager…", self.manage), None, ("Add", self.choose),
                                    ("Cancel", self.reject)))
        self.refresh()

    def refresh(self):
        catalog, needle = PluginCatalog.of(self.view.window.workstation.samples), self.search.text().strip().casefold()
        self.entries.clear()
        for instrument in (True, False) if self.instruments else (False,):
            for path, plugin in catalog.usable(instrument):
                if needle in f"{plugin['name']} {plugin['maker']}".casefold():
                    kind = "Instrument" if instrument else "Effect"
                    item = QListWidgetItem(f"{plugin['name']}    ·    {plugin['maker']}    ·    {kind}", self.entries)
                    item.setData(Qt.ItemDataRole.UserRole, (path, plugin))
        self.entries.setCurrentRow(0)
        self.hint.setText("" if self.entries.count() else "Nothing found." if needle else
                          "No plug-ins yet. The Manager finds the ones on this computer.")

    def manage(self):
        PluginManager(self.view).exec()
        self.refresh()

    def choose(self):
        if (item := self.entries.currentItem()) is not None:
            path, plugin = item.data(Qt.ItemDataRole.UserRole)
            self.chosen = path, plugin
            self.accept()

    def choose_file(self):
        self.chosen = "file"
        self.accept()
