"""Local-only diagnostic archive export for beta bug reports. Never contacts the network."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import sys
import zipfile

from app.config import APP_NAME, VERSION
from audio.devices import AudioSettings
from audio.engine_process import PROTOCOL_VERSION

MAX_LOG_BYTES = 262_144  # last 256 KB of the rotating log


def _plugin_summary(root: Path, workstation) -> dict:
    candidates = [root / "plugin-catalog.json"]
    samples = getattr(workstation, "samples", None)
    sample_dir = getattr(samples, "directory", None)
    if sample_dir is not None:
        candidates.insert(0, Path(sample_dir).parent / "plugin-catalog.json")
    catalog_path = next((p for p in candidates if p.is_file()), None)
    if catalog_path is None:
        return {"present": False, "folders": [], "count": 0, "blocked": [], "problems": []}
    try:
        data = json.loads(catalog_path.read_text("utf-8"))
        plugins = dict(data.get("plugins", {}))
        folders = list(data.get("folders", []))
    except (OSError, ValueError, TypeError) as exc:
        return {"present": True, "error": str(exc), "folders": [], "count": 0, "blocked": [], "problems": []}
    blocked = []
    problems = []
    for path, entry in plugins.items():
        if not isinstance(entry, dict):
            continue
        if entry.get("blocked"):
            blocked.append({"path": path, "problem": entry.get("problem")})
        elif entry.get("problem"):
            problems.append({"path": path, "problem": entry.get("problem")})
    return {
        "present": True,
        "folders": folders,
        "count": len(plugins),
        "blocked": blocked,
        "problems": problems,
    }


def _read_log_tail(log_path: Path, max_bytes: int = MAX_LOG_BYTES) -> bytes | None:
    if not log_path.is_file():
        return None
    size = log_path.stat().st_size
    with log_path.open("rb") as handle:
        if size > max_bytes:
            handle.seek(size - max_bytes)
            return b"... [truncated earlier log output] ...\n" + handle.read()
        return handle.read()


def export_diagnostics(zip_path, workstation, audio_settings=None, extra=None) -> Path:
    """Create a local diagnostic ZIP containing system info, settings, plugin summary, and log tail."""
    target = Path(zip_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    root = Path(workstation.root)

    if audio_settings is None:
        audio_settings = AudioSettings.load(root)
    audio_payload = (
        audio_settings.model_dump() if hasattr(audio_settings, "model_dump") else dict(audio_settings)
    )

    system_info = {
        "app_name": APP_NAME,
        "version": VERSION,
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python_version": sys.version,
        "cpu_count": os.cpu_count(),
        "data_root": str(root),
        "protocol_version": PROTOCOL_VERSION,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    plugins_info = _plugin_summary(root, workstation)
    log_tail = _read_log_tail(root / "logs" / "tapemouth.log")

    tmp = target.with_name(f".{target.name}.tmp")
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("system.json", json.dumps(system_info, indent=2))
            archive.writestr("audio_settings.json", json.dumps(audio_payload, indent=2))
            archive.writestr("plugins.json", json.dumps(plugins_info, indent=2))
            if log_tail is not None:
                archive.writestr("logs/tapemouth.log", log_tail)
            if extra is not None:
                archive.writestr("extra.json", json.dumps(extra, indent=2))
        os.replace(tmp, target)
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise
    return target
