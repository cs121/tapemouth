"""Phase 4 beta readiness tests: kPerf telemetry, PerformanceMonitor, multi-track batch editing,
mixer search/filter, smart-tool corner fade handles, and multi-monitor bounds clamping."""

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtWidgets import QApplication, QWidget

from audio.engine_playback import ProjectSound
from audio.preview_manager import PreviewManager
from gui.performance_monitor import PerformanceMonitor
from gui.screensets import clamp_to_screens
from models.arrangement import Arrangement, AudioClip, AudioTrack, GroupBus, MidiClip, MidiNote
from models.instrument import Instrument
from models.preset import ExportSettings
from services.generation import Workstation
from test_tracks_workspace import desk  # noqa: F401


def test_engine_perf_metrics_and_monitor(desk):  # noqa: F811
    view = desk.view
    samples = desk.window.workstation.samples
    arr = Arrangement(
        bpm=120,
        tracks=[
            AudioTrack(name="Synth 1", kind="instrument", instrument=Instrument(kind="synth"),
                       clips=[MidiClip(name="A", beats=4.0, notes=[MidiNote(pitch=60, start=0.0, length=2.0)])]),
            AudioTrack(name="Audio 1", kind="audio"),
        ],
        groups={"A": GroupBus(name="FX")},
    )
    view.set_model(arr)
    view.project_sound.sync(arr, ExportSettings(sample_rate=48000, tail_seconds=0.0))
    perf = view.project_sound.session.perf()
    assert "load" in perf and "xruns" in perf and "voices" in perf
    assert len(perf["tracks"]) == 2
    assert len(perf["buses"]) >= 1

    dlg = PerformanceMonitor(view)
    dlg.refresh()
    assert dlg.table.rowCount() == 2
    assert "Synth 1" in dlg.table.item(0, 0).text()
    dlg.close()
    dlg.deleteLater()


def test_multi_track_batch_fader_and_mute(desk):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(tracks=[
        AudioTrack(name="T0", gain_db=0.0),
        AudioTrack(name="T1", gain_db=-3.0),
        AudioTrack(name="T2", gain_db=-6.0),
    ]))
    view.select_tracks({0, 1}, active=0)
    view.set_mix_value(0, "gain_db", -2.0, None)
    assert view.model.tracks[0].gain_db == -2.0
    assert view.model.tracks[1].gain_db == -5.0  # relative delta -2 dB
    assert view.model.tracks[2].gain_db == -6.0  # unselected untouched

    view.toggle(0, "mute")
    assert view.model.tracks[0].mute is True
    assert view.model.tracks[1].mute is True
    assert view.model.tracks[2].mute is False


def test_mixer_search_and_type_filter(desk):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(
        tracks=[
            AudioTrack(name="Lead Vocal", kind="audio"),
            AudioTrack(name="Pad Synth", kind="instrument", instrument=Instrument(kind="synth")),
        ],
        groups={"A": GroupBus(name="Vox Bus")},
    ))
    view.show_panel("mixer")
    mixer = view.mixer
    mixer.refresh(view.model, 0)
    assert not mixer.tracks[0].isHidden()
    assert not mixer.tracks[1].isHidden()

    mixer.filter_combo.setCurrentText("Audio")
    assert not mixer.tracks[0].isHidden()
    assert mixer.tracks[1].isHidden()

    mixer.filter_combo.setCurrentText("All")
    mixer.search_box.setText("pad")
    assert mixer.tracks[0].isHidden()
    assert not mixer.tracks[1].isHidden()

    mixer.search_box.clear()
    mixer.filter_combo.setCurrentText("Buses")
    assert mixer.tracks[0].isHidden()
    assert not mixer.buses["A"].isHidden()


def test_smart_tool_unselected_corner_fade_zones(desk):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name="Vocal", clips=[
        AudioClip(name="Clip", sample_id="0" * 64, duration=4.0, beat=0.0),
    ])]))
    tl = view.timeline
    clip = view.model.tracks[0].clips[0]
    rect = QRectF(100, 100, 200, 70)
    assert tl.clip_gesture(QPointF(104, 106), rect, clip, selected=False) == "fade_in"
    assert tl.clip_gesture(QPointF(294, 122), rect, clip, selected=False) == "fade_out"
    assert tl.clip_gesture(QPointF(200, 135), rect, clip, selected=False) == "move"


def test_clamp_to_screens_brings_offscreen_window_back():
    w = QWidget()
    w.setGeometry(-20000, -20000, 400, 300)
    clamp_to_screens(w)
    screens = QApplication.screens()
    if screens:
        assert any(s.availableGeometry().intersects(w.frameGeometry()) for s in screens)
    w.deleteLater()
