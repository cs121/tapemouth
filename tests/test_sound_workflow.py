from time import monotonic, sleep

import numpy as np

from audio.engine_session import render_arrangement
from audio.effects import apply_effects
from audio.generators.registry import GENERATORS
from audio.renderer import wav_bytes
from audio.slice_sampler import SlicePlayer, load_pads, render_pattern
from models.arrangement import Arrangement, AudioClip, AudioTrack, GroupBus
from models.layer import EuclideanRhythm
from models.preset import ExportSettings, GenerationRequest
from models.processing import Effect, RACK_NAMES, RackMixPoint
from models.project import Project
from models.slice_kit import SliceKit
from services.generation import Workstation


def test_racks_routing_automation_and_resonator(tmp_path):
    workstation = Workstation(tmp_path)
    rate = 44100
    settings = ExportSettings(sample_rate=rate, tail_seconds=0.3)
    data = np.zeros((rate // 4, 2), dtype=np.float32)
    data[0] = 0.7
    for kind in RACK_NAMES:
        effect = Effect(kind=kind, mix=0.8)
        processed = apply_effects(data, [effect], rate, np.random.default_rng(2))
        assert processed.shape == data.shape and np.isfinite(processed).all()
        assert np.max(np.abs(processed - data)) > 0.01
    automated = Effect(kind="impact_rack", mix=0,
                       automation=[RackMixPoint(beat=0, mix=0), RackMixPoint(beat=0.01, mix=1)])
    with_automation = apply_effects(data, [automated], rate, np.random.default_rng(0), beat_range=(0, 0.5))
    np.testing.assert_allclose(with_automation[0], data[0])
    assert np.max(np.abs(with_automation[1:])) > 0
    continuous = np.full_like(data, 0.3)
    macro = Effect(kind="impact_rack", mix=1, macro_automation={
        "amount": [RackMixPoint(beat=0, mix=0), RackMixPoint(beat=0.4, mix=1)],
    })
    swept = apply_effects(continuous, [macro], rate, np.random.default_rng(0), beat_range=(0, 0.5))
    static = apply_effects(continuous, [macro], rate, np.random.default_rng(0))
    assert np.max(np.abs(swept - static)) > 0.01

    sample = workstation.samples.import_bytes(wav_bytes(data, settings))
    clip = AudioClip(name="One Shot", sample_id=sample, duration=len(data) / rate)
    track = AudioTrack(name="One Shot", clips=[clip])
    plain = Arrangement(tracks=[track])
    dry = render_arrangement(plain, workstation.samples, settings)
    routed = Arrangement(tracks=[track.model_copy(update={"group": "A"})],
                         groups={"A": GroupBus(gain_db=-6)})
    grouped = render_arrangement(routed, workstation.samples, settings)
    np.testing.assert_allclose(grouped, dry * 10 ** (-6 / 20), atol=1e-6)
    np.testing.assert_allclose(render_arrangement(routed, workstation.samples, settings, track_index=0), dry)
    routed.tracks[0].reverb_send = 0.75
    sent = render_arrangement(routed, workstation.samples, settings)
    assert np.max(np.abs(sent[len(data):])) > 1e-5

    request = GenerationRequest(generator="material-resonator", parameters={"material": 0.0})
    wood = workstation.engine.render(workstation.resolve(request), ExportSettings())
    request.parameters["material"] = 1
    metal = workstation.engine.render(workstation.resolve(request), ExportSettings())
    assert np.max(np.abs(wood - metal)) > 0.01


def test_slice_variants_live_callback_and_pattern(tmp_path):
    workstation = Workstation(tmp_path)
    rate = 48000
    settings = ExportSettings()
    kit = SliceKit()
    for value in (0.4, -0.2):
        waveform = np.full((480, 1), value, dtype=np.float32)
        sample = workstation.samples.import_bytes(wav_bytes(waveform, settings))
        kit.pads[0].samples.append(sample)
    kit.pads[0].rhythm = EuclideanRhythm(steps=4, hits=2, rotation=0)
    kit = SliceKit.model_validate_json(kit.model_dump_json())
    pads = load_pads(kit, workstation.samples, rate)
    pattern = render_pattern(kit, pads, rate)
    assert pattern.shape == (2 * rate, 2)
    np.testing.assert_allclose(pattern[[0, rate], 0], [0.28, -0.14], atol=1e-6)
    assert not np.any(pattern[480:rate])
    player = SlicePlayer(pads)
    output = np.empty((512, 2))
    for expected in (0.28, -0.14):
        player.trigger(0, 127)
        player.callback(output, len(output), None, None)
        np.testing.assert_allclose(output[:480], expected, atol=1e-6)
        assert not np.any(output[480:])


def test_generator_clip_updates_at_same_position_and_freezes(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow
    from gui.slice_sampler import SliceSampler

    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    errors = []
    monkeypatch.setattr(window, "fail", errors.append)

    def wait():
        deadline = monotonic() + 20
        while window.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert window.worker is None
        assert not errors, errors

    try:
        window.arrangement.timeline.cursor = 2
        window.arrangement.add_designer_sound()
        wait()
        clip = window.arrangement.clip()
        assert clip.generator and clip.beat == 2
        window.arrangement.toggle_generator_freeze()
        sound = GENERATORS["fireball"].create({"duration": 0.7})
        sound.seed = 19
        window.set_sound(sound)
        window.arrangement.update_generator_clip()
        assert window.arrangement.clip().sample_id == clip.sample_id
        window.arrangement.toggle_generator_freeze()
        window.arrangement.update_generator_clip()
        wait()
        updated = window.arrangement.clip()
        assert updated.beat == 2 and updated.sample_id != clip.sample_id and not updated.frozen
        assert updated.generator.recipe_parameters["duration"] == 0.7 and updated.generator.seed == 19
        saved = Project(sound=window.sound, arrangement=window.arrangement.model)
        assert Project.model_validate_json(saved.model_dump_json()).arrangement.tracks[0].clips[0] == updated
        window.arrangement.open_waveform()
        editor = window.arrangement.waveform_editor
        audio = editor.canvas.data

        def check_sampler(dialog):
            assert dialog.kit.pads[0].samples
            assert dialog.kit.pads[0].rhythm.hits == 1
            assert not dialog.kit.pads[1].samples
            dialog.bounce()
            return dialog.result()

        monkeypatch.setattr(SliceSampler, "exec", check_sampler)
        editor.send_slices([(0, min(256, len(audio)))])
        wait()
        pattern = window.arrangement.clip()
        assert pattern.sampler_kit is not None and pattern.beat == 2

        def update_sampler(dialog):
            dialog.steps.setValue(4)
            dialog.hits.setValue(2)
            dialog.bounce()
            return dialog.result()

        monkeypatch.setattr(SliceSampler, "exec", update_sampler)
        window.arrangement.open_generator_clip()
        wait()
        remixed = window.arrangement.clip()
        assert remixed.beat == 2 and remixed.sample_id != pattern.sample_id
        assert remixed.sampler_kit.pads[0].rhythm.hits == 2
    finally:
        window.close()
