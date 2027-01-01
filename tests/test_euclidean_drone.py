from io import BytesIO
from time import monotonic, sleep

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from audio.effects import apply_effects
from audio.generators.registry import GENERATORS
from audio.synthesis.euclidean_drone import hit_steps
from models.layer import EuclideanDroneLayer, EuclideanRhythm, GeneratedSource
from models.preset import ExportSettings, GenerationRequest, Preset, SoundSpecification
from models.processing import Effect, Filter
from models.randomization import Randomization, RandomRule
from services.generation import Workstation
from services.randomization import vary


def test_drone_rhythms_match_the_reference_preset():
    sound = GENERATORS["euclidean-drone"].create()
    rhythms = sound.layers[0].rhythms
    assert [hit_steps(pattern) for pattern in (rhythms.filter, rhythms.texture, rhythms.bend, rhythms.transpose)] == [
        [0, 2, 4, 6], [1, 4], [1, 3], [1, 4, 7],
    ]
    assert hit_steps(EuclideanRhythm(steps=32, hits=0, rotation=31)) == []
    with pytest.raises(ValidationError):
        EuclideanRhythm(steps=5, hits=6, rotation=0)
    with pytest.raises(ValidationError):
        EuclideanRhythm(steps=5, hits=1, rotation=5)
    with pytest.raises(ValidationError):
        SoundSpecification.model_validate(GENERATORS["fm"].create().model_dump() | {"duration": 16})


def test_drone_sample_render_and_preset_roundtrip(tmp_path):
    workstation = Workstation(tmp_path)
    sound = workstation.resolve(GenerationRequest(generator="euclidean-drone"))
    assert sound.duration == 16
    output = BytesIO()
    rate = 22050
    t = np.arange(rate) / rate
    sf.write(output, 0.4 * np.sin(2 * np.pi * 165 * t), rate, format="WAV")
    sample_id = workstation.samples.import_bytes(output.getvalue())
    sound.layers[0].generated_source = None
    sound.layers[0].sample_id = sample_id
    settings = ExportSettings(sample_rate=44100)
    original = workstation.engine.render(sound, settings)
    assert original.shape == (16 * settings.sample_rate, 2)
    assert np.isfinite(original).all()
    assert np.max(np.abs(original)) > 0.01
    assert not np.array_equal(original[:, 0], original[:, 1])

    preset, asset = workstation.export(sound, settings, tmp_path / "drone.wav")
    assert preset.sample_references == [sample_id]
    assert asset.duration == 16
    saved = Preset.model_validate_json(preset.model_dump_json()).specification()
    np.testing.assert_array_equal(original, workstation.engine.render(saved, settings))
    saved.layers[0].rhythms.transpose.hits = 0
    changed = workstation.engine.render(saved, settings)
    assert np.max(np.abs(original - changed)) > 0.01


def test_generator_source_and_native_layer_chain(tmp_path):
    workstation = Workstation(tmp_path)
    sound = GENERATORS["euclidean-drone"].create()
    sound.duration = 1
    layer = sound.layers[0]
    layer.generated_source = GeneratedSource(generator="wind", parameters={"duration": 2, "cutoff": 7800}, seed=3)
    layer.effects = []
    layer.filter = Filter(mode="lowpass", cutoff=280, resonance=0.7)
    settings = ExportSettings(sample_rate=44100)
    payload = sound.model_dump()
    resolved = workstation.resolve(GenerationRequest(specification=payload))
    modulated = workstation.engine.render(resolved, settings)
    np.testing.assert_array_equal(modulated, workstation.engine.render(resolved, settings))
    resolved.layers[0].rhythms.filter.hits = 0
    static = workstation.engine.render(resolved, settings)
    resolved.layers[0].filter.mode = "off"
    bypassed = workstation.engine.render(resolved, settings)
    assert np.max(np.abs(modulated - static)) > 0.01
    assert np.max(np.abs(static - bypassed)) > 0.01
    resolved.layers[0].filter = Filter(mode="highpass", cutoff=3500, modulation_depth=0.5)
    resolved.layers[0].rhythms.filter.hits = 4
    highpassed = workstation.engine.render(resolved, settings)
    assert np.max(np.abs(modulated - highpassed)) > 0.01
    resolved.layers[0].generated_source = GeneratedSource(generator="elevenlabs")
    with pytest.raises(ValueError, match="Unknown local source generator"):
        workstation.resolve(GenerationRequest(specification=resolved))


def test_bounce_and_legacy_drone_room(tmp_path):
    workstation = Workstation(tmp_path)
    template = GENERATORS["fm"].create()
    sample_id = workstation.render_sample(template)
    assert sample_id == workstation.render_sample(template)
    assert workstation.samples.label(sample_id).startswith(template.name)
    assert workstation.samples.load(sample_id)[0].shape == (round(48000 * template.duration), 2)
    layer = EuclideanDroneLayer.model_validate({"room_mix": 0.4, "filter": Filter().model_dump(),
                                               "effects": [{"kind": "delay"}]})
    assert layer.filter.mode == "lowpass"
    assert [(effect.kind, effect.mix) for effect in layer.effects] == [("reverb", 0.4), ("delay", 0.35)]
    assert "room_mix" not in layer.model_dump()


def test_native_delay_wraps_and_euclidean_randomization_respects_locks():
    data = np.zeros((256, 1))
    data[-10] = 1
    delay = Effect(kind="delay", amount=0, time=0.002, mix=1)
    linear = apply_effects(data, [delay], 8000, np.random.default_rng(0))
    periodic = apply_effects(data, [delay], 8000, np.random.default_rng(0), loop=True)
    assert not linear.any()
    assert periodic[6, 0] == 1

    sound = GENERATORS["euclidean-drone"].create()
    path = "layers.0.rhythms.filter"
    sound.randomization = Randomization(locks=[f"{path}.hits"], rules=[
        RandomRule(path=f"{path}.steps", minimum=2, maximum=2),
        RandomRule(path=f"{path}.rotation", minimum=5, maximum=5),
    ])
    variation = vary(SoundSpecification.model_validate(sound.model_dump()), 123, 1)
    assert variation.layers[0].rhythms.filter == EuclideanRhythm(steps=4, hits=4, rotation=1)


def test_desktop_drone_module_creates_and_edits_layers(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QPushButton
    from gui.euclidean_drone_panel import EuclideanDronePanel
    from gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    played = []
    monkeypatch.setattr(window.preview, "arrangement_settings", lambda settings: settings)
    monkeypatch.setattr(window.preview, "start_output", lambda rate, channels, cb, finished:
                        played.append((len(cb.__self__.audio), rate, cb.__self__.loop)))
    try:
        menu_actions = window.menuBar().actions()
        modules = next(action.menu() for action in menu_actions if action.text() == "&Sound")
        assert "Euclidean Drone…" in [action.text() for action in modules.actions()]
        assert "euclidean-drone" not in [window.generators.item(row).data(Qt.ItemDataRole.UserRole)
                                        for row in range(window.generators.count())]

        def create(panel):
            assert panel.cycle.value() == 16
            panel.cycle.setValue(0.2)
            panel.rhythms.controls["filter"][0][1].setValue(3)
            panel.preview()
            deadline = monotonic() + 25
            while panel.worker is not None and monotonic() < deadline:
                app.processEvents()
                sleep(0.005)
            assert panel.playing, panel.status.text()
            frames, rate, loop = played[-1]
            assert loop and frames == round(0.2 * rate)
            panel.apply()
            assert not panel.playing
            return panel.result()

        monkeypatch.setattr(EuclideanDronePanel, "exec", create)
        window.open_euclidean_drone()
        sound, settings = window.current()
        assert sound.generator_type == "euclidean-drone"
        assert sound.duration == 0.2
        assert sound.layers[0].rhythms.filter.hits == 3

        mixed = GENERATORS["hybrid"].create()
        mixed.layers.append(sound.layers[0])
        window.set_sound(mixed, settings)
        window.layers.setCurrentRow(len(mixed.layers) - 1)
        open_editor = next(button for button in window.layer_panel.findChildren(QPushButton)
                           if button.text() == "Edit Euclidean Rhythms…")

        def edit(panel):
            assert panel.cycle is None
            assert panel.rhythms.rhythm("filter").hits == 3
            panel.rhythms.controls["filter"][0][2].setValue(2)
            panel.apply()
            return panel.result()

        monkeypatch.setattr(EuclideanDronePanel, "exec", edit)
        open_editor.click()
        result, _ = window.current()
        assert result.generator_type == mixed.generator_type
        assert result.layers[:-1] == mixed.layers[:-1]
        assert result.layers[-1].rhythms.filter == EuclideanRhythm(steps=8, hits=3, rotation=2)
        assert window.layer_index == len(result.layers) - 1
    finally:
        window.close()
