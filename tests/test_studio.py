"""Cross-check the Studio editors against playback, saved project data and actual exports."""

from struct import unpack_from
from xml.etree import ElementTree as ET

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMenu
from PySide6.QtSvgWidgets import QSvgWidget

from audio.arrangement import mix_controls
from audio.engine_plugins import register
from audio.engine_session import click, render_arrangement, render_mix
from audio.live_loops import SceneStream
from audio.midi_file import read_midi, write_midi
from audio.pitch import detect_pitch
from audio.score import music_xml
from audio.session import session_tracks
from audio.spatial import speaker_gains, write_spatial
from gui.loop_grid import LoopGrid
from gui.region_editing import cut
from gui.region_studio import PitchDialog, ScoreDialog, analyse, prepare_score
from gui.spatial_mixer import SpatialDialog
from gui.stack_rows import STACK_ROW
from gui.studio_dialogs import PlayersDialog, StackDialog, TimingDialog
from models.arrangement import Arrangement, AudioClip, AudioTrack, ExternalPlugin, MidiClip, SpatialPosition, VolumePoint
from models.musical_time import MeterChange, TempoChange
from models.processing import Effect
from models.preset import ExportSettings
from services.generation import Workstation
from test_tracks_workspace import RATE, constant, desk, instrument_track, note


def mapped(**kwargs):
    return Arrangement(tempos=[TempoChange(beat=2, bpm=60), TempoChange(beat=6, bpm=180)],
                       meters=[MeterChange(beat=4, numerator=3, denominator=8),
                               MeterChange(beat=7, numerator=5, denominator=4)], **kwargs)


def test_tempo_and_meter_roundtrip():
    model = mapped(snap="bar")
    clock = model.clock
    assert clock.seconds(4) == 3 and clock.seconds(9) == 6
    for beat in [-4, 0, 0.125, 1, 2, 4.5, 6, 8, 24.75]:
        assert clock.beat(clock.seconds(beat)) == pytest.approx(beat)
    assert [clock.downbeat(i) for i in range(5)] == [0, 4, 5.5, 7, 12]
    assert [model.grid_beat(x) for x in (4.8, 6.3, 10.1)] == [5.5, 7, 12]
    model.tracks = session_tracks(model, 0, 4, [1, 5, 6, 4])
    assert model.tracks == session_tracks(model, 0, 4, [1, 5, 6, 4])
    for track in model.tracks:
        clip = track.clips[0]
        assert clip.beats == 12 and len(clip.notes)
        assert all(0 <= n.start < n.start + n.length <= 12 for n in clip.notes)
    restored = Arrangement()
    read_midi(write_midi(model)).apply_time(restored)
    assert restored.tempos == model.tempos and restored.meters == model.meters
    with pytest.raises(ValueError):
        Arrangement(tempos=model.tempos[::-1])


def test_render_and_edit_across_tempo(desk, tmp_path):
    samples = desk.window.workstation.samples
    clip = constant(tmp_path, desk, seconds=4).model_copy(update={"beat": 1})
    model = mapped(tracks=[AudioTrack(name="Stem", clips=[clip], volume=[VolumePoint(beat=4, gain_db=-6)])])
    assert model.duration == 4.5
    assert model.clip_beats(clip) == 4.5
    controls, _ = mix_controls(model, RATE)
    assert controls[0].point_frames == (3 * RATE,)
    audio = render_arrangement(model, samples, ExportSettings())
    left, right = cut(model, clip, 3)
    assert left[0].end == right[0].source_start == 1.5
    model.tracks[0].clips = left + right
    np.testing.assert_array_equal(audio, render_arrangement(model, samples, ExportSettings()))
    view = desk.view
    view.set_model(model)
    view.timeline.global_tracks = True
    view.timeline.refresh()
    desk.app.processEvents()
    assert view.beat_text(6) == "3 2 1 1"
    assert view.parse_position("4 2") == 8
    view.seek(4)
    assert view.bpm.value() == 60 and view.signature.text() == "3/8"
    view.step_bar(1)
    assert view.timeline.cursor == 5.5
    view.play()
    desk.wait()
    assert view.playback.transport_frame() == 4.5 * RATE


def test_repeated_midi_and_metronome(desk):
    clip = MidiClip(name="Loop", beats=2, loop_beats=6, notes=[note(60, 1, 0.25)])
    model = mapped(tracks=[instrument_track(clips=[clip])], metronome=True)
    audio = render_mix(model, None, ExportSettings())
    for seconds in (0.5, 2, 4):
        index = round(seconds * RATE)
        assert np.max(np.abs(audio[index:index + 500])) > 10 * np.max(np.abs(audio[index - 300:index]))
    model.tracks[0].mute = True
    desk.view.set_model(model)
    desk.view.play()
    desk.wait()
    output = desk.pull(4.6)
    for frequency, positions in ((1760, [0, 3, 4.5]), (1174, [3.5])):
        for position in positions:
            at = round(position * RATE)
            np.testing.assert_allclose(output[at:at + 500, 0], click(RATE, frequency)[:500], atol=2e-2)


def test_pitch_edit_and_saved_audio(tmp_path, desk):
    samples = desk.window.workstation.samples
    path = tmp_path / "voice.wav"
    time = np.arange(RATE) / RATE
    sf.write(path, 0.2 * np.sin(time * 2 * np.pi * 440), RATE)
    clip = AudioClip(name="Vocal", duration=1, sample_id=samples.import_file(path))
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="Voice", clips=[clip])]))
    view.select(0, 0)
    assert not detect_pitch(np.zeros(RATE), RATE)
    dialog = PitchDialog(view, analyse(view, clip))
    assert len(dialog.boxes) == 1
    assert dialog.boxes[0][0].pitch == pytest.approx(69, abs=0.1)
    dialog.boxes[0][1].setValue(3)
    dialog.accept()
    saved = Arrangement.model_validate_json(view.model.model_dump_json())
    audio = render_arrangement(saved, samples, ExportSettings())
    assert len(audio) == RATE and np.argmax(abs(np.fft.rfft(audio[:, 0]))) == pytest.approx(523, abs=3)
    assert saved.tracks[0].clips[0].sample_id == clip.sample_id
    desk.window.undo()
    assert not view.clip().flex_pitch


def test_missing_plugin_is_reported(tmp_path):
    samples = Workstation(tmp_path / "library").samples
    with pytest.raises(ValueError):
        ExternalPlugin(plugin_id="../someone.vst3", name="Not authorized")
    (tmp_path / "Example.vst3").touch()
    with pytest.raises(ValueError, match="no plug-in"):
        register(samples, tmp_path / "Example.vst3")
    track = instrument_track(clips=[MidiClip(name="A", beats=4, notes=[note(60, 0)])],
                             effects=[Effect(kind="external", plugin=ExternalPlugin(plugin_id="a" * 32, name="Missing"))])
    with pytest.raises(ValueError, match="Missing is not installed"):
        render_mix(Arrangement(tracks=[track]), samples, ExportSettings())
    track.effects[0].enabled = False
    assert render_mix(Arrangement(tracks=[track]), samples, ExportSettings()).any()
    with pytest.raises(ValueError, match="Import audio"):
        render_mix(Arrangement(), samples, ExportSettings())


def test_score_ties_meter_and_pdf(desk, tmp_path, monkeypatch):
    clip = MidiClip(name="Keys & Strings", beats=7, notes=[note(60, 3, 2), note(64, 3, 2), note(67, 3.5, 1)])
    model = mapped(tracks=[instrument_track(clips=[clip])])
    xml = ET.fromstring(music_xml(model, clip))
    assert xml.findtext(".//part-name") == clip.name
    assert xml.find(".//tie[@type='start']") is not None and xml.find(".//tie[@type='stop']") is not None
    assert xml.find(".//chord") is not None and xml.find(".//backup") is not None
    assert [x.text for x in xml.findall(".//beat-type")] == ["4", "8"]
    dialog = ScoreDialog(desk.view, prepare_score(model, clip))
    assert b"<svg" in dialog.pages[0]
    page = dialog.findChild(QSvgWidget)
    image = page.grab().toImage()
    assert any(image.pixelColor(x, y).lightness() < 60 for y in range(0, image.height(), 2)
               for x in range(0, image.width(), 3))
    pdf = tmp_path / "score.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(pdf), ""))
    dialog.save_pdf()
    assert pdf.read_bytes().startswith(b"%PDF") and pdf.stat().st_size > 3000


def test_studio_dialogs_stacks_and_launch(desk, monkeypatch):
    view = desk.view
    timing = TimingDialog(view, 4)
    timing.bpm.setValue(95)
    timing.meter.setChecked(True)
    timing.n.setValue(3)
    timing.accept()
    assert view.model.clock.meter(5) == (3, 4) and view.model.clock.bpm_at(5) == 95
    PlayersDialog(view).accept()
    assert len(view.model.tracks) == 3 and view.clip().is_midi
    menu = QMenu()
    view.fill_studio(menu)
    assert sum(not a.isSeparator() for a in menu.actions()) == 8
    stack = StackDialog(view)
    stack.tracks.item(1).setCheckState(Qt.CheckState.Checked)
    stack.collapsed.setChecked(True)
    stack.accept()
    assert view.timeline.shown_rows() == [2]
    assert view.model.groups["A"].stack
    timeline = view.timeline
    assert timeline.stack_heads() == {"A": (0, 0)} and timeline.track_at(timeline.stack_top("A") + 5) == 2
    QTest.mouseClick(timeline.viewport(), Qt.MouseButton.LeftButton,
                     pos=timeline.stack_rects("A")["fold"].center().toPoint())
    assert view.timeline.shown_rows() == [0, 1, 2]
    top = timeline.stack_top("A")
    assert timeline.y(0) == top + STACK_ROW and timeline.y(1) == timeline.y(0) + timeline.lane
    assert timeline.stack_at(top + 5) == "A" and timeline.stack_at(timeline.y(0) + 5) is None
    assert [timeline.track_at(timeline.y(row) + 5) for row in range(4)] == [0, 1, 2, 3]
    view.move_track(2, 1)
    assert [track.group for track in view.model.tracks] == ["A", "A", "A"]
    desk.window.undo()
    view.move_track(0, 3)
    assert [track.group for track in view.model.tracks] == ["A", None, None]
    desk.window.undo()
    view.solo_stack("A", True)
    assert [track.solo for track in view.model.tracks] == [True, True, False]
    desk.window.undo()
    view.select(0, -1)
    StackDialog(view).dissolve()
    assert view.timeline.shown_rows() == [0, 1, 2]
    view.select(0, 0)
    launcher = LoopGrid(view)
    launcher.capture()
    track = view.track()
    assert track.cells[0] == track.clips[0] and track.cells[0] is not track.clips[0]
    monkeypatch.setattr(desk.window.preview, "start_output", lambda *args: None)
    launcher.launch_scene(0)
    desk.wait(lambda: launcher.stream is not None)
    assert len(launcher.stream.audio) == 2 * RATE
    launcher.commit()
    assert len(track.clips) == 2 and track.clips[-1].beats == 4
    assert Arrangement.model_validate_json(view.model.model_dump_json()) == view.model
    output = np.empty((8, 2))
    stream = SceneStream(np.ones((3, 2)), {0: 0})
    stream.pending.put((np.full((2, 2), -1), {0: 1}))
    stream.callback(output, 8, None, None)
    np.testing.assert_array_equal(output[:, 0], [1, 1, 1, -1, -1, -1, -1, -1])


def test_adm_and_714_output(tmp_path, desk):
    view = desk.view
    clip = constant(tmp_path, desk, level=0.125, seconds=1)
    model = Arrangement(tracks=[AudioTrack(name="Above & behind", clips=[clip]),
                                AudioTrack(name="Bass", clips=[clip])])
    view.set_model(model)
    editor = SpatialDialog(view)
    mode, x, y, z = editor.routes[0]
    mode.setCurrentIndex(1)
    x.setValue(-1)
    y.setValue(-1)
    z.setValue(1)
    editor.routes[1][0].setCurrentText("LFE")
    editor.accept()
    assert np.sum(speaker_gains(SpatialPosition(x=0.2, y=0.5, z=0.3)) ** 2) == pytest.approx(1)
    for adm in (True, False):
        path = write_spatial(tmp_path / f"mix{adm}.wav", model, desk.window.workstation.samples, ExportSettings(), adm)
        audio, rate = sf.read(path)
        assert rate == RATE and audio.shape == (RATE, 11 if adm else 12)
        assert np.allclose(audio[:, [3, 10]], 0.125)
        assert np.count_nonzero(audio) == 2 * RATE
        assert sf.info(path).subtype == "PCM_24"
        if adm:
            raw = path.read_bytes()
            assert unpack_from("<I", raw, 4)[0] == len(raw) - 8
            pos = raw.index(b"axml")
            xml = ET.fromstring(raw[pos + 8:pos + 8 + unpack_from("<I", raw, pos + 4)[0]])
            assert len(xml.findall(".//{*}audioTrackUID")) == 11
            assert xml.findtext(".//{*}frequency[@typeDefinition='lowPass']") == '120'
            assert xml.findall(".//{*}audioObject")[-1].attrib["audioObjectName"] == "Above & behind"
            assert unpack_from("<HH", raw, raw.index(b"chna") + 8) == (11, 11)
