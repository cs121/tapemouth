"""Imported MIDI files get the instruments that fit their parts."""

import pytest

import services.sound_library as library
from audio.midi_file import read_midi
from audio.patches import PATCHES
from models.arrangement import MidiNote
from models.instrument import Instrument
from models.sample_map import SampleMap, Zone
from services.midi_instruments import DRUM_PROGRAMS, KITS, PROGRAMS, WORDS, choose, instruments_for
from test_tracks_workspace import desk  # noqa: F401

FACTORY = {instrument.patch: (instrument, effects) for entries in PATCHES.values() for instrument, effects in entries}


@pytest.fixture(autouse=True)
def nothing_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "sounds_root", lambda: tmp_path / "sounds")


def played(channel, *pitches, program=None):
    change = bytes([0, 0xC0 | channel, program]) if program is not None else b""
    return change + b"".join(bytes([0, 0x90 | channel, pitch, 90, 0x60, 0x80 | channel, pitch, 0]) for pitch in pitches)


def titled(name, kind=3):
    return bytes([0, 0xFF, kind, len(name.encode())]) + name.encode()


def midi(*tracks):
    chunks = [track + b"\x00\xff\x2f\x00" for track in tracks]
    return (b"MThd" + (6).to_bytes(4, "big") + (1).to_bytes(2, "big") + len(chunks).to_bytes(2, "big") + (480).to_bytes(2, "big")
            + b"".join(b"MTrk" + len(chunk).to_bytes(4, "big") + chunk for chunk in chunks))


@pytest.fixture(autouse=True)
def without_plugins(tmp_path, monkeypatch):
    """test_plugin_patches.py covers the sounds of FM Six."""
    monkeypatch.setattr("audio.plugin_patches.instrument_folder", lambda: tmp_path)


def chosen(*tracks):
    return [instrument.patch for instrument, _ in instruments_for(read_midi(midi(*tracks)).parts)]


def recording(name, low, high):
    zones = [Zone(sample_id="a" * 64, low=low, high=high)]
    return {name: (Instrument(kind="sampler", patch=name, sample_map=SampleMap(name=name, zones=zones)), [])}


def test_every_program_has_a_sound():
    recorded = {name for pack in library.PACKS for name, _ in pack.patches}
    assert len(PROGRAMS) == 128 and all(0 <= program < 128 or program == -1 for _, program in WORDS)
    for names in (*PROGRAMS, *DRUM_PROGRAMS.values(), KITS):
        assert any(name in FACTORY or name in library.SUBSTITUTES for name in names) and set(names) <= FACTORY.keys() | recorded


def test_parts_follow_program_channel_and_name():
    assert chosen(played(0, 72, program=73), played(1, 40, program=33), played(2, 60, program=48), played(9, 36, 38)) == [
        "Synth Pan Flute", "Picked Bass", "Tape Strings", "Studio Kit"]
    assert chosen(played(9, 36, program=25)) == ["808 Kit"]
    # all channels in one track, and an instrument that changes in the middle
    assert chosen(played(0, 60, program=6) + played(1, 40, program=38) + played(0, 60, program=19)) == [
        "Synth Clav", "Synth Organ", "Analog Bass"]
    # the programs stand in a track of their own
    assert chosen(bytes([0, 0xC3, 56]), played(3, 70)) == ["Synth Horn Section"]


@pytest.mark.parametrize("name, patch", (
    ("E-Bass", "Picked Bass"), ("Bassoon", "Synth Pan Flute"), ("Streicher", "Tape Strings"), ("Schlagzeug", "Studio Kit"),
    ("Steel Drums", "Steel Drum"), ("Flöte", "Synth Pan Flute"), ("Organic", "House Piano"), ("", "House Piano")))
def test_a_name_helps_without_a_program(name, patch):
    assert chosen(titled(name) + played(0, 60)) == [patch]
    assert chosen(titled(name, 4) + played(0, 60, program=0)) == [patch]
    assert chosen(titled(name) + played(0, 60, program=81)) == ["Classic Lead"]


def test_recordings_come_first_when_they_have_the_notes():
    patches = FACTORY | recording("Violin Section", 55, 100) | recording("Cello Section", 36, 76)
    violins, cellos, both = read_midi(midi(*(played(0, *pitches, program=48) for pitches in ((60, 90), (40, 60), (40, 90))))).parts
    assert [choose(part, patches)[0].patch for part in (violins, cellos, both)] == [
        "Violin Section", "Cello Section", "Tape Strings"]


def test_chords_sound_on_a_solo_instrument():
    part = read_midi(midi(played(0, 72, 74, program=84))).parts[0]
    assert choose(part, FACTORY)[0].mode == FACTORY["Distorted Lead"][0].mode != "poly"
    part.notes = [MidiNote(pitch=pitch, start=0, length=1, velocity=90) for pitch in (60, 64)]
    assert choose(part, FACTORY)[0].mode == "poly" and FACTORY["Distorted Lead"][0].mode != "poly"


def test_import_creates_tracks_with_their_instruments(desk, tmp_path):  # noqa: F811
    view, path = desk.view, tmp_path / "Song.mid"
    path.write_bytes(midi(titled("Melody") + played(0, 72, program=73), played(1, 40, program=33), played(9, 36)))
    count = len(view.model.tracks)
    view.import_files([str(path)], -1, 0)
    assert [(track.name, track.instrument.patch) for track in view.model.tracks[count:]] == [
        ("Melody", "Synth Pan Flute"), ("Picked Bass", "Picked Bass"), ("Studio Kit", "Studio Kit")]
    path.write_bytes(midi(played(0, 72, program=73)))
    view.import_files([str(path)], count, 8)  # the selected track keeps its regions
    assert len(view.model.tracks) == count + 4 and len(view.model.tracks[count].clips) == 1
    view.timeline.imported.emit([str(path)], count + 1, 8)  # dropped on a track
    assert len(view.model.tracks) == count + 4
    assert view.model.tracks[count + 1].instrument.patch == "Picked Bass" and view.clip().name == "Song"
