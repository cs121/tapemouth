"""Knobs and faders of a MIDI keyboard move controls of the project.

An assignment holds in every project. A control of the mixer belongs to its channel, for example the volume of track 3.
Controls of instruments and inserts belong to the selected track, so one knob is the cutoff of whatever is played.
"""

from functools import partial
from typing import Literal

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)
from pydantic import BaseModel, Field, TypeAdapter

from audio.engine_process import EngineError
from gui.automation_writing import INSTRUMENT, ControlScale, control_label, device, device_kind, hosted_control
from gui.controls import fader_db, fader_position, from_fraction, to_fraction
from gui.knob_panel import FIELDS, field_label, limits
from gui.plugins import effect_name
from models.instrument import Instrument
from services.storage import atomic_write

REST = 400  # milliseconds without a movement until it counts as one undo step
CHANNEL_FIELDS = {"gain_db": "Volume", "pan": "Pan"}


class Control(BaseModel):
    place: Literal["channel", "send", "instrument", "insert"]
    owner: tuple[str, int | str | tuple[int, str] | None] | None = Field(None, description="Without one: the selected track")
    device: str = Field("", description="Kind or plug-in id of an insert or a plug-in instrument")
    name: str
    label: str


class Assignment(BaseModel):
    channel: int = Field(ge=0, le=15)
    number: int = Field(ge=0, le=119)
    control: Control


ASSIGNMENTS = TypeAdapter(list[Assignment])


def turnable(name):
    """A field of the instrument that a knob can move, not a menu or a switch."""
    annotation = Instrument.model_fields[name].annotation
    return annotation in (int, float) and name in FIELDS and name != "articulation"


def taken_over(fraction, before, now):
    """A control follows the hardware without a jump. Both meet at the latest at the end of the way."""
    if now > before:
        return fraction + (1 - fraction) * (now - before) / (1 - before)
    return fraction * now / before if now < before else fraction


class MidiControllers:
    """Mixin for ArrangementView."""

    def init_controllers(self):
        self.controllers_path = self.window.workstation.root / "midi-controllers.json"
        try:
            stored = ASSIGNMENTS.validate_json(self.controllers_path.read_bytes())
        except (OSError, ValueError):
            stored = []
        self.assignments = {(item.channel, item.number): item.control for item in stored}
        self.turned = {}  # {(channel, number): position} that the window has not handled yet
        self.hardware = {}  # {(channel, number): last position}
        self.steered = {}  # {(channel, number): (fraction, value)}, finer than a control that only knows whole numbers
        self.steering = False
        self.controllers_window = None
        self.hand = object()
        self.hand_rest = QTimer(self, singleShot=True, interval=REST)
        self.hand_rest.timeout.connect(self.rest_hand)
        self.turned_plugins = {}  # {number of a running plug-in: (plug-in, instance)} since the hand came to rest
        self.controller_turned.connect(self.follow_controller)

    def take_controller(self, channel, number, value):
        """Arrives on the MIDI driver's thread. False leaves the message to the instrument."""
        key = channel, number
        if key not in self.assignments and not self.learns():
            return False
        self.turned[key] = value / 127
        self.controller_turned.emit(channel, number)
        return True

    def learns(self):
        return self.controllers_window is not None

    def follow_controller(self, channel, number):
        key = channel, number
        position = self.turned.pop(key, None)  # several messages may have arrived in the meantime
        if position is None:
            return
        before, self.hardware[key] = self.hardware.get(key), position
        if self.learns() and self.controllers_window.turned(key):
            return
        if (control := self.assignments.get(key)) is not None and before is not None:
            self.steer(key, control, before, position)

    # ------------------------------------------------------------- learning
    def touched(self, place, name, label, owner=None, device=""):
        """Called by every control that can be assigned when it is moved on screen."""
        if self.learns() and not self.steering:
            self.controllers_window.touched(Control(place=place, name=name, label=label, owner=owner, device=device))

    def touched_channel(self, target, field):
        if not self.learns():
            return
        name = f"Track {target[1] + 1}" if target[0] == "track" else "Hall" if target[0] == "hall" else self.target_name(target)
        self.touched("channel", field, f"{name} · {CHANNEL_FIELDS[field]}", target)

    def touched_send(self, row, bus):
        if not self.learns():
            return
        name = "Hall" if bus == "hall" else self.bus_name(bus)
        self.touched("send", bus, f"Track {row + 1} · Send to {name}", ("track", row))

    def touched_insert(self, target, effect, name):
        if name not in effect.parameters:
            return
        owner = None if target[0] == "track" else target
        where = "" if owner is None else f"{self.target_name(target)} · "
        self.touched("insert", name, f"{where}{effect_name(effect)} · {control_label(effect, name)}", owner, device_kind(effect))

    def touched_instrument(self, instrument, names):
        for name in names if self.learns() else ():
            if turnable(name):
                self.touched("instrument", name, f"Instrument · {field_label(instrument, name)}")

    def touched_hosted(self, track, slot, name):
        """A control in the window of a plug-in."""
        if not self.learns():
            return
        spec = track.plugin_instrument if slot == INSTRUMENT else track.effects[slot].plugin
        label = next((label for key, label in self.hosted_controls(track, slot) if key == name), name)
        self.touched("instrument" if slot == INSTRUMENT else "insert", name, f"{spec.name} · {label}", device=spec.plugin_id)

    def assign_control(self, report):
        """Ask for the controller of one control. `report` names it, like a movement of the control would."""
        self.show_controllers()
        report()

    def assign_instrument(self, name):
        self.assign_control(lambda: self.touched_instrument(self.track().instrument, (name,)))

    def assign_insert(self, target, index, name):
        self.assign_control(lambda: self.touched_insert(target, self.effects_of(target)[index], name))

    def show_controllers(self):
        if self.controllers_window is None:
            self.controllers_window = ControllersWindow(self)
        self.controllers_window.show()
        self.controllers_window.raise_()

    def store_assignment(self, key, control):
        """Without a control the controller is free again."""
        if control is None:
            self.assignments.pop(key, None)
        else:
            self.assignments = self.assignments | {key: control}
        self.steered.pop(key, None)
        items = [Assignment(channel=channel, number=number, control=control)
                 for (channel, number), control in sorted(self.assignments.items(), key=lambda item: item[0])]
        try:
            atomic_write(self.controllers_path, ASSIGNMENTS.dump_json(items, indent=2))
        except OSError as exc:
            self.window.fail(str(exc))

    # ------------------------------------------------------------- moving
    def steer(self, key, control, before, position):
        token = self.mix_gesture or self.hand  # a mouse that holds a control keeps its undo step
        try:
            handle = self.handle(control, token)
        except (KeyError, IndexError, AttributeError):
            handle = None
        if handle is None:
            self.window.statusBar().showMessage(f"{control.label}: not on this track")
            return
        read, write = handle
        fraction, value = self.steered.get(key, (None, None))
        present = read()
        if fraction is None or value != present:  # it was moved elsewhere
            fraction = present
        fraction = max(0, min(1, taken_over(fraction, before, position)))
        if self.mix_gesture is None:
            self.begin_mix_gesture(self.hand)
        self.hand_rest.start()
        self.steering = True
        try:
            write(fraction)
        except (EngineError, ValueError) as exc:
            self.window.statusBar().showMessage(str(exc))
        finally:
            self.steering = False
        self.steered[key] = fraction, read()

    def rest_hand(self):
        """The movements since the last rest are one undo step."""
        turned, self.turned_plugins = self.turned_plugins, {}
        for spec, loaded in turned.values():
            try:
                spec.state = loaded.read_state()
            except EngineError as exc:
                self.window.statusBar().showMessage(str(exc))
        self.end_mix_gesture(self.hand)

    def handle(self, control, token):
        """(read, write) in fractions of the way of a control, or None if this project does not have it."""
        if control.place in ("channel", "send"):
            return self.channel_handle(control, token)
        row = self.selection[0]
        track = self.track()
        if control.place == "instrument":
            if track is None or track.instrument is None:
                return None
            if control.device:
                plugin = track.played_plugin
                return (None if plugin is None or plugin.plugin_id != control.device
                        else self.hosted_handle(track, INSTRUMENT, control.name, token))
            if track.played_plugin is not None or not turnable(control.name):
                return None
            low, high = limits(track.instrument, control.name)
            curve = FIELDS[control.name][2]
            whole = Instrument.model_fields[control.name].annotation is int

            def write(fraction):
                value = from_fraction(fraction, low, high, curve)
                self.edit_instrument(row, {control.name: round(value) if whole else float(f"{value:.4g}")}, token)

            return lambda: to_fraction(getattr(track.instrument, control.name), low, high, curve), write
        target = ("track", row) if control.owner is None else control.owner
        if target[0] == "track" and track is None:
            return None
        index = next((index for index, effect in enumerate(self.effects_of(target)) if device_kind(effect) == control.device), None)
        if index is None:
            return None
        if self.effects_of(target)[index].plugin is not None and control.name != "mix":
            return self.hosted_handle(track, index, control.name, token)
        scale = ControlScale(self.effects_of(target)[index], control.name)

        def shown():
            return self.shown_effect(target, index, self.effects_of(target)[index])

        return (lambda: scale.fraction(shown().parameter(control.name)),
                lambda fraction: self.set_effect(target, index, shown().with_parameters({control.name: scale.value(fraction)}), token))

    def channel_handle(self, control, token):
        target = kind, key = control.owner
        track = self.model.tracks[key if kind == "track" else key[0]] if kind in ("track", "drum") else None
        if control.place == "send":
            level = track.reverb_send if control.name == "hall" else track.sends.get(control.name, 0)
            if not level:
                return None  # a send at zero would vanish from its slot
            return (lambda: to_fraction(track.reverb_send if control.name == "hall" else track.sends[control.name], 0, 1, "cubic"),
                    lambda fraction: self.set_send_level(key, control.name, max(0.001, from_fraction(fraction, 0, 1, "cubic")), token))
        volume = control.name == "gain_db"

        def value():
            if kind == "track":
                return self.shown_value(track, "volume" if volume else "pan")
            if kind == "drum":
                return getattr(self.drum(key), control.name)
            return {"master": lambda: self.model.master_db, "hall": lambda: self.model.reverb_return_db,
                    "vca": lambda: self.vca(key).gain_db, "bus": lambda: self.bus(key).gain_db}[kind]()

        if volume:
            return (lambda: fader_position(value()),
                    lambda fraction: self.set_channel_value(target, "gain_db", round(fader_db(fraction), 1), token))
        return (lambda: to_fraction(value(), -1, 1, "linear"),
                lambda fraction: self.set_channel_value(target, control.name, round(from_fraction(fraction, -1, 1, "linear"), 3), token))

    def hosted_handle(self, track, slot, name, token):
        """A control of a plug-in of another maker. The plug-in itself keeps its position."""
        spec = track.plugin_instrument if slot == INSTRUMENT else track.effects[slot].plugin
        loaded = None if self.project_sound.plugins_busy else self.running_plugin(spec)
        if loaded is None or name not in loaded.numbers:
            return None
        number = loaded.numbers[name]

        def write(fraction):
            if hosted_control(device(track, slot), name) is None:
                self.remember_control(spec, name, loaded.control(number, loaded.turn(number))[1])
            written = self.write_automation(track, (slot, name), fraction)
            value = loaded.turn(number, fraction)
            if not written:
                spec.controls[name] = loaded.control(number, value)[1]
                self.turned_plugins[loaded.key] = spec, loaded

        return lambda: loaded.turn(number), write


class ControllersWindow(QDialog):
    """Stays open beside the project: move a control on screen, turn a knob on the keyboard, and both belong together."""

    def __init__(self, view):
        super().__init__(view.window)
        self.view, self.key, self.control = view, None, None
        self.setWindowTitle("MIDI Controllers")
        self.resize(520, 380)
        layout = QVBoxLayout(self)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(36)
        layout.addWidget(self.status)
        self.list = QTreeWidget()
        self.list.setHeaderLabels(("Controller", "Moves"))
        self.list.setRootIsDecorated(False)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.remove = QPushButton("Remove")
        self.remove.clicked.connect(self.remove_selected)
        self.list.itemSelectionChanged.connect(lambda: self.remove.setEnabled(bool(self.list.selectedItems())))
        devices, close = QPushButton("MIDI Devices…"), QPushButton("Close")
        devices.clicked.connect(self.choose_device)
        close.clicked.connect(self.close)
        for button in (self.remove, devices, None, close):
            if button is None:
                row.addStretch()
                continue
            button.setAutoDefault(False)
            row.addWidget(button)
        layout.addLayout(row)
        self.fill()
        self.explain()

    @staticmethod
    def name(key):
        return f"CC {key[1]}  ·  Channel {key[0] + 1}"

    def fill(self):
        self.list.clear()
        for key, control in sorted(self.view.assignments.items(), key=lambda item: item[0]):
            item = QTreeWidgetItem(self.list, (self.name(key), control.label))
            item.key = key
        self.remove.setEnabled(False)

    def explain(self, done=""):
        if self.control is not None:
            text = f"{self.control.label} is chosen. Now turn a knob or move a fader on your MIDI keyboard."
        elif self.key is not None:
            text = f"{self.name(self.key)} is chosen. Now move a control on screen."
        else:
            text = done + "Move a control on screen, then turn a knob on your MIDI keyboard."
        if self.view.midi_input is None:
            text += "\nNo MIDI keyboard is connected. Choose one under MIDI Devices."
        self.status.setText(text)

    def touched(self, control):
        if control != self.control:
            self.control = control
            self.join()

    def turned(self, key):
        """True while the movement belongs to the choice and must not move anything."""
        if self.control is None and key in self.view.assignments:
            return False
        if key != self.key:
            self.key = key
            self.join()
        return True

    def join(self):
        done = ""
        if self.key is not None and self.control is not None:
            self.view.store_assignment(self.key, self.control)
            done = f"{self.name(self.key)} now moves {self.control.label}.\n"
            self.key = self.control = None
            self.fill()
        self.explain(done)

    def remove_selected(self):
        for item in self.list.selectedItems():
            self.view.store_assignment(item.key, None)
        self.fill()

    def choose_device(self):
        self.view.window.configure_midi()
        self.explain()

    def done(self, result):
        self.view.controllers_window = None
        super().done(result)
        self.deleteLater()
