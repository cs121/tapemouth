"""Four acoustic wavetables and the patches built on them."""

from pathlib import Path

import numpy as np
import pytest

import gui.audio_settings as audio_settings
import services.sound_library as library
from audio.engine_session import render_mix
from audio.patches import PATCHES
from audio.samples.sample_loader import SampleLibrary
from audio.wavetables import LEVELS, VERSION, table
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.instrument import WAVETABLES, Instrument
from models.preset import ExportSettings

RATE = 48000
NEW_TABLES = ("Bowed String", "Brass Bell", "Woodwind Reed", "Electric Piano")


def _render_patch(instrument, effects, samples, note=60, length=2.0):
    clip = MidiClip(name="Check", beats=length + 1.0, notes=[MidiNote(pitch=note, start=0, length=length, velocity=100)])
    track = AudioTrack(name="T", kind="instrument", instrument=instrument, effects=effects, clips=[clip])
    return np.array(render_mix(Arrangement(tracks=[track]), samples, ExportSettings(sample_rate=RATE, tail_seconds=0.5)))


def test_new_acoustic_wavetables_are_normalized_and_versioned():
    assert VERSION >= 2
    for name in NEW_TABLES:
        assert name in WAVETABLES
        levels = table(name)
        assert levels.shape[0] == LEVELS and np.isfinite(levels).all()
        assert np.abs(levels.mean(axis=2)).max() < 1e-3
        assert np.allclose(np.sqrt((levels[0] ** 2).mean(axis=1)), 0.45, atol=0.2)


def test_available_patches_replaces_synth_entries_without_duplicates():
    available = library.available_patches()
    seen = {}
    for category, items in available.items():
        for inst, _ in items:
            assert inst.patch not in seen, f"Duplicate patch {inst.patch} in {seen[inst.patch]} and {category}"
            seen[inst.patch] = category


def test_upgraded_synth_patches_render_cleanly(tmp_path):
    samples = SampleLibrary(tmp_path / "samples")
    checks = [("Strings", "Tape Strings", 60), ("Lead", "Synth Brass", 60), ("Pad", "Synth Strings", 55)]
    by_name = {inst.patch: (inst, fx) for items in PATCHES.values() for inst, fx in items}
    for _, name, note in checks:
        inst, fx = by_name[name]
        audio = _render_patch(inst, fx, samples, note=note, length=1.0)
        assert np.isfinite(audio).all(), name
        peak = float(np.max(np.abs(audio)))
        assert 0.02 < peak < 0.99, f"{name}: peak={peak:.4f}"


def test_configure_audio_has_no_output_id_call():
    source = Path(audio_settings.__file__).read_text(encoding="utf-8")
    assert "output_id" not in source
