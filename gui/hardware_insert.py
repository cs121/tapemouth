"""The window of the insert that sends a track to a device outside the computer."""

from functools import partial

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from audio.engine_process import shared
from gui.chrome import clear
from gui.effect_body import EffectBody


def channel_name(names, left, mono):
    """What a channel or pair is called. The driver's names may be missing while the device is closed."""
    number = f"{left + 1}" if mono else f"{left + 1}–{left + 2}"
    known = [name for name in names[left:left + (1 if mono else 2)] if name]
    return f"{number}  ·  {' / '.join(known)}" if known else number


class HardwareBody(EffectBody):
    """Chooses the channels and measures how long the way out and back takes."""

    def __init__(self, effect, window=None):
        self.window_ = window
        self.boxes = {}
        super().__init__(effect)

    @staticmethod
    def rows(effect):
        return [[("Level", ["send_db", "return_db"]), ("", ["mono_path", "mix"])]]

    def build(self, effect):
        super().build(effect)
        side = clear(QWidget())
        form = QFormLayout(side)
        form.setContentsMargins(4, 6, 10, 6)
        for field, label in (("send_output", "Send to"), ("return_input", "Return from")):
            box = self.boxes[field] = QComboBox()
            box.setMinimumWidth(220)
            box.setAccessibleName(label)
            box.currentIndexChanged.connect(partial(self.choose, field))
            form.addRow(label, box)
        line = QHBoxLayout()
        self.way = QLabel()
        self.measure_button = QPushButton("Measure")
        self.measure_button.setToolTip("Sends a click through the device and sets the delay that the other tracks wait")
        self.measure_button.clicked.connect(self.measure)
        line.addWidget(self.way, 1)
        line.addWidget(self.measure_button)
        form.addRow("Round trip", line)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        form.addRow(self.note)
        self.row.insertWidget(0, side, 0, Qt.AlignmentFlag.AlignTop)
        self.show_model(effect)

    def choose(self, field, _):
        value = self.boxes[field].currentData()
        if value is not None:
            self.pressed.emit()
            self.edited.emit({field: value})
            self.released.emit()

    def show_model(self, effect):
        super().show_model(effect)
        if not self.boxes:
            return
        self.effect = effect
        settings = self.window_.preview.settings if self.window_ is not None else None
        device = shared().device or {}
        main = {settings.first_output, settings.first_output + 1} if settings is not None else {0, 1}
        step = 1 if effect.mono_path else 2
        for field, names, taken in (("send_output", device.get("channels", []), main), ("return_input", device.get("inputs", []), set())):
            box, value = self.boxes[field], getattr(effect, field)
            choices = sorted({left for left in range(0, len(names) - step + 1, step) if left not in taken} | {value})
            with QSignalBlocker(box):
                box.clear()
                for left in choices:
                    box.addItem(channel_name(names, left, effect.mono_path), left)
                box.setCurrentIndex(box.findData(value))
        rate = device.get("rate", 48000)
        self.way.setText(f"{effect.round_trip} samples  ·  {1000 * effect.round_trip / rate:.1f} ms" if effect.round_trip else "Not measured")
        ready = settings is not None and bool(settings.hardware_input)
        self.measure_button.setEnabled(ready)
        if not ready:
            self.note.setText("Choose the input under Hardware inserts in Settings → Audio. Until then the sound passes unchanged.")
        elif effect.send_output in main:
            self.note.setText("The mix already uses this output. Choose another one.")
        elif device.get("channels") and effect.send_output + step > len(device["channels"]):
            self.note.setText("This audio device has no such output. The sound passes unchanged.")
        else:
            self.note.setText("Measure again after changing the buffer or the sample rate. An export needs the return "
                              "recorded on a track first.")

    def measure(self):
        self.window_.stop()
        try:
            way = self.window_.preview.measure_way(self.effect.send_output, self.effect.return_input)
        except (OSError, ValueError) as exc:
            self.window_.fail(str(exc))
            return
        self.pressed.emit()
        self.edited.emit({"round_trip": way})
        self.released.emit()
