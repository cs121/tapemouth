"""Phase 3 beta readiness tests: bus-to-bus routing, automation curves, pre-gain/phase/mono,
low-latency mode, track freeze, MIDI CC 0-127 + CC 64 sustain, real-time WSOLA, clip gain, ripple, and bus stems."""

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from audio.engine_graph import Compiler
from audio.engine_session import render_mix
from audio.midi_file import read_midi, write_midi
from models.arrangement import (
    Arrangement, AudioClip, AudioTrack, ControlPoint, GroupBus, MidiClip, MidiNote, VolumePoint,
)
from models.instrument import Instrument
from models.preset import ExportSettings
from models.processing import Effect, ParameterPoint
from services.generation import Workstation
from test_tracks_workspace import desk, instrument_track  # noqa: F401


def _write_tone(path, freq=440.0, seconds=1.0, rate=48000, amp=0.3, stereo_diff=False):
    t = np.arange(int(rate * seconds), dtype=np.float32) / rate
    l = (amp * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)
    r = (amp * np.sin(2.0 * np.pi * (freq * 1.5 if stereo_diff else freq) * t)).astype(np.float32)
    sf.write(path, np.column_stack((l, r)), rate, subtype="FLOAT")
    return path


def test_bus_to_bus_routing_and_cycle_rejection(tmp_path):
    ws = Workstation(tmp_path / "ws")
    wav = _write_tone(tmp_path / "src.wav", 440.0, 0.5, amp=0.4)
    sid = ws.samples.import_arrangement_file(wav, "Src")

    # Cycle detection: A -> B -> A must fail validation
    with pytest.raises(ValidationError):
        Arrangement(groups={
            "A": GroupBus(output_bus="B"),
            "B": GroupBus(output_bus="A"),
        })

    # Arbitrary order: Track -> Bus B (-6 dB) -> Bus A (-6 dB) -> Stereo Out
    arr = Arrangement(
        bpm=120,
        tracks=[AudioTrack(name="T1", group="B", clips=[AudioClip(name="C1", sample_id=sid, duration=0.5)])],
        groups={
            "A": GroupBus(gain_db=-6.0),
            "B": GroupBus(gain_db=-6.0, output_bus="A"),
        },
    )
    out = render_mix(arr, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    # Original amp 0.4 attenuated by -12 dB (~0.2512) => ~0.1005
    peak = float(np.max(np.abs(out[:24000, 0])))
    assert peak == pytest.approx(0.4 * 10 ** (-12 / 20), rel=0.05)


def test_bus_master_send_automation_and_curve_shapes(tmp_path):
    ws = Workstation(tmp_path / "ws")
    wav = _write_tone(tmp_path / "src.wav", 330.0, 2.0, amp=0.5)
    sid = ws.samples.import_arrangement_file(wav, "Src")
    # Bus A volume ramps with step shape: -60 dB at beat 0, 0 dB at beat 2
    arr = Arrangement(
        bpm=120,
        tracks=[AudioTrack(name="T1", group="A", clips=[AudioClip(name="C", sample_id=sid, duration=2.0)])],
        groups={"A": GroupBus(volume=[VolumePoint(beat=0.0, gain_db=-60.0, step=True), VolumePoint(beat=2.0, gain_db=0.0)])},
    )
    out = render_mix(arr, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    # Beat 0..1.9 is held at -60 dB (step!), beat 2.1..3.9 is 0 dB
    first_rms = float(np.sqrt(np.mean(out[:24000, 0] ** 2)))
    second_rms = float(np.sqrt(np.mean(out[50000:74000, 0] ** 2)))
    assert first_rms < 0.01
    assert second_rms > 0.25

    # Send automation: dry track muted? No, route track into send_automation bus B only.
    arr_send = Arrangement(
        bpm=120,
        tracks=[AudioTrack(
            name="T1",
            group="A",
            send_automation={"B": [ParameterPoint(beat=0.0, value=0.0), ParameterPoint(beat=2.0, value=1.0)]},
            clips=[AudioClip(name="C", sample_id=sid, duration=2.0)],
        )],
        groups={"A": GroupBus(mute=True), "B": GroupBus(gain_db=0.0)},
    )
    out_send = render_mix(arr_send, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    assert float(np.max(np.abs(out_send[:2000, 0]))) < float(np.max(np.abs(out_send[50000:74000, 0]))) * 0.15


def test_pre_gain_phase_invert_and_master_mono(tmp_path):
    ws = Workstation(tmp_path / "ws")
    wav = _write_tone(tmp_path / "stereo.wav", 440.0, 0.5, amp=0.4, stereo_diff=True)
    sid = ws.samples.import_arrangement_file(wav, "Stereo")

    base = Arrangement(bpm=120, tracks=[AudioTrack(name="T", clips=[AudioClip(name="C", sample_id=sid, duration=0.5)])])
    inv = Arrangement(bpm=120, tracks=[AudioTrack(name="T", phase_invert=True, input_gain_db=6.0,
                                                  clips=[AudioClip(name="C", sample_id=sid, duration=0.5)])])
    out_base = render_mix(base, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    out_inv = render_mix(inv, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    scale = 10 ** (6.0 / 20.0)
    np.testing.assert_allclose(out_inv[:10000], -out_base[:10000] * scale, atol=1e-4)

    # Master mono sums L and R identically
    mono_arr = base.model_copy(update={"mono_master": True})
    out_mono = render_mix(mono_arr, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    assert np.max(np.abs(out_mono[:, 0] - out_mono[:, 1])) < 1e-6


def test_low_latency_mode_bypasses_high_latency_inserts(tmp_path):
    ws = Workstation(tmp_path / "ws")
    arr = Arrangement(
        bpm=120,
        tracks=[AudioTrack(name="T", kind="instrument", instrument=Instrument(kind="synth"),
                           effects=[Effect(kind="limiter", true_peak=True)])],
    )
    compiler = Compiler(ws.samples, 48000)
    normal = compiler.compile(arr, ExportSettings(sample_rate=48000))
    low_lat = compiler.compile(arr, ExportSettings(sample_rate=48000), low_latency_samples=5)
    assert len(normal.tracks[0].effects) == 1
    assert len(low_lat.tracks[0].effects) == 0


def test_low_latency_mode_keeps_the_side_chain_of_the_next_insert(tmp_path):
    ws = Workstation(tmp_path / "ws")
    late = Effect(kind="limiter", true_peak=True)
    kick = AudioTrack(uid="a" * 32, name="Kick", kind="instrument", instrument=Instrument(kind="synth"))
    bass = AudioTrack(uid="b" * 32, name="Bass", kind="instrument", instrument=Instrument(kind="synth"), group="A",
                      effects=[late, Effect(kind="compressor", sidechain=kick.uid)])
    arr = Arrangement(bpm=120, tracks=[kick, bass],
                      groups={"A": GroupBus(effects=[late, Effect(kind="compressor", sidechain=kick.uid)])})
    compiler = Compiler(ws.samples, 48000)
    for limit, count in ((0, 2), (100, 1), (0, 2)):
        mix = compiler.compile(arr, ExportSettings(sample_rate=48000), low_latency_samples=limit)
        for channel in (mix.tracks[1], mix.buses[0]):
            assert len(channel.effects) == count and channel.effects[-1].key == 0
            assert all(effect.key == -1 for effect in channel.effects[:-1])


def test_track_freeze_plays_audio_and_skips_instrument_and_effects(tmp_path):
    ws = Workstation(tmp_path / "ws")
    wav = _write_tone(tmp_path / "frozen.wav", 523.25, 0.5, amp=0.35)
    frozen_id = ws.samples.import_arrangement_file(wav, "Frozen")
    arr = Arrangement(
        bpm=120,
        tracks=[AudioTrack(
            name="Synth",
            kind="instrument",
            instrument=Instrument(kind="synth"),
            effects=[Effect(kind="limiter", true_peak=True)],
            frozen=True,
            frozen_sample_id=frozen_id,
            clips=[MidiClip(name="M", beats=2.0, notes=[MidiNote(pitch=60, start=0.0, length=1.0, velocity=100)])],
        )],
    )
    mix = Compiler(ws.samples, 48000).compile(arr, ExportSettings(sample_rate=48000))
    assert mix.tracks[0].source == 0  # audio playback, not synth/plugin
    assert len(mix.tracks[0].effects) == 0
    out = render_mix(arr, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    assert float(np.max(np.abs(out[:10000, 0]))) > 0.25


def test_midi_cc_lanes_and_native_cc64_sustain(tmp_path):
    ws = Workstation(tmp_path / "ws")
    clip = MidiClip(
        name="Piano",
        beats=4.0,
        notes=[MidiNote(pitch=60, start=0.0, length=0.5, velocity=100)],
        cc={64: [ControlPoint(beat=0.0, value=1.0), ControlPoint(beat=2.5, value=0.0)],
            74: [ControlPoint(beat=0.0, value=0.2), ControlPoint(beat=2.0, value=0.9)]},
    )
    arr = Arrangement(bpm=120, tracks=[AudioTrack(
        name="Keys", kind="instrument",
        instrument=Instrument(kind="synth", attack=0.005, decay=0.1, sustain=0.8, release=0.05),
        clips=[clip],
    )])
    # Round-trip MIDI file keeps CC 64 and CC 74
    song = read_midi(write_midi(arr))
    curves = song.parts[0].curves()
    assert 64 in curves["cc"] and 74 in curves["cc"]

    # Sustain pedal extends note past beat 0.5 (0.25s) until beat 2.5 (1.25s)
    out = render_mix(arr, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=1.0))
    sustained_rms = float(np.sqrt(np.mean(out[int(0.8 * 48000):int(1.0 * 48000), 0] ** 2)))
    released_rms = float(np.sqrt(np.mean(out[int(1.6 * 48000):int(1.8 * 48000), 0] ** 2)))
    assert sustained_rms > 0.02
    assert released_rms < sustained_rms * 0.1


def test_realtime_wsola_stretch_and_clip_gain(tmp_path):
    ws = Workstation(tmp_path / "ws")
    wav = _write_tone(tmp_path / "src.wav", 440.0, 1.0, amp=0.4)
    sid = ws.samples.import_arrangement_file(wav, "Src")

    # Real-time WSOLA (stretch_mode=1) when follow_bpm != project bpm with polyphonic algorithm
    arr_stretch = Arrangement(
        bpm=150,
        tracks=[AudioTrack(name="T", clips=[
            AudioClip(name="Stretched", sample_id=sid, duration=1.0, algorithm="polyphonic", follow_bpm=120.0),
        ])],
    )
    out_stretch = render_mix(arr_stretch, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    assert out_stretch.shape[0] > 30000 and float(np.max(np.abs(out_stretch))) > 0.1

    # Clip-gain envelope modulates region level
    arr_gain = Arrangement(
        bpm=120,
        tracks=[AudioTrack(name="T", clips=[
            AudioClip(name="Env", sample_id=sid, duration=1.0,
                      gain_points=[VolumePoint(beat=0.0, gain_db=-24.0), VolumePoint(beat=2.0, gain_db=0.0)]),
        ])],
    )
    out_gain = render_mix(arr_gain, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    early_rms = float(np.sqrt(np.mean(out_gain[:4800, 0] ** 2)))
    late_rms = float(np.sqrt(np.mean(out_gain[38000:43000, 0] ** 2)))
    assert late_rms > early_rms * 4.0


def test_ripple_edit_track_and_all(desk):  # noqa: F811
    view = desk.view
    c0 = MidiClip(name="A", beat=0.0, beats=4.0)
    c1 = MidiClip(name="B", beat=4.0, beats=4.0)
    c2 = MidiClip(name="C", beat=4.0, beats=4.0)
    view.set_model(Arrangement(tracks=[
        AudioTrack(name="T0", kind="instrument", instrument=Instrument(kind="synth"), clips=[c0, c1]),
        AudioTrack(name="T1", kind="instrument", instrument=Instrument(kind="synth"), clips=[c2]),
    ]))
    view.set_ripple_mode("track")
    view.select(0, 0)
    view.remove_clip()
    assert view.model.tracks[0].clips[0].beat == pytest.approx(0.0)
    assert view.model.tracks[1].clips[0].beat == pytest.approx(4.0)

    view.set_ripple_mode("all")
    view.select(0, 0)
    view.remove_clip()
    assert view.model.tracks[1].clips[0].beat == pytest.approx(0.0)
