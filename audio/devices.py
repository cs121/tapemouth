"""Local audio preferences and the devices of this computer. Device names never enter a project."""

from typing import Literal

from pydantic import BaseModel, Field

from audio.engine_process import shared
from services.storage import atomic_write

SEPARATOR = " · "
# Drivers in the order in which the system default is tried: the first one works with the smallest buffers.
STANDARD = ("Windows Audio (Low Latency Mode)", "Windows Audio", "JACK", "ALSA", "CoreAudio")


class AudioSettings(BaseModel):
    output: str = Field("", max_length=1024)
    blocksize: Literal[0, 32, 64, 128, 256, 512, 1024, 2048] = 128
    offset: int = Field(0, ge=-48000, le=48000)
    first_output: int = Field(0, ge=0, le=254)  # left channel of the output pair
    hardware_input: str = Field("", max_length=1024)  # input that stays open, with all outputs, for hardware inserts

    @classmethod
    def load(cls, root):
        try:
            return cls.model_validate_json((root / "audio-settings.json").read_bytes())
        except (OSError, ValueError):
            return cls()

    def save(self, root):
        atomic_write(root / "audio-settings.json", self.model_dump_json(indent=2).encode())


def split_label(label):
    """Return (driver, name) of a device label."""
    name, _, driver = label.rpartition(SEPARATOR)
    return driver, name


def devices(kind):
    """Labels of the inputs or outputs, with the ones of the preferred driver first."""
    found = [entry for entry in shared().devices() if entry["input"] == (kind == "input")]
    return [f"{entry['name']}{SEPARATOR}{entry['driver']}" for entry in found]


def default_input():
    return next((f"{entry['name']}{SEPARATOR}{entry['driver']}" for entry in shared().devices()
                 if entry["input"] and entry["default"]), None)
