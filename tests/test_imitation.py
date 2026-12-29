from time import monotonic, sleep

from fastapi.testclient import TestClient
import numpy as np
import pytest

from api.main import create_app
from audio.imitation import COARSE, FULL, analyze, blueprint, distance, imitate, morph, render_spec
from models.preset import SoundSpecification

RATE = 22050


def tone(frequency=220, seconds=0.6, decay=0.2, harmonics=(1, 0.5, 0.25)):
    t = np.arange(int(seconds * RATE)) / RATE
    signal = sum(amp * np.sin(2 * np.pi * frequency * (k + 1) * t) for k, amp in enumerate(harmonics))
    return signal * np.exp(-t / decay) * np.minimum(t / 0.005, 1)


def burst(seconds=0.4, decay=0.08, seed=1, cutoff=None):
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * RATE)) / RATE
    signal = rng.standard_normal(len(t))
    if cutoff:
        spectrum = np.fft.rfft(signal)
        spectrum[np.fft.rfftfreq(len(t), 1 / RATE) > cutoff] = 0
        signal = np.fft.irfft(spectrum, len(t))
    return signal * np.exp(-t / decay)


def test_analysis_finds_pitch_tonality_and_length_of_a_tone():
    result = analyze(tone(), RATE)
    assert result.duration == pytest.approx(0.6, abs=0.02)
    assert np.median(result.f0[16:48]) == pytest.approx(220, rel=0.03)
    assert result.tonal[16:48].mean() > 0.8
    second = result.harmonics_db[1, 20] - result.harmonics_db[0, 20]
    assert second == pytest.approx(20 * np.log10(0.5), abs=2)


def test_analysis_tells_noise_from_tone_and_measures_its_bands():
    noisy = analyze(burst(), RATE)
    assert noisy.tonal[16:40].mean() < 0.5
    dark = analyze(burst(cutoff=1000), RATE)
    high = np.searchsorted(np.geomspace(40, 16000, 33), 3000)
    assert dark.total_db[high:, 16:30].max() < dark.total_db[:high, 16:30].max() - 30


def test_silence_is_refused():
    with pytest.raises(ValueError):
        analyze(np.zeros(2000), RATE)


def test_blueprint_contains_only_generated_layers_and_honours_the_detail_limits():
    target = morph([analyze(tone(), RATE), analyze(burst(), RATE)])
    spec = blueprint(target, COARSE)
    sound = SoundSpecification.model_validate(spec)
    assert {layer.kind for layer in sound.layers} <= {"band_noise", "shaper", "partial_bank"}
    assert "sample" not in str(spec)
    assert len([layer for layer in sound.layers if layer.kind == "shaper"]) <= COARSE.blocks
    for layer in sound.layers:
        if layer.kind == "band_noise":
            assert len(layer.bands) <= COARSE.bands
            assert all(len(band.level_db) <= COARSE.points + COARSE.blocks for band in layer.bands)
        if layer.kind == "partial_bank":
            assert len(layer.tracks) <= COARSE.partials
        if layer.kind == "shaper":
            assert len(layer.harmonics) <= COARSE.harmonics


@pytest.mark.parametrize("source", [tone(), burst(), tone() + burst(seconds=0.6, decay=0.1) * 0.5])
def test_closed_loop_rebuild_comes_near_the_source_and_keeps_length(source):
    target = analyze(source, RATE)
    spec, value = imitate(target, FULL, iterations=3)
    timeline = (target.duration, target.peak_time)
    assert value == pytest.approx(distance(analyze(render_spec(spec), 48000, timeline), target), abs=0.01)
    assert value < 8
    assert analyze(render_spec(spec), 48000).duration == pytest.approx(target.duration, rel=0.2)


def test_timeline_reads_a_sound_at_the_moments_of_another():
    late = np.r_[np.zeros(4410), burst(seconds=0.2, decay=0.03)]
    own = analyze(late, RATE)
    assert own.duration == pytest.approx(0.2, abs=0.03)
    read = analyze(late, RATE, (0.4, 0.01))
    assert read.duration == 0.4
    assert read.total_db[:, 16].max() < read.total_db.max() - 20


def test_rebuild_differs_from_the_source_waveform():
    source = tone() + burst(seconds=0.6, decay=0.1) * 0.5
    spec, _ = imitate(analyze(source, RATE), FULL, iterations=2)
    rendered = render_spec(spec)
    resampled = np.interp(np.arange(int(len(source) * 48000 / RATE)) / 48000, np.arange(len(source)) / RATE, source)
    size = min(len(rendered), len(resampled))
    correlation = np.corrcoef(rendered[:size], resampled[:size])[0, 1]
    assert abs(correlation) < 0.5


def test_more_detail_follows_the_source_more_closely():
    target = analyze(tone() + burst(seconds=0.6, decay=0.1) * 0.5, RATE)
    assert imitate(target, FULL, iterations=2)[1] < imitate(target, COARSE, iterations=2)[1]


def test_morph_lies_between_its_sources():
    first, second = analyze(tone(200), RATE), analyze(tone(400, seconds=0.3, decay=0.1), RATE)
    middle = morph([first, second])
    assert first.duration > middle.duration > second.duration
    assert np.median(middle.f0[16:40]) == pytest.approx(283, rel=0.08)
    assert distance(middle, first) < distance(first, second)
    assert distance(middle, second) < distance(first, second)
    assert morph([first, second], [1, 0]).duration == pytest.approx(first.duration)


def test_the_api_accepts_and_renders_a_blueprint(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHERFORGE_DATA", str(tmp_path))
    spec = blueprint(analyze(tone() + burst(seconds=0.6, decay=0.1) * 0.5, RATE), COARSE)
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/generations", json={
            "count": 2, "seed": 5, "variation": 0.5, "specification": spec,
            "export_settings": {"godot": True, "channels": 1, "normalize": True}})
        assert response.status_code == 202, response.text
        deadline = monotonic() + 30
        job = response.json()
        while job["status"] not in ("completed", "failed", "cancelled") and monotonic() < deadline:
            sleep(0.05)
            job = client.get(f"/api/v1/jobs/{job['job_id']}").json()
    assert job["status"] == "completed", job
    assert len(job["asset_ids"]) == 2


def test_rendering_is_reproducible():
    spec = blueprint(analyze(burst(), RATE), COARSE)
    np.testing.assert_array_equal(render_spec(spec, seed=9), render_spec(spec, seed=9))
    assert not np.array_equal(render_spec(spec, seed=9), render_spec(spec, seed=10))
