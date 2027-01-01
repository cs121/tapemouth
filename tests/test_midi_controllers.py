"""Knobs of a MIDI keyboard that move controls of the project."""

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QContextMenuEvent

from audio.midi import MidiInput
from gui.midi_controllers import taken_over
from models.arrangement import Arrangement, AudioTrack, GroupBus
from models.processing import Effect
from test_plugins import BUILT, insert, register
from test_tracks_workspace import desk, instrument_track  # noqa: F401


class Keyboard:
    """The MIDI input of the view without a device."""

    def __init__(self, view, monkeypatch):
        monkeypatch.setattr("audio.midi.WindowsInput", lambda device, receive: None)
        monkeypatch.setattr("audio.midi.midi_alsa.AlsaInput", lambda device, receive: None)
        self.controls = []
        self.view = view
        self.input = MidiInput(0, view.play_note, lambda *control: self.controls.append(control), view.take_controller)

    def turn(self, number, *values, channel=0):
        for value in values:
            self.input.receive(0xB0 | channel | number << 8 | value << 16)

    def assign(self, number, move):
        self.view.show_controllers()
        move()
        self.turn(number, 64)
        self.view.controllers_window.close()


class Chosen:
    """A context menu whose entry is chosen at once."""

    def __init__(self, parent):
        self.entries = []

    def addAction(self, text, callback):
        self.entries.append(callback)

    def exec(self, position):
        self.entries[0]()


@pytest.fixture
def keys(desk, monkeypatch):  # noqa: F811
    desk.view.set_model(Arrangement(tracks=[
        instrument_track(effects=[Effect(kind="compressor", mix=1)], sends={"A": 0.5}), instrument_track(name="Lead"), AudioTrack(name="Voice")],
        groups={"A": GroupBus()}))
    desk.view.select(0, -1)
    return Keyboard(desk.view, monkeypatch)


def rest(view):
    view.hand_rest.stop()
    view.rest_hand()


def test_a_control_follows_without_a_jump():
    assert taken_over(0.2, 0.5, 0.75) == pytest.approx(0.6) and taken_over(0.2, 0.5, 0.25) == pytest.approx(0.1)
    assert taken_over(0.2, 0.5, 1) == 1 and taken_over(0.2, 0.5, 0) == 0 and taken_over(0.2, 0.5, 0.5) == 0.2
    assert taken_over(0.5, 0.5, 0.7) == pytest.approx(0.7)  # both stand at the same place


def test_learning_in_both_orders_and_what_stays_with_the_instrument(keys, desk):  # noqa: F811
    view = keys.view
    keys.turn(1, 100)
    assert keys.controls == [("modulation", 100 / 127)] and not view.assignments
    view.show_controllers()
    window = view.controllers_window
    assert "No MIDI keyboard" in window.status.text()
    view.set_channel_value(("track", 1), "gain_db", -6, None)
    assert "Track 2 · Volume is chosen" in window.status.text()
    keys.turn(21, 64)
    assert view.assignments[0, 21].owner == ("track", 1) and "now moves Track 2 · Volume" in window.status.text()
    keys.turn(1, 64, channel=2)  # the wheel of another channel, this time first
    view.edit_instrument(0, {"cutoff": 777.0}, None)
    assert view.assignments[2, 1].name == "cutoff" and window.list.topLevelItemCount() == 2
    window.list.topLevelItem(0).setSelected(True)
    window.remove.click()
    assert list(view.assignments) == [(2, 1)]
    window.close()
    assert not view.learns()
    keys.turn(1, 30)
    assert keys.controls[-1] == ("modulation", 30 / 127)  # only channel 3 is taken
    keys.turn(64, 127)
    assert not view.turned
    view.assignments.clear()
    view.init_controllers()
    assert view.assignments[2, 1].label == "Instrument · Cutoff"


def test_mixer_instrument_and_insert_follow(keys):
    view, model = keys.view, keys.view.model
    keys.assign(20, lambda: view.set_channel_value(("track", 1), "gain_db", -6, None))
    keys.assign(21, lambda: view.edit_instrument(0, {"cutoff": 777.0}, None))
    keys.assign(22, lambda: view.set_effect(("track", 0), 0, model.tracks[0].effects[0].with_parameters({"threshold": -31.0}), None))
    keys.assign(23, lambda: view.set_send_level(0, "A", 0.4, None))
    keys.assign(24, lambda: view.edit_instrument(0, {"voices": 3}, None))
    view.window.checkpoint()
    keys.turn(20, 64, 66)
    assert -6 < model.tracks[1].gain_db < -5  # no jump to the place of the knob
    keys.turn(20, 127)
    assert model.tracks[1].gain_db == 12
    keys.turn(21, 64, 0)
    assert model.tracks[0].instrument.cutoff == pytest.approx(20, abs=1) and model.tracks[1].instrument.cutoff > 30
    keys.turn(22, 64, 127)
    assert model.tracks[0].effects[0].threshold == 0
    keys.turn(23, 64, 0)
    assert model.tracks[0].sends["A"] == 0.001  # the send stays in its slot
    keys.turn(23, 127)
    assert model.tracks[0].sends["A"] == 1
    for value in range(65, 128):
        keys.turn(24, value)
    assert model.tracks[0].instrument.voices == 7  # small steps add up to whole voices
    rest(view)
    view.window.undo()
    tracks = view.model.tracks
    assert (tracks[1].gain_db, tracks[0].instrument.cutoff, tracks[0].effects[0].threshold, tracks[0].sends["A"]) == (-6, 777, -31, 0.4)
    view.select(1, -1)
    keys.turn(21, 127)
    assert view.model.tracks[1].instrument.cutoff > view.model.tracks[0].instrument.cutoff
    before = view.model.model_copy(deep=True)
    keys.turn(22, 10)
    assert view.model == before and "not on this track" in view.window.statusBar().currentMessage()
    view.set_model(Arrangement())
    keys.turn(20, 3)
    keys.turn(21, 3)


def test_a_knob_writes_automation(keys, desk):  # noqa: F811
    view = keys.view
    keys.assign(20, lambda: view.set_channel_value(("track", 0), "pan", 0.1, None))
    view.set_automation_mode(0, "touch")
    view.play()
    desk.wait()
    for value in (70, 90, 110):
        keys.turn(20, value)
        desk.pull(0.2)
        view.extend_automation()
    rest(view)
    points = [point.pan for point in view.model.tracks[0].pan_points]
    assert view.model.tracks[0].pan == 0.1 and max(points) > 0.6


def test_the_context_menu_of_a_knob_opens_the_choice(keys, monkeypatch):
    view = keys.view
    monkeypatch.setattr("gui.controls.QMenu", Chosen)
    view.show_panel("smart")
    knob = next(group.controls["cutoff"].knob for group in view.smart.instrument_groups if "cutoff" in group.controls)
    knob.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(5, 5), QPoint(5, 5)))
    assert view.controllers_window.control.name == "cutoff"
    view.open_plugin(("track", 0), 0)
    view.plugin_windows[-1].body.controls["threshold"].knob.assign()
    assert view.controllers_window.control.device == "compressor"
    view.show_panel("mixer")
    strip = view.mixer.tracks[0]
    strip.fader.assign()
    assert view.controllers_window.control.name == "gain_db"
    strip.send_rows[0].knob.assign()
    assert view.controllers_window.control.place == "send"
    view.smart.open_window()
    for part in view.smart.editor.parts:
        for control in getattr(part, "controls", {}).values() if isinstance(getattr(part, "controls", None), dict) else ():
            if hasattr(control, "knob"):
                control.knob.assign()
    view.smart.editor.close()
    view.controllers_window.close()


@pytest.mark.skipif(None in BUILT.values(), reason="python native/build.py --tests")
def test_controls_of_other_plugins(keys, desk):  # noqa: F811
    view = keys.view
    spec, _ = register(desk.window.workstation.samples, BUILT["gain"])
    view.model.tracks[0].effects = [insert(spec)]
    view.select(0, -1)
    view.play()
    desk.wait()
    spec = view.model.tracks[0].effects[0].plugin
    loaded = view.running_plugin(spec)
    level = loaded.controls[loaded.names.index("Level")]["id"]
    keys.assign(30, lambda: view.touched_hosted(view.model.tracks[0], 0, level))
    assert view.assignments[0, 30].label == "Test Gain · Level"
    keys.turn(30, 64, 65)
    assert 0.5 < loaded.turn(loaded.numbers[level]) < 0.52
    loaded.turn(loaded.numbers[level], 0.1)  # moved in its own window
    keys.turn(30, 66)
    assert 0.1 < loaded.turn(loaded.numbers[level]) < 0.13
    keys.turn(30, 127)
    rest(view)
    assert loaded.turn(loaded.numbers[level]) == 1 and spec.state == loaded.state
    view.window.undo()
    desk.pull(0.1)
