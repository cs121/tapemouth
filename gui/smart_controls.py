"""Smart Controls: the important parameters of the selected track's instrument and plug-ins as knobs."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from gui.chrome import caption, clear, local_bar, menu_button
from gui.controls import LabelledKnob
from gui.drum_designer import edit_drum_kit
from gui.instrument_window import InstrumentWindow
from gui.knob_panel import ModelKnobs, field_label
from gui.midi_learn import attach_midi_learn
from gui.plugins import effect_name, fill_plugin_menu
from models.instrument import note_name
from models.midi_fx import MIDI_FX_FIELDS, MIDI_FX_NAMES
from models.processing import shown_fields

ENVELOPE = ("Envelope", ("attack", "decay", "sustain", "release"))
FILTER = ("Filter", ("filter1", "cutoff", "resonance"))
INSTRUMENT_GROUPS = {
    "synth": (
        (("Oscillators", ("osc1", "shape1", "osc2", "shape2", "osc_mix", "voices", "detune")),
         ("Filter", ("cutoff", "resonance", "env_amount", "filter_decay")), ENVELOPE),
        (("Color", ("sub", "noise", "drive", "fm")), ("Voice", ("mode", "glide", "vibrato")), ("Output", ("volume_db",))),
    ),
    "sampler": ((("Sample", ("root", "one_shot")), ENVELOPE, ("Output", ("volume_db",))), ()),
    "map": ((FILTER, ENVELOPE, ("Output", ("volume_db",))), ()),
    "morph": ((("Morph", ("morph",)), FILTER, ENVELOPE, ("Output", ("volume_db",))), ()),
    "articulations": ((("Sample", ("articulation",)), FILTER, ENVELOPE, ("Output", ("volume_db",))), ()),
    "drums": ((("Drum Kit", ("kit", "tune", "kit_decay")), ("Output", ("volume_db",))), ()),
    "recorded": ((("Drum Kit", ("tune",)), ("Output", ("volume_db",))), ()),
}
GROUP_COLORS = {"Oscillators": "#4fb0e8", "Filter": "#e8a33d", "Envelope": "#57b85a", "Color": "#e2637f",
                "Voice": "#a678e2", "Output": "#d2d2d5", "Sample": "#4fb0e8", "Morph": "#a678e2", "Drum Kit": "#e8a33d"}


def instrument_kind(instrument):
    if instrument.kind == "sampler" and instrument.sample_map is not None:
        return "articulations" if instrument.sample_map.articulations else "morph" if instrument.morphs else "map"
    return "recorded" if instrument.recorded else instrument.kind


class SmartControls(QFrame):
    def __init__(self, view):
        super().__init__()
        self.setObjectName("SmartControls")
        self.view = view
        self.row = None
        self.structure = None
        self.instrument_groups = []
        self.midi_groups = []
        self.effect_groups = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.title = QLabel()
        self.title.setObjectName("PanelTitle")
        self.sample = QPushButton("Choose Sample…")
        self.sample.clicked.connect(lambda: view.choose_instrument_sample(self.row))
        self.kit = QPushButton("Edit Drum Kit…")
        self.kit.setToolTip("Play, tune and replace the drums of this kit")
        self.kit.clicked.connect(lambda: edit_drum_kit(view, self.row))
        self.window_button = QPushButton("Edit Instrument…")
        self.window_button.setToolTip("Every parameter of the instrument: oscillators, filters, envelopes, LFOs, modulation and samples")
        self.window_button.clicked.connect(self.open_window)
        self.editor = None
        layout.addWidget(local_bar(self.title, None, self.sample, self.window_button, self.kit, trailing=(
            menu_button("Add Effect", self.fill_effects),)))
        self.scroll = QScrollArea()
        self.scroll.setObjectName("SmartScroll")
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll, 1)

    def fill_effects(self, menu):
        if self.row is not None:
            target = "track", self.row
            fill_plugin_menu(menu, lambda kind: self.view.insert_effect(
                target, len(self.view.effects_of(target)), kind, show=False))

    def open_window(self):
        """The window follows the selected track until it is closed."""
        if self.editor is None:
            self.editor = InstrumentWindow(self.view)
        self.editor.show_track(self.row, self.view.model.tracks[self.row])
        self.editor.show()
        self.editor.raise_()

    def follow(self, row, track):
        if self.editor is not None and self.editor.isVisible():
            self.editor.show_track(row, track)

    def show_track(self, row, track):
        self.row = row if track is not None else None
        plugin = track.plugin_instrument if track and track.plugin_instrument and track.plugin_instrument.enabled else None
        structure = None if track is None else (
            row, track.kind, instrument_kind(track.instrument) if track.instrument else None,
            plugin.name if plugin else None,
            tuple(item.name for item in track.instrument.sample_map.articulations)
            if track.instrument and track.instrument.sample_map else (),
            tuple(effect.kind for effect in track.midi_fx), tuple(effect_name(effect) for effect in track.effects))
        if structure != self.structure or structure is None:
            self.structure = structure
            self.build(track, plugin)
        self.sample.setVisible(track is not None and track.instrument is not None and track.instrument.kind == "sampler"
                               and track.instrument.sample_map is None and plugin is None)
        self.window_button.setVisible(track is not None and track.instrument is not None and track.instrument.kind != "drums"
                                      and plugin is None)
        self.kit.setVisible(track is not None and track.instrument is not None and track.instrument.kind == "drums"
                            and track.plugin_instrument is None)
        if track is None:
            self.title.setText("")
            return
        patch = f"  ·  {track.instrument.patch}" if track.instrument and not plugin else ""
        self.title.setText(track.name + patch)
        for group in self.instrument_groups:
            group.show_model(track.instrument)
        for group, effect in zip(self.midi_groups, track.midi_fx):
            group.show_model(effect)
        for group, effect in zip(self.effect_groups, track.effects):
            group.show_model(effect)

    def build(self, track, plugin=None):
        self.instrument_groups, self.midi_groups, self.effect_groups = [], [], []
        body = QWidget()
        body.setObjectName("PluginBody")
        rows = QVBoxLayout(body)
        rows.setContentsMargins(10, 8, 10, 8)
        rows.setSpacing(6)
        self.scroll.setWidget(body)
        if track is None or (track.instrument is None and not track.effects):
            text = "Select a track." if track is None else "Add an effect to control it here."
            rows.addWidget(caption(text), 0, Qt.AlignmentFlag.AlignCenter)
            return
        lines = [[], []]
        if plugin:
            editor = QPushButton(f"Open {plugin.name}…")
            editor.clicked.connect(lambda: self.view.edit_instrument_plugin(self.row))
            lines[0].append(editor)
        elif track.instrument is not None:
            for line, groups in zip(lines, INSTRUMENT_GROUPS[instrument_kind(track.instrument)]):
                for title, fields in groups:
                    group = self.group(title, track.instrument, fields, GROUP_COLORS[title], "instrument", 0)
                    group.edited.connect(lambda update: self.view.edit_instrument(self.row, update, self))
                    group.offer_assignment(self.view.assign_instrument)
                    self.instrument_groups.append(group)
                    line.append(group)
        for index, effect in enumerate(track.midi_fx):
            group = self.group(MIDI_FX_NAMES[effect.kind], effect, MIDI_FX_FIELDS[effect.kind], "#e8a33d",
                               "midi_fx", index)
            group.edited.connect(lambda update, index=index: self.view.edit_midi_fx(self.row, index, update, self))
            self.midi_groups.append(group)
            lines[0].insert(index, group)
        for index, effect in enumerate(track.effects):
            fields = [field for field in shown_fields(effect)
                      if field not in ("bands", "ir_sample_id", "style", "sync", "sync_right")]
            group = self.group(effect_name(effect), effect, (*fields[:4], "mix"), "#6f9be8", "effect", index)
            group.edited.connect(lambda update, index=index: self.edit_effect(index, update))
            group.offer_assignment(lambda name, index=index: self.view.assign_insert(("track", self.row), index, name))
            self.effect_groups.append(group)
            lines[1 if lines[0] and (lines[1] or index % 2) else 0].append(group)
        for line in lines:
            if line:
                box = clear(QWidget())
                row = QHBoxLayout(box)
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(8)
                for group in line:
                    row.addWidget(group)
                row.addStretch()
                rows.addWidget(box)
        rows.addStretch()

    def group(self, title, model, fields, color, section=None, index=0):
        names = [item.name for item in model.sample_map.articulations] if getattr(model, "sample_map", None) else None
        group = ModelKnobs(title, model, fields, size=44, color=color, texts={"root": note_name}, choices={"articulation": names})
        group.setProperty("clear", False)
        group.pressed.connect(lambda: self.view.begin_mix_gesture(self))
        group.released.connect(lambda: self.view.end_mix_gesture(self))
        if section is not None:
            for field, control in group.controls.items():
                if isinstance(control, LabelledKnob):
                    attach_midi_learn(control.knob, self.view, ("smart", section, index, field),
                                      f"Smart Control · {field_label(model, field)}")
        return group

    def edit_effect(self, index, update):
        target = "track", self.row
        effect = self.view.effects_of(target)[index]
        self.view.set_effect(target, index, effect.model_copy(update=update), self)
