from io import BytesIO

import numpy as np
import pytest
import soundfile as sf

from audio.generators.registry import GENERATORS
from models.layer import SampleLayer
from models.preset import ExportSettings
from services.generation import Workstation


@pytest.mark.parametrize("generator", ["fm", "noise", "hybrid"])
def test_synthesis_is_finite_and_repeatable(tmp_path, generator):
    workstation = Workstation(tmp_path)
    sound = GENERATORS[generator].create()
    settings = ExportSettings()
    data = workstation.engine.render(sound, settings)
    assert data.shape == (round(sound.duration * settings.sample_rate), 2)
    assert np.isfinite(data).all()
    assert 0 < np.abs(data).max() <= 0.708
    np.testing.assert_array_equal(data, workstation.engine.render(sound, settings))
    if generator != "fm":
        sound.seed += 1
        assert not np.array_equal(data, workstation.engine.render(sound, settings))


@pytest.mark.parametrize("format", ["WAV", "AIFF", "FLAC"])
def test_sample_layer(tmp_path, format):
    workstation = Workstation(tmp_path)
    original = np.sin(np.arange(4800) * 0.09) * 0.6
    file = BytesIO()
    sf.write(file, original, 24000, format=format)
    sample_id = workstation.samples.import_bytes(file.getvalue())
    sound = GENERATORS["hybrid"].create()
    sound.layers[-1] = SampleLayer(
        sample_id=sample_id, start=0.2, end=0.6, loop=True, pitch=7, solo=True)
    settings = ExportSettings(channels=1)
    data = workstation.engine.render(sound, settings)
    assert data.shape == (40800, 1)
    assert np.isfinite(data).all() and np.abs(data).max() > 0.05
    sound.layers[-1].reverse = True
    assert not np.array_equal(data, workstation.engine.render(sound, settings))
    sound.layers[-1].mute = True
    assert not np.array_equal(data, workstation.engine.render(sound, settings))
    assert (tmp_path / "samples" / sample_id).read_bytes() == file.getvalue()


@pytest.mark.parametrize(("rate", "depth", "channels", "subtype"), [
    (44100, 16, 1, "PCM_16"), (48000, 24, 2, "PCM_24"), (96000, 32, 2, "FLOAT"),
])
def test_wav_and_versioning(tmp_path, rate, depth, channels, subtype):
    workstation = Workstation(tmp_path)
    sound = GENERATORS["hybrid"].create()
    settings = ExportSettings(sample_rate=rate, bit_depth=depth, channels=channels, metadata=True)
    original, asset = workstation.export(sound, settings)
    from pathlib import Path

    info = sf.info(asset.file_path)
    assert (info.format, info.samplerate, info.channels, info.subtype) == ("WAV", rate, channels, subtype)
    assert info.frames == round(sound.duration * rate)
    assert type(original).model_validate_json(Path(asset.file_path).with_suffix(".preset.json").read_bytes()) == original
    sound.name = "Revision"
    revision = workstation.presets.save(sound, original)
    assert revision.parent_id == original.preset_id
    assert revision.preset_version == 2
    assert workstation.presets.get(original.preset_id) == original
    assert workstation.presets.get(revision.preset_id) == revision


