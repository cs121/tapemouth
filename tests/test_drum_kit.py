"""Recorded drum kits: layers, alternating strokes, chokes, SFZ import and the designer."""

from copy import deepcopy
import hashlib
import os
from pathlib import Path
from time import time

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtWidgets import QDialog, QMessageBox

from audio.engine_session import render_mix
from audio.patches import Patch
from audio.samples.sample_loader import SampleLibrary
from audio.sfz import read_sfz
from audio.stream_cache import StreamCache, cache_for
from gui import drum_designer
from gui.arrangement_mixer import channel_level
from gui.drum_designer import DrumDesigner, layers_from
from models.arrangement import Arrangement, AudioTrack, MidiClip
from models.drum_kit import DrumHit, DrumKit, DrumLayer, DrumPiece
from models.instrument import Instrument, drum_group
from models.layer import NoiseLayer
from models.preset import ExportSettings, SoundSpecification
from models.project import Project
from services.project_pack import sample_keys
from services.sound_library import PACKS, Pack, SoundLibrary, download, inside_pack, needed, recordings
from sound import render_region
from test_tracks_workspace import RATE, desk, instrument_track, note


def tone(folder, name, level, seconds=0.5, rate=RATE):
    file = folder / name
    file.parent.mkdir(parents=True, exist_ok=True)
    sf.write(file, np.full((round(seconds * rate), 2), level, dtype=np.float32), rate, subtype="FLOAT")
    return file


@pytest.fixture
def samples(tmp_path):
    return SampleLibrary(tmp_path / "samples")


def play(kit, notes, samples, **update):
    clip = MidiClip(name="Beat", beats=4, notes=notes)
    return render_region(clip, Instrument(kind="drums", volume_db=0, drum_kit=kit, **update), 0.5, RATE, samples)[:, 0]


def kit_of(samples, folder, **piece):
    layers = [DrumLayer(high=high, track=0, hits=[
        DrumHit(samples=[samples.import_file(tone(folder, f"{high}_{turn}.wav", level + turn / 100))])
        for turn in range(2)]) for high, level in ((60, 0.1), (127, 0.4))]
    return DrumKit(pieces=[DrumPiece(note=42, name="Closed", layers=layers, stops=[46], **piece),
                           DrumPiece(note=46, name="Open", layers=layers, stops=[42])])


def test_layers_alternate_and_hats_choke(samples, tmp_path):
    kit = kit_of(samples, tmp_path)
    beat = play(kit, [note(42, 0, 1, 30), note(42, 1, 1, 30), note(42, 2, 1, 120), note(42, 3, 1, 30)], samples)
    # 0.5 s per beat and 0.5 s long strokes: each beat holds exactly one level.
    assert [round(float(beat[round((b + 0.5) * 0.5 * RATE)]), 3) for b in range(4)] == [0.1, 0.11, 0.4, 0.11]
    # The closed hat cuts the open one, the open one is not cut by silence.
    cut = play(kit, [note(46, 0, 1, 120), note(42, 0.5, 1, 30)], samples)
    assert cut[round(0.24 * RATE)] == pytest.approx(0.4, abs=1e-3)
    assert cut[round(0.3 * RATE)] == pytest.approx(0.1, abs=1e-3)
    assert not play(kit, [note(60, 0, 1, 120)], samples).any()  # keys without a drum stay silent


def test_tuning_damping_level_and_mics(samples, tmp_path):
    kit = kit_of(samples, tmp_path, tune=12, gain_db=-6)
    high = play(kit, [note(42, 0, 1, 30)], samples)
    assert high[round(0.1 * RATE)] == pytest.approx(0.05, abs=1e-3) and not high[round(0.3 * RATE):].any()
    damped = play(kit_of(samples, tmp_path, damp=0.8), [note(42, 0, 1, 30)], samples)
    assert damped[round(0.2 * RATE)] < 0.01 < damped[round(0.01 * RATE)]
    close, room = (samples.import_file(tone(tmp_path, name, level)) for name, level in (("c.wav", 0.2), ("r.wav", 0.1)))
    layer = DrumLayer(track=0, mics=[0, 1], gains=[1, 0.5], hits=[DrumHit(samples=[close, room])])
    both = DrumKit(mics=[{"name": "Close"}, {"name": "Room"}], pieces=[DrumPiece(note=36, layers=[layer])])
    assert play(both, [note(36, 0, 1, 100)], samples)[1000] == pytest.approx(0.25, abs=1e-3)
    dry = both.model_copy(update={"mics": [both.mics[0], both.mics[1].model_copy(update={"gain_db": -60})]})
    assert play(dry, [note(36, 0, 1, 100)], samples)[1000] == pytest.approx(0.2, abs=1e-3)
    with pytest.raises(ValueError):
        DrumKit(pieces=[DrumPiece(note=36, layers=[layer])])  # the second microphone is missing


def test_kit_travels_with_the_project_and_is_shared_by_undo(samples, tmp_path):
    kit = kit_of(samples, tmp_path)
    track = AudioTrack(name="Drums", kind="instrument", instrument=Instrument(kind="drums", drum_kit=kit))
    project = Project(sound=SoundSpecification(name="Kit", layers=[NoiseLayer()]), arrangement=Arrangement(tracks=[track]))
    assert set(sample_keys(project)) == set(samples.list_ids())
    assert deepcopy(track).instrument.drum_kit is kit
    assert Project.model_validate_json(project.model_dump_json()).arrangement.tracks[0].instrument.drum_kit == kit


def test_live_hats_choke(desk, tmp_path):
    view = desk.view
    kit = kit_of(desk.window.workstation.samples, tmp_path)
    view.set_model(Arrangement(tracks=[AudioTrack(name="Drums", kind="instrument", instrument=Instrument(
        kind="drums", drum_kit=kit, volume_db=0))]))
    view.select(0, -1)
    view.play_note("a", 46, 120)
    np.testing.assert_allclose(desk.pull(0.1)[-1], 0.4, atol=1e-3)
    view.play_note("s", 42, 30)
    np.testing.assert_allclose(desk.pull(0.1)[-1], 0.1, atol=2e-2)  # the open hat is gone


SFZ = """// Test kit
#define $SNARE 38
<control> set_cc101=127 set_cc102=0 set_cc103=63.5 set_cc4=100
<global> loop_mode=one_shot amplitude_oncc101=100
#include "maps/close.sfz"
<global> loop_mode=one_shot amplitude_oncc103=100
#include "maps/room.sfz"
<global> amplitude_oncc102=100
<region> key=38 sample=../Samples/off/muted.wav
<global>
<group> key=42 group=1 off_by=2 locc4=90
<region> sample=../Samples/close/hat closed.wav
<region> sample=../Samples/close/never.wav hicc4=95
<group> key=46 group=2
<region> sample=../Samples/close/hat open.wav
<region> key=20 trigger=release sample=../Samples/close/release.wav
"""


def write_kit(folder):
    for mic, level in (("close", 0.4), ("room", 0.2)):
        text = ["<group> key=$SNARE"]
        for layer, (low, high) in enumerate(((1, 63), (64, 127)), 1):
            for turn in (1, 2):
                name = f"snare vl{layer}_rr{turn}.wav"
                tone(folder / "Samples" / mic, name, level * layer / 2 + turn / 100)
                text.append(f"<region> sample=..\\Samples\\{mic}\\{name} lovel={low} hivel={high} "
                            f"seq_length=2 seq_position={turn} amp_velcurve_{high}=1")
        (folder / "Programs/maps").mkdir(parents=True, exist_ok=True)
        (folder / f"Programs/maps/{mic}.sfz").write_text("\n".join(text))
    for name in ("hat closed", "hat open"):
        tone(folder / "Samples/close", f"{name}.wav", 0.3 if "open" in name else 0.1)
    file = folder / "Programs/kit.sfz"
    file.write_text(SFZ)
    return file


def test_sfz_import(samples, tmp_path):
    file = write_kit(tmp_path / "kit")
    kit = read_sfz(file, samples)
    assert [piece.note for piece in kit.pieces] == [38, 42, 46] and [mic.name for mic in kit.mics] == ["close", "room"]
    snare, closed, opened = kit.pieces
    assert [(layer.high, layer.full, len(layer.hits)) for layer in snare.layers] == [(63, 63, 2), (127, 127, 2)]
    assert snare.layers[0].gains == pytest.approx([1, 0.5]) and closed.stops == [46] and opened.stops == []
    beat = play(kit, [note(38, 0, 1, 127), note(38, 1, 1, 127)], samples)
    assert beat[1000] == pytest.approx(0.41 + 0.21 / 2, abs=1e-3)
    assert beat[round(0.5 * RATE) + 1000] == pytest.approx(0.42 + 0.22 / 2, abs=1e-3)
    (tmp_path / "kit/Samples/close/hat open.wav").unlink()
    with pytest.raises(ValueError, match="missing"):
        read_sfz(file, samples)
    for path in (r"\\server\share\a.wav", "C:/a.wav", "/a.wav"):
        file.write_text(f"<region> key=36 sample={path}")
        with pytest.raises(ValueError, match="outside"):
            read_sfz(file, samples)


def test_a_pedal_hat_gets_a_closed_and_an_open_key(samples, tmp_path):
    for name, level in (("closed", 0.1), ("half", 0.2), ("open", 0.3)):
        tone(tmp_path, f"{name}.wav", level)
    (tmp_path / "kit.sfz").write_text("<global> key=42 loop_mode=one_shot\n<region> sample=open.wav hicc4=40\n"
                                      "<region> sample=half.wav locc4=41 hicc4=90\n<region> sample=closed.wav locc4=91")
    kit = read_sfz(tmp_path / "kit.sfz", samples)
    assert [(piece.note, piece.stops) for piece in kit.pieces] == [(42, [46]), (46, [42])]
    for key, level in ((42, 0.1), (46, 0.3)):
        assert play(kit, [note(key, 0, 1, 127)], samples)[1000] == pytest.approx(level, abs=1e-3)
    pack = Pack("Kit", "a/b", "0", "", (("Kit", "kit.sfz"),), 1)
    assert set(needed(pack, {"open.wav", "half.wav", "closed.wav"}, tmp_path)) == {"open.wav", "closed.wav"}


def test_numbered_files_become_layers(samples, tmp_path):
    files = [tone(tmp_path, f"snare_v{layer}_r{turn}.wav", layer / 10 + turn / 100, 0.1)
             for layer in (10, 2) for turn in (2, 1)]
    layers = layers_from(files, samples)
    assert [layer.high for layer in layers] == [64, 127] and [len(layer.hits) for layer in layers] == [2, 2]
    assert samples.load(layers[0].hits[0].samples[0])[0][0, 0] == pytest.approx(0.21)


def test_designer_records_and_edits_a_kit(desk, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(DrumDesigner, "exec", lambda self: opened.append(self) or QDialog.DialogCode.Accepted)
    monkeypatch.setattr("audio.drum_kit.VARIANTS", 1)
    view = desk.view
    view.insert_tracks([instrument_track(instrument=Instrument(kind="drums", kit="studio", patch="Studio Kit"),
                                         clips=[MidiClip(name="Beat", beats=4, notes=[note(38, 0, 1)])])])
    assert view.smart.kit.isVisibleTo(view.smart)
    drum_designer.edit_drum_kit(view, 0)
    desk.wait(lambda: opened)
    designer, track = opened[0], view.model.tracks[0]
    assert track.instrument.recorded and len(designer.pads) == 23
    synthetic, recorded = (Instrument(kind="drums", kit="studio", drum_kit=kit, volume_db=0)
                           for kit in (None, track.instrument.drum_kit))
    first, second = (render_region(MidiClip(name="M", beats=4, notes=[note(38, 0, 1, 127)]), instrument, 0.5, RATE,
                                   desk.window.workstation.samples) for instrument in (synthetic, recorded))
    assert np.abs(first[:RATE // 2] - second[:RATE // 2]).max() < 2e-3  # the loudest stroke is the synthetic drum
    designer.strike(38, 100)
    designer.knobs.edited.emit({"tune": 3.0})
    assert track.instrument.drum_kit.piece(38).tune == 3
    designer.replace_drum(38, [tone(tmp_path, "Mine.wav", 0.3)])
    assert len(track.instrument.drum_kit.piece(38).layers) == 1 and "1 velocity layer," in designer.about.text()
    designer.strike(39, 90)
    designer.hats.click()
    assert track.instrument.drum_kit.piece(39).stops == [42, 44, 46] and 39 in track.instrument.drum_kit.piece(46).stops
    designer.save_patch()
    assert "Studio Kit" in view.library.user_names()
    designer.remove_drum()
    assert track.instrument.drum_kit.piece(39) is None
    desk.window.undo()
    assert view.model.tracks[0].instrument.drum_kit.piece(39) is not None
    assert view.piano.drum_names == {} or 38 in view.piano.drum_names


def test_recorded_kits_in_the_library(desk, tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    asked = []
    monkeypatch.setattr("gui.library_panel.QMessageBox.question", lambda *args: asked.append(args[2]))
    library, panel = SoundLibrary(), desk.view.library
    kit = kit_of(library.samples, tmp_path).model_copy(update={"name": "Virtuosity Drums"})
    patch = Patch(instrument=Instrument(kind="drums", patch="Virtuosity Drums", drum_kit=kit))
    library.patches.mkdir(parents=True)
    (library.patches / "Virtuosity Drums.json").write_text(patch.model_dump_json(), encoding="utf-8")
    desk.view.add_instrument_track()
    panel.instrument = None
    panel.show_track(0, desk.view.track())
    panel.categories.setCurrentRow(next(i for i in range(panel.categories.count())
                                        if panel.categories.item(i).text() == "Drum Kit"))
    entries = [panel.entries.item(i) for i in range(panel.entries.count())]
    names = [item.text() for item in entries]
    assert [item.text() for item in entries if panel.downloaded_here(item)] == ["Virtuosity Drums"]
    assert names[0] == "Virtuosity Drums" and names[-1] == "Big Rusty Drums  ·  418 MB"
    panel.choose(panel.entries.item(len(names) - 1))
    assert "418 MB" in asked[0] and "CC0" in asked[0] and desk.window.worker is None  # nothing without a yes
    panel.choose(panel.entries.item(0))
    assert desk.view.track().instrument.drum_kit == kit
    desk.view.play_note("a", 42, 120)
    assert desk.pull(0.1)[-1, 0] > 0.1  # its recordings come from the shared folder


def test_a_downloaded_kit_can_be_deleted(desk, tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    asked, failed = [], []
    monkeypatch.setattr("gui.library_panel.QMessageBox.question", lambda *args: asked.append(args[2]) or QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(desk.window, "fail", failed.append)
    library, panel, cache = SoundLibrary(), desk.view.library, cache_for(desk.window.workstation.samples)
    kit = kit_of(library.samples, tmp_path)
    library.patches.mkdir(parents=True)

    def install(name, pieces):
        patch = Patch(instrument=Instrument(kind="drums", patch=name, drum_kit=kit.model_copy(update={"name": name, "pieces": pieces})))
        (library.patches / f"{name}.json").write_text(patch.model_dump_json(), encoding="utf-8")
        return patch.instrument

    whole, part = install("Virtuosity Drums", kit.pieces), install("Big Rusty Drums", [
        kit.pieces[0].model_copy(update={"layers": [DrumLayer(hits=kit.pieces[0].layers[0].hits)]})])
    desk.view.add_instrument_track(whole, [])
    desk.view.play_note("a", 42, 120)
    desk.pull(0.05)
    desk.view.live.warm_up([])
    desk.wait(lambda: len(list(cache.directory.glob("*/*.f32"))) == 4)  # every stroke is unpacked in the background
    panel.delete_download("Virtuosity Drums")
    assert "uses Virtuosity Drums" in failed[0] and not asked  # never what the open project plays
    desk.view.set_model(Arrangement())
    own = library.files("Virtuosity Drums", cache)
    unpacked = [path for path in own if path.suffix == ".f32"]
    assert unpacked and recordings(part).isdisjoint(path.name for path in own)
    panel.delete_download("Virtuosity Drums")
    assert "MB" in asked[0] and not any(path.exists() for path in unpacked) and failed == failed[:1] and library.names() == ["Big Rusty Drums"]
    left = {path.name for path in library.samples.directory.iterdir() if not path.suffix}
    assert left == recordings(part)
    assert library.load("Big Rusty Drums").instrument == part


def test_the_cache_keeps_what_was_used_last(tmp_path):
    cache = StreamCache(tmp_path / "cache")
    paths = [cache.file(name, lambda _: np.zeros((100, 2)))[0] for name in "abc"]
    for age, path in zip((30, 20, 10), paths):
        os.utime(path, (time() - age, time() - age))
    again = StreamCache(tmp_path / "cache")
    again.file("a", None)  # used again after the next start
    again.prune(1600)
    assert [Path(path).is_file() for path in paths] == [True, False, True]
    assert again.file("b", lambda _: np.zeros((50, 2)))[1] == 50


def test_parallel_downloads_share_new_folders(tmp_path, monkeypatch):
    data = b"recording"
    entry = (hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest(), len(data))
    monkeypatch.setattr("services.sound_library.fetch", lambda url: data)
    for turn in range(40):
        files = {f"Samples/tom_{number // 8}/rc/oh/{number}.flac": entry for number in range(32)}
        download(PACKS[1], list(files), files, tmp_path / str(turn))
        assert all((tmp_path / str(turn) / name).read_bytes() == data for name in files)


@pytest.mark.parametrize("name", ["", "../a.flac", "Samples/../../a.flac", "Samples\\..\\a.flac", "/a.flac",
                                  "C:/a.flac", "C:a.flac", "//server/share/a.flac", "Samples/a.flac:hidden"])
def test_downloads_stay_in_their_folder(name, tmp_path):
    with pytest.raises(ValueError, match="invalid path"):
        inside_pack(tmp_path, name)


def test_each_drum_has_its_own_channel(desk):
    view = desk.view
    kit = Instrument(kind="drums", patch="Kit")
    beat = [note(36, 0), note(42, 0), note(38, 1), note(49, 1)]
    view.set_model(Arrangement(tracks=[
        AudioTrack(name="Kit", kind="instrument", instrument=kit, clips=[MidiClip(name="Beat", beats=4, notes=beat)]),
        AudioTrack(name="Other", kind="instrument", instrument=kit, clips=[MidiClip(name="Beat", beats=4, notes=[note(36, 0)])])]))
    view.select(0, 0)
    track, samples = view.model.tracks[0], desk.window.workstation.samples
    render = lambda row=0: np.array(render_mix(view.model, samples, ExportSettings(), row))
    whole = render()

    view.toggle_drum_strips(0)
    mixer = view.mixer
    assert [group for _, group in mixer.drums] == ["Kick", "Snare", "Hi-Hat", "Toms", "Cymbals", "Percussion"]
    order = [mixer.strips.itemAt(i).widget() for i in range(mixer.strips.count() - 1)]
    assert order[:8] == [mixer.tracks[0], *mixer.drums.values(), mixer.tracks[1]]
    np.testing.assert_allclose(render(), whole, atol=1e-6)  # only the mixer changes, not the sound

    mixer.drums[0, "Kick"].mute.click()
    alone = Arrangement(tracks=[track.model_copy(update={"drum_mix": {}, "clips": [
        track.clips[0].model_copy(update={"notes": [n for n in beat if n.pitch != 36]})]})])
    without = np.array(render_mix(alone, samples, ExportSettings(), 0))
    np.testing.assert_allclose(render()[:len(without)], without, atol=1e-6)
    mixer.drums[0, "Kick"].mute.click()

    view.set_channel_value(("drum", (0, "Snare")), "gain_db", -6, None)
    view.insert_effect(("drum", (0, "Snare")), 0, "limiter", show=False)  # its look-ahead must not shift the other drums
    np.testing.assert_allclose(render()[:12000], whole[:12000], atol=1e-6)
    assert np.abs(render() - whole).max() > 0.01

    mixer.drums[0, "Snare"].solo.click()
    assert not np.abs(render()[:12000]).any()
    view.play()
    desk.wait()
    assert not np.abs(desk.pull(0.3)).any()  # a solo also silences the other tracks
    desk.pull(0.3)
    assert max(channel_level(view.playback, ("drum", (0, "Snare")))) > 0 == max(channel_level(view.playback, ("drum", (0, "Kick"))))
    desk.window.stop()
    view.show_live_instrument()
    view.live.open()
    desk.pull(1)  # the last stroke fades out
    view.live.play_note(36)  # the kick is silent, because the snare is on solo
    view.live.executor.submit(lambda: None).result()
    assert not np.abs(desk.pull(0.2)).any()
    view.live.play_note(38)
    view.live.executor.submit(lambda: None).result()
    assert np.abs(desk.pull(0.2)).max() > 0.01

    view.clear_switches("solo")
    view.toggle_drum_strips(0)
    assert not mixer.drums and track.drum_mix  # hidden, but the snare keeps its settings
    desk.window.undo()
    desk.window.undo()
    assert view.model.tracks[0].drum_mix["Snare"].solo


def test_untouched_drum_channels_vanish(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="Kit", kind="instrument", instrument=Instrument(kind="drums"))]))
    view.toggle_drum_strips(0)
    assert len(view.model.tracks[0].drum_mix) == 6
    view.toggle_drum_strips(0)
    assert not view.model.tracks[0].drum_mix
    assert drum_group(38) == "Snare" and drum_group(60, "Ride Bell") == "Cymbals" and drum_group(60) == "Percussion"
