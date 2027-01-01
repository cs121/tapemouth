"""Phase 4 tests: MIDI Learn, ArrangementView controller composition and Sound Designer → Tracks bridge."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from audio.midi import MidiInput
from gui.arrangement_view import ArrangementView
from gui.chord_track import ChordController
from gui.controls import fader_db
from gui.loop_browser import LoopController
from gui.midi_learn import MidiLearnController
from gui.region_stretching import StretchController
from gui.screensets import ScreensetController
from gui.sections import SectionController
from gui.studio import StudioController
from gui.takes import TakeController
from tests.test_tracks_workspace import desk  # noqa: F401


def _make_fake_midi_input(enqueue=None, control=None, cc=None):
    """Instantiate MidiInput without opening a hardware device."""
    device = MidiInput.__new__(MidiInput)
    device.active = set()
    device.sustained = {}
    device.enqueue = enqueue or (lambda *args: None)
    device.control = control
    device.cc = cc
    device.port = None
    return device


def test_midi_input_forwards_cc_without_breaking_existing_handlers():
    notes, controls, ccs = [], [], []
    device = _make_fake_midi_input(
        enqueue=lambda *args: notes.append(args),
        control=lambda *args: controls.append(args),
        cc=lambda *args: ccs.append(args),
    )

    # Normal CC 74 on channel 2 (status 0xB1)
    device.receive(0xB1 | (74 << 8) | (64 << 16))
    # Volume CC 7 on channel 1
    device.receive(0xB0 | (7 << 8) | (127 << 16))
    # Modulation CC 1 must hit both cc and control
    device.receive(0xB0 | (1 << 8) | (100 << 16))
    # Sustain CC 64 down must hit cc and arm sustain pedal
    device.receive(0xB0 | (64 << 8) | (127 << 16))
    assert 0 in device.sustained
    # All notes off / all sound off (120, 123) must NOT be forwarded as learnable CC
    device.receive(0xB0 | (120 << 8) | (0 << 16))
    device.receive(0xB0 | (123 << 8) | (0 << 16))

    assert [(ch, num) for ch, num, _ in ccs] == [(1, 74), (0, 7), (0, 1), (0, 64)]
    assert abs(ccs[0][2] - 64 / 127) < 1e-6
    assert abs(ccs[1][2] - 1.0) < 1e-6
    assert controls and controls[0][0] == "modulation"
    assert abs(controls[0][1] - 100 / 127) < 1e-6
    assert 0 not in device.sustained


def test_midi_learn_mixer_smart_controls_transport_and_persistence(desk):
    view = desk.view
    view.add_instrument_track(name="Synth A")
    view.add_instrument_track(name="Synth B")
    view.select(0, -1)
    learn = view.midi_learn

    # Track 0 fader
    learn.begin_learn(("channel", "track", 0, "gain_db"), "Synth A · Volume")
    learn.handle_cc(0, 7, 0.5)
    assert learn.learning is None
    assert learn.binding_for(("channel", "track", 0, "gain_db")) == (0, 7)
    learn.handle_cc(0, 7, 0.78)
    expected_db = round(fader_db(0.78), 1)
    assert abs(view.model.tracks[0].gain_db - expected_db) < 0.05

    # Track 0 pan
    learn.begin_learn(("channel", "track", 0, "pan"), "Synth A · Pan")
    learn.handle_cc(0, 10, 0.75)
    learn.handle_cc(0, 10, 0.25)
    assert abs(view.model.tracks[0].pan - (-0.5)) < 0.01

    # Track 0 mute (rising edge only)
    learn.begin_learn(("channel", "track", 0, "mute"), "Synth A · Mute")
    learn.handle_cc(0, 20, 1.0)  # learns while button is down; must NOT double-toggle
    assert not view.model.tracks[0].mute
    learn.handle_cc(0, 20, 0.0)  # release
    learn.handle_cc(0, 20, 1.0)  # press -> mute on
    assert view.model.tracks[0].mute
    learn.handle_cc(0, 20, 0.9)  # still high -> stays muted
    assert view.model.tracks[0].mute
    learn.handle_cc(0, 20, 0.0)  # release
    learn.handle_cc(0, 20, 1.0)  # press -> mute off
    assert not view.model.tracks[0].mute

    # Master volume
    learn.begin_learn(("channel", "master", None, "gain_db"), "Master Volume")
    learn.handle_cc(0, 11, 0.5)
    learn.handle_cc(0, 11, 0.6)
    expected_master = round(max(-60.0, min(6.0, fader_db(0.6))), 1)
    assert abs(view.model.master_db - expected_master) < 0.05

    # Smart Control cutoff follows selected track
    learn.begin_learn(("smart", "instrument", 0, "cutoff"), "Smart Control · Cutoff")
    learn.handle_cc(1, 74, 0.5)
    cutoff_a_before = view.model.tracks[0].instrument.cutoff
    cutoff_b_before = view.model.tracks[1].instrument.cutoff
    learn.handle_cc(1, 74, 0.9)
    assert view.model.tracks[0].instrument.cutoff > cutoff_a_before
    assert view.model.tracks[1].instrument.cutoff == cutoff_b_before

    view.select(1, -1)
    cutoff_a_locked = view.model.tracks[0].instrument.cutoff
    learn.handle_cc(1, 74, 0.2)
    assert view.model.tracks[0].instrument.cutoff == cutoff_a_locked
    assert view.model.tracks[1].instrument.cutoff < cutoff_b_before

    # Transport cycle (rising edge)
    cycle_before = view.timeline.loop
    learn.begin_learn(("transport", "cycle"), "Transport · Cycle")
    learn.handle_cc(0, 60, 0.0)
    learn.handle_cc(0, 60, 1.0)
    assert view.timeline.loop != cycle_before

    # Persistence round-trip
    assert learn.path.is_file()
    reloaded = MidiLearnController(view)
    assert reloaded.mappings == learn.mappings

    # Escape cancels active learn mode
    learn.begin_learn(("channel", "track", 1, "gain_db"), "Synth B · Volume")
    assert learn.learning is not None
    esc = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(view.window, esc)
    assert learn.learning is None

    # Clear single target & clear all
    learn.clear_target(("channel", "track", 0, "pan"))
    assert learn.binding_for(("channel", "track", 0, "pan")) is None
    assert learn.binding_for(("channel", "track", 0, "gain_db")) == (0, 7)

    learn.clear_all()
    assert not learn.mappings
    assert not MidiLearnController(view).mappings


def test_arrangement_view_uses_composed_controllers(desk):
    view = desk.view
    assert len(ArrangementView.__bases__) <= 7
    refactored = (
        ScreensetController,
        SectionController,
        ChordController,
        StudioController,
        TakeController,
        LoopController,
        StretchController,
    )
    for cls in refactored:
        assert cls not in ArrangementView.__mro__
    assert isinstance(view.screensets, ScreensetController)
    assert isinstance(view.sections, SectionController)
    assert isinstance(view.chords, ChordController)
    assert isinstance(view.studio, StudioController)
    assert isinstance(view.takes, TakeController)
    assert isinstance(view.loops, LoopController)
    assert isinstance(view.stretching, StretchController)

    # Verify forwarding properties keep backward compatibility
    view.auditioned = "test-loop"
    assert view.loops.auditioned == "test-loop"
    view.auditioned = None
    assert view.loops.auditioned is None


def test_sound_designer_send_to_tracks_bridge(desk):
    window = desk.window
    window.workspaces.setCurrentIndex(1)
    assert window.workspaces.currentIndex() == 1
    before_clips = sum(len(track.clips) for track in window.arrangement.model.tracks)

    window.send_to_tracks()
    desk.wait(lambda: sum(len(track.clips) for track in window.arrangement.model.tracks) > before_clips)

    assert window.workspaces.currentIndex() == 0
    clips = [clip for track in window.arrangement.model.tracks for clip in track.clips]
    assert any(clip.generator is not None for clip in clips)
