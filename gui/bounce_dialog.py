"""Bounce settings and audio file export."""

from io import BytesIO

import soundfile as sf
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel,
)

from audio.renderer import export_wav
from models.preset import ExportSettings
from services.storage import atomic_write

FORMATS = (("WAV", ".wav"), ("FLAC", ".flac"), ("Ogg Vorbis", ".ogg"))
FILE_FILTER = "WAV (*.wav);;FLAC (*.flac);;Ogg Vorbis (*.ogg)"


def write_audio(path, data, settings):
    """Write WAV, FLAC or Ogg Vorbis, chosen by the file suffix."""
    suffix = path.suffix.lower()
    if suffix not in (".flac", ".ogg"):
        export_wav(path, data, settings)
        return
    buffer = BytesIO()
    if suffix == ".flac":
        sf.write(buffer, data, settings.sample_rate, format="FLAC",
                 subtype="PCM_16" if settings.bit_depth == 16 else "PCM_24")
    else:
        # Vorbis is encoded in blocks because libsndfile can overflow its stack on long buffers.
        with sf.SoundFile(buffer, "w", settings.sample_rate, data.shape[1], format="OGG", subtype="VORBIS") as output:
            for start in range(0, len(data), 65536):
                output.write(data[start:start + 65536])
    atomic_write(path, buffer.getvalue())


class BounceDialog(QDialog):
    def __init__(self, parent, settings, has_cycle, has_track):
        super().__init__(parent)
        self.setWindowTitle("Bounce")
        self.settings = settings
        form = QFormLayout(self)
        self.source = QComboBox()
        self.source.addItem("Stereo Out", "mix")
        if has_track:
            self.source.addItem("Selected Track", "track")
        self.source.addItem("All Tracks as Audio Files", "stems")
        form.addRow("Source", self.source)
        self.range = QComboBox()
        self.range.addItem("Entire Project", False)
        if has_cycle:
            self.range.addItem("Cycle Range", True)
            self.range.setCurrentIndex(1)
        form.addRow("Range", self.range)
        self.format = QComboBox()
        for label, suffix in FORMATS:
            self.format.addItem(label, suffix)
        form.addRow("File Format", self.format)
        self.depth = self.choices((("16-bit", 16), ("24-bit", 24), ("32-bit float", 32)), settings.bit_depth)
        form.addRow("Resolution", self.depth)
        self.rate = self.choices((("44.1 kHz", 44100), ("48 kHz", 48000), ("96 kHz", 96000)), settings.sample_rate)
        form.addRow("Sample Rate", self.rate)
        self.channels = self.choices((("Interleaved Stereo", 2), ("Mono", 1)), settings.channels)
        form.addRow("File Type", self.channels)
        self.normalize = self.choices((("Off", "off"), ("Peak", "peak"), ("Loudness (LUFS)", "lufs")),
                                      "peak" if settings.normalize else "lufs" if settings.lufs else "off")
        form.addRow("Normalize", self.normalize)
        self.target = QDoubleSpinBox()
        self.target.setRange(-36, -8)
        self.target.setSuffix(" LUFS")
        self.target.setValue(settings.lufs_target)
        form.addRow("Loudness Target", self.target)
        self.dither = QCheckBox("Dithering")
        self.dither.setChecked(settings.dither)
        form.addRow("", self.dither)
        self.tail = QDoubleSpinBox()
        self.tail.setRange(0, 5)
        self.tail.setSuffix(" s")
        self.tail.setValue(settings.tail_seconds)
        self.tail.setToolTip("Extra time for reverb and delay tails")
        form.addRow("Audio Tail", self.tail)
        note = QLabel("Track files include their plug-ins, fader and pan, but no buses and no stereo output plug-ins.")
        note.setWordWrap(True)
        note.setProperty("hint", True)
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton("Bounce…", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.format.currentIndexChanged.connect(self.refresh)
        self.normalize.currentIndexChanged.connect(self.refresh)
        self.refresh()

    @staticmethod
    def choices(entries, current):
        combo = QComboBox()
        for label, value in entries:
            combo.addItem(label, value)
        combo.setCurrentIndex(combo.findData(current))
        return combo

    def refresh(self):
        self.depth.setEnabled(self.format.currentData() != ".ogg")
        self.target.setEnabled(self.normalize.currentData() == "lufs")

    def result_settings(self):
        return ExportSettings.model_validate(self.settings.model_dump() | {
            "bit_depth": self.depth.currentData(), "sample_rate": self.rate.currentData(),
            "channels": self.channels.currentData(), "normalize": self.normalize.currentData() == "peak",
            "lufs": self.normalize.currentData() == "lufs", "lufs_target": self.target.value(),
            "dither": self.dither.isChecked(), "tail_seconds": self.tail.value()})
