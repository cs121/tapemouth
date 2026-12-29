from pathlib import Path
from time import sleep

import numpy as np
import pytest
import soundfile as sf

from audio.generators.registry import GENERATORS
from audio.renderer import export_wav
from audio.synthesis.fm import synthesize
from models.layer import FMLayer
from models.preset import ExportSettings
from services.generation import Workstation


def test_fm_defaults_preserve_legacy_sound():
    layer = FMLayer.model_validate({"frequency": 220, "sweep": 8})
    rate = 48000
    t = np.arange(4800) / rate
    frequency = layer.frequency * np.exp2((layer.pitch + layer.sweep * np.exp(-12 * t)) / 12)
    phase = 2 * np.pi * np.cumsum(frequency) / rate
    expected = np.sin(phase + layer.index * np.exp(-6 * t) * np.sin(layer.ratio * phase))
    np.testing.assert_array_equal(synthesize(layer, len(t), rate), expected)


@pytest.mark.parametrize("change", [{"feedback": 1.5}, {"pitch_decay": 0.005}])
def test_fm_controls_change_signal_and_are_repeatable(change):
    defaults = FMLayer()
    changed = FMLayer.model_validate(defaults.model_dump() | change)
    actual = synthesize(changed, 4800, 48000)
    assert np.isfinite(actual).all()
    assert np.max(np.abs(actual)) <= 1
    assert not np.array_equal(actual, synthesize(defaults, 4800, 48000))
    np.testing.assert_array_equal(actual, synthesize(changed, 4800, 48000))


def test_master_fades_in_shared_render(tmp_path):
    workstation = Workstation(tmp_path)
    sound = GENERATORS["fm"].create()
    sound.layers[0].envelope.release = 0
    dry = workstation.engine.render(sound, ExportSettings())
    wet = workstation.engine.render(sound, ExportSettings(fade_in=0.1, fade_out=0.1))
    assert np.all(wet[[0, -1]] == 0)
    assert np.all(np.abs(wet[:4800]) <= np.abs(dry[:4800]))
    assert np.all(np.abs(wet[-4800:]) <= np.abs(dry[-4800:]))
    np.testing.assert_array_equal(wet[4800:-4800], dry[4800:-4800])


@pytest.mark.parametrize("depth", [16, 24, 32])
def test_seeded_export_dither(tmp_path, depth):
    path = tmp_path / "render.wav"
    silence = np.zeros((4800, 2), dtype=np.float32)
    settings = ExportSettings(bit_depth=depth, dither=True)
    original = export_wav(path, silence, settings, seed=7)
    if depth == 32:
        sleep(1.05)
    assert export_wav(path, silence, settings, seed=7) == original
    changed = export_wav(path, silence, settings, seed=8)
    data, _ = sf.read(Path(path))
    if depth == 32:
        assert changed == original
        assert not np.any(data)
    else:
        assert changed != original
        assert np.max(np.abs(data)) == 2 ** (1 - depth)
        assert abs(np.mean(data)) < 2 ** (1 - depth) / 20

