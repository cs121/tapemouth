from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGridLayout, QLabel,
    QScrollArea, QVBoxLayout, QWidget,
)


def edit_mix(parent, sound):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Layer mixer")
    dialog.resize(680, 420)
    layout = QVBoxLayout(dialog)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    table = QWidget()
    grid = QGridLayout(table)
    for column, label in enumerate(("Layer", "Gain (dB)", "Pan", "Enabled", "Mute", "Solo")):
        grid.addWidget(QLabel(label), 0, column)
    edits = []
    for row, layer in enumerate(sound.layers, 1):
        label = QLabel(f"{row:02}   {layer.name}")
        label.setWordWrap(True)
        grid.addWidget(label, row, 0)
        fields = {}
        for column, key, low, high in ((1, "gain_db", -80, 12), (2, "pan", -1, 1)):
            widget = QDoubleSpinBox()
            widget.setDecimals(6)
            widget.setRange(low, high)
            widget.setSingleStep(0.1)
            widget.setValue(getattr(layer, key))
            fields[key] = widget.value
            grid.addWidget(widget, row, column)
        for column, key in enumerate(("enabled", "mute", "solo"), 3):
            widget = QCheckBox()
            widget.setChecked(getattr(layer, key))
            fields[key] = widget.isChecked
            grid.addWidget(widget, row, column)
        edits.append(fields)
    grid.setColumnStretch(0, 1)
    grid.setRowStretch(len(sound.layers) + 1, 1)
    scroll.setWidget(table)
    layout.addWidget(scroll)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    result = sound.model_copy(deep=True)
    for layer, fields in zip(result.layers, edits):
        for key, getter in fields.items():
            setattr(layer, key, getter())
    return result
