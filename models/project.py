from typing import Literal

from pydantic import Field

from models.arrangement import Arrangement
from models.layer import Model
from models.preset import ExportSettings, SoundSpecification


class Project(Model):
    schema_version: Literal[1, 2] = 2
    sound: SoundSpecification
    export_settings: ExportSettings = Field(default_factory=ExportSettings)
    arrangement: Arrangement = Field(default_factory=Arrangement)
