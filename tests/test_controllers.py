"""Expression, breath and pressure, automation that moves with regions, and long songs."""

import numpy as np
import pytest

from audio.midi import decode_wheel, wheel_message
from audio.midi_file import read_midi, write_midi
from audio.recording import DiskTake
from audio.samples.sample_loader import SampleLibrary
from models.arrangement import Arrangement, AudioTrack, ControlPoint, MidiClip, VolumePoint, control_points, overlaid
from models.preset import ExportSettings
from models.processing import Effect, ParameterPoint
from audio.engine_session import render_mix
from sound import render_region
from test_plugins import BUILT, register
from test_tracks_workspace import RATE, desk, instrument_track, note  # noqa: F401


def at(*pairs):
    return [ControlPoint(beat=beat, value=value) for beat, value in pairs]


def test_expression_rests_at_full_level():
    assert decode_wheel(0xB0, 11, 127) == ("expression", 1) and decode_wheel(0xB0, 2, 0) == ("breath", 0)
    assert wheel_message("expression", 1, 0.5) == bytes([0xB1, 11, 64])
    assert control_points([(0, 0), (1, 1)], 1.0) == at((0, 0), (1, 1))  # silence at the start is a change here
    assert overlaid([], [(1, 0.2)], 2, 1.0) == at((1, 0.2), (2, 1))
    clip = MidiClip(name="Pad", beats=4, notes=[note(60, 0, 4)], expression=at((1, 0.5)))
    assert clip.played_controls("expression") == [(0, 1), (1, 0.5), (4, 1)]
    curves = read_midi(write_midi(Arrangement(tracks=[instrument_track(clips=[clip])]))).parts[0].curves()
    assert [(point.beat, round(point.value, 2)) for point in curves["expression"]] == [(1, 0.5), (4, 1)]


def test_expression_sets_the_level_of_the_instrument():
    clip = MidiClip(name="Pad", beats=8, notes=[note(60, 0, 8)])
    instrument = instrument_track().instrument
    plain = render_region(clip, instrument, 0.5, RATE)
    quiet = render_region(clip.model_copy(update={"expression": at((4, 0.5))}), instrument, 0.5, RATE)
    np.testing.assert_allclose(quiet[:RATE], plain[:RATE], atol=1e-5)
    np.testing.assert_allclose(quiet[3 * RATE:4 * RATE - 100], plain[3 * RATE:4 * RATE - 100] / 4, atol=1e-3)
    breath, wheel = (render_region(clip.model_copy(update={name: at((0, 1))}), instrument, 0.5, RATE) for name in ("breath", "modulation"))
    np.testing.assert_allclose(breath, wheel, atol=1e-5)


@pytest.mark.skipif(BUILT["tone"] is None, reason="Build the test plug-ins first")
def test_plugins_receive_every_controller_on_its_own(tmp_path):
    samples = SampleLibrary(tmp_path / "library")
    spec, instrument = register(samples, BUILT["tone"])
    first = MidiClip(name="A", beats=4, notes=[note(60, 0, 4)], expression=at((1, 0.5)), modulation=at((2, 1)), aftertouch=at((3, 1)))
    second = MidiClip(name="B", beat=4, beats=4, notes=[note(60, 0, 4)])
    sound = render_mix(Arrangement(bpm=60, tracks=[instrument_track(plugin_instrument=spec, clips=[first, second])]), samples,
                       ExportSettings(tail_seconds=0))[:, 0]
    levels = [sound[round((beat + 0.5) * RATE)] for beat in range(5)]
    half = 64 / 127
    assert np.array(levels) / levels[0] == pytest.approx([1, half, 2 * half, 1.5 * half, 1], abs=0.01)


def test_live_expression(desk):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track()]))
    view.select(0, -1)
    view.play_note("key", 60, 100)
    desk.pull(1)
    loud = np.abs(desk.pull(0.5)).max()
    view.play_control("expression", 0.5)
    desk.pull(0.1)
    assert np.abs(desk.pull(0.5)).max() == pytest.approx(loud / 4, rel=0.15)
    view.play_note("key", 60, 0)
    desk.pull(1)


def test_automation_moves_with_its_region(desk):  # noqa: F811
    view = desk.view
    pan = Effect(kind="delay", mix=0.2, parameter_automation={"mix": [ParameterPoint(beat=5, value=0.1), ParameterPoint(beat=6, value=0.9)]})
    track = instrument_track(clips=[MidiClip(name="A", beat=4, beats=4, notes=[note(60, 0, 1)])], effects=[pan],
                             volume=[VolumePoint(beat=0, gain_db=0), VolumePoint(beat=5, gain_db=0), VolumePoint(beat=6, gain_db=-12),
                                     VolumePoint(beat=7, gain_db=0)])
    view.set_model(Arrangement(tracks=[track, instrument_track(name="Other")]))
    desk.window.checkpoint()

    def level(beat, row=0):
        points = view.model.tracks[row].volume
        return np.interp(beat, [p.beat for p in points], [p.gain_db for p in points]) if points else 0

    view.select(0, 0)
    view.move_clip(0, 0, 0, 20)
    assert [level(beat) for beat in (5, 6, 7, 20, 22, 23)] == pytest.approx([0, 0, 0, 0, -12, 0], abs=0.01)
    mix = view.model.tracks[0].effects[0].parameter_automation["mix"]
    assert np.interp([21, 22], [p.beat for p in mix], [p.value for p in mix]) == pytest.approx([0.1, 0.9], abs=0.01)
    desk.window.undo()
    assert level(6) == -12
    view.select(0, 0)
    view.duplicate_clip()
    assert (level(6), level(10), level(8)) == pytest.approx((-12, -12, 0), abs=0.01)
    view.select(0, 0)
    view.move_clip(0, 0, 1, 0)  # another track takes the volume, the delay stays behind
    assert (level(2, 1), level(6)) == pytest.approx((-12, 0), abs=0.01) and not view.model.tracks[1].effects
    view.toggle_automation_follows()
    view.select(1, 0)
    view.move_clip(1, 0, 1, 40)
    assert level(2, 1) == pytest.approx(-12, abs=0.01)


def test_two_hours_fit(tmp_path):
    take = DiskTake(tmp_path, 48000, [1])
    assert take.limit == 2 * 3600 * 48000
    take.push(np.zeros((480, 1), np.float32))
    take.finish()
    late = MidiClip(name="Late", beat=15000, beats=4, notes=[note(60, 0, 1)])
    assert Arrangement(bpm=240, tracks=[AudioTrack(name="T", kind="instrument", instrument=instrument_track().instrument, clips=[late])])
