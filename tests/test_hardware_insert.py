"""The insert that leads through a device outside the computer. The device "Manual" stands in for the sound card."""

import numpy as np
import pytest
import soundfile as sf

from audio.devices import AudioSettings
from audio.engine_graph import Compiler
from audio.engine_plugins import PluginRack
from audio.engine_process import shared
from audio.engine_session import EngineSession, render_mix
from audio.preview_manager import PreviewManager
from gui.plugins import new_effect
from models.arrangement import Arrangement, AudioClip, AudioTrack
from models.preset import ExportSettings
from services.generation import Workstation
from test_tracks_workspace import desk

RATE, BLOCK = 48000, 128
SETTINGS = AudioSettings(hardware_input="Box · Manual")


@pytest.fixture
def preview():
    manager = PreviewManager(SETTINGS)
    yield manager
    manager.close()


class Cable:
    """Leads the outputs 3 and 4 back to the first two inputs, one block later."""

    def __init__(self, gain=1.0):
        self.gain, self.held = gain, np.zeros((BLOCK, 2), np.float32)
        self.heard = []

    def wait(self, seconds):
        for _ in range(round(seconds * RATE / BLOCK)):
            self.turn()

    def turn(self):
        played = shared().advance(BLOCK, self.held)
        assert played.shape == (BLOCK, 6)
        self.held = self.gain * played[:, 2:4]
        self.heard.append(played[:, :2])

    def run(self, seconds):
        for _ in range(round(seconds * RATE / BLOCK)):
            self.turn()
        return np.concatenate(self.heard)


def song(tmp_path, *effects):
    workstation = Workstation(tmp_path / "data")
    sound = 0.2 * np.random.default_rng(3).normal(size=(RATE, 2)).clip(-3, 3) / 3
    sf.write(tmp_path / "noise.wav", sound, RATE, subtype="FLOAT")
    clip = AudioClip(name="Noise", sample_id=workstation.samples.import_file(tmp_path / "noise.wav"), duration=1)
    tracks = [AudioTrack(name="Out", clips=[clip], effects=list(effects)), AudioTrack(name="Dry", clips=[clip.model_copy(deep=True)], mute=True)]
    return workstation.samples, Arrangement(tracks=tracks), sound


def play(preview, samples, model, cable):
    preview.open(RATE)
    session = EngineSession(samples, RATE)
    rack = PluginRack(samples, session.process)
    try:
        session.update(Compiler(samples, RATE, rack).compile(model, ExportSettings(sample_rate=RATE)))
        session.play()
        return cable.run(0.8)
    finally:
        session.halt()
        rack.close()
        session.close()


def insert(**values):
    return new_effect("hardware").model_copy(update=values)


def test_the_way_is_measured_to_the_sample(preview):
    cable = Cable(0.3)
    assert preview.measure_way(2, 0, cable.wait) == BLOCK
    with pytest.raises(ValueError, match="did not come back"):
        preview.measure_way(4, 0, Cable().wait)


def test_sound_comes_back_in_time(preview, tmp_path):
    samples, model, _ = song(tmp_path)
    plain = play(preview, samples, model, Cable())
    model.tracks[0].effects = [insert(round_trip=BLOCK)]
    through = play(preview, samples, model, Cable())
    start = 4 * BLOCK
    np.testing.assert_allclose(through[start + BLOCK:20000 + BLOCK], plain[start:20000], atol=1e-4)
    model.tracks[0].effects = [insert(round_trip=BLOCK, return_db=-6.0206)]
    quiet = play(preview, samples, model, Cable())
    np.testing.assert_allclose(quiet[start + BLOCK:20000 + BLOCK], plain[start:20000] / 2, atol=1e-4)
    # another track waits for the one that leads outside
    model.tracks[1].mute = False
    both = play(preview, samples, model, Cable())
    np.testing.assert_allclose(both[start + BLOCK:20000 + BLOCK], 1.5 * plain[start:20000], atol=2e-4)


def test_mono_mix_and_missing_channels(preview, tmp_path):
    samples, model, _ = song(tmp_path)
    plain = play(preview, samples, model, Cable())
    part, later = slice(4 * BLOCK, 20000), slice(5 * BLOCK, 20000 + BLOCK)
    model.tracks[0].effects = [insert(round_trip=BLOCK, mono_path=True)]
    mono = play(preview, samples, model, Cable())
    np.testing.assert_allclose(mono[later], np.repeat(plain[part].mean(axis=1, keepdims=True), 2, axis=1), atol=1e-4)
    model.tracks[0].effects = [insert(round_trip=BLOCK, mix=0.5)]
    half = play(preview, samples, model, Cable(0))
    np.testing.assert_allclose(half[later], plain[part] / 2, atol=1e-4)
    model.tracks[0].effects = [insert(round_trip=BLOCK, send_output=40)]
    passed = play(preview, samples, model, Cable())
    np.testing.assert_allclose(passed[later], plain[part], atol=1e-4)


def test_an_export_asks_for_a_recording(tmp_path):
    samples, model, _ = song(tmp_path, insert())
    with pytest.raises(ValueError, match="only works while the song plays"):
        render_mix(model, samples, ExportSettings(sample_rate=RATE))
    model.tracks[0].effects[0].enabled = False
    assert np.abs(render_mix(model, samples, ExportSettings(sample_rate=RATE))).max() > 0.01


def test_the_window_measures_and_offers_the_other_outputs(desk, monkeypatch):
    view, preview = desk.view, desk.window.preview
    monkeypatch.setattr(preview, "settings", SETTINGS)
    view.set_model(Arrangement(tracks=[AudioTrack(name="Voice")]))
    view.insert_effect(("track", 0), 0, "hardware")
    view.open_plugin(("track", 0), 0)
    body = view.plugin_windows[-1].body
    monkeypatch.setattr(preview, "measure_way", lambda output, source: 100 * output + source + 7)
    body.measure()
    effect = view.model.tracks[0].effects[0]
    assert effect.round_trip == 207 and "207 samples" in body.way.text()
    body.edited.emit({"mono_path": True, "send_output": 5})
    assert body.boxes["send_output"].currentData() == 5 and body.boxes["send_output"].currentText() == "6"
    monkeypatch.setattr(shared(), "device", {"rate": 48000, "channels": [f"Out {n}" for n in range(1, 7)], "inputs": ["Mic", "Line"]})
    body.edited.emit({"mono_path": False, "send_output": 2})
    box = body.boxes["send_output"]
    assert [box.itemData(row) for row in range(box.count())] == [2, 4] and box.itemText(0) == "3–4  ·  Out 3 / Out 4"
    assert AudioTrack.model_validate_json(view.model.tracks[0].model_dump_json()).effects[0] == view.model.tracks[0].effects[0]
