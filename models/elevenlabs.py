from typing import Literal

from pydantic import Field

from models.base import Model


class ElevenLabsSettings(Model):
    prompt: str = Field("A short dark fantasy magical impact, no music, no speech", min_length=1, max_length=2000)
    model_id: Literal["eleven_text_to_sound_v2", "eleven_text_to_sound_v3"] = "eleven_text_to_sound_v3"
    prompt_influence: float = Field(0.3, ge=0, le=1)
    loop: bool = False
