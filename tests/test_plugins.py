"""Real VST3 plug-ins inside the engine. Build them with: python native/build.py --tests"""

from pathlib import Path

import numpy as np
import pytest

from audio.engine_plugins import register
from audio.engine_session import render_mix
from models.arrangement import Arrangement, AudioTrack, MidiClip
from models.preset import ExportSettings
from test_tracks_workspace import RATE, constant, desk, instrument_track, note

BUILT = {name: next(Path(__file__).parents[1].glob(f"build/engine/test-{name}_artefacts/**/*.vst3"), None)
         for name in ("gain", "tone")}
pytestmark = pytest.mark.skipif(None in BUILT.values(), reason="python native/build.py --tests")


def test_effect_is_aligned_and_keeps_its_state(desk, tmp_path):
    view, samples = desk.view, desk.window.workstation.samples
    spec, instrument = register(samples, BUILT["gain"])
    assert not instrument and spec.name == "Test Gain"
    clip = constant(tmp_path, desk, seconds=2)
    view.set_model(Arrangement(tracks=[AudioTrack(name="A", plugins=[spec], clips=[clip]),
                                       AudioTrack(name="B", clips=[clip.model_copy()])]))
    dry = render_mix(view.model, samples, ExportSettings(), 1)
    both = render_mix(view.model, samples, ExportSettings())
    np.testing.assert_allclose(both[:RATE], 1.5 * dry[:RATE], atol=1e-5)  # the delay of the plug-in is made up for
    old = spec.model_copy(update={"parameters": {"level": 0.2}})  # from a project before states were kept
    view.model.tracks[0].plugins = [old]
    np.testing.assert_allclose(render_mix(view.model, samples, ExportSettings(), 0)[RATE], 0.05, atol=1e-5)

    view.select(0, 0)
    view.play()
    desk.wait()
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.25 * 1.2, atol=1e-4)
    view.collect_plugins()
    assert old.state
    saved = Arrangement.model_validate_json(view.model.model_dump_json())
    saved.tracks[0].plugins[0].parameters = {}
    np.testing.assert_allclose(render_mix(saved, samples, ExportSettings(), 0)[RATE], 0.05, atol=1e-5)
    view.change(lambda: setattr(old, "enabled", False))
    np.testing.assert_allclose(desk.pull(0.2)[-1], 0.5, atol=1e-4)


def test_instrument_plays_regions_and_keys(desk):
    view, samples = desk.view, desk.window.workstation.samples
    spec, instrument = register(samples, BUILT["tone"])
    assert instrument
    view.set_model(Arrangement(bpm=120, tracks=[instrument_track(
        plugin_instrument=spec, clips=[MidiClip(name="A", beats=4, notes=[note(60, 1, 1)])])]))
    sound = render_mix(view.model, samples, ExportSettings())[:, 0]
    heard = np.flatnonzero(sound > 0.4)
    assert (heard[0], heard[-1]) == (pytest.approx(RATE / 2, abs=2), pytest.approx(RATE, abs=2))
    view.select(0, -1)
    view.play_note("a", 64, 100)
    assert desk.pull(0.1)[-1, 0] > 0.4
    view.play_note("a", 64, 0)
    assert not desk.pull(0.1)[-1].any()
