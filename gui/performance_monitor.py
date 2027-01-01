"""Performance Monitor: live per-track CPU load, PDC latency, active voices, XRuns, and 1-click Freeze."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)


class PerformanceMonitor(QDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setWindowTitle("Performance Monitor")
        self.resize(620, 420)
        layout = QVBoxLayout(self)
        self.summary = QLabel("Engine idle")
        self.summary.setStyleSheet("font-weight: 600; padding: 4px;")
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Track", "CPU %", "PDC", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addStretch()
        freeze_btn = QPushButton("Freeze / Unfreeze Selected")
        freeze_btn.clicked.connect(self.toggle_selected_freeze)
        row.addWidget(freeze_btn)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        layout.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.finished.connect(self.timer.stop)
        self.refresh()

    def toggle_selected_freeze(self):
        selected = self.table.currentRow()
        if 0 <= selected < len(self.view.model.tracks):
            self.view.freeze_track(selected)

    def refresh(self):
        model = self.view.model
        sound = self.view.project_sound
        perf = None
        if sound.active:
            try:
                perf = sound.session.perf()
            except Exception:
                perf = None
        mix = sound.session.mix if sound.active else None
        rate = mix.rate if mix is not None else 48000
        if perf is not None:
            self.summary.setText(
                f"Total CPU: {perf['load'] * 100:.1f}%   ·   Active Voices: {perf['voices']}   ·   XRuns: {perf['xruns']}"
            )
        else:
            self.summary.setText("Engine idle — press Play to measure live CPU")
        tracks = model.tracks
        self.table.setRowCount(len(tracks))
        for row, track in enumerate(tracks):
            cpu = perf["tracks"][row] * 100.0 if perf and row < len(perf["tracks"]) else 0.0
            pdc = mix.tracks[row].total if mix and row < len(mix.tracks) else 0
            pdc_ms = pdc * 1000.0 / rate if rate else 0.0
            status = "Frozen" if track.frozen else ("Muted" if track.mute else "Active")
            self.table.setItem(row, 0, QTableWidgetItem(f"{row + 1}. {track.name}"))
            cpu_item = QTableWidgetItem(f"{cpu:.1f}%")
            cpu_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 1, cpu_item)
            pdc_item = QTableWidgetItem(f"{pdc} smp ({pdc_ms:.1f} ms)" if pdc else "0 smp")
            pdc_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 2, pdc_item)
            self.table.setItem(row, 3, QTableWidgetItem(status))
