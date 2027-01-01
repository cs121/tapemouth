"""The bundled VST3 effects in Tapemouth: loading, delay, side chain and the insert menu."""

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtWidgets import QMenu

from audio.engine_plugins import PluginRack
from audio.engine_process import shared
from audio.engine_session import render_mix
from audio.plugin_catalog import instrument_folder
from audio.sound_instruments import SOUND_EFFECTS, sound_effect
from models.arrangement import Arrangement, AudioClip, AudioTrack
from models.preset import ExportSettings
from models.processing import Effect
from services.generation import Workstation
from test_tracks_workspace import RATE, desk

pytestmark = pytest.mark.skipif(not instrument_folder().is_dir(), reason="python native/build.py")
KEY = "c" * 32
NAMES = [name for group in SOUND_EFFECTS.values() for name in group]
LISTENING = {"Chord Vocoder", "Track Unmasker", "Linear EQ", "Multi Dynamics", "Ring Shifter", "Vocal Rider", "Phase Align"}


def recording(samples, folder, sound, name):
    path = folder / f"{name}.wav"
    sf.write(path, sound, RATE, subtype="FLOAT")
    return AudioClip(name=name, sample_id=samples.import_file(path), duration=len(sound) / RATE)


@pytest.fixture
def music(tmp_path):
    workstation = Workstation(tmp_path / "data")
    time = np.arange(3 * RATE) / RATE
    voice = sum(np.sin(2 * np.pi * 226 * n * time) / n for n in range(1, 20)) * 0.1
    noise = np.random.default_rng(3).normal(0, 0.05, len(time))
    clips = {name: recording(workstation.samples, tmp_path, sound.astype(np.float32), name)
             for name, sound in (("voice", voice), ("noise", noise))}
    return workstation, clips


def controls(workstation, spec):
    rack = PluginRack(workstation.samples, shared())
    try:
        return rack.load(spec, 0, RATE, False)
    finally:
        rack.close()


def played(workstation, clip, *effects, key=None):
    tracks = [AudioTrack(name="A", effects=list(effects), clips=[clip])]
    if key is not None:
        tracks.append(AudioTrack(name="Key", uid=KEY, clips=[key], mute=True))
    return render_mix(Arrangement(tracks=tracks), workstation.samples, ExportSettings())[:, 0]


def effect(spec, values={}, **more):
    return Effect(kind="external", mix=1, **more, plugin=spec.model_copy(update={"parameters": dict(values)}))


@pytest.mark.parametrize("name", NAMES)
def test_effect_loads_and_its_delay_is_made_up_for(music, name):
    workstation, clips = music
    spec = sound_effect(workstation, name)
    loaded = controls(workstation, spec)
    assert not loaded.instrument and loaded.sidechain == (name in LISTENING)
    assert {"Mix", "Output", "Curve 1 Rate"} <= set(loaded.names)
    dry = played(workstation, clips["voice"])
    untouched = played(workstation, clips["voice"], effect(spec, {"Mix": 0.0}))
    np.testing.assert_allclose(untouched[:2 * RATE], dry[:2 * RATE], atol=1e-5)
    wet = played(workstation, clips["voice"], effect(spec))
    assert np.isfinite(wet).all() and np.abs(wet[RATE:2 * RATE]).max() > 0.01


def test_voice_is_drawn_to_the_note(music):
    workstation, clips = music
    spec = sound_effect(workstation, "Voice Tuner")
    before = played(workstation, clips["voice"])
    after = played(workstation, clips["voice"], effect(spec, {"Glide": 0.0, "Humanize": 0.0}))
    spectrum = lambda sound: np.abs(np.fft.rfft(sound[RATE:2 * RATE] * np.hanning(RATE)))[150:300].argmax() + 150
    assert (spectrum(before), spectrum(after)) == (226, 220)


def test_room_is_made_only_for_the_other_track(music):
    workstation, clips = music
    spec = sound_effect(workstation, "Track Unmasker")
    dry = played(workstation, clips["noise"], key=clips["voice"])
    alone = played(workstation, clips["noise"], effect(spec), key=clips["voice"])
    np.testing.assert_allclose(alone[RATE:2 * RATE], dry[RATE:2 * RATE], atol=1e-3)  # nothing chosen: it hears itself
    room = played(workstation, clips["noise"], effect(spec, {"Mode": 1.0, "Depth": 1.0}, sidechain=KEY), key=clips["voice"])

    def energy(sound, low, high):
        return np.sum(np.abs(np.fft.rfft(sound[RATE:2 * RATE])[low:high]) ** 2)

    assert energy(room, 400, 2000) < 0.7 * energy(dry, 400, 2000)
    assert energy(room, 12000, 20000) > 0.9 * energy(dry, 12000, 20000)


def test_insert_from_the_slot_menu(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="A")]))
    menu = QMenu()
    view.fill_sound_effects(menu, ("track", 0), 0)
    assert [action.text() for action in menu.actions()] == list(SOUND_EFFECTS)
    entries = {action.text(): action for group in menu.findChildren(QMenu) for action in group.actions()}
    assert list(entries) == NAMES
    assert all(action.toolTip() != action.text() for action in entries.values())
    entries["Beat Bender"].trigger()
    desk.wait()
    inserted = view.model.tracks[0].effects[0]
    assert inserted.kind == "external" and inserted.plugin.name == "Beat Bender"
