"""Portable project snapshots. Only typed project data and referenced library audio travel."""

import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import BadZipFile, ZIP_STORED, ZipFile

import soundfile as sf
from pydantic import BaseModel

from audio.samples.sample_loader import MAX_ARRANGEMENT_BYTES, validate_arrangement_audio
from models.instrument import DRAWN, WAVETABLES
from models.project import Project
from services.storage import atomic_write, replace_file

PROJECT = "project.afproj"
LABELS = "labels.json"
MAX_PROJECT = 64 * 1024**2
MAX_LABELS = 4 * 1024**2
MAX_PACK = 8 * 1024**3
MAX_SAMPLES = 16384


def sample_keys(project):
    """Include nested generators, impulse responses, slices, other takes, cells and alternatives."""
    keys = set()

    def visit(value):
        if isinstance(value, BaseModel):
            for field in type(value).model_fields:
                child = getattr(value, field)
                if field in ("table1", "table2"):
                    keys.update({child} - set(WAVETABLES) if not child.startswith(DRAWN) else ())
                elif field in ("sample_id", "ir_sample_id") and child:
                    keys.add(child)
                elif field in ("sample_pool", "samples"):
                    keys.update(child)
                else:
                    visit(child)
        elif isinstance(value, (tuple, list, dict)):
            for child in value.values() if isinstance(value, dict) else value:
                visit(child)

    visit(project)
    if len(keys) > MAX_SAMPLES:
        raise ValueError(f"A pack supports up to {MAX_SAMPLES} different audio files.")
    return sorted(keys)


def copy_audio(source, destination, key):
    digest = hashlib.sha256()
    size = 0
    while block := source.read(1024 * 1024):
        size += len(block)
        if size > MAX_ARRANGEMENT_BYTES:
            raise ValueError("An audio file exceeds the arrangement size limit.")
        digest.update(block)
        destination.write(block)
    if digest.hexdigest() != key:
        raise ValueError(f"Audio checksum mismatch for {key}.")


def write_pack(path, project, samples):
    payload = project.model_dump_json().encode()
    keys = sample_keys(Project.model_validate_json(payload))
    labels = {}
    paths = {}
    for key in keys:
        paths[key] = samples.path_for(key)
        label = samples.directory / f"{key}.name"
        if label.is_file():
            labels[key] = label.read_text("utf-8")[:250]
    names = json.dumps(labels, ensure_ascii=False).encode()
    if (len(payload) > MAX_PROJECT or len(names) > MAX_LABELS
            or sum(source.stat().st_size for source in paths.values()) + len(payload) + len(names) > MAX_PACK):
        raise ValueError("Project exceeds pack limits (64 MiB project data, 8 GiB total).")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with ZipFile(temporary, "w", compression=ZIP_STORED) as archive:
            archive.writestr(PROJECT, payload)
            archive.writestr(LABELS, names)
            for key, source in paths.items():
                with source.open("rb") as audio, archive.open(f"samples/{key}", "w") as member:
                    copy_audio(audio, member, key)
        replace_file(temporary, path)
        return len(keys)
    finally:
        temporary.unlink(missing_ok=True)


def read_pack(path, samples):
    try:
        with ZipFile(path) as archive:
            return import_members(archive, samples)
    except (BadZipFile, EOFError, RuntimeError) as exc:
        raise ValueError(f"Invalid project pack. {exc}") from exc


def import_members(archive, samples):
    # No extractall. A validated project determines every local path, never a ZIP filename.
    members = archive.infolist()
    entries = {item.filename: item for item in members}
    if (len(entries) != len(members) or len(entries) > MAX_SAMPLES + 2
            or PROJECT not in entries or LABELS not in entries
            or entries[PROJECT].file_size > MAX_PROJECT or entries[LABELS].file_size > MAX_LABELS
            or sum(item.file_size for item in members) > MAX_PACK
            or any(item.compress_type != ZIP_STORED or item.file_size > MAX_ARRANGEMENT_BYTES for item in members)):
        raise ValueError("Invalid or oversized project pack.")
    project = Project.model_validate_json(archive.read(PROJECT))
    keys = sample_keys(project)
    if set(entries) != {PROJECT, LABELS, *(f"samples/{key}" for key in keys)}:
        raise ValueError("Missing or unexpected files in project pack.")
    names = json.loads(archive.read(LABELS))
    if (not isinstance(names, dict) or not set(names).issubset(keys)
            or any(not isinstance(value, str) or len(value) > 250 for value in names.values())):
        raise ValueError("Invalid sample labels in project pack.")
    directory = samples.directory
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as folder:
        stage = Path(folder)
        for key in keys:
            with archive.open(f"samples/{key}") as source, (stage / key).open("wb") as target:
                copy_audio(source, target, key)
            with sf.SoundFile(stage / key) as audio:
                validate_arrangement_audio(audio)
            if (directory / key).exists():
                with (directory / key).open("rb") as existing:
                    if hashlib.file_digest(existing, "sha256").hexdigest() != key:
                        raise ValueError(f"Existing library audio is damaged. Check {directory / key}.")
        # Commit only after all referenced files pass the digest and audio checks.
        for key in keys:
            if not (directory / key).exists():
                replace_file(stage / key, directory / key)
            label = directory / f"{key}.name"
            if key in names and not label.exists():
                atomic_write(label, names[key].encode())
    return project
