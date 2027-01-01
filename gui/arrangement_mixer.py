"""Mixer: one channel strip per track, followed by the buses in use, the shared hall, VCA faders and the stereo output."""

from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QToolButton, QVBoxLayout, QWidget

from gui.channel_strip import ChannelStrip, strip_rows
from gui.chrome import discard
from models.arrangement import BUSES


class ArrangementMixer(QFrame):
    def __init__(self, view):
        super().__init__()
        self.setObjectName("ArrangementMixer")
        self.view = view
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = QFrame()
        bar.setFixedHeight(22)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(8, 0, 6, 0)
        title = QLabel("Mixer")
        title.setStyleSheet("font-size: 11px; color: #a3a3a8;")
        bar_layout.addWidget(title)
        bar_layout.addSpacing(8)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Filter tracks…")
        self.search_box.setClearButtonEnabled(True)
        self.search_box.setMaximumWidth(160)
        self.search_box.setFixedHeight(18)
        self.search_box.textChanged.connect(lambda: self.apply_filter())
        bar_layout.addWidget(self.search_box)
        self.filter_combo = QComboBox()
        self.filter_combo.addItems(["All", "Audio", "Instruments", "Buses", "VCAs", "Selected"])
        self.filter_combo.setFixedHeight(18)
        self.filter_combo.currentIndexChanged.connect(lambda: self.apply_filter())
        bar_layout.addWidget(self.filter_combo)
        bar_layout.addStretch()
        self.detach_button = QToolButton()
        self.detach_button.setText("Pop Out")
        self.detach_button.setAutoRaise(True)
        self.detach_button.setToolTip("Detach Mixer into a separate window")
        self.detach_button.clicked.connect(lambda: self.view.toggle_detach_panel("mixer"))
        bar_layout.addWidget(self.detach_button)
        outer.addWidget(bar)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("MixerScroll")
        self.scroll.setWidgetResizable(True)
        self.channels = QWidget()
        self.channels.setObjectName("MixerChannels")
        self.strips = QHBoxLayout(self.channels)
        self.strips.setContentsMargins(0, 0, 0, 0)
        self.strips.setSpacing(0)
        self.scroll.setWidget(self.channels)
        outer.addWidget(self.scroll)
        self.tracks = []
        self.drums = {}  # (row, group): strip, to the right of the strip of their track
        self.buses = {}
        self.vcas = {}
        self.hall = ChannelStrip(view, ("hall", None))
        self.master = ChannelStrip(view, ("master", None))
        self.strips.addWidget(self.hall)
        self.strips.addWidget(self.master)
        self.strips.addStretch()
        self.at_bottom = False

    def showEvent(self, event):
        super().showEvent(event)
        if not self.at_bottom:
            # Faders matter most, so a low mixer opens scrolled to its lower half.
            self.at_bottom = True
            self.channels.adjustSize()
            self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum())

    def used_buses(self, model):
        used = {track.group for track in model.tracks} | {bus for track in model.tracks for bus in track.sends}
        used |= {bus for bus, config in model.groups.items() if config.effects or config.name}
        used |= {outer for bus in tuple(used) for outer in model.bus_path(bus)}
        return [bus for bus in BUSES if bus in used]

    def refresh_drums(self, model):
        wanted = [(row, group) for row, track in enumerate(model.tracks) if track.drums_open for group in track.drum_channels]
        for key in [key for key in self.drums if key not in wanted]:
            discard(self.drums.pop(key))
        for key in wanted:
            if key not in self.drums:
                left = [other for other in wanted if other[0] == key[0] and other in self.drums and wanted.index(other) < wanted.index(key)]
                neighbour = self.drums[left[-1]] if left else self.tracks[key[0]]
                self.drums[key] = ChannelStrip(self.view, ("drum", key))
                self.strips.insertWidget(self.strips.indexOf(neighbour) + 1, self.drums[key])

    def refresh(self, model, selection):
        for key in [key for key in self.drums if key[0] >= len(model.tracks)]:
            discard(self.drums.pop(key))
        while len(self.tracks) < len(model.tracks):
            strip = ChannelStrip(self.view, ("track", len(self.tracks)))
            self.strips.insertWidget(len(self.tracks) + len(self.drums), strip)
            self.tracks.append(strip)
        while len(self.tracks) > len(model.tracks):
            discard(self.tracks.pop())
        self.refresh_drums(model)
        used = self.used_buses(model)
        for bus in [bus for bus in self.buses if bus not in used]:
            discard(self.buses.pop(bus))
        for position, bus in enumerate(used):
            if bus not in self.buses:
                self.buses[bus] = ChannelStrip(self.view, ("bus", bus))
                self.strips.insertWidget(len(self.tracks) + len(self.drums) + position, self.buses[bus])
        vcas = sorted({track.vca for track in model.tracks} - {0})
        for number in [number for number in self.vcas if number not in vcas]:
            discard(self.vcas.pop(number))
        for position, number in enumerate(vcas):
            if number not in self.vcas:
                self.vcas[number] = ChannelStrip(self.view, ("vca", number))
                self.strips.insertWidget(self.strips.indexOf(self.hall) + 1 + position, self.vcas[number])
        self.hall.setVisible(any(track.reverb_send for track in model.tracks))
        rows = strip_rows(model, [model.master_effects, *(track.effects for track in model.tracks),
                                  *(self.view.drum(key).effects for key in self.drums),
                                  *(config.effects for config in model.groups.values())])
        for row, strip in enumerate(self.tracks):
            strip.refresh(*rows, selected=row == selection or row in getattr(self.view, "selected_tracks", ()))
        for (row, _), strip in self.drums.items():
            strip.refresh(*rows, selected=row == selection or row in getattr(self.view, "selected_tracks", ()))
        for strip in (*self.buses.values(), self.hall, *self.vcas.values(), self.master):
            strip.refresh(*rows)
        self.apply_filter()

    def apply_filter(self):
        model = self.view.model
        mode = self.filter_combo.currentText()
        needle = self.search_box.text().strip().casefold()
        selected = set(getattr(self.view, "selected_tracks", ()))
        if self.view.selection[0] >= 0:
            selected.add(self.view.selection[0])

        def track_visible(row):
            if not self.view.timeline.row_shown(row):
                return False
            track = model.tracks[row]
            if needle and needle not in track.name.casefold():
                return False
            if mode == "Audio":
                return track.kind == "audio"
            if mode == "Instruments":
                return track.kind == "instrument"
            if mode in ("Buses", "VCAs"):
                return False
            if mode == "Selected":
                return row in selected
            return True

        for row, strip in enumerate(self.tracks):
            strip.setVisible(track_visible(row))
        for (row, _), strip in self.drums.items():
            strip.setVisible(track_visible(row))
        show_buses = mode in ("All", "Buses")
        show_vcas = mode in ("All", "VCAs")
        for letter, strip in self.buses.items():
            match = not needle or needle in self.view.bus_name(letter).casefold()
            strip.setVisible(show_buses and match)
        for num, strip in self.vcas.items():
            match = not needle or needle in self.view.vca_name(num).casefold()
            strip.setVisible(show_vcas and match)
        self.hall.setVisible(show_buses and any(track.reverb_send for track in model.tracks))

    def reveal(self, row):
        if 0 <= row < len(self.tracks):
            bar = self.scroll.horizontalScrollBar()
            strip = self.tracks[row]
            if strip.x() < bar.value():
                bar.setValue(strip.x())
            elif strip.x() + strip.width() > bar.value() + self.scroll.viewport().width():
                bar.setValue(strip.x() + strip.width() - self.scroll.viewport().width())

    def set_levels(self, level_of):
        for strip in (*self.tracks, *self.drums.values(), *self.buses.values(), self.hall, self.master):
            strip.set_level(level_of(strip.target))
            strip.follow_automation()


def channel_level(playback, target):
    """Current peaks of a channel strip during playback."""
    kind, key = target
    if playback is None:
        return 0, 0
    if kind == "master":
        return tuple(playback.levels[-1])
    if kind == "track":
        return tuple(playback.levels[key]) if key < len(playback.levels) - 1 else (0, 0)
    if kind == "drum":
        return playback.drum_level(*key)
    return playback.bus_level(key)
