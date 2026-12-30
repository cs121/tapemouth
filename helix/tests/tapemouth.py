"""Optional integration check against the actual Tapemouth VST3 host."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from audio.engine_plugins import PluginRack, register
from audio.engine_process import binary, shared, shutdown
from audio.engine_session import render_mix
from audio.patches import PATCHES
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.preset import ExportSettings
from services.generation import Workstation


def check(directory):
    plugin = Path("build/helix/Helix_artefacts/Release/VST3/HELIX.vst3")
    samples = Workstation(directory / "library").samples
    spec, instrument = register(samples, plugin)
    assert instrument and spec.name == "HELIX"
    rack = PluginRack(samples, shared())
    try:
        loaded = rack.load(spec, "test", 48000, True)
        assert loaded.latency == 0
        assert len(loaded.names) >= 76
        spec.state = loaded.read_state()
        assert spec.state
        print(f"HELIX, {len(loaded.names)} host parameters, latency {loaded.latency}")
    finally:
        rack.close()

    notes = [MidiNote(pitch=n, start=1, length=1, velocity=100) for n in (48, 55, 62)]
    track = AudioTrack(name="HELIX", kind="instrument", instrument=PATCHES["Bass"][0][0],
                       plugin_instrument=spec, clips=[MidiClip(name="Chord", beats=4, notes=notes)])
    song = Arrangement(bpm=120, tracks=[track])
    settings = ExportSettings(sample_rate=48000)
    audio = render_mix(song, samples, settings)
    recalled = render_mix(Arrangement.model_validate_json(song.model_dump_json()), samples, settings)
    assert np.isfinite(audio).all() and not audio[:23998].any()
    assert np.max(np.abs(audio[24000:48000])) > 0.005
    np.testing.assert_array_equal(audio, recalled)
    print(f"Chord and project recall OK, peak {np.max(np.abs(audio)):.6f}")


if __name__ == "__main__":
    engine = Path(sys.argv[1]).resolve(strict=True) if len(sys.argv) > 1 else binary()
    with TemporaryDirectory() as folder, patch("audio.engine_process.binary", return_value=engine):
        try:
            check(Path(folder))
        finally:
            shutdown()
