"""MIDI Learn: maps hardware MIDI CC messages to mixer strips, Smart Controls and transport actions."""

import json

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QMenu

from gui.controls import fader_db, from_fraction
from gui.knob_panel import FIELDS, limits
from models.arrangement import BUSES, MAX_VCAS
from services.storage import atomic_write


def normalize_target(target):
    """Convert nested lists/tuples to immutable tuples for equality and hashing."""
    if isinstance(target, (list, tuple)):
        return tuple(normalize_target(item) for item in target)
    return target


def serialize_target(target):
    """Convert nested tuples to JSON-serializable lists."""
    if isinstance(target, (list, tuple)):
        return [serialize_target(item) for item in target]
    return target


class MidiLearnController(QObject):
    """Persistent MIDI CC learn/mapping controller for the Tracks workspace."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.path = view.window.workstation.root / "midi-learn.json"
        self.mappings = {}
        self.learning = None
        self.learning_label = ""
        self.button_high = {}
        self._gesture_token = object()
        self._gesture_timer = QTimer(self)
        self._gesture_timer.setSingleShot(True)
        self._gesture_timer.setInterval(350)
        self._gesture_timer.timeout.connect(self._end_gesture)
        self._filter_installed = False
        self.load()

    def load(self):
        self.mappings.clear()
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        entries = data.get("mappings", [])
        if not isinstance(entries, list):
            return
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                channel = int(entry["channel"])
                cc = int(entry["cc"])
                target = normalize_target(entry["target"])
            except (KeyError, TypeError, ValueError):
                continue
            if 0 <= channel <= 15 and 0 <= cc <= 127 and isinstance(target, tuple) and target:
                self.mappings[(channel, cc)] = target

    def save(self):
        payload = {
            "mappings": [
                {"channel": channel, "cc": cc, "target": serialize_target(target)}
                for (channel, cc), target in sorted(self.mappings.items())
            ]
        }
        try:
            atomic_write(self.path, json.dumps(payload, indent=2).encode("utf-8"))
        except OSError as exc:
            self.view.window.fail(str(exc))

    def binding_for(self, target):
        normalized = normalize_target(target)
        for source, bound in self.mappings.items():
            if bound == normalized:
                return source
        return None

    def begin_learn(self, target, label=""):
        self.learning = normalize_target(target)
        self.learning_label = label or ""
        if not self._filter_installed:
            self.view.window.installEventFilter(self)
            self._filter_installed = True
        name = self.learning_label or "parameter"
        self.view.window.statusBar().showMessage(f"MIDI Learn: move a MIDI control for {name} (Esc to cancel)")

    def cancel_learn(self, silent=False):
        was_learning = self.learning is not None
        self.learning = None
        self.learning_label = ""
        if self._filter_installed:
            self.view.window.removeEventFilter(self)
            self._filter_installed = False
        if was_learning and not silent:
            self.view.window.statusBar().showMessage("MIDI Learn cancelled")

    def eventFilter(self, obj, event):
        if self.learning is not None and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.cancel_learn()
            return True
        return super().eventFilter(obj, event)

    def assign(self, channel, cc, target, label=""):
        normalized = normalize_target(target)
        source = (int(channel), int(cc))
        for existing, bound in list(self.mappings.items()):
            if bound == normalized:
                del self.mappings[existing]
        self.mappings[source] = normalized
        self.save()
        self.cancel_learn(silent=True)
        display = label or normalized
        self.view.window.statusBar().showMessage(f"MIDI Learn: Ch {source[0] + 1} · CC {source[1]} → {display}")

    def clear_target(self, target):
        normalized = normalize_target(target)
        removed = [source for source, bound in self.mappings.items() if bound == normalized]
        for source in removed:
            del self.mappings[source]
        if removed:
            self.save()
            self.view.window.statusBar().showMessage("Cleared MIDI mapping")

    def clear_all(self):
        if not self.mappings:
            self.view.window.statusBar().showMessage("No MIDI mappings to clear")
            return
        self.mappings.clear()
        self.save()
        self.view.window.statusBar().showMessage("Cleared all MIDI mappings")

    def _begin_gesture(self):
        if self.view.mix_gesture is None:
            self.view.begin_mix_gesture(self._gesture_token)
        if self.view.mix_gesture is self._gesture_token:
            self._gesture_timer.start()

    def _end_gesture(self):
        self._gesture_timer.stop()
        if self.view.mix_gesture is self._gesture_token:
            self.view.end_mix_gesture(self._gesture_token)

    def _rising_edge(self, source, value):
        high = value >= 0.5
        prev = self.button_high.get(source, False)
        self.button_high[source] = high
        return high and not prev

    def handle_cc(self, channel, cc, value):
        value = max(0.0, min(1.0, float(value)))
        source = (int(channel), int(cc))
        if self.learning is not None:
            self.button_high[source] = value >= 0.5
            self.assign(source[0], source[1], self.learning, self.learning_label)
            return
        target = self.mappings.get(source)
        if target is None:
            return
        self.apply_target(source, target, value)

    def apply_target(self, source, target, value):
        if not target:
            return
        domain = target[0]
        if domain == "channel" and len(target) == 4:
            self._apply_channel(source, target[1], target[2], target[3], value)
        elif domain == "smart" and len(target) == 4:
            self._apply_smart(target[1], target[2], target[3], value)
        elif domain == "transport" and len(target) == 2:
            self._apply_transport(source, target[1], value)

    def _apply_channel(self, source, kind, key, field, value):
        view = self.view
        tracks = view.model.tracks
        if kind == "track":
            if not isinstance(key, int) or not 0 <= key < len(tracks):
                return
        elif kind == "drum":
            if not (isinstance(key, tuple) and len(key) == 2 and isinstance(key[0], int) and 0 <= key[0] < len(tracks)):
                return
        elif kind == "bus":
            if key not in BUSES:
                return
        elif kind == "vca":
            if not isinstance(key, int) or not 1 <= key <= MAX_VCAS:
                return
        elif kind not in ("master", "hall"):
            return

        if field == "gain_db":
            self._begin_gesture()
            db = round(fader_db(value), 1)
            db = max(-60.0, min(6.0, db)) if kind == "master" else max(-80.0, min(12.0, db))
            view.set_channel_value((kind, key), "gain_db", db, self._gesture_token)
        elif field == "pan":
            if kind not in ("track", "drum"):
                return
            self._begin_gesture()
            pan = round(value * 2.0 - 1.0, 3)
            view.set_channel_value((kind, key), "pan", pan, self._gesture_token)
        elif field in ("mute", "solo"):
            if not self._rising_edge(source, value):
                return
            if kind == "track":
                view.toggle(key, field)
            elif kind == "drum":
                view.toggle_drum(key, field)
            elif kind == "bus" and field == "mute":
                view.set_bus(key, {"mute": not view.bus(key).mute})
            elif kind == "vca" and field == "mute":
                view.change(lambda: view.store_vca(key, {"mute": not view.vca(key).mute}), live=True)

    def _apply_smart(self, section, index, field, value):
        view = self.view
        row = view.selection[0]
        track = view.track()
        if track is None:
            return
        if section == "instrument":
            model = track.instrument
        elif section == "midi_fx":
            model = track.midi_fx[index] if isinstance(index, int) and 0 <= index < len(track.midi_fx) else None
        elif section == "effect":
            model = track.effects[index] if isinstance(index, int) and 0 <= index < len(track.effects) else None
        else:
            return
        if model is None or field not in type(model).model_fields or field not in FIELDS:
            return
        low, high = limits(model, field)
        curve = FIELDS[field][2] or "linear"
        if low is None or high is None:
            return
        mapped = from_fraction(value, low, high, curve)
        if type(model).model_fields[field].annotation is int:
            mapped = int(round(mapped))
        self._begin_gesture()
        if section == "instrument":
            view.edit_instrument(row, {field: mapped}, self._gesture_token)
        elif section == "midi_fx":
            view.edit_midi_fx(row, index, {field: mapped}, self._gesture_token)
        elif section == "effect":
            view.set_effect(("track", row), index, model.model_copy(update={field: mapped}), self._gesture_token)

    def _apply_transport(self, source, action, value):
        if not self._rising_edge(source, value):
            return
        view = self.view
        if action == "play":
            view.window.toggle_play()
        elif action == "stop":
            view.stop_or_rewind()
        elif action == "record":
            view.record()
        elif action == "cycle":
            view.toggle_cycle()


def attach_midi_learn(widget, view, target, label):
    """Attach a right-click MIDI Learn context menu to any Qt widget."""
    widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def show_menu(pos):
        controller = view.midi_learn
        normalized = normalize_target(target)
        menu = QMenu(widget)
        text = label() if callable(label) else label
        if controller.learning == normalized:
            menu.addAction("Cancel MIDI Learn", controller.cancel_learn)
        else:
            menu.addAction("MIDI Learn", lambda: controller.begin_learn(normalized, text))
        binding = controller.binding_for(normalized)
        if binding is not None:
            ch, cc = binding
            menu.addAction(f"Clear MIDI Mapping (Ch {ch + 1} · CC {cc})", lambda: controller.clear_target(normalized))
        else:
            menu.addAction("Clear MIDI Mapping").setEnabled(False)
        if controller.mappings:
            menu.addSeparator()
            menu.addAction("Clear All MIDI Mappings", controller.clear_all)
        menu.exec(widget.mapToGlobal(pos))

    widget.customContextMenuRequested.connect(show_menu)
