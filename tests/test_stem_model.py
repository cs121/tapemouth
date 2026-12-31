"""Separation with the trained model. A small stand-in takes the place of the model, which is too large to fetch here."""

import hashlib
import os
from pathlib import Path
from time import monotonic

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
import pytest

from audio import stem_model
from gui.stem_dialog import StemDialog
from models.arrangement import Arrangement, AudioClip, AudioTrack
from test_audio_editing import add
from test_tracks_workspace import desk  # noqa: F401

RATE = 48000
SHARES = (0.4, 0.3, 0.1, 0.1, 0.0, 0.05)  # of the mix for every part of the model
STAND_IN = f'''
import time, types
import numpy as np
GraphOptimizationLevel = types.SimpleNamespace(ORT_DISABLE_ALL=0)
class SessionOptions:
    def add_session_config_entry(self, name, value): pass
class InferenceSession:
    def __init__(self, path, options, providers):
        self.pause = float(open(path).read())
    def run(self, names, values):
        time.sleep(self.pause)
        return [np.stack([share * values["mix"][0] for share in {SHARES}])[None].astype("f4")]
'''


def with_dialog(command, act):
    """Run a command that opens the stem dialog and `act` on it once it is there."""
    errors = []

    def look():
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, StemDialog):
            try:
                act(dialog)
            except Exception as error:  # Qt would swallow it, and the dialog would stay for ever
                errors.append(error)
                dialog.done(0)
        elif dialog is not None:
            dialog.close()  # a message box: the test goes on and fails instead of waiting for ever
        else:
            QTimer.singleShot(20, look)
    QTimer.singleShot(0, look)
    command()
    if errors:
        raise errors[0]


@pytest.fixture
def model(tmp_path, monkeypatch):
    """Lets the other process use the stand-in. Returns a function that installs it with a pause for every piece."""
    folder = tmp_path / "stand-in"
    folder.mkdir()
    (folder / "onnxruntime.py").write_text(STAND_IN)
    monkeypatch.setenv("PYTHONPATH", str(folder))
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))

    def put(pause=0):
        file = stem_model.model_file()
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(str(pause))
        monkeypatch.setattr(stem_model, "SIZE", file.stat().st_size)
        return file
    return put


def recording(seconds, channels=2):
    return np.random.default_rng(4).normal(0.01, 0.1, (round(seconds * RATE), channels)).astype(np.float32)


@pytest.mark.parametrize("frames", (1000, stem_model.SEGMENT, stem_model.SEGMENT * 3 + 77))
def test_pieces_join_without_a_seam(frames):
    data = np.random.default_rng(1).normal(0.02, 0.2, (frames, 2)).astype(np.float32)
    seen = []
    parts = stem_model.apart(data, lambda x: np.stack([share * x[0] for share in SHARES])[None], seen.append)
    for share, part in zip(SHARES, parts):
        np.testing.assert_allclose(part, share * (data - data.mean()), atol=2e-5)
    assert seen[-1] == 1 and seen == sorted(seen)


def test_stems_of_the_other_process_add_up(model):
    model()
    data, seen = recording(12), []
    found = dict(stem_model.separate(data, RATE, progress=seen.append))
    assert tuple(found) == stem_model.STEMS and seen[-1] == 1
    np.testing.assert_allclose(sum(found.values()), data, atol=1e-5)
    middle = slice(RATE, -RATE)
    assert abs(np.std(found["Drums"][middle]) / np.std(data[middle]) - 0.4) < 0.05
    mono = dict(stem_model.separate(recording(1, 1), RATE))
    assert mono["Bass"].shape == (RATE, 2)


def test_separation_stops_and_says_what_went_wrong(model):
    file = model(20)
    started = monotonic()
    with pytest.raises(ValueError, match="stopped"):
        list(stem_model.separate(recording(30), RATE, cancelled=lambda: monotonic() > started + 1))
    assert monotonic() < started + 10  # does not wait for the piece it is at
    file.write_text("broken")
    with pytest.raises(ValueError, match="broken"):
        list(stem_model.separate(recording(1), RATE))


def test_model_is_only_kept_with_the_right_checksum(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    source = tmp_path / "model.bin"
    source.write_bytes(os.urandom(600_000))
    monkeypatch.setattr(stem_model, "SIZE", 600_000)
    with pytest.raises(ValueError, match="checksum"):
        stem_model.install(address=source.as_uri())
    assert not stem_model.installed() and not list(Path(tmp_path / "sounds").rglob("*.part"))
    monkeypatch.setattr(stem_model, "CHECKSUM", hashlib.sha256(source.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="cancelled"):
        stem_model.install(cancelled=lambda: True, address=source.as_uri())
    assert not stem_model.installed()
    seen = []
    stem_model.install(seen.append, address=source.as_uri())
    assert stem_model.installed() and seen[-1] == 1


def test_dialog_lays_the_chosen_stems_on_tracks(tmp_path, desk, model):  # noqa: F811
    view, samples = desk.view, desk.window.workstation.samples
    data = recording(3)
    sample = add(samples, tmp_path / "mix.wav", data)
    view.set_model(Arrangement(tracks=[AudioTrack(name="Mix", clips=[AudioClip(name="Mix", sample_id=sample, duration=3, beat=2)])]))
    desk.window.checkpoint()
    view.select(0, 0)

    def look(dialog):
        assert dialog.ok.text() == "Download and Separate" and "licence" in dialog.note.text()
        dialog.reject()
    with_dialog(view.separate_stems, look)
    assert len(view.model.tracks) == 1

    model(20)

    def stop(dialog):
        dialog.begin()
        QTimer.singleShot(300, dialog.reject)
    with_dialog(view.separate_stems, stop)
    assert len(view.model.tracks) == 1 and not view.model.tracks[0].clips[0].mute

    model()

    def begin(dialog):
        assert dialog.ok.text() == "Separate"
        dialog.boxes["Bass"].setChecked(False)
        dialog.boxes["Voice"].setChecked(False)
        dialog.begin()
    with_dialog(view.separate_stems, begin)
    assert [track.name for track in view.model.tracks] == ["Mix", "Drums", "Piano", "Other"]  # Guitar is silent
    assert view.model.tracks[0].clips[0].mute and all(track.clips[0].beat == 2 for track in view.model.tracks)
    total = sum(samples.load(track.clips[0].sample_id)[0] for track in view.model.tracks[1:])
    np.testing.assert_allclose(total, data, atol=1e-4)
    desk.window.undo()
    assert len(view.model.tracks) == 1
