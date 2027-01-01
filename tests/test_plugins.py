"""Real VST3 plug-ins inside the engine. Build them with: python native/build.py --tests"""

from pathlib import Path
import shutil
import sys
from threading import current_thread, main_thread
from time import monotonic, sleep

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox

from audio.engine_plugins import Loaded, PluginRack, register
from audio.engine_process import PLUGIN_LOAD, PLUGIN_PARAMETERS, EngineError, EngineProcess, Message
from audio.engine_session import render_mix
from audio.plugin_catalog import PluginCatalog
from audio.preview_manager import PreviewManager
from audio.samples.sample_loader import SampleLibrary
from gui.automation_writing import INSTRUMENT
from gui.plugin_manager import PluginManager, PluginPicker
from models.arrangement import Arrangement, AudioTrack, GroupBus, MidiClip
from models.musical_time import TempoChange
from models.processing import Effect, PluginControl
from models.preset import ExportSettings
from test_tracks_workspace import RATE, constant, desk, instrument_track, note

BUILT = {name: next(Path(__file__).parents[1].glob(f"build/engine/test-{name}_artefacts/**/*.vst3"), None)
         for name in ("gain", "tone")}
pytestmark = pytest.mark.skipif(None in BUILT.values(), reason="python native/build.py --tests")


def insert(spec, **values):
    return Effect(kind="external", mix=1, plugin=spec, **values)


def turn(loaded, name, value):
    loaded.process.ask(PLUGIN_PARAMETERS, Message().key(loaded.key).whole(1, loaded.names.index(name)).real(value))


def test_effect_is_aligned_and_keeps_its_state(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, instrument = register(samples, BUILT["gain"])
    assert not instrument and spec.name == "Test Gain"
    clip = constant(tmp_path, desk, seconds=2)
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", effects=[insert(spec)], clips=[clip]),
                                       AudioTrack(name="B", clips=[clip.model_copy()])]))
    dry = render_mix(view.model, samples, ExportSettings(), 1)
    both = render_mix(view.model, samples, ExportSettings())
    np.testing.assert_allclose(both[:RATE], 1.5 * dry[:RATE], atol=1e-5)  # the delay of the plug-in is made up for
    old = spec.model_copy(update={"parameters": {"level": 0.2}})  # from a project before states were kept
    view.model.tracks[0].effects = [insert(old)]
    np.testing.assert_allclose(render_mix(view.model, samples, ExportSettings(), 0)[RATE], 0.05, atol=1e-5)

    view.select(0, 0)
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.25 * 1.2, atol=1e-4)
    view.collect_plugins()
    assert old.state
    saved = Arrangement.model_validate_json(view.model.model_dump_json())
    saved.tracks[0].effects[0].plugin.parameters = {}
    np.testing.assert_allclose(render_mix(saved, samples, ExportSettings(), 0)[RATE], 0.05, atol=1e-5)
    view.bypass_effect(("track", 0), 0)
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.5, atol=1e-4)


def test_instrument_plays_regions_and_keys(desk):
    view, samples = desk.view, desk.window.workstation.samples
    spec, instrument = register(samples, BUILT["tone"])
    assert instrument
    view.set_model(Arrangement(bpm=120, tracks=[instrument_track(
        plugin_instrument=spec, clips=[MidiClip(name="A", beats=4, notes=[note(60, 1, 1)])])]))
    sound = render_mix(view.model, samples, ExportSettings())[:, 0]
    heard = np.flatnonzero(sound > 0.4)
    assert (heard[0], heard[-1]) == (pytest.approx(RATE / 2, abs=2), pytest.approx(RATE, abs=2))
    view.select(0, -1)
    view.play_note("a", 64, 100)
    assert desk.pull(0.1)[-1, 0] > 0.4
    view.play_note("a", 64, 0)
    assert not desk.pull(0.1)[-1].any()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """The only place where plug-ins are looked for."""
    root = tmp_path / "VST3"
    for path in BUILT.values():
        bundle = next(parent for parent in (path, *path.parents) if parent.parent.name == "VST3")
        shutil.copytree(bundle, root / "Maker" / bundle.name)
    monkeypatch.setattr("audio.plugin_catalog.standard_folders", lambda: [root])
    return root


def test_manager_scans_and_blocks(desk, folder, monkeypatch):
    (folder / "Broken.vst3").write_bytes(b"no plug-in")
    (folder / "Crash.vst3").write_bytes(b"x")
    ask = EngineProcess.ask

    def fragile(self, request, message=None, *args):
        if message is not None and b"Crash.vst3" in message.join():
            self.process.kill()
        return ask(self, request, message, *args)

    monkeypatch.setattr(EngineProcess, "ask", fragile)
    catalog = PluginCatalog.of(desk.window.workstation.samples)
    manager = PluginManager(desk.view)
    manager.scan()
    desk.wait(lambda: manager.worker is None)
    rows = {manager.grid.item(i, 0).text(): [manager.grid.item(i, c).text() for c in (1, 2, 3)] for i in range(manager.grid.rowCount())}
    assert rows == {"Test Gain": ["Tapemouth", "Effect", "Ready"], "Test Tone": ["Tapemouth", "Instrument", "Ready"],
                    "Broken": ["", "", "Not for this system"], "Crash": ["", "", "Crashed during the scan"]}
    assert catalog.scan() == 0  # nothing changed, and what crashed is left alone
    assert [plugin["name"] for _, plugin in catalog.usable(True)] == ["Test Tone"]

    index = next(i for i in range(manager.grid.rowCount()) if manager.grid.item(i, 0).text() == "Test Gain")
    from PySide6.QtCore import Qt
    manager.grid.item(index, 0).setCheckState(Qt.CheckState.Unchecked)
    assert not PluginCatalog(catalog.file.parent).usable(False)  # it is stored
    manager.reject()


@pytest.mark.parametrize("way", ("insert", "keys"))
def test_the_window_stays_alive_while_driver_and_plugin_take_their_time(desk, tmp_path, monkeypatch, way):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    ask, open_device, shown = EngineProcess.ask, PreviewManager.open, []

    def slow_ask(self, request, *args):
        sleep(0.8 if request == PLUGIN_LOAD else 0)
        return ask(self, request, *args)

    def slow_open(self, rate=48000):
        sleep(0 if view.project_sound.ready else 0.8)
        return open_device(self, rate)

    monkeypatch.setattr(EngineProcess, "ask", slow_ask)
    monkeypatch.setattr(PreviewManager, "open", slow_open)
    monkeypatch.setattr(Loaded, "show_editor", lambda self: shown.append(self.key))
    effects = [] if way == "insert" else [insert(spec)]
    view.set_model(Arrangement(tracks=[instrument_track(effects=effects)]))
    view.select(0, -1)
    longest, last, begin = 0, monotonic(), monotonic()
    if way == "insert":
        view.insert_hosted(("track", 0), 0, spec)
    else:
        view.toggle_typing()
    turned = False
    while monotonic() < begin + 20 and (view.preparing_sound is not None or (way == "insert" and not shown)):
        desk.app.processEvents()
        if not turned and monotonic() > begin + 0.3:
            turned = True
            view.set_track_value(0, "gain_db", -6)
            view.play_note("early", 60, 100)
            view.play_note("early", 60, 0)
        now = monotonic()
        longest, last = max(longest, now - last), now
        sleep(0.002)
    assert turned and monotonic() - begin > 1.4 and longest < 0.5
    desk.wait(lambda: view.live_render.worker is None and view.live_render.pending is None)
    assert view.running_plugin(view.model.tracks[0].effects[0].plugin) is not None
    assert view.project_sound.session.mix.tracks[0].left < 0.6  # the fader that moved in the meantime
    view.play_note("a", 40, 100)
    assert np.abs(desk.pull(0.3)).max() > 0.01


def test_play_is_accepted_while_the_device_opens(desk, tmp_path, monkeypatch):
    view, open_device = desk.view, PreviewManager.open

    def slow_open(self, rate=48000):
        with self.lock:
            sleep(0 if view.project_sound.ready else 0.8)
            return open_device(self, rate)

    monkeypatch.setattr(PreviewManager, "open", slow_open)
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", clips=[constant(tmp_path, desk, seconds=2)]), instrument_track()]))
    view.select(1, -1)
    view.toggle_typing()
    sleep(0.2)
    begin = monotonic()
    view.play()
    assert monotonic() - begin < 0.4
    desk.wait(lambda: view.playback is not None and view.preparing_sound is None)
    assert np.abs(desk.pull(0.2)).max() > 0.2


def test_scanned_plugin_is_added_and_a_crash_blocks_it(desk, folder, tmp_path, monkeypatch):
    view, samples = desk.view, desk.window.workstation.samples
    PluginCatalog.of(samples).scan()
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", clips=[constant(tmp_path, desk, seconds=2)])]))
    view.select(0, 0)
    menu = QMenu()
    view.fill_hosted_menu(menu, False, lambda spec: view.insert_hosted(("track", 0), 0, spec))
    assert [action.text() for action in menu.actions() if action.text()] == [
        "Test Gain", "Choose File…", "Plug-in Manager…"]  # an audio track takes no instruments
    opened = []
    monkeypatch.setattr(Loaded, "show_editor", lambda self: opened.append(self.key))
    menu.actions()[0].trigger()
    desk.wait(lambda: len(opened) == 1)  # its window opens by itself
    spec = view.model.tracks[0].effects[0].plugin
    picker = PluginPicker(view, view, False)
    picker.search.setText("gain")
    picker.choose()
    assert picker.chosen[1]["name"] == "Test Gain"
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.125, atol=1e-4)

    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: (asked.append(args[2]), QMessageBox.StandardButton.Yes)[1])
    loaded = view.running_plugin(spec)
    loaded.process.ask(PLUGIN_PARAMETERS, Message().key(loaded.key).whole(1, loaded.names.index("Crash")).real(1.0))
    with pytest.raises(EngineError):
        desk.pull(0.1)
    deadline = monotonic() + 10
    while not asked and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.01)
    assert "Test Gain has crashed" in asked[0] and not view.model.tracks[0].effects[0].enabled and view.playback is None
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.25, atol=1e-4)  # it goes on without the plug-in
    desk.window.stop()
    view.bypass_effect(("track", 0), 0)
    view.play()
    desk.app.processEvents()
    deadline = monotonic() + 10
    while not desk.errors and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.01)
    assert "is blocked" in desk.errors.pop()


def test_plugins_stand_between_other_inserts_on_every_channel(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    half, double = lambda: insert(spec.model_copy()), Effect(kind="gain", mix=1, makeup_db=20 * np.log10(2))
    limited = Effect(kind="limiter", mix=1, threshold=-6.0206, makeup_db=0)
    clip = constant(tmp_path, desk, 0.5, seconds=2)
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", effects=[double, limited, half()], clips=[clip], group="A")],
                               groups={"A": GroupBus(effects=[half(), double])}, master_effects=[half()]))
    model = Arrangement.model_validate_json(view.model.model_dump_json())
    # 0.5 doubled, held at 0.5 by the limiter, then halved, halved and doubled on the bus, and halved at the end
    np.testing.assert_allclose(render_mix(model, samples, ExportSettings())[RATE], 0.125, atol=2e-3)
    assert len(list(view.hosted())) == 3 and view.model.tracks[0].uid

    view.attach_sound()
    kept = {view.running_plugin(plugin).key for _, _, plugin, _ in view.hosted()}
    view.move_effect(("track", 0), 2, ("track", 0), 0, False)
    desk.wait(lambda: view.live_render.worker is None and view.live_render.pending is None)
    assert [effect.kind for effect in view.model.tracks[0].effects] == ["external", "gain", "limiter"]
    assert {view.running_plugin(plugin).key for _, _, plugin, _ in view.hosted()} == kept  # none was loaded again


def test_old_projects_find_their_plugins_in_the_slots():
    old = {"name": "A", "effects": [{"kind": "gain"}],
           "plugins": [{"plugin_id": "a" * 32, "name": "One", "enabled": False}, {"plugin_id": "b" * 32, "name": "Two"}]}
    track = AudioTrack.model_validate(old)
    assert [(e.kind, e.enabled) for e in track.effects] == [("gain", True), ("external", False), ("external", True)]
    assert track.effects[1].plugin.name == "One" and AudioTrack.model_validate(track.model_dump()) == track


def test_effects_hear_tempo_and_side_chain(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    tempo = insert(spec.model_copy(update={"parameters": {"clock": 1.0}}))
    clip = constant(tmp_path, desk, 0.25, seconds=3)
    model = Arrangement(bpm=120, tempos=[TempoChange(beat=2, bpm=90)],
                        tracks=[AudioTrack(name="A", effects=[tempo], clips=[clip])])
    sound = render_mix(model, samples, ExportSettings())[:, 0]
    np.testing.assert_allclose(sound[[RATE // 2, 2 * RATE]], [0.12, 0.09], atol=1e-6)

    key, keyed = constant(tmp_path, desk, 0.1, seconds=3), spec.model_copy(update={"parameters": {"keyed": 1.0}})
    model = Arrangement(tracks=[AudioTrack(name="A", effects=[insert(keyed, sidechain="c" * 32)], clips=[clip]),
                                AudioTrack(name="Key", uid="c" * 32, clips=[key], mute=True)])
    np.testing.assert_allclose(render_mix(model, samples, ExportSettings())[RATE], 0.125 + 0.1, atol=1e-5)
    model.tracks[0].effects[0].sidechain = ""  # then it hears itself
    np.testing.assert_allclose(render_mix(model, samples, ExportSettings())[RATE], 0.125 + 0.25, atol=1e-5)


def test_all_outputs_of_an_instrument_are_heard(desk):
    samples = desk.window.workstation.samples
    spec, _ = register(samples, BUILT["tone"])
    notes = [note(60, 0, 1), note(72, 1, 1)]
    sound = render_mix(Arrangement(bpm=120, tracks=[instrument_track(
        plugin_instrument=spec, clips=[MidiClip(name="A", beats=4, notes=notes)])]), samples, ExportSettings())[:, 0]
    np.testing.assert_allclose(sound[[RATE // 4, 3 * RATE // 4]], [0.5, 0.25], atol=1e-6)


def test_a_new_latency_is_made_up_for_while_playing(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", effects=[insert(spec)], clips=[constant(tmp_path, desk, seconds=2)])]))
    view.play()
    desk.wait()
    loaded = view.running_plugin(spec)
    before = view.playback.prepared.latency
    turn(loaded, "Late", 1.0)
    desk.wait(lambda: view.playback.prepared.latency == before + 64)
    assert loaded.latency == 128


def test_controls_are_automated_and_written(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    tone, _ = register(samples, BUILT["tone"])
    view.set_model(Arrangement(bpm=120, tracks=[
        AudioTrack(name="A", effects=[insert(spec)], clips=[constant(tmp_path, desk, 0.5, seconds=4)]),
        instrument_track(name="B", plugin_instrument=tone, clips=[MidiClip(name="B", beats=8, notes=[note(60, 0, 8)])])]))
    view.attach_sound()
    level, _ = next(item for item in view.hosted_controls(view.model.tracks[0], 0) if item[1] == "Level")
    view.select(0, -1)
    view.show_hosted_control(view.model.tracks[0], 0, level)
    assert view.timeline.parameter(0) == (0, level) and view.timeline.parameter_label(0) == "Level"
    assert view.model.tracks[0].effects[0].plugin.controls[level] == PluginControl(name="Level", value=0.5)
    view.set_curve(view.model.tracks[0], (0, level), [(0, 0.0), (4, 1.0)])
    view.select(1, -1)
    view.show_hosted_control(view.model.tracks[1], INSTRUMENT, level)
    view.set_curve(view.model.tracks[1], (INSTRUMENT, level), [(0, 1.0), (4, 0.0)])
    saved = Arrangement.model_validate_json(view.model.model_dump_json())
    alone = render_mix(saved, samples, ExportSettings(), 0)[:, 0], render_mix(saved, samples, ExportSettings(), 1)[:, 0]
    np.testing.assert_allclose([part[RATE] for part in alone], [0.25, 0.5], atol=2e-3)
    saved.tracks[0].automation = False
    np.testing.assert_allclose(render_mix(saved, samples, ExportSettings(), 0)[RATE], 0.25, atol=1e-5)

    # A hand on the control writes in Touch, and is one undo step of the setting otherwise.
    view.set_automation_mode(0, "latch")
    view.set_curve(view.model.tracks[0], (0, level), [])
    view.play()
    desk.wait()
    plugin = view.model.tracks[0].effects[0].plugin
    desk.pull(0.3)
    turn(view.running_plugin(plugin), "Hand", 0.8)
    desk.pull(0.1)
    desk.wait(lambda: view.writing)
    desk.pull(0.3)
    view.tick()
    desk.window.stop()
    curve = view.model.tracks[0].effects[0].parameter_automation[level]
    assert any(point.value == pytest.approx(0.8, abs=1e-3) for point in curve)
    desk.window.undo()
    assert not view.model.tracks[0].effects[0].parameter_automation.get(level)
    assert view.last_touched[1] == (0, level)


def test_settings_of_a_plugin_are_saved_and_recalled(desk, tmp_path, monkeypatch):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", effects=[insert(spec)], clips=[constant(tmp_path, desk, seconds=2)])]))
    view.attach_sound()
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("Loud", True))

    def menu():
        found = QMenu()
        view.fill_hosted_settings(found, spec)
        return {action.text(): action for action in found.actions()}, found

    turn(view.running_plugin(spec), "Level", 0.9)
    actions, keep = menu()
    actions["Save Setting As…"].trigger()
    turn(view.running_plugin(spec), "Level", 0.1)
    actions, keep = menu()
    actions["Loud"].trigger()
    np.testing.assert_allclose(render_mix(view.model, samples, ExportSettings())[RATE], 0.225, atol=1e-5)
    desk.window.undo()
    np.testing.assert_allclose(render_mix(view.model, samples, ExportSettings())[RATE], 0.025, atol=1e-5)


def test_a_slow_plugin_does_not_stop_the_window(desk, tmp_path, monkeypatch):
    view, samples = desk.view, desk.window.workstation.samples
    tone, _ = register(samples, BUILT["tone"])
    view.set_model(Arrangement(tracks=[instrument_track(clips=[MidiClip(name="A", beats=4, notes=[note(60, 0, 4)])])]))
    monkeypatch.setattr(Loaded, "show_editor", lambda self: None)
    view.attach_sound()
    real, threads = PluginRack.start, []

    def slow(self, *args):
        threads.append(current_thread())
        sleep(0.5)
        return real(self, *args)

    monkeypatch.setattr(PluginRack, "start", slow)
    before = monotonic()
    view.insert_instrument(0, tone)
    assert monotonic() - before < 0.4
    desk.wait(lambda: view.running_plugin(view.model.tracks[0].plugin_instrument) is not None)
    assert main_thread() not in threads


def test_a_removed_plugin_comes_back_as_it_was(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", effects=[insert(spec)], clips=[constant(tmp_path, desk, seconds=2)])]))
    view.attach_sound()
    loaded = view.running_plugin(spec)
    turn(loaded, "Level", 1.0)
    view.remove_effect(("track", 0), 0)
    desk.wait(lambda: loaded.dropped)
    assert loaded.read_state() == loaded.state  # nobody is there to answer any more
    desk.window.undo()
    np.testing.assert_allclose(render_mix(view.model, samples, ExportSettings())[RATE], 0.25, atol=1e-5)


def test_every_output_of_an_instrument_has_its_own_strip(desk):
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["tone"])
    view.set_model(Arrangement(bpm=120, tracks=[instrument_track(
        plugin_instrument=spec, clips=[MidiClip(name="A", beats=4, notes=[note(60, 0, 2), note(74, 1, 1)])])]))
    desk.window.checkpoint()
    settings = ExportSettings(tail_seconds=0)
    whole = render_mix(view.model, samples, settings)
    assert not view.model.tracks[0].mixer_groups and whole[3 * RATE // 4, 0] == pytest.approx(0.75, abs=0.01)
    view.select(0, -1)
    view.play()
    desk.wait()
    steps = len(desk.window.history)
    view.follow_plugins()
    desk.window.checkpoint()
    track = view.model.tracks[0]
    assert len(desk.window.history) == steps and track.plugin_instrument.outputs == ["Output", "High", "Copy"]
    view.show_panel("mixer")
    view.toggle_drum_strips(0)
    names = [strip.name.text() if hasattr(strip.name, "text") and callable(strip.name.text) else strip.name.text
             for strip in view.mixer.drums.values()]
    assert names == ["Output", "High", "Copy"] and track.drum_channels["Out 3"].mute and view.target_name(("drum", (0, "Out 2"))).endswith("· High")
    np.testing.assert_allclose(render_mix(view.model, samples, settings), whole, atol=1e-6)
    view.toggle_drum((0, "Out 1"), "mute")
    second = render_mix(Arrangement.model_validate_json(view.model.model_dump_json()), samples, settings)
    assert not second[:RATE // 2 - 2].any() and second[3 * RATE // 4, 0] == pytest.approx(0.25, abs=0.01)
    view.toggle_drum((0, "Out 1"), "mute")
    view.toggle_drum((0, "Out 1"), "solo")
    first = render_mix(view.model, samples, settings)
    np.testing.assert_allclose(first + second, whole, atol=1e-6)
    view.toggle_drum((0, "Out 1"), "solo")
    view.toggle_drum((0, "Out 3"), "mute")  # somebody wants it
    np.testing.assert_allclose(render_mix(view.model, samples, settings), whole + first, atol=1e-6)
    track = view.model.tracks[0]
    track.plugin_instrument.outputs = ["Output"]  # an older version of the plug-in had only one
    assert not track.mixer_groups and not track.drum_channels
    np.testing.assert_allclose(render_mix(view.model, samples, settings), whole, atol=1e-6)


@pytest.mark.parametrize("binary, name", [("Tèst Gan".encode(), "Tèst Gan"), pytest.param(
    "Tèst Gain".encode("latin-1"), "Tèst Gain", marks=pytest.mark.skipif(sys.platform != "win32", reason="names of older Windows plug-ins"))])
def test_names_beyond_ascii(tmp_path, binary, name):
    """Some makers write the name in the binary in the encoding of their own system."""
    path = tmp_path / "Größe äöü" / BUILT["gain"].name
    shutil.copytree(BUILT["gain"], path)
    for file in path.glob("Contents/*/Test Gain.*"):
        file.write_bytes(file.read_bytes().replace(b"Test Gain\0", binary + b"\0"))
    for file in path.rglob("moduleinfo.json"):
        file.write_text(file.read_text("utf-8").replace("Test Gain", name), "utf-8")
    samples = SampleLibrary(tmp_path / "library")
    spec, instrument = register(samples, path)
    assert spec.name == name and not instrument
    clip = MidiClip(name="A", beats=1, notes=[note(60, 0, 1)])
    assert render_mix(Arrangement(tracks=[instrument_track(effects=[insert(spec)], clips=[clip])]), samples, ExportSettings()).any()
