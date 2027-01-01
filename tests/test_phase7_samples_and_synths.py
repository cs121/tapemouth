"""Phase 7 verification: ElevenLabs sampled patches, VST3 sources, 4 acoustic wavetables, and upgraded synths."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import gui.audio_settings as audio_settings
import services.sound_library as library
from audio.engine_session import render_mix
from audio.patches import PATCHES, Patch
from audio.samples.sample_loader import SampleLibrary
from audio.wavetables import LEVELS, VERSION, table
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.instrument import WAVETABLES, Instrument
from models.preset import ExportSettings
from services.storage import sounds_root

RATE = 48000
NEW_TABLES = ("Bowed String", "Brass Bell", "Woodwind Reed", "Electric Piano")
SAMPLED_NAMES = (
    "Synth Clean Electric", "Synth Crunch Guitar", "Synth Lead Guitar", "Synth Palm Mute",
    "Synth Twelve String", "Synth Slide Guitar", "Synth Ukulele", "Synth Banjo",
    "808 Sub", "Trap Glide 808", "Synth String Bass", "Round Finger Bass",
    "Picked Bass", "Muted Bass", "Slap Machine", "Metal Bass", "Analog Bass", "Reese Bass",
    "Warm Pad", "Synth Choir", "Evolving Spectrum", "Glass Pad", "Cold Void", "Tape Memory",
)
VST_SOURCES = (
    "euclidean-drone/Bowed Cello Texture A2.wav",
    "euclidean-drone/Cathedral Glass Drone A2.wav",
    "vault-resonance/Cavern Brass Call.wav",
    "vault-resonance/Glass Chime Call.wav",
    "vault-resonance/Stone Hall IR.wav",
    "material-resonator/Struck Bronze Bell.wav",
    "material-resonator/Struck Ceramic Bowl.wav",
    "slice-sampler/Acoustic Breakbeat 120bpm.wav",
    "slice-sampler/Percussion Groove 120bpm.wav",
)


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
    pdir = sounds_root() / "patches"
    if all((pdir / f"{name}.json").is_file() for name in SAMPLED_NAMES):
        for name in SAMPLED_NAMES:
            cat = seen[name]
            matches = [inst for inst, _ in available[cat] if inst.patch == name]
            assert len(matches) == 1 and matches[0].kind == "sampler"


def test_sampled_patches_and_vst_sources_are_valid_and_within_budget():
    root = sounds_root()
    pdir = root / "patches"
    vdir = root / "vst-sources"
    if not (pdir / "Warm Pad.json").is_file():
        pytest.skip("ElevenLabs sound packs are not installed in this environment.")

    manifest = json.loads((root / "elevenlabs-raw" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["total_header_credits"] <= 2500

    for rel in VST_SOURCES:
        path = vdir / rel
        assert path.is_file(), f"Missing VST source {rel}"
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        assert sr == RATE and data.shape[1] == 2 and len(data) >= int(0.4 * RATE)
        assert np.isfinite(data).all()
        peak = float(np.max(np.abs(data)))
        assert 0.5 <= peak <= 0.99, f"Unexpected peak {peak} for {rel}"

    samples = SampleLibrary(root / "samples")
    for name in SAMPLED_NAMES:
        patch = Patch.model_validate_json((pdir / f"{name}.json").read_bytes())
        assert patch.instrument.kind == "sampler"
        assert patch.instrument.sample_map is not None
        assert "ElevenLabs" in patch.instrument.sample_map.credit
        zone = patch.instrument.sample_map.zones[0]
        data, sr = sf.read(samples.path_for(zone.sample_id), dtype="float32", always_2d=True)
        assert sr == RATE and np.isfinite(data).all() and len(data) >= int(0.4 * RATE)
        assert 0.5 <= float(np.max(np.abs(data))) <= 0.99


def test_upgraded_synth_patches_render_cleanly(tmp_path):
    samples = SampleLibrary(tmp_path / "samples")
    checks = [
        ("Strings", "Synth Ensemble", 60),
        ("Strings", "Synth Solo Violin", 67),
        ("Strings", "Synth Solo Cello", 48),
        ("Winds & Brass", "Synth Clarinet", 60),
        ("Winds & Brass", "Synth Oboe", 64),
        ("Winds & Brass", "Synth Saxophone", 60),
        ("Winds & Brass", "Synth Trumpet", 64),
        ("Winds & Brass", "Synth French Horns", 55),
        ("Keys", "Synth E-Piano", 60),
        ("Keys", "Tine Piano", 60),
        ("Keys", "Reed Piano", 60),
        ("Lead", "Synth Brass", 60),
        ("Pad", "Synth Strings", 55),
    ]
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
