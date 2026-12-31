"""Drawn harmonics, the granular sampler and the rotating speaker."""

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from audio.engine_session import render_mix
from audio.native_effects import KINDS
from audio.samples.sample_loader import SampleLibrary
from audio.wavetables import drawn, harmonics_of
from gui.harmonics import levels_of, table_like, table_of
from gui.instrument_window import InstrumentWindow
from models.arrangement import Arrangement, AudioClip, AudioTrack, MidiClip, MidiNote
from models.instrument import DRAWN, Instrument
from models.preset import ExportSettings
from models.processing import Effect
from services.project_pack import sample_keys
from test_tracks_workspace import RATE, desk  # noqa: F401


def audio(library, data):
    import io

    import soundfile as sf
    file = io.BytesIO()
    sf.write(file, data, RATE, format="WAV", subtype="FLOAT")
    return library.import_bytes(file.getvalue())


def play(instrument, samples=None, pitch=69, beats=4, effects=()):
    clip = MidiClip(name="C", beats=beats, notes=[MidiNote(pitch=pitch, start=0, length=beats)])
    track = AudioTrack(name="T", kind="instrument", instrument=instrument, clips=[clip], effects=list(effects))
    return render_mix(Arrangement(bpm=60, tracks=[track]), samples, ExportSettings(sample_rate=RATE))


def level_at(data, frequency):
    part = data[RATE // 2:RATE // 2 + RATE, 0] * np.hanning(RATE)
    return 20 * np.log10(np.abs(np.fft.rfft(part))[round(frequency)] + 1e-9)


def test_drawn_harmonics_sound_as_they_are_drawn():
    levels = np.zeros((1, 32), int)
    levels[0, [0, 2, 4]] = 15, 10, 5
    table = table_of(levels)
    assert table.startswith(DRAWN) and np.count_nonzero(np.abs(drawn(table))) == 3
    data = play(Instrument(osc1="wavetable", table1=table, osc_mix=0, voices=1, cutoff=20000, sustain=1, velocity_track=0, drive=0))
    first = level_at(data, 440)
    assert level_at(data, 1320) - first == pytest.approx(-10, abs=1)
    assert level_at(data, 2200) - first == pytest.approx(-20, abs=1)
    assert level_at(data, 880) < first - 60


def test_drawing_starts_with_the_table_before_and_moves_between_stages():
    table = table_like(harmonics_of("Pulse Width"))
    levels = levels_of(table)
    assert levels.shape == (4, 32) and (levels.max(axis=1) == 15).all()
    assert levels[0, 1] == 0 and levels[3, 1] > 10  # a square has no even harmonics, a narrow pulse has
    assert table_of(levels_of(DRAWN + "f" * 32)) == DRAWN + "-".join(["f" * 32] * 4)
    model = Arrangement(tracks=[AudioTrack(name="T", kind="instrument", instrument=Instrument(osc1="wavetable", table1=table))])
    assert sample_keys(model) == []


def test_bars_are_drawn_with_the_mouse_in_one_undo_step(desk):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="T", kind="instrument", instrument=Instrument(osc1="wavetable"))]))
    window = InstrumentWindow(view)
    window.show_track(0, view.model.tracks[0])
    window.show()
    oscillator = window.parts[0]
    oscillator.choose_table(DRAWN)
    window.show_track(0, view.model.tracks[0])
    before = view.model.tracks[0].instrument.table1
    bars = oscillator.harmonics.bars
    assert before.startswith(DRAWN) and bars.isVisible()
    QTest.mousePress(bars, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))
    QTest.mouseMove(bars, QPoint(bars.width() - 3, 3))
    QTest.mouseRelease(bars, Qt.MouseButton.LeftButton, pos=QPoint(bars.width() - 3, 3))
    assert view.model.tracks[0].instrument.table1.startswith(DRAWN + "f" * 32)
    desk.window.undo()
    assert view.model.tracks[0].instrument.table1 == before and not desk.errors
    window.close()


def test_grains_hold_a_place_of_the_recording_in_any_pitch(tmp_path):
    library = SampleLibrary(tmp_path)
    time = np.arange(2 * RATE) / RATE
    low, high = (0.4 * np.sin(2 * np.pi * f * time[:RATE]) for f in (300, 900))
    sample = audio(library, np.concatenate([low, high]))
    settings = dict(kind="sampler", sample_id=sample, root=69, grains=True, grain_spray=0, sustain=1, width=0)
    at_low = play(Instrument(shape1=0.2, **settings), library)
    at_high = play(Instrument(shape1=0.8, **settings), library)
    assert level_at(at_low, 300) > level_at(at_low, 900) + 25
    assert level_at(at_high, 900) > level_at(at_high, 300) + 25
    octave = play(Instrument(shape1=0.2, **settings), library, pitch=81)
    assert level_at(octave, 600) > level_at(octave, 300) + 25
    # The recording is over after two seconds, the grains go on for as long as the key is down.
    assert np.abs(at_low[3 * RATE:int(3.8 * RATE)]).max() > 0.05
    moving = play(Instrument(shape1=0, **settings | {"grain_speed": 1}), library)
    early, late = moving[:RATE], moving[int(0.95 * RATE):]
    assert level_at(early.repeat(2, axis=0)[:2 * RATE], 150) > level_at(late, 300)


def test_rotor_turns_faster_and_takes_its_time(tmp_path):
    library = SampleLibrary(tmp_path)
    assert "rotary" in KINDS
    tone = audio(library, 0.3 * np.sin(2 * np.pi * 2000 * np.arange(8 * RATE) / RATE))

    def turns(speed):
        track = AudioTrack(name="T", clips=[AudioClip(name="A", sample_id=tone, duration=8)],
                           effects=[Effect(kind="rotary", mix=1, motion=speed, amount=1, drive=0)])
        data = render_mix(Arrangement(tracks=[track]), library, ExportSettings(sample_rate=RATE))[2 * RATE:7 * RATE]
        assert np.isfinite(data).all() and 0.02 < np.abs(data).max() < 1
        power = (data[:len(data) // 480 * 480, 0].reshape(-1, 480) ** 2).mean(axis=1)
        found = np.abs(np.fft.rfft((power - power.mean()) * np.hanning(len(power)), 4096))
        return found.argmax() * 100 / 4096

    assert turns(0) == pytest.approx(0.8, abs=0.15)
    assert turns(1) == pytest.approx(6.8, abs=0.3)
