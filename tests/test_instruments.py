"""Synthesizer, sampler, SFZ instruments, the recorded library and the instrument window."""

import hashlib
import json

from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

import services.sound_library as library
from audio.engine_session import render_mix
from audio.patches import PATCHES
from audio.plugin_patches import FM, MODELLED
from gui.loops import LOOPS
from audio.session import session_tracks
from audio.sampler import MAPS, detect_note, find_loop, map_files, note_in
from audio.samples.sample_loader import SampleLibrary
from audio.sfz import is_drum_kit, read_instrument
from audio.wavetables import LEVELS, table
from gui.instrument_window import InstrumentWindow
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.instrument import WAVETABLES, Instrument, Modulation
from models.layer import NoiseLayer
from models.preset import ExportSettings, SoundSpecification
from models.project import Project
from models.sample_map import Articulation, SampleMap, Zone
from packaging_hooks import default_sounds, modelled_sounds
from services.project_pack import sample_keys
from sound import listen
from test_tracks_workspace import desk  # noqa: F401 (a fixture)

RATE = 48000
PLAIN = dict(voices=1, osc_mix=0, cutoff=20000, attack=0.001, sustain=1, release=0.05, volume_db=0, velocity_track=0)
HELD = dict(kind="sampler", attack=0, sustain=1, release=0.02, volume_db=0)


@pytest.fixture
def samples(tmp_path):
    return SampleLibrary(tmp_path / "samples")


def write(path, frequency, seconds=0.5, level=0.5, rate=RATE):
    path.parent.mkdir(parents=True, exist_ok=True)
    time = np.arange(round(seconds * rate)) / rate
    sf.write(path, (level * np.sin(2 * np.pi * frequency * time)).astype(np.float32), rate, subtype="FLOAT")
    return path


def tone(samples, tmp_path, frequency, **options):
    return samples.import_arrangement_file(write(tmp_path / f"{frequency}.wav", frequency, **options), str(frequency))


def play(instrument, notes, samples, beats=8):
    """Two beats are one second. Notes are (pitch, start, length, velocity)."""
    clip = MidiClip(name="Notes", beats=beats, notes=[MidiNote(pitch=p, start=s, length=n, velocity=v) for p, s, n, v in notes])
    track = AudioTrack(name="Test", kind="instrument", instrument=instrument, clips=[clip])
    return np.array(render_mix(Arrangement(tracks=[track]), samples, ExportSettings(sample_rate=RATE, tail_seconds=1)))


def frequency(audio, start, seconds=0.15, near=None):
    part = audio[round(start * RATE):round((start + seconds) * RATE)].mean(axis=1)
    spectrum = np.abs(np.fft.rfft(part * np.hanning(len(part)), 1 << 18))
    if near is not None:
        spectrum[np.abs(np.arange(len(spectrum)) * RATE / (1 << 18) / near - 1) > 0.06] = 0
    return np.argmax(spectrum) * RATE / (1 << 18)


def cents(found, expected):
    return 1200 * np.log2(found / expected)


@pytest.mark.parametrize("waveform", ["sine", "saw", "wavetable", "string", "body"])
def test_oscillators_are_in_tune(waveform, samples):
    audio = play(Instrument(osc1=waveform, shape1=0.2, warp1=0.1, filter1="low 24", **PLAIN | {"cutoff": 700}), [(69, 0, 4, 100)], samples)
    assert abs(cents(frequency(audio, 0.2, 0.8, near=440), 440)) < 3


def test_oscillators_do_not_alias(samples):
    for osc, limit in ({"osc1": "wavetable", "table1": "Bright Stack"}, 1e-8), ({"osc1": "wavetable", "table1": "Sync Sweep"}, 1e-8), (
            {"osc1": "saw"}, 1e-8), ({"osc1": "square"}, 1e-8), ({"osc1": "triangle"}, 1e-8), ({"osc1": "saw", "drive": 0.4}, 3e-5):
        audio = play(Instrument(shape1=0.7, filter1="low 24", **osc, **PLAIN), [(93, 0, 4, 100)], samples)
        part = audio[4800:4800 + RATE].mean(axis=1)
        power = np.abs(np.fft.rfft(part * np.blackman(RATE))) ** 2
        bins = np.arange(len(power))
        harmonic = np.abs(bins - 1760 * np.round(bins / 1760)) < 8
        assert power[~harmonic & (bins > 30) & (bins < 18000)].sum() < limit * power.sum(), osc


def test_fm_and_hard_warps_do_not_alias(samples):
    fm = dict(fm=2, fm_ratio=1, fm_decay=8)
    for osc, limit in (dict(osc1="saw", **fm), 1e-6), (dict(osc1="square", **fm), 1e-6), (dict(osc1="wavetable", shape1=0.66, **fm), 1e-6), (
            dict(osc1="wavetable", shape1=0.66, warp_mode1="sync", warp1=0.77), 1e-6), (
            dict(osc1="wavetable", shape1=0.66, warp_mode1="pulse", warp1=0.5), 1e-6):
        audio = play(Instrument(**osc, **PLAIN), [(69, 0, 4, 127)], samples)
        power = np.abs(np.fft.rfft(audio[4800:4800 + RATE].mean(axis=1) * np.blackman(RATE))) ** 2
        bins = np.arange(len(power))
        harmonic = np.abs(bins - 440 * np.round(bins / 440)) < 8
        assert power[~harmonic & (bins > 30) & (bins < 18000)].sum() < limit * power.sum(), osc


def test_drive_leaves_no_offset(samples):
    bass = Instrument(osc1="saw", osc2="square", shape2=0.6, sub=0.5, drive=0.5, **PLAIN | {"osc_mix": 0.5, "cutoff": 900})
    audio = play(bass, [(48, 0, 8, 127)], samples)[RATE:3 * RATE].mean(axis=1)
    window = np.hanning(len(audio))
    assert abs((audio * window).sum() / window.sum()) < 0.003 * np.sqrt((audio ** 2).mean())


def test_every_factory_table_has_the_same_loudness():
    for name in WAVETABLES:
        levels = table(name)
        assert levels.shape[0] == LEVELS and np.isfinite(levels).all()
        assert np.abs(levels.mean(axis=2)).max() < 1e-3
        assert np.allclose(np.sqrt((levels[0] ** 2).mean(axis=1)), 0.45, atol=0.2)


def test_legato_glides_without_a_new_attack(samples):
    notes = [(60, 0, 4, 100), (72, 1, 1, 100)]
    for mode, middle in (("poly", 0), ("mono", 12), ("legato", 12)):
        audio = play(Instrument(osc1="sine", mode=mode, glide=0.1, **PLAIN), notes, samples)
        assert abs(cents(frequency(audio, 0.75, 0.2), 261.63) - 100 * middle) < 10 or mode == "poly"
        assert abs(cents(frequency(audio, 1.3, 0.2), 261.63)) < 10
        assert np.abs(np.diff(audio[:, 0], 2)).max() < 0.02  # no click


def test_modulation_moves_pitch_and_filter(samples):
    up = Instrument(osc1="sine", modulations=[Modulation(source="velocity", target="pitch", amount=0.7937005)], **PLAIN)
    assert abs(cents(frequency(play(up, [(60, 0, 4, 127)], samples), 0.2, 0.5), 261.63) - 1200) < 5
    dark = Instrument(osc1="saw", **PLAIN | {"cutoff": 200})
    bright = dark.model_copy(update={"modulations": [Modulation(source="key", target="cutoff", amount=1)]})
    edges = [np.abs(np.diff(play(one, [(96, 0, 2, 100)], samples)[:, 0])).max() for one in (dark, bright)]
    assert edges[1] > 3 * edges[0]


def test_zones_layers_turns_switches_and_release_sounds(samples, tmp_path):
    a, b, c, d = (tone(samples, tmp_path, f, seconds=n) for f, n in ((300, 0.5), (500, 0.5), (700, 0.5), (1100, 0.15)))
    fixed = dict(key_track=0, articulation=0)
    source = SampleMap(articulations=[Articulation(name="A", key=24), Articulation(name="B", key=25)], zones=[
        Zone(sample_id=a, turn=0, turns=2, high_velocity=100, **fixed), Zone(sample_id=b, turn=1, turns=2, high_velocity=100, **fixed),
        Zone(sample_id=c, low_velocity=101, **fixed), Zone(sample_id=c, key_track=0, articulation=1),
        Zone(sample_id=d, low=40, key_track=0, on_release=True)])
    notes = [(60, 0, 0.5, 90), (60, 1, 0.5, 90), (60, 2, 0.5, 90), (60, 3, 0.5, 120), (25, 3.9, 0.1, 90), (60, 4, 0.5, 90),
             (24, 4.9, 0.1, 90), (60, 5, 0.5, 90)]
    audio = play(Instrument(sample_map=source, **HELD), notes, samples)
    assert [round(frequency(audio, beat / 2 + 0.04), -1) for beat in range(6)] == [300, 500, 300, 700, 700, 500]
    assert all(round(frequency(audio, beat / 2 + 0.29), -1) == 1100 for beat in range(6))


def test_loop_holds_a_short_recording(samples, tmp_path):
    zone = Zone(sample_id=tone(samples, tmp_path, 480), loop="on", loop_start=10000, loop_end=15000)
    audio = play(Instrument(sample_map=SampleMap(zones=[zone]), **HELD), [(60, 0, 6, 127)], samples)[1000:140000].mean(axis=1)
    time = np.arange(len(audio)) / RATE
    waves = np.column_stack((np.sin(2 * np.pi * 480 * time), np.cos(2 * np.pi * 480 * time)))
    left = audio - waves @ np.linalg.lstsq(waves, audio, rcond=None)[0]
    assert (left ** 2).mean() < 1e-9 * (audio ** 2).mean()


def test_a_rate_change_keeps_the_pitch(samples, tmp_path):
    sample = tone(samples, tmp_path, 440, seconds=2, rate=44100)
    audio = play(Instrument(sample_id=sample, root=69, **HELD), [(81, 0, 1, 127)], samples)
    assert abs(cents(frequency(audio, 0.1, 0.3), 880)) < 3


def test_zones_check_their_ranges():
    for wrong in (dict(low=5, high=4), dict(turn=2, turns=2), dict(start=9, end=9), dict(loop="on"),
                  dict(loop="on", loop_start=100, loop_end=300, loop_fade=150)):
        with pytest.raises(ValidationError):
            Zone(sample_id="a" * 64, **wrong)
    with pytest.raises(ValidationError):
        SampleMap(zones=[Zone(sample_id="a" * 64, articulation=1)])


def test_files_spread_over_the_keyboard_by_name_and_pitch(samples, tmp_path):
    assert [note_in(name) for name in ("Piano_C4_v1", "bass-F#2-rr1", "Vox 60", "Pad")] == [60, 42, 60, None]
    files = [write(tmp_path / name, f) for name, f in (("Bell_C4_v1_rr1.wav", 261), ("Bell_C4_v1_rr2.wav", 261),
                                                       ("Bell_C4_v2.wav", 262), ("Bell_C5.wav", 523), ("unnamed.wav", 110))]
    source = map_files(files, samples)
    roots = {round(zone.root): (zone.low, zone.high) for zone in source.zones}
    assert roots == {45: (0, 52), 60: (53, 66), 72: (67, 127)}
    quiet = [zone for zone in source.zones if zone.root == 60 and zone.high_velocity < 127]
    assert [(zone.turn, zone.turns) for zone in quiet] == [(0, 2), (1, 2)]


def test_pitch_detection_and_loop_search():
    time = np.arange(3 * RATE) / RATE
    wave = sum(np.sin(2 * np.pi * 196 * n * time) / n for n in range(1, 6)) * np.minimum(1, time / 0.1)
    assert abs(detect_note(wave, RATE) - 55) < 0.05
    start, end, fade = find_loop(wave, RATE)
    assert abs(np.corrcoef(wave[start:start + 2000], wave[end:end + 2000])[0, 1]) > 0.99 and fade < start
    assert find_loop(wave * np.exp(-12 * time), RATE) is None


SFZ = """
/* a comment
   over lines */
#define $REL 0.4
<control> default_path=Samples\\ note_offset=0
<global> ampeg_release=$REL ampeg_attack=0.02 sw_default=c1
<master> sw_last=c1 sw_label=C1 Sustain
<group> #include "Data/soft.txt" lovel=1 hivel=80 <region> sample=soft 60.wav key=60 loop_mode=loop_continuous loop_start=4800 loop_end=9599
<group> lovel=81 seq_length=2
<region> sample=hard1.wav key=60 seq_position=1 volume=-6 tune=20
<region> sample=hard2.wav key=60 seq_position=2 pan=-50
<master> sw_last=c#1 sw_label=Pizz
<region> sample=pizz.wav lokey=c4 hikey=e4 pitch_keycenter=d4
<master>
<region> sample=up.wav key=60 trigger=release rt_decay=6
<region> sample=pedal.wav key=-1 on_locc64=64 on_hicc64=127
<region> sample=other.wav key=60 locc1=64
"""


def sfz_folder(folder):
    for name, tone_of in (("soft 60", 262), ("hard1", 262), ("hard2", 262), ("pizz", 294), ("up", 1000)):
        write(folder / "Samples" / f"{name}.wav", tone_of)
    (folder / "Data").mkdir()
    (folder / "Data" / "soft.txt").write_text("cutoff=900 // darker\n")
    (folder / "Test Strings.sfz").write_text(SFZ)
    return folder / "Test Strings.sfz"


def test_sfz_becomes_an_instrument(samples, tmp_path):
    path = sfz_folder(tmp_path / "kit")
    instrument = read_instrument(path, samples, credit="Me, CC0")
    source = instrument.sample_map
    assert (instrument.patch, instrument.attack, instrument.release, source.credit) == ("Test Strings", 0.02, 0.4, "Me, CC0")
    assert [(item.name, item.key) for item in source.articulations] == [("Sustain", 24), ("Pizz", 25)]
    soft, first, second, pizz, up = source.zones
    assert (soft.loop, soft.loop_start, soft.loop_end, soft.high_velocity, soft.articulation) == ("on", 4800, 9600, 80, 0)
    assert (first.turn, first.turns, second.turn, first.low_velocity) == (0, 2, 1, 81)
    assert first.gain_db == pytest.approx(-6) and first.root == pytest.approx(59.8) and second.pan == -0.5
    assert (pizz.low, pizz.high, pizz.root, pizz.articulation) == (60, 64, 62, 1)
    assert up.on_release and up.fall == 6 and up.articulation == -1
    assert not is_drum_kit(path)
    again = Instrument.model_validate_json(instrument.model_dump_json())
    assert again == instrument
    project = Project(sound=SoundSpecification(name="Kit", layers=[NoiseLayer()]), arrangement=Arrangement(tracks=[AudioTrack(name="A", kind="instrument", instrument=instrument.model_copy(
        update={"table1": "b" * 64}))]))
    assert set(sample_keys(project)) == {zone.sample_id for zone in source.zones} | {"b" * 64}


def test_sfz_refuses_absolute_paths(samples, tmp_path):
    path = tmp_path / "bad.sfz"
    path.write_text(r"<region> sample=\\server\secret.wav key=60")
    with pytest.raises(ValueError, match="outside"):
        read_instrument(path, samples)


def test_recorded_instrument_is_fetched_and_checked(samples, tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    sfz_folder(origin)
    write(origin / "Samples" / "unused.wav", 50)
    content = {path.relative_to(origin).as_posix(): path.read_bytes() for path in origin.rglob("*") if path.is_file()}
    asked = []

    def fetch(url, limit=0):
        if "api.github.com" in url:
            return json.dumps({"tree": [{"type": "blob", "path": name, "size": len(data), "sha": hashlib.sha1(
                b"blob %d\0" % len(data) + data).hexdigest()} for name, data in content.items()]}).encode()
        name = library.urllib.parse.unquote(url.split("/v1/")[1])
        asked.append(name)
        return content[name]

    monkeypatch.setattr(library, "fetch", fetch)
    pack = library.Pack("Test Strings", "a/b", "v1", "Me, CC0", (("Test Strings", "Test Strings.sfz"),), 1, "Strings")
    monkeypatch.setattr(library, "PACKS", (pack,))
    monkeypatch.setattr(library, "sounds_root", lambda: tmp_path / "sounds")
    sounds = library.SoundLibrary()
    assert not sounds.installed(pack)
    sounds.install(pack)
    assert sounds.installed(pack) and "Data/soft.txt" in asked and "Samples/unused.wav" not in asked
    patches = library.available_patches()
    assert [instrument.patch for instrument, _ in patches["Strings"]][:1] == ["Test Strings"]
    assert patches["Strings"][0][0].sample_map.credit == "Me, CC0, https://github.com/a/b"
    assert not (tmp_path / "sounds" / "downloads" / "Test Strings").exists()


def test_factory_patches_name_what_they_are():
    names = {instrument.patch for patches in PATCHES.values() for instrument, _ in patches}
    assert not names & {"Electric Piano", "Marimba", "Nylon Guitar", "Church Organ", "Brass Section", "Finger Bass"}
    recorded = {name for pack in library.PACKS for name, _ in pack.patches}
    assert not names & recorded and len(recorded) == len(library.PACKS)
    assert {pack.category for pack in library.PACKS} <= set(library.CATEGORIES) and set(PATCHES) <= set(library.CATEGORIES)


def test_live_keys_sound_like_the_timeline(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    source = SampleMap(articulations=[Articulation(name="A", key=24), Articulation(name="B", key=25)], zones=[
        Zone(sample_id=tone(samples, tmp_path, 262, seconds=2), articulation=0),
        Zone(sample_id=tone(samples, tmp_path, 700, seconds=2), key_track=0, articulation=1)])
    view.set_model(Arrangement(tracks=[AudioTrack(name="S", kind="instrument", instrument=Instrument(sample_map=source, **HELD))]))
    view.select_track(0)
    MAPS.load(view.track().instrument, samples)
    view.sound(lambda: view.live.note_on("a", 60, 127))
    assert abs(frequency(listen(desk.window, 0.4), 0.1) - 262) < 3
    view.live.note_off("a")
    view.live.note_on("switch", 25, 127)
    view.live.note_off("switch")
    view.live.note_on("a", 60, 127)
    assert abs(frequency(listen(desk.window, 0.4), 0.1) - 700) < 3
    view.live.note_off("a")
    assert np.abs(listen(desk.window, 0.4)[RATE // 5:]).max() < 1e-4


def test_playback_enters_a_held_note_in_the_middle(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    zone = Zone(sample_id=tone(samples, tmp_path, 480), loop="on", loop_start=10000, loop_end=15000)
    instrument = Instrument(sample_map=SampleMap(zones=[zone]), **HELD)
    clip = MidiClip(name="Notes", beats=8, notes=[MidiNote(pitch=60, start=0, length=8, velocity=127)])
    view.set_model(Arrangement(tracks=[AudioTrack(name="Test", kind="instrument", instrument=instrument, clips=[clip])]))
    view.play()
    desk.wait()
    desk.pull(0.2)
    view.seek(5)
    desk.pull(0.05)
    heard = desk.pull(0.5)
    assert abs(frequency(heard, 0.05, 0.4) - 480) < 2 and 0.45 < np.abs(heard).max() < 0.55


def test_instrument_window_edits_the_track(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    lead = next(entry[0] for entry in PATCHES["Lead"] if entry[0].patch == "Wavetable Lead")
    view.set_model(Arrangement(tracks=[AudioTrack(name="Lead", kind="instrument", instrument=lead)]))
    view.select_track(0)
    view.open_instrument(0)
    view.smart.open_window()
    window = view.smart.editor
    assert isinstance(window, InstrumentWindow) and window.isVisible()
    window.edit({"table1": "Growl"}, step=True)
    assert view.model.tracks[0].instrument.table1 == "Growl"
    window.parts[0].import_table(write(tmp_path / "cycle.wav", RATE / 2048, seconds=2048 * 4 / RATE))
    assert len(view.model.tracks[0].instrument.table1) == 64
    desk.window.undo()
    assert view.model.tracks[0].instrument.table1 == "Growl"
    count = len(lead.modulations)
    window.parts[-1].add.click()
    assert len(view.model.tracks[0].instrument.modulations) == count + 1

    sample = tone(samples, tmp_path, 440)
    view.load_patch(0, view.sampler(sample, "Tone"), ())
    page = window.parts[0]
    page.edit_zone({"loop": "on"}, step=True)
    zone = view.model.tracks[0].instrument.sample_map.zones[0]
    assert zone.loop == "on" and zone.loop_end > zone.loop_start
    page.edit_zone({"low": 80, "root": 69}, step=True)
    assert (page.zone.low, page.zone.high, page.zone.root) == (80, 127, 69)
    Zone.model_validate(page.zone.model_dump())
    view.load_patch(0, PATCHES["Drum Kit"][0][0], ())
    assert not window.isVisible()

def test_an_installed_recording_becomes_the_default(samples, tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)  # without the recordings of this folder
    monkeypatch.setattr("audio.plugin_patches.instrument_folder", lambda: tmp_path)  # without FM Six
    built_in = next(inst for inst, _ in PATCHES["Keys"] if inst.patch == library.SUBSTITUTES["Rhodes Piano"][1])
    assert library.default_patch("Keys")[0] is built_in and library.default_patch("Bass", "808 Sub")[0].patch == "808 Sub"
    zone = Zone(sample_id=tone(library.SoundLibrary().samples, tmp_path, 440), root=69)
    recorded = library.Patch(instrument=Instrument(patch=built_in.patch, sample_map=SampleMap(zones=[zone]), **HELD))
    path = library.SoundLibrary().patches / f"{built_in.patch}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(recorded.model_dump_json(), encoding="utf-8")
    assert library.default_patch("Keys")[0].kind == "sampler"
    assert session_tracks(Arrangement(), 1, 1, [1], players=("Keys",))[0].instrument.sample_map.zones == [zone]
    path.write_text("damaged", encoding="utf-8")
    library.parsed.cache_clear()
    assert library.default_patch("Keys")[0] is built_in

def test_recordings_that_come_with_the_program(samples, tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    shipped, own = library.SoundLibrary(tmp_path / "default-sounds"), library.SoundLibrary()
    for place, frequency in (shipped, 440), (own, 880):
        zone = Zone(sample_id=tone(place.samples, tmp_path, frequency), root=69)
        recorded = library.Patch(instrument=Instrument(patch="Warm Pad", sample_map=SampleMap(zones=[zone]), **HELD))
        place.patches.mkdir(parents=True)
        (place.patches / "Warm Pad.json").write_text(recorded.model_dump_json(), encoding="utf-8")
        found = [inst for inst, _ in library.available_patches()["Pad"] if inst.patch == "Warm Pad"]
        assert [inst.sample_map.zones for inst in found] == [[zone]] and library.default_patch("Pad", "Warm Pad")[0] == found[0]
        assert np.abs(play(found[0], [(69, 0, 1, 100)], samples)).max() > 0.01
    assert shipped.names() == ["Warm Pad"]

def test_a_recorded_instrument_replaces_its_substitute(samples, tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    computed, packs = {inst.patch for entries in PATCHES.values() for inst, _ in entries}, {pack.name for pack in library.PACKS}
    monkeypatch.setattr("audio.plugin_patches.instrument_folder", lambda: tmp_path)  # without FM Six
    hosted = {*(name for names in FM.values() for name in names), *MODELLED}
    assert {pack.name for pack in library.PACKS if pack.category != "Drum Kit"} == set(library.SUBSTITUTES)
    assert all(first in hosted and second in computed for first, second in library.SUBSTITUTES.values())
    assert not computed & packs and not hosted & (computed | packs)
    for name in (loop.patch[1] for loop in LOOPS if hasattr(loop, "patch")):
        assert name in computed or name in library.SUBSTITUTES, name
    own = library.SoundLibrary()
    own.patches.mkdir(parents=True)
    zone = Zone(sample_id=tone(own.samples, tmp_path, 440), root=69)
    recorded = library.Patch(instrument=Instrument(patch="Flute", sample_map=SampleMap(zones=[zone]), **HELD))
    assert library.default_patch("Winds & Brass", "Flute")[0].patch == "Synth Pan Flute"
    (own.patches / "Flute.json").write_text(recorded.model_dump_json(), encoding="utf-8")
    assert library.default_patch("Winds & Brass", "Flute")[0].patch == "Flute"
    assert "Flute" in {inst.patch for inst, _ in library.available_patches()["Winds & Brass"]}


def test_every_default_sound_replaces_a_computed_one():
    computed = {inst.patch: inst for entries in PATCHES.values() for inst, _ in entries}
    names = [name for sounds in default_sounds.SOUNDS.values() for name in sounds]
    assert len(names) == len(set(names)) and set(names) == set(computed)
    assert set(default_sounds.SOUNDS) <= {*default_sounds.SOURCES, *default_sounds.MADE, *default_sounds.MODELS}
    assert all(len(version) == 40 for _, version, _, _ in default_sounds.SOURCES.values())
    zones = [Zone(sample_id="0" * 64, low=low, high=low + 11, root=low + 6, turn=turn, turns=3) for low in (36, 48, 60) for turn in range(3)]
    wobble = default_sounds.melodic(computed["Growl Bass"], SampleMap(zones=default_sounds.stretched(zones)), "", -7, False)
    assert wobble.kind == "sampler" and wobble.lfo1_sync == "1/2" and {move.target for move in wobble.modulations} <= {"cutoff", "drive"}
    assert {(zone.low, zone.high, zone.turns) for zone in wobble.sample_map.zones} == {(0, 47, 2), (48, 59, 2), (60, 127, 2)}
    knock = Zone(sample_id="1" * 64, low=20, high=21, root=20)
    assert knock.sample_id not in {zone.sample_id for zone in default_sounds.stretched([knock, *zones])}


@pytest.mark.parametrize("name", ["organ-jazz", "toy-piano", "pan-flute", "whistle"])
def test_models_are_in_tune_and_loop_without_a_seam(name):
    root, _, _, sound, loop = list(modelled_sounds.recordings_of(name))[3]
    steady = sound[loop[0]:loop[1]] if loop else sound[:modelled_sounds.RATE]
    level, bins = np.abs(np.fft.rfft(steady)), np.fft.rfftfreq(len(steady), 1 / modelled_sounds.RATE)
    near = np.abs(bins - modelled_sounds.hertz(root)) < 0.03 * modelled_sounds.hertz(root)
    assert level[near].max() > 0.3 * level.max() and abs(12 * np.log2(bins[near][level[near].argmax()] / modelled_sounds.hertz(root))) < 0.1
    if loop:
        assert np.abs(np.diff(sound[loop[0] - 20:loop[0] + 20])).max() <= 1.05 * np.abs(np.diff(steady)).max()


def test_a_reduced_drum_keeps_its_dynamics(samples, tmp_path):
    hits = []
    for high, peak in ((50, 0.1), (100, 0.4), (127, 0.8)):
        sf.write(tmp_path / f"{high}.wav", peak * np.sin(np.arange(4800) / 9) * np.exp(-np.arange(4800) / 900), 48000)
        hits.append((high, [[SimpleNamespace(path=tmp_path / f"{high}.wav", gain=1.0)]]))
    gains = [layer.gains[0] for layer in default_sounds.piece(samples, 38, hits).layers]
    assert gains == sorted(gains) and gains[0] < 0.4 and gains[-1] == pytest.approx(1)
