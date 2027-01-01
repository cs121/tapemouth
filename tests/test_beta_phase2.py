"""Phase 2 beta readiness tests: sub-block VST3 automation, MIDI-out hook, shortcuts, and crash auto-bypass."""

import struct

import numpy as np
import pytest
from PySide6.QtWidgets import QMessageBox

import audio.engine_process as ep
from audio.engine_plugins import register
from audio.engine_session import render_mix
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.instrument import Instrument
from models.preset import ExportSettings
from models.processing import Effect, ParameterPoint
from test_plugins import BUILT
from test_tracks_workspace import desk, instrument_track  # noqa: F401


def test_subblock_vst3_automation_is_smooth(desk):  # noqa: F811
    """Automated VST3 gain/parameter sweep updates smoothly at sub-block (32-sample) resolution."""
    view, samples = desk.view, desk.window.workstation.samples
    gain_spec, _ = register(samples, BUILT["gain"])
    tone_spec, _ = register(samples, BUILT["tone"])
    # Fast linear ramp from 0.0 -> 1.0 over 0.25 beats (0.125 s = 6000 samples @ 48 kHz)
    gain_spec.parameter_automation = {"gain": [ParameterPoint(beat=0.0, value=0.0), ParameterPoint(beat=0.25, value=1.0)]}
    # Discover exact parameter ID by loading once through Test Gain's known parameter name ("Level")
    from audio.engine_plugins import PluginRack
    from audio.engine_process import EngineProcess
    proc = EngineProcess(quiet=True)
    try:
        rack = PluginRack(samples, proc)
        loaded = rack.load(gain_spec, ("probe",), 48000, False)
        level_id = next(c["id"] for c in loaded.controls if "level" in c["name"].lower())
        rack.close()
    finally:
        proc.close()

    from models.processing import PluginControl
    effect = Effect(
        kind="external",
        mix=1.0,
        plugin=gain_spec.model_copy(update={
            "controls": {level_id: PluginControl(name="Level", value=0.0)},
            "parameter_automation": {},
        }),
        parameter_automation={level_id: [ParameterPoint(beat=0.0, value=0.0), ParameterPoint(beat=0.25, value=1.0)]},
    )
    track = instrument_track(
        plugin_instrument=tone_spec,
        effects=[effect],
        clips=[MidiClip(name="Ramp", beats=1.0, notes=[MidiNote(pitch=60, start=0.0, length=1.0, velocity=127)])],
    )
    out = render_mix(Arrangement(bpm=120, tracks=[track]), samples, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    seg = np.abs(out[:6000, 0])
    # Measure RMS in 32-sample sub-blocks; ramp must progress inside a single 128-sample quantum.
    sub_rms = np.array([seg[i:i + 32].mean() for i in range(1024, 1024 + 128, 32)])
    assert np.all(np.diff(sub_rms) >= 0) and sub_rms[-1] > sub_rms[0], (
        f"Expected sub-block progression inside 128-sample block, got {sub_rms}"
    )


def test_shortcut_forwarding_codes_dispatch(desk, monkeypatch):  # noqa: F811
    """Status-6 shortcut messages from VST3 editor windows dispatch Play/Record/Cycle/Undo/Redo/Save."""
    view = desk.view
    calls = []
    monkeypatch.setattr(view.window, "toggle_play", lambda: calls.append("play"))
    monkeypatch.setattr(view, "record", lambda: calls.append("record"))
    monkeypatch.setattr(view, "toggle_cycle", lambda: calls.append("cycle"))
    monkeypatch.setattr(view.window, "undo", lambda: calls.append("undo"))
    monkeypatch.setattr(view.window, "redo", lambda: calls.append("redo"))
    monkeypatch.setattr(view.window, "save_project", lambda: calls.append("save"))

    proc = ep.shared()
    proc.shortcuts.clear()
    proc.transport_toggles = 0
    for code in (0, 1, 2, 3, 4, 5):
        proc.shortcuts.append(code)
    view.tick()
    assert calls == ["play", "record", "cycle", "undo", "redo", "save"]
    assert ep.plugin_shortcuts() == []


def test_engine_crash_auto_bypasses_culprit_and_keeps_state(desk, monkeypatch):  # noqa: F811
    """When the engine crashes inside a plug-in, all instances are bypassed immediately while keeping state."""
    view, samples = desk.view, desk.window.workstation.samples
    spec, _ = register(samples, BUILT["gain"])
    spec.state = "QUJDREVGRw=="
    track = AudioTrack(name="Vocal", effects=[Effect(kind="external", mix=1.0, plugin=spec)])
    view.set_model(Arrangement(tracks=[track]))

    monkeypatch.setattr("gui.arrangement_view.culprit", lambda s, c: (spec.plugin_id, str(BUILT["gain"])))
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No)

    view.engine_crashed((99, str(BUILT["gain"])))
    assert view.model.tracks[0].effects[0].enabled is False
    assert view.model.tracks[0].effects[0].plugin.state == "QUJDREVGRw=="
    assert "bypassed after crash" in view.window.statusBar().currentMessage().lower()
