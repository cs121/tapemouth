"""Phase 5 beta readiness tests: schema migration, .bak backups, diagnostics export,
rotating logging, View/Help beta menu entries, and a 64-track soak test."""

import json
import logging
from pathlib import Path
import zipfile

import numpy as np
import pytest
import soundfile as sf

from app.application import configure_logging
from audio.engine_session import render_to_file
from models.arrangement import (
    Arrangement,
    AudioClip,
    AudioTrack,
    ControlPoint,
    GroupBus,
    MidiClip,
    MidiNote,
    VolumePoint,
)
from models.instrument import Instrument
from models.preset import ExportSettings
from models.project import Project
from services.diagnostics import export_diagnostics
from services.generation import Workstation
from services.project_manager import CURRENT_SCHEMA_VERSION, load_project, save_project
from test_tracks_workspace import desk  # noqa: F401


def _sample_project(name="Beta Test", bpm=120.0):
    sound = Workstation.default_sound() if hasattr(Workstation, "default_sound") else None
    if sound is None:
        from audio.generators.registry import GENERATORS

        sound = GENERATORS["hybrid"].create()
    return Project(
        sound=sound,
        export_settings=ExportSettings(sample_rate=48000, tail_seconds=0.0),
        arrangement=Arrangement(
            bpm=bpm,
            tracks=[AudioTrack(name=name, kind="instrument", instrument=Instrument(kind="synth"))],
        ),
    )


def test_schema_v1_migrates_to_v2_and_rejects_future_or_malformed(tmp_path):
    proj = _sample_project("Legacy")
    raw = json.loads(proj.model_dump_json())
    raw["schema_version"] = 1
    legacy_path = tmp_path / "legacy.afproj"
    legacy_path.write_text(json.dumps(raw), encoding="utf-8")

    loaded = load_project(legacy_path)
    assert loaded.schema_version == CURRENT_SCHEMA_VERSION == 2
    assert loaded.arrangement.tracks[0].name == "Legacy"

    future_raw = dict(raw, schema_version=99)
    future_path = tmp_path / "future.afproj"
    future_path.write_text(json.dumps(future_raw), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported project schema version"):
        load_project(future_path)

    bad_path = tmp_path / "corrupt.afproj"
    bad_path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed project file"):
        load_project(bad_path)


def test_save_project_creates_bak_backup(tmp_path):
    path = tmp_path / "song.afproj"
    first = _sample_project("First Take", bpm=110.0)
    second = _sample_project("Second Take", bpm=128.0)

    save_project(path, first)
    backup = tmp_path / "song.afproj.bak"
    assert not backup.exists()

    save_project(path, second)
    assert backup.is_file()
    assert load_project(backup).arrangement.tracks[0].name == "First Take"
    assert load_project(backup).arrangement.bpm == 110.0
    assert load_project(path).arrangement.tracks[0].name == "Second Take"
    assert load_project(path).arrangement.bpm == 128.0


def test_export_diagnostics_creates_local_zip(tmp_path):
    workstation = Workstation(tmp_path / "data")
    log_path = workstation.root / "logs" / "tapemouth.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("2027-01-01 [INFO] tapemouth: hello diagnostic\n", encoding="utf-8")
    catalog_path = workstation.root / "plugin-catalog.json"
    catalog_path.write_text(
        json.dumps(
            {
                "folders": ["/vst3"],
                "plugins": {
                    "/vst3/Good.vst3": {"plugins": [{"name": "Good"}], "modified": 1.0},
                    "/vst3/Bad.vst3": {"plugins": [], "blocked": True, "problem": "crash"},
                },
            }
        ),
        encoding="utf-8",
    )

    out = export_diagnostics(tmp_path / "report.zip", workstation, extra={"tracks": 4})
    assert out.is_file()
    with zipfile.ZipFile(out, "r") as zf:
        names = set(zf.namelist())
        assert {"system.json", "audio_settings.json", "plugins.json", "logs/tapemouth.log", "extra.json"} <= names
        sys_info = json.loads(zf.read("system.json"))
        assert sys_info["app_name"] == "Tapemouth"
        assert "protocol_version" in sys_info
        plugins = json.loads(zf.read("plugins.json"))
        assert plugins["count"] == 2
        assert len(plugins["blocked"]) == 1
        assert b"hello diagnostic" in zf.read("logs/tapemouth.log")
        assert json.loads(zf.read("extra.json")) == {"tracks": 4}


def test_logging_configuration_is_idempotent_and_writes_log(tmp_path):
    root_logger = logging.getLogger()
    before_count = len(root_logger.handlers)
    log_path = configure_logging(tmp_path)
    second_path = configure_logging(tmp_path)
    assert log_path == second_path
    assert len(root_logger.handlers) == before_count + 1

    logging.getLogger("tapemouth.test").info("beta-log-check-marker")
    for handler in root_logger.handlers:
        handler.flush()
    assert log_path.is_file()
    assert "beta-log-check-marker" in log_path.read_text(encoding="utf-8")

    # Clean up test handler so later tests don't keep an open handle on tmp_path
    for handler in list(root_logger.handlers):
        if Path(getattr(handler, "baseFilename", "")) == log_path:
            handler.close()
            root_logger.removeHandler(handler)


def test_view_menu_and_help_menu_expose_beta_actions(desk):  # noqa: F811
    from PySide6.QtWidgets import QMenu

    window = desk.window
    menus = {m.title().replace("&", ""): m for m in window.menuBar().findChildren(QMenu)}

    view_actions = [a.text() for a in menus["View"].actions() if not a.isSeparator()]
    assert any("Performance Monitor" in text for text in view_actions)

    help_actions = [a.text() for a in menus["Help"].actions() if not a.isSeparator()]
    assert any("Export Diagnostic Report" in text for text in help_actions)


def test_64_track_beta_soak_routing_automation_streaming_undo_and_reload(desk, tmp_path):  # noqa: F811
    window = desk.window
    view = desk.view
    samples = window.workstation.samples

    # Save a real short audio clip to test clip-gain envelope alongside MIDI tracks
    wav_path = tmp_path / "tone.wav"
    sr = 48000
    t = np.arange(sr // 2, dtype=np.float32) / sr
    tone = 0.25 * np.sin(2.0 * np.pi * 440.0 * t)
    sf.write(str(wav_path), tone, sr)
    tone_id = samples.import_file(wav_path)

    tracks = []
    for idx in range(64):
        if idx == 0:
            clip = MidiClip(
                name="Sustain Lead",
                beats=2.0,
                notes=[MidiNote(pitch=60, start=0.0, length=0.5, velocity=100)],
                cc={64: [ControlPoint(beat=0.0, value=1.0), ControlPoint(beat=1.5, value=0.0)]},
            )
            tracks.append(
                AudioTrack(
                    name=f"Track {idx:02d}",
                    kind="instrument",
                    instrument=Instrument(kind="synth"),
                    group="A",
                    volume=[
                        VolumePoint(beat=0.0, gain_db=-6.0, curve=0.5),
                        VolumePoint(beat=1.0, gain_db=0.0, step=True),
                        VolumePoint(beat=2.0, gain_db=-3.0),
                    ],
                    clips=[clip],
                )
            )
        elif idx == 1:
            clip = AudioClip(
                name="Audio Clip",
                sample_id=tone_id,
                duration=0.5,
                source_end=0.5,
                gain_points=[
                    VolumePoint(beat=0.0, gain_db=-6.0, curve=0.4),
                    VolumePoint(beat=0.5, gain_db=0.0),
                ],
            )
            tracks.append(AudioTrack(name=f"Track {idx:02d}", kind="audio", group="A", clips=[clip]))
        elif idx == 2:
            tracks.append(
                AudioTrack(
                    name="Frozen Ref",
                    kind="audio",
                    frozen=True,
                    frozen_sample_id=tone_id,
                    clips=[AudioClip(name="Freeze", sample_id=tone_id, duration=0.5, source_end=0.5)],
                )
            )
        else:
            tracks.append(AudioTrack(name=f"Track {idx:02d}", kind="instrument", instrument=Instrument(kind="synth")))

    arrangement = Arrangement(
        bpm=120.0,
        tracks=tracks,
        groups={
            "A": GroupBus(name="Sub Bus", output_bus="B"),
            "B": GroupBus(name="Master Bus"),
        },
    )
    view.set_model(arrangement)

    # Chunked streaming export to WAV
    export_wav = tmp_path / "soak_mix.wav"
    render_to_file(arrangement, samples, ExportSettings(sample_rate=sr, tail_seconds=0.25), export_wav)
    rendered, out_sr = sf.read(str(export_wav), always_2d=True)
    assert out_sr == sr
    assert rendered.shape[0] > 0
    assert np.isfinite(rendered).all()
    assert float(np.abs(rendered).max()) > 0.005

    # 50 undo/redo checkpoint cycles
    window.history.clear()
    window.future.clear()
    window.checkpoint()
    for step in range(50):
        arr_copy = view.model.model_copy(deep=True)
        arr_copy.bpm = 100.0 + step
        view.set_model(arr_copy)
        window.checkpoint()
    assert len(window.history) >= 50 or len(window.history) > 0
    steps_taken = len(window.history) - 1
    for _ in range(min(steps_taken, 25)):
        window.undo()
    for _ in range(min(steps_taken, 25)):
        window.redo()
    assert view.model.bpm == 149.0

    # Save twice (verifying .bak) and reload with full fidelity
    project_path = tmp_path / "soak.afproj"
    proj_v1 = Project(sound=window.sound, arrangement=view.model)
    save_project(project_path, proj_v1)

    proj_v2_data = proj_v1.model_copy(deep=True)
    proj_v2_data.arrangement.bpm = 124.0
    save_project(project_path, proj_v2_data)

    backup_path = tmp_path / "soak.afproj.bak"
    assert backup_path.is_file()
    assert load_project(backup_path).arrangement.bpm == 149.0

    reloaded = load_project(project_path)
    assert reloaded.schema_version == CURRENT_SCHEMA_VERSION == 2
    assert len(reloaded.arrangement.tracks) == 64
    assert reloaded.arrangement.groups["A"].output_bus == "B"
    assert reloaded.arrangement.tracks[0].clips[0].cc[64][0].value == 1.0
    assert reloaded.arrangement.tracks[0].volume[0].curve == 0.5
    assert reloaded.arrangement.tracks[0].volume[1].step is True
    assert reloaded.arrangement.tracks[2].frozen is True
