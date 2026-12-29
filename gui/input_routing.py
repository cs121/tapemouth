"""Route one input device to independent mono and stereo audio tracks."""

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QGridLayout, QLabel,
                               QScrollArea, QVBoxLayout, QWidget)


def channel_choices(names):
    """Mono and stereo inputs. ASIO drivers name theirs, for example "Loopback 1"."""
    def named(*channels):
        spoken = [names[channel] for channel in channels]
        return f"  ·  {' / '.join(spoken)}" if any(not name.isdigit() for name in spoken) else ""

    count = len(names)
    for index in range(count):
        yield f"Mono {index + 1}{named(index)}", (index,)
    for index in range(0, count - 1, 2):
        yield f"Stereo {index + 1}–{index + 2}{named(index, index + 1)}", (index, index + 1)


class InputRouting(QDialog):
    def __init__(self, view, names):
        super().__init__(view)
        self.view = view
        self.setWindowTitle("Multitrack Recording")
        self.resize(540, 410)
        self.setStyleSheet('QLabel { background: transparent; } QScrollArea { border: none; }')
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("All enabled inputs start together. Choose a separate track for each."))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        box = QWidget()
        grid = QGridLayout(box)
        grid.addWidget(QLabel("Input"), 0, 0)
        grid.addWidget(QLabel("Destination"), 0, 1)
        self.rows = []
        for i in range(min(len(names), 16)):
            source = QComboBox()
            source.addItem("Off")
            for label, route in channel_choices(names):
                source.addItem(label, route)
            if i < 2:
                source.setCurrentIndex(i + 1)
            target = QComboBox()
            target.addItem("New audio track")
            for row, track in enumerate(view.model.tracks):
                if track.kind == "audio":
                    target.addItem(f"{row + 1}   {track.name}", row)
                    if i == 0 and track is view.track():
                        target.setCurrentIndex(target.count() - 1)
            source.currentIndexChanged.connect(lambda index, box=target: box.setEnabled(index > 0))
            target.setEnabled(i < 2)
            self.rows.append((source, target))
            grid.addWidget(source, i + 1, 0)
            grid.addWidget(target, i + 1, 1)
        grid.setRowStretch(len(self.rows) + 1, 1)
        grid.setColumnStretch(1, 1)
        scroll.setWidget(box)
        layout.addWidget(scroll)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Arm Tracks")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def routes(self):
        tracks = self.view.model.tracks
        return [(None if target.currentData() is None else tracks[target.currentData()], source.currentData())
                for source, target in self.rows if source.currentIndex() > 0]
