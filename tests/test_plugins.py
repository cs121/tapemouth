"""Real VST3 plug-ins inside the engine. Build them with: python native/build.py --tests"""

from pathlib import Path
import shutil
from time import monotonic, sleep

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from audio.engine_plugins import register
from audio.engine_process import PLUGIN_PARAMETERS, EngineError, EngineProcess, Message
from audio.engine_session import render_mix
from audio.plugin_catalog import PluginCatalog
from gui.plugin_manager import PluginManager, PluginPicker
from gui.studio_dialogs import PluginsDialog
from models.arrangement import Arrangement, AudioTrack, MidiClip
from models.preset import ExportSettings
from test_tracks_workspace import RATE, constant, desk, instrument_track, note

BUILT = {name: next(Path(__file__).parents[1].glob(f"build/engine/test-{name}_artefacts/**/*.vst3"), None)
         for name in ("gain", "tone")}
pytestmark = pytest.mark.skipif(None in BUILT.values(), reason="python native/build.py --tests")


def test_effect_is_aligned_and_keeps_its_state(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, instrument = register(samples, BUILT["gain"])
    assert not instrument and spec.name == "Test Gain"
    clip = constant(tmp_path, desk, seconds=2)
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", plugins=[spec], clips=[clip]),
                                       AudioTrack(name="B", clips=[clip.model_copy()])]))
    dry = render_mix(view.model, samples, ExportSettings(), 1)
    both = render_mix(view.model, samples, ExportSettings())
    np.testing.assert_allclose(both[:RATE], 1.5 * dry[:RATE], atol=1e-5)  # the delay of the plug-in is made up for
    old = spec.model_copy(update={"parameters": {"level": 0.2}})  # from a project before states were kept
    view.model.tracks[0].plugins = [old]
    np.testing.assert_allclose(render_mix(view.model, samples, ExportSettings(), 0)[RATE], 0.05, atol=1e-5)

    view.select(0, 0)
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.25 * 1.2, atol=1e-4)
    view.collect_plugins()
    assert old.state
    saved = Arrangement.model_validate_json(view.model.model_dump_json())
    saved.tracks[0].plugins[0].parameters = {}
    np.testing.assert_allclose(render_mix(saved, samples, ExportSettings(), 0)[RATE], 0.05, atol=1e-5)
    view.change(lambda: setattr(old, "enabled", False))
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


def test_scanned_plugin_is_added_and_a_crash_blocks_it(desk, folder, tmp_path, monkeypatch):
    view, samples = desk.view, desk.window.workstation.samples
    PluginCatalog.of(samples).scan()
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", clips=[constant(tmp_path, desk, seconds=2)])]))
    view.select(0, 0)
    dialog = PluginsDialog(view)

    def choose(self):
        assert self.entries.count() == 1  # an audio track takes no instruments
        self.choose()

    monkeypatch.setattr(PluginPicker, "exec", choose)
    dialog.add()
    spec, = view.model.tracks[0].plugins
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.125, atol=1e-4)

    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: (asked.append(args[2]), QMessageBox.StandardButton.Yes)[1])
    loaded = view.running_plugin(view.model.tracks[0], spec)
    loaded.process.ask(PLUGIN_PARAMETERS, Message().key(loaded.key).whole(1, loaded.names.index("Crash")).real(1.0))
    with pytest.raises(EngineError):
        desk.pull(0.1)
    deadline = monotonic() + 10
    while not asked and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.01)
    assert "Test Gain has crashed" in asked[0] and not spec.enabled and view.playback is None
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.25, atol=1e-4)  # it goes on without the plug-in
    desk.window.stop()
    view.change(lambda: setattr(spec, "enabled", True))
    view.play()
    desk.app.processEvents()
    deadline = monotonic() + 10
    while not desk.errors and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.01)
    assert "is blocked" in desk.errors.pop()
