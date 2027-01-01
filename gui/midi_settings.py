from pydantic import BaseModel, Field, ValidationError
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QPushButton, QSpinBox,
)

from audio.midi import input_ports, named_ports, output_ports
from services.storage import atomic_write


class MidiSettings(BaseModel):
    input: str | None = None
    output: str | None = None
    channel: int = Field(default=1, ge=1, le=16)
    thru: bool = False
    mpe: bool = False
    mcu: bool = False

    @classmethod
    def load(cls, path):
        try:
            return cls.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            return cls()


def edit_midi_settings(parent, path):
    dialog = QDialog(parent)
    dialog.setWindowTitle("MIDI Devices")
    form = QFormLayout(dialog)
    inputs = QComboBox()
    outputs = QComboBox()
    channel = QSpinBox()
    channel.setRange(1, 16)
    thru = QCheckBox("Forward incoming notes to MIDI output")
    mpe = QCheckBox("Keyboard sends MPE")
    mpe.setToolTip("Every note has its own bend, pressure and slide. The keyboard sends them on channels 2 to 16\n"
                   "with a bend range of 48 semitones, as MPE has it.")
    mcu = QCheckBox("Mackie Control (MCU) surface mode")
    status = QLabel()
    status.setWordWrap(True)
    try:
        settings = MidiSettings.load(path)
    except (OSError, ValidationError) as exc:
        settings = MidiSettings()
        status.setText(f"Could not load MIDI settings. Saving will replace them. {exc}")
    channel.setValue(settings.channel)
    thru.setChecked(settings.thru)
    mpe.setChecked(settings.mpe)
    mcu.setChecked(settings.mcu)

    def refresh():
        for combo, saved, enumerate_ports in ((inputs, settings.input, input_ports),
                                             (outputs, settings.output, output_ports)):
            selected = combo.currentData() if combo.count() else saved
            combo.clear()
            combo.addItem("Disabled", None)
            try:
                ports = named_ports(enumerate_ports())
            except OSError as exc:
                ports = {}
                status.setText(str(exc))
            for name in ports:
                combo.addItem(name, name)
            if selected is not None:
                if selected not in ports:
                    combo.addItem(f"{selected} (unavailable)", selected)
                combo.setCurrentIndex(combo.findData(selected))

    def save():
        selected = MidiSettings(input=inputs.currentData(), output=outputs.currentData(),
                                channel=channel.value(), thru=thru.isChecked(), mpe=mpe.isChecked(), mcu=mcu.isChecked())
        try:
            atomic_write(path, selected.model_dump_json().encode("utf-8"))
        except OSError as exc:
            status.setText(str(exc))
            return
        dialog.accept()

    form.addRow("MIDI input", inputs)
    form.addRow("MIDI output", outputs)
    form.addRow("Output channel", channel)
    form.addRow("Note Thru", thru)
    form.addRow("Expression", mpe)
    form.addRow("Control Surface", mcu)
    refresh_button = QPushButton("Refresh Devices")
    refresh_button.clicked.connect(refresh)
    form.addRow(refresh_button)
    form.addRow(status)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(save)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    refresh()
    return dialog.exec() == QDialog.DialogCode.Accepted
