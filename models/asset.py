from uuid import UUID

from models.layer import Model
from models.preset import ExportSettings


class AudioAsset(Model):
    asset_id: UUID
    preset_id: UUID
    file_path: str
    duration: float
    sample_rate: int
    bit_depth: int
    channels: int
    checksum: str
    engine_version: str | None = None
    export_settings: ExportSettings | None = None

