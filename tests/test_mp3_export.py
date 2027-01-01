import os

import numpy as np
import pytest
import soundfile as sf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog

from audio.samples.sample_loader import AUDIO_FILTER, AUDIO_MIDI_FILTER, SampleLibrary
from gui.bounce_dialog import FILE_FILTER, FORMATS, BounceDialog, write_audio
from models.preset import ExportSettings
from tests.test_tracks_workspace import desk  # noqa: F401


@pytest.mark.parametrize("rate,channels,expected_rate", [
    (44100, 2, 44100),
    (48000, 2, 48000),
    (48000, 1, 48000),
    (96000, 2, 48000),
])
def test_mp3_export_roundtrip(tmp_path, rate, channels, expected_rate):
    """MP3 export writes valid MPEG Layer III files, resampling 96 kHz down to 48 kHz."""
    t = np.arange(rate, dtype=np.float32) / rate
    tone = 0.25 * np.sin(2 * np.pi * 440 * t)
    audio = np.repeat(tone[:, None], channels, axis=1)
    settings = ExportSettings(sample_rate=rate, channels=channels)
    output = tmp_path / f"bounce_{rate}_{channels}.mp3"

    write_audio(output, audio, settings)

    info = sf.info(output)
    assert info.format == "MP3"
    assert info.samplerate == expected_rate
    assert info.channels == channels

    decoded, decoded_rate = sf.read(output, dtype="float32", always_2d=True)
    assert decoded_rate == expected_rate
    assert decoded.shape[1] == channels
    assert np.abs(decoded).max() > 0.15

    library = SampleLibrary(tmp_path / "samples")
    sample_id = library.import_arrangement_file(output)
    assert (tmp_path / "samples" / sample_id).is_file()


def test_bounce_dialog_mp3_constraints():
    """Selecting MP3 disables bit depth and 96 kHz, falling back from 96 kHz to 48 kHz."""
    assert ("MP3", ".mp3") in FORMATS
    assert "MP3 (*.mp3)" in FILE_FILTER
    QApplication.instance() or QApplication([])
    dialog = BounceDialog(None, ExportSettings(sample_rate=96000), has_cycle=False, has_track=False)
    try:
        assert dialog.rate.currentData() == 96000
        dialog.format.setCurrentIndex(dialog.format.findData(".mp3"))
        assert not dialog.depth.isEnabled()
        assert dialog.rate.currentData() == 48000
        assert not dialog.rate.model().item(dialog.rate.findData(96000)).isEnabled()

        dialog.format.setCurrentIndex(dialog.format.findData(".wav"))
        assert dialog.depth.isEnabled()
        assert dialog.rate.model().item(dialog.rate.findData(96000)).isEnabled()
    finally:
        dialog.deleteLater()


def test_audio_import_dialogs_and_arrangement_mp3_import(desk, tmp_path, monkeypatch):
    """Import Audio dialogs include MP3 and OGG and importing an MP3 creates a valid region."""
    assert "*.mp3" in AUDIO_FILTER and "*.ogg" in AUDIO_FILTER
    assert "*.mp3" in AUDIO_MIDI_FILTER and "*.ogg" in AUDIO_MIDI_FILTER

    rate = 44100
    t = np.arange(rate, dtype=np.float32) / rate
    audio = np.column_stack([0.25 * np.sin(2 * np.pi * 330 * t)] * 2)
    mp3_path = tmp_path / "riff.mp3"
    write_audio(mp3_path, audio, ExportSettings(sample_rate=rate, channels=2))

    seen = {}

    def fake_open(*_args, **kwargs):
        seen["filter"] = kwargs.get("filter", "")
        return [str(mp3_path)], seen["filter"]

    monkeypatch.setattr(QFileDialog, "getOpenFileNames", fake_open)
    desk.view.choose_files(0.0)
    desk.wait(lambda: any(clip.name == "riff" for track in desk.view.model.tracks for clip in track.clips))

    assert "*.mp3" in seen["filter"]
    assert "*.ogg" in seen["filter"]
    clip = next(clip for track in desk.view.model.tracks for clip in track.clips if clip.name == "riff")
    assert clip.sample_id
    assert clip.duration > 0.9
