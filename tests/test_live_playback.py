import os
from time import monotonic, sleep

import numpy as np
import soundfile as sf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog

from audio.generators.registry import GENERATORS
from gui.list_editor import ListEditor
from gui.main_window import MainWindow
from gui.parameter_panel import ParameterPanel
from models.processing import Effect
from services.generation import Workstation
from sound import listen


def wait_until(app, condition):
    deadline = monotonic() + 10
    while not condition() and monotonic() < deadline:
        app.processEvents()
        sleep(0.005)
    assert condition()


def test_track_effect_draft_is_audible_and_cancel_restores_playback(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path / "library"))
    source = tmp_path / "input.wav"
    sf.write(source, np.full((48000, 2), 0.15), 48000, subtype="FLOAT")
    view = window.arrangement
    try:
        view.import_files([str(source)], -1, 0)
        wait_until(app, lambda: window.worker is None)
        view.play()
        wait_until(app, lambda: view.playback is not None)
        playback = view.playback
        np.testing.assert_allclose(listen(window, 0.05)[-1], 0.15, atol=1e-5)
        assert playback.transport_frame() == 2400

        def audition_and_cancel(dialog):
            editor = dialog.findChild(ListEditor)
            editor.items.append(Effect(kind="delay", time=0.1, mix=1))
            editor.publish()
            np.testing.assert_allclose(listen(window, 0.05)[-1], 0, atol=1e-5)
            assert playback.transport_frame() == 4800
            return QDialog.DialogCode.Rejected

        monkeypatch.setattr(QDialog, "exec", audition_and_cancel)
        view.edit_effects()
        np.testing.assert_allclose(listen(window, 0.05)[-1], 0.15, atol=1e-5)
        assert view.playback is playback and playback.transport_frame() == 7200
        assert not view.track().effects
    finally:
        window.stop()
        window.close()


def test_designer_regenerates_at_same_playhead(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    opened = []
    monkeypatch.setattr(window.preview, "arrangement_settings", lambda settings: settings)
    monkeypatch.setattr(window.preview, "start_output", lambda rate, channels, callback, finished:
                        opened.append(callback.__self__))

    def render(sound, settings, cancelled=None):
        gain = 0.1 if sound.layers[0].gain_db < 0 else 0.25
        return np.full((settings.sample_rate, settings.channels), gain, dtype=np.float32)

    monkeypatch.setattr(window.workstation.engine, "render", render)
    try:
        window.workspaces.setCurrentIndex(1)
        window.play()
        wait_until(app, lambda: window.designer_playback is not None)
        player = window.designer_playback
        block = np.empty((512, 2), dtype=np.float32)
        player.callback(block, len(block), None, None)
        np.testing.assert_allclose(block[-1], 0.1)
        gain = window.layer_panel.fields["gain_db"].__self__
        gain.setValue(2)
        wait_until(app, lambda: not player.updates.empty())
        player.callback(block, len(block), None, None)
        np.testing.assert_allclose(block[0], 0.1)
        np.testing.assert_allclose(block[-1], 0.25)
        assert player.position == 1024 and opened == [player]
    finally:
        window.stop()
        window.close()


def test_generator_clip_draft_plays_in_arrangement_without_switching_workspace(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    view = window.arrangement
    window.set_sound(GENERATORS["fireball"].create({"duration": 1}))

    def render(sound, settings, cancelled=None):
        level = 0.12 if sound.recipe_parameters["frequency"] < 120 else 0.3
        return np.full((settings.sample_rate, settings.channels), level, dtype=np.float32)

    monkeypatch.setattr(window.workstation.engine, "render", render)
    try:
        view.add_designer_sound()
        wait_until(app, lambda: window.worker is None)
        view.play()
        wait_until(app, lambda: view.playback is not None)
        playback = view.playback
        np.testing.assert_allclose(listen(window, 0.05)[-1], 0.12, atol=1e-4)

        def edit_frequency(dialog):
            field = dialog.findChild(ParameterPanel).fields["frequency"].__self__
            field.setValue(140)
            np.testing.assert_allclose(listen(window, 0.05)[-1], 0.3, atol=1e-4)
            assert playback.transport_frame() == 4800
            return QDialog.DialogCode.Rejected

        monkeypatch.setattr(QDialog, "exec", edit_frequency)
        view.open_generator_clip()
        np.testing.assert_allclose(listen(window, 0.05)[-1], 0.12, atol=1e-4)
        assert window.workspaces.currentIndex() == 0 and view.playback is playback
        assert view.clip().generator.recipe_parameters["frequency"] == 94
    finally:
        window.stop()
        window.close()
