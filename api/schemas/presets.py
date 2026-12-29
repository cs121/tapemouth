from pydantic import Field

from models.layer import Layer, Model
from models.preset import ExportSettings, GeneratorID
from models.randomization import Randomization
from models.processing import Effect, EventMotion, Modulation
from models.elevenlabs import ElevenLabsSettings
from models.vault import VaultNote, VaultParameters


class PresetPatch(Model):
    name: str | None = None
    category: str | None = None
    generator_type: GeneratorID | None = None
    duration: float | None = None
    seed: int | None = None
    layers: list[Layer] | None = Field(None, max_length=16)
    elevenlabs: ElevenLabsSettings | None = None
    randomization: Randomization | None = None
    effects: list[Effect] | None = Field(None, max_length=8)
    modulation: Modulation | None = None
    event_motion: EventMotion | None = None
    vault_parameters: VaultParameters | None = None
    vault_notes: list[VaultNote] | None = Field(None, min_length=1, max_length=256)


class RenderOptions(Model):
    export_settings: ExportSettings = Field(default_factory=ExportSettings)


class VariationOptions(RenderOptions):
    count: int = Field(3, ge=1, le=50)
    variation: float = Field(0.5, ge=0, le=1)
    seed: int | None = Field(None, ge=0, lt=2**32)

