"""Morphing between two recordings of the sampler."""

import numpy as np
from PySide6.QtWidgets import QFileDialog
import pytest
import soundfile as sf

from audio.engine_session import render_mix
from audio.morph import STEPS, morph_steps
from audio.sampler import partner
from audio.samples.sample_loader import SampleLibrary
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.preset import ExportSettings
from models.instrument import Instrument, Modulation
from models.sample_map import SampleMap, Zone
from services.project_pack import sample_keys
from test_tracks_workspace import RATE, desk  # noqa: F401


def tone(pitch, partials, seconds=1.5, rate=RATE):
    time = np.arange(round(seconds * rate)) / rate
    sound = sum(level * np.sin(2 * np.pi * pitch * (number + 1) * time) for number, level in enumerate(partials))
    return 0.3 * sound / np.abs(sound).max() * np.minimum(1, time / 0.005)


def partial(audio, pitch):
    """Level of one partial in dB."""
    part = audio[RATE // 4:RATE // 4 + RATE // 2, 0] * np.hanning(RATE // 2)
    return 20 * np.log10(np.abs(np.fft.rfft(part))[round(pitch / 2)] + 1e-9)


def stereo(audio):
    return np.repeat(audio[:, None], 2, axis=1)


def test_steps_lead_evenly_from_one_sound_to_the_other():
    first, second = stereo(tone(220, [1, 0.5, 0.3, 0.3])), stereo(tone(220 * 2 ** (3 / 1200), [1, 0.05, 0.03, 0.3]))
    steps = morph_steps(first, second, RATE, 1)
    assert len(steps) == STEPS and len({len(step) for step in steps}) == 1
    np.testing.assert_allclose(steps[0][:len(first)], first, atol=1e-6)
    levels = [partial(step, 440) - partial(step, 220) for step in steps]
    assert np.all(np.diff(levels) < -1) and levels[STEPS // 2] == pytest.approx((levels[0] + levels[-1]) / 2, abs=1)
    for one, other in zip(steps, steps[1:]):  # nothing cancels between two steps
        part = slice(RATE // 4, RATE)
        power = ((one[part] ** 2).mean() + (other[part] ** 2).mean()) / 2
        assert (((one[part] + other[part]) / 2) ** 2).mean() > 0.9 * power


def test_partials_of_different_pitch_do_not_cancel():
    """The overtones of two pianos run apart while they ring."""
    time = np.arange(5 * RATE) / RATE
    first, second = (stereo(0.1 * sum(np.sin(2 * np.pi * 220 * n * (1 + stretch * n * n) * time) for n in range(1, 7)))
                     for stretch in (0, 2e-4))
    steps = [step[3 * RATE:-RATE // 4] for step in morph_steps(first, second, RATE, 1)]
    for one, other in zip(steps, steps[1:]):
        assert (((one + other) / 2) ** 2).mean() > 0.85 * ((one ** 2).mean() + (other ** 2).mean()) / 2


@pytest.fixture
def morphing(tmp_path):
    samples = SampleLibrary(tmp_path / "library")
    sf.write(tmp_path / "bright.wav", tone(220, [1, 0.8, 0.7, 0.6]), RATE, subtype="FLOAT")
    sf.write(tmp_path / "soft.wav", tone(440, [1, 0.02, 0.01], rate=44100), 44100, subtype="FLOAT")  # an octave higher
    zone = Zone(sample_id=samples.import_arrangement_file(tmp_path / "bright.wav"), root=57)
    zone = zone.model_copy(update={"morph": partner(tmp_path / "soft.wav", zone, samples)})
    return samples, zone


def play(samples, zone, **settings):
    instrument = Instrument(kind="sampler", sample_map=SampleMap(zones=[zone]), volume_db=0, sustain=1, **settings)
    clip = MidiClip(name="A", beats=4, notes=[MidiNote(pitch=57, start=0, length=2, velocity=127)])
    return render_mix(Arrangement(bpm=120, tracks=[AudioTrack(name="S", kind="instrument", instrument=instrument, clips=[clip])]),
                      samples, ExportSettings(sample_rate=RATE, tail_seconds=0))


def test_knob_and_modulation_move_between_the_recordings(morphing):
    samples, zone = morphing
    assert zone.morph.shift == pytest.approx(-12, abs=0.05) and zone.morph.name == "soft"
    plain = play(samples, zone.model_copy(update={"morph": None}))
    np.testing.assert_allclose(play(samples, zone), plain, atol=1e-5)
    half, full = play(samples, zone, morph=0.5), play(samples, zone, morph=1)
    bright, middle, soft = (partial(audio, 440) - partial(audio, 220) for audio in (plain, half, full))
    assert soft < middle < bright and middle == pytest.approx((soft + bright) / 2, abs=1.5)
    moved = play(samples, zone, modulations=[Modulation(source="velocity", target="morph", amount=1)])
    np.testing.assert_allclose(moved, full, atol=1e-5)
    assert np.isfinite(play(samples, zone, morph=0.3, grains=True)).all()
    looped = zone.model_copy(update=dict(loop="on", loop_start=24000, loop_end=40000, loop_fade=2000))
    assert np.abs(play(samples, looped, morph=0.6)[-RATE // 2:-RATE // 4]).max() > 0.05


def test_a_pack_contains_the_second_recording(morphing):
    _, zone = morphing
    instrument = Instrument(kind="sampler", sample_map=SampleMap(zones=[zone]))
    model = Arrangement(tracks=[AudioTrack(name="S", kind="instrument", instrument=instrument)])
    assert set(sample_keys(Arrangement.model_validate_json(model.model_dump_json()))) == {zone.sample_id, zone.morph.sample_id}


def test_choose_and_remove_the_second_recording(desk, tmp_path, monkeypatch):
    view, samples = desk.view, desk.window.workstation.samples
    for name, pitch in (("one", 220), ("two", 330)):
        sf.write(tmp_path / f"{name}.wav", tone(pitch, [1, 0.5], 0.5), RATE)
    view.add_instrument_track(view.sampler(samples.import_arrangement_file(tmp_path / "one.wav"), "One"), name="One")
    view.select(len(view.model.tracks) - 1, -1)
    view.show_panel("smart")
    view.smart.window_button.click()
    page = next(part for part in view.smart.editor.parts if hasattr(part, "partner"))
    assert page.partner.text() == "Morph With…" and page.morph.isHidden()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(tmp_path / "two.wav"), ""))
    page.partner.click()
    desk.wait()
    instrument = view.model.tracks[-1].instrument
    assert instrument.morphs and instrument.morph == 0.5 and instrument.sample_map.zones[0].morph.shift == pytest.approx(-7.02, abs=0.05)
    assert page.partner.text() == "Remove Morph: two" and not page.morph.isHidden()
    page.partner.click()
    assert not view.model.tracks[-1].instrument.morphs
    view.smart.editor.close()
