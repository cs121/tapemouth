import os
from pathlib import Path

# The visible name. Data folder, file types and environment variables keep their old names.
APP_NAME = "Tapemouth"
VERSION = "2.4.0-beta.1"


def data_root() -> Path:
    default = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    return Path(os.environ.get("AETHERFORGE_DATA", default / "AetherForgeAudio")).resolve()




