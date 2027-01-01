from io import BytesIO
import os
from time import monotonic, sleep

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from api.main import create_app
from audio.generators.registry import GENERATORS
from models.preset import ExportSettings, GenerationRequest, SoundSpecification
from services.generation import Workstation


def test_vault_voices_and_source_bank(tmp_path):
    rate = 48000
    workstation = Workstation(tmp_path)
    vault = GENERATORS["vault-resonance"]
    sound = vault.create({"duration": 3, "activity": 0.9, "note": 72})
    assert sound.layers[-1].kind == "ambient_calls"
    sound.layers[-1].solo = True
    settings = ExportSettings()
    original = workstation.engine.render(sound, settings)
    assert original.shape == (3 * rate, 2)
    assert np.isfinite(original).all() and np.max(np.abs(original)) > 0.01
    np.testing.assert_array_equal(original, workstation.engine.render(sound, settings))
    sound.seed = 5
    assert not np.array_equal(original, workstation.engine.render(sound, settings))

    wav = BytesIO()
    sf.write(wav, np.sin(np.arange(rate // 6) * 0.03) * 0.3, rate, format="WAV")
    sample_id = workstation.samples.import_bytes(wav.getvalue())
    sound.layers[-1].sample_pool = [sample_id]
    raw = workstation.engine.render(sound, settings)
    sound.layers[-1].mode = "granular"
    grains = workstation.engine.render(sound, settings)
    assert np.max(np.abs(raw)) > 0.001 and np.max(np.abs(grains)) > 0.001
    assert not np.array_equal(raw, grains)
    assert workstation.presets.save(sound).sample_references == [sample_id]


def test_vault_api_recipe(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        schema = client.get("/api/v1/generators/vault-resonance/schema").json()
        assert "granular_calls" in schema["parameters"]["properties"]
        assert schema["parameters"]["properties"]["duration"]["maximum"] == 300
        response = client.post("/api/v1/generations", json={
            "generator": "vault-resonance",
            "parameters": {"duration": 2, "note": 40, "activity": 0.85, "granular_calls": 1, "grain_density": 60},
            "seed": 73,
        })
        assert response.status_code == 202, response.text
        job_id = response.json()["job_id"]
        deadline = monotonic() + 25
        while monotonic() < deadline:
            job = client.get(f"/api/v1/jobs/{job_id}").json()
            if job["status"] in {"completed", "failed", "cancelled"}:
                break
            sleep(0.02)
        assert job["status"] == "completed", job
        preset = client.get(f"/api/v1/presets/{job['preset_ids'][0]}").json()
        assert preset["layers"][-1]["mode"] == "granular"
        assert preset["layers"][-1]["grain_density"] == preset["vault_parameters"]["grain_density"] == 60
        assert preset["seed"] == 73


def test_vault_five_minute_render_can_be_stored_in_arrangement(tmp_path):
    workstation = Workstation(tmp_path)
    sound = workstation.resolve(GenerationRequest(generator="vault-resonance", parameters={
        "duration": 300, "space": 0, "texture": 0, "overtone": 0, "activity": 0,
    }))
    sample = workstation.render_sample(sound)
    path = workstation.samples.path_for(sample)
    assert path.stat().st_size > 64 * 1024 * 1024
    assert sf.info(path).frames == 300 * 48000
    duration, peaks = workstation.samples.arrangement_overview(sample)
    assert duration == 300 and np.max(peaks[-12:]) > 0.01
    assert sample in workstation.samples.list_ids(arrangement=True)
    assert sample not in workstation.samples.list_ids()
    with pytest.raises(ValueError):
        GENERATORS["vault-resonance"].create({"duration": 301})
    for key in ("euclidean-drone", "elevenlabs"):
        with pytest.raises(ValueError):
            SoundSpecification.model_validate(GENERATORS[key].create().model_dump() | {"duration": 31})


def test_desktop_module_and_call_bank(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QDialog, QFileDialog
    from gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path / "library"))
    errors = []
    window.fail = errors.append
    def accept_module(panel):
        panel.build_parameters(panel.parameters.model_copy(update={"duration": 300}))
        panel.apply()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr("gui.vault_panel.VaultPanel.exec", accept_module)
    try:
        menu_actions = window.menuBar().actions()
        module_menu = next(action.menu() for action in menu_actions if action.text() == "&Sound")
        sound_actions = module_menu.actions()
        offline = next(action.menu() for action in sound_actions if action.text() == "Offline Recipes")
        next(action for action in offline.actions() if action.text() == "Vault Resonance…").trigger()
        assert window.workspaces.currentIndex() == 1
        assert window.current()[0].generator_type == "vault-resonance"
        assert window.current()[0].duration == 300
        window.layers.setCurrentRow(3)
        files = [tmp_path / f"call-{n}.wav" for n in (1, 2)]
        for index, path in enumerate(files, 1):
            sf.write(path, 0.25 * np.sin(np.arange(8000) * index * 0.04), 8000)
        monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *args, **kwargs: (list(map(str, files)), ""))
        window.import_call_bank()
        deadline = monotonic() + 15
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None and not errors
        assert len(window.current()[0].layers[-1].sample_pool) == 2
    finally:
        window.close()


def test_vault_panel_comparison_and_reopen(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow
    from gui.vault_panel import VaultPanel

    app = QApplication.instance() or QApplication([])
    workstation = Workstation(tmp_path)
    window = MainWindow(workstation)
    generator = GENERATORS["vault-resonance"]
    settings = ExportSettings()
    original = generator.create({"duration": 2, "note": 44})
    original.layers[0].gain_db = -31
    panel = VaultPanel(window, generator, original, settings)
    played = []
    monkeypatch.setattr(window.preview, "arrangement_settings", lambda source: source)
    monkeypatch.setattr(window.preview, "start_output",
                        lambda rate, channels, callback, finished: played.append(callback.__self__.audio))

    def complete():
        deadline = monotonic() + 20
        while panel.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert panel.worker is None, panel.status.text()

    try:
        panel.seed.setValue(12)
        assert panel.make_sound().layers[0].gain_db == -31
        panel.capture_a()
        assert panel.comparison.seed == 12
        assert panel.comparison.vault_parameters.note == 44
        panel.seed.setValue(42)
        panel.play_a()
        complete()
        panel.preview_current()
        complete()
        assert len(played) == 2
        assert not np.array_equal(played[0], played[1])
        panel.select_profile(3)
        assert panel.make_sound().vault_parameters.grain_density == 42
        panel.apply()
        saved = workstation.presets.save(panel.result_sound).specification()
        restored = VaultPanel(window, generator, saved, settings)
        assert restored.make_sound() == saved
    finally:
        panel.stop()
        window.close()
