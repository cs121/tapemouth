from typing import Any, Literal

from models.layer import Model
from models.preset import GeneratorID, SoundSpecification


class Health(Model):
    status: Literal["ok"] = "ok"
    version: str


class GeneratorInfo(Model):
    generator_id: GeneratorID
    name: str


class GeneratorSchema(Model):
    defaults: SoundSpecification
    specification: dict[str, Any]
    parameters: dict[str, Any] | None = None


class SampleReference(Model):
    sample_id: str

