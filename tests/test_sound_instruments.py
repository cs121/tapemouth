"""Exercise the production bundles through Tapemouth's VST3 host, including offline recipe transfers."""

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from audio.engine_plugins import Loaded, PluginRack, registered
from audio.engine_process import PLUGIN_PARAMETERS, Message, shared
from audio.engine_session import render_mix
from audio.generators.registry import GENERATORS
from audio.plugin_catalog import PluginCatalog, instrument_folder
from audio.sound_instruments import INSTRUMENTS, instrument_state, sound_instrument
from models.arrangement import Arrangement, MidiClip
from models.preset import ExportSettings
from models.slice_kit import SliceKit
from services.generation import Workstation
from test_tracks_workspace import RATE, desk, instrument_track, note

pytestmark = pytest.mark.skipif(not instrument_folder().is_dir(), reason="python native/build.py")


def song(spec, key=45):
    clip = MidiClip(name="Phrase", beats=4, notes=[note(key, 0.5, 1.5)])
    return Arrangement(bpm=120, tracks=[instrument_track(plugin_instrument=spec, clips=[clip])])


@pytest.mark.parametrize("key,parameter,pitch", [
    ("euclidean-drone", "A Filter Hits", 45), ("vault-resonance", "Overtone", 48),
    ("material-resonator", "Material", 60), ("slice-sampler", "Pad 1 Steps", 36),
])
def test_midi_state_and_zero_latency(tmp_path, key, parameter, pitch):
    workstation = Workstation(tmp_path)
    spec = sound_instrument(workstation, key)
    assert spec.name == INSTRUMENTS[key]
    rack = PluginRack(workstation.samples, shared())
    try:
        loaded = rack.load(spec, 0, RATE, True)
        assert loaded.latency == 0 and parameter in loaded.names
        spec.state = loaded.read_state()
        assert spec.state
    finally:
        rack.close()
    model = Arrangement.model_validate_json(song(spec, pitch).model_dump_json())
    audio = render_mix(model, workstation.samples, ExportSettings())
    assert np.isfinite(audio).all()
    assert not audio[:RATE // 4 - 1].any()
    assert np.abs(audio[RATE // 4:RATE]).max() > 0.005
    spec.state = instrument_state(spec.name, {"level": 0}, [])
    assert not render_mix(song(spec, pitch), workstation.samples, ExportSettings()).any()


def test_helix_plays_and_keeps_its_state(tmp_path):
    workstation = Workstation(tmp_path)
    spec = sound_instrument(workstation, "helix")
    rack = PluginRack(workstation.samples, shared())
    try:
        loaded = rack.load(spec, 0, RATE, True)
        assert loaded.latency == 0
        spec.state = loaded.read_state()
        assert spec.state
    finally:
        rack.close()
    model = song(spec, 60)
    audio = render_mix(model, workstation.samples, ExportSettings())
    recalled = render_mix(Arrangement.model_validate_json(model.model_dump_json()), workstation.samples, ExportSettings())
    assert np.isfinite(audio).all() and np.abs(audio[RATE // 4:RATE]).max() > 0.005
    np.testing.assert_array_equal(audio, recalled)


def test_slice_transfer_preserves_pattern_variants_and_audio_after_reload(tmp_path):
    workstation = Workstation(tmp_path / "session")
    kit = SliceKit(bpm=120)
    pad = kit.pads[0]
    pad.rhythm.steps, pad.rhythm.hits = 4, 2
    for i, level in enumerate((0.3, -0.3)):
        path = tmp_path / f"sound{i}.wav"
        sf.write(path, np.full(1200, level), 24000)
        pad.samples.append(workstation.samples.import_file(path))
    spec = sound_instrument(workstation, "slice-sampler", kit=kit)
    rack = PluginRack(workstation.samples, shared())
    try:
        spec.state = rack.load(spec, 0, RATE, True).read_state()
    finally:
        rack.close()
    model = song(spec, 60)
    model.tracks[0].clips[0].notes[0].length = 3
    audio = render_mix(model, workstation.samples, ExportSettings())
    assert audio[RATE // 4 + 30, 0] > 0.05
    assert audio[RATE * 5 // 4 + 30, 0] < -0.05
    assert not audio[RATE // 2:RATE].any()


@pytest.mark.parametrize("bpm", [90, 150])
def test_slice_pattern_follows_the_song(tmp_path, bpm):
    workstation = Workstation(tmp_path)
    spec = sound_instrument(workstation, "slice-sampler")
    pads = {f"pad{i}Hits": 0 for i in range(1, 17)} | {"pad1Hits": 4, "pad1Steps": 16, "pad1Decay": 0.2, "kit": 0,
                                                       "sync": 1, "run": 1, "level": 0.8}
    spec.state = instrument_state(spec.name, pads, [])
    model = song(spec, 100)  # a key without a pad: only the song position starts the drums
    model.bpm = bpm
    model.tracks[0].clips[0].notes[0].length = 3
    level = np.abs(render_mix(model, workstation.samples, ExportSettings())).max(axis=1)
    beat = RATE * 60 / bpm
    for k in range(4):
        start = round(k * beat)
        assert level[start:start + 1200].max() > 0.1
        assert k == 0 or level[start - 1200:start - 20].max() < 0.02


def test_drone_and_vault_import_the_source_audio(tmp_path):
    workstation = Workstation(tmp_path / "session")
    path = tmp_path / "silence.wav"
    sf.write(path, np.zeros(4000), 8000)
    sid = workstation.samples.import_file(path)
    for key in ("euclidean-drone", "vault-resonance"):
        sound = GENERATORS[key].create()
        layer = sound.layers[0 if key == "euclidean-drone" else -1]
        if key == "euclidean-drone":
            layer.generated_source = None
        layer.sample_id = sid
        spec = sound_instrument(workstation, key, sound=sound)
        rack = PluginRack(workstation.samples, shared())
        try:
            spec.state = rack.load(spec, 0, RATE, True).read_state()
            assert len(spec.state) > 10000
        finally:
            rack.close()
        if key == "euclidean-drone":
            assert not render_mix(song(spec), workstation.samples, ExportSettings()).any()


def test_shortcuts_open_external_editors_without_replacing_tracks(desk, monkeypatch):
    window, view = desk.window, desk.view
    opened = []
    monkeypatch.setattr(Loaded, "show_editor", lambda self: opened.append(self.key))
    sound = GENERATORS["euclidean-drone"].create()
    window.set_sound(sound)
    before = len(view.model.tracks)
    menu = next(action.menu() for action in window.menuBar().actions() if action.text() == "&Sound")
    next(action for action in menu.actions() if action.text() == "Euclidean Drone…").trigger()
    desk.wait(lambda: opened)
    spec = view.track().plugin_instrument
    assert opened and spec.name == "Euclidean Drone" and spec.state
    assert window.current()[0].generator_type == "euclidean-drone"
    assert window.workspaces.currentIndex() == 0
    assert view.running_plugin(spec).key == opened[0]
    items = [window.generators.item(i) for i in range(window.generators.count())]
    window.open_generator(next(i for i in items if i.data(Qt.ItemDataRole.UserRole) == "vst3:vault-resonance"))
    desk.wait(lambda: len(opened) == 2)
    assert len(view.model.tracks) == before + 2 and len(opened) == 2
    assert view.track().plugin_instrument.name == "Vault Resonance"
    assert spec.plugin_id in registered(window.workstation.samples)
    assert view.model.tracks[view.selection[0] - 1].plugin_instrument is spec
    view.show_panel("smart")
    assert not view.smart.instrument_groups
    next(b for b in view.smart.findChildren(QPushButton) if b.text() == "Open Vault Resonance…").click()
    desk.wait(lambda: len(opened) == 3)
    assert len(opened) == 3 and opened[2] == opened[1]


def test_live_level_change_and_project_recall(desk):
    view, ws = desk.view, desk.window.workstation
    spec = sound_instrument(ws, "euclidean-drone")
    view.set_model(song(spec))
    view.select(0, -1)
    view.play_note("a", 45, 115)
    assert np.abs(desk.pull(0.35)).max() > 0.01
    loaded = view.running_plugin(spec)
    loaded.process.ask(PLUGIN_PARAMETERS, Message().key(loaded.key).whole(1, loaded.names.index("Level")).real(0))
    assert not desk.pull(0.03)[RATE // 50:].any()  # fades within a few milliseconds instead of clicking
    view.play_note("a", 45, 0)
    view.collect_plugins()
    saved = Arrangement.model_validate_json(view.model.model_dump_json())
    assert saved.tracks[0].plugin_instrument.state
    assert not render_mix(saved, ws.samples, ExportSettings()).any()


def test_blocked_bundle_does_not_get_registered(tmp_path):
    workstation = Workstation(tmp_path)
    catalog = PluginCatalog.of(workstation.samples)
    catalog.block(instrument_folder() / "Slice Sampler.vst3")
    with pytest.raises(ValueError, match="blocked"):
        sound_instrument(workstation, "slice-sampler")
    assert not registered(workstation.samples)
