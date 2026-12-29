import os
from time import monotonic, sleep

import numpy as np
import soundfile as sf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from audio.engine_process import EngineProcess
from audio.engine_session import render_arrangement
from audio.generators.registry import GENERATORS
from audio.samples.performance_edit import loop_cycle, loop_seam, render_loop, transient_slices
from audio.samples.waveform_edit import NORMALIZE_PEAK, apply_sample_edits, nearby_zero_crossing
from gui.main_window import MainWindow
from gui.performance_tools import AutoSliceDialog, LoopEditorDialog
from models.arrangement import Arrangement, AudioClip, AudioTrack, ClipLoop, SampleEdit
from models.preset import ExportSettings
from sound import listen
from models.processing import Effect
from models.project import Project
from services.generation import Workstation


def test_arrangement_signal_path(tmp_path):
    source = tmp_path / "constant.wav"
    sf.write(source, np.full((8000, 2), 0.125), 8000, subtype="FLOAT")
    samples = Workstation(tmp_path / "library").samples
    clip = AudioClip(name="Constant", sample_id=samples.import_file(source), beat=2,
                     duration=1, fade_in=0.25, fade_out=0.25)
    track = AudioTrack(name="A", clips=[clip])
    other = AudioTrack(name="B", mute=True, solo=True,
                       clips=[clip.model_copy(update={"beat": 0})])
    arrangement = Arrangement(tracks=[track, other])
    settings = ExportSettings(tail_seconds=0.5)
    rate = settings.sample_rate
    data = render_arrangement(arrangement, samples, settings)
    assert len(data) == rate * 2.5
    assert not np.any(data[:rate])
    assert data[rate, 0] == 0
    assert 0.05 < data[rate * 9 // 8, 0] < 0.07
    assert np.isclose(data[rate * 3 // 2, 0], 0.125, atol=0.001)
    assert not np.any(data[rate * 2 - 1:])
    track.effects = [Effect(kind="delay", mix=1, amount=0.5, time=0.4)]
    effected = render_arrangement(arrangement, samples, settings)
    assert np.any(effected[rate * 2:])
    track.mute = True
    assert not np.any(render_arrangement(arrangement, samples, settings))
    assert np.array_equal(effected, render_arrangement(arrangement, samples, settings, 0))
    other.mute = False
    assert np.array_equal(render_arrangement(arrangement, samples, settings),
                          render_arrangement(arrangement, samples, settings, 1))
    other.solo = False
    track.mute = False
    mix = render_arrangement(arrangement, samples, settings)
    assert np.any(mix[:rate]) and np.any(mix[rate * 2:])
    arrangement.bpm = 60
    assert len(render_arrangement(arrangement, samples, settings, 0)) == rate * 3.5
    assert arrangement.aligned_beat(1.75) == 2
    arrangement.snap = "quarter"
    assert arrangement.aligned_beat(1.62) == 1.5


def test_arrangement_desktop_round_trip(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "tone.wav"
    frames = np.arange(12000)
    sf.write(source, 0.18 * np.sin(frames / 12), 12000)
    window = MainWindow(Workstation(tmp_path / "library"))
    errors = []
    window.fail = errors.append
    window.show()

    def wait_for_worker():
        deadline = monotonic() + 5
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None
        assert not errors

    try:
        view = window.arrangement
        view.add_track()
        view.add_track()
        view.import_files([str(source)], 0, 0)
        wait_for_worker()
        timeline = view.timeline
        canvas = timeline.viewport()
        origin = QPoint(timeline.header + 15, timeline.ruler + 30)
        target = origin + QPoint(timeline.scale, timeline.lane)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=origin)
        QTest.mouseMove(canvas, target)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=target)
        assert view.selection == (1, 0)
        assert view.clip().beat == 1
        view.inspector.numbers["fade_in"].setValue(0.2)
        view.bpm.setValue(90)

        stem = tmp_path / "stem.wav"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(stem), ""))
        view.export_track()
        wait_for_worker()
        data, rate = sf.read(stem)
        assert len(data) == round(rate * (1 + 60 / 90))
        assert not np.any(data[:round(rate * 60 / 90)])
        assert np.any(data[rate:])

        mix = tmp_path / "mix.wav"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(mix), ""))
        window.export_workspace()
        wait_for_worker()
        assert np.array_equal(data, sf.read(mix)[0])

        view.seek(1)
        view.play()
        wait_for_worker()
        assert view.playback.last - view.playback.first == rate
        window.stop()
        assert view.playback is None

        project = tmp_path / "session.afproj"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(project), ""))
        window.save_project()
        window.new_sound()
        assert not view.model.tracks
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(project), ""))
        window.open_project()
        assert view.model.bpm == 90
        assert view.model.tracks[1].clips[0].fade_in == 0.2
        window.undo()
        assert not view.model.tracks
        window.redo()
        assert len(view.model.tracks) == 2

        legacy = Project(sound=GENERATORS["hybrid"].create()).model_dump(exclude={"arrangement"})
        assert Project.model_validate(legacy).arrangement == Arrangement()
    finally:
        window.close()


def test_timeline_edit_range_and_loop(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "two-seconds.wav"
    sf.write(source, 0.15 * np.sin(np.arange(24000) / 27), 12000)
    window = MainWindow(Workstation(tmp_path / "library"))
    errors = []
    window.fail = errors.append
    window.show()
    view = window.arrangement
    timeline = view.timeline
    canvas = timeline.viewport()

    def wait_for_worker():
        deadline = monotonic() + 5
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None
        assert not errors

    def point(beat, y):
        return QPoint(round(timeline.x(beat)), y)

    def drag(start, end):
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)

    try:
        view.import_files([str(source)], -1, 0)
        wait_for_worker()
        bottom = timeline.ruler + timeline.lane - 12
        drag(point(0, bottom) + QPoint(2, 0), point(1, bottom) + QPoint(2, 0))
        assert view.clip().source_start == 0.5
        assert view.clip().beat == 1
        drag(point(4, bottom) - QPoint(2, 0), point(3, bottom) - QPoint(2, 0))
        assert view.clip().source_end == 1.5
        fade = timeline.fade_handle(timeline.clip_rect(0, view.clip()), view.clip(), "fade_in").toPoint()
        drag(fade, fade + QPoint(timeline.scale + 15, 0))
        assert 0.5 < view.clip().fade_in < 1

        settings = ExportSettings()
        before = render_arrangement(view.model, window.workstation.samples, settings)
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=point(2, 30))
        QTest.keyClick(timeline, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)
        assert len(view.selected_clips) == 2
        left, right = view.model.tracks[0].clips
        assert left.end == right.source_start == 1
        assert right.fade_in_start == 0.5
        reconstructed = Arrangement.model_validate_json(view.model.model_dump_json())
        np.testing.assert_array_equal(render_arrangement(reconstructed, window.workstation.samples, settings), before)
        window.undo()
        assert len(view.model.tracks[0].clips) == 1
        window.redo()
        assert len(view.model.tracks[0].clips) == 2

        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=point(1.5, timeline.ruler + 49))
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier,
                         pos=point(2.5, timeline.ruler + 49))
        assert view.selected_clips == {(0, 0), (0, 1)}
        QTest.keyClick(timeline, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=point(3, 30))
        QTest.keyClick(timeline, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        assert [clip.beat for clip in view.model.tracks[0].clips] == [1, 2, 3, 4]
        assert view.selected_clips == {(0, 2), (0, 3)}
        drag(point(3.5, timeline.ruler + 51), point(4.5, timeline.ruler + 51))
        assert [clip.beat for clip in view.model.tracks[0].clips] == [1, 2, 4, 5]

        drag(point(1, 10), point(3, 10))
        assert timeline.time_range == (1, 3)
        view.set_range(None)
        assert timeline.time_range is None and not timeline.loop
        drag(point(3, 10), point(1, 10))
        assert timeline.time_range == (1, 3) and view.loop_button.isChecked()
        range_path = tmp_path / "Range.wav"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(range_path), ""))
        view.export_range()
        wait_for_worker()
        data, rate = sf.read(range_path)
        assert len(data) == rate
        np.testing.assert_allclose(data, before[rate // 2:], atol=2 ** -23)

        view.play()
        wait_for_worker()
        assert view.playback.loop
        output = listen(window, 1.1)
        np.testing.assert_allclose(output[:rate - 500], before[rate // 2:-500], atol=1e-4)
        np.testing.assert_allclose(output[rate + 500:], output[500:rate // 10], atol=1e-4)
        view.tick()
        assert 1 < timeline.playhead < 1.5
        window.stop()

        view.timeline.cursor = 1.5
        view.snap.setCurrentIndex(view.snap.findData("half"))
        view.select(0, 1)
        view.move_clip(0, 1, 0, 1.5)
        view.toggle_selection(0, 0)
        view.crossfade()
        assert view.model.tracks[0].clips[0].fade_out == 0.25
        assert view.model.tracks[0].clips[1].fade_in == 0.25
    finally:
        window.close()


def test_live_mixer_controls_and_automation(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "constant.wav"
    sf.write(source, np.full((48000, 2), 0.2), 48000, subtype="FLOAT")
    window = MainWindow(Workstation(tmp_path / "library"))
    errors = []
    window.fail = errors.append
    window.show()
    view = window.arrangement
    timeline = view.timeline
    settings = ExportSettings()

    def wait_for_worker():
        deadline = monotonic() + 5
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None and not errors

    try:
        view.import_files([str(source)], -1, 0)
        wait_for_worker()
        view.show_mixer(True)
        view.play()
        wait_for_worker()
        playback = view.playback
        np.testing.assert_allclose(listen(window, 0.1)[-1], 0.2, atol=1e-6)
        view.tick()
        np.testing.assert_allclose(view.mixer.master.meter.level, [0.2, 0.2], atol=1e-4)

        strip = view.mixer.tracks[0]
        before = len(window.history)
        strip.fader.sliderPressed.emit()
        strip.fader.setValue(-30)
        strip.fader.setValue(-60)
        strip.fader.sliderReleased.emit()
        assert len(window.history) == before + 1
        strip.pan.setValue(1)
        view.mixer.master.fader.setValue(-60)
        assert view.playback is playback
        np.testing.assert_allclose(listen(window, 0.1)[-1], [0, 0.2 * 10 ** (-12 / 20)], atol=1e-5)
        strip.mute.click()
        np.testing.assert_allclose(listen(window, 0.1)[-10:], 0, atol=1e-5)
        strip.mute.click()

        view.show_automation(True)
        canvas = timeline.viewport()
        start = QPoint(round(timeline.x(0)), round(timeline.point_y(0, -12)))
        end = QPoint(round(timeline.x(1)), round(timeline.point_y(0, 0)))
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=end)
        assert len(view.track().volume) == 2
        QTest.mouseClick(canvas, Qt.MouseButton.RightButton, pos=end)
        assert len(view.track().volume) == 1
        view.edit_automation(0, None, (1, 0))
        assert view.playback is playback
        saved = Arrangement.model_validate_json(view.model.model_dump_json())
        exported = render_arrangement(saved, window.workstation.samples, settings)
        playback.seek(12000)
        np.testing.assert_allclose(listen(window, 0.1)[-100:], exported[16700:16800], atol=1e-5)
        stem = render_arrangement(saved, window.workstation.samples, settings, 0)
        np.testing.assert_allclose(exported, stem * 10 ** (-6 / 20), atol=1e-5)
    finally:
        window.close()


def test_waveform_source_edits():
    data = np.array([[-0.3, 0.2], [-0.2, 0.08], [0.04, -0.03], [0.2, -0.3], [0.3, -0.4]], dtype=np.float32)
    assert nearby_zero_crossing(data, 1, 1, 4, 3) == 2
    assert nearby_zero_crossing(data, 3, 3, 4, 3) == 3
    assert nearby_zero_crossing(data, 0, 0, 4, 3) == 0
    edits = [SampleEdit(kind="reverse", start=1, end=4), SampleEdit(kind="silence", start=2, end=3),
             SampleEdit(kind="normalize", start=3, end=5)]
    edited = apply_sample_edits(data, edits)
    np.testing.assert_array_equal(edited[:3], [data[0], data[3], [0, 0]])
    np.testing.assert_allclose(edited[3:], data[[1, 4]] * NORMALIZE_PEAK / 0.4, atol=1e-7)
    assert data[2, 0] == np.float32(0.04)


def test_waveform_editor_round_trip(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    rate = 48000
    path = tmp_path / "foley.wav"
    original = (((np.arange(8000) % 37) - 18) * 0.01).astype(np.float32)
    sf.write(path, original, rate, subtype="FLOAT")
    wav_bytes = path.read_bytes()
    window = MainWindow(Workstation(tmp_path / "library"))
    errors = []
    window.fail = errors.append
    window.show()
    view = window.arrangement
    clip = AudioClip(name="Foley", sample_id=window.workstation.samples.import_file(path),
                     duration=len(original) / rate)
    view.set_model(Arrangement(tracks=[AudioTrack(name="Foley", clips=[clip])]))
    window.checkpoint()
    app.processEvents()

    try:
        timeline = view.timeline
        QTest.mouseDClick(timeline.viewport(), Qt.MouseButton.LeftButton,
                         pos=QPoint(timeline.header + 10, timeline.ruler + 36))
        assert view.waveform_is_open()
        editor = view.waveform_editor
        editor.end.setValue(1220)
        editor.start.setValue(1000)
        assert editor.canvas.selection == (1000, 1220)
        editor.set_view(*editor.canvas.selection)
        assert editor.canvas.view == (1000, 1220)
        editor.process("reverse")
        editor.set_selection(2000, 2200)
        editor.process("silence")
        editor.set_selection(2600, 2750)
        editor.process("normalize")
        expected = original.copy()
        expected[1000:1220] = original[1000:1220][::-1]
        expected[2000:2200] = 0
        expected[2600:2750] *= NORMALIZE_PEAK / np.max(np.abs(expected[2600:2750]))
        np.testing.assert_allclose(editor.canvas.data[:, 0], expected, atol=1e-7)

        heard = []
        monkeypatch.setattr(window.preview, "play", lambda data, rate, loop=False: heard.append((data, rate)))
        editor.set_selection(990, 1240)
        editor.audition_selection()
        deadline = monotonic() + 5
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None and not errors
        np.testing.assert_array_equal(heard[0][0][:, 0], expected[990:1240])
        assert heard[0][1] == rate
        window.stop()

        editor.set_selection(800, 3000)
        editor.trim()
        assert editor.canvas.bounds == (800, 3000)
        assert round(view.clip().beat * view.model.seconds_per_beat * rate) == 800
        restored = Arrangement.model_validate_json(view.model.model_dump_json())
        rendered = render_arrangement(restored, window.workstation.samples, ExportSettings())
        expected = expected[:3000]
        expected[:800] = 0
        expected *= 10 ** (-3 / 20) / np.max(np.abs(expected))
        np.testing.assert_allclose(rendered[:, 0], expected, atol=1e-7)
        assert path.read_bytes() == wav_bytes

        window.undo()
        assert editor.canvas.bounds == (0, len(original))
        assert len(view.clip().sample_edits) == 3
        window.redo()
        assert editor.canvas.bounds == (800, 3000)
        view.show_mixer(True)
        assert view.mixer.isVisible() and not view.waveform_is_open()
    finally:
        window.close()


def test_record_long_take_and_reduce_noise(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path / "library"))
    errors = []
    window.fail = errors.append
    window.show()
    view = window.arrangement
    panel = view.recording_panel
    monkeypatch.setattr("gui.recording_panel.devices", lambda kind: ["Test input · Manual"])
    monkeypatch.setattr(EngineProcess, "describe", lambda *args: {"channels": ["Voice"], "panel": False})

    def wait_for_worker():
        deadline = monotonic() + 25
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None and not errors

    try:
        view.show_recording(True)
        panel.toggle_arm()
        assert view.track() is panel.armed
        view.seek(2)
        panel.toggle_take()
        assert panel.recording and not view.editing_surface.isEnabled()
        rate = 48000
        noise = np.random.default_rng(6).normal(0, 0.024, (31 * rate, 1)).astype(np.float32)
        noise[rate:2 * rate, 0] += 0.25 * np.sin(np.arange(rate) * 2 * np.pi * 440 / rate)
        for second in np.split(noise, 31):
            listen(window, 1, second)
        panel.tick()
        assert "31.0 s" in panel.caption.text()
        panel.finish()
        wait_for_worker()
        assert not window.preview.source and view.editing_surface.isEnabled()
        assert view.clip().duration == 31 and view.clip().beat == 2
        sample_id = view.clip().sample_id
        assert sample_id in window.workstation.samples.list_ids(arrangement=True)
        assert sample_id not in window.workstation.samples.list_ids()
        source = window.workstation.samples.load_arrangement(sample_id)[0]

        view.open_waveform()
        editor = view.waveform_editor
        editor.set_selection(0, rate)
        editor.learn_noise()
        editor.set_selection(rate, 3 * rate)
        played = []
        monkeypatch.setattr(window.preview, "play", lambda data, rate, loop=False: played.append(data))
        editor.preview_noise()
        wait_for_worker()
        assert len(played[0]) == 2 * rate
        assert not view.clip().sample_edits
        editor.apply_noise()
        wait_for_worker()
        assert view.clip().sample_edits[0].kind == "denoise"
        np.testing.assert_array_equal(editor.canvas.data[:rate], source[:rate])
        np.testing.assert_allclose(editor.canvas.data[rate:3 * rate], played[0], atol=1e-7)
        assert np.std(editor.canvas.data[2 * rate:3 * rate]) < 0.65 * np.std(source[2 * rate:3 * rate])
        assert np.std(editor.canvas.data[rate:2 * rate]) > 0.9 * np.std(source[rate:2 * rate])
        restored = Arrangement.model_validate_json(view.model.model_dump_json())
        mixed = render_arrangement(restored, window.workstation.samples, ExportSettings())
        np.testing.assert_allclose(mixed[rate:4 * rate, :1], editor.canvas.data[:3 * rate], atol=1e-7)
        np.testing.assert_array_equal(window.workstation.samples.load_arrangement(sample_id)[0], source)
    finally:
        if panel.recording:
            panel.finish()
            wait_for_worker()
        window.close()


def test_transients_and_seam_frames():
    rate = 48000
    data = np.zeros((rate, 1), dtype=np.float32)
    attacks = [rate // 5, rate // 2, 4 * rate // 5]
    for offset in attacks:
        frames = np.arange(2400)
        data[offset:offset + len(frames), 0] = 0.4 * np.cos(frames / 8) * np.exp(-frames / 500)
    slices = transient_slices(data, rate, 26, 12, 30, 90)
    assert [hit for _, _, hit in slices] == attacks
    assert all(first == hit - 576 and 0 < last - hit < rate // 10 for first, last, hit in slices)
    assert not transient_slices(np.zeros_like(data), rate, 26, 12, 30, 90)

    source = (np.arange(12, dtype=np.float32) / 20)[:, None]
    loop = ClipLoop(sample_rate=rate, start=2, end=10, crossfade_frames=2)
    cycle = loop_cycle(source, loop)
    np.testing.assert_array_equal(cycle, source[[8, 3, 4, 5, 6, 7]])
    seam, wrap = loop_seam(source, loop, 3)
    assert wrap == 3
    np.testing.assert_array_equal(seam, np.concatenate((cycle[-3:], cycle[:3])))
    settings = ExportSettings(sample_rate=96000, channels=2, fade_in=1, fade_out=1, tail_seconds=1)
    out = render_loop(source, loop, settings)
    assert out.shape == (12, 2)
    np.testing.assert_allclose(out[::2, 0], cycle[:, 0], atol=1e-6)
    np.testing.assert_array_equal(out[:, 0], out[:, 1])


def test_slice_review_and_loop_editor(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path / "library"))
    errors = []
    window.fail = errors.append
    window.show()
    view = window.arrangement
    rate = 48000
    data = np.zeros(rate, dtype=np.float32)
    for start in (9600, 24000, 38400):
        data[start:start + 800] = 0.3 * np.exp(-np.arange(800) / 180)
    path = tmp_path / "hits.wav"
    sf.write(path, data, rate, subtype="FLOAT")
    sample_id = window.workstation.samples.import_file(path)
    clip = AudioClip(name="Hits", sample_id=sample_id, duration=1, beat=1)
    view.set_model(Arrangement(tracks=[AudioTrack(name="Foley", clips=[clip])]))
    window.checkpoint()

    def wait_for_worker():
        deadline = monotonic() + 10
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None and not errors

    try:
        view.open_waveform_at(0, 0)
        editor = view.waveform_editor
        editor.set_selection(4800, 43200)
        review = AutoSliceDialog(editor, 30)
        assert review.rows.rowCount() == 3
        review.rows.item(1, 0).setCheckState(Qt.CheckState.Unchecked)
        editor.apply_slices(review.bounds, review.selected_ranges())
        track = view.model.tracks[0]
        assert len(track.clips) == 4
        assert [piece.name for piece in track.clips] == ["Hits", "Hits 01", "Hits 02", "Hits"]
        assert [round(piece.source_start * rate) for piece in track.clips] == [0, 8880, 37680, 43200]
        assert all(piece.sample_id == sample_id for piece in track.clips)
        assert np.isclose(track.clips[2].beat, 1 + 2 * 37680 / rate)
        review.close()
        window.undo()
        assert len(view.model.tracks[0].clips) == 1

        view.open_waveform_at(0, 0)
        editor.set_selection(8000, 12000)
        loop_tool = LoopEditorDialog(editor)
        loop_tool.overlap.setValue(10)
        heard = []
        monkeypatch.setattr(window.preview, "play", lambda audio, sample_rate, loop=False: heard.append((audio, loop)))
        loop_tool.preview_loop()
        spec = loop_tool.loop_spec()
        assert spec == ClipLoop(sample_rate=rate, start=8000, end=12000, crossfade_frames=480)
        assert heard[0][1]
        np.testing.assert_array_equal(heard[0][0], loop_cycle(data[:, None], spec))
        loop_tool.store()
        output = tmp_path / "Loop.wav"
        editor.store_loop(loop_tool.result_loop, output)
        wait_for_worker()
        restored = Arrangement.model_validate_json(view.model.model_dump_json())
        assert restored.tracks[0].clips[0].loop == spec
        exported, saved_rate = sf.read(output)
        assert saved_rate == rate and exported.shape == (3520, 2)
        np.testing.assert_allclose(exported[:, 0], heard[0][0][:, 0], atol=2 ** -23)
        assert view.clip().cropped(0.5, 1, 2).loop is None
        assert LoopEditorDialog(editor).loop_spec() == spec
    finally:
        window.close()
