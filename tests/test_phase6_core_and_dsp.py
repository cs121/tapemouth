"""Tests for lock-free kPatch updates, 64-track update_controls latency, and DSP upgrades."""

from time import perf_counter

import numpy as np
import pytest
import soundfile as sf

from audio.engine_playback import ProjectSound
from audio.engine_process import EngineProcess
from audio.preview_manager import PreviewManager
from models.arrangement import Arrangement, AudioClip, AudioTrack
from models.instrument import Instrument
from models.preset import ExportSettings
from models.processing import Effect, default_bands
from services.generation import Workstation


def _make_tone(path, freq=440.0, peak=0.4, seconds=0.5, rate=48000):
    t = np.arange(round(rate * seconds)) / rate
    wave = (peak * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    stereo = np.column_stack([wave, wave])
    sf.write(path, stereo, rate, subtype="FLOAT")
    return stereo


def test_kpatch_strip_gain_and_insert_params_match_full_sync(tmp_path):
    rate = 48000
    ws = Workstation(tmp_path / "ws")
    source = tmp_path / "tone.wav"
    _make_tone(source, freq=1000.0, peak=0.5, seconds=1.0, rate=rate)
    sample_id = ws.samples.import_bytes(source.read_bytes(), "tone", arrangement=True)
    clip = AudioClip(sample_id=sample_id, name="tone", beat=0.0, duration=1.0)
    track = AudioTrack(
        name="T1",
        uid="a" * 32,
        clips=[clip],
        gain_db=0.0,
        effects=[Effect(kind="gain", makeup_db=0.0, mix=1.0), Effect(kind="compressor", threshold=-6.0, ratio=4.0, mix=1.0)],
    )
    model = Arrangement(tracks=[track])
    settings = ExportSettings(sample_rate=rate, tail_seconds=0.0)
    preview = PreviewManager()
    sound = ProjectSound(ws.samples, preview)
    try:
        session = sound.sync(model, settings)
        session.process.open_device("Manual", "", rate, 256)
        session.play(0)
        # Warm up baseline
        baseline = session.process.advance(2048)
        base_rms = float(np.sqrt(np.mean(baseline[1024:] ** 2)))
        assert base_rms > 0.2

        # Patch fader down by -12 dB and insert Gain by -6 dB (= -18 dB total) via fast path
        patched_track = track.model_copy(update={
            "gain_db": -12.0,
            "effects": [Effect(kind="gain", makeup_db=-6.0, mix=1.0), Effect(kind="compressor", threshold=-6.0, ratio=4.0, mix=1.0)],
        })
        patched_model = model.model_copy(update={"tracks": [patched_track]})
        assert sound.update_controls(patched_model) is True
        after_patch = session.process.advance(4096)
        patch_rms = float(np.sqrt(np.mean(after_patch[2048:] ** 2)))

        # Full sync should match patched RMS closely
        sound.sync(patched_model, settings)
        after_sync = session.process.advance(4096)
        sync_rms = float(np.sqrt(np.mean(after_sync[2048:] ** 2)))
        assert patch_rms == pytest.approx(sync_rms, rel=0.08)
        assert patch_rms < base_rms * 0.2

        # Subsequent full sync with gain_db=0 cleanly overrides prior live patch
        sound.sync(model, settings)
        restored = session.process.advance(4096)
        restored_rms = float(np.sqrt(np.mean(restored[2048:] ** 2)))
        assert restored_rms == pytest.approx(base_rms, rel=0.08)
    finally:
        sound.close()


def test_update_controls_64_track_fast_path_under_10ms(tmp_path):
    rate = 48000
    ws = Workstation(tmp_path / "ws")
    tracks = []
    for i in range(64):
        tracks.append(AudioTrack(
            name=f"Synth {i + 1}",
            uid=f"{i + 1:032x}",
            kind="instrument",
            instrument=Instrument(kind="synth"),
            effects=[Effect(kind="compressor", threshold=-18.0, ratio=4.0, mix=1.0),
                     Effect(kind="channel_eq", bands=default_bands(), mix=1.0)],
        ))
    model = Arrangement(tracks=tracks)
    settings = ExportSettings(sample_rate=rate, tail_seconds=0.0)
    sound = ProjectSound(ws.samples, PreviewManager())
    try:
        sound.sync(model, settings)
        # Move one track fader and one compressor threshold
        t0 = model.tracks[0].model_copy(update={
            "gain_db": -6.0,
            "effects": [Effect(kind="compressor", threshold=-24.0, ratio=4.0, mix=1.0),
                        model.tracks[0].effects[1]],
        })
        moved = model.model_copy(update={"tracks": [t0, *model.tracks[1:]]})
        # Warm once to populate patch state after any initial sync
        assert sound.update_controls(moved) is True
        t0_b = t0.model_copy(update={"gain_db": -3.0})
        moved_b = model.model_copy(update={"tracks": [t0_b, *model.tracks[1:]]})
        start = perf_counter()
        assert sound.update_controls(moved_b) is True
        elapsed_ms = (perf_counter() - start) * 1000.0
        print(f"\n64-track kPatch update_controls latency: {elapsed_ms:.2f} ms")
        assert elapsed_ms < 10.0, f"update_controls took {elapsed_ms:.2f} ms (expected < 10 ms)"
    finally:
        sound.close()


def test_true_peak_limiter_bounds_intersample_peaks():
    from audio.effects import apply_effects
    from audio.engine_effects import LIMITER, latency
    from scipy.signal import resample_poly

    rate = 48000
    # fs/4 sine shifted by pi/4 produces inter-sample peaks ~sqrt(2) (~+3 dB) above sample peaks
    n = np.arange(rate // 2)
    wave = 0.99 * np.sin(2 * np.pi * (rate / 4.0) * n / rate + np.pi / 4.0)
    data = np.column_stack([wave, wave]).astype(np.float32)

    ceiling_db = -1.0
    ceiling_lin = 10 ** (ceiling_db / 20.0)
    out = apply_effects(data, [Effect(kind="limiter", makeup_db=3.0, threshold=ceiling_db, release_ms=60, mix=1.0, true_peak=True)],
                        rate, np.random.default_rng(0))
    upsampled = resample_poly(out[rate // 8:], 4, 1, axis=0)
    assert float(np.max(np.abs(upsampled))) <= ceiling_lin * 1.03
    assert latency(LIMITER, rate, 4) == latency(LIMITER, rate, 1) + 20


def test_dynamic_channel_eq_attenuates_loud_signal_only():
    from audio.effects import apply_effects

    rate = 48000
    t = np.arange(rate // 2) / rate
    loud = np.column_stack([0.6 * np.sin(2 * np.pi * 1000 * t)] * 2).astype(np.float32)
    quiet = np.column_stack([0.02 * np.sin(2 * np.pi * 1000 * t)] * 2).astype(np.float32)

    bands = default_bands()
    bands[4] = bands[4].model_copy(update={"frequency": 1000.0, "gain_db": 0.0, "q": 2.0, "dynamic_db": -12.0, "threshold": -20.0})
    eq_dyn = [Effect(kind="channel_eq", bands=bands, mix=1.0)]
    bands_static = default_bands()
    eq_static = [Effect(kind="channel_eq", bands=bands_static, mix=1.0)]

    out_loud = apply_effects(loud, eq_dyn, rate, np.random.default_rng(0))
    out_quiet = apply_effects(quiet, eq_dyn, rate, np.random.default_rng(0))
    out_static = apply_effects(loud, eq_static, rate, np.random.default_rng(0))

    loud_rms = float(np.sqrt(np.mean(out_loud[rate // 4:] ** 2)))
    in_loud_rms = float(np.sqrt(np.mean(loud[rate // 4:] ** 2)))
    quiet_rms = float(np.sqrt(np.mean(out_quiet[rate // 4:] ** 2)))
    in_quiet_rms = float(np.sqrt(np.mean(quiet[rate // 4:] ** 2)))
    static_rms = float(np.sqrt(np.mean(out_static[rate // 4:] ** 2)))

    assert loud_rms < in_loud_rms * 0.6  # clearly attenuated when above threshold
    assert quiet_rms == pytest.approx(in_quiet_rms, rel=0.05)  # untouched below threshold
    assert static_rms == pytest.approx(in_loud_rms, rel=0.02)  # dynamic_db=0 matches bypass


def test_amp_cab_ir_convolves_and_falls_back(tmp_path):
    from audio.effects import apply_effects

    rate = 48000
    ws = Workstation(tmp_path / "ws")
    # Create a distinctive delayed-impulse cab IR (should delay energy visibly vs built-in box)
    ir = np.zeros((2048, 2), dtype=np.float32)
    ir[500, :] = 0.8
    ir_path = tmp_path / "cab.wav"
    sf.write(ir_path, ir, rate, subtype="FLOAT")
    ir_id = ws.samples.import_bytes(ir_path.read_bytes(), "cab.wav")

    imp = np.zeros((4096, 2), dtype=np.float32)
    imp[100, :] = 0.5
    with_ir = apply_effects(imp, [Effect(kind="amp", amount=0.2, speaker=True, ir_sample_id=ir_id, mix=1.0)],
                            rate, np.random.default_rng(0), samples=ws.samples)
    builtin = apply_effects(imp, [Effect(kind="amp", amount=0.2, speaker=True, ir_sample_id="", mix=1.0)],
                            rate, np.random.default_rng(0), samples=ws.samples)
    assert np.argmax(np.abs(with_ir[:, 0])) > np.argmax(np.abs(builtin[:, 0])) + 200
    assert np.isfinite(with_ir).all()


def test_stem_model_select_providers_priority_and_fallback():
    from audio.stem_model import select_providers

    assert select_providers(["CPUExecutionProvider"]) == ["CPUExecutionProvider"]
    assert select_providers(["CPUExecutionProvider", "DmlExecutionProvider"]) == [
        "DmlExecutionProvider", "CPUExecutionProvider"
    ]
    assert select_providers(["CoreMLExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"]) == [
        "CUDAExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider"
    ]
    assert select_providers([]) == ["CPUExecutionProvider"]


@pytest.mark.parametrize("speed", [0.5, 2.0])
def test_realtime_cpp_ola_stretch_preserves_pitch(tmp_path, speed):
    from audio.engine_effects import identity
    from audio.engine_graph import ChannelSpec, EngineMix, EventList, synth_values
    from audio.engine_session import EngineSession
    from audio.stream_cache import cache_for
    from models.musical_time import MusicalTime

    rate = 48000
    ws = Workstation(tmp_path / "ws")
    freq = 440.0
    src_frames = rate * 2
    t = np.arange(src_frames) / rate
    stereo = np.column_stack([0.4 * np.sin(2 * np.pi * freq * t)] * 2).astype(np.float32)

    events = EventList(cache_for(ws.samples))
    audio_idx, frames = events.number(("ola_test", speed), lambda _: stereo)
    out_frames = int(round(frames / speed))
    out_frames = min(out_frames, rate)
    events.add(0, out_frames, audio=audio_idx, left=1.0, right=1.0, rate=speed, source_frames=frames, stretch_mode=1)
    ev = events.finish(rate)

    track = ChannelSpec(identity("ola"), ev, synth=synth_values(None), routes=[[0, 0, 1.0, False]])
    output = ChannelSpec(identity("output"), synth=synth_values(None))
    mix = EngineMix(rate, out_frames, MusicalTime().clock, [track], [output], [0], {}, 0, (), {})

    session = EngineSession(ws.samples, rate)
    try:
        session.playing = True
        session.update(mix)
        rendered = session.render()
        # Measure dominant frequency in steady-state middle segment
        seg = rendered[rate // 4:min(len(rendered), rate // 4 + 16384), 0]
        windowed = seg * np.hanning(len(seg))
        spec = np.abs(np.fft.rfft(windowed))
        freqs = np.fft.rfftfreq(len(seg), 1.0 / rate)
        peak_hz = float(freqs[np.argmax(spec)])
        assert peak_hz == pytest.approx(freq, abs=15.0)
    finally:
        session.close()


