"""Phase 1 beta readiness tests: lock-free binding, 64-bit summing, kPatch sends, streaming export, lean undo."""

from time import perf_counter

import numpy as np
import pytest
import soundfile as sf

from audio.engine_playback import ProjectSound
from audio.engine_process import EngineProcess
from audio.engine_session import EngineSession, render_mix, render_to_file
from audio.preview_manager import PreviewManager
from services.generation import Workstation
from models.arrangement import (
    MAX_AUTOMATION_POINTS, MAX_CLIPS, MAX_NOTES, Arrangement, AudioClip, AudioTrack, GroupBus, MidiClip, MidiNote,
)
from models.instrument import Instrument
from models.preset import ExportSettings
from models.processing import Effect, ExternalPlugin
from test_tracks_workspace import desk  # noqa: F401


def _write_tone(path, freq=440.0, seconds=1.0, rate=48000, amp=0.25):
    t = np.arange(int(rate * seconds), dtype=np.float32) / rate
    sig = (amp * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)
    sf.write(path, np.column_stack((sig, sig)), rate, subtype="FLOAT")
    return path


def test_raised_arrangement_limits():
    assert MAX_NOTES >= 65536
    assert MAX_AUTOMATION_POINTS >= 16384
    assert MAX_CLIPS >= 1024


def test_lock_free_binding_swap_and_no_silent_drops(tmp_path):
    ws = Workstation(tmp_path / "ws")
    wav = _write_tone(tmp_path / "tone.wav", 440.0, 2.0, amp=0.4)
    sample_id = ws.samples.import_arrangement_file(wav, "Tone")
    duration, _ = ws.samples.arrangement_overview(sample_id)
    arr = Arrangement(bpm=120, tracks=[AudioTrack(name="T1", clips=[AudioClip(name="C1", sample_id=sample_id, duration=duration)])])
    settings = ExportSettings(sample_rate=48000, tail_seconds=0.0)
    process = EngineProcess(quiet=True)
    try:
        process.open_device("Manual", rate=48000, buffer=128)
        sound = ProjectSound(ws.samples, PreviewManager())
        sound.session = EngineSession(ws.samples, 48000, process)
        from audio.engine_graph import Compiler
        from audio.engine_plugins import PluginRack
        sound.compiler = Compiler(ws.samples, 48000, PluginRack(ws.samples, process))
        sound.sync(arr, settings)
        sound.session.play(0)
        out1 = process.advance(4096)
        assert np.abs(out1).max() > 0.1
        # Switch bindings via attach/halt/re-attach without drops
        sound.session.halt()
        silent = process.advance(1024)
        assert np.abs(silent).max() < 1e-6
        sound.session.play(4096)
        out2 = process.advance(4096)
        assert np.abs(out2).max() > 0.1
        sound.close()
    finally:
        process.close()


def test_64bit_double_summing_headroom(tmp_path):
    """Very large opposite-phase tracks cancel cleanly without float32 cancellation floor loss."""
    ws = Workstation(tmp_path / "ws")
    t = np.arange(4800, dtype=np.float32) / 48000.0
    loud = (0.9 * np.sin(2.0 * np.pi * 1000.0 * t)).astype(np.float32)
    quiet = (1e-4 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    p_pos = tmp_path / "pos.wav"
    p_neg = tmp_path / "neg.wav"
    p_q = tmp_path / "quiet.wav"
    sf.write(p_pos, np.column_stack((loud, loud)), 48000, subtype="FLOAT")
    sf.write(p_neg, np.column_stack((-loud, -loud)), 48000, subtype="FLOAT")
    sf.write(p_q, np.column_stack((quiet, quiet)), 48000, subtype="FLOAT")
    id_pos = ws.samples.import_arrangement_file(p_pos, "Pos")
    id_neg = ws.samples.import_arrangement_file(p_neg, "Neg")
    id_q = ws.samples.import_arrangement_file(p_q, "Quiet")
    arr = Arrangement(bpm=120, tracks=[
        AudioTrack(name="Pos", gain_db=12.0, clips=[AudioClip(name="Pos", sample_id=id_pos, duration=0.1)]),
        AudioTrack(name="Neg", gain_db=12.0, clips=[AudioClip(name="Neg", sample_id=id_neg, duration=0.1)]),
        AudioTrack(name="Quiet", clips=[AudioClip(name="Q", sample_id=id_q, duration=0.1)]),
    ])
    out = render_mix(arr, ws.samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    err = np.abs(out[:4800, 0] - quiet).max()
    assert err < 1e-6, f"Summing cancellation error too high: {err}"


def test_kpatch_send_level_fast_path(tmp_path):
    ws = Workstation(tmp_path / "ws")
    notes = [MidiNote(pitch=60, start=0.0, length=2.0, velocity=100)]
    model = Arrangement(
        bpm=120,
        tracks=[AudioTrack(
            name="Synth", uid="0" * 31 + "1", kind="instrument",
            instrument=Instrument(kind="synth"),
            sends={"A": 0.5},
            clips=[MidiClip(name="C", beats=4.0, notes=notes)],
        )],
        groups={"A": GroupBus(name="FX Bus")},
    )
    settings = ExportSettings(sample_rate=48000, tail_seconds=0.0)
    sound = ProjectSound(ws.samples, PreviewManager())
    try:
        sound.sync(model, settings)
        before_version = sound.session.sent
        updated_t = model.tracks[0].model_copy(update={"sends": {"A": 0.8}})
        updated = model.model_copy(update={"tracks": [updated_t]})
        start = perf_counter()
        assert sound.update_controls(updated) is True
        elapsed_ms = (perf_counter() - start) * 1000.0
        # Must NOT rebuild graph (session.sent stays unchanged!)
        assert sound.session.sent == before_version
        assert elapsed_ms < 20.0
    finally:
        sound.close()


@pytest.mark.parametrize("suffix,channels,normalize", [
    (".wav", 2, False),
    (".wav", 2, True),
    (".wav", 1, True),
    (".flac", 2, True),
    (".mp3", 2, False),
    (".ogg", 2, False),
])
def test_streaming_export_formats(tmp_path, suffix, channels, normalize):
    ws = Workstation(tmp_path / "ws")
    wav = _write_tone(tmp_path / "src.wav", 330.0, 1.0, amp=0.5)
    sample_id = ws.samples.import_arrangement_file(wav, "Src")
    arr = Arrangement(bpm=120, tracks=[AudioTrack(name="T", clips=[AudioClip(name="C", sample_id=sample_id, duration=1.0)])])
    out_path = tmp_path / f"out{suffix}"
    settings = ExportSettings(sample_rate=48000, bit_depth=24, channels=channels, normalize=normalize, tail_seconds=0.0)
    frames = render_to_file(arr, ws.samples, settings, out_path, bounds=(0.0, 1.0))
    assert out_path.is_file() and out_path.stat().st_size > 1000
    assert frames > 20000
    info = sf.info(out_path)
    assert info.channels == channels
    data, _ = sf.read(out_path, always_2d=True)
    peak = float(np.max(np.abs(data)))
    assert peak > 0.1
    if normalize and suffix in (".wav", ".flac"):
        assert peak == pytest.approx(10 ** (-1 / 20), abs=0.03)


def test_undo_deduplicates_vst3_states_and_unchanged_tracks(desk):  # noqa: F811
    view, window = desk.view, desk.window
    big_state = "QUJD" * 50000  # 200 KB base64 state string
    spec = ExternalPlugin(plugin_id="a" * 32, name="BigSynth", state=big_state)
    tracks = [
        AudioTrack(name="T0", kind="instrument", instrument=Instrument(kind="synth"), plugin_instrument=spec),
        AudioTrack(name="T1", kind="audio"),
    ]
    view.set_model(Arrangement(tracks=tracks))
    window.checkpoint()
    # Make 10 edits on T1 only; T0 and its big VST3 state should share references across snapshots.
    for i in range(10):
        view.model.tracks[1].gain_db = -float(i + 1)
        window.checkpoint()
    states = [entry[0].arrangement.tracks[0].plugin_instrument.state for entry in window.history[-10:]]
    assert all(s is states[0] for s in states), "Identical VST3 state strings should be interned"
    tracks_0 = [entry[0].arrangement.tracks[0] for entry in window.history[-10:]]
    assert all(t is tracks_0[0] for t in tracks_0), "Unchanged tracks should share snapshot instances"
    # Undo must still restore T1 accurately without mutating history.
    window.undo()
    assert view.model.tracks[1].gain_db == -9.0
    window.redo()
    assert view.model.tracks[1].gain_db == -10.0
