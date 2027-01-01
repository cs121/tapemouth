from typing import Annotated, Literal, get_args, get_origin

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QSpinBox, QWidget,
)


from gui.drone_rhythm_panel import DroneRhythmPanel
from gui.list_editor import ListEditor
from models.processing import REAL_TIME_ONLY
from models.layer import DroneRhythms
from models.preset import SoundSpecification


ACRONYMS = {"db": "dB", "fm": "FM", "lfo": "LFO", "bpm": "BPM", "id": "ID", "hz": "Hz", "wav": "WAV", "ms": "ms",
            "midi": "MIDI", "lufs": "LUFS", "eq": "EQ", "adsr": "ADSR"}
# Units come from the field description where it names one, otherwise from unambiguous field names.
DESCRIPTION_UNITS = (("semitone", " st"), ("cents", " ct"), ("in hz", " Hz"), ("hz", " Hz"),
                     ("in seconds", " s"), ("seconds", " s"))
NAME_UNITS = {
    "gain_db": " dB", "master_db": " dB", "reduction_db": " dB", "lufs_target": " LUFS",
    "cutoff": " Hz", "frequency": " Hz", "edge_hz": " Hz", "sample_rate": " Hz",
    "modulation_rate": " Hz", "lfo_rate": " Hz", "call_lfo_rate": " Hz",
    "attack": " s", "decay": " s", "release": " s", "hold": " s", "offset": " s", "duration": " s",
    "fade_in": " s", "fade_out": " s", "grain_size": " s", "decay_seconds": " s", "tail_seconds": " s",
    "event_length": " s", "call_length": " s", "pitch": " st", "detune": " ct", "bpm": " BPM",
}


def field_label(key):
    # the unit is shown in the field itself, so "gain_db" reads "Gain" and "tail_seconds" reads "Tail"
    parts = key.split("_")
    if len(parts) > 1 and parts[-1] in ("db", "hz", "seconds"):
        parts = parts[:-1]
    words = [ACRONYMS.get(word, word) for word in parts]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def field_unit(key, description=None):
    text = (description or "").casefold()
    for word, suffix in DESCRIPTION_UNITS:
        if word in text:
            return suffix
    return NAME_UNITS.get(key, "")


class NumberBox(QDoubleSpinBox):
    """Keeps full precision but only shows the digits that matter (0.008 instead of 0,008000)."""

    def textFromValue(self, value):
        text = self.locale().toString(float(value), "f", self.decimals())
        point = self.locale().decimalPoint()
        if point in text:
            text = text.rstrip("0").rstrip(point)
        return text


class ParameterPanel(QWidget):
    changed = Signal()

    def __init__(self, model, excluded=()):
        super().__init__()
        layout = QFormLayout(self)
        layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        layout.setContentsMargins(10, 8, 12, 10)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(5)
        self.fields = {}
        schema = type(model).model_json_schema()["properties"]
        for key, field in type(model).model_fields.items():
            if key in excluded:
                continue
            if key == "elevenlabs" and getattr(model, "generator_type", None) != "elevenlabs":
                continue
            value = getattr(model, key)
            label = field_label(key)
            if isinstance(value, DroneRhythms):
                widget = DroneRhythmPanel(value)
                layout.insertRow(0, widget)
                self.fields[key] = widget.values
                for control in widget.findChildren(QSpinBox):
                    control.valueChanged.connect(self.changed)
                continue
            if key == "generated_source":
                source = value.generator.replace("-", " ").title() if value else "Library sample" if (
                    model.sample_id or model.sample_pool) else "Synthesized pad"
                widget = QLabel(source)
                widget.setToolTip("Change the source in the Samples menu.")
                layout.insertRow(0, "Source", widget)
                self.fields[key] = lambda value=value: value
                if value is not None:
                    seed = QDoubleSpinBox()
                    seed.setDecimals(0)
                    seed.setRange(0, 2**32 - 1)
                    seed.setValue(value.seed)
                    seed.setAccessibleName("Source seed")
                    layout.insertRow(1, "Source seed", seed)
                    seed.valueChanged.connect(self.changed)
                    self.fields[key] = lambda value=value, seed=seed: value.model_dump() | {"seed": int(seed.value())}
                continue
            if hasattr(value, "model_dump"):
                heading = QLabel(label.upper())
                heading.setProperty("heading", True)
                layout.addRow(heading)
                nested = ParameterPanel(value)
                nested.layout().setContentsMargins(0, 2, 0, 4)
                layout.addRow(nested)
                getter = nested.values
                widget = nested
            elif isinstance(value, list):
                item_type = get_args(field.annotation)[0]
                if get_origin(item_type) is Annotated:
                    item_type = get_args(item_type)[0]
                if item_type is str:
                    widget = QPlainTextEdit("\n".join(value))
                    widget.setMaximumHeight(80)
                    widget.setPlaceholderText("One sample ID per line" if key == "sample_pool" else "One parameter path per line")
                    getter = lambda widget=widget: [line.strip() for line in widget.toPlainText().splitlines()
                                                     if line.strip()]
                elif item_type is float:
                    widget = QPlainTextEdit("\n".join(f"{number:g}" for number in value))
                    widget.setMaximumHeight(80)
                    widget.setPlaceholderText("One number per line")
                    getter = lambda widget=widget: [float(line) for line in widget.toPlainText().splitlines()
                                                     if line.strip()]
                else:
                    widget = ListEditor(value, item_type, schema[key].get("minItems", 0),
                                        schema[key].get("maxItems", 64))
                    getter = widget.values
            elif key == "prompt":
                widget = QPlainTextEdit(value)
                widget.setMaximumHeight(110)
                widget.setPlaceholderText("Describe the sound, its timing and acoustic character")
                getter = widget.toPlainText
            elif isinstance(value, bool):
                widget = QCheckBox()
                widget.setChecked(value)
                getter = widget.isChecked
            elif get_origin(field.annotation) is Literal:
                widget = QComboBox()
                for choice in (choice for choice in get_args(field.annotation) if choice not in REAL_TIME_ONLY):
                    widget.addItem(str(choice), choice)
                widget.setCurrentIndex(widget.findData(value))
                getter = widget.currentData
            elif isinstance(value, (float, int)) and schema[key].get("exclusiveMaximum", 0) <= 2**31:
                if field.annotation is int:
                    widget = QSpinBox()
                    widget.setRange(int(schema[key].get("minimum", 0)), int(schema[key].get("maximum", 2**31 - 1)))
                else:
                    widget = NumberBox()
                    widget.setDecimals(6)
                    maximum = schema[key].get("maximum", schema[key].get("exclusiveMaximum", 1e6))
                    if key == "duration" and isinstance(model, SoundSpecification):
                        maximum = model.duration_limit
                    widget.setRange(schema[key].get("minimum", schema[key].get("exclusiveMinimum", -1e6)), maximum)
                    widget.setSingleStep(0.01 if abs(value) < 1 else 1)
                widget.setSuffix(field_unit(key, field.description))
                widget.setAlignment(Qt.AlignmentFlag.AlignRight)
                widget.setMinimumWidth(96)
                widget.setValue(value)
                getter = widget.value
            else:
                widget = QLineEdit(str(value))
                if key in ("sample_id", "generator_type"):
                    widget.setReadOnly(True)
                    widget.setCursorPosition(0)
                getter = widget.text
            if field.description:
                widget.setToolTip(field.description)
            if not isinstance(widget, ParameterPanel):
                layout.addRow(label, widget)
            self.fields[key] = getter
            for control_type, signal in (
                (ParameterPanel, "changed"), (ListEditor, "changed"), (QCheckBox, "toggled"),
                (QComboBox, "currentIndexChanged"), (QDoubleSpinBox, "valueChanged"),
                (QSpinBox, "valueChanged"), (QLineEdit, "textChanged"), (QPlainTextEdit, "textChanged"),
            ):
                if isinstance(widget, control_type):
                    getattr(widget, signal).connect(self.changed)
                    break

    def values(self):
        return {key: getter() for key, getter in self.fields.items()}



