"""Knob rows generated from the fields of a pydantic model, shared by plug-in windows and Smart Controls."""

from functools import partial
from typing import Literal, get_args, get_origin

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from audio.engine_effects import DECAY
from gui.chrome import clear
from gui.controls import LabelledKnob
from models.processing import RACK_MACROS


def percent(value):
    return f"{value * 100:.0f} %"


def signed_percent(value):
    return f"{value * 100:+.0f} %"


def hertz(value):
    return f"{value / 1000:.2f} kHz" if value >= 1000 else f"{value:.0f} Hz"


def rate_text(value):
    return f"{value:.2f} Hz"


def seconds(value):
    return f"{value * 1000:.0f} ms" if value < 1 else f"{value:.2f} s"


def decibels(value):
    return f"{value:+.1f} dB"


def semitones(value):
    return f"{value:+.2f} st" if value % 1 else f"{value:+.0f} st"


def milliseconds(value):
    return f"{value:.1f} ms" if value < 100 else f"{value:.0f} ms"


def pan_text(value):
    return "C" if abs(value) < 0.005 else f"{'L' if value < 0 else 'R'} {abs(value) * 64:.0f}"


# field: (label, value text, response curve)
FIELDS = {
    "mix": ("Mix", percent, "linear"), "amount": ("Amount", percent, "linear"), "rate": ("Rate", rate_text, "log"),
    "frequency": ("Frequency", hertz, "log"), "time": ("Time", seconds, "log"), "tone": ("Tone", percent, "linear"),
    "motion": ("Motion", percent, "linear"), "threshold": ("Threshold", decibels, "linear"),
    "ratio": ("Ratio", lambda value: f"{value:.1f} : 1", "log"), "knee": ("Knee", lambda value: f"{value:.1f} dB", "linear"),
    "attack_ms": ("Attack", milliseconds, "log"), "release_ms": ("Release", milliseconds, "log"),
    "makeup_db": ("Gain", decibels, "linear"), "pan": ("Balance", pan_text, "linear"),
    "semitones": ("Pitch", semitones, "linear"), "phase_invert": ("Phase Invert", None, None),
    "oversample": ("Oversampling", None, None), "room_part": ("Response", None, None),
    "detector_hz": ("Low Cut", hertz, "log"), "predelay_ms": ("Pre-Delay", milliseconds, "linear"),
    "size": ("Size", percent, "linear"), "damping": ("Damping", percent, "linear"), "low_cut": ("Low Cut", hertz, "log"),
    "high_cut": ("High Cut", hertz, "log"), "time_right": ("Right Time", seconds, "log"), "sync": ("Left Note", None, None),
    "sync_right": ("Right Note", None, None), "ping_pong": ("Ping-Pong", None, None), "low_db": ("Low Gain", decibels, "linear"),
    "mid_db": ("Mid Gain", decibels, "linear"), "high_db": ("High Gain", decibels, "linear"), "low_hz": ("Low Freq", hertz, "log"),
    "mid_hz": ("Mid Freq", hertz, "log"), "high_hz": ("High Freq", hertz, "log"), "low_split": ("Low / Low Mid", hertz, "log"),
    "mid_split": ("Low / High Mid", hertz, "log"), "high_split": ("High Mid / High", hertz, "log"),
    "low_threshold": ("Low Threshold", decibels, "linear"), "low_mid_threshold": ("Low Mid Thr.", decibels, "linear"),
    "high_mid_threshold": ("High Mid Thr.", decibels, "linear"), "high_threshold": ("High Threshold", decibels, "linear"),
    "low_mid_db": ("Low Mid Gain", decibels, "linear"), "high_mid_db": ("High Mid Gain", decibels, "linear"),
    "punch": ("Attack", signed_percent, "linear"), "emphasis": ("Resonance", percent, "linear"),
    "sweep": ("Envelope", signed_percent, "linear"), "speaker": ("Cabinet", None, None),
    "send_db": ("Send", decibels, "linear"), "return_db": ("Return", decibels, "linear"), "send_output": ("Send to", None, None),
    "return_input": ("Return from", None, None), "mono_path": ("Mono", None, None),
    "round_trip": ("Round Trip", lambda value: f"{value} smp", "linear"),
    "true_peak": ("True Peak", None, None),
    # MIDI effects
    "arp_rate": ("Rate", None, None), "arp_order": ("Order", None, None), "octaves": ("Octaves", str, "linear"),
    "gate": ("Note Length", percent, "linear"), "chord": ("Chord", None, None), "shift": ("Transpose", semitones, "linear"),
    "velocity_offset": ("Velocity", lambda value: f"{value:+d}", "linear"), "velocity_random": ("Random", str, "linear"),
    "scale": ("Scale", None, None), "tonic": ("Key", None, None), "repeats": ("Repeats", str, "linear"),
    "echo_velocity": ("Velocity Ramp", percent, "linear"), "echo_shift": ("Transpose", semitones, "linear"),
    "pitch_random": ("Range", semitones, "linear"),
    # instruments
    "volume_db": ("Volume", decibels, "linear"), "osc1": ("Oscillator 1", None, None),
    "osc2": ("Oscillator 2", None, None), "osc_mix": ("Osc Mix", percent, "linear"),
    "osc2_pitch": ("Osc 2 Pitch", semitones, "linear"), "detune": ("Detune", lambda value: f"{value:.1f} ct", "linear"),
    "voices": ("Voices", str, "linear"), "width": ("Width", percent, "linear"), "sub": ("Sub", percent, "linear"),
    "noise": ("Noise", percent, "linear"), "fm": ("FM", lambda value: f"{value:.2f}", "linear"),
    "fm_ratio": ("FM Ratio", lambda value: f"{value:.2f}", "log"), "fm_decay": ("FM Decay", seconds, "log"),
    "cutoff": ("Cutoff", hertz, "log"), "resonance": ("Resonance", lambda value: f"{value:.2f}", "log"),
    "env_amount": ("Env Depth", lambda value: f"{value:+.1f} oct", "linear"), "filter_decay": ("Env Decay", seconds, "log"),
    "vibrato": ("Vibrato", percent, "linear"), "vibrato_rate": ("Vib Rate", rate_text, "log"),
    "drive": ("Drive", percent, "linear"), "attack": ("Attack", seconds, "cubic"), "decay": ("Decay", seconds, "log"),
    "sustain": ("Sustain", percent, "linear"), "release": ("Release", seconds, "log"),
    "table1": ("Wavetable", None, None), "shape1": ("Osc 1 Shape", percent, "linear"), "shape2": ("Osc 2 Shape", percent, "linear"),
    "warp1": ("Osc 1 Warp", percent, "linear"), "warp2": ("Osc 2 Warp", percent, "linear"), "warp_mode1": ("Warp Mode", None, None),
    "warp_mode2": ("Warp Mode", None, None), "filter1": ("Type", None, None), "filter2": ("Type", None, None),
    "cutoff2": ("Cutoff", hertz, "log"), "resonance2": ("Resonance", lambda value: f"{value:.2f}", "log"),
    "parallel": ("Side by Side", None, None), "key_track": ("Key Follow", percent, "linear"),
    "velocity_track": ("Velocity", lambda value: f"{value:.1f} oct", "linear"), "filter_attack": ("Attack", seconds, "cubic"),
    "filter_sustain": ("Sustain", percent, "linear"), "filter_release": ("Release", seconds, "log"),
    "lfo1_shape": ("Shape", None, None), "lfo1_rate": ("Rate", rate_text, "log"), "lfo1_sync": ("Sync (Beats)", None, None),
    "lfo1_fade": ("Fade In", seconds, "cubic"), "lfo2_shape": ("Shape", None, None), "lfo2_rate": ("Rate", rate_text, "log"),
    "lfo2_sync": ("Sync (Beats)", None, None), "lfo2_fade": ("Fade In", seconds, "cubic"), "mode": ("Play Mode", None, None),
    "glide": ("Glide", seconds, "cubic"), "layer": ("Synth Level", percent, "linear"), "articulation": ("Articulation", None, None),
    "low": ("Lowest Key", None, "linear"), "high": ("Highest Key", None, "linear"), "low_velocity": ("From", str, "linear"),
    "high_velocity": ("To", str, "linear"), "loop": ("Loop", None, None),
    "morph": ("Morph", percent, "linear"), "root": ("Root Key", None, "linear"), "one_shot": ("One Shot", None, None),
    "grains": ("Granular", None, None), "grain_size": ("Grain Size", seconds, "log"), "grain_spray": ("Spray", percent, "linear"),
    "grain_speed": ("Travel", lambda value: f"{value:+.2f} ×", "linear"), "kit": ("Kit", None, None),
    "gain_db": ("Gain", decibels, "linear"), "damp": ("Damping", percent, "linear"),
    "tune": ("Tune", semitones, "linear"), "kit_decay": ("Decay", lambda value: f"{value * 100:.0f} %", "linear"),
}
BIPOLAR = {"makeup_db", "gain_db", "pan", "grain_speed", "semitones", "osc2_pitch", "env_amount", "tune", "shift", "velocity_offset", "echo_shift",
           "low_db", "mid_db", "high_db", "low_mid_db", "high_mid_db", "punch", "sweep", "send_db", "return_db"}
LABELS = {  # where a control means something else than usual
    "limiter": {"makeup_db": "Input Gain", "threshold": "Ceiling"}, "delay": {"amount": "Feedback"},
    "filtered_delay": {"amount": "Feedback"}, "reverb": {"time": "Decay"},
    "stereo_delay": {"time": "Left Time", "amount": "Feedback", "motion": "Wow & Flutter"},
    "de_esser": {"amount": "Range"}, "auto_filter": {"motion": "Depth"},
    "amp": {"amount": "Gain", "low_db": "Bass", "mid_db": "Middle", "high_db": "Treble", "makeup_db": "Output"},
    "sampler": {"shape1": "Place"},
    "rotary": {"motion": "Speed", "amount": "Depth", "tone": "Drum / Horn"},
}


def field_label(model, name):
    kind = getattr(model, "kind", None)
    if name in ("amount", "tone", "motion") and kind in RACK_MACROS:
        return RACK_MACROS[kind][("amount", "tone", "motion").index(name)]
    if kind == "material_resonator" and name in ("amount", "tone", "motion"):
        return {"amount": "Material", "tone": "Damping", "motion": "Size"}[name]
    return LABELS.get(kind, {}).get(name, FIELDS[name][0])


def field_text(model, name):
    """The function that writes a value with its unit."""
    kind = getattr(model, "kind", None)
    if kind == "reverb" and name == "time":
        return lambda value: seconds(DECAY * value)
    if kind == "transient" and name == "sustain":
        return signed_percent
    return FIELDS[name][1]


def limits(model, name):
    low = high = None
    for item in type(model).model_fields[name].metadata:
        low = getattr(item, "ge", low)
        high = getattr(item, "le", high)
    return low, high


class ModelKnobs(QFrame):
    """One titled group of controls for some fields of a model. `edited` carries {field: value}."""

    edited = Signal(object)
    pressed = Signal()
    released = Signal()

    def __init__(self, title, model, fields, *, size=42, color=None, texts=None, integers=(), choices=None):
        super().__init__()
        self.setObjectName("KnobGroup")
        self.setProperty("clear", True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        if title:
            name = QLabel(title.upper())
            name.setProperty("knobGroup", True)
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(name)
        row = QHBoxLayout()
        row.setSpacing(4)
        layout.addLayout(row)
        layout.addStretch()
        self.controls = {}
        for field in fields:
            curve = FIELDS[field][2]
            text = (texts or {}).get(field) or field_text(model, field)
            annotation = type(model).model_fields[field].annotation
            label, value = field_label(model, field), getattr(model, field)
            names = (choices or {}).get(field)
            if names or isinstance(value, bool) or get_origin(annotation) is Literal:
                row.addWidget(self.choice(field, label, annotation, value, names), 0, Qt.AlignmentFlag.AlignTop)
                continue
            low, high = limits(model, field)
            options = {"color": color} if color else {}
            control = LabelledKnob(label, low, high, type(model).model_fields[field].default, text or str, size=size,
                                   curve=curve, bipolar=field in BIPOLAR or low == -1, integer=annotation is int or field in integers, **options)
            control.show_value(value)
            control.knob.pressed.connect(self.pressed)
            control.knob.released.connect(self.released)
            control.knob.changed.connect(lambda value, field=field: self.edited.emit({field: value}))
            row.addWidget(control)
            self.controls[field] = control

    def offer_assignment(self, assign):
        """`assign` receives the field whose knob was chosen in its context menu."""
        for field, control in self.controls.items():
            if isinstance(control, LabelledKnob):
                control.knob.assign = partial(assign, field)

    def choice(self, field, label, annotation, value, names=None):
        box = clear(QWidget())
        column = QVBoxLayout(box)
        column.setContentsMargins(2, 0, 2, 0)
        column.setSpacing(6)
        name = QLabel(label)
        name.setProperty("knob", True)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(name)
        if isinstance(value, bool):
            control = QCheckBox()
            control.setChecked(value)
            control.toggled.connect(lambda state: self.edited.emit({field: state}))
            column.addWidget(control, 0, Qt.AlignmentFlag.AlignHCenter)
        else:
            control = QComboBox()
            for option, text in enumerate(names) if names else ((option, option) for option in get_args(annotation)):
                control.addItem(f"{text}×" if field == "oversample" else text if names else str(text).replace("_", " ").title(), option)
            control.setCurrentIndex(control.findData(value))
            control.currentIndexChanged.connect(lambda _: self.edited.emit({field: control.currentData()}))
            column.addWidget(control)
        control.setAccessibleName(label)
        self.controls[field] = control
        return box

    def show_model(self, model):
        for field, control in self.controls.items():
            value = getattr(model, field)
            if isinstance(control, LabelledKnob):
                if control.knob.grip is None:
                    control.show_value(value)
                continue
            with QSignalBlocker(control):
                if isinstance(control, QCheckBox):
                    control.setChecked(value)
                else:
                    control.setCurrentIndex(control.findData(value))
