import hashlib
import re
from io import BytesIO
from math import ceil
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile

import numpy as np
import soundfile as sf

from models.arrangement import MAX_ARRANGEMENT_SECONDS, MAX_SOURCE_FRAMES
from services.storage import atomic_write, default_sounds, replace_file, sounds_root

FORMATS = {"WAV", "WAVEX", "AIFF", "FLAC", "OGG", "MP3"}
AUDIO_SUFFIXES = (".wav", ".aif", ".aiff", ".flac", ".ogg", ".mp3")
AUDIO_FILTER = f"Audio ({' '.join(f'*{suffix}' for suffix in AUDIO_SUFFIXES)})"
AUDIO_MIDI_FILTER = f"Audio and MIDI ({' '.join(f'*{suffix}' for suffix in (*AUDIO_SUFFIXES, '.mid', '.midi'))})"
OVERVIEW_BLOCKS = 4000
MAX_BYTES = 64 * 1024 * 1024
MAX_SAMPLE_SECONDS = 30
MAX_ARRANGEMENT_BYTES = MAX_SOURCE_FRAMES * 8 + 1024 * 1024


def validate_format(handle, arrangement):
    if (handle.format not in FORMATS or handle.channels not in (1, 2)
            or not 8000 <= handle.samplerate <= 192000):
        raise ValueError("Use mono or stereo WAV, AIFF, FLAC, OGG or MP3 at 8–192 kHz.")
    limit = (min(MAX_SOURCE_FRAMES, handle.samplerate * MAX_ARRANGEMENT_SECONDS)
             if arrangement else handle.samplerate * MAX_SAMPLE_SECONDS)
    if not 0 < handle.frames <= limit:
        seconds = limit / handle.samplerate
        raise ValueError(f"Use a nonempty audio file up to {seconds:g} seconds at this sample rate.")


def validate_audio(data):
    if not len(data) or not np.isfinite(data).all() or np.max(np.abs(data)) > 16:
        raise ValueError("Sample contains invalid or out-of-range audio.")


def validate_arrangement_audio(handle):
    validate_format(handle, True)
    frames_read = 0
    for block in handle.blocks(blocksize=65536, dtype="float32", always_2d=True):
        validate_audio(block)
        frames_read += len(block)
    if handle.format == "MP3":
        limit = min(MAX_SOURCE_FRAMES, handle.samplerate * MAX_ARRANGEMENT_SECONDS)
        if not 0 < frames_read <= limit:
            seconds = limit / handle.samplerate
            raise ValueError(f"Use a nonempty audio file up to {seconds:g} seconds at this sample rate.")
    elif frames_read != handle.frames:
        raise ValueError("The audio file ended before its declared duration.")


def read_sample(source, arrangement=False):
    with sf.SoundFile(source) as handle:
        validate_format(handle, arrangement)
        data = handle.read(dtype="float32", always_2d=True)
        validate_audio(data)
        return data, handle.samplerate


class SampleLibrary:
    def __init__(self, directory):
        self.directory = directory

    def import_file(self, path: Path, name=None):
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("Sample file exceeds 64 MiB.")
        data = path.read_bytes()
        return self.import_bytes(data, name or path.stem)

    def import_bytes(self, data, name=None, *, arrangement=False):
        if arrangement:
            if len(data) > MAX_ARRANGEMENT_BYTES:
                raise ValueError("The audio file is too large for the arrangement.")
            with sf.SoundFile(BytesIO(data)) as audio:
                validate_arrangement_audio(audio)
        else:
            if len(data) > MAX_BYTES:
                raise ValueError("Sample file exceeds 64 MiB.")
            read_sample(BytesIO(data))
        sample_id = hashlib.sha256(data).hexdigest()
        target = self.directory / sample_id
        if not target.exists():
            atomic_write(target, data)
        if name:
            atomic_write(self.directory / f"{sample_id}.name", name.encode("utf-8"))
        return sample_id

    def import_arrangement_file(self, path, name=None):
        if path.stat().st_size > MAX_ARRANGEMENT_BYTES:
            raise ValueError("The audio file is too large for the arrangement.")
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=self.directory, delete=False) as staged, path.open("rb") as source:
                temporary = Path(staged.name)
                copyfileobj(source, staged, 1024 * 1024)
            with temporary.open("rb") as source:
                sample_id = hashlib.file_digest(source, "sha256").hexdigest()
            target = self.directory / sample_id
            with sf.SoundFile(temporary) as audio:
                validate_arrangement_audio(audio)
            if not target.exists():
                replace_file(temporary, target)
            atomic_write(self.directory / f"{sample_id}.name", (name or path.stem).encode("utf-8"))
            return sample_id
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def list_ids(self, arrangement=False):
        paths = (path for path in self.directory.glob("*")
                 if path.is_file() and re.fullmatch(r"[a-f0-9]{64}", path.name))
        if arrangement:
            return sorted(path.name for path in paths)
        sample_ids = []
        for path in paths:
            try:
                if sf.info(path).duration <= MAX_SAMPLE_SECONDS:
                    sample_ids.append(path.name)
            except (OSError, RuntimeError):
                continue
        return sorted(sample_ids)

    def label(self, sample_id):
        label = self.directory / f"{sample_id}.name"
        try:
            name = label.read_text(encoding="utf-8")
        except FileNotFoundError:
            name = "Imported sample"
        return f"{name}  ·  {sample_id}"

    def path_for(self, sample_id):
        for folder in (self.directory, sounds_root() / "samples", default_sounds() / "samples"):
            if (path := folder / sample_id).is_file():
                return path
        raise ValueError(f"Sample {sample_id} is missing. Import the original audio first.")

    def load(self, sample_id):
        return read_sample(self.path_for(sample_id))

    def load_arrangement(self, sample_id):
        return read_sample(self.path_for(sample_id), arrangement=True)

    def frames(self, sample_id):
        return sf.info(self.path_for(sample_id)).frames

    def read_blocks(self, sample_id, rate, first, last, consume):
        """Read only the requested range on the render worker, falling back for rate conversion or lossy codecs."""
        with sf.SoundFile(self.path_for(sample_id)) as audio:
            validate_format(audio, True)
            if (audio.samplerate != rate or audio.format in ("MP3", "OGG")
                    or not audio.seekable() or last > audio.frames):
                return False
            audio.seek(first)
            while first < last:
                block = audio.read(min(65536, last - first), dtype="float32", always_2d=True)
                validate_audio(block)
                consume(first, block)
                first += len(block)
            return True

    def arrangement_overview(self, sample_id):
        with sf.SoundFile(self.path_for(sample_id)) as audio:
            validate_format(audio, True)
            block_size = max(1, ceil(audio.frames / OVERVIEW_BLOCKS))
            batch_size = block_size * max(1, 262144 // block_size)
            peaks = []
            total_frames = 0
            for batch in audio.blocks(blocksize=batch_size, dtype="float32", always_2d=True):
                total_frames += len(batch)
                starts = np.arange(0, len(batch), block_size)
                lows = np.minimum.reduceat(batch, starts, axis=0).min(axis=1)
                highs = np.maximum.reduceat(batch, starts, axis=0).max(axis=1)
                peaks.append(np.column_stack((lows, highs)))
            if not peaks:
                raise ValueError("Sample contains no audio.")
            return total_frames / audio.samplerate, np.clip(np.concatenate(peaks), -1, 1)



