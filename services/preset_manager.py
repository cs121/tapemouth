from uuid import uuid4

from app.config import VERSION
from models.preset import Preset, PresetMetadata
from services.storage import atomic_write


class PresetManager:
    def __init__(self, directory):
        self.directory = directory

    def save(self, sound, parent=None, request=None):
        metadata = parent.metadata.model_dump() if parent else {}
        parameters = parent.parameters if parent else {}
        if request:
            metadata.update({key: getattr(request, key) for key in ("sound_type", "style", "description")
                             if getattr(request, key)})
            parameters = request.parameters or parameters
        metadata["engine_version"] = VERSION
        sample_ids = {sample_id for layer in sound.layers
                      if layer.kind in ("sample", "granular", "euclidean_drone", "ambient_calls")
                      for sample_id in [layer.sample_id, *layer.sample_pool] if sample_id}
        chains = [sound.effects, *(layer.effects for layer in sound.layers)]
        sample_ids.update(effect.ir_sample_id for chain in chains for effect in chain
                          if effect.kind == "convolution")
        preset = Preset(
            **sound.model_dump(),
            preset_id=uuid4(),
            parameters=parameters,
            sample_references=sorted(sample_ids),
            metadata=PresetMetadata.model_validate(metadata),
            parent_id=parent.preset_id if parent else None,
            preset_version=parent.preset_version + 1 if parent else 1,
        )
        atomic_write(self.directory / f"{preset.preset_id}.json", preset.model_dump_json(indent=2).encode())
        return preset

    def get(self, preset_id):
        return Preset.model_validate_json((self.directory / f"{preset_id}.json").read_bytes())

    def list(self):
        return [Preset.model_validate_json(path.read_bytes())
                for path in sorted(self.directory.glob("*.json"))]

