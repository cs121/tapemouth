from time import monotonic, sleep

from fastapi.testclient import TestClient
import numpy as np
import pytest

from api.main import create_app
from audio.analysis import playback_spectra
from audio.generators.registry import GENERATORS
from models.preset import ExportSettings
from models.processing import Effect
from models.render_job import RenderJob
from services.generation import Workstation
from services.job_history import JobHistory


def test_spectrum_follows_playback_position():
    rate = 48000
    t = np.arange(rate // 2) / rate
    audio = np.r_[np.sin(2 * np.pi * 750 * t), np.sin(2 * np.pi * 3000 * t)][:, None]
    hop, frequencies, levels = playback_spectra(audio, rate)
    for seconds, target in ((0.25, 750), (0.75, 3000)):
        frame = int(seconds * rate) // hop
        assert frequencies[np.argmax(levels[frame])] == pytest.approx(target, abs=rate / 2048)


@pytest.mark.parametrize("bus", ["layer", "master"])
def test_effect_tail_extends_audio_without_extending_the_source(tmp_path, bus):
    workstation = Workstation(tmp_path)
    sound = GENERATORS["fm"].create()
    sound.duration = 0.1
    delay = Effect(kind="delay", time=0.15, mix=1, amount=0)
    if bus == "layer":
        sound.layers[0].effects = [delay]
    else:
        sound.effects = [delay]

    short = workstation.engine.render(sound, ExportSettings())
    settings = ExportSettings(tail_seconds=0.2)
    extended = workstation.engine.render(sound, settings)
    assert len(short) == 4800
    assert len(extended) == 14400
    assert np.max(np.abs(short)) == 0
    assert np.max(np.abs(extended[:7200])) == 0
    assert np.max(np.abs(extended[7200:12000])) > 0.01
    assert np.max(np.abs(extended[12000:])) == 0
    _, asset = workstation.export(sound, settings)
    assert asset.duration == pytest.approx(0.3)


def test_api_job_history_survives_a_new_process_instance(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        job = client.post("/api/v1/generations", json={"generator": "fm"}).json()
        url = f"/api/v1/jobs/{job['job_id']}"
        deadline = monotonic() + 10
        while monotonic() < deadline:
            job = client.get(url).json()
            if job["status"] == "completed":
                break
            sleep(0.02)
        assert job["status"] == "completed", job

    with TestClient(create_app(tmp_path)) as client:
        assert client.get(url).json() == job
        assert client.get(f"/api/v1/assets/{job['asset_ids'][0]}").status_code == 200


def test_interrupted_job_is_recovered_without_touching_live_owner(tmp_path):
    history = JobHistory(tmp_path / "api")
    assert history.open() == []
    job = RenderJob(status="processing", progress=0.5)
    history.save(job)
    try:
        with pytest.raises(RuntimeError, match="Another process"):
            JobHistory(history.root).open()
        original = RenderJob.model_validate_json((history.root / f"{job.job_id}.json").read_bytes())
        assert original.status == "processing"
    finally:
        history.close()

    reopened = JobHistory(history.root)
    try:
        restored, = reopened.open()
        assert restored.job_id == job.job_id
        assert restored.status == "failed"
        assert restored.progress == 0.5
        assert "stopped" in restored.error
    finally:
        reopened.close()
