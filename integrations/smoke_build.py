"""Smoke-test the frozen desktop and its loopback API: python -m integrations.smoke_build dist/Tapemouth/Tapemouth[.exe]"""

import argparse
from io import BytesIO
from struct import pack_into
import wave
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import Request, urlopen

import numpy as np

from app.config import VERSION


def call(base, route, payload=None):
    request = Request(base + route)
    if payload is not None:
        request.add_header("Content-Type", "application/json")
        request.data = json.dumps(payload).encode()
    with urlopen(request, timeout=2) as response:
        return json.load(response)


def render(base, payload):
    job = call(base, "/generations", payload)
    deadline = monotonic() + 20
    while monotonic() < deadline:
        job = call(base, f"/jobs/{job['job_id']}")
        if job["status"] in ("completed", "failed", "cancelled"):
            break
        sleep(0.1)
    assert job["status"] == "completed", job
    return call(base, f"/assets/{job['asset_ids'][0]}")


@contextmanager
def frozen_api(path, env, flags, base):
    with subprocess.Popen([str(path), "--api"], env=env, creationflags=flags,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as server:
        try:
            deadline = monotonic() + 90
            while monotonic() < deadline and server.poll() is None:
                try:
                    health = call(base, "/health")
                except URLError:
                    sleep(0.2)
                else:
                    assert health == {"status": "ok", "version": VERSION}, health
                    break
            else:
                error = server.stderr.read().decode(errors="backslashreplace") if server.poll() is not None else ""
                raise RuntimeError(f"Frozen API failed to start. {error}")
            yield
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=15)


def check_instruments(root, folder):
    """Every instrument and effect that comes with the program loads from the package and sounds."""
    from audio import engine_process, sound_instruments
    from audio.engine_session import render_mix
    from audio.patches import PATCHES
    from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
    from models.preset import ExportSettings
    from models.processing import Effect
    from services.generation import Workstation

    engine = root / "native" / ("aether-engine.exe" if os.name == "nt" else "aether-engine")
    engine_process.binary = lambda: engine
    sound_instruments.instrument_folder = lambda: root / "VST3"
    workstation = Workstation(Path(folder) / "instruments")
    names = sound_instruments.INSTRUMENTS
    effects = [name for group in sound_instruments.SOUND_EFFECTS.values() for name in group]
    assert {path.stem for path in (root / "VST3").glob("*.vst3")} == {*names.values(), *effects}

    def sounds(name, **track):
        clip = MidiClip(name=name, beats=8, notes=[MidiNote(pitch=45, start=0, length=6, velocity=110)])
        song = Arrangement(tracks=[AudioTrack(name=name, kind="instrument", instrument=PATCHES["Bass"][0][0], clips=[clip], **track)])
        audio = render_mix(song, workstation.samples, ExportSettings(sample_rate=48000))
        peak = float(np.abs(audio).max())
        assert np.isfinite(audio).all() and peak > 0.001, f"{name} is silent"
        print(f"{name} loaded from the package, peak {peak:.3f}")

    try:
        for key, name in names.items():
            sounds(name, plugin_instrument=sound_instruments.sound_instrument(workstation, key))
        for name in effects:
            sounds(name, effects=[Effect(kind="external", mix=1, plugin=sound_instruments.sound_effect(workstation, name))])
    finally:
        engine_process.shutdown()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    path = parser.parse_args().executable.resolve(strict=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with TemporaryDirectory(prefix="aetherforge-build-") as directory:
        env = os.environ | {"AETHERFORGE_DATA": directory, "QT_QPA_PLATFORM": "offscreen"}
        desktop = subprocess.run([str(path), "--check-desktop"], env=env, capture_output=True,
                                 timeout=90, creationflags=flags)
        if desktop.returncode:
            raise RuntimeError(desktop.stderr.decode(errors="backslashreplace"))
        print("Frozen desktop opened and rendered the starting preset.")
        check_instruments(path.parent / "_internal", directory)
        base = "http://127.0.0.1:8765/api/v1"
        try:
            call(base, "/health")
        except URLError:
            pass
        else:
            raise RuntimeError("Stop the existing local API before testing the frozen server.")
        with frozen_api(path, env, flags, base):
            cloud = call(base, "/generators/elevenlabs/schema")
            assert cloud["defaults"]["generator_type"] == "elevenlabs"
            assert cloud["defaults"]["layers"] == []
            assert cloud["defaults"]["elevenlabs"]["model_id"] == "eleven_text_to_sound_v3"
            schema = call(base, "/generators/sword-swing/schema")
            sample_fields = schema["specification"]["$defs"]["SampleLayer"]["properties"]
            assert {"stretch", "sample_pool"} <= set(sample_fields)
            assert "event_motion" in schema["specification"]["properties"]
            assert {"weight", "grit", "drive"} <= set(schema["parameters"]["properties"])
            layer_names = {layer["name"] for layer in schema["defaults"]["layers"]}
            assert {"Low sweeping air", "Bright blade swish"} <= layer_names
            response = BytesIO()
            impulse = bytearray(2400 * 2)
            pack_into("<h", impulse, 0, 16384)
            pack_into("<h", impulse, 480 * 2, 8192)
            with wave.open(response, "wb") as wav:
                wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
                wav.writeframes(impulse)
            request = Request(base + "/samples", response.getvalue(),
                              {"Content-Type": "application/octet-stream"})
            with urlopen(request, timeout=2) as result:
                sample_id = json.load(result)["sample_id"]
            spec = schema["defaults"]
            spec["effects"].append({"kind": "convolution", "ir_sample_id": sample_id,
                                    "room_part": "early", "time": 0.03})
            asset = render(base, {"specification": spec, "export_settings": {"godot": True}})
            assert Path(asset["file_path"]).read_bytes().startswith(b"RIFF")
            payload = {"generator": "fm", "export_settings": {"bit_depth": 32, "tail_seconds": 0.2}}
            first = render(base, payload)
            assert abs(first["duration"] - 1.05) < 0.0001
            sleep(1.05)
            assert render(base, payload)["checksum"] == first["checksum"]
            jobs = call(base, "/jobs")
            print("Frozen REST API exported Godot PCM and deterministic float WAVs.")

        with frozen_api(path, env, flags, base):
            for job in jobs:
                assert call(base, f"/jobs/{job['job_id']}") == job
            print("Frozen REST API retained completed jobs after restart.")


if __name__ == "__main__":
    main()







