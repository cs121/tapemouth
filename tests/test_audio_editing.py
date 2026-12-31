"""Stretching, transposing, tempo following, drifting beats and stems."""

import numpy as np
import pytest
import soundfile as sf

from audio.region_stretch import material, restretched
from audio.samples.sample_loader import SampleLibrary
from audio.samples.time_pitch import MODES, stretch, transpose
from audio.stems import STEMS, separate
from audio.tempo import is_steady, track_beats
from models.arrangement import Arrangement, AudioClip, AudioTrack, SampleEdit
from test_tracks_workspace import RATE, desk  # noqa: F401

NOTES = (110, 164.8, 220, 277.2, 330, 1318)


def chord(seconds=4):
    time = np.arange(seconds * RATE) / RATE
    tone = 0.1 * sum(np.sin(2 * np.pi * f * time + f) for f in NOTES)
    return np.stack((tone, np.roll(tone, 40)), axis=1)


def drums(places, seconds):
    rng, data = np.random.default_rng(1), np.zeros((round(seconds * RATE), 2))
    for number, place in enumerate(places):
        first, time = round(place * RATE), np.arange(4800) / RATE
        hit = np.sin(2 * np.pi * (60 if number % 2 == 0 else 190) * time) + (0.2 if number % 2 == 0 else 0.8) * rng.normal(size=4800)
        part = data[first:first + 4800]
        part += (0.4 * hit * np.exp(-40 * time))[:len(part), None]
    return data


def purity(data, notes):
    """Level of the notes over everything else in dB."""
    part = data[RATE:RATE + 2 * RATE, 0]
    power, wanted = np.abs(np.fft.rfft(part * np.hanning(len(part)))) ** 2, np.zeros(len(part) // 2 + 1, bool)
    for note in notes:
        place = round(note * len(part) / RATE)
        wanted[place - 8:place + 9] = True
    return 10 * np.log10(power[wanted].sum() / power[~wanted].sum())


def test_chords_stay_clean_when_they_are_stretched_or_transposed():
    source = chord()
    assert purity(stretch(source, 1.37, RATE, "polyphonic"), NOTES) > 35
    assert purity(transpose(source, 3, RATE, "polyphonic"), [note * 2 ** 0.25 for note in NOTES]) > 35
    for mode in MODES:
        for factor in (0.5, 0.83, 1.6):
            assert len(stretch(source, factor, RATE, mode)) == round(len(source) * factor), mode


def test_strokes_stay_sharp():
    places = np.arange(0.25, 3.9, 0.25)
    source = drums(places, 4)
    for mode in ("polyphonic", "rhythmic"):
        result = stretch(source, 1.37, RATE, mode)
        for place in places[1:-1]:
            at = round(place * 1.37 * RATE)
            before, after = result[at - 960:at - 144], result[at - 144:at + 1440]
            assert (before ** 2).sum() < 0.03 * (after ** 2).sum(), mode


def test_a_voice_keeps_its_vowels():
    time = np.arange(3 * RATE) / RATE
    formants = lambda f: sum(a * np.exp(-((f - c) / b) ** 2) for c, b, a in ((700, 110, 1), (1150, 130, 0.6)))  # noqa: E731
    voice = 0.2 * sum(formants(130 * k) * np.sin(2 * np.pi * 130 * k * time) for k in range(1, 15))[:, None]

    def centre(data, pitch):
        spectrum = np.abs(np.fft.rfft(data[RATE:2 * RATE, 0] * np.hanning(RATE)))
        partials = pitch * np.arange(1, 12)
        levels = np.array([spectrum[int(p) - 15:int(p) + 16].max() for p in partials]) ** 2
        return (partials * levels).sum() / levels.sum()

    for semitones in (4, -4):
        pitch = 130 * 2 ** (semitones / 12)
        ideal = 0.2 * sum(formants(pitch * k) * np.sin(2 * np.pi * pitch * k * time) for k in range(1, 15))[:, None]
        wanted = centre(ideal, pitch)
        natural, plain = (abs(centre(transpose(voice, semitones, RATE, mode), pitch) - wanted) for mode in ("monophonic", ""))
        assert natural < 0.5 * plain, (semitones, natural, plain)


def test_material_is_recognised():
    time = np.arange(4 * RATE) / RATE
    voice = 0.2 * sum(np.sin(2 * np.pi * 180 * k * time + 0.1 * np.sin(2 * np.pi * 5 * time)) / k for k in range(1, 8))[:, None]
    assert material(voice, RATE) == "monophonic"
    assert material(chord(), RATE) == "polyphonic"
    assert material(drums(np.arange(0.2, 3.8, 0.25), 4), RATE) == "rhythmic"


@pytest.fixture
def library(tmp_path):
    return SampleLibrary(tmp_path / "library")


def add(library, path, data):
    sf.write(path, data, RATE, subtype="FLOAT")
    return library.import_arrangement_file(path)


def test_stretching_again_starts_with_the_first_recording(tmp_path, library):
    sample = add(library, tmp_path / "a.wav", chord())
    clip = AudioClip(name="A", sample_id=sample, duration=4, algorithm="auto", source_start=1, source_end=3, fade_in=0.5)
    longer, _ = restretched(clip, 1.5, library)
    assert (longer.duration, longer.source_start, longer.end, longer.fade_in) == pytest.approx((6, 1.5, 4.5, 0.75), abs=1e-3)
    back, _ = restretched(longer, 1 / 1.5, library)
    assert back.sample_id == sample and (back.source_start, back.end) == pytest.approx((1, 3), abs=1e-3)
    edited = longer.model_copy(update={"sample_edits": [SampleEdit(kind="silence", start=0, end=RATE)]})
    anew, _ = restretched(edited, 0.5, library)
    assert anew.origin.sample_id not in (sample, longer.sample_id) and not anew.sample_edits
    with pytest.raises(ValueError, match="five times"):
        restretched(clip, 6, library)


def test_region_follows_the_project_tempo_in_one_undo_step(tmp_path, desk):  # noqa: F811
    view, samples = desk.view, desk.window.workstation.samples
    sample = add(samples, tmp_path / "a.wav", drums(np.arange(0, 4, 0.5), 4))
    clips = [AudioClip(name="Loop", sample_id=sample, duration=4, algorithm="auto"),
             AudioClip(name="Other", sample_id=sample, duration=4, beat=20, algorithm="auto")]
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="T", clips=clips)]))
    desk.window.checkpoint()
    view.select(0, 0)
    view.follow_tempo()
    assert view.clip().follow_bpm == pytest.approx(120)
    view.set_project_field("bpm", 100)
    desk.wait(lambda: view.model.tracks[0].clips[0].sample_id != sample)
    followed, other = view.model.tracks[0].clips
    assert followed.length == pytest.approx(4.8, abs=1e-3) and view.model.clip_beats(followed) == pytest.approx(8, abs=1e-3)
    assert other.sample_id == sample and other.length == 4
    desk.window.undo()
    assert view.model.bpm == 120 and view.model.tracks[0].clips[0].sample_id == sample


def test_beats_of_a_drifting_recording():
    tempi = np.linspace(90, 125, 90)
    beats = np.concatenate(([0.4], 0.4 + np.cumsum(60 / tempi)))
    found = track_beats(drums(beats, beats[-1] + 1), RATE)
    assert len(found) == len(beats) and np.abs(found - beats).max() < 0.012
    assert not is_steady(found)
    even = np.arange(0.3, 30, 0.5)
    assert is_steady(track_beats(drums(even, 31), RATE))
    assert track_beats(np.random.default_rng(0).normal(size=(20 * RATE, 2)) * 0.1, RATE) is None


def test_project_and_region_meet_at_drifting_beats(tmp_path, desk):  # noqa: F811
    view, samples = desk.view, desk.window.workstation.samples
    beats = np.concatenate(([0.4], 0.4 + np.cumsum(60 / (110 + 8 * np.sin(np.arange(60) / 9)))))
    sample = add(samples, tmp_path / "a.wav", drums(beats, beats[-1] + 1))
    clip = AudioClip(name="Live", sample_id=sample, duration=samples.arrangement_overview(sample)[0], algorithm="rhythmic", beat=4)
    model = Arrangement(bpm=110, tracks=[AudioTrack(name="T", clips=[clip])])
    view.set_model(model)
    desk.window.checkpoint()
    view.select(0, 0)
    view.tempo_from_region()
    desk.wait(lambda: view.model.tempos)
    clock, start = view.model.clock, view.model.clock.seconds(view.clip().beat)
    places = np.array([clock.beat(start + second) for second in beats])
    assert np.abs(places[::4] - np.round(places[::4])).max() < 0.03
    assert np.abs(places - np.round(places)).max() < 0.15
    desk.window.undo()
    view.select(0, 0)
    view.region_to_tempo()
    desk.wait(lambda: view.clip() is not None and view.clip().flex_time)
    region = view.clip()
    targets = np.array([marker.target for marker in region.flex_time]) - region.source_start
    grid = (targets - targets[0]) * 110 / 60
    assert len(targets) >= len(beats) - 2 and np.abs(grid - np.round(grid)).max() < 0.02


def test_stems_add_up_and_take_the_mix_apart(tmp_path, desk):  # noqa: F811
    seconds = 6
    beat, tones = drums(np.arange(0.25, 5.9, 0.25), seconds), chord(seconds) * 1.5
    tones[:, 1] = np.roll(tones[:, 1], 400)
    stems = separate(beat + tones, RATE)
    np.testing.assert_allclose(stems.sum(axis=0), beat + tones, atol=1e-9)

    def closeness(wanted, found):
        return 10 * np.log10((wanted ** 2).sum() / ((found - wanted) ** 2).sum())

    assert closeness(tones, stems[1:].sum(axis=0)) > closeness(tones, beat + tones) + 6
    time = np.arange(seconds * RATE) / RATE
    voice = 0.1 * sum(np.sin(2 * np.pi * 262 * k * time + 0.35 * k * np.sin(2 * np.pi * 5.5 * time)) / k for k in range(1, 9))[:, None]
    voice = np.repeat(voice, 2, axis=1)
    parts = separate(beat + tones + voice, RATE)
    print("voice", closeness(voice, parts[2]), closeness(voice, beat + tones + voice))
    assert closeness(voice, parts[2]) > closeness(voice, beat + tones + voice) + 6

    view, samples = desk.view, desk.window.workstation.samples
    sample = add(samples, tmp_path / "mix.wav", beat + tones)
    view.set_model(Arrangement(tracks=[AudioTrack(name="Mix", clips=[AudioClip(name="Mix", sample_id=sample, duration=seconds, beat=3)])]))
    desk.window.checkpoint()
    view.select(0, 0)
    from test_stem_model import with_dialog
    with_dialog(view.separate_stems, lambda dialog: (dialog.method.setCurrentIndex(1), dialog.begin()))
    names = [track.name for track in view.model.tracks]
    assert names[0] == "Mix" and names[1] == "Drums" and set(names[1:]) <= set(STEMS)
    assert view.model.tracks[0].clips[0].mute and all(track.clips[0].beat == 3 for track in view.model.tracks[1:])
    desk.window.undo()
    assert len(view.model.tracks) == 1 and not view.model.tracks[0].clips[0].mute


def test_changes_during_the_work_are_kept(tmp_path, desk):  # noqa: F811
    view, samples = desk.view, desk.window.workstation.samples
    sample = add(samples, tmp_path / "a.wav", drums(np.arange(0, 2, 0.5), 2))
    clips = [AudioClip(name=name, sample_id=sample, duration=2, beat=beat) for name, beat in (("A", 0), ("B", 8))]
    view.set_model(Arrangement(tracks=[AudioTrack(name="T", clips=clips)]))
    desk.window.checkpoint()
    view.stretch_region(0, 1, 6)
    view.model.tracks[0].clips.pop(0)  # the region has another number now
    desk.wait(lambda: view.model.tracks[0].clips[0].sample_id != sample)
    assert view.model.tracks[0].clips[0].name == "B" and view.model.tracks[0].clips[0].length == pytest.approx(3, abs=1e-3)
    view.stretch_region(0, 0, 4)
    view.model.tracks[0].clips.clear()
    desk.wait()
    assert not view.model.tracks[0].clips and not desk.errors
