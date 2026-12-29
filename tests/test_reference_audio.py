from io import BytesIO

import numpy as np
import soundfile as sf

from audio.effects import apply_effects
from audio.motion import apply_motion
from audio.synthesis import additive
from models.layer import AdditiveLayer, NoiseLayer, SampleLayer
from models.preset import ExportSettings, SoundSpecification
from models.processing import Effect, EventMotion
from services.generation import Workstation


def imported(workstation, data, rate=48000):
    buffer = BytesIO()
    sf.write(buffer, data, rate, format="WAV", subtype="FLOAT")
    return workstation.samples.import_bytes(buffer.getvalue())


def test_seeded_sample_pool_retains_both_references(tmp_path):
    workstation = Workstation(tmp_path)
    t = np.arange(4800) / 48000
    pool = [imported(workstation, np.sin(2 * np.pi * hz * t) * .4) for hz in (300, 1200)]
    layer = SampleLayer(sample_id=pool[0], sample_pool=pool)
    sound = SoundSpecification(layers=[layer])
    settings = ExportSettings()
    first = workstation.engine.render(sound, settings)
    np.testing.assert_array_equal(first, workstation.engine.render(sound, settings))
    outputs = [workstation.engine.render(sound.model_copy(update={"seed": seed}), settings) for seed in range(1, 12)]
    assert any(not np.array_equal(first, candidate) for candidate in outputs)
    assert workstation.presets.save(sound).sample_references == sorted(pool)


def test_swing_peak_moves_all_bound_layers():
    layers = [NoiseLayer(modulation={"motion": role}) for role in ("follow", "edge")]
    source = np.ones(4800)
    for layer in layers:
        early = apply_motion(source, layer, EventMotion(kind="swing", peak=.3, edge_tone=0), 48000, 4800, 0)
        late = apply_motion(source, layer, EventMotion(kind="swing", peak=.68, edge_tone=0), 48000, 4800, 0)
        assert np.argmax(early) < 1450
        assert np.argmax(late) > 3200


def test_modal_ring_decays():
    layer = AdditiveLayer(frequency=200, partials=[
        {"harmonic": 2, "detune": 120, "decay_seconds": .04},
        {"harmonic": 5, "amplitude": .4, "decay_seconds": .08},
    ])
    result = additive.synthesize(layer, 24000, 48000)
    assert np.max(abs(result[:1000])) > 0.4
    assert np.max(abs(result[-1000:])) < 0.01


def test_convolution_uses_imported_response_and_can_keep_only_early_reflections(tmp_path):
    workstation = Workstation(tmp_path)
    response = np.zeros(4800)
    response[[0, 480, 4000]] = [1, .5, .3]
    sample_id = imported(workstation, response)
    direct = np.zeros(6400)
    direct[0] = 1
    rng = np.random.default_rng(4)
    full = Effect(kind="convolution", ir_sample_id=sample_id, mix=1)
    early = full.model_copy(update={"room_part": "early", "time": .035})
    dry_and_tail = apply_effects(direct, [full], 48000, rng, samples=workstation.samples)
    reflections = apply_effects(direct, [early], 48000, rng, samples=workstation.samples)
    assert dry_and_tail[4000] > .1
    assert reflections[480] > .1 and abs(reflections[4000]) < 1e-8
    assert workstation.presets.save(SoundSpecification(layers=[NoiseLayer()], effects=[full])).sample_references == [sample_id]


def test_oversampling_reduces_folded_distortion_products():
    rate = 48000
    t = np.arange(rate) / rate
    source = np.sin(2 * np.pi * 11000 * t) * .7
    dirty = Effect(kind="distortion", amount=.75, mix=1)
    rng = np.random.default_rng(1)
    raw = apply_effects(source, [dirty], rate, rng)
    clean = apply_effects(source, [dirty.model_copy(update={"oversample": 4})], rate, rng)
    assert len(raw) == len(clean)
    assert abs(np.fft.rfft(clean)[15000]) < abs(np.fft.rfft(raw)[15000]) * .15
