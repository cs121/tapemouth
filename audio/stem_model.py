"""Takes a finished mix apart with a trained model: drums, bass, voice, guitar, keys and everything else.

The model runs in a process of its own. It needs a gigabyte of memory and all the time it gets, which must not
disturb the playback, and the user can stop it at any moment.
"""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep
import urllib.request

import numpy as np

from services.storage import replace_file, sounds_root

PAGE = "https://huggingface.co/adowu/htdemucs-6s-onnx"
ADDRESS = f"{PAGE}/resolve/d83893853e32af79f4ddc8d97d7e513eb5058d14/htdemucs_6s_fp16weights.onnx"
CHECKSUM, SIZE = "7ce55792e2231c93fbf92de95f5fd5b3a5e6c89f7db690dfd693e8f1dce56869", 136428532
CREDIT = ("Demucs by Alexandre Défossez and Meta, ONNX version by adowu. The code is under the MIT licence. According to its author "
          "the licence of the trained model is unclear and probably excludes commercial use.")
PARTS = ("Drums", "Bass", "Other", "Voice", "Guitar", "Piano")  # in the order of the model
STEMS = ("Drums", "Bass", "Voice", "Guitar", "Piano", "Other")  # in the order of the tracks
RATE = 44100
SEGMENT = 343980  # frames the model was trained on, 7.8 seconds
OVERLAP = SEGMENT // 4
THREADS = 8  # more of them wait for each other


def model_file():
    return sounds_root() / "models" / "htdemucs_6s.onnx"


def installed():
    return model_file().is_file() and model_file().stat().st_size == SIZE


def install(progress=lambda share: None, cancelled=lambda: False, address=ADDRESS):
    """Download the model. It only gets its name when the checksum is right."""
    target = model_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    part, digest, done = target.with_suffix(".part"), hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "Tapemouth"}), timeout=60) as answer, open(part, "wb") as file:
            while data := answer.read(1 << 18):
                if cancelled():
                    raise ValueError("Download cancelled.")
                file.write(data)
                digest.update(data)
                done += len(data)
                if done > SIZE:
                    break
                progress(done / SIZE)
        if done != SIZE or digest.hexdigest() != CHECKSUM:
            raise ValueError("The downloaded model does not match its checksum.")
        replace_file(part, target)
    finally:
        part.unlink(missing_ok=True)


def resampled(data, rate, target):
    if rate == target:
        return data
    from scipy.signal import resample_poly
    shared = np.gcd(rate, target)
    return resample_poly(data, target // shared, rate // shared, axis=0).astype(np.float32)


def apart(data, run, progress=lambda share: None):
    """The parts [part, frame, channel] of a stereo recording at the model's rate. `run` takes and returns [.., channel, frame]."""
    frames, stride = len(data), SEGMENT - OVERLAP
    middle, spread = data.mean(), max(float(data.mean(axis=1).std()), 1e-5)  # the loudness the model was trained on
    ramp = np.minimum(1, (np.arange(SEGMENT) + 0.5) / OVERLAP).astype(np.float32)
    window = np.minimum(ramp, ramp[::-1])[None, :, None]
    parts, weight = np.zeros((len(PARTS), frames, 2), np.float32), np.zeros((1, frames, 1), np.float32)
    starts = range(0, max(1, frames - OVERLAP), stride)
    for number, start in enumerate(starts, 1):
        piece = data[start:start + SEGMENT]
        held = np.zeros((SEGMENT, 2), np.float32)
        held[:len(piece)] = (piece - middle) / spread
        found = run(held.T[None])[0].transpose(0, 2, 1)
        parts[:, start:start + len(piece)] += (found * spread * window)[:, :len(piece)]
        weight[:, start:start + len(piece)] += window[:, :len(piece)]
        progress(number / len(starts))
    parts /= weight
    return parts


def select_providers(available):
    """Choose the best available ONNX Runtime execution provider, falling back to CPU."""
    preferred = ("CUDAExecutionProvider", "DmlExecutionProvider", "CoreMLExecutionProvider", "CPUExecutionProvider")
    chosen = [provider for provider in preferred if provider in available]
    return chosen or ["CPUExecutionProvider"]


def work(folder):
    """The other process: read mix.npy, write one file for every stem and print how far it is."""
    folder = Path(folder)
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = min(THREADS, max(1, (os.cpu_count() or 2) - 1))
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # waiting threads leave the processor to others
    options.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_DISABLE_ALL  # takes five gigabytes and gains nothing
    options.enable_cpu_mem_arena = False  # would keep four more
    model_path = (folder / "model.txt").read_text(encoding="utf-8")
    available = onnxruntime.get_available_providers() if hasattr(onnxruntime, "get_available_providers") else ()
    providers = select_providers(available)
    try:
        session = onnxruntime.InferenceSession(model_path, options, providers=providers)
    except Exception:
        if providers == ["CPUExecutionProvider"]:
            raise
        session = onnxruntime.InferenceSession(model_path, options, providers=["CPUExecutionProvider"])
    rate = int((folder / "rate.txt").read_text())
    mix = np.load(folder / "mix.npy")
    parts = apart(resampled(mix, rate, RATE), lambda x: session.run(["stems"], {"mix": x})[0], lambda share: print(f"{share:.4f}", flush=True))
    rest = mix.copy()  # what no other part claims, so that all of them add up to the original
    for name, part in zip(PARTS, parts):
        if name != "Other":
            part = resampled(part, RATE, rate)[:len(mix)]
            part = np.pad(part, ((0, len(mix) - len(part)), (0, 0)))
            rest -= part
            np.save(folder / f"{name}.npy", part)
    np.save(folder / "Other.npy", rest)


def separate(data, rate, model=None, progress=lambda share: None, cancelled=lambda: False):
    """Yield (name, recording [frame, channel]) for every stem. Raises ValueError when it is stopped or fails."""
    data = np.asarray(data, np.float32)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    with TemporaryDirectory(prefix="tapemouth-stems-") as name:
        folder = Path(name)
        np.save(folder / "mix.npy", data)
        (folder / "rate.txt").write_text(str(rate))
        (folder / "model.txt").write_text(str(model or model_file()), encoding="utf-8")
        program = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve().parents[1] / "main.py")]
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0
        with open(folder / "errors.txt", "w+b") as errors, subprocess.Popen(
                [*program, "--stems", name], stdout=subprocess.PIPE, stderr=errors, stdin=subprocess.DEVNULL, text=True, creationflags=flags) as worker:
            def watch():
                while worker.poll() is None:
                    if cancelled():
                        worker.kill()
                    sleep(0.1)

            Thread(target=watch, daemon=True).start()
            for line in worker.stdout:  # ends when the last process that writes to it is gone
                try:
                    progress(float(line))
                except ValueError:
                    pass  # a library has its say
            if cancelled():
                raise ValueError("Separation stopped.")
            if worker.wait():
                errors.seek(0)
                reason = errors.read().decode(errors="replace").strip().splitlines()
                raise ValueError(f"The separation failed. {reason[-1][:300] if reason else f'Code {worker.returncode:#x}'}")
        for stem in STEMS:
            yield stem, np.load(folder / f"{stem}.npy")
