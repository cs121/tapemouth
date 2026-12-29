from typing import Annotated

from pydantic import Field

from models.base import Model
from models.layer import EuclideanRhythm


PAD_COUNT = 16
FIRST_NOTE = 36
SampleID = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class SlicePad(Model):
    samples: list[SampleID] = Field(default_factory=list, max_length=8)
    rhythm: EuclideanRhythm = Field(default_factory=lambda: EuclideanRhythm(steps=16, hits=0, rotation=0))


class SliceKit(Model):
    name: str = Field("Slice Kit", min_length=1, max_length=80)
    bpm: float = Field(120, ge=40, le=300)
    bars: int = Field(1, ge=1, le=4)
    pads: list[SlicePad] = Field(default_factory=lambda: [SlicePad() for _ in range(PAD_COUNT)],
                                 min_length=PAD_COUNT, max_length=PAD_COUNT)
