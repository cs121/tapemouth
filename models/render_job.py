from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field

from models.layer import Model


class RenderJob(Model):
    job_id: UUID = Field(default_factory=uuid4)
    status: Literal["queued", "processing", "completed", "failed", "cancelled"] = "queued"
    progress: float = 0
    preset_ids: list[UUID] = Field(default_factory=list)
    asset_ids: list[UUID] = Field(default_factory=list)
    error: str | None = None
