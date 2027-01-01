from contextlib import suppress
import json
from pathlib import Path
import shutil

from models.project import Project
from services.storage import atomic_write

CURRENT_SCHEMA_VERSION = 2


def migrate_project_data(raw):
    """Upgrade legacy project payloads to the current schema version."""
    if not isinstance(raw, dict):
        raise ValueError("Project file must contain a JSON object.")
    version = raw.get("schema_version", 1)
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError(f"Unsupported project schema version: {version!r}")
    if version > CURRENT_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported project schema version: {version} (maximum supported: {CURRENT_SCHEMA_VERSION})."
        )
    if version < CURRENT_SCHEMA_VERSION:
        migrated = dict(raw)
        migrated["schema_version"] = CURRENT_SCHEMA_VERSION
        return migrated
    return raw


def save_project(path, project):
    target = Path(path)
    if target.is_file():
        backup = target.with_name(target.name + ".bak")
        with suppress(OSError):
            shutil.copy2(target, backup)
    atomic_write(target, project.model_dump_json(indent=2).encode())


def load_project(path):
    target = Path(path)
    try:
        raw = json.loads(target.read_bytes())
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Malformed project file '{target.name}': {exc}") from exc
    data = migrate_project_data(raw)
    return Project.model_validate(data)
