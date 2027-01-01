import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(data)
        replace_file(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def replace_file(temp, path):
    for attempt in range(5):
        try:
            os.replace(temp, path)
            return
        except PermissionError as exc:
            # Antivirus or another Windows reader can hold the destination briefly.
            if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 4:
                raise
            sleep(0.02 * 2 ** attempt)


def default_sounds():
    """Recordings that come with the program. The folder is read only, and a build without them has none."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "default-sounds"


def sounds_root():
    """Installed kits, shared by every library of this computer."""
    if "AETHERFORGE_SOUNDS" in os.environ:
        return Path(os.environ["AETHERFORGE_SOUNDS"])
    if getattr(sys, "frozen", False):
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "AetherForgeAudio" / "sounds"
    return Path(__file__).resolve().parents[1] / "sounds"
