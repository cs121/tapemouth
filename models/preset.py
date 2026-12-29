from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from models.layer import Layer, Model
from models.randomization import Randomization
from models.processing import Effect, EventMotion, Modulation
from models.elevenlabs import ElevenLabsSettings
from models.vault import MAX_VAULT_SECONDS, VaultNote, VaultParameters

GeneratorID = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,79}$")]
GENERATOR_DURATION_LIMITS = {"vault-resonance": MAX_VAULT_SECONDS, "euclidean-drone": 30, "elevenlabs": 30}


class SoundSpecification(Model):
    name: str = Field("Untitled", min_length=1, max_length=100)
    category: str = Field("Sound design", min_length=1, max_length=80)
    generator_type: GeneratorID = "hybrid"
    duration: float = Field(0.85, ge=0.05, le=MAX_VAULT_SECONDS)
    layers: list[Layer] = Field(max_length=16)
    elevenlabs: ElevenLabsSettings = Field(default_factory=ElevenLabsSettings)
    seed: int = Field(0, ge=0, lt=2**32)
    randomization: Randomization = Field(default_factory=Randomization)
    effects: list[Effect] = Field(default_factory=list, max_length=8)
    modulation: Modulation = Field(default_factory=Modulation)
    event_motion: EventMotion = Field(default_factory=EventMotion)
    vault_parameters: VaultParameters | None = None
    vault_notes: list[VaultNote] | None = Field(None, min_length=1, max_length=256)
    recipe_parameters: dict[str, float] = Field(default_factory=dict, max_length=32)

    @property
    def duration_limit(self):
        return GENERATOR_DURATION_LIMITS.get(self.generator_type, 10)

    @model_validator(mode="after")
    def check_randomization(self):
        if self.vault_notes is not None:
            if self.generator_type != "vault-resonance":
                raise ValueError("Vault notes require the Vault Resonance generator.")
            end = max(note.start + note.duration for note in self.vault_notes)
            if end > self.duration + 1e-8:
                raise ValueError("All notes must end within the sound duration.")
        if self.generator_type == "elevenlabs":
            if not 0.5 <= self.duration <= self.duration_limit or self.layers:
                raise ValueError("ElevenLabs requires 0.5–30 seconds and an empty layer rack.")
            if not self.elevenlabs.prompt.strip():
                raise ValueError("Enter an ElevenLabs prompt.")
        else:
            limit = self.duration_limit
            if not self.layers or self.duration > limit:
                raise ValueError(f"Local synthesis requires 1–16 layers and at most {limit} seconds.")
        seen = set()
        for rule in self.randomization.rules:
            if rule.path in seen:
                raise ValueError(f"Duplicate randomization rule: {rule.path}")
            seen.add(rule.path)
            parts = rule.path.split(".")
            model = self
            if len(parts) > 1:
                index = int(parts[1])
                if index >= len(self.layers):
                    raise ValueError(f"Randomization layer does not exist: {rule.path}")
                model = self.layers[index]
                for part in parts[2:-1]:
                    model = getattr(model, part, None)
            field = parts[-1]
            value = getattr(model, field, None)
            if type(value) not in (int, float) or field in {"seed", "start", "end"}:
                raise ValueError(f"Randomization requires a numeric parameter: {rule.path}")
            schema = type(model).model_json_schema()["properties"][field]
            if (rule.minimum < schema.get("minimum", float("-inf"))
                    or rule.maximum > schema.get("maximum", float("inf"))
                    or rule.minimum <= schema.get("exclusiveMinimum", float("-inf"))
                    or rule.maximum >= schema.get("exclusiveMaximum", float("inf"))):
                raise ValueError(f"Randomization bounds exceed the parameter range: {rule.path}")
        return self


class PresetMetadata(Model):
    sound_type: str = Field("", max_length=100)
    style: str = Field("", max_length=100)
    description: str = Field("", max_length=2000)
    engine_version: str | None = None


class Preset(SoundSpecification):
    schema_version: Literal[1] = 1
    preset_id: UUID = Field(default_factory=uuid4)
    preset_version: int = Field(1, ge=1)
    parent_id: UUID | None = None
    parameters: dict[str, float] = Field(default_factory=dict, description="Original generator recipe parameters")
    sample_references: list[str] = Field(default_factory=list)
    metadata: PresetMetadata = Field(default_factory=PresetMetadata)

    def specification(self):
        return SoundSpecification.model_validate(self.model_dump(include=set(SoundSpecification.model_fields)))


class ExportSettings(Model):
    sample_rate: Literal[44100, 48000, 96000] = 48000
    bit_depth: Literal[16, 24, 32] = 24
    channels: Literal[1, 2] = 2
    normalize: bool = False
    metadata: bool = False
    fade_in: float = Field(0, ge=0, le=5, description="Master fade-in in seconds")
    fade_out: float = Field(0, ge=0, le=5, description="Master fade-out in seconds")
    dither: bool = Field(False, description="Seeded triangular dither for integer PCM export")
    lufs: bool = Field(False, description="Enable optional integrated LUFS normalization")
    lufs_target: float = Field(-18, ge=-36, le=-8)
    tail_seconds: float = Field(0, ge=0, le=5, description="Additional time for filter and effect decay")
    godot: bool = Field(False, description="Use categorized PCM 16-bit game assets and JSON sidecars")

    @model_validator(mode="after")
    def check_normalization(self):
        if self.normalize and self.lufs:
            raise ValueError("Select one normalization mode.")
        return self


class GenerationRequest(Model):
    generator: GeneratorID = "hybrid"
    sound_type: str = Field("", max_length=100)
    count: int = Field(1, ge=1, le=50)
    style: str = Field("", max_length=100)
    description: str = Field("", max_length=2000)
    variation: float = Field(0, ge=0, le=1)
    seed: int | None = Field(None, ge=0, lt=2**32)
    specification: SoundSpecification | None = None
    parameters: dict[str, float] = Field(default_factory=dict, max_length=32)
    vault_notes: list[VaultNote] | None = Field(None, min_length=1, max_length=256)
    export_settings: ExportSettings = Field(default_factory=ExportSettings)


def with_vault_notes(sound, notes):
    release = (sound.vault_parameters or VaultParameters()).release
    end = max(note.start + note.duration for note in notes)
    duration = min(MAX_VAULT_SECONDS, max(sound.duration, end + release))
    return SoundSpecification.model_validate(sound.model_dump() | {"duration": duration, "vault_notes": notes})







