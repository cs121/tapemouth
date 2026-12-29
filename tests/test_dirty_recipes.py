import numpy as np

from audio.generators.registry import GENERATORS
from models.preset import ExportSettings
from services.generation import Workstation


def band_energy(data, rate, low, high):
    bins = np.fft.rfftfreq(len(data), 1 / rate)
    spectrum = np.fft.rfft(data[:, 0])
    return float(np.sum(np.abs(spectrum[(bins >= low) & (bins < high)]) ** 2))


def test_sword_swoosh_and_swish_are_independently_editable(tmp_path):
    sound = GENERATORS["sword-swing"].create()
    layers = {layer.name: layer for layer in sound.layers}
    swoosh = layers["Low sweeping air"]
    swish = layers["Bright blade swish"]
    assert swoosh.kind == swish.kind == "noise"
    assert swoosh.filter.cutoff < swish.filter.cutoff / 4
    assert swish.envelope.decay < swoosh.envelope.decay
    assert swish.offset >= swoosh.envelope.attack
    engine = Workstation(tmp_path).engine
    settings = ExportSettings()
    swoosh.solo = True
    low = engine.render(sound, settings)
    swoosh.solo = False
    swish.solo = True
    bright = engine.render(sound, settings)
    assert band_energy(low, settings.sample_rate, 200, 1600) > band_energy(low, settings.sample_rate, 3400, 9000)
    assert band_energy(bright, settings.sample_rate, 3400, 9000) > band_energy(bright, settings.sample_rate, 200, 1600)


def test_dirty_impact_has_seeded_pressure_and_grit(tmp_path):
    recipe = GENERATORS["hammer-impact"]
    dirty = recipe.create({"weight": 0.95, "grit": 0.9, "drive": 0.8})
    clean = recipe.create({"weight": 0, "grit": 0, "drive": 0})
    settings = ExportSettings()
    engine = Workstation(tmp_path).engine
    rendered = engine.render(dirty, settings)
    dry = engine.render(clean, settings)
    assert np.isfinite(rendered).all()
    assert np.max(np.abs(rendered)) <= 0.708
    assert band_energy(rendered, settings.sample_rate, 35, 180) > band_energy(dry, settings.sample_rate, 35, 180)
    assert band_energy(rendered, settings.sample_rate, 1600, 5000) > 0
    np.testing.assert_array_equal(rendered, engine.render(dirty, settings))
