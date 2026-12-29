import numpy as np
import pytest

from audio.engine import AudioEngine
from models.layer import BandNoiseLayer, PartialBankLayer, ShaperLayer
from models.preset import ExportSettings, SoundSpecification

RATE = 48000
SETTINGS = ExportSettings(channels=1)


def render(layer, duration=0.5, seed=3):
    # Centered panning is -3 dB per channel; the mono downmix keeps that, so restore it for level checks.
    sound = SoundSpecification(layers=[layer.model_copy(update={"gain_db": 3.0103})], duration=duration, seed=seed)
    return AudioEngine(None).render(sound, SETTINGS)[:, 0]


def harmonic_level(signal, frequency):
    window = np.hanning(len(signal))
    spectrum = np.abs(np.fft.rfft(signal * window)) * 2 / window.sum()
    return spectrum[round(frequency * len(signal) / RATE)]


def constant(value):
    return [{"time": 0, "value": value}]


def test_partial_bank_follows_its_level_and_frequency_curves():
    layer = PartialBankLayer(tracks=[{"frequency": constant(1000), "level_db": constant(-12)}])
    assert harmonic_level(render(layer), 1000) == pytest.approx(10 ** (-12 / 20), rel=0.02)
    fading = PartialBankLayer(tracks=[{"frequency": constant(1000),
                                       "level_db": [{"time": 0, "value": -12}, {"time": 0.25, "value": -120}]}])
    signal = render(fading)
    assert np.abs(signal[:2400]).max() > 0.2
    assert np.abs(signal[12500:]).max() == 0


def test_partial_bank_leaves_out_frequencies_near_nyquist():
    layer = PartialBankLayer(tracks=[{"frequency": constant(23500), "level_db": constant(-6)}])
    assert np.abs(render(layer)).max() == 0


def test_band_noise_has_the_requested_rms_inside_its_band():
    layer = BandNoiseLayer(bands=[{"low": 1000, "high": 2000, "level_db": constant(-20)}])
    signal = render(layer, 1.0)
    assert np.sqrt((signal ** 2).mean()) == pytest.approx(0.1, rel=0.15)
    spectrum = np.abs(np.fft.rfft(signal)) ** 2
    freq = np.fft.rfftfreq(len(signal), 1 / RATE)
    assert spectrum[(freq > 1000) & (freq < 2000)].sum() > 0.97 * spectrum.sum()


def test_band_noise_short_window_follows_an_attack_more_closely():
    curve = [{"time": 0, "value": -120}, {"time": 0.1, "value": -120},
             {"time": 0.1, "value": -12}, {"time": 0.5, "value": -12}]
    before = {window: np.abs(render(BandNoiseLayer(window=window, bands=[
        {"low": 1000, "high": 8000, "level_db": curve}])))[:4400].max() for window in (256, 1024)}
    assert before[256] < before[1024]


def test_shaper_sets_each_harmonic_directly_and_lower_drive_darkens():
    layer = ShaperLayer(frequency=constant(200), level_db=constant(-6.0206), harmonics=[0.6, 0.3, 0.1])
    signal = render(layer)
    for harmonic, expected in ((1, 0.3), (2, 0.15), (3, 0.05)):
        assert harmonic_level(signal, 200 * harmonic) == pytest.approx(expected, rel=0.05)
    dark = render(ShaperLayer(frequency=constant(200), level_db=constant(-6.0206), harmonics=[0.6, 0.3, 0.1],
                              drive=constant(0.4)))
    assert harmonic_level(dark, 600) / harmonic_level(dark, 200) < 0.5 * 0.1 / 0.6


def test_shaper_has_no_offset_and_never_aliases():
    layer = ShaperLayer(frequency=constant(9000), level_db=constant(-12), harmonics=[1, 1, 1, 1, 1, 1])
    signal = render(layer)
    assert abs(signal[4800:].mean()) < 0.01
    assert harmonic_level(signal, 18000) > 0.2
    # 27 kHz would fold back to 21 kHz.
    assert harmonic_level(signal, 21000) < 0.01


@pytest.mark.parametrize("factory", [PartialBankLayer, BandNoiseLayer, ShaperLayer])
def test_layers_are_deterministic_by_seed_and_survive_a_preset_round_trip(factory):
    layer = factory()
    first = render(layer)
    np.testing.assert_array_equal(first, render(layer))
    assert not np.array_equal(first, render(layer, seed=4))
    copy = SoundSpecification.model_validate(
        SoundSpecification(layers=[layer], duration=0.3).model_dump(mode="json"))
    assert copy.layers[0].kind == layer.kind


def test_pitch_moves_all_curve_layers():
    tone = PartialBankLayer(pitch=12, tracks=[{"frequency": constant(500), "level_db": constant(-6)}])
    assert harmonic_level(render(tone), 1000) > 0.4
    noise = render(BandNoiseLayer(pitch=12, bands=[{"low": 1000, "high": 2000, "level_db": constant(-20)}]), 1.0)
    spectrum = np.abs(np.fft.rfft(noise)) ** 2
    freq = np.fft.rfftfreq(len(noise), 1 / RATE)
    assert spectrum[(freq > 2000) & (freq < 4000)].sum() > 0.9 * spectrum.sum()


def test_curves_must_run_forward_and_bands_must_have_width():
    with pytest.raises(ValueError):
        ShaperLayer(level_db=[{"time": 1, "value": 0}, {"time": 0.5, "value": 0}])
    with pytest.raises(ValueError):
        BandNoiseLayer(bands=[{"low": 500, "high": 500}])
