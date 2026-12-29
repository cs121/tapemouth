"""Aftertouch, Note Repeat, MIDI FX, MIDI Transform, VCA faders, tempo ramps, chords, Flex Time and screensets."""

from threading import Event

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog

from audio.arrangement import mix_controls
from audio.engine_session import render_arrangement
from audio.flex_time import LEAD, detect_markers, quantize_markers, source_audio, warp
from audio.live_arpeggiator import LiveArpeggiator
from audio.midi import decode_wheel, wheel_message
from audio.midi_file import read_midi, write_midi
from audio.midi_fx import apply_midi_fx, live_notes
from audio.metering import LoudnessMeter, pitch_of
from audio.midi_transform import PRESETS, TICKS, Transform, transformed
from audio.session import session_tracks
from audio.tempo import estimate_tempo
from gui.flex_time import FlexTimeDialog, prepare_flex
from gui.meters import TunerWindow
from gui.midi_transform import TransformDialog
from gui.studio_dialogs import TimingDialog
from gui.take_lanes import TAKE_ROW
from models.arrangement import Arrangement, AudioClip, AudioTrack, ControlPoint, FlexMarker, MidiClip, Take, VcaFader
from models.chords import detect_chord, parse_chord
from models.midi_fx import MIDI_FX_FIELDS, MidiFx
from models.musical_time import TempoChange
from models.preset import ExportSettings
from sound import render_region
from test_tracks_workspace import RATE, constant, desk, instrument_track, note


def test_aftertouch_message_file_and_sound():
    assert decode_wheel(0xD0, 127, 0) == ("aftertouch", 1) and wheel_message("aftertouch", 2, 1) == bytes([0xD2, 127])
    pressure = [ControlPoint(beat=1, value=1)]
    clip = MidiClip(name="Pad", beats=4, notes=[note(60, 0, 4)], aftertouch=pressure)
    song = read_midi(write_midi(Arrangement(tracks=[instrument_track(clips=[clip])])))
    points = song.parts[0].curves()["aftertouch"]
    assert [(point.beat, point.value) for point in points] == [(1, 1), (4, 0)]
    instrument = instrument_track().instrument
    plain = render_region(clip.model_copy(update={"aftertouch": []}), instrument, 0.5, RATE)
    pressed = render_region(clip, instrument, 0.5, RATE)
    wheel = render_region(clip.model_copy(update={"aftertouch": [], "modulation": pressure}), instrument, 0.5, RATE)
    np.testing.assert_allclose(plain[:RATE // 3], pressed[:RATE // 3], atol=1e-3)
    assert not np.allclose(plain[RATE:2 * RATE], pressed[RATE:2 * RATE], atol=1e-2)
    np.testing.assert_allclose(pressed, wheel, atol=1e-5)


def test_new_midi_effects():
    repeater = MidiFx(kind="repeater", arp_rate="1/8", repeats=2, echo_velocity=0.5, echo_shift=12)
    assert apply_midi_fx([(1, 0.25, 60, 100)], [repeater]) == [
        (1, 0.25, 60, 100), (1.5, 0.25, 72, 50), (2, 0.25, 84, 25)]
    assert live_notes([repeater], 60, 100)[1] == (0.5, 72, 50)
    scale = MidiFx(kind="transposer", scale="major", tonic="D")
    assert [apply_midi_fx([(0, 1, pitch, 90)], [scale])[0][2] for pitch in (60, 62, 63, 65)] == [59, 62, 62, 64]
    random = MidiFx(kind="randomizer", pitch_random=5)
    notes = [(index, 1, 60, 90) for index in range(40)]
    result = apply_midi_fx(notes, [random])
    assert result == apply_midi_fx(notes, [random]) and {55, 65} <= {pitch for _, _, pitch, _ in result}


def test_delayed_note_starts_on_its_frame(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="Bass", kind="instrument",
                                                  instrument=instrument_track().instrument)]))
    view.select(0, -1)
    view.live.play_note(48, 100, 0.2, 0.1)
    sound = np.abs(desk.pull(1)[:, 0])
    assert np.flatnonzero(sound > 1e-6)[0] == pytest.approx(0.1 * RATE, abs=20)
    assert sound[round(0.2 * RATE):round(0.3 * RATE)].max() > 0.01 and sound[-RATE // 10:].max() < 1e-3


def test_note_repeat_plays_chords_and_records(desk):
    played, done = [], Event()

    def play(voice, pitch, velocity):
        played.append(pitch)
        if len(played) >= 6:
            done.set()

    engine = LiveArpeggiator(play, lambda voice: None, None,
                             lambda: (MidiFx(kind="repeater", arp_rate="1/32"), (), 300), lambda: None)
    engine.press("a", [(60, 90)])
    engine.press("b", [(64, 90)])
    assert done.wait(3)
    engine.close()
    assert played.count(60) >= 2 and played.count(64) >= 2

    view, sounded = desk.view, []
    view.set_model(Arrangement(tracks=[instrument_track()]))
    view.select(0, -1)
    view.live.open = lambda: None
    view.live.note_on = lambda key, pitch, velocity: sounded.append((key, pitch))
    view.live.note_off = lambda key: sounded.append((key, None))

    class Take:
        notes = []

        def note(self, key, pitch, velocity):
            self.notes.append((pitch, velocity))

    view.midi_take = take = Take()
    view.toggle_note_repeat()
    view.set_repeat_rate("1/32")
    view.play_note("key", 60, 80)
    desk.wait(lambda: take.notes.count((60, 80)) >= 3)
    view.play_note("key", 60, 0)
    view.arpeggiator.clear()
    desk.wait(lambda: not view.sounding)
    assert take.notes.count((60, 80)) == sum(pitch == 60 for _, pitch in sounded)
    view.midi_take = None
    view.toggle_note_repeat()
    sounded.clear()
    view.play_note("key", 62, 80)
    view.play_note("key", 62, 0)
    assert sounded == [(("key", 62), 62), (("key", 62), None)]


def test_vca_offsets_mutes_and_shows_a_strip(tmp_path, desk):
    view = desk.view
    clip = constant(tmp_path, desk, level=0.5, seconds=1)
    view.set_model(Arrangement(tracks=[AudioTrack(name=name, clips=[clip]) for name in "AB"]))
    view.show_panel("mixer")
    view.set_vca(0, 3)
    view.set_channel_value(("vca", 3), "gain_db", -6.0, None)
    strip = view.mixer.vcas[3]
    assert strip.readout.text() == "-6.0" and not view.mixer.tracks[0].vca.isHidden()
    controls, _ = mix_controls(view.model, RATE)
    assert controls[0].gains[0] == pytest.approx(10 ** -0.3) and controls[1].gains[0] == 1
    assert view.model.tracks[0].gain_db == 0
    strip.mute.click()
    assert mix_controls(view.model, RATE)[0][0].gains == (0, 0)
    assert Arrangement.model_validate_json(view.model.model_dump_json()).vcas == {3: VcaFader(gain_db=-6, mute=True)}
    view.set_vca(0, 0)
    assert not view.mixer.vcas and mix_controls(view.model, RATE)[0][0].gains[0] == 1


def test_tempo_ramp_in_clock_render_file_and_dialog(tmp_path, desk):
    model = Arrangement(bpm=60, bpm_ramp=True, tempos=[TempoChange(beat=8, bpm=120)])
    clock = model.clock
    assert [clock.bpm_at(beat) for beat in (0, 4, 8, 20)] == [60, 90, 120, 120]
    # Time under a linear ramp is the integral of 60 / tempo.
    assert clock.seconds(8) == pytest.approx(8 * np.log(2), abs=2e-3)
    for beat in (0, 1.3, 7.99, 8, 11):
        assert clock.beat(clock.seconds(beat)) == pytest.approx(beat)
    clip = constant(tmp_path, desk, seconds=1).model_copy(update={"beat": 8})
    audio = render_arrangement(model.model_copy(update={"tracks": [AudioTrack(name="Hit", clips=[clip])]}),
                               desk.window.workstation.samples, ExportSettings())
    assert np.flatnonzero(audio[:, 0])[0] == round(clock.seconds(8) * RATE)
    song = read_midi(write_midi(model.model_copy(update={"tracks": [instrument_track(clips=[
        MidiClip(name="M", beats=4, notes=[note(60, 0, 1)])])]})))
    assert len(song.tempos) == 32 and song.tempos[8] == pytest.approx(120)
    dialog = TimingDialog(desk.view, 0)
    dialog.glide.setChecked(True)
    dialog.accept()
    assert desk.view.model.bpm_ramp
    dialog = TimingDialog(desk.view, 4)
    dialog.bpm.setValue(150)
    dialog.accept()
    assert desk.view.model.clock.bpm_at(2) == 135
    dialog = TimingDialog(desk.view, 0)
    assert dialog.glide.isChecked() and dialog.grid.rowCount() == 2


def test_every_midi_effect_has_smart_controls(desk):
    track = instrument_track()
    track.midi_fx = [MidiFx(kind=kind) for kind in MIDI_FX_FIELDS]
    desk.view.set_model(Arrangement(tracks=[track]))
    desk.view.select(0, -1)
    desk.view.show_panel("smart")
    desk.app.processEvents()
    assert not desk.errors


def clicks(times, seconds=4, tone=0.0):
    """Short noise bursts at the given times over an optional tone."""
    data = np.zeros((RATE * seconds, 2), dtype=np.float32)
    if tone:
        data += (tone * np.sin(2 * np.pi * 220 * np.arange(len(data)) / RATE))[:, None].astype(np.float32)
    burst = np.random.default_rng(1).uniform(-0.8, 0.8, 960) * np.linspace(1, 0, 960)
    for time in times:
        data[round(time * RATE):round(time * RATE) + 960] += burst[:, None].astype(np.float32)
    return data


def onsets(data):
    return [round(marker.source + LEAD, 2) for marker in detect_markers(data, RATE)]


def test_flex_time_moves_transients_and_keeps_the_rest():
    played = [0.54, 1.03, 1.47, 2.05]
    data = clicks(played)
    markers = detect_markers(data, RATE)
    assert np.allclose([marker.source + LEAD for marker in markers], played, atol=0.004)
    np.testing.assert_array_equal(warp(data, markers, RATE), data)
    clock = Arrangement(bpm=120).clock
    moved = quantize_markers(markers, clock, 0, 1)
    assert np.allclose([marker.target + LEAD for marker in moved], [0.5, 1, 1.5, 2])
    result = warp(data, moved, RATE)
    assert len(result) == len(data) and onsets(result) == [0.5, 1, 1.5, 2]
    half = quantize_markers(markers, clock, 0, 1, strength=0.5)
    assert half[0].target + LEAD == pytest.approx((markers[0].source + LEAD + 0.5) / 2)
    # Two transients near one grid line: the nearer one is placed, the order stays.
    close = quantize_markers(detect_markers(clicks([0.97, 1.08, 2.0]), RATE), clock, 0, 1)
    assert close[0].target + LEAD == pytest.approx(1) and close[0].target < close[1].target < close[2].target
    # A steady tone keeps its pitch and has no gaps at the joints.
    tone = warp(clicks([], tone=0.5), [FlexMarker(source=1, target=1.3), FlexMarker(source=2, target=1.9)], RATE)[:, 0]
    spectrum = np.abs(np.fft.rfft(tone * np.hanning(len(tone))))
    assert np.argmax(spectrum) * RATE / len(tone) == pytest.approx(220, abs=1)
    levels = np.sqrt(np.mean(tone[:len(tone) // 480 * 480].reshape(-1, 480) ** 2, axis=1))
    assert levels.min() > 0.25


def test_flex_time_window_and_project(tmp_path, desk):
    path = tmp_path / "loop.wav"
    sf.write(path, clicks([0.54, 1.03, 1.47, 2.05]), RATE, subtype="FLOAT")
    view, samples = desk.view, desk.window.workstation.samples
    sample = samples.import_arrangement_file(path)
    clip = AudioClip(name="Loop", sample_id=sample, duration=4, beat=2)
    view.set_model(Arrangement(tracks=[AudioTrack(name="Loop", clips=[clip])]))
    view.select(0, 0)
    dialog = FlexTimeDialog(view, prepare_flex(view, clip))
    dialog.resize(900, 420)
    dialog.show()
    desk.app.processEvents()
    dialog.steps.setCurrentText("1/4")
    dialog.quantize()
    canvas = dialog.canvas
    x = round(canvas.x(dialog.markers[-1].target))
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(x, 80))
    QTest.mouseMove(canvas, QPoint(x + 100, 80))
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(x + 100, 80))
    assert dialog.markers[-1].target == pytest.approx(canvas.second(x + 100), abs=1e-6)
    count = len(dialog.markers)
    QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, pos=QPoint(round(canvas.x(3.5)), 80))
    assert len(dialog.markers) == count + 1
    dialog.accept()
    warped = view.clip()
    assert len(warped.flex_time) == count + 1
    audio = render_arrangement(view.model, samples, ExportSettings())
    assert onsets(audio)[:3] == [1.5, 2, 2.5]
    np.testing.assert_allclose(source_audio(samples, warped)[0][RATE:2 * RATE], audio[2 * RATE:3 * RATE], atol=1e-4)
    peaks = view.timeline.peaks[warped.source_key]
    assert np.abs(peaks[round(len(peaks) * 0.502 / 4) - 3:][:9]).max() > 0.4
    assert Arrangement.model_validate_json(view.model.model_dump_json()) == view.model
    view.open_editor()
    assert "Flex Time" in view.waveform_editor.title.text() and view.waveform_editor.audition.isEnabled()
    assert not any(control.isEnabled() for control in view.waveform_editor.sample_edits)
    desk.window.undo()
    assert not view.clip().flex_time
    with pytest.raises(ValueError):
        AudioClip(**clip.model_dump(exclude={"flex_time"}),
                  flex_time=[FlexMarker(source=1, target=2), FlexMarker(source=2, target=1)])


def test_chord_names_and_detection():
    for text, name in (("dm7", "Dm7"), ("F#m", "F♯m"), ("Bbmaj7", "B♭maj7"), ("Gsus", "Gsus4"), ("Bm7b5", "Bm7♭5"), ("C", "C")):
        assert parse_chord(text).name == name
    for wrong in ("", "H", "Cfoo"):
        with pytest.raises(ValueError):
            parse_chord(wrong)
    for name in ("C", "Am", "G7", "Dm7", "Fmaj7", "Bdim", "Asus4", "E♭", "C6", "Am7"):
        chord = parse_chord(name)
        assert detect_chord([(1, 48 + pitch) for pitch in chord.pitches]).name == name
    assert detect_chord([(1, 60)]) is None and detect_chord([(1, pitch) for pitch in range(60, 72)]) is None


def test_chord_track_editing_players_and_matching(desk, monkeypatch):
    view = desk.view
    bars = [(48, 52, 55), (45, 48, 52), (41, 45, 48), (43, 47, 50)]
    notes = [note(pitch, index * 4, 3.9) for index, chord in enumerate(bars) for pitch in chord]
    view.set_model(Arrangement(tracks=[instrument_track(clips=[MidiClip(name="Pad", beats=16, notes=notes)])]))
    view.select(0, 0)
    view.analyze_chords()
    assert [(chord.beat, chord.name) for chord in view.model.chords] == [(0, "C"), (4, "Am"), (8, "F"), (12, "G")]
    assert view.timeline.global_tracks
    desk.app.processEvents()
    timeline = view.timeline
    lane = round(timeline.ruler - 10)
    chord = view.model.chords[1]
    start = QPoint(round(timeline.x(4)) + 8, lane)
    desk.drag(start, start + QPoint(round(2 * timeline.scale), 0))
    assert chord.name == "Am" and [chord.beat for chord in view.model.chords] == [0, 6, 8, 12]
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("Dm7", True))
    QTest.mouseDClick(timeline.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(round(timeline.x(6)) + 8, lane))
    assert [chord.name for chord in view.model.chords] == ["C", "Dm7", "F", "G"]
    assert Arrangement.model_validate_json(view.model.model_dump_json()).chords == view.model.chords

    bass = session_tracks(view.model, 0, 4, [1], ["Bass"], intensity=0, follow=True)[0].clips[0]
    first = {start: next(note.pitch % 12 for note in bass.notes if note.start == start) for start in (0, 6, 8, 12)}
    assert first == {0: 0, 6: 2, 8: 5, 12: 7}
    view.show_panel("piano")
    view.piano.match_chords()
    assert {item.pitch % 12 for item in view.clip().notes if item.start == 8} <= {5, 9, 0}
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("", True))
    view.edit_chord(view.model.chords[0], 0)
    assert len(view.model.chords) == 3
    assert not desk.errors


def test_midi_transform_operations_and_window(desk):
    notes = [note(60, start, 0.5, velocity=80) for start in (0, 0.5, 1, 1.5, 2)]
    ramp = transformed(notes, range(5), PRESETS["Crescendo"])
    assert [item.velocity for item in ramp] == [40, 59, 78, 96, 115]
    human = transformed(notes, [1, 2], PRESETS["Humanize"], seed=3)
    assert human[0] == notes[0] and human[1] != notes[1] and abs(human[1].start - 0.5) <= 12 / TICKS
    changed = transformed(notes[:1], [0], Transform(operations={
        "pitch": ("Flip around", 64, 0), "length": ("Scale %", 50, 0), "position": ("Add", 480, 0)}))[0]
    assert (changed.pitch, changed.length, changed.start) == (68, 0.25, 0.5)
    fixed = transformed(notes[:1], [0], PRESETS["Fixed Note Length"])[0]
    assert fixed.length == 0.25 and transformed(notes, range(5), Transform()) == notes

    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track(clips=[MidiClip(name="A", beat=4, beats=4, notes=notes)])]))
    view.select(0, 0)
    view.show_panel("piano")
    dialog = TransformDialog(view)
    dialog.preset.setCurrentText("Accent the Beat")
    assert len(dialog.indices()) == 3
    dialog.accept()
    assert [item.velocity for item in view.clip().notes] == [98, 80, 98, 80, 98]
    dialog = TransformDialog(view)
    dialog.soft.setValue(90)
    dialog.select()
    assert view.piano.canvas.selected == {0, 2, 4}
    dialog = TransformDialog(view)
    dialog.delete()
    assert [item.start for item in view.clip().notes] == [0.5, 1.5]


def test_screensets_keep_layouts(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[instrument_track()]))
    view.show_panel("mixer")
    view.timeline.set_scale(50)
    view.recall_screenset(2)
    assert view.current_panel() == "mixer"
    view.show_panel("smart")
    view.library_toggle.click()
    view.timeline.set_scale(90)
    view.recall_screenset(1)
    assert view.current_panel() == "mixer" and not view.library_toggle.isChecked() and view.timeline.scale == 50
    view.recall_screenset(2)
    assert view.current_panel() == "smart" and view.library_toggle.isChecked() and view.timeline.scale == 90
    view.screenset_path.write_text('{"1": {"panel": 3}}', "utf-8")
    view.recall_screenset(1)
    assert "damaged" in desk.errors.pop()


def test_default_keys_have_no_conflicts(desk):
    table = desk.window.commands
    clashes = [(name, key) for name, command in table.commands.items() for key in command.default.split(" | ")
               if key and table.conflict(name, key)]
    assert not clashes


def take_folder(tmp_path, desk, count=3):
    """One region with takes of constant level 0.1, 0.2, …; the last one is heard."""
    clips = [constant(tmp_path, desk, level=0.1 * (number + 1), seconds=4) for number in range(count)]
    takes = [Take(name=f"Take {number + 1}", sample_id=clip.sample_id, duration=clip.duration)
             for number, clip in enumerate(clips)]
    return clips[-1].model_copy(update={"takes": takes, "take": count - 1})


def test_quick_swipe_comping(tmp_path, desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="Voice", clips=[take_folder(tmp_path, desk)]),
                                       AudioTrack(name="Other")]))
    timeline = view.timeline
    below = timeline.y(1)
    view.select(0, 0)
    title = timeline.clip_rect(0, view.clip())
    QTest.mouseClick(timeline.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(round(title.x()) + 8, round(title.y()) + 7))
    assert view.model.tracks[0].takes_open and timeline.y(1) == below + 3 * TAKE_ROW
    assert timeline.track_at(timeline.y(1) + 2) == 1 and timeline.track_at(timeline.y(1) - 2) == 0
    desk.app.processEvents()

    def lane(beat, number):
        return QPoint(round(timeline.x(beat)), round(timeline.y(0) + timeline.lane + (number + 0.5) * TAKE_ROW))

    def heard():
        audio = render_arrangement(view.model, desk.window.workstation.samples, ExportSettings())[:, 0]
        return [round(float(audio[round((beat / 2 + 0.25) * RATE)]), 2) for beat in range(8)]

    desk.drag(lane(2, 0), lane(4, 0))
    assert heard() == [0.3, 0.3, 0.1, 0.1, 0.3, 0.3, 0.3, 0.3]
    desk.drag(lane(3, 1), lane(6, 1))
    assert heard() == [0.3, 0.3, 0.1, 0.2, 0.2, 0.2, 0.3, 0.3]
    assert len(view.model.tracks[0].clips) == 4
    desk.drag(lane(2, 2), lane(6, 2))  # back to one take: the passages join again
    assert heard() == [0.3] * 8 and len(view.model.tracks[0].clips) == 1
    QTest.mouseClick(timeline.viewport(), Qt.MouseButton.LeftButton, pos=lane(5, 1))
    assert heard() == [0.2] * 8
    view.toggle_take_lanes(0)
    assert timeline.y(1) == below and not desk.errors


def test_punch_range_is_independent_of_the_cycle(desk):
    view, timeline = desk.view, desk.view.timeline
    view.set_model(Arrangement(tracks=[AudioTrack(name="A")]))
    view.set_range((0, 8), True)
    view.toggle_autopunch()
    assert view.punch_range() == (0, 8)
    left, right = QPoint(round(timeline.x(2)), 14), QPoint(round(timeline.x(5)), 14)
    edge = QPoint(round(timeline.x(8)), 14)
    desk.drag(edge, right)
    desk.drag(QPoint(round(timeline.x(0)), 14), left)
    assert view.punch_range() == (2, 5) and timeline.time_range == (0, 8)
    desk.drag(QPoint(round(timeline.x(8)), 4), QPoint(round(timeline.x(7)), 4))
    assert timeline.time_range == (0, 7) and view.punch_range() == (2, 5)
    QTest.mouseClick(timeline.viewport(), Qt.MouseButton.LeftButton, pos=left + QPoint(20, 0))
    assert not timeline.punch and timeline.loop


@pytest.mark.parametrize("bpm, offbeats", [(92, True), (128, False), (103.4, True)])
def test_tempo_of_a_recording(bpm, offbeats):
    step = 30 / bpm if offbeats else 60 / bpm
    times = np.arange(0.31, 11.5, step)
    found, first = estimate_tempo(clicks(times, 12), RATE)
    assert found == pytest.approx(bpm, abs=0.15)
    distance = (first - 0.31) % (60 / found)
    assert min(distance, 60 / found - distance) < 0.02


def test_tempo_commands(tmp_path, desk):
    assert estimate_tempo(clicks([0.5, 1.7], 4), RATE) is None
    path = tmp_path / "loop.wav"
    sf.write(path, clicks(np.arange(0.2, 7.9, 0.6), 8), RATE, subtype="FLOAT")
    view, samples = desk.view, desk.window.workstation.samples
    clip = AudioClip(name="Loop", sample_id=samples.import_arrangement_file(path), duration=8, beat=4)
    view.set_model(Arrangement(bpm=120, tracks=[AudioTrack(name="Loop", clips=[clip])]))
    view.select(0, 0)
    view.region_to_tempo()
    desk.wait(lambda: view.clip().sample_id != clip.sample_id)
    assert view.clip().length == pytest.approx(8 * 100 / 120, abs=0.01)
    desk.window.undo()
    view.select(0, 0)
    view.tempo_from_region()
    desk.wait(lambda: view.model.bpm == 100)
    assert (view.clip().beat + 0.2 * 100 / 60) % 1 == pytest.approx(0, abs=0.02)


def test_loudness_meter_and_window(tmp_path, desk):
    time = np.arange(RATE * 5) / RATE
    sine = np.repeat((10 ** (-23 / 20) * np.sin(2 * np.pi * 997 * time))[:, None], 2, axis=1).astype(np.float32)
    meter = LoudnessMeter(RATE)
    for start in range(0, len(sine), 1000):
        meter.add(sine[start:start + 1000])
    # EBU Tech 3341: a stereo sine of -23 dBFS reads -23 LUFS.
    for value in (meter.momentary, meter.short_term, meter.integrated, meter.true_peak):
        assert value == pytest.approx(-23, abs=0.1)
    assert meter.correlation == pytest.approx(1)
    meter.add(np.zeros((RATE * 5, 2), dtype=np.float32))
    assert meter.integrated == pytest.approx(-23, abs=0.2) and meter.momentary < -70

    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", clips=[constant(tmp_path, desk, level=0.5, seconds=4)])]))
    view.toggle_meters()
    view.play()
    desk.wait(lambda: view.playback is not None)
    view.meters.follow(view.playback)
    for _ in range(10):
        desk.pull(0.1)
        view.meters.follow(view.playback)
    assert view.meters.meter.recent.max() == pytest.approx(0.5, abs=1e-3) and len(view.meters.meter.energies) == 10
    assert not view.meters.grab().isNull()
    view.stop_or_rewind()
    view.toggle_meters()


def test_tuner(desk):
    time = np.arange(round(RATE * 0.13)) / RATE
    for frequency in (41.2, 82.4, 196.0, 440.0, 1046.5):
        tone = 0.3 * np.sin(2 * np.pi * frequency * time) + 0.15 * np.sin(4 * np.pi * frequency * time)
        assert 1200 * abs(np.log2(pitch_of(tone, RATE) / frequency)) < 2
    noise = np.random.default_rng(3).normal(0, 0.1, len(time))
    assert pitch_of(noise, RATE) is None and pitch_of(np.zeros(6000), RATE) is None
    tuner = TunerWindow(desk.window, lambda: (0.3 * np.sin(2 * np.pi * 441.5 * time), RATE))
    tuner.listen()
    assert tuner.note == "A3" and tuner.cents == pytest.approx(5.9, abs=1)
    desk.view.toggle_tuner()
    desk.view.tuner.listen()
    assert "Arm an input" in desk.view.tuner.hint and not desk.view.tuner.grab().isNull()
    desk.view.toggle_tuner()
