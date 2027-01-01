"""Sounds of the Library that FM Six, Analog Five and Vintage Keys play. They stand in while recordings are not installed."""

from itertools import chain
import json

import numpy as np
import pytest

import services.sound_library as library
from audio.engine_plugins import known, registry
from audio.engine_session import render_mix
from audio.patches import Patch
from audio.plugin_catalog import instrument_folder, shipped_id
from audio.plugin_patches import FM, plugin_patches
from gui.loops import LOOPS
from gui.track_icons import track_icon
from models.arrangement import Arrangement, AudioTrack, MidiClip
from models.instrument import Instrument
from models.preset import ExportSettings
from services.generation import Workstation
from test_midi_instruments import midi, played, titled
from test_tracks_workspace import desk, note  # noqa: F401 (a fixture)

pytestmark = pytest.mark.skipif(not (instrument_folder() / "FM Six.vst3").exists(), reason="python native/build.py")


@pytest.fixture(autouse=True)
def nothing_installed(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)


def heard(patch, samples, pitch=60):
    instrument, effects = patch
    track = AudioTrack(name="Part", kind="instrument", instrument=instrument, effects=effects,
                       clips=[MidiClip(name="Part", beats=2, notes=[note(pitch, 0, 1)])])
    return render_mix(Arrangement(bpm=120, tracks=[track]), samples, ExportSettings())


def test_every_sound_plays_in_an_empty_installation(tmp_path):
    samples = Workstation(tmp_path / "data").samples
    levels = {patch[0].patch: 20 * np.log10(np.abs(heard(patch, samples)).max() + 1e-9) for patch in chain(*plugin_patches().values())}
    assert len(levels) == 116 and all(-22 < level < -3 for level in levels.values()), levels
    assert not registry(samples).exists()  # no scan and no registration


def test_presets_differ_from_the_initial_sound(tmp_path):
    """A name the plug-in does not know would leave every sound the same."""
    samples = Workstation(tmp_path / "data").samples
    sounds = [heard(patch, samples)[:30000] for patch in plugin_patches()["Mallets"]]
    assert all(np.abs(a - b).max() > 0.01 for number, a in enumerate(sounds) for b in sounds[:number])


def test_a_missing_recording_is_played_by_the_closest_sound(tmp_path, monkeypatch):
    assert library.default_patch("Winds & Brass", "Flute")[0].patch == "FM Flute"
    assert library.default_patch("Keys")[0].hosted.name == "Vintage Keys"
    names = {category: [instrument.patch for instrument, _ in entries] for category, entries in library.available_patches().items()}
    assert all(names[category][:len(sounds)] == list(sounds) for category, sounds in FM.items() if category != "Keys")
    monkeypatch.setattr("audio.plugin_patches.instrument_folder", lambda: tmp_path)
    assert library.default_patch("Winds & Brass", "Flute")[0].patch == "Synth Pan Flute"


def test_a_track_takes_over_the_plug_in():
    instrument, effects = library.default_patch("Mallets", "Marimba")
    track = AudioTrack(name="Marimba", kind="instrument", instrument=instrument, effects=effects)
    assert track.plugin_instrument.plugin_id == shipped_id("FM Six") and track.instrument.hosted is None
    assert instrument.hosted is not None and track.plugin_instrument is not instrument.hosted  # the Library keeps its own
    again = AudioTrack.model_validate_json(track.model_dump_json())
    assert again == track and track_icon(track) == "pad"
    track.play(Instrument(patch="Plain"))
    assert track.plugin_instrument is None and track.instrument.patch == "Plain"


def test_a_registered_plug_in_keeps_its_place(tmp_path):
    samples = Workstation(tmp_path / "data").samples
    registry(samples).parent.mkdir(parents=True, exist_ok=True)
    registry(samples).write_text(json.dumps({"a" * 32: ["C:/Other.vst3", "1"]}), encoding="utf-8")
    found = known(samples)
    assert found["a" * 32] == ["C:/Other.vst3", "1"] and found[shipped_id("FM Six")][0].endswith("FM Six.vst3")


def test_the_library_loads_and_saves_a_hosted_sound(desk, monkeypatch):  # noqa: F811
    view, panel = desk.view, desk.view.library
    view.add_instrument_track(*library.default_patch("Mallets", "Marimba"))
    row = view.selection[0]
    track = view.model.tracks[row]
    assert track.uid and (track.name, track.plugin_instrument.name) == ("FM Marimba", "FM Six")
    panel.show_track(row, track)
    monkeypatch.setattr("gui.library_panel.QInputDialog.getText", lambda *_, **__: ("My Marimba", True))
    panel.save()
    saved = Patch.model_validate_json((panel.folder / "My Marimba.json").read_bytes())
    assert saved.instrument.hosted.state and saved.instrument.hosted.plugin_id == shipped_id("FM Six")
    view.load_patch(row, Instrument(patch="Plain"), ())
    assert view.model.tracks[row].plugin_instrument is None
    view.load_patch(row, saved.instrument, saved.effects)
    track = view.model.tracks[row]
    assert (track.name, track.instrument.patch, track.plugin_instrument.name) == ("My Marimba", "My Marimba", "FM Six")


def test_a_loop_lands_on_a_track_with_a_library_sound(desk):  # noqa: F811
    view = desk.view
    view.add_instrument_track(*library.default_patch("Mallets", "Marimba"))
    row, count = view.selection[0], len(view.model.tracks)
    melodic = next(loop for loop in LOOPS if hasattr(loop, "patch") and not loop.drums)
    view.insert_loop(melodic.name, row, 0)
    desk.wait(lambda: view.model.tracks[row].clips)
    assert len(view.model.tracks) == count and view.model.tracks[row].instrument.patch == "FM Marimba"


def test_midi_files_play_fm_sounds_without_recordings(desk, tmp_path):  # noqa: F811
    path = tmp_path / "Song.mid"
    path.write_bytes(midi(titled("Melody") + played(0, 72, program=73), titled("E-Bass") + played(1, 40)))
    count = len(desk.view.model.tracks)
    desk.view.import_files([str(path)], -1, 0)
    assert [(track.name, track.instrument.patch, track.plugin_instrument.name) for track in desk.view.model.tracks[count:]] == [
        ("Melody", "FM Flute", "FM Six"), ("E-Bass", "FM Solid Bass", "FM Six")]
