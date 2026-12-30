"""Compressor models, rooms, delays and the other effects that only the engine knows."""

import numpy as np
import pytest

from audio.effects import apply_effects
from audio.engine_effects import describe
from audio.engine_graph import Compiler
from audio.engine_session import EngineSession, render_mix
from gui.knob_panel import FIELDS
from gui.effect_body import EffectBody, LAYOUTS, STYLE_NAMES
from gui.plugins import CATEGORIES, FACTORY_SETTINGS, PLUGIN_NAMES, channel_settings, new_effect
from models.arrangement import Arrangement, AudioTrack, GroupBus
from models.musical_time import time_map
from models.preset import ExportSettings
from models.processing import EFFECT_FIELDS, STYLES, Effect
from test_tracks_workspace import constant, desk  # noqa: F401

RATE = 48000


def run(data, kind, **settings):
    return apply_effects(data, [Effect(kind=kind, mix=settings.pop("mix", 1), **settings)], RATE, np.random.default_rng(0))


def tone(frequency, peak, seconds=1.0):
    wave = peak * np.sin(2 * np.pi * frequency * np.arange(round(RATE * seconds)) / RATE)
    return np.repeat(wave[:, None], 2, axis=1)


def impulse(seconds=4.0):
    data = np.zeros((round(RATE * seconds), 2))
    data[0] = 1
    return data


def level(data):
    return 10 * np.log10(np.mean(np.square(data)) + 1e-20)


@pytest.mark.parametrize("style", STYLES["compressor"])
def test_compressor_models_settle_on_the_same_curve(style):
    data = tone(440, 10 ** (-8 / 20), 1.5)
    settled = level(run(data, "compressor", style=style, threshold=-20, ratio=4, knee=0)[RATE:]) - level(data[RATE:])
    assert settled == pytest.approx(-9, abs=0.6)
    bass = tone(50, 0.5)
    deaf = level(run(bass, "compressor", style=style, threshold=-20, detector_hz=400)[RATE // 2:]) - level(bass[RATE // 2:])
    assert deaf > -2 > level(run(bass, "compressor", style=style, threshold=-20)[RATE // 2:]) - level(bass[RATE // 2:])


@pytest.mark.parametrize("style", STYLES["reverb"][1:])
def test_rooms_fade_as_long_as_they_say(style):
    data = run(impulse(), "reverb", style=style, time=0.4, damping=0.0, motion=0.2)
    energy = np.cumsum(np.square(data).sum(axis=1)[::-1])[::-1]
    fall = 10 * np.log10(energy / energy[0] + 1e-15)
    decay = 2 * (np.argmax(fall < -35) - np.argmax(fall < -5)) / RATE
    assert decay == pytest.approx(0.4 * 4.6, rel=0.2)
    assert abs(np.corrcoef(data[4000:].T)[0, 1]) < 0.2  # wide
    late = run(impulse(1), "reverb", style=style, time=0.4, predelay_ms=100)
    assert np.abs(late[:4700]).max() < 1e-4 < np.abs(late).max()
    endless = run(tone(200, 0.5, 6), "reverb", style=style, time=2, size=1, damping=0)
    assert np.isfinite(endless).all() and np.abs(endless).max() < 8


def test_stereo_delay_repeats_in_time_and_crosses():
    data = run(impulse(1), "stereo_delay", time=0.1, time_right=0.2, amount=0.5, motion=0)
    assert np.abs(data[:, 0]).argmax() == 4800 and np.abs(data[:, 1]).argmax() == 9600
    crossed = run(impulse(1), "stereo_delay", time=0.1, time_right=0.1, amount=0.5, motion=0, ping_pong=True)
    peaks = [np.abs(crossed[4800 * turn - 20:4800 * turn + 60]).max(axis=0) for turn in (1, 2, 3)]
    assert [peak[0] > 10 * peak[1] for peak in peaks] == [True, False, True]


def test_delay_follows_the_tempo():
    effect = Effect(kind="stereo_delay", sync="1/8D", sync_right="1/1", mix=1)
    left, right = describe(effect, "x", time_map(120), RATE).params[:2]
    assert (left[0], right[0]) == (pytest.approx(0.375), pytest.approx(2.0))
    slow = describe(effect, "x", time_map(40), RATE).params[1]
    assert slow[0] == pytest.approx(3.0)  # six seconds do not fit, half of them do


def test_multiband_only_turns_down_the_loud_band():
    rng = np.random.default_rng(3)
    noise = rng.normal(size=(RATE, 2)) * 0.05
    flat = run(noise, "multiband", ratio=1)
    assert level(flat) == pytest.approx(level(noise), abs=0.2)
    settings = dict(ratio=8, low_threshold=-40, low_mid_threshold=0, high_mid_threshold=0, high_threshold=0)
    assert level(run(tone(60, 0.5), "multiband", **settings)[RATE // 2:]) < level(tone(60, 0.5)) - 15
    assert level(run(tone(2500, 0.5), "multiband", **settings)[RATE // 2:]) == pytest.approx(level(tone(2500, 0.5)), abs=0.5)


def test_de_esser_transient_shaper_and_amp():
    settings = dict(frequency=5000, threshold=-30, amount=0.5)
    assert level(run(tone(8000, 0.5), "de_esser", **settings)) < level(tone(8000, 0.5)) - 8
    assert level(run(tone(300, 0.5), "de_esser", **settings)) == pytest.approx(level(tone(300, 0.5)), abs=0.1)
    hit = tone(200, 0.4) * np.exp(-np.arange(RATE) / RATE / 0.12)[:, None]
    hit = np.concatenate((np.zeros((1000, 2)), hit))
    sharp, dry = run(hit, "transient", punch=0.6), run(hit, "transient", sustain=-1)
    assert level(sharp[1000:1600]) > level(hit[1000:1600]) + 4 and level(sharp[9000:16000]) < level(hit[9000:16000]) + 1.5
    assert level(dry[12000:20000]) < level(hit[12000:20000]) - 8 and level(dry[1000:1600]) > level(hit[1000:1600]) - 1
    loud = [level(run(tone(200, 0.25), "amp", style=style, amount=gain)) for style in STYLES["amp"] for gain in (0.3, 0.6, 1)]
    assert max(loud) - min(loud) < 9  # gain changes the sound more than the level


def test_a_new_model_changes_nothing_in_old_projects():
    old = Effect.model_validate({"kind": "reverb", "time": 0.5})
    assert (old.model, Effect(kind="compressor").model, Effect(kind="phaser").model) == ("classic", "clean", "classic")
    with pytest.raises(ValueError, match="no model"):
        Effect(kind="reverb", style="fet")


def test_every_setting_and_control_is_valid():
    for kind, settings in FACTORY_SETTINGS.items():
        for update in settings.values():
            effect = new_effect(kind).model_copy(update=update)
            assert Effect.model_validate(effect.model_dump()) == effect
            assert update.keys() <= {"mix", *EFFECT_FIELDS[kind]}
    for chains in channel_settings().values():
        for chain in chains.values():
            assert all(Effect.model_validate(effect.model_dump()) == effect for effect in chain)
    kinds = {kind for _, group in CATEGORIES for kind in group}
    assert kinds == set(PLUGIN_NAMES) == set(EFFECT_FIELDS) - {"external"}
    assert all(name in FIELDS for kind in kinds for name in EFFECT_FIELDS[kind] if name not in ("bands", "ir_sample_id", "style"))
    assert {kind: set(names) for kind, names in STYLE_NAMES.items()} == {kind: set(names) for kind, names in STYLES.items()}
    for kind in LAYOUTS:
        assert len(EffectBody.rows(new_effect(kind))) == len(LAYOUTS[kind])


def test_engine_reports_reduction_and_sound(tmp_path, desk):  # noqa: F811
    track = AudioTrack(name="Pad", uid="a" * 32, clips=[constant(tmp_path, desk)], group="A", effects=[
        Effect(kind="gain", enabled=False), Effect(kind="compressor", style="bus", threshold=-40, mix=1), new_effect("channel_eq")])
    model = Arrangement(tracks=[track], groups={"A": GroupBus(effects=[new_effect("limiter")])})
    samples = desk.window.workstation.samples
    desk.view.set_model(model)
    session = EngineSession(samples, RATE)
    try:
        session.playing = True
        session.update(Compiler(samples, RATE).compile(model, ExportSettings()))
        playback = type("Playback", (), {"prepared": session.mix})
        assert desk.view.playing_node(playback, ("track", 0), 0) is None  # it is off
        nodes = [desk.view.playing_node(playback, ("track", 0), 1), desk.view.playing_node(playback, ("track", 0), 2),
                 desk.view.playing_node(playback, ("bus", "A"), 0)]
        assert None not in nodes and len(set(nodes)) == 3
        assert not len(session.inspect(nodes[1], 1024)[1])  # listening starts with the first question
        session.render()
        reduction, sound = session.inspect(nodes[0])
        assert reduction[0] < -6 and not len(sound)
        assert len(session.inspect(nodes[1], 1024)[1]) == 1024
    finally:
        session.close()


def test_window_shows_models_and_meters(desk):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="Vocals")]))
    desk.window.checkpoint()
    view.insert_effect(("track", 0), 0, "reverb")
    window = view.plugin_windows[0]
    assert "predelay_ms" in window.body.controls
    window.body.models.buttons["classic"].click()
    assert view.model.tracks[0].effects[0].style == "classic" and "predelay_ms" not in window.body.controls
    window.choose("Vocal Plate")
    assert view.model.tracks[0].effects[0].style == "plate" and window.body.models.buttons["plate"].isChecked()
    desk.window.undo()
    assert view.model.tracks[0].effects[0].style == "classic"
    view.insert_effect(("track", 0), 1, "compressor")
    view.plugin_windows[-1].body.follow(np.array([-7.0, 0, 0, 0]), np.zeros(0), RATE)
    assert view.plugin_windows[-1].body.meter.values == [-7.0]
    assert not desk.errors


def test_pre_fader_send_ignores_the_fader(tmp_path, desk):  # noqa: F811
    samples = desk.window.workstation.samples
    track = AudioTrack(name="Pad", clips=[constant(tmp_path, desk)], sends={"P": 0.5}, gain_db=-60)
    model = Arrangement(tracks=[track], groups={"P": GroupBus()})
    after = np.abs(render_mix(model, samples, ExportSettings())[RATE // 2])
    track.pre_sends = ["P"]
    before = np.abs(render_mix(model, samples, ExportSettings())[RATE // 2])
    assert before[0] > 100 * after[0]
    track.mute = True
    assert not render_mix(model, samples, ExportSettings()).any()
    view = desk.view
    track.mute = False
    view.set_model(model)
    desk.window.checkpoint()
    view.set_send(0, "B", 0.5, replaces="P")
    assert view.model.tracks[0].sends == {"B": 0.5} and view.model.tracks[0].pre_sends == ["B"]
    view.set_send(0, "B", None)
    assert not view.model.tracks[0].pre_sends and not desk.errors


@pytest.mark.parametrize("style", STYLES["reverb"])
def test_shared_hall_has_the_same_models(tmp_path, desk, style):  # noqa: F811
    track = AudioTrack(name="Pad", clips=[constant(tmp_path, desk)], reverb_send=1)
    model = Arrangement(tracks=[track], hall_style=style, reverb_time=0.5)
    data = render_mix(model, desk.window.workstation.samples, ExportSettings(tail_seconds=1))
    assert 1e-4 < np.abs(data[-RATE // 2:]).max() < 1


def test_region_effects_and_mix_sound_the_same(tmp_path, desk):  # noqa: F811
    samples, clip = desk.window.workstation.samples, constant(tmp_path, desk)
    effect = Effect(kind="vintage_eq", low_db=4, drive=0.5, mix=1)
    inside = Arrangement(tracks=[AudioTrack(name="A", clips=[clip.model_copy(update={"effects": [effect]})])])
    outside = Arrangement(tracks=[AudioTrack(name="A", clips=[clip], effects=[effect])])
    a, b = (render_mix(model, samples, ExportSettings()) for model in (inside, outside))
    np.testing.assert_allclose(a[:RATE], b[:RATE], atol=1e-4)
