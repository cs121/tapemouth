from io import BytesIO
import json
from time import monotonic, sleep
from urllib.error import URLError

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from api.main import create_app
from audio.generators.registry import GENERATORS
from models.preset import ExportSettings, SoundSpecification
from services.generation import Workstation
import services.elevenlabs as provider


def fake_response(monkeypatch):
    output = BytesIO()
    sf.write(output, np.sin(np.arange(44100) * .05) * .2, 44100, format="MP3")
    calls = []

    class Response(BytesIO):
        headers = {"request-id": "fake-request", "character-cost": "40"}

    def send(request, timeout):
        calls.append(json.loads(request.data))
        assert request.get_header("Xi-api-key") == "test-secret"
        assert "seed" not in calls[-1]
        return Response(output.getvalue())

    monkeypatch.setattr(provider, "api_key", lambda: "test-secret")
    monkeypatch.setattr(provider, "urlopen", send)
    return calls


def test_source_reused_for_preview_export_and_new_take(tmp_path, monkeypatch):
    calls = fake_response(monkeypatch)
    station = Workstation(tmp_path)
    sound = GENERATORS["elevenlabs"].create()
    sound.duration = 1
    settings = ExportSettings(channels=1, bit_depth=16, metadata=True)
    preview = station.engine.render(sound, settings)
    preset, asset = station.export(sound, settings)
    assert preview.shape == (48000, 1)
    assert np.max(np.abs(preview)) > .01
    assert len(calls) == 1
    assert preset.elevenlabs.prompt == sound.elevenlabs.prompt
    data, rate = sf.read(asset.file_path)
    assert rate == 48000 and len(data) == 48000
    assert np.max(np.abs(data - preview[:, 0])) < .00004
    record = json.loads(next((tmp_path / "providers/elevenlabs").glob("*.json")).read_bytes())
    assert record["request_id"] == "fake-request"
    assert "test-secret" not in json.dumps(record)
    sound.seed += 1
    station.engine.render(sound, settings)
    assert len(calls) == 2


def test_uncertain_submission_is_never_automatically_retried(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(provider, "api_key", lambda: "secret")

    def fail(*args, **kwargs):
        calls.append(1)
        raise URLError("may contain sensitive detail")

    monkeypatch.setattr(provider, "urlopen", fail)
    station = Workstation(tmp_path)
    for message in ("connection failed", "outcome is uncertain"):
        with pytest.raises(RuntimeError, match=message):
            station.engine.render(GENERATORS["elevenlabs"].create(), ExportSettings())
    assert len(calls) == 1


def test_api_cloud_job_and_preset_revision(tmp_path, monkeypatch):
    calls = fake_response(monkeypatch)
    with TestClient(create_app(tmp_path)) as client:
        root = "/api/v1"
        schema = client.get(root + "/generators/elevenlabs/schema").json()
        sound = schema["defaults"]
        sound["elevenlabs"]["prompt"] = "A distant stone door closes"
        job = client.post(root + "/generations", json={"specification": sound}).json()
        deadline = monotonic() + 10
        while monotonic() < deadline:
            job = client.get(root + "/jobs/" + job["job_id"]).json()
            if job["status"] in ("completed", "failed"):
                break
            sleep(.01)
        assert job["status"] == "completed", job
        preset = job["preset_ids"][0]
        revised = client.patch(root + "/presets/" + preset,
                               json={"elevenlabs": {"prompt": "A bell rings"}})
        assert revised.status_code == 200, revised.text
        assert revised.json()["elevenlabs"]["prompt"] == "A bell rings"
        assert len(calls) == 1
        assert "test-secret" not in json.dumps(client.get(root + "/presets").json())


def test_validation_and_desktop_cloud_controls(tmp_path):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    errors = []
    window.fail = errors.append
    window.replace_sound(GENERATORS["elevenlabs"].create())
    sound, _ = window.current()
    assert not sound.layers and sound.generator_type == "elevenlabs"
    assert "elevenlabs" in window.sound_panel.fields
    window.save_preset()
    window.new_sound()
    window.open_preset(window.presets.item(0))
    assert window.current()[0].elevenlabs == sound.elevenlabs
    window.close()
    assert not errors
    invalid = sound.model_dump() | {"duration": .1}
    with pytest.raises(ValueError):
        SoundSpecification.model_validate(invalid)
    app.processEvents()
