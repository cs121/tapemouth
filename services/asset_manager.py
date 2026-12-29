import hashlib
from uuid import uuid4

from app.config import VERSION
from audio.renderer import export_wav
from integrations.godot.export import asset_path
from models.asset import AudioAsset
from services.storage import atomic_write


class AssetManager:
    def __init__(self, directory, exports):
        self.directory = directory
        self.exports = exports

    def save(self, preset, data, settings, target=None):
        asset_id = uuid4()
        path = self.exports / f"{asset_id}.wav"
        if settings.godot:
            settings = settings.model_copy(update={"bit_depth": 16, "metadata": True})
            path = asset_path(self.exports / "godot", preset, asset_id)
            if target:
                target = asset_path(target, preset, asset_id)
        elif target and target.is_dir():
            target = target / f"{asset_id}.wav"
        wav = export_wav(path, data, settings, seed=preset.seed)
        asset = AudioAsset(asset_id=asset_id, preset_id=preset.preset_id,
                           file_path=str(path.resolve()), duration=len(data) / settings.sample_rate,
                           sample_rate=settings.sample_rate, channels=settings.channels,
                           bit_depth=settings.bit_depth, checksum=hashlib.sha256(wav).hexdigest(),
                           engine_version=VERSION, export_settings=settings)
        if settings.metadata:
            if settings.godot:
                import json

                metadata = json.dumps({"asset": asset.model_dump(mode="json") | {"file_path": path.name},
                                       "preset": preset.model_dump(mode="json")}, indent=2).encode()
            else:
                metadata = preset.model_dump_json(indent=2).encode()
            atomic_write(path.with_suffix(".preset.json"), metadata)
            if target:
                atomic_write(target.with_suffix(".preset.json"), metadata)
        if target:
            atomic_write(target, wav)
        atomic_write(self.directory / f"{asset_id}.json", asset.model_dump_json(indent=2).encode())
        return asset

    def get(self, asset_id):
        return AudioAsset.model_validate_json((self.directory / f"{asset_id}.json").read_bytes())

    def list(self):
        return [AudioAsset.model_validate_json(path.read_bytes())
                for path in sorted(self.directory.glob("*.json"))]



