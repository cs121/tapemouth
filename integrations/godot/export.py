import re
import unicodedata


def slug(value):
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", value).strip("_")[:55] or "sound"


def asset_path(root, preset, asset_id):
    category = "sfx_" + slug(preset.category)
    filename = f"af_{slug(preset.name)}_{asset_id.hex}.wav"
    return root / category / filename
