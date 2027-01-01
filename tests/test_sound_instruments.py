"""Exercise the production bundles through Tapemouth's VST3 host, including offline recipe transfers."""

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QMenu

from audio.engine_plugins import Loaded, PluginRack, locations, registered
from audio.engine_process import PLUGIN_PARAMETERS, Message, shared
from audio.engine_session import render_mix
from audio.generators.registry import GENERATORS
from audio.plugin_catalog import PluginCatalog, instrument_folder, shipped_id
from audio.sound_instruments import INSTRUMENTS, instrument_state, sound_instrument
from models.arrangement import Arrangement, DrumChannel, MidiClip
from models.preset import ExportSettings
from models.processing import ExternalPlugin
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
    ("vintage-keys", "Drawbar 8'", 60), ("drum-synth", "Pad 1 Sweep", 36), ("analog-five", "Cutoff", 60),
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


@pytest.mark.parametrize("key", ["euclidean-drone", "vault-resonance", "helix"])
def test_export_preserves_the_plugin_tail_independently_of_the_internal_synth(tmp_path, key):
    ws = Workstation(tmp_path)
    model = song(sound_instrument(ws, key))
    model.tracks[0].clips[0].beats = 2
    settings = ExportSettings(sample_rate=48000, tail_seconds=0)
    audio = render_mix(model, ws.samples, settings)
    assert len(audio) > 64800
    assert np.abs(audio[60000:64800]).max() > 0.001
    assert np.abs(audio[-480:]).max() < 0.0001
    model.tracks[0].instrument.release = 1.5
    np.testing.assert_array_equal(audio, render_mix(model, ws.samples, settings))


def test_slice_auto_play_stops_at_region_end_even_with_export_tail(tmp_path):
    ws = Workstation(tmp_path)
    spec = sound_instrument(ws, "slice-sampler")
    pads = {f"pad{i}Hits": 0 for i in range(1, 17)}
    pads.update(pad1Hits=4, pad1Steps=16, pad1Decay=0.15, kit=0, sync=1, run=1, level=0.8)
    spec.state = instrument_state(spec.name, pads, [])
    model = song(spec, 100)
    model.tracks[0].clips[0].beats = 2
    audio = render_mix(model, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=2))
    assert len(audio) == 144000
    for at in (0, 24000):
        assert np.abs(audio[at:at + 1200]).max() > 0.1
    assert np.abs(audio[48000:]).max() < 0.0001


def test_vault_embedded_room_ir_has_no_extra_latency_and_survives_reload(tmp_path):
    ws = Workstation(tmp_path)
    spec = sound_instrument(ws, "vault-resonance")
    ir = np.zeros((12001, 2), dtype=np.float32)
    ir[0, 0] = ir[12000, 1] = 0.5
    controls = dict(textureMode=1, irMix=1, movement=0, activity=0, hall=0, space=0, attack=0.005)
    spec.state = instrument_state(spec.name, controls, [(16, "Two taps", (ir, 48000))])
    rack = PluginRack(ws.samples, shared())
    try:
        loaded = rack.load(spec, 0, 48000, True)
        assert loaded.latency == 0
        spec.state = loaded.read_state()
    finally:
        rack.close()
    model = song(spec, 45)
    audio = render_mix(model, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0))
    assert np.abs(audio[12000:12100, 0]).max() > 0.001
    assert np.abs(audio[:24000, 1]).max() < 1e-6
    np.testing.assert_allclose(audio[12000:48000, 0], audio[24000:60000, 1], atol=2e-6)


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


def test_slice_velocity_layers_boundaries_and_separate_stereo_buses(tmp_path):
    ws = Workstation(tmp_path)
    spec = sound_instrument(ws, "slice-sampler")
    samples = [(i, f"Sample {i}", (np.full((4800, 1), value), 48000))
               for i, value in ((0, 0.6), (1, -0.5), (120, 0.3))]
    spec.state = instrument_state(spec.name, dict(pad1Layers=1, pad1End=0.25, pad16Pan=1, run=0), samples)
    model = song(spec, 36)
    track = model.tracks[0]
    track.clips[0].notes = [note(36, 0, 0.1, 45), note(36, 0.5, 0.1, 110), note(51, 1, 0.1, 110)]
    settings = ExportSettings(sample_rate=48000, tail_seconds=0)
    stereo = render_mix(model, ws.samples, settings)
    assert stereo[100, 0] > 0.01 and stereo[12100, 0] < -0.01
    assert abs(stereo[3600, 0]) < 0.0001  # only the first quarter of the sample is used
    assert abs(stereo[24100, 0]) < 1e-6 and stereo[24100, 1] > 0.01  # pan may be one rounding step off
    track.drum_mix = {"Pad 1": DrumChannel(mute=True)}
    assert len(track.drum_channels) == 16
    split = render_mix(Arrangement.model_validate_json(model.model_dump_json()), ws.samples, settings)
    assert not split[:24000].any()
    np.testing.assert_allclose(split[24000:], stereo[24000:], atol=1e-6)
    track.drum_mix = {"Pad 1": DrumChannel(solo=True)}
    first = render_mix(model, ws.samples, settings)
    np.testing.assert_allclose(first + split, stereo, atol=1e-6)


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


def target(name):
    """The number under which a connection finds its dial: Control::codeOf in native/instruments/instrument.h."""
    code = 2166136261
    for letter in name.encode():
        code = (code ^ letter) * 16777619 & 0xffffffff
    return max(1, (code >> 16) ^ (code & 0xffff))


@pytest.mark.parametrize("bpm", [90, 150])
def test_drawn_curves_follow_the_song(tmp_path, bpm):
    workstation = Workstation(tmp_path)
    spec = sound_instrument(workstation, "vault-resonance")
    controls = dict(attack=0.005, hold=0, sustain=1, movement=0, activity=0, texture=0, hall=0, space=0, level=0,
                    mod1Source=1, mod1Target=target("level"), mod1Amount=0.8, curve1Length=3, curve1Smooth=0)
    controls |= {f"curve1Point{i + 1}": float(i < 8) for i in range(16)}  # open for the first half of every beat
    spec.state = instrument_state(spec.name, controls, [])
    model = song(spec, 57)
    model.bpm = bpm
    model.tracks[0].clips[0].notes[0].start = 0
    model.tracks[0].clips[0].notes[0].length = 4
    level = np.abs(render_mix(model, workstation.samples, ExportSettings())).max(axis=1)
    beat = RATE * 60 / bpm
    for k in range(4):
        open_, closed = (level[round((k + a) * beat):round((k + b) * beat)].max() for a, b in ((0.15, 0.45), (0.65, 0.95)))
        assert open_ > 0.01 and closed < 0.02 * open_


def test_material_takes_its_body_from_a_recording(tmp_path):
    workstation = Workstation(tmp_path)
    spec = sound_instrument(workstation, "material-resonator")
    seconds = np.arange(RATE) / RATE
    struck = sum(level * np.exp(-4 * seconds) * np.sin(2 * np.pi * hz * seconds) for hz, level in ((300, 0.4), (828, 0.3)))
    controls = dict(frequency=200, hardness=1, excitation=0, beating=0, strike=0, space=0)
    spec.state = instrument_state(spec.name, controls, [(0, "Struck", (struck[:, None].astype(np.float32), RATE))])
    rack = PluginRack(workstation.samples, shared())
    try:
        loaded = rack.load(spec, 0, RATE, True)
        assert loaded.latency == 0
        hidden = {control["name"] for control in loaded.controls if not control["automatable"]}
        assert {"Curve 1 Point 1", "Modulation 1 Target", "Modulation 1 Source"} <= hidden and "Modulation 1 Amount" not in hidden
    finally:
        rack.close()
    audio = render_mix(song(spec, 60), workstation.samples, ExportSettings())[RATE // 4:, 0][:RATE // 2]
    spectrum = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))
    loudest = {round(hz / 8) * 8 for hz in np.argsort(spectrum)[-2:] * RATE / len(audio)}
    assert loudest <= {200, 552} and spectrum[round(552 * len(audio) / RATE)] > 20 * spectrum[round(420 * len(audio) / RATE)]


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
    menu = next(menu for menu in window.menuBar().findChildren(QMenu) if menu.title() == "&Sound")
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
    assert not locations(workstation.samples)
    shipped = ExternalPlugin(plugin_id=shipped_id("Slice Sampler"), name="Slice Sampler")
    with pytest.raises(ValueError, match="blocked"):  # the Library knows it without registration
        PluginRack(workstation.samples, shared()).load(shipped, 0, RATE, True)


def test_drum_synth_pads_sound_once_and_on_their_own_strips(tmp_path):
    """Its main output already holds every pad."""
    ws = Workstation(tmp_path / "library")
    model = song(sound_instrument(ws, "drum-synth"), 36)
    track, settings = model.tracks[0], ExportSettings(tail_seconds=0)
    track.clips[0].notes = [note(36, 0, 0.5), note(38, 0, 0.5)]
    together = render_mix(model, ws.samples, settings)
    parts = []
    for pad in ("Pad 1", "Pad 3"):
        track.drum_mix = {pad: DrumChannel(solo=True)}
        parts.append(render_mix(model, ws.samples, settings))
    assert all(np.abs(part).max() > 0.02 for part in parts)
    first = slice(2 * RATE)  # a rendering ends when nothing rings any more
    np.testing.assert_allclose(parts[0][first] + parts[1][first], together[first], atol=1e-5)
