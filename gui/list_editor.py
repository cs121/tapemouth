from pathlib import Path

from pydantic import TypeAdapter
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QListWidget,
    QMenu, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from models.layer import CurvePoint, NoiseBand, Partial, PartialTrack
from models.processing import Effect, RACK_MACROS, RACK_NAMES
from models.randomization import RandomRule
from services.storage import atomic_write

EFFECT_CHAIN = TypeAdapter(list[Effect])

FACTORIES = {
    Partial: Partial,
    Effect: lambda: Effect(kind="reverb"),
    RandomRule: lambda: RandomRule(path="duration", minimum=0.15, maximum=1.5),
    CurvePoint: CurvePoint,
    PartialTrack: PartialTrack,
    NoiseBand: NoiseBand,
}


def edit_model(parent, model, title, excluded=(), on_change=None):
    from gui.parameter_panel import ParameterPanel

    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    panel = ParameterPanel(model, excluded=excluded)
    if panel.sizeHint().height() > 500:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        layout.addWidget(scroll)
        dialog.resize(490, 620)
    else:
        layout.addWidget(panel)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    result = None

    def collect():
        return type(model).model_validate(model.model_dump(include=set(excluded)) | panel.values())

    def preview():
        try:
            item = collect()
        except ValueError:
            return
        on_change(item)

    if on_change is not None:
        panel.changed.connect(preview)

    def accept():
        nonlocal result
        try:
            result = collect()
        except ValueError as exc:
            QMessageBox.warning(dialog, title, str(exc))
        else:
            dialog.accept()

    buttons.accepted.connect(accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()
    return result


def edit_rack(parent, effect, on_change=None):
    dialog = QDialog(parent)
    dialog.setWindowTitle(RACK_NAMES.get(effect.kind, "Material Resonator"))
    layout = QFormLayout(dialog)
    names = RACK_MACROS.get(effect.kind, ("Material (wood, stone, glass, metal)", "Damping", "Size"))
    fields = dict(zip(("amount", "tone", "motion", "mix"), (*names, "Dry / Wet")))
    if effect.kind == "material_resonator":
        fields["frequency"] = "Base frequency (Hz)"
    controls = {}
    for key, label in fields.items():
        control = QDoubleSpinBox()
        control.setRange(20 if key == "frequency" else 0, 20000 if key == "frequency" else 1)
        control.setSingleStep(10 if key == "frequency" else 0.05)
        control.setValue(getattr(effect, key))
        layout.addRow(label, control)
        controls[key] = control
    enabled = QCheckBox("Enabled")
    enabled.setChecked(effect.enabled)
    layout.addRow(enabled)
    actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    actions.accepted.connect(dialog.accept)
    actions.rejected.connect(dialog.reject)
    layout.addRow(actions)

    def collect():
        return effect.model_copy(update={"enabled": enabled.isChecked(),
                                         **{key: control.value() for key, control in controls.items()}})

    if on_change is not None:
        for control in controls.values():
            control.valueChanged.connect(lambda: on_change(collect()))
        enabled.toggled.connect(lambda: on_change(collect()))
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return collect()
    return None


class ListEditor(QWidget):
    changed = Signal()
    preview_changed = Signal(object)

    def __init__(self, items, item_type, minimum, maximum):
        super().__init__()
        self.items = list(items)
        self.item_type = item_type
        self.minimum = minimum
        self.maximum = maximum
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.listing = QListWidget()
        self.listing.setMaximumHeight(100)
        self.listing.itemDoubleClicked.connect(self.edit)
        layout.addWidget(self.listing)
        controls = QHBoxLayout()
        for text, callback in (("+", self.add), ("Edit", self.edit), ("−", self.remove),
                               ("↑", lambda: self.move(-1)), ("↓", lambda: self.move(1))):
            button = QPushButton(text)
            button.clicked.connect(callback)
            controls.addWidget(button)
        if item_type is Effect:
            rack = QPushButton("Add Rack")
            menu = QMenu(rack)
            for kind, name in RACK_NAMES.items():
                menu.addAction(name, lambda _checked=False, kind=kind: self.add_rack(kind))
            menu.addAction("Material Resonator", lambda: self.add_rack("material_resonator"))
            menu.addSeparator()
            menu.addAction("Save Effect Chain…", self.save_chain)
            menu.addAction("Load Effect Chain…", self.load_chain)
            rack.setMenu(menu)
            controls.addWidget(rack)
        layout.addLayout(controls)
        self.refresh(0)

    def refresh(self, row):
        self.listing.clear()
        for item in self.items:
            if isinstance(item, Effect):
                label = item.plugin.name if item.plugin else RACK_NAMES.get(item.kind, item.kind.replace("_", " ").title())
            elif isinstance(item, Partial):
                label = f"Harmonic {item.harmonic}  ·  {item.amplitude:.2f}"
            elif isinstance(item, CurvePoint):
                label = f"{item.time:.3f} s  ·  {item.value:g}"
            elif isinstance(item, PartialTrack):
                label = f"{item.frequency[0].value:.0f} Hz  ·  {len(item.level_db)} points"
            elif isinstance(item, NoiseBand):
                label = f"{item.low:.0f}–{item.high:.0f} Hz  ·  {len(item.level_db)} points"
            else:
                label = f"{item.path}  ·  {item.minimum:g}–{item.maximum:g}"
            self.listing.addItem(label)
        self.listing.setCurrentRow(row)

    def add(self):
        if len(self.items) >= self.maximum:
            return
        item = self.edit_item(FACTORIES[self.item_type](), "Add", len(self.items))
        if item is not None:
            self.items.append(item)
            self.refresh(len(self.items) - 1)
        self.publish()

    def edit(self):
        row = self.listing.currentRow()
        if row >= 0:
            item = self.edit_item(self.items[row], "Edit", row)
            if item is not None:
                self.items[row] = item
                self.refresh(row)
            self.publish()

    def edit_item(self, item, action, row):
        def preview(candidate):
            self.preview_changed.emit([*self.items[:row], candidate, *self.items[row + 1:]])

        if isinstance(item, Effect):
            if item.plugin is not None:
                QMessageBox.information(self, item.plugin.name, "Click its slot in the mixer to open this plug-in.")
                return None
            if item.kind in RACK_NAMES or item.kind == "material_resonator":
                return edit_rack(self, item, on_change=preview)
            return edit_model(self, item, f"{action} Effect",
                              excluded=("tone", "motion", "automation", "macro_automation", "sidechain",
                                        "parameter_automation", "plugin"), on_change=preview)
        return edit_model(self, item, f"{action} {self.item_type.__name__}")

    def publish(self):
        self.changed.emit()
        self.preview_changed.emit(list(self.items))

    def add_rack(self, kind):
        if len(self.items) < self.maximum:
            self.items.append(Effect(kind=kind, mix=0.65, frequency=220))
            self.refresh(len(self.items) - 1)
            self.publish()

    def save_chain(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Save effect chain", filter="Effect Chain (*.affx)")
        if filename:
            try:
                atomic_write(Path(filename), EFFECT_CHAIN.dump_json(self.items, indent=2))
            except OSError as exc:
                QMessageBox.warning(self, "Effect chain", str(exc))

    def load_chain(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Load effect chain", filter="Effect Chain (*.affx)")
        if filename:
            try:
                items = EFFECT_CHAIN.validate_json(Path(filename).read_bytes())
                if len(items) > self.maximum:
                    raise ValueError(f"This chain accepts at most {self.maximum} effects.")
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Effect chain", str(exc))
            else:
                self.items = items
                self.refresh(0)
                self.publish()

    def remove(self):
        row = self.listing.currentRow()
        if row >= 0 and len(self.items) > self.minimum:
            self.items.pop(row)
            self.refresh(min(row, len(self.items) - 1))
            self.publish()

    def move(self, direction):
        row = self.listing.currentRow()
        target = row + direction
        if row >= 0 and 0 <= target < len(self.items):
            self.items[row], self.items[target] = self.items[target], self.items[row]
            self.refresh(target)
            self.publish()

    def values(self):
        return [item.model_dump() for item in self.items]

