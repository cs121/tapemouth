"""Channel strip in Logic's order: setting, EQ, input, inserts, sends, output, automation, pan, fader, switches, name."""

from functools import partial
import json

import numpy as np
from PySide6.QtCore import QMimeData, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QDrag, QPainter
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from app.theme import palette_color
from audio.dynamics import eq_response
from gui.arrangement_timeline import track_color
from gui.automation_writing import automation_mode
from gui.chrome import clear, discard
from gui.controls import EqThumbnail, Fader, Knob, LevelMeter, Slot, db_text, level_db
from gui.icons import pixmap
from gui.midi_learn import attach_midi_learn
from gui.plugins import effect_name, plugin_menu
from gui.track_icons import track_icon
from models.arrangement import BUSES, MAX_INSERTS, GroupBus
from models.midi_fx import MIDI_FX_NAMES

INSERT_MIME = "application/x-aetherforge-insert"
STRIP_WIDTH = 92
EQ_FREQUENCIES = np.geomspace(25, 18000, 40)


class InsertSlot(Slot):
    """Insert slot that can be dragged onto another slot; Alt copies."""

    dropped = Signal(object, int, bool)

    def __init__(self, target, index):
        super().__init__()
        self.target, self.index = target, index
        self.setAcceptDrops(True)
        self.origin = None

    def mousePressEvent(self, event):
        self.origin = event.position()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.origin is None or self.role == "empty" or (
                event.position() - self.origin).manhattanLength() < QApplication.startDragDistance():
            return
        self.origin = None
        self.setDown(False)
        data = QMimeData()
        data.setData(INSERT_MIME, json.dumps([self.target, self.index]).encode())
        drag = QDrag(self)
        drag.setMimeData(data)
        drag.setPixmap(self.grab())
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.MoveAction)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(INSERT_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event):
        (kind, key), index = json.loads(bytes(event.mimeData().data(INSERT_MIME)))
        source = kind, tuple(key) if isinstance(key, list) else key
        self.dropped.emit(source, index, bool(event.modifiers() & Qt.KeyboardModifier.AltModifier))
        event.acceptProposedAction()


class NameLabel(QWidget):
    """Coloured name plate at the foot of a strip. `fold` adds an arrow for the strips that belong to it."""

    ARROW = 16
    clicked = Signal()
    folded = Signal()
    renamed = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedHeight(20)
        self.text, self.color, self.fold = "", palette_color(0), None

    def show_name(self, text, color, fold=None):
        if (text, color, fold) != (self.text, self.color, self.fold):
            self.text, self.color, self.fold = text, color, fold
            self.setToolTip(text if fold is None else f"{text}\nClick the arrow to {'hide' if fold else 'show'} individual channel strips")
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.color)
        painter.setPen(Qt.GlobalColor.black if self.color.lightness() > 140 else Qt.GlobalColor.white)
        room = QRectF(self.rect()).adjusted(4, 0, -4, 0)
        if self.fold is not None:
            painter.drawText(room, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "◂" if self.fold else "▸")
            room.adjust(0, 0, 4 - self.ARROW, 0)
        painter.drawText(room, Qt.AlignmentFlag.AlignCenter,
                         self.fontMetrics().elidedText(self.text, Qt.TextElideMode.ElideRight, int(room.width())))

    def on_arrow(self, event):
        return self.fold is not None and event.position().x() >= self.width() - self.ARROW

    def mousePressEvent(self, event):
        (self.folded if self.on_arrow(event) else self.clicked).emit()

    def mouseDoubleClickEvent(self, event):
        (self.folded if self.on_arrow(event) else self.renamed).emit()


class ChannelStrip(QFrame):
    """`target` is ("track", row), ("bus", letter), ("vca", number), ("drum", (row, group)), ("hall", None)
    or ("master", None)."""

    def __init__(self, view, target, fader_height=130):
        super().__init__()
        self.setObjectName("ChannelStrip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(STRIP_WIDTH)
        self.view = view
        self.target = target
        self.kind, self.key = target
        self.peak = 0.0
        self._last_icon_sig = None
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(5, 5, 5, 0)
        self.layout_.setSpacing(3)

        self.setting = Slot("Setting", "output")
        self.setting.clicked.connect(lambda: view.setting_menu(self.target, self.below(self.setting)))
        self.eq = EqThumbnail()
        self.eq.clicked.connect(lambda: view.open_channel_eq(self.target))
        self.midi_fx = Slot()
        self.midi_fx.clicked.connect(lambda: view.midi_fx_menu(self.key, self.below(self.midi_fx)))
        self.midi_fx.menu_requested.connect(self.midi_fx.click)
        self.input = Slot()
        self.input.clicked.connect(self.click_input)
        self.input.menu_requested.connect(self.input_menu)
        self.inserts, self.insert_rows = self.slot_area()
        self.sends, self.send_rows = self.slot_area()
        self.output = Slot("Stereo Out", "output")
        self.output.clicked.connect(self.output_menu)
        self.automation = Slot("Read", "read")
        self.automation.clicked.connect(lambda: view.automation_mode_menu(
            self.key, self.below(self.automation)))
        self.icon = QLabel()
        self.icon.setFixedHeight(26)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.group = Slot("Group")
        self.group.clicked.connect(lambda: view.group_menu(self.key, self.below(self.group)))
        self.vca = Slot("VCA")
        self.vca.clicked.connect(lambda: view.vca_menu(self.key, self.below(self.vca)))
        for widget in (self.setting, self.eq, self.midi_fx, self.input, self.inserts, self.sends,
                       self.output, self.group, self.vca, self.automation, self.icon):
            self.layout_.addWidget(widget)

        self.pan = Knob(-1, 1, 0, size=38, bipolar=True)
        self.bind(self.pan, self.pan.pressed, self.pan.released, self.pan.changed, "pan", 1)
        self.layout_.addWidget(self.pan, 0, Qt.AlignmentFlag.AlignHCenter)
        values = QGridLayout()
        values.setSpacing(3)
        self.readout, self.peak_label = QLabel(), QLabel()
        for column, (label, tip) in enumerate(((self.readout, "Volume in dB"),
                                               (self.peak_label, "Highest peak in dB. Click the meter to reset."))):
            label.setObjectName("StripValue")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setToolTip(tip)
            values.addWidget(label, 0, column)
        self.layout_.addLayout(values)
        faders = QHBoxLayout()
        faders.setSpacing(4)
        self.fader = Fader()
        self.fader.setAccessibleName("Volume")
        self.fader.setMinimumHeight(fader_height)
        self.bind(self.fader, self.fader.sliderPressed, self.fader.sliderReleased, self.fader.valueChanged, "gain_db", 10)
        self.meter = LevelMeter()
        faders.addStretch()
        faders.addWidget(self.fader)
        faders.addWidget(self.meter)
        faders.addStretch()
        self.layout_.addLayout(faders, 1)

        switches = QHBoxLayout()
        switches.setSpacing(2)
        self.record = self.switch("R", "StripRecord", "Record enable", lambda: view.toggle_arm(self.key))
        self.mute = self.switch("M", "StripMute", "Mute", self.toggle_mute)
        self.solo = self.switch("S", "StripSolo", "Solo", self.toggle_solo)
        for button in (self.record, self.mute, self.solo):
            switches.addWidget(button)
        self.layout_.addLayout(switches)
        self.name = NameLabel()
        self.name.clicked.connect(self.choose)
        self.name.renamed.connect(lambda: view.rename_target(self.target))
        self.name.folded.connect(lambda: view.toggle_drum_strips(self.key))
        plate = QHBoxLayout()
        plate.setContentsMargins(-5, 0, -5, 0)
        plate.addWidget(self.name)
        self.layout_.addLayout(plate)

        track, drum = self.kind == "track", self.kind == "drum"
        self.shown = {self.eq: self.kind not in ("hall", "vca"), self.setting: self.kind != "vca",
                      self.meter: self.kind != "vca", self.midi_fx: track, self.input: track,
                      self.output: track or self.kind == "bus", self.group: track, self.automation: track, self.pan: track or drum, self.record: track,
                      self.solo: track or drum, self.mute: self.kind in ("track", "drum", "bus", "vca")}
        for widget, visible in self.shown.items():
            policy = widget.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            widget.setSizePolicy(policy)
            widget.setVisible(visible)

        attach_midi_learn(self.fader, view, ("channel", self.kind, self.key, "gain_db"),
                          lambda: f"{self.name.text or self.kind.title()} · Volume")
        if track or drum:
            attach_midi_learn(self.pan, view, ("channel", self.kind, self.key, "pan"),
                              lambda: f"{self.name.text or self.kind.title()} · Pan")
            attach_midi_learn(self.solo, view, ("channel", self.kind, self.key, "solo"),
                              lambda: f"{self.name.text or self.kind.title()} · Solo")
        if self.kind in ("track", "drum", "bus", "vca"):
            attach_midi_learn(self.mute, view, ("channel", self.kind, self.key, "mute"),
                              lambda: f"{self.name.text or self.kind.title()} · Mute")

    def slot_area(self):
        box = clear(QWidget())
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 2, 0, 2)
        column.setSpacing(2)
        return box, []

    def switch(self, text, name, tip, callback):
        button = QPushButton(text)
        button.setObjectName(name)
        button.setCheckable(True)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(callback)
        return button

    def bind(self, control, pressed, released, changed, field, scale):
        token = object()
        pressed.connect(partial(self.view.begin_mix_gesture, token))
        released.connect(partial(self.view.end_mix_gesture, token))
        changed.connect(lambda value: self.view.set_channel_value(self.target, field, value / scale, token))
        control.assign = partial(self.view.assign_control, lambda: self.view.touched_channel(self.target, field))

    @staticmethod
    def below(widget):
        return widget.mapToGlobal(widget.rect().bottomLeft())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton and self.kind == "track":
            self.choose()
            self.view.header_menu(self.key, event.globalPosition().toPoint())
        else:
            self.choose()

    def choose(self):
        if self.kind in ("track", "drum"):
            self.view.select_track(self.key if self.kind == "track" else self.key[0])

    def toggle_mute(self):
        if self.kind == "track":
            self.view.toggle(self.key, "mute")
        elif self.kind == "drum":
            self.view.toggle_drum(self.key, "mute")
        elif self.kind == "vca":
            self.view.change(lambda: self.view.store_vca(self.key, {"mute": not self.view.vca(self.key).mute}), live=True)
        else:
            self.view.set_bus(self.key, {"mute": not self.view.bus(self.key).mute})

    def toggle_solo(self):
        if self.kind == "drum":
            self.view.toggle_drum(self.key, "solo")
        else:
            self.view.toggle(self.key, "solo")

    # -------------------------------------------------------------- menus
    def click_input(self):
        if self.view.model.tracks[self.key].kind == "instrument":
            plugin = self.view.model.tracks[self.key].plugin_instrument
            if plugin and plugin.enabled:
                self.view.edit_instrument_plugin(self.key)
            else:
                self.view.open_instrument(self.key)
        else:
            self.view.toggle_recording_panel()

    def input_menu(self):
        if self.view.model.tracks[self.key].kind == "instrument":
            self.view.instrument_menu(self.key, self.below(self.input))
        else:
            self.view.toggle_recording_panel()

    def output_menu(self):
        menu = QMenu(self)
        if self.kind == "bus":
            bus = self.view.bus(self.key)
            current = bus.output_pair
            current_bus = bus.output_bus
            action = menu.addAction("Stereo Out", lambda: self.view.set_bus_output(self.key, None))
            action.setCheckable(True)
            action.setChecked(current is None and current_bus is None)
            menu.addSeparator()
            bus_menu = menu.addMenu("Send to Bus")
            for letter in BUSES:
                if letter == self.key:
                    continue
                entry = bus_menu.addAction(self.view.bus_name(letter),
                                           lambda letter=letter: self.view.set_bus_output_bus(self.key, letter))
                entry.setCheckable(True)
                entry.setChecked(current_bus == letter)
            device = self.view.window.preview.device
            channels = device.get("channels", []) if device else []
            pairs = max(len(channels) // 2, (current // 2 + 1) if current is not None else 0)
            if pairs > 0:
                menu.addSeparator()
                for pair in range(pairs):
                    first = pair * 2
                    label = f"Out {first + 1}–{first + 2}"
                    entry = menu.addAction(label, lambda first=first: self.view.set_bus_output(self.key, first))
                    entry.setCheckable(True)
                    entry.setChecked(current == first and current_bus is None)
            menu.exec(self.below(self.output))
            return
        track = self.view.model.tracks[self.key]
        for bus in (None, *BUSES):
            action = menu.addAction("Stereo Out" if bus is None else self.view.bus_name(bus),
                                    lambda bus=bus: self.view.set_output(self.key, bus))
            action.setCheckable(True)
            action.setChecked(track.group == bus)
            if bus is None:
                menu.addSeparator()
        menu.exec(self.below(self.output))

    def insert_menu(self, slot):
        effects = self.view.effects_of(self.target)
        effect = effects[slot.index] if slot.index < len(effects) else None
        menu = plugin_menu(self, lambda kind: self.view.insert_effect(self.target, slot.index, kind), effect,
                           remove=lambda: self.view.remove_effect(self.target, slot.index),
                           bypass=lambda: self.view.bypass_effect(self.target, slot.index),
                           open_window=lambda: self.view.open_plugin(self.target, slot.index))
        menu.addSeparator()
        self.view.fill_sound_effects(menu.addMenu("Tapemouth VST3"), self.target, slot.index)
        self.view.fill_hosted_menu(menu.addMenu("VST3 / AU"), False,
                                   lambda spec: self.view.insert_hosted(self.target, slot.index, spec))
        if effect is not None and effect.plugin is not None:
            menu.addSeparator()
            self.view.fill_hosted_settings(menu.addMenu("Settings"), effect.plugin)
            loaded = self.view.running_plugin(effect.plugin)
            if effect.sidechain or loaded is not None and loaded.sidechain:
                self.view.fill_side_chain(menu.addMenu("Side Chain"), self.target, slot.index)
            if effect.midi_source or loaded is not None and loaded.midi:
                self.view.fill_midi_source(menu.addMenu("MIDI Input"), self.target, slot.index)
        menu.exec(self.below(slot))

    def click_insert(self, slot):
        if slot.index < len(self.view.effects_of(self.target)):
            self.view.open_plugin(self.target, slot.index)
        else:
            self.insert_menu(slot)

    def send_menu(self, anchor, bus=None):
        track = self.view.model.tracks[self.key]
        menu = QMenu(self)
        if bus is not None:
            menu.addAction("No Send", lambda: self.view.set_send(self.key, bus, None))
            if bus != "hall":
                early = menu.addAction("Pre Fader", lambda: self.view.set_pre_fader(self.key, bus, bus not in track.pre_sends))
                early.setCheckable(True)
                early.setChecked(bus in track.pre_sends)
                early.setToolTip("The send keeps its level when the fader moves")
            menu.addSeparator()
        if not track.reverb_send:
            menu.addAction("Shared Hall", lambda: self.view.set_send(self.key, "hall", 0.35, replaces=bus))
        for letter in BUSES:
            if letter not in track.sends:
                menu.addAction(self.view.bus_name(letter),
                               lambda letter=letter: self.view.set_send(self.key, letter, 0.5, replaces=bus))
        menu.exec(self.below(anchor))

    # ------------------------------------------------------------- refresh
    def refresh(self, insert_rows, send_rows, selected=False):
        view, model = self.view, self.view.model
        if self.kind == "track":
            track = model.tracks[self.key]
            name, color, icon = track.name, track_color(track, self.key), track_icon(track)
            gain, pan = view.shown_value(track, "volume"), view.shown_value(track, "pan")
            self.show_track(track)
        elif self.kind == "drum":
            row, name = self.key[0], model.tracks[self.key[0]].group_name(self.key[1])
            drum, color, icon = self.view.drum(self.key), track_color(model.tracks[row], row).lighter(125), "drums"
            gain, pan = drum.gain_db, drum.pan
            self.mute.setChecked(drum.mute)
            self.solo.setChecked(drum.solo)
        elif self.kind == "bus":
            bus = model.groups.get(self.key, GroupBus())
            name, color, icon, gain, pan = view.bus_name(self.key), palette_color(3), "bus", bus.gain_db, 0
            if bus.output_bus is not None:
                self.output.show_text(view.bus_name(bus.output_bus))
            elif bus.output_pair is not None:
                self.output.show_text(f"Out {bus.output_pair + 1}–{bus.output_pair + 2}")
            else:
                self.output.show_text("Stereo Out")
            self.mute.setChecked(bus.mute)
        elif self.kind == "vca":
            vca = view.vca(self.key)
            name, color, icon, gain, pan = view.vca_name(self.key), palette_color(6), "controls", vca.gain_db, 0
            self.mute.setChecked(vca.mute)
        elif self.kind == "hall":
            name, color, icon, gain, pan = "Hall", palette_color(5), "reverb", model.reverb_return_db, 0
            self.setting.show_text(f"Size {model.reverb_time:g} s")
        else:
            name, color, icon, gain, pan = "Stereo Out", palette_color(8), "output", model.master_db, 0
        self.show_position(gain, pan)
        icon_sig = (icon, self.devicePixelRatioF())
        if icon_sig != self._last_icon_sig:
            self._last_icon_sig = icon_sig
            self.icon.setPixmap(pixmap(icon, size=22, ratio=icon_sig[1]))
        drums = self.kind == "track" and bool(model.tracks[self.key].mixer_groups)
        self.name.show_name(name, color, model.tracks[self.key].drums_open if drums else None)
        if self.property("selected") != selected:
            self.setProperty("selected", selected)
            self.style().unpolish(self)
            self.style().polish(self)
        self.vca.setVisible(any(track.vca for track in model.tracks))
        self.vca.setEnabled(self.kind == "track")
        number = model.tracks[self.key].vca if self.kind == "track" else 0
        self.vca.set_role("send" if number else "empty")
        self.vca.show_text(view.vca_name(number) if number else "VCA" if self.kind == "track" else "")
        self.show_inserts(insert_rows)
        self.show_sends(send_rows)

    def show_position(self, gain, pan):
        with QSignalBlocker(self.fader), QSignalBlocker(self.pan):
            self.fader.setValue(round(gain * 10))
            self.pan.setValue(pan)
        self.pan.setToolTip(f"Pan {pan * 64:+.0f}" if pan else "Pan")
        self.readout.setText(db_text(gain))

    def follow_automation(self):
        """Move fader and pan with the curves during playback."""
        if self.kind == "track" and self.key < len(self.view.model.tracks):
            track = self.view.model.tracks[self.key]
            if track.automation and (track.volume or track.pan_points):
                self.show_position(self.view.shown_value(track, "volume"), self.view.shown_value(track, "pan"))

    def show_track(self, track):
        self.mute.setChecked(track.mute)
        self.solo.setChecked(track.solo)
        self.record.setChecked(self.key in self.view.armed_rows())
        if track.kind == "instrument":
            self.input.set_role("instrument")
            spec = track.plugin_instrument
            self.input.show_text(spec.name if spec and spec.enabled else track.instrument.patch)
        else:
            self.input.set_role("output")
            self.input.show_text("Input")
        self.midi_fx.setVisible(track.kind == "instrument")
        active = [effect for effect in track.midi_fx if effect.enabled]
        names = [MIDI_FX_NAMES[effect.kind] for effect in active or track.midi_fx]
        self.midi_fx.set_role("insert" if active else "bypass" if names else "empty")
        self.midi_fx.show_text(f"{names[0]} +{len(names) - 1}" if len(names) > 1 else names[0] if names else "MIDI FX")
        self.output.show_text("Stereo Out" if track.group is None else self.view.bus_name(track.group))
        self.group.set_role("send" if track.mix_group else "empty")
        self.group.show_text(f"Group {track.mix_group}" if track.mix_group else "Group")
        mode = automation_mode(track)
        self.automation.set_role({"off": "output", "read": "read"}.get(mode, "write"))
        self.automation.show_text(mode.title())

    def show_inserts(self, rows):
        self.inserts.setFixedHeight(max(1, rows * 19 + 2))
        effects = self.view.effects_of(self.target)
        if effects is None:
            effects, rows = [], 0
        while len(self.insert_rows) < rows:
            slot = InsertSlot(self.target, len(self.insert_rows))
            slot.clicked.connect(lambda _=False, slot=slot: self.click_insert(slot))
            slot.menu_requested.connect(lambda slot=slot: self.insert_menu(slot))
            slot.bypassed.connect(lambda slot=slot: self.view.bypass_effect(self.target, slot.index))
            slot.dropped.connect(lambda source, index, copy, slot=slot: self.view.move_effect(
                source, index, self.target, slot.index, copy))
            self.insert_rows.append(slot)
            self.inserts.layout().addWidget(slot)
        self.drop_rows(self.insert_rows, rows)
        for slot in self.insert_rows:
            effect = effects[slot.index] if slot.index < len(effects) else None
            slot.set_role("empty" if effect is None else "insert" if effect.enabled else "bypass")
            if effect is not None:
                slot.show_text(effect_name(effect))
            else:
                slot.setText("Audio FX" if slot.index == len(effects) else "")
                slot.setToolTip("Click to insert a plug-in" if slot.index == len(effects) else "")
                slot.setEnabled(slot.index == len(effects))
                continue
            slot.setEnabled(True)
        band = next((effect for effect in effects if effect.kind == "channel_eq"), None)
        self.eq.show_curve(None if band is None else tuple(eq_response(band.bands, EQ_FREQUENCIES).tolist()),
                           band is not None and not band.enabled)

    def show_sends(self, rows):
        if self.kind != "track":
            self.sends.setFixedHeight(max(1, rows * 19 + 2))
            return
        track = self.view.model.tracks[self.key]
        sends = ([("hall", track.reverb_send)] if track.reverb_send else []) + sorted(track.sends.items())
        while len(self.send_rows) < rows:
            box = clear(QWidget())
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(2)
            slot, knob = Slot(), Knob(0, 1, 0.5, size=17, curve="cubic")
            knob.setToolTip("Send level")
            row.addWidget(slot, 1)
            row.addWidget(knob)
            box.slot, box.knob, box.bus = slot, knob, None
            slot.clicked.connect(lambda _=False, box=box: self.send_menu(box.slot, box.bus))
            knob.pressed.connect(partial(self.view.begin_mix_gesture, box))
            knob.released.connect(partial(self.view.end_mix_gesture, box))
            knob.changed.connect(lambda value, box=box: self.view.set_send_level(self.key, box.bus, value, box))
            knob.assign = partial(self.view.assign_control, lambda box=box: self.view.touched_send(self.key, box.bus))
            self.send_rows.append(box)
            self.sends.layout().addWidget(box)
        self.drop_rows(self.send_rows, rows)
        for index, box in enumerate(self.send_rows):
            box.bus, level = sends[index] if index < len(sends) else (None, 0)
            box.slot.set_role("empty" if box.bus is None else "send")
            box.slot.setEnabled(index <= len(sends))
            box.knob.setVisible(box.bus is not None)
            if box.bus is None:
                box.slot.setText("Send" if index == len(sends) else "")
                box.slot.setToolTip("Click to add a send" if index == len(sends) else "")
            else:
                name = "Hall" if box.bus == "hall" else self.view.bus_name(box.bus)
                box.slot.show_text(f"{name} · Pre" if box.bus in track.pre_sends else name)
                with QSignalBlocker(box.knob):
                    box.knob.setValue(min(1, level))
        self.sends.setFixedHeight(max(1, rows * 19 + 2))

    @staticmethod
    def drop_rows(rows, count):
        while len(rows) > count:
            discard(rows.pop())

    def set_level(self, level):
        self.meter.set_level(level)
        peak = self.meter.maximum
        if peak != self.peak or not self.peak_label.text():
            self.peak = peak
            self.peak_label.setText("" if peak <= 1e-4 else f"{level_db(peak):.1f}")
            clipped = peak >= 1
            if self.peak_label.property("clip") != clipped:
                self.peak_label.setProperty("clip", clipped)
                self.peak_label.style().unpolish(self.peak_label)
                self.peak_label.style().polish(self.peak_label)


def strip_rows(model, targets_effects, tracks=None):
    """Common number of insert and send rows, so that every strip lines up."""
    inserts = min(MAX_INSERTS, max([2, *(len(effects) for effects in targets_effects)]) + 1)
    sends = max([1, *(len(track.sends) + bool(track.reverb_send) for track in (model.tracks if tracks is None else tracks))]) + 1
    return inserts, sends
