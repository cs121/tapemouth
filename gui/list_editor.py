from pathlib import Path

from pydantic import TypeAdapter
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QListWidget,
    QMenu, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from models.layer import CurvePoint, NoiseBand, Partial, PartialTrack
from models.processing import EFFECT_FIELDS, Effect
from models.randomization import RandomRule
from services.storage import atomic_write

EFFECT_CHAIN = TypeAdapter(list[Effect])

FACTORIES = {
    Partial: Partial,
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


def edit_effect(parent, effect, title, on_change=None):
    """The knobs of the effect window in a dialog, for effects of regions and sounds."""
    from gui.plugin_window import effect_body
    from gui.plugins import FACTORY_SETTINGS, new_effect

    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(0, 0, 0, 10)
    current = [effect]
    line = QHBoxLayout()
    line.setContentsMargins(14, 10, 14, 0)
    settings = QComboBox()
    settings.addItems(["Settings…", "Default", *FACTORY_SETTINGS.get(effect.kind, {})])
    settings.setAccessibleName("Settings")
    enabled = QCheckBox("Enabled")
    enabled.setChecked(effect.enabled)
    line.addWidget(settings)
    line.addStretch()
    line.addWidget(enabled)
    layout.addLayout(line)
    body = effect_body(effect)
    layout.addWidget(body)

    def take(update):
        current[0] = current[0].model_copy(update=update)
        body.show_model(current[0])
        if on_change is not None:
            on_change(current[0])

    def choose(index):
        if index:
            name = settings.itemText(index)
            chosen = new_effect(effect.kind).model_copy(update=FACTORY_SETTINGS.get(effect.kind, {}).get(name, {}))
            take({field: getattr(chosen, field) for field in ("mix", "style", *EFFECT_FIELDS[effect.kind])})

    body.edited.connect(take)
    settings.activated.connect(choose)
    enabled.toggled.connect(lambda on: take({"enabled": on}))
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.setContentsMargins(14, 0, 14, 0)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    dialog.deleteLater()
    return Effect.model_validate(current[0].model_dump()) if accepted else None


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
            if text == "+" and item_type is Effect:
                self.fill_effects(button)
            else:
                button.clicked.connect(callback)
            controls.addWidget(button)
        if item_type is Effect:
            rack = QPushButton("Chain")
            menu = QMenu(rack)
            menu.addAction("Save Effect Chain…", self.save_chain)
            menu.addAction("Load Effect Chain…", self.load_chain)
            rack.setMenu(menu)
            controls.addWidget(rack)
        layout.addLayout(controls)
        self.refresh(0)

    def fill_effects(self, button):
        from gui.plugins import fill_plugin_menu

        menu = QMenu(button)
        fill_plugin_menu(menu, self.add_effect, live=False)
        button.setMenu(menu)

    def add_effect(self, kind):
        from gui.plugins import new_effect

        if len(self.items) >= self.maximum:
            return
        # A convolution needs an impulse response before it is valid.
        item = Effect(kind="reverb", mix=0.3) if kind == "convolution" else new_effect(kind)
        item = self.edit_item(item.model_copy(update={"kind": kind}), "Add", len(self.items))
        if item is not None:
            self.items.append(item)
            self.refresh(len(self.items) - 1)
        self.publish()

    def refresh(self, row):
        from gui.plugins import effect_name

        self.listing.clear()
        for item in self.items:
            if isinstance(item, Effect):
                label = effect_name(item)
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
        from gui.plugins import effect_name

        def preview(candidate):
            self.preview_changed.emit([*self.items[:row], candidate, *self.items[row + 1:]])

        if isinstance(item, Effect):
            if item.plugin is not None:
                QMessageBox.information(self, item.plugin.name, "Click its slot in the mixer to open this plug-in.")
                return None
            if item.kind == "convolution":
                shown = "ir_sample_id", "room_part", "time", "mix", "enabled"
                return edit_model(self, item, f"{action} Space Designer", [name for name in Effect.model_fields if name not in shown], preview)
            return edit_effect(self, item, f"{action} {effect_name(item)}", on_change=preview)
        return edit_model(self, item, f"{action} {self.item_type.__name__}")

    def publish(self):
        self.changed.emit()
        self.preview_changed.emit(list(self.items))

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

