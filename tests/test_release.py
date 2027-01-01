from io import BytesIO
import json
from pathlib import Path
from time import monotonic, sleep

from fastapi.testclient import TestClient
import numpy as np
import pytest
import soundfile as sf

from api.main import create_app
from audio.analysis import spectrum
from audio.effects import apply_effects
from audio.generators.registry import GENERATORS
from audio.samples.stretch import stretch
from models.layer import AdditiveLayer, GranularLayer, SampleLayer, SubtractiveLayer
from models.preset import ExportSettings, SoundSpecification
from models.processing import REAL_TIME_ONLY, Effect, EffectKind, EqBand, Filter
from services.generation import Workstation
from services.randomization import vary
from typing import get_args


@pytest.mark.parametrize("key", GENERATORS)
def test_catalog_defaults_render(tmp_path, key, monkeypatch):
    if key == "elevenlabs":
        from test_elevenlabs import fake_response
        fake_response(monkeypatch)
    generator = GENERATORS[key]
    sound = generator.create()
    assert sound.generator_type == key
    if hasattr(generator, "parameters"):
        properties = generator.schema()["parameters"]["properties"]
        with pytest.raises(ValueError):
            generator.create({"duration": properties["duration"]["maximum"] + 1})
    data = Workstation(tmp_path).engine.render(sound, ExportSettings(sample_rate=44100))
    assert data.shape == (round(sound.duration * 44100), 2)
    assert np.isfinite(data).all()
    assert 0.001 < np.abs(data).max() <= 0.708


@pytest.mark.parametrize("factory", [AdditiveLayer, SubtractiveLayer, GranularLayer])
def test_synthesis_and_modulated_filter(tmp_path, factory):
    layer = factory(filter=Filter(mode="bandpass", resonance=12, modulation_depth=3,
                                  modulation_rate=30))
    sound = SoundSpecification(layers=[layer], duration=0.4)
    engine = Workstation(tmp_path).engine
    settings = ExportSettings()
    data = engine.render(sound, settings)
    assert np.isfinite(data).all()
    assert 0 < np.abs(data).max() <= 0.708
    np.testing.assert_array_equal(data, engine.render(sound, settings))


@pytest.mark.parametrize("kind", [kind for kind in get_args(EffectKind) if kind not in ("convolution", *REAL_TIME_ONLY)])
def test_effects_change_audio_without_invalid_values(kind):
    rng = np.random.default_rng(1234)
    data = rng.uniform(-0.3, 0.3, size=(12000, 2))
    # These leave the signal alone until they are set up.
    settings = {"channel_eq": {"bands": [EqBand(frequency=1000, gain_db=9)]}, "noise_gate": {"threshold": 0},
                "gain": {"makeup_db": 6}, "pitch_shift": {"semitones": 5}, "transient": {"punch": 0.8}}.get(kind, {})
    effect = Effect(kind=kind, amount=0.8, time=0.023, mix=0.8, **settings)
    rendered = apply_effects(data, [effect], 48000, rng)
    assert rendered.shape == data.shape
    assert np.isfinite(rendered).all()
    assert not np.allclose(rendered, data)


def test_sample_start_granular_and_seed(tmp_path):
    workstation = Workstation(tmp_path)
    buf = BytesIO()
    original = np.random.default_rng(5).uniform(-0.5, 0.5, (24000, 2))
    sf.write(buf, original, 48000, format="FLAC")
    sample_id = workstation.samples.import_bytes(buf.getvalue())
    for layer in (SampleLayer(sample_id=sample_id, random_start=1, fade_in=0.01, fade_out=0.01),
                  GranularLayer(sample_id=sample_id)):
        sound = SoundSpecification(layers=[layer])
        data = workstation.engine.render(sound, ExportSettings())
        assert np.isfinite(data).all()
        assert np.abs(data).max() > 0
        assert not np.array_equal(data, workstation.engine.render(vary(sound, 4, 0), ExportSettings()))


@pytest.mark.parametrize("factor", [0.5, 0.8, 1.5, 2])
def test_time_stretch_preserves_pitch(factor):
    rate = 48000
    t = np.arange(24000) / rate
    tone = np.column_stack((np.sin(2 * np.pi * 440 * t), np.cos(2 * np.pi * 440 * t)))
    output = stretch(tone, factor, rate)
    assert output.shape == (round(len(tone) * factor), 2)
    assert np.isfinite(output).all()
    np.testing.assert_array_equal(stretch(tone, factor, rate, limit=5000), output[:5000])
    for channel in output.T:
        magnitude = np.abs(np.fft.rfft(channel * np.hanning(len(channel))))
        assert np.argmax(magnitude) * rate / len(channel) == pytest.approx(440, abs=4)


def test_randomization_rules_validate_and_lock():
    sound = GENERATORS["hybrid"].create()
    payload = sound.model_dump()
    payload["randomization"] = {
        "locks": ["layers.0"],
        "rules": [
            {"path": "layers.0.pitch", "minimum": -2, "maximum": 2},
            {"path": "duration", "minimum": 0.8, "maximum": 1.1, "weight": "high"},
        ],
    }
    sound = SoundSpecification.model_validate(payload)
    changed = vary(sound, 71, 1)
    assert changed.layers[0].pitch == sound.layers[0].pitch
    assert 0.8 <= changed.duration <= 1.1
    assert changed == vary(sound, 71, 1)
    payload["randomization"]["rules"][0]["minimum"] = -30
    with pytest.raises(ValueError):
        SoundSpecification.model_validate(payload)


def test_spectrum_finds_tone():
    t = np.arange(16384) / 48000
    tone = np.sin(2 * np.pi * 1500 * t)
    frequency, level = spectrum(tone[:, None], 48000)
    assert frequency[np.argmax(level)] == pytest.approx(1500, abs=3)
    assert np.max(level) == pytest.approx(0, abs=0.01)


def test_optional_lufs_normalization(tmp_path):
    pyln = pytest.importorskip("pyloudnorm")
    workstation = Workstation(tmp_path)
    sound = SoundSpecification(layers=[AdditiveLayer(envelope={"attack": 0, "decay": 0,
                               "sustain": 1, "release": 0})], duration=1)
    settings = ExportSettings(lufs=True, lufs_target=-24)
    data = workstation.engine.render(sound, settings)
    assert pyln.Meter(settings.sample_rate).integrated_loudness(data) == pytest.approx(-24, abs=0.1)


def wait_job(client, response):
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    deadline = monotonic() + 10
    while monotonic() < deadline:
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["status"] in {"completed", "failed", "cancelled"}:
            assert job["status"] == "completed", job
            return job
        sleep(0.02)
    pytest.fail("Job did not finish")


def test_recipe_revision_variations_and_godot_export(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        root = "/api/v1"
        schema = client.get(f"{root}/generators/sword-swing/schema").json()
        assert schema["parameters"]["properties"]["texture"]["maximum"] == 1
        assert client.post(f"{root}/generations", json={"generator": "unknown"}).status_code == 422
        assert client.post(f"{root}/generations", json={
            "generator": "sword-swing", "parameters": {"texture": 9},
        }).status_code == 422
        job = wait_job(client, client.post(f"{root}/generations", json={
            "generator": "sword-swing", "parameters": {"duration": 0.5}, "seed": 100, "style": "Dark",
        }))
        preset_id = job["preset_ids"][0]
        original = client.get(f"{root}/presets/{preset_id}").json()
        assert original["duration"] == 0.5
        assert original["parameters"] == {"duration": 0.5}
        assert original["metadata"]["style"] == "Dark"
        updated = client.patch(f"{root}/presets/{preset_id}", json={"name": "Sword / Dark"})
        assert updated.status_code == 200, updated.text
        revision = updated.json()
        assert revision["preset_version"] == 2
        assert revision["parent_id"] == preset_id
        assert client.get(f"{root}/presets/{preset_id}").json() == original
        revision_url = f"{root}/presets/{revision['preset_id']}"
        wait_job(client, client.post(f"{revision_url}/render"))
        variations = wait_job(client, client.post(f"{revision_url}/variations", json={
            "count": 2, "seed": 82, "export_settings": {"godot": True, "channels": 1},
        }))
        for index, asset_id in enumerate(variations["asset_ids"]):
            asset = client.get(f"{root}/assets/{asset_id}").json()
            path = Path(asset["file_path"])
            assert path.parent.name == "sfx_weapons"
            assert path.name.startswith("af_sword_dark_")
            assert sf.info(path).subtype == "PCM_16"
            sidecar = json.loads(path.with_suffix(".preset.json").read_bytes())
            assert sidecar["asset"]["asset_id"] == asset_id
            assert sidecar["preset"]["parent_id"] == revision["preset_id"]
            assert sidecar["preset"]["seed"] == 82 + index



