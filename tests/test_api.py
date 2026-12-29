import hashlib
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from api.main import create_app
from audio.generators.registry import GENERATORS
from models.layer import SampleLayer
from models.preset import ExportSettings
from services.generation import Workstation


def test_api_round_trip_and_batch(tmp_path):
    sound = GENERATORS["hybrid"].create()
    settings = ExportSettings(fade_in=0.01, fade_out=0.05, dither=True)
    workstation = Workstation(tmp_path)

    with TestClient(create_app(tmp_path)) as client:
        root = "/api/v1"
        assert client.get(f"{root}/health").json()["status"] == "ok"
        assert len(client.get(f"{root}/generators").json()) == len(GENERATORS)
        schema = client.get(f"{root}/generators/hybrid/schema").json()
        assert len(schema["defaults"]["layers"]) == 4
        assert "FMLayer" in schema["specification"]["$defs"]
        assert client.post(f"{root}/generations", json={"count": 0}).status_code == 422
        assert client.post(f"{root}/samples", content=b"invalid",
                           headers={"Content-Type": "application/octet-stream"}).status_code == 422

        sample = BytesIO()
        sf.write(sample, np.sin(np.arange(4800) * 0.07), 48000, format="WAV")
        imported = client.post(f"{root}/samples", content=sample.getvalue(),
                               headers={"Content-Type": "application/octet-stream"})
        assert imported.status_code == 201
        sound.layers[0].feedback = 0.6
        sound.layers[0].pitch_decay = 0.13
        sound.layers[-1] = SampleLayer(**imported.json(), name="Imported transient")
        _, local = workstation.export(sound, settings)

        response = client.post(f"{root}/generations", json={
            "count": 3, "specification": sound.model_dump(), "export_settings": settings.model_dump(),
        })
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        deadline = monotonic() + 10
        while monotonic() < deadline:
            job = client.get(f"{root}/jobs/{job_id}").json()
            if job["status"] in {"completed", "failed", "cancelled"}:
                break
            sleep(0.02)
        assert job["status"] == "completed", job
        assert job["progress"] == 1
        assert len(set(job["asset_ids"])) == len(set(job["preset_ids"])) == 3
        assert len(client.get(f"{root}/assets").json()) == 4
        assert len(client.get(f"{root}/presets").json()) == 4
        for index, (asset_id, preset_id) in enumerate(zip(job["asset_ids"], job["preset_ids"])):
            asset = client.get(f"{root}/assets/{asset_id}").json()
            assert asset["preset_id"] == preset_id
            assert asset["checksum"] == hashlib.sha256(Path(asset["file_path"]).read_bytes()).hexdigest()
            assert client.get(f"{root}/presets/{preset_id}").json()["seed"] == index
            if index == 0:
                assert asset["checksum"] == local.checksum
        assert client.get(f"{root}/jobs").json()[0]["job_id"] == job_id



