"""Notes with a bend, pressure and slide of their own."""

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from audio.engine_graph import note_touches
from audio.engine_session import render_mix
from audio.midi import MidiInput, decode_touch, touch_message
from audio.midi_file import read_midi, write_midi
from gui.midi_settings import MidiSettings
from models.arrangement import Arrangement, AudioTrack, ControlPoint, MidiClip, MidiNote, NoteTouch
from models.midi_fx import MidiFx
from models.preset import ExportSettings
from sound import render_region
from test_plugins import BUILT, register
from test_tracks_workspace import RATE, desk, instrument_track, main_pitch, sine_instrument  # noqa: F401

SEMITONE = 1 / 48


def touch(**curves):
    return NoteTouch(**{name: [ControlPoint(beat=beat, value=value) for beat, value in pairs] for name, pairs in curves.items()})


def track(*notes, **values):
    values.setdefault("instrument", sine_instrument())
    return AudioTrack(name="Lead", kind="instrument", clips=[MidiClip(name="A", beats=8, notes=list(notes))], **values)


class Keys:
    """An MPE keyboard without a device."""

    def __init__(self, view, monkeypatch, mpe=True):
        monkeypatch.setattr("audio.midi.WindowsInput", lambda device, receive: None)
        monkeypatch.setattr("audio.midi.midi_alsa.AlsaInput", lambda device, receive: None)
        self.input = MidiInput(0, view.play_note, view.play_control, None, view.play_touch if mpe else None)

    def send(self, *messages):
        for message in messages:
            first, second, third = (*message, 0)[:3]
            self.input.receive(first | second << 8 | third << 16)

    def bend(self, channel, semitones):
        self.send(touch_message("bend", channel, semitones * SEMITONE))


def test_messages():
    for name, place, values in (("bend", 0, (-1, 0, 1)), ("pressure", 1, (0, 1)), ("slide", 2, (0, 0.5, 1))):
        for value in values:
            status, *data = touch_message(name, 3, value)
            assert status & 15 == 3 and decode_touch(status & 0xF0, *(*data, 0)[:2]) == (place, pytest.approx(value))


def test_only_the_touched_note_bends():
    def heard(*notes):
        return render_region(track(*notes).clips[0], sine_instrument(), 0.5, RATE)

    low, high = MidiNote(pitch=45, start=0, length=6), MidiNote(pitch=57, start=0, length=6)
    bent = high.model_copy(update={"touch": touch(bend=[(2, 7 * SEMITONE)])})
    plain, moved = heard(high), heard(bent)
    np.testing.assert_allclose(moved[:round(0.98 * RATE)], plain[:round(0.98 * RATE)], atol=1e-4)
    assert 12 * np.log2(main_pitch(moved, 1.3, 2.8) / main_pitch(plain, 1.3, 2.8)) == pytest.approx(7, abs=0.05)
    assert 12 * np.log2(main_pitch(moved, 3.0, 3.1) / main_pitch(plain, 1.3, 2.8)) == pytest.approx(7, abs=0.6)  # its release too
    np.testing.assert_allclose(heard(low, bent)[:round(0.98 * RATE)], heard(low, high)[:round(0.98 * RATE)], atol=1e-3)
    pressed = heard(high.model_copy(update={"touch": touch(pressure=[(2, 1)])}))
    assert np.abs(pressed[round(1.2 * RATE):2 * RATE]).max() > 1.2 * np.abs(plain[round(1.2 * RATE):2 * RATE]).max()
    saw = instrument_track("Lead").instrument
    plain, dark = (render_region(track(high.model_copy(update={"touch": moved})).clips[0], saw, 0.5, RATE)
                   for moved in (None, touch(slide=[(0, 0)])))
    brightness = lambda sound: np.square(np.diff(sound[:RATE, 0])).sum() / np.square(sound[:RATE, 0]).sum()
    assert brightness(dark) < 0.8 * brightness(plain)


def test_midi_effects_keep_the_touch_of_a_note():
    bent = touch(bend=[(1, 0.1)])
    clip = MidiClip(name="A", beats=8, notes=[MidiNote(pitch=60, start=1, length=1, touch=bent), MidiNote(pitch=60, start=3, length=1),
                                              MidiNote(pitch=67, start=3, length=1, touch=bent)])
    find = note_touches(clip)
    assert find(1, 60) is bent and find(1, 64) is bent and find(3, 67) is bent and find(3, 60) is None and find(3, 71) is None
    assert note_touches(MidiClip(name="B", beats=4, notes=[MidiNote(pitch=60, start=0, length=1)])) is None
    chord = track(clip.notes[0], midi_fx=[MidiFx(kind="chord")])
    assert render_mix(Arrangement(tracks=[chord]), None, ExportSettings(sample_rate=RATE)).any()


def test_live_fingers_move_their_own_note(desk, monkeypatch):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(tracks=[track()]))
    view.select(0, -1)
    desk.pull(0.01)
    view.sound(view.live.open)
    keys = Keys(view, monkeypatch)
    keys.bend(1, 3)  # before the note, as a keyboard sends it
    keys.send((0x91, 57, 100))
    start = main_pitch(desk.pull(1), 0.3, 1)
    assert 12 * np.log2(start / 220) % 12 == pytest.approx(3, abs=0.1)
    keys.bend(1, 0)
    plain = main_pitch(desk.pull(1), 0.1, 1)
    assert start / plain == pytest.approx(2 ** (3 / 12), rel=0.003)
    keys.bend(2, 12)  # the finger of another note
    assert main_pitch(desk.pull(1), 0.1, 1) == pytest.approx(plain, rel=0.003)
    keys.send((0xE0, 127, 127))  # the wheel of the keyboard is for all
    assert main_pitch(desk.pull(1), 0.1, 1) == pytest.approx(plain * 2 ** (2 / 12), rel=0.003)
    keys.send((0xE0, 0, 64), (0xB0, 64, 127), (0x81, 57, 0))  # so is its pedal
    assert np.abs(desk.pull(1)).max() > 0.01
    keys.send((0xB0, 64, 0))
    assert np.abs(desk.pull(3)[-1000:]).max() < 1e-3
    # Without the setting the channels are only channels.
    plain_keys = Keys(view, monkeypatch, mpe=False)
    plain_keys.send((0x91, 60, 100), (0xE1, 127, 127))
    assert view.live.wheels["pitch_bend"] == 1
    plain_keys.send((0xE1, 0, 64), (0x81, 60, 0))


def test_touches_are_recorded_and_exchanged(desk, monkeypatch):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(bpm=120, count_in=0, tracks=[instrument_track()]))
    desk.window.checkpoint()
    view.select(0, -1)
    view.record()
    desk.wait()
    keys = Keys(view, monkeypatch)
    desk.pull(0.5)
    keys.send((0x91, 60, 100), (0x92, 64, 90))
    desk.pull(0.5)
    keys.bend(1, 5)
    keys.send((0xD2, 127))
    desk.pull(0.5)
    keys.send((0x81, 60, 0), (0x82, 64, 0))
    desk.pull(0.2)
    view.stop()
    desk.wait()
    clip = view.model.tracks[0].clips[0]
    first, second = clip.notes
    assert [round(point.value * 48, 2) for point in first.touch.bend] == [5] and not first.touch.pressure and not clip.pitch_bend
    assert first.touch.bend[0].beat == pytest.approx(1, abs=0.05)
    assert [point.value for point in second.touch.pressure] == [1] and not second.touch.bend
    assert Arrangement.model_validate_json(view.model.model_dump_json()).tracks[0].clips[0].notes == clip.notes

    part, = read_midi(write_midi(view.model)).parts
    back = sorted(part.notes, key=lambda note: note.pitch)
    assert [note.pitch for note in back] == [60, 64] and not any(part.curves().values())
    assert [round(point.value * 48, 1) for point in back[0].touch.bend] == [5]
    assert back[0].touch.bend[0].beat == pytest.approx(first.touch.bend[0].beat, abs=0.01)
    joined = view.joined_midi([clip])
    assert [note.touch for note in joined.notes] == [first.touch, second.touch]
    view.stretch_region(0, 0, 2 * clip.beats)
    assert view.model.tracks[0].clips[0].notes[0].touch.bend[0].beat == pytest.approx(2 * first.touch.bend[0].beat)


def test_a_later_start_keeps_the_movement():
    curve = touch(bend=[(1, 0.1), (3, 0.2)])
    assert curve.later(2) == touch(bend=[(0, 0.1), (1, 0.2)]) and curve.later(-1) == touch(bend=[(2, 0.1), (4, 0.2)])
    assert NoteTouch.of({"slide": [(0, 0.5), (2, 0.5)]}) is None
    with pytest.raises(ValueError, match="order"):
        touch(bend=[(1, 0.1), (1, 0.2)])


@pytest.mark.skipif(BUILT["tone"] is None, reason="Build the test plug-ins first")
def test_a_plugin_gets_a_channel_for_every_note(desk, monkeypatch):  # noqa: F811
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["tone"])
    spec = spec.model_copy(update={"mpe": True})
    notes = [MidiNote(pitch=60, start=0, length=4, touch=touch(bend=[(1, 5 * SEMITONE)], slide=[(0, 1)])),
             MidiNote(pitch=64, start=0, length=3, touch=touch(pressure=[(2, 1)]))]
    view.set_model(Arrangement(bpm=60, tracks=[track(*notes, plugin_instrument=spec)]))
    sound = render_mix(view.model, samples, ExportSettings(tail_seconds=0))
    left, right = (np.array([sound[round((beat + 0.5) * RATE), side] for beat in range(5)]) for side in (0, 1))
    np.testing.assert_allclose(left, [0.2, 0.25, 0.25, 0.15, 0], atol=2e-3)
    np.testing.assert_allclose(right, [0.15, 0.15, 0.35, 0.1, 0], atol=2e-3)
    view.select(0, -1)
    view.sound(view.live.open)
    desk.pull(0.1)
    keys = Keys(view, monkeypatch)
    keys.bend(4, 2)
    keys.send((0x94, 60, 100))
    assert desk.pull(0.1)[-1, 0] == pytest.approx(0.12, abs=2e-3)
    keys.bend(4, -3)
    assert desk.pull(0.1)[-1, 0] == pytest.approx(0.07, abs=2e-3)
    keys.send((0x84, 60, 0))
    assert desk.pull(0.1)[-1, 0] == 0


def test_note_lanes_are_drawn(desk):  # noqa: F811
    view = desk.view
    view.add_instrument_track()
    view.insert_regions([(0, MidiClip(name="Lead", beats=8, notes=[MidiNote(pitch=60, start=0, length=4), MidiNote(pitch=64, start=0, length=4)]))])
    desk.wait()
    view.show_panel("piano")
    desk.app.processEvents()
    roll, canvas = view.piano, view.piano.canvas
    roll.choose_lane("note_bend")
    canvas.choose({0})

    def at(beat, semitones):
        return QPoint(round(canvas.x(beat)), round(canvas.value_y(semitones * SEMITONE)))

    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at(1, 0))
    QTest.mouseMove(canvas.viewport(), at(3, 12))
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at(3, 12))
    first, second = view.model.tracks[0].clips[0].notes
    values = {round(point.beat, 2): point.value * 48 for point in first.touch.bend}
    assert second.touch is None and values[2.0] == pytest.approx(6, abs=0.6) and max(values.values()) > 11.4
    assert first.touch.bend[-1].value == 0 and canvas.selected == {0}
    assert not canvas.grab().isNull()
    roll.update_notes(lambda note: note.model_copy(update={"touch": None}))
    desk.window.undo()
    assert view.model.tracks[0].clips[0].notes[0].touch == first.touch


def test_setting(tmp_path):
    (tmp_path / "midi.json").write_text('{"input": "Keys"}')
    assert not MidiSettings.load(tmp_path / "midi.json").mpe
