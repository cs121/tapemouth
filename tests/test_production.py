"""Exercise mix reuse, recording and transfer through the real render and file paths."""

import os
from threading import Event, current_thread, main_thread
from time import monotonic, sleep
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from audio.calibration import measure
from audio.samples.sample_loader import SampleLibrary
from audio.devices import AudioSettings
from audio.engine_plugins import registry
from audio.engine_process import EVENTS, GRAPH, PATCH, EngineProcess, shared
from audio.engine_graph import Compiler
from audio.engine_session import EngineSession, render_mix
from audio.recording import BUFFER_SECONDS, DiskTake
from gui.audio_settings import AudioDialog
from gui.input_routing import InputRouting
from models.arrangement import Arrangement, AudioTrack, ExternalPlugin, MidiClip, Take, TrackAlternative
from models.layer import SampleLayer
from models.project import Project
from models.slice_kit import SliceKit
from models.preset import ExportSettings, SoundSpecification
from models.processing import Effect
from services.project_pack import read_pack, write_pack
from test_tracks_workspace import RATE, constant, desk, instrument_track, microphone, note


def test_only_changes_reach_the_engine(desk, monkeypatch):
    view = desk.view
    view.set_model(Arrangement(tracks=[
        instrument_track(clips=[MidiClip(name="Low", beats=4, notes=[note(39, 0)])]),
        instrument_track(clips=[MidiClip(name="High", beats=4, notes=[note(44, 1)])], group="A")]))
    view.play()
    desk.wait()
    desk.pull(0.1)
    sent, send = [], EngineProcess.send
    monkeypatch.setattr(EngineProcess, "send", lambda self, request, *args: (sent.append(request), send(self, request, *args))[1])
    view.change(lambda: setattr(view.model.tracks[0], "gain_db", -3), live=True)
    desk.pull(0.1)
    assert EVENTS not in sent and (sent.count(PATCH) >= 1 or sent.count(GRAPH) >= 1)
    view.change(lambda: setattr(view.model.tracks[1].clips[0], "beat", 2))
    desk.pull(0.1)
    assert sent.count(EVENTS) == 1


def test_device_settings(desk, microphone, monkeypatch):
    monkeypatch.setattr("gui.audio_settings.devices", lambda kind: ["Studio · ASIO"])
    dialog = AudioDialog(desk.window)
    assert dialog.asio.isHidden()
    dialog.output.setCurrentIndex(1)
    assert not dialog.asio.isHidden() and dialog.pair.count() == 2
    dialog.pair.setCurrentIndex(1)
    dialog.block.setCurrentIndex(dialog.block.findData(64))
    dialog.offset.setValue(350)
    prefs = dialog.settings()
    prefs.save(desk.window.workstation.root)
    assert AudioSettings.load(desk.window.workstation.root) == prefs
    assert (prefs.output, prefs.first_output, prefs.blocksize, prefs.offset) == ("Studio · ASIO", 2, 64, 350)
    dialog.timer.stop()


def test_multitrack_cycle_offset_and_undo(desk, microphone):
    view = desk.view
    view.set_model(Arrangement(count_in=0, tracks=[AudioTrack(name="Voice")]))
    desk.window.preview.settings = AudioSettings(offset=48)
    view.select(0, -1)
    view.show_recording(True)
    panel = view.recording_panel
    dialog = InputRouting(view, panel.names)
    source = dialog.rows[1][0]
    source.setCurrentIndex(next(i for i in range(source.count()) if source.itemData(i) == (2, 3)))
    panel.arm_routes(dialog.routes())
    assert view.armed_rows() == [0, 1] and not panel.monitor.isChecked()
    view.timeline.time_range, view.timeline.loop = (0, 2), True
    view.record()
    desk.wait(lambda: panel.recording)
    data = np.tile(np.array([0.1, 0.0, 0.7, -0.3], dtype=np.float32), (RATE * 2 + 48, 1))
    data[:48] = 0
    desk.pull(len(data) / RATE, data)
    panel.tick()
    assert len(panel.bars) == 2 and panel.bars[1].value() > panel.bars[0].value() > 0
    view.record()
    desk.wait(lambda: not panel.recording)
    clips = [track.clips[0] for track in view.model.tracks]
    assert all(len(clip.takes) == 2 for clip in clips)
    for clip, expected in zip(clips, ([0.1], [0.7, -0.3])):
        assert clip.source_start == pytest.approx(1.001)
        data, _ = desk.window.workstation.samples.load_arrangement(clip.sample_id)
        assert not data[47].any()
        np.testing.assert_allclose(data[48], expected, atol=1e-6)
    desk.window.undo()
    assert len(view.model.tracks) == 2 and not any(track.clips for track in view.model.tracks)
    desk.window.redo()
    assert all(track.clips for track in view.model.tracks)


def test_monitoring_through_the_track_and_latency(desk, microphone):
    view, preview = desk.view, desk.window.preview
    view.set_model(Arrangement(count_in=0, tracks=[AudioTrack(name="Voice", gain_db=-6)]))
    view.select(0, -1)
    view.show_recording(True)
    panel = view.recording_panel
    panel.monitor.setChecked(True)
    panel.toggle_arm()
    voice = np.full((RATE, 1), 0.3, dtype=np.float32)
    np.testing.assert_allclose(desk.pull(1, voice)[-1], 0.3 * 10 ** (-6 / 20), atol=1e-4)
    shared().device.update(latency=100, input_latency=44)
    view.record()
    desk.wait(lambda: panel.recording)
    np.testing.assert_allclose(desk.pull(1, voice)[-1], 0.3 * 10 ** (-6 / 20), atol=1e-4)
    view.record()
    desk.wait(lambda: not panel.recording)
    assert view.clip().source_start == pytest.approx(0.003) and panel.input is not None
    panel.disarm()
    assert not preview.source and not panel.monitor.isChecked() and not desk.pull(0.1, voice[:4800])[-1].any()


def test_keys_sound_while_the_song_plays(desk, tmp_path):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", clips=[constant(tmp_path, desk)]), instrument_track()]))
    view.select(1, -1)
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.25, atol=1e-5)
    view.play_note("a", 48, 100)
    assert np.abs(desk.pull(0.2) - 0.25).max() > 0.01
    view.play_note("a", 48, 0)
    np.testing.assert_allclose(desk.pull(1.4)[-1], 0.25, atol=1e-3)


def test_portable_project_carries_nested_media(desk, tmp_path):
    library = desk.window.workstation.samples
    clips = [constant(tmp_path, desk, (i + 1) / 10, seconds=1) for i in range(8)]
    ids = [clip.sample_id for clip in clips]
    clips[0].takes = [Take(name=f"Take {i}", sample_id=ids[i], duration=1) for i in (0, 1)]
    kit = SliceKit()
    kit.pads[0].samples = [ids[2]]
    clips[3].sampler_kit = kit
    project = Project(
        sound=SoundSpecification(layers=[SampleLayer(name="Layer", sample_id=ids[4], sample_pool=[ids[5]])]),
        arrangement=Arrangement(tracks=[AudioTrack(
            name="Drums", clips=[clips[0]], cells={2: clips[3]},
            alternatives=[TrackAlternative(name="A"), TrackAlternative(name="B", clips=[clips[6]])],
            effects=[Effect(kind="external", plugin=ExternalPlugin(name="Third party", plugin_id="c" * 32), enabled=False)],
        )], master_effects=[Effect(kind="convolution", ir_sample_id=ids[7], enabled=False)]))
    destination = tmp_path / "session.afpack"
    assert write_pack(destination, project, library) == len(ids)
    with ZipFile(destination) as pack:
        assert set(pack.namelist()) == {"project.afproj", "labels.json", *(f"samples/{key}" for key in ids)}
    empty = SampleLibrary(tmp_path / "empty")
    loaded = read_pack(destination, empty)
    assert loaded == project and set(empty.list_ids()) == set(ids)
    assert not registry(empty).exists()
    expected = render_mix(project.arrangement, library, ExportSettings())
    np.testing.assert_array_equal(render_mix(loaded.arrangement, empty, ExportSettings()), expected)
    label = empty.directory / f"{ids[0]}.name"
    label.write_text("Personal label", encoding="utf-8")
    read_pack(destination, empty)
    assert label.read_text("utf-8") == "Personal label"


def test_invalid_pack_cannot_install_partial_media(desk, tmp_path):
    library = desk.window.workstation.samples
    clips = [constant(tmp_path, desk, level, seconds=1) for level in (0.25, 0.5)]
    project = desk.window.project().model_copy(deep=True)
    project.arrangement.tracks = [AudioTrack(name="Voices", clips=clips)]
    good, corrupt = tmp_path / "ok.afpack", tmp_path / "broken.afpack"
    write_pack(good, project, library)
    with ZipFile(good) as original, ZipFile(corrupt, "w") as archive:
        for name in original.namelist():
            archive.writestr(name, original.read(name) if name != original.namelist()[-1] else b"wrong")
    empty = SampleLibrary(tmp_path / "other")
    with pytest.raises(ValueError, match="checksum"):
        read_pack(corrupt, empty)
    assert not empty.list_ids()
    with ZipFile(corrupt, "a") as archive:
        archive.writestr("../escape", "wrong")
    with pytest.raises(ValueError, match="unexpected"):
        read_pack(corrupt, empty)
    assert not (tmp_path / "escape").exists()
    before = good.read_bytes()
    with pytest.raises(ValueError, match="missing"):
        write_pack(good, project, empty)
    assert good.read_bytes() == before


def test_file_menu_pack_opens_copy_and_relinks(desk, tmp_path, monkeypatch):
    window = desk.window
    spec = ExternalPlugin(name="Warm", plugin_id="1" * 32, parameters={"tone": 0.76})
    desk.view.set_model(Arrangement(tracks=[AudioTrack(name="Piano", effects=[Effect(kind="external", plugin=spec)],
                                                       clips=[constant(tmp_path, desk)])]))
    pack = tmp_path / "Piano.afpack"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(pack), ""))
    window.export_pack()
    desk.wait()
    desk.view.set_model(Arrangement())
    window.open_path(pack)
    desk.wait()
    assert window.path is None and not window.dirty and desk.view.track().name == "Piano"
    local = tmp_path / "Warm.vst3"
    local.touch()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(local), ""))
    monkeypatch.setattr("gui.plugin_hosting.register", lambda *a: (ExternalPlugin(name="Warm", plugin_id="2" * 32), False))
    view = desk.view
    monkeypatch.setattr(view, "open_hosted", lambda spec: None)
    assert view.plugin_missing(view.track().effects[0].plugin)
    view.choose_hosted_file(False, lambda spec: view.insert_hosted(("track", 0), 0, spec))
    restored = view.track().effects[0].plugin
    assert restored.plugin_id != spec.plugin_id and restored.parameters == spec.parameters
    assert window.dirty and str(local) not in window.project().model_dump_json()


class Loopback:
    """Speakers and microphone in one room. The sound arrives `delay` seconds later than the driver reports."""

    def __init__(self, delay, gain=0.3):
        self.delay, self.gain, self.frame = round(delay * RATE), gain, 0
        self.air = np.zeros(RATE * 100, dtype=np.float32)
        self.noise = np.random.default_rng(4)

    def wait(self, seconds):
        for _ in range(max(1, round(seconds * RATE / 256))):
            heard = self.air[self.frame:self.frame + 256] + self.noise.normal(0, 5e-4, 256)
            played = shared().advance(256, heard[:, None])
            place = self.frame + self.delay
            self.air[place:place + 256] += self.gain * played[:, 0]
            self.frame += 256


@pytest.mark.parametrize("delay", [0.061, 0.006, 0.24])
def test_measured_recording_correction(delay):
    room = Loopback(delay)
    correction, spread = measure(AudioSettings(), "Test input · Manual", (0,), wait=room.wait)
    assert correction / RATE == pytest.approx(delay, abs=0.001) and spread < 0.001


def test_measuring_needs_an_audible_signal():
    with pytest.raises(ValueError, match="not heard clearly"):
        measure(AudioSettings(), "Test input · Manual", (0,), wait=Loopback(0.05, gain=0).wait)


def test_measure_button(desk, microphone, monkeypatch):
    calls, results = [], [(2930, 0.007), ValueError("The clicks were not heard clearly.")]

    def fake(*args, **options):
        calls.append((args, options))
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("gui.audio_settings.measure", fake)
    answers = [QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Ok, QMessageBox.StandardButton.Ok]
    monkeypatch.setattr(QMessageBox, "question", lambda *args: answers.pop(0))
    dialog = AudioDialog(desk.window)
    dialog.measure_button.click()
    assert not calls and dialog.measure_button.isEnabled()
    dialog.measure_button.click()
    assert not dialog.buttons.isEnabled()
    desk.wait(dialog.measure_button.isEnabled)
    assert dialog.settings().offset == 2930 and "7.0 ms" in dialog.result.text()
    assert calls[0][0][1:] == ("Test input · Manual", (0,))
    dialog.measure_button.click()
    while desk.window.worker is not None:
        desk.app.processEvents()
    assert desk.errors.pop().startswith("The clicks") and dialog.settings().offset == 2930
    assert dialog.buttons.isEnabled()


@pytest.mark.parametrize("seconds", [BUFFER_SECONDS - 1, BUFFER_SECONDS + 1])
def test_recording_survives_a_stalled_disk(seconds, tmp_path, monkeypatch):
    disk = Event()

    class SlowFile(sf.SoundFile):
        def write(self, data):
            disk.wait(30)
            super().write(data)

    monkeypatch.setattr("audio.recording.sf.SoundFile", SlowFile)
    take = DiskTake(tmp_path, RATE, [1])
    sound = np.linspace(-0.5, 0.5, seconds * RATE, dtype=np.float32)[:, None]
    for first in range(0, len(sound), 256):
        take.push(sound[first:first + 256])
    disk.set()
    take.finish()
    saved, _ = sf.read(take.paths[0], dtype="float32", always_2d=True)
    assert bool(take.problem) == (seconds > BUFFER_SECONDS)
    assert len(saved) == take.frames >= min(len(sound), BUFFER_SECONDS * RATE - 256)
    assert np.allclose(saved, sound[:len(saved)], atol=1e-6)


def test_engine_reports_a_device_that_stops_calling():
    process = EngineProcess()
    try:
        process.open_device("Silent", rate=RATE, buffer=256)
        sleep(0.5)
        assert process.loss is None
        process.open_device("Silent", rate=RATE, buffer=RATE * 60)  # calls once, then not for a minute
        process.opened = "settings"
        deadline = monotonic() + 15
        while process.loss is None and monotonic() < deadline:
            sleep(0.05)
        assert "stopped responding" in process.loss and process.opened is None
    finally:
        process.process.kill()


def test_a_lost_device_ends_the_take_and_keeps_it(desk, microphone):
    view = desk.view
    view.set_model(Arrangement(bpm=120, count_in=0, tracks=[AudioTrack(name="Voice")]))
    desk.window.checkpoint()
    view.recording_panel.refresh_devices()
    view.record()
    desk.wait(lambda: view.recording_panel.recording)
    desk.pull(1, np.full((RATE, 4), 0.25, np.float32))
    shared().opened, shared().loss = None, "The audio device stopped responding."
    desk.window.preview.open(RATE)  # another part of the program may open it again first
    deadline = monotonic() + 20
    while not view.model.tracks[0].clips and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.005)
    assert len(desk.errors) == 1 and "stopped responding" in desk.errors[0] and "is kept" in desk.errors[0]
    desk.errors.clear()
    desk.wait()
    clip, = view.model.tracks[0].clips
    assert clip.duration == pytest.approx(1, abs=0.1) and view.playback is None and not view.recording


@pytest.mark.parametrize("answer", ["Add", "Delete", "Later"])
def test_interrupted_recordings_are_offered(desk, answer):
    folder = desk.window.workstation.root / "recordings"
    folder.mkdir()
    for number in range(2):
        path = folder / f"take-{number}.wav"
        sf.write(path, np.full(RATE, 0.25), RATE, subtype="PCM_24")
        data = bytearray(path.read_bytes())
        data[4:8], data[40:44] = b"\x08\0\0\0", b"\0\0\0\0"  # a crash leaves the lengths unwritten
        path.write_bytes(data)
        os.utime(path, (1_000_000 + number,) * 2)
    asked = []

    def click():
        box = QApplication.activeModalWidget()
        asked.append(box.text())
        next(button for button in box.buttons() if button.text() == answer).click()

    QTimer.singleShot(50, click)
    desk.window.recover_recordings()
    desk.wait()
    assert "2 interrupted recordings" in asked[0] and "2 s" in asked[0]
    clips = [track.clips[0] for track in desk.view.model.tracks]
    assert [round(clip.duration, 2) for clip in clips] == ([1, 1] if answer == "Add" else [])
    assert len(list(folder.iterdir())) == (2 if answer == "Later" else 0)


def test_kits_download_in_the_background(desk, monkeypatch, tmp_path):
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    monkeypatch.setattr("gui.library_panel.QMessageBox.question", lambda *args: (
        QMessageBox.StandardButton.Yes if args[2].startswith("Stop") else QMessageBox.StandardButton.Ok))
    halfway, go = Event(), Event()

    def install(self, pack, progress, cancelled):
        progress(1, 2)
        halfway.set()
        while not go.is_set() and not cancelled():
            sleep(0.005)
        if cancelled():
            raise ValueError("Download cancelled.")

    monkeypatch.setattr("services.sound_library.SoundLibrary.install", install)
    panel, threads = desk.view.library, []
    finished = panel.downloaded
    monkeypatch.setattr(panel, "downloaded", lambda *args: (threads.append(current_thread()), finished(*args)))
    desk.view.add_instrument_track()
    panel.instrument = None
    panel.show_track(0, desk.view.track())
    panel.categories.setCurrentRow(next(i for i in range(panel.categories.count())
                                        if panel.categories.item(i).text() == "Drum Kit"))

    def entry(name):
        return next(panel.entries.item(i) for i in range(panel.entries.count()) if panel.entries.item(i).text().startswith(name))

    panel.choose(entry("Big Rusty"))
    panel.choose(entry("Virtuosity"))
    assert halfway.wait(5)
    desk.wait(lambda: "50%" in entry("Big Rusty").text())
    assert "waiting" in entry("Virtuosity").text() and desk.window.centralWidget().isEnabled()
    panel.choose(entry("Big Rusty"))
    desk.wait(lambda: list(panel.downloads) == ["Virtuosity Drums"])
    assert "418 MB" in entry("Big Rusty").text()  # can be started again
    go.set()
    desk.wait(lambda: not panel.downloads)
    assert threads == [main_thread()] * 2 and desk.window.statusBar().currentMessage() == "Installed Virtuosity Drums"


def test_helpers_do_not_change_the_sound(monkeypatch):
    """Tracks may run side by side, but side chains wait for their source and buses for their tracks."""
    notes = [note(40 + 5 * i % 24, i / 2) for i in range(8)]

    def track(number, **more):
        effects = [Effect(kind="compressor", sidechain=f"{number - 1:032x}" if number % 3 == 2 else ""), Effect(kind="reverb")]
        return instrument_track(uid=f"{number:032x}", effects=effects, sends={"A": 0.5, "B": 0.3},
                          group="C" if number % 2 else None, clips=[MidiClip(name="x", beats=4, notes=notes)], **more)

    model = Arrangement(tracks=[track(i + 1) for i in range(12)])
    results = []
    for helpers in (0, 1, 5):
        monkeypatch.setenv("AETHERFORGE_THREADS", str(helpers))
        process = EngineProcess(quiet=True)
        try:
            offline = np.array(render_mix(model, None, ExportSettings(), process=process))
            session = EngineSession(None, 48000, process)
            session.playing = True
            process.open_device("Manual", rate=48000)
            session.update(Compiler(None, 48000, None).compile(model, ExportSettings()))
            session.play()
            results.append((offline, process.advance(48000)))
        finally:
            process.close()
    assert np.abs(results[0][0]).max() > 0.01 and np.abs(results[0][1]).max() > 0.01
    for offline, live in results[1:]:
        np.testing.assert_array_equal(offline, results[0][0])
        np.testing.assert_array_equal(live, results[0][1])
