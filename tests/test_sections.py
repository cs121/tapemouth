"""Repeating, inserting and cutting sections of the whole song."""

import pytest

from audio.engine_session import render_mix
from gui.sections import rearrange
from models.arrangement import Arrangement, Marker, MidiClip, VolumePoint
from models.chords import parse_chord
from models.musical_time import MeterChange, TempoChange
from models.preset import ExportSettings
from test_tracks_workspace import desk, instrument_track, note  # noqa: F401


def song():
    clips = [MidiClip(name="Long", beats=12, notes=[note(60 + beat, beat, 1) for beat in range(12)]),
             MidiClip(name="Late", beat=12, beats=4, notes=[note(72, 0, 1)])]
    return Arrangement(bpm=120, tempos=[TempoChange(beat=4, bpm=90), TempoChange(beat=8, bpm=140)], meters=[MeterChange(beat=8, numerator=3, denominator=4)],
                       markers=[Marker(beat=4, name="Verse"), Marker(beat=12, name="End")], chords=[parse_chord("C", 0), parse_chord("F", 4), parse_chord("G", 8)],
                       tracks=[instrument_track(clips=clips, volume=[VolumePoint(beat=4, gain_db=0), VolumePoint(beat=8, gain_db=-8)])])


def heard(model):
    return sorted((round(clip.beat + start, 4), pitch) for clip in model.tracks[0].clips for start, _, pitch, _ in clip.played_notes())


def level(model, beat):
    points = [(p.beat, p.gain_db) for p in model.tracks[0].volume]
    before, after = [p for p in points if p[0] <= beat], [p for p in points if p[0] > beat]
    if not before or not after:
        return (before[-1:] or after[:1])[0][1]
    (a, x), (b, y) = before[-1], after[0]
    return x + (y - x) * (beat - a) / (b - a)


def test_repeat():
    model, old = song(), song()
    rearrange(model, "repeat", 4, 8)
    notes = heard(old)
    assert heard(model) == sorted([n for n in notes if n[0] < 8] + [(b + 4, p) for b, p in notes if b >= 4])
    assert [model.clock.bpm_at(beat) for beat in (0, 5, 9, 13)] == [120, 90, 90, 140]
    assert [model.clock.meter(beat) for beat in (5, 9, 13)] == [(4, 4), (4, 4), (3, 4)]
    assert [(m.beat, m.name) for m in model.markers] == [(4, "Verse"), (8, "Verse"), (16, "End")]
    assert [str(model.chord_at(beat).root) for beat in (1, 5, 9, 13)] == ["0", "5", "5", "7"]
    assert [level(model, beat) for beat in (4, 6, 8.01, 10, 14)] == pytest.approx([0, -4, 0, -4, -8], abs=0.1)
    Arrangement.model_validate(model.model_dump())


def test_silence_and_cut_are_opposites(desk):  # noqa: F811
    model, old = song(), song()
    rearrange(model, "silence", 6, 10)
    assert not [n for n in heard(model) if 6 <= n[0] < 10] and len(heard(model)) == len(heard(old))
    assert [model.clock.bpm_at(beat) for beat in (5, 9, 11, 12.5)] == [90, 90, 90, 140]
    rearrange(model, "cut", 6, 10)
    assert heard(model) == heard(old) and model.tempos == old.tempos and model.meters == old.meters and model.markers == old.markers
    assert [level(model, beat) for beat in (4, 6, 8, 12)] == pytest.approx([level(old, beat) for beat in (4, 6, 8, 12)], abs=0.1)
    start = song()
    rearrange(start, "cut", 0, 8)
    assert start.bpm == 140 and not start.tempos and (start.numerator, start.denominator) == (3, 4) and heard(start)[0] == (0, 68)

    view = desk.view
    view.set_model(song())
    desk.window.checkpoint()
    view.edit_section("cut")
    assert heard(view.model) == heard(old)  # nothing happens without a range
    view.set_range((4, 8), False)
    length = len(render_mix(view.model, desk.window.workstation.samples, ExportSettings(tail_seconds=0)))
    view.edit_section("repeat")
    assert view.timeline.time_range == (8, 12)
    longer = len(render_mix(view.model, desk.window.workstation.samples, ExportSettings(tail_seconds=0)))
    assert longer - length == pytest.approx(4 * 60 / 90 * 48000, rel=0.01)
    desk.window.undo()
    assert heard(view.model) == heard(old)
