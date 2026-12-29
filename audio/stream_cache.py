"""Audio prepared for the engine: stereo float files at the project's sample rate that are read while they play."""

from hashlib import blake2b
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, gettempdir
from threading import Lock

import numpy as np

from services.storage import replace_file

FRAME = 8  # bytes
MAX_BYTES = 20 * 1024 ** 3


class StreamCache:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.lengths = {}
        self.lock = Lock()

    def file(self, key, render):
        """Return (path, frames). `render` returns the audio, or writes blocks to the function it receives."""
        name = blake2b(repr(key).encode(), digest_size=20).hexdigest()
        path = self.directory / name[:2] / f"{name}.f32"
        frames = self.lengths.get(name)
        if frames is not None:
            return str(path), frames
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, delete=False) as staged:
                temporary = Path(staged.name)
                try:
                    def write(block):
                        staged.write(as_stereo(block).tobytes())

                    audio = render(write)
                    if audio is not None:
                        write(audio)
                except BaseException:
                    staged.close()
                    temporary.unlink(missing_ok=True)
                    raise
            try:
                replace_file(temporary, path)
            except PermissionError:  # the engine already reads the same audio
                temporary.unlink(missing_ok=True)
                if not path.is_file():
                    raise
        frames = path.stat().st_size // FRAME
        with self.lock:
            self.lengths[name] = frames
        return str(path), frames

    def prune(self, limit=MAX_BYTES):
        """Remove what was not used for the longest time. Only called before anything plays."""
        files = sorted(((path.stat(), path) for path in self.directory.glob("*/*.f32")),
                       key=lambda item: item[0].st_atime, reverse=True)
        total = 0
        for stat, path in files:
            total += stat.st_size
            if total > limit:
                path.unlink(missing_ok=True)


def as_stereo(audio):
    data = np.asarray(audio, dtype=np.float32)
    if data.ndim == 1:
        data = data[:, None]
    return np.ascontiguousarray(np.repeat(data, 2, axis=1) if data.shape[1] == 1 else data[:, :2])


_caches = {}


def cache_for(samples):
    """The cache next to a sample library. Rendering without a library uses the temporary folder."""
    folder = samples.directory.parent if samples is not None else Path(gettempdir()) / f"aetherforge-{os.getpid()}"
    return _caches.setdefault(folder, StreamCache(folder / "stream-cache"))
