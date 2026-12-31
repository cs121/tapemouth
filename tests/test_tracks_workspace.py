"""Tracks workspace: MIDI regions, tools, routing, live playback edits, recording and project files."""

import os
from threading import Thread
from time import monotonic, sleep

import numpy as np
import pytest
import soundfile as sf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":  # The offscreen platform has no fonts of its own and would measure placeholder boxes.
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["SystemRoot"], "Fonts"))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from audio.engine_process import EngineProcess
from audio.engine_session import render_arrangement, render_mix
from audio.midi_fx import apply_midi_fx
from audio.midi import MidiInput
from audio.midi_file import read_midi, write_midi
from audio.patches import PATCHES
from gui.icons import DRAWINGS, application_icon, pixmap
from gui.main_window import MainWindow
from gui.recording_panel import split_runs
from gui.region_editing import carve, cut
from gui.track_icons import CATEGORY_ICONS, TRACK_ICONS, track_icon
from models.arrangement import Arrangement, AudioClip, ControlPoint, AudioTrack, Marker, MidiClip, MidiNote, VolumePoint
from models.instrument import Instrument
from models.midi_fx import MidiFx
from models.preset import ExportSettings
from services.generation import Workstation
from sound import listen, render_region

RATE = 48000


class Desk:
    """Main window with an audio device that the test drives."""

    def __init__(self, folder, monkeypatch):
        self.app = QApplication.instance() or QApplication([])
        self.window = MainWindow(Workstation(folder / "library"))
        self.errors = []
        self.window.fail = self.errors.append
        self.view = self.window.arrangement
        self.window.resize(1480, 920)
        self.window.show()
        self.app.processEvents()

    def wait(self, condition=lambda: True):
        deadline = monotonic() + 20
        while (self.window.worker is not None or not condition()) and monotonic() < deadline:
            self.app.processEvents()
            sleep(0.005)
        assert self.window.worker is None and condition()
        assert not self.errors

    def pull(self, seconds, sound=None):
        """Let the audio device play the next seconds of the mix while it records `sound`."""
        return listen(self.window, seconds, sound)

    def drag(self, start, end, modifiers=Qt.KeyboardModifier.NoModifier):
        canvas = self.view.timeline.viewport()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, modifiers, pos=start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, modifiers, pos=end)

    def point(self, beat, row, offset=50):
        timeline = self.view.timeline
        return QPoint(round(timeline.x(beat)), timeline.y(row) + offset)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    desk = Desk(tmp_path, monkeypatch)
    yield desk
    desk.window.stop()
    desk.window.close()


def note(pitch, start, length=1.0, velocity=100):
    return MidiNote(pitch=pitch, start=start, length=length, velocity=velocity)


def instrument_track(category="Bass", **values):
    instrument, _ = PATCHES[category][0]
    return AudioTrack(**{"name": category, "kind": "instrument", "instrument": instrument} | values)


def constant(folder, desk, level=0.25, seconds=2):
    path = folder / "constant.wav"
    sf.write(path, np.full((RATE * seconds, 2), level), RATE, subtype="FLOAT")
    return AudioClip(name="Constant", sample_id=desk.window.workstation.samples.import_file(path), duration=seconds)


def test_regions_split_and_carve_with_loops():
    model = Arrangement()
    clip = MidiClip(name="Beat", beat=4, beats=4, notes=[note(60, 0, 3), note(62, 3)], loop_beats=8)
    total = model.region_beats(clip)
    left, right = cut(model, clip, 6)
    assert left[0].beats == 2 and right[0].beat == 6
    assert sum(model.region_beats(piece) for piece in left + right) == total
    outside, inside = carve(model, clip, 5, 7)
    assert [(piece.beat, piece.beats) for piece in inside] == [(5, 2)]
    assert sum(model.region_beats(piece) for piece in outside) == total - 2
    assert cut(model, clip, 4) is None


def test_midi_file_round_trip():
    model = Arrangement(bpm=93, numerator=3, tracks=[
        instrument_track(clips=[MidiClip(name="A", beat=3, beats=6, notes=[note(40, 0, 0.5, 80), note(43, 4.25, 1)])]),
        instrument_track("Drum Kit", clips=[MidiClip(name="B", beat=0, beats=3, notes=[note(36, 0, 0.25)])])],
        markers=[Marker(beat=3, name="Verse")])
    song = read_midi(write_midi(model))
    assert round(song.bpm, 1) == 93 and tuple(song.signature) == (3, 4)
    assert [marker[1] for marker in song.markers] == ["Verse"]
    bass = next(part for part in song.parts if part.name == "Bass")
    assert [(event.pitch, event.start, event.length, event.velocity) for event in bass.notes] == [
        (40, 3, 0.5, 80), (43, 7.25, 1, 100)]


def test_desktop_icons(desk):
    logo = application_icon()
    assert {16, 32, 48, 256} <= {size.width() for size in logo.availableSizes()}
    assert not logo.pixmap(16, 16).isNull()
    assert set(TRACK_ICONS) | set(CATEGORY_ICONS.values()) <= DRAWINGS.keys()
    for name in DRAWINGS:
        image = pixmap(name, size=16, ratio=2).toImage()
        assert image.width() == 32 and image.devicePixelRatio() == 2
        assert image.pixelColor(0, 0).alpha() == 0
        assert any(image.pixelColor(x, y).alpha() > 128 for x in range(32) for y in range(32)), name
    view = desk.view
    play = view.play_button.icon().pixmap(16, 16).toImage()
    assert view.catch_button.icon().pixmap(16, 16).toImage().createAlphaMask() != play.createAlphaMask()
    view.catch_button.click()
    assert not view.timeline.catch


def test_track_icon_override_and_reset(desk):
    for category in PATCHES:
        assert track_icon(instrument_track(category)) == CATEGORY_ICONS[category]
    sampler = Instrument(kind="sampler", sample_id="a" * 64)
    assert track_icon(instrument_track(instrument=sampler)) == "sampler"
    assert track_icon(AudioTrack(name="Old", icon="unknown")) == "audio"
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track("Bass")]))

    for choice, expected in (("Tape", "tape"), ("Automatic", "")):
        menu = view.icon_menu(0)
        next(action for action in menu.actions() if action.text() == choice).trigger()
        menu.deleteLater()
        assert view.track().icon == expected
        assert track_icon(view.track()) == (expected or "bass")
    desk.window.undo()
    assert track_icon(view.track()) == "tape"


def test_timeline_tools(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(snap="beat", tracks=[instrument_track()]))
    view.timeline.set_scale(40)
    view.choose_tool("pencil")
    desk.drag(desk.point(4, 0), desk.point(8, 0))
    clip = view.model.tracks[0].clips[0]
    assert clip.is_midi and (clip.beat, clip.beats) == (4, 4)
    view.choose_tool("scissors")
    QTest.mouseClick(view.timeline.viewport(), Qt.MouseButton.LeftButton, pos=desk.point(6, 0))
    assert [region.beat for region in view.model.tracks[0].clips] == [4, 6]
    view.choose_tool("glue")
    view.select_all()
    QTest.mouseClick(view.timeline.viewport(), Qt.MouseButton.LeftButton, pos=desk.point(5, 0))
    assert [region.beats for region in view.model.tracks[0].clips] == [4]
    view.choose_tool("pointer")
    desk.drag(desk.point(5, 0, 74), desk.point(7, 0, 74), Qt.KeyboardModifier.ControlModifier)
    assert view.timeline.marquee[:2] == (5, 7)
    QTest.keyClick(view.timeline, Qt.Key.Key_Delete)
    assert sorted((region.beat, region.beats) for region in view.model.tracks[0].clips) == [(4, 1), (7, 1)]
    desk.window.undo()
    assert len(view.model.tracks[0].clips) == 1
    desk.drag(desk.point(5, 0), desk.point(9, 0), Qt.KeyboardModifier.AltModifier)
    assert [region.beat for region in view.model.tracks[0].clips] == [4, 8]


def test_piano_roll_edits_one_undo_step_each(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track(clips=[
        MidiClip(name="Line", beats=4, notes=[note(48, 0.1), note(50, 1.05), note(52, 2)])])]))
    view.select(0, 0)
    desk.window.checkpoint()
    view.show_panel("piano")
    view.piano.canvas.setFocus()
    before = len(desk.window.history)
    QTest.keyClick(view.piano.canvas, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert len(view.piano.selected_notes()) == 3
    QTest.keyClick(view.piano.canvas, Qt.Key.Key_Q)
    assert [event.start for event in view.clip().notes] == [0, 1, 2]
    QTest.keyClick(view.piano.canvas, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert [event.pitch for event in view.clip().notes] == [49, 51, 53]
    assert len(desk.window.history) == before + 2
    QTest.keyClick(view.piano.canvas, Qt.Key.Key_Delete)
    assert not view.clip().notes and len(view.track().clips) == 1


def test_playback_survives_edits_seeks_and_cycle_changes(desk, tmp_path):
    view = desk.view
    clip = constant(tmp_path, desk, seconds=4)
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="A", clips=[clip])]))
    desk.window.checkpoint()
    view.play()
    desk.wait()
    playback = view.playback
    np.testing.assert_allclose(desk.pull(0.5)[RATE // 10:], 0.25, atol=1e-5)
    assert view.current_beat() == pytest.approx(1)

    view.select(0, 0)
    view.set_region_values({"gain_db": -6.0})
    np.testing.assert_allclose(desk.pull(0.1)[-1, 0], 0.25 * 10 ** (-6 / 20), atol=1e-3)
    assert view.playback is playback

    view.seek(4)
    desk.pull(0.01)
    assert view.current_beat() == pytest.approx(4, abs=0.05)
    view.select_range((1.0, 2.0))
    desk.pull(0.01)
    assert 1 <= view.current_beat() < 2
    desk.pull(1.2)
    assert 1 <= view.current_beat() < 2
    view.toggle_cycle()
    desk.pull(1)
    assert view.current_beat() > 2

    view.add_track()
    desk.window.undo()
    assert view.playback is playback and len(view.model.tracks) == 1
    desk.window.stop()
    assert view.timeline.cursor == pytest.approx(view.current_beat())
    view.stop_or_rewind()
    assert view.timeline.cursor == 0


def test_sends_buses_and_master_inserts(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", clips=[constant(tmp_path, desk)])]))
    desk.window.checkpoint()
    samples, settings = desk.window.workstation.samples, ExportSettings()
    dry = render_arrangement(view.model, samples, settings)
    view.set_send(0, "A", 1.0)
    np.testing.assert_allclose(render_arrangement(view.model, samples, settings), dry * 2, atol=1e-5)
    view.set_channel_value(("bus", "A"), "gain_db", -80.0, None)
    np.testing.assert_allclose(render_arrangement(view.model, samples, settings), dry, atol=1e-4)
    view.set_send(0, "A", None)
    assert not view.model.tracks[0].sends
    view.insert_effect(("master", None), 0, "channel_eq")
    window = view.plugin_windows[0]
    view.bypass_effect(("master", None), 0)
    assert not view.model.master_effects[0].enabled
    view.remove_effect(("master", None), 0)
    assert window not in view.plugin_windows and not view.model.master_effects
    desk.window.undo()
    assert view.model.master_effects[0].kind == "channel_eq"


def test_bounce_in_place_keeps_the_sound(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track(clips=[
        MidiClip(name="Line", beat=2, beats=2, notes=[note(40, 0), note(43, 1)])])]))
    desk.window.checkpoint()
    samples, settings = desk.window.workstation.samples, ExportSettings(bit_depth=32)
    before = render_arrangement(view.model, samples, settings)
    view.select(0, 0)
    view.flatten_track()
    desk.wait()
    track = view.model.tracks[0]
    assert track.kind == "audio" and track.instrument is None
    after = render_arrangement(view.model, samples, settings)
    length = min(len(before), len(after))
    np.testing.assert_allclose(after[:length], before[:length], atol=2e-3)


def test_midi_recording_creates_and_overdubs_a_region(desk):
    view = desk.view
    view.set_model(Arrangement(bpm=120, count_in=1, tracks=[instrument_track()]))
    desk.window.checkpoint()
    view.select(0, -1)
    view.record()
    desk.wait()
    assert view.recording and view.midi_take is not None
    desk.pull(2)
    view.play_note("a", 60, 90)
    desk.pull(0.5)
    view.play_note("a", 60, 0)
    desk.pull(0.5)
    view.stop_or_rewind()
    assert not view.recording and view.playback is None
    clip = view.clip()
    assert (clip.beat, clip.beats) == (0, 4)
    assert [(event.pitch, event.velocity) for event in clip.notes] == [(60, 90)]
    assert clip.notes[0].start == pytest.approx(0, abs=0.02) and clip.notes[0].length == pytest.approx(1, abs=0.02)

    view.seek(0)
    view.record()
    desk.wait()
    desk.pull(2.5)
    view.play_note("s", 64, 70)
    desk.pull(0.25)
    view.play_note("s", 64, 0)
    view.stop_or_rewind()
    assert len(view.track().clips) == 1
    assert sorted(event.pitch for event in view.clip().notes) == [60, 64]


def test_mixer_gesture_and_plugin_edit_are_single_undo_steps(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", clips=[constant(tmp_path, desk)])]))
    desk.window.checkpoint()
    view.insert_effect(("track", 0), 0, "compressor")
    before = len(desk.window.history)
    token = object()
    view.begin_mix_gesture(token)
    for threshold in (-21.0, -24.0, -30.0):
        effect = view.model.tracks[0].effects[0]
        settings = effect.model_copy(update={"mix": abs(threshold) / 40})
        view.set_effect(("track", 0), 0, settings, token)
    view.end_mix_gesture(token)
    assert len(desk.window.history) == before + 1
    desk.window.undo()
    assert view.model.tracks[0].effects[0].mix != 0.75


def test_project_files_and_backup(desk, tmp_path, monkeypatch):
    window, view = desk.window, desk.view
    path = tmp_path / "Song.afproj"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(path), ""))
    assert not window.dirty
    view.add_track()
    assert window.dirty and window.isWindowModified()
    assert window.save_project()
    assert not window.dirty and window.windowTitle().startswith("Song[*]")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: pytest.fail("Save must reuse the path"))
    view.add_track()
    window.save_project()
    assert window.recent() == [str(path)]
    window.undo()
    assert window.dirty

    window.session_enabled = True
    window.autosave()
    assert window.autosave_path.exists()
    buttons = QMessageBox.StandardButton
    monkeypatch.setattr(QMessageBox, "question", lambda *args: buttons.Cancel)
    window.close()
    assert window.isVisible()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: buttons.Discard)
    window.new_sound()
    assert not view.model.tracks and not window.dirty and not window.autosave_path.exists()
    window.open_path(path)
    assert len(view.model.tracks) == 2


def test_midi_effects():
    chord = [(0, 1, 60, 90), (0, 1, 64, 90), (0, 1, 67, 90)]
    up = apply_midi_fx(chord, [MidiFx(kind="arpeggiator", arp_rate="1/16", gate=0.5)])
    assert [(start, length, pitch) for start, length, pitch, _ in up] == [
        (0, 0.125, 60), (0.25, 0.125, 64), (0.5, 0.125, 67), (0.75, 0.125, 60)]
    turn = apply_midi_fx(chord, [MidiFx(kind="arpeggiator", arp_rate="1/8", arp_order="up/down", octaves=2),
                                 MidiFx(kind="transposer", shift=1)])
    assert [note[2] for note in turn] == [61, 65]
    two = [(0, 0.5, 60, 90), (4, 0.05, 62, 90)]
    assert [(note[0], note[2]) for note in apply_midi_fx(two, [MidiFx(kind="arpeggiator")])] == [
        (0, 60), (0.25, 60), (4, 62)]
    assert [note[2] for note in apply_midi_fx([(0, 1, 120, 90)], [MidiFx(kind="chord", chord="major 7")])] == [
        120, 124, 127]
    assert apply_midi_fx(chord, [MidiFx(kind="transposer", shift=5, enabled=False)]) == chord


def test_midi_fx_change_the_mix_and_play_live(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track(clips=[MidiClip(name="A", beats=4, notes=[note(48, 0, 4)])])]))
    desk.window.checkpoint()
    samples, settings = desk.window.workstation.samples, ExportSettings()
    before = render_mix(view.model, samples, settings)
    view.show_panel("smart")
    view.set_midi_fx(0, [MidiFx(kind="chord", chord="fifth")])
    assert len(view.smart.midi_groups) == 1
    after = render_mix(view.model, samples, settings)
    assert not np.allclose(before[:RATE], after[:RATE])
    played = []
    view.live.note_on = lambda key, pitch, velocity: played.append(pitch)
    view.select(0, -1)
    view.play_note("a", 60, 90)
    view.play_note("a", 60, 0)
    assert played == [60, 67] and not view.sounding


@pytest.mark.parametrize("mode", ["touch", "latch"])
def test_fader_moves_are_written_as_automation(desk, tmp_path, mode):
    view = desk.view
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="A", gain_db=-2, clips=[
        constant(tmp_path, desk, seconds=8)])]))
    view.set_automation_mode(0, mode)
    view.play()
    desk.wait()
    before = len(desk.window.history)
    desk.pull(0.5)
    token = object()
    view.begin_mix_gesture(token)
    for value in (-5.0, -8.0, -12.0):
        view.set_mix_value(0, "gain_db", value, token)
        level = desk.pull(0.1)[-1, 0]
        view.tick()
        assert level == pytest.approx(0.25 * 10 ** (value / 20), abs=1e-3)
    assert view.shown_value(view.model.tracks[0], "volume") == -12
    view.end_mix_gesture(token)
    desk.pull(0.5)
    view.tick()
    held = 0.25 * 10 ** ((-2 if mode == "touch" else -12) / 20)
    assert desk.pull(0.1)[-1, 0] == pytest.approx(held, abs=1e-3)
    desk.window.stop()
    track = view.model.tracks[0]
    assert track.gain_db == -2 and not view.writing
    AudioTrack.model_validate(track.model_dump())
    data = render_arrangement(view.model, desk.window.workstation.samples, ExportSettings())
    assert data[round(0.75 * RATE), 0] == pytest.approx(0.25 * 10 ** (-12 / 20), abs=0.01)
    assert data[round(0.4 * RATE), 0] == pytest.approx(0.25 * 10 ** (-2 / 20), abs=1e-3)
    assert data[round(1.35 * RATE), 0] == pytest.approx(held, abs=1e-3)
    assert len(desk.window.history) == before + 1
    desk.window.undo()
    assert not view.model.tracks[0].volume


def test_faders_follow_curves_and_shift_them(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", volume=[VolumePoint(beat=0, gain_db=-6)], clips=[
        constant(tmp_path, desk, seconds=8)])]))
    view.show_panel("mixer")
    view.play()
    desk.wait()
    desk.pull(0.1)
    view.tick()
    assert view.mixer.tracks[0].fader.value() == -60
    token = object()
    view.begin_mix_gesture(token)
    view.set_mix_value(0, "gain_db", -9.0, token)
    view.end_mix_gesture(token)
    assert view.model.tracks[0].gain_db == -3
    desk.window.stop()
    assert view.mixer.tracks[0].fader.value() == -30


def test_capture_as_recording_tap_tempo_and_position(desk, monkeypatch):
    view = desk.view
    view.set_model(Arrangement(bpm=120, tracks=[instrument_track(clips=[MidiClip(name="A", beats=16)])]))
    view.select(0, -1)
    view.play()
    desk.wait()
    desk.pull(2.5)
    view.play_note("a", 60, 90)
    desk.pull(0.5)
    view.play_note("a", 60, 0)
    desk.window.stop()
    view.play_note("a", 72, 90)
    view.capture_recording()
    assert [(event.pitch, round(event.start), round(event.length)) for event in view.clip().notes] == [(60, 5, 1)]
    view.capture_recording()
    assert len(view.clip().notes) == 1

    assert view.parse_position("3 2 1 1") == 9
    for beat in (0, 5.25, 17.5):
        assert view.parse_position(view.beat_text(beat)) == beat
    with pytest.raises(ValueError):
        view.parse_position("0")
    times = iter([10, 10.5, 11, 11.5, 20])
    monkeypatch.setattr("gui.arrangement_view.monotonic", lambda: next(times))
    view.model.bpm = 90
    for _ in range(4):
        view.tap_tempo()
    assert view.model.bpm == 120
    view.tap_tempo()
    assert view.model.bpm == 120


@pytest.mark.parametrize("width", [1100, 1200, 1300, 1480])
def test_control_bar_fits_every_window_width(desk, width):
    desk.window.resize(width, 680)
    for workspace in (0, 1):
        desk.window.workspaces.setCurrentIndex(workspace)
        for _ in range(4):  # Qt settles nested layouts over several passes.
            desk.app.processEvents()
        stack = desk.window.transport_stack
        assert stack.isVisible() and stack.width() >= stack.currentWidget().minimumSizeHint().width()
        assert desk.window.toolbar.sizeHint().width() <= width


def test_replaced_channel_strips_never_become_windows(desk):
    view = desk.view
    view.show_panel("mixer")
    for _ in range(3):
        view.add_track()
        view.set_send(0, "B", 0.5)
        view.remove_track()
    desk.app.processEvents()
    visible = [widget for widget in desk.app.topLevelWidgets() if widget.isVisible()]
    assert visible == [desk.window]


def test_musical_typing_closes_with_the_window(desk):
    desk.view.toggle_typing()
    assert desk.view.typing.isVisible()
    desk.window.close()
    assert not desk.view.typing.isVisible()


def test_key_commands_can_be_reassigned(desk):
    table = desk.window.commands
    assert not [name for name in table.commands for key in table.keys(name).split(" | ")
                if key and table.conflict(name, key)]
    table.assign("split", "M")
    assert "M" not in table.keys("mute_track")
    desk.view.add_track()
    QTest.keyClick(desk.view.timeline, Qt.Key.Key_M)
    assert not desk.view.track().mute
    assert '"split"' in table.path.read_text("utf-8")
    table.reset()
    QTest.keyClick(desk.view.timeline, Qt.Key.Key_M)
    assert desk.view.track().mute


def test_markers_and_midi_import(desk, tmp_path, monkeypatch):
    view = desk.view
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("Chorus", True))
    view.create_marker(8)
    view.step_marker(1)
    assert view.timeline.cursor == 8
    path = tmp_path / "Song.mid"
    path.write_bytes(write_midi(Arrangement(bpm=140, tracks=[instrument_track(clips=[
        MidiClip(name="A", beats=4, notes=[note(40, 0)])])])))
    view.import_files([str(path)], -1, 0)
    assert view.model.bpm == 140
    assert view.model.tracks[-1].kind == "instrument" and view.clip().notes[0].pitch == 40


def test_side_chain_ducks_and_follows_its_source(desk, tmp_path):
    view = desk.view
    pad = constant(tmp_path, desk)
    key = pad.model_copy(update={"beat": 2, "source_end": 0.5})  # 1.0 to 1.5 s at 120 BPM
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="Pad", clips=[pad]),
                                                AudioTrack(name="Kick", clips=[key], mute=True)]))
    desk.window.checkpoint()
    samples, settings = desk.window.workstation.samples, ExportSettings()
    view.insert_effect(("track", 0), 0, "compressor", show=False)
    effect = view.model.tracks[0].effects[0]
    view.set_effects(("track", 0), [effect.model_copy(update={"threshold_db": -40, "ratio": 10, "makeup_db": 0})])
    view.set_side_chain(("track", 0), 0, 1)
    assert [row for row, _ in view.side_chain_tracks(("track", 1))] == []  # would be a loop

    def level(data, second):
        return float(np.abs(data[round(second * RATE)]).max())

    ducked = render_arrangement(view.model, samples, settings)
    assert level(ducked, 0.8) == pytest.approx(0.25, abs=0.01)  # the muted key is heard by the compressor only
    assert level(ducked, 1.4) < 0.13
    alone = render_arrangement(view.model, samples, settings, 0)
    assert level(alone, 1.4) < 0.13

    before = view.model.model_copy(deep=True)
    view.model.tracks[1].clips = [key.model_copy(update={"beat": 0})]
    assert level(render_arrangement(view.model, samples, settings), 0.4) < 0.13
    view.model.tracks.pop(1)
    alone = render_arrangement(view.model, samples, settings)  # without its key it hears itself
    assert level(alone, 1.4) == pytest.approx(level(alone, 0.8), abs=0.01)

    view.set_model(before)
    view.select(0, 0)
    view.flatten_track()
    desk.wait()
    flat = render_arrangement(view.model, samples, settings)
    assert level(flat, 1.4) == pytest.approx(level(ducked, 1.4), abs=0.01)


def tone(folder, desk, level):
    path = folder / f"take{level}.wav"
    sf.write(path, np.full((RATE * 4, 2), level), RATE, subtype="FLOAT")
    return AudioClip(name=f"Take {level}", sample_id=desk.window.workstation.samples.import_file(path), duration=4)


def test_recording_over_a_region_makes_takes(desk, tmp_path):
    view = desk.view
    first, second, third = (tone(tmp_path, desk, level) for level in (0.1, 0.2, 0.3))
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="Voice", clips=[first])]))  # beats 0 to 8
    desk.window.checkpoint()
    samples, settings = desk.window.workstation.samples, ExportSettings()

    def heard(*seconds):
        data = render_arrangement(view.model, samples, settings)
        return [round(float(data[round(second * RATE), 0]), 2) for second in seconds]

    view.add_recording(0, [second.model_copy(update={"beat": 4})])  # 2 to 6 s, so it outlasts the first take
    assert heard(1, 3, 5) == [0.1, 0.2, 0.2]
    row, index = view.selection
    folder = next(index for index, clip in enumerate(view.model.tracks[0].clips) if clip.take_list)
    clip = view.model.tracks[0].clips[folder]
    assert (clip.beat, view.model.region_beats(clip), len(clip.takes)) == (4, 4, 2)
    view.choose_take(0, folder, 0)
    assert heard(1, 3, 5) == [0.1, 0.1, 0.2]
    restored = Arrangement.model_validate_json(view.model.model_dump_json())
    assert restored == view.model
    desk.window.undo()
    desk.window.undo()
    assert view.model.tracks[0].clips == [first]

    view.add_recording(0, [second, third])
    assert heard(1, 3) == [0.3, 0.3] and len(view.model.tracks[0].clips[0].takes) == 3
    view.timeline.marquee = (2, 4, 0, 0)  # comp: seconds 1 to 2 from the first take
    view.choose_take(0, 0, 0)
    assert heard(0.5, 1.5, 3) == [0.3, 0.1, 0.3]
    piece = next(index for index, clip in enumerate(view.model.tracks[0].clips) if clip.take == 0)
    view.choose_take(0, piece, 1)
    assert heard(0.5, 1.5, 3) == [0.3, 0.2, 0.3]
    view.unpack_takes(0, piece)
    assert len(view.model.tracks) == 3 and all(track.mute for track in view.model.tracks[1:])
    assert heard(0.5, 1.5, 3) == [0.3, 0.2, 0.3]
    assert not desk.errors


def test_cycle_recording_is_cut_into_runs(desk, tmp_path):
    clip = tone(tmp_path, desk, 0.4)
    runs = split_runs(clip, 0.5, 1.5, 4, 0.5)
    assert [(run.source_start, run.end, run.beat) for run in runs] == [(0.5, 2, 4), (2, 3.5, 4), (3.5, 4, 4)]
    assert len(split_runs(clip, 0.5, 1.5, 4, 0.6)) == 2  # the short rest is dropped
    assert len(split_runs(clip, 0.5, 0, 4, 0.5)) == 1


@pytest.fixture
def microphone(monkeypatch):
    """An input with four channels. What it records is handed to `desk.pull`."""
    names = ["Voice", "Guitar", "Left", "Right"]
    monkeypatch.setattr("gui.recording_panel.devices", lambda kind: ["Test input · Manual"])
    monkeypatch.setattr(EngineProcess, "describe", lambda *args, **options: {"channels": names, "panel": False})


def test_audio_recording_in_a_cycle_ends_as_takes(desk, microphone):
    view = desk.view
    view.set_model(Arrangement(bpm=120, count_in=0, tracks=[AudioTrack(name="Voice")]))
    desk.window.checkpoint()
    view.recording_panel.refresh_devices()
    view.timeline.time_range, view.timeline.loop = (4, 6), True  # one second per run
    view.record()
    desk.wait(lambda: view.recording_panel.recording)
    assert view.start_beat == 4
    desk.pull(3, np.repeat(np.array([0.1, 0.2, 0.3], dtype=np.float32), RATE)[:, None])
    view.record()
    desk.wait(lambda: not view.recording_panel.recording)
    (clip,) = view.model.tracks[0].clips
    assert (clip.beat, view.model.region_beats(clip), len(clip.takes), clip.take) == (4, 2, 3, 2)
    for take, level in ((0, 0.1), (1, 0.2), (2, 0.3)):
        view.choose_take(0, 0, take)
        data = render_arrangement(view.model, desk.window.workstation.samples, ExportSettings())
        assert float(data[round(2.5 * RATE)].max()) == pytest.approx(level, abs=0.01)
    assert not desk.errors


def test_midi_recording_in_a_cycle_merges_every_run(desk):
    view = desk.view
    view.set_model(Arrangement(bpm=120, count_in=0, tracks=[instrument_track()]))
    desk.window.checkpoint()
    view.select(0, -1)
    view.timeline.time_range, view.timeline.loop = (4, 8), True  # two seconds per run
    view.record()
    desk.wait()
    desk.pull(0.5)
    view.play_note("a", 60, 90)
    desk.pull(0.5)
    view.play_note("a", 60, 0)
    desk.pull(0.75)
    view.play_note("s", 64, 90)
    desk.pull(1)  # held across the end of the cycle
    view.play_note("s", 64, 0)
    view.stop_or_rewind()
    (clip,) = view.model.tracks[0].clips
    assert (clip.beat, clip.beats) == (4, 4)
    found = sorted((event.pitch, round(event.start, 1), round(event.length, 1)) for event in clip.notes)
    assert found == [(60, 1.0, 1.0), (64, 3.5, 0.5)]


def test_punch_recording_keeps_only_the_range(desk, microphone):
    view = desk.view
    view.set_model(Arrangement(bpm=120, count_in=0, tracks=[AudioTrack(name="Voice"), instrument_track()]))
    desk.window.checkpoint()
    view.recording_panel.refresh_devices()
    view.timeline.time_range, view.timeline.loop = (2, 4), True
    view.toggle_autopunch()
    view.select(0, -1)
    view.record()
    desk.wait(lambda: view.recording_panel.recording)
    assert view.start_beat == 0 and not view.playback.loop  # starts at the playhead and does not repeat
    desk.pull(3, np.repeat(np.array([0.1, 0.2, 0.3], dtype=np.float32), RATE)[:, None])
    view.record()
    desk.wait(lambda: not view.recording_panel.recording)
    (clip,) = view.model.tracks[0].clips
    assert (clip.beat, view.model.region_beats(clip)) == (2, 2)
    data = render_arrangement(view.model, desk.window.workstation.samples, ExportSettings())
    assert float(data[round(1.5 * RATE)].max()) == pytest.approx(0.2, abs=0.01)

    view.recording_panel.disarm()
    view.select(1, -1)
    view.seek(0)
    view.record()
    desk.wait()
    for pitch, wait in ((60, 1.25), (62, 1)):  # the first note ends inside the range but starts too early
        view.play_note(pitch, pitch, 90)
        desk.pull(wait)
        view.play_note(pitch, pitch, 0)
    view.stop_or_rewind()
    (clip,) = view.model.tracks[1].clips
    (event,) = clip.notes
    assert event.pitch == 62 and clip.beat + event.start == pytest.approx(2.5, abs=0.05)
    assert event.length == pytest.approx(1.5, abs=0.05)
    view.seek(4)
    view.record()
    assert desk.errors == ["The playhead is behind the punch range."]


def test_plugin_controls_are_automated(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="Pad", clips=[constant(tmp_path, desk)])]))
    desk.window.checkpoint()
    samples, settings = desk.window.workstation.samples, ExportSettings()
    view.insert_effect(("track", 0), 0, "gain")
    view.select(0, -1)
    view.show_automation(True)
    view.show_parameter((0, "makeup_db"))
    timeline = view.timeline
    assert timeline.parameter_label(0) == "Gain"
    for beat, value in ((0, 0), (4, -24)):
        QTest.mouseClick(timeline.viewport(), Qt.MouseButton.LeftButton,
                         pos=QPoint(round(timeline.x(beat)) + (beat == 0), round(timeline.point_y(0, value))))
    curve = view.model.tracks[0].effects[0].parameter_automation["makeup_db"]
    assert [point.beat for point in curve] == [0, 4]
    assert [point.value for point in curve] == pytest.approx([0, -24], abs=1)
    data = render_arrangement(view.model, samples, settings)
    levels = 20 * np.log10(data[[100, RATE, 2 * RATE - 100], 0] / 0.25)
    assert levels == pytest.approx([0, -12, -24], abs=1)
    assert Arrangement.model_validate_json(view.model.model_dump_json()) == view.model

    view.plugin_windows[0].choose("Default")  # a setting keeps the curves
    assert view.model.tracks[0].effects[0].parameter_automation
    view.set_automation_mode(0, "off")
    np.testing.assert_allclose(render_arrangement(view.model, samples, settings)[:RATE], 0.25, atol=1e-4)
    view.set_automation_mode(0, "read")
    view.remove_effect(("track", 0), 0)
    assert timeline.parameter(0) == "volume"
    desk.window.undo()
    assert len(view.model.tracks[0].effects[0].parameter_automation["makeup_db"]) == 2


def test_plugin_knob_writes_automation(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="Pad", clips=[constant(tmp_path, desk, seconds=8)])]))
    desk.window.checkpoint()
    view.insert_effect(("track", 0), 0, "gain")
    view.set_automation_mode(0, "touch")
    window = view.plugin_windows[0]
    view.start_playback(view.begin_playback)
    desk.wait()
    desk.pull(1)
    view.begin_mix_gesture(window)
    for value in (-6.0, -12.0, -12.0):
        window.edit({"makeup_db": value})
        assert window.body.controls["makeup_db"].knob.value() == pytest.approx(value, abs=0.1)
        desk.pull(0.5)
        view.tick()
    view.end_mix_gesture(window)
    effect = view.model.tracks[0].effects[0]
    points = effect.parameter_automation["makeup_db"]
    beats, values = zip(*[(point.beat, point.value) for point in points])
    assert effect.makeup_db == 0  # the setting itself stays
    assert np.interp([1.5, 2.1, 4.5, 6], beats, values) == pytest.approx([0, -6, -12, 0], abs=1)
    view.stop_or_rewind()
    desk.window.undo()
    assert not view.model.tracks[0].effects[0].parameter_automation
    assert not desk.errors


def test_grouped_tracks_move_together(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name=name, gain_db=gain, mix_group=group)
                                       for name, gain, group in (("A", 0, 1), ("B", -6, 1), ("C", -3, 0))]))
    desk.window.checkpoint()
    token = object()
    view.begin_mix_gesture(token)
    view.set_mix_value(0, "gain_db", -2.0, token)
    view.set_mix_value(0, "gain_db", -4.0, token)
    view.end_mix_gesture(token)
    assert [track.gain_db for track in view.model.tracks] == [-4, -10, -3]
    view.toggle(1, "mute")
    assert [track.mute for track in view.model.tracks] == [True, True, False]
    view.toggle_group_clutch()
    view.toggle(0, "mute")
    assert [track.mute for track in view.model.tracks] == [False, True, False]
    desk.window.undo()
    desk.window.undo()
    desk.window.undo()
    assert [track.gain_db for track in view.model.tracks] == [0, -6, -3]


def test_sustain_pedal_holds_notes():
    played = []
    device = MidiInput.__new__(MidiInput)
    device.active, device.sustained = set(), {}
    device.enqueue = lambda key, note, velocity: played.append((note, velocity))

    def send(status, first, second):
        device.receive(status | first << 8 | second << 16)

    send(0x90, 60, 100)
    send(0xB0, 64, 127)
    send(0x80, 60, 0)
    assert played == [(60, 100)]  # still sounding
    send(0x90, 60, 80)
    assert played[1:] == [(60, 0), (60, 80)]  # struck again
    send(0x80, 60, 0)
    send(0xB0, 64, 0)
    assert played[3:] == [(60, 0)] and not device.active


def sine_instrument():
    """The most tonal factory sound, held for the whole note."""
    return PATCHES["Bass"][0][0]


def main_pitch(audio, first, last):
    part = audio[round(first * RATE):round(last * RATE)].mean(axis=1)
    spectrum = np.abs(np.fft.rfft(part * np.hanning(len(part)), 2 ** 19))
    return np.fft.rfftfreq(2 ** 19, 1 / RATE)[spectrum.argmax()]


def test_pitch_bend_and_modulation_sound():
    clip = MidiClip(name="Bend", beats=8, notes=[MidiNote(pitch=57, start=0, length=6)])
    instrument = sine_instrument()
    plain = render_region(clip, instrument, 0.5, RATE)
    bent = render_region(clip.model_copy(update={"pitch_bend": [ControlPoint(beat=2, value=1)]}), instrument, 0.5, RATE)
    assert np.allclose(bent[:round(0.98 * RATE)], plain[:round(0.98 * RATE)], atol=1e-4)
    ratio = main_pitch(bent, 1.3, 2.8) / main_pitch(plain, 1.3, 2.8)
    assert 12 * np.log2(ratio) == pytest.approx(2, abs=0.05)
    assert abs(len(bent) - len(plain)) < 0.2 * RATE  # the key stays down for the same time
    wheel = render_region(clip.model_copy(update={"modulation": [ControlPoint(beat=0, value=1)]}), instrument, 0.5, RATE)
    assert np.isfinite(wheel).all() and np.abs(wheel[:RATE] - plain[:RATE]).max() > 0.01
    # A trimmed region starts with the value that holds there, and the wheels are neutral again after it.
    trimmed = MidiClip(name="Bend", beats=8, pitch_bend=[ControlPoint(beat=2, value=1)]).cropped(3, 5, 3)
    assert trimmed.played_controls("pitch_bend") == [(0, 1), (2, 0)]


def test_live_wheels_bend_sounding_notes(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="Bass", kind="instrument", instrument=sine_instrument())]))
    view.select(0, -1)
    view.play_note("key", 57, 100)
    plain = main_pitch(desk.pull(1), 0.3, 1)
    view.live.wheel("pitch_bend", -1.0)
    assert main_pitch(desk.pull(1), 0.1, 1) == pytest.approx(plain * 2 ** (-2 / 12), rel=0.003)
    view.live.wheel("pitch_bend", 0.0)
    assert main_pitch(desk.pull(1), 0.1, 1) == pytest.approx(plain, rel=0.003)
    view.play_note("key", 57, 0)
    assert np.abs(desk.pull(3)[-1000:]).max() < 1e-3


def test_wheels_are_recorded_and_exchanged(desk):
    view = desk.view
    device = MidiInput.__new__(MidiInput)
    device.active, device.sustained = set(), {}
    device.enqueue, device.control = view.play_note, view.play_control

    def send(status, first, second):
        device.receive(status | first << 8 | second << 16)

    view.set_model(Arrangement(bpm=120, count_in=0, tracks=[instrument_track()]))
    desk.window.checkpoint()
    view.select(0, -1)
    view.record()
    desk.wait()
    desk.pull(0.5)
    send(0x90, 60, 100)
    desk.pull(0.5)
    send(0xE0, 127, 127)
    send(0xB0, 1, 127)
    desk.pull(0.5)
    send(0xE0, 0, 64)
    send(0x80, 60, 0)
    desk.pull(0.2)
    view.stop()
    desk.wait()
    clip = view.model.tracks[0].clips[0]
    assert [point.value for point in clip.pitch_bend] == [1, 0]
    assert clip.pitch_bend[1].beat - clip.pitch_bend[0].beat == pytest.approx(1, abs=0.02)
    assert [point.value for point in clip.modulation] == [1]
    part = read_midi(write_midi(view.model)).parts[0].curves()
    assert [point.value for point in part["pitch_bend"]] == [1, 0]
    assert part["pitch_bend"][0].beat == pytest.approx(clip.beat + clip.pitch_bend[0].beat, abs=0.01)
    assert part["modulation"][-1].value == 0  # neutral after the region
    # Splitting and joining keeps the curve.
    view.select(0, 0)
    middle = clip.beat + (clip.pitch_bend[0].beat + clip.pitch_bend[1].beat) / 2
    left, right = cut(view.model, clip, middle)
    joined = view.joined_midi([*left, *right])
    assert [point.value for point in joined.pitch_bend] == [1, 0]


def test_controller_lane_is_drawn_and_deleted(desk):
    view = desk.view
    view.add_instrument_track()
    view.insert_regions([(0, MidiClip(name="Lead", beats=8, notes=[MidiNote(pitch=60, start=0, length=4)]))])
    desk.wait()
    view.show_panel("piano")
    desk.app.processEvents()
    roll, canvas = view.piano, view.piano.canvas
    roll.choose_lane("pitch_bend")

    def at(beat, value):
        return QPoint(round(canvas.x(beat)), round(canvas.value_y(value)))

    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at(1, 0))
    QTest.mouseMove(canvas.viewport(), at(3, 1))
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at(3, 1))
    curve = view.model.tracks[0].clips[0].pitch_bend
    values = {round(point.beat, 2): point.value for point in curve}
    assert values[2.0] == pytest.approx(0.5, abs=0.05) and max(values.values()) > 0.95
    assert curve[-1].value == 0 and curve[-1].beat == pytest.approx(3, abs=0.1)
    assert not canvas.selected and view.model.tracks[0].clips[0].notes[0].pitch == 60
    roll.store_curve("pitch_bend", [])
    assert not view.model.tracks[0].clips[0].pitch_bend
    desk.window.undo()
    assert view.model.tracks[0].clips[0].pitch_bend == curve


def test_hidden_tracks_take_no_room_but_play(desk):
    view, timeline = desk.view, desk.view.timeline
    for _ in range(3):
        view.add_instrument_track()
        view.insert_regions([(view.selection[0], MidiClip(name="Part", beats=4,
                                                          notes=[MidiNote(pitch=60, start=0, length=1)]))])
    desk.wait()
    third = timeline.y(2)
    view.select(1, -1)
    view.hide_track()
    assert timeline.y(2) == third - timeline.lane and view.selection[0] in (0, 2)
    assert timeline.track_at(timeline.y(2) + 5) == 2 and timeline.track_at(timeline.y(3) + 5) == 3
    assert timeline.region_at(desk.point(1, 2))[0] == 2
    view.show_panel("mixer")
    assert view.mixer.tracks[1].isHidden() and not view.mixer.tracks[2].isHidden()
    view.select(0, -1)
    view.step_track(1)
    assert view.selection[0] == 2
    assert render_mix(view.model, desk.window.workstation.samples, ExportSettings(), 1).any()
    view.toggle_hidden_tracks()
    assert timeline.y(2) == third and not view.mixer.tracks[1].isHidden()
    view.unhide_tracks()
    view.toggle_hidden_tracks()
    assert timeline.y(2) == third


def test_step_input_writes_notes_and_chords(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track()]))
    desk.window.checkpoint()
    view.insert_regions([(0, MidiClip(name="Steps", beat=4, beats=4))])
    desk.wait()
    view.select(0, 0)
    view.toggle_step_input()
    view.piano.snap.setCurrentText("1/8")

    def play(*pitches):
        for velocity in (90, 0):
            for pitch in pitches:
                # Notes of a MIDI keyboard arrive on the driver's thread.
                thread = Thread(target=view.play_note, args=(("midi", 0, pitch), pitch, velocity))
                thread.start()
                thread.join()
        desk.app.processEvents()

    play(50)  # the playhead is still in front of the region
    assert not view.clip().notes
    view.seek(4)
    play(60)
    view.step_rest()
    play(64, 67)
    assert [(note.pitch, note.start, note.length) for note in view.clip().notes] == [
        (60, 0, 0.5), (64, 1, 0.5), (67, 1, 0.5)]
    assert view.timeline.cursor == 5.5
    view.toggle_step_input()
    play(72)
    assert len(view.clip().notes) == 3
    # With the piano roll closed, nothing is written and stale selections do no harm.
    view.toggle_step_input()
    view.show_panel(None)
    play(72)
    assert len(view.clip().notes) == 3
    view.edit_clip(0, 0, view.clip().model_copy(update={"notes": []}))
    view.toggle_step_input()
    view.toggle_step_input()
    assert view.current_panel() == "piano" and not view.piano.canvas.selected


def test_track_alternatives_keep_their_regions(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track()]))
    desk.window.checkpoint()
    view.insert_regions([(0, MidiClip(name="First", beats=4, notes=[MidiNote(pitch=60, start=0, length=1)]))])
    view.new_alternative(0)
    track = view.model.tracks[0]
    assert not track.clips and len(track.every_clip) == 1 and track.alternative == 1
    view.insert_regions([(0, MidiClip(name="Second", beats=4))])
    view.new_alternative(0, copy=True)
    assert [clip.name for clip in track.clips] == ["Second"]
    view.choose_alternative(0, 0)
    assert [clip.name for clip in view.model.tracks[0].clips] == ["First"]
    model = Arrangement.model_validate_json(view.model.model_dump_json())
    assert [[clip.name for clip in other.clips] for other in model.tracks[0].alternatives] == [[], ["Second"], ["Second"]]
    desk.window.undo()
    assert [clip.name for clip in view.model.tracks[0].clips] == ["Second"]
    view.remove_alternatives(0)
    assert view.model.tracks[0].alternatives == [] and len(view.model.tracks[0].clips) == 1
    desk.wait()


def test_arpeggiator_plays_live(desk):
    """Watches a thread at work. Another program can disturb a single run, but not three."""
    for attempt in range(3):
        try:
            return check_live_arpeggiator(desk)
        except AssertionError:
            if attempt == 2:
                raise
            desk.view.arpeggiator.clear()
            sleep(0.5)


def check_live_arpeggiator(desk):
    view, played, released = desk.view, [], []
    track = instrument_track()
    track.midi_fx = [MidiFx(kind="transposer", shift=12), MidiFx(kind="arpeggiator", arp_rate="1/16", gate=0.2),
                     MidiFx(kind="velocity", velocity_offset=-10)]
    view.set_model(Arrangement(bpm=150, tracks=[track]))  # a step takes 0.1 seconds
    view.select(0, -1)
    view.live.note_on = lambda voice, pitch, velocity: played.append((monotonic(), pitch, velocity))
    view.live.note_off = lambda voice: released.append(voice)
    view.play_note("a", 60, 90)
    view.play_note("b", 64, 80)
    sleep(0.75)
    view.play_note("a", 60, 0)
    view.play_note("b", 64, 0)
    sleep(0.15)
    count = len(played)
    assert 6 <= count <= 9 and len(released) >= count
    assert [note[1:] for note in played[1:5]] in ([(76, 70), (72, 80)] * 2, [(72, 80), (76, 70)] * 2)
    # Steps come from a steady clock and do not add up the time a note takes.
    assert played[count - 1][0] - played[0][0] == pytest.approx((count - 1) * 0.1, abs=0.05)
    sleep(0.2)
    assert len(played) == count
    # A short tap still sounds once. A running song sets the grid.
    view.play_note("a", 60, 90)
    view.play_note("a", 60, 0)
    sleep(0.2)
    assert len(played) == count + 1
    start = monotonic() + 0.03
    view.arpeggiator.clock = lambda: (monotonic() - start) * 2.5
    view.play_note("a", 60, 90)
    sleep(0.45)
    view.play_note("a", 60, 0)
    for moment, *_ in played[count + 1:]:
        assert (moment - start + 0.05) % 0.1 == pytest.approx(0.05, abs=0.03)
    view.arpeggiator.close()


def test_covered_piano_roll_gets_no_editing_keys(desk, monkeypatch):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track()]))
    desk.window.checkpoint()
    view.insert_regions([(0, MidiClip(name="Part", beats=4, notes=[MidiNote(pitch=60, start=0, length=1)]))])
    desk.wait()
    view.select(0, 0)
    view.show_panel("piano")
    view.piano.select_all()
    view.show_panel("recording")
    view.select(0, -1)
    # Qt can leave the keyboard focus on the covered canvas.
    monkeypatch.setattr(view.piano.canvas, "hasFocus", lambda: True)
    desk.window.commands["cut"].trigger()
    desk.window.commands["delete"].trigger()
    assert [note.pitch for note in view.model.tracks[0].clips[0].notes] == [60]


def test_windows_keep_separate_backups(desk, tmp_path, monkeypatch):
    buttons, asked, answers = QMessageBox.StandardButton, [], []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: (asked.append(args[2]), answers.pop(0))[1])
    first = desk.window
    first.enable_session()
    desk.view.add_track()
    first.autosave()

    second = Desk(tmp_path, monkeypatch)
    second.window.enable_session()
    assert not asked and first.autosave_path.exists()  # its window is still open
    second.window.close()
    assert first.autosave_path.exists()

    first.autosave_lock.unlock()  # as if the program had crashed
    third = Desk(tmp_path, monkeypatch)
    answers.append(buttons.Yes)
    third.window.enable_session()
    assert "Restore the automatic backup" in asked[0] and len(third.view.model.tracks) == 1 and third.window.dirty
    assert third.window.autosave_path.exists() and not first.autosave_path.exists()  # it survives a second crash
    third.window.autosave_lock.unlock()
    fourth = Desk(tmp_path, monkeypatch)
    answers += [buttons.No]
    fourth.window.enable_session()
    assert not fourth.view.model.tracks and not third.window.autosave_path.exists()
    answers += [buttons.Discard] * 3
    for window in (fourth.window, third.window, first):
        window.close()


def test_an_edit_that_could_not_be_opened_again_is_taken_back(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track(clips=[MidiClip(name="A", beats=4)])]))
    desk.window.checkpoint()
    view.change(lambda: view.model.tracks[0].clips.append(constant(tmp_path, desk)))
    assert len(view.model.tracks[0].clips) == 1 and "belong on instrument tracks" in desk.errors.pop()
    assert desk.window.write_project(tmp_path / "song.afproj")
    desk.window.load(tmp_path / "song.afproj")
    desk.wait()
