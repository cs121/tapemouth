"""Tests for Phase 3 (60 FPS UI, detachable panels, VST3 spacebar toggle) and Phase 5 (Ghost Notes, MCU)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from audio import engine_process
from gui.main_window import MainWindow
from gui.mcu import McuController
from gui.midi_settings import MidiSettings
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.instrument import Instrument
from services.generation import Workstation


def _window(tmp_path):
    app = QApplication.instance() or QApplication([])
    return app, MainWindow(Workstation(tmp_path / "ws"))


def test_ui_clock_is_60fps(tmp_path):
    _, window = _window(tmp_path)
    try:
        assert window.clock.interval() == 16
    finally:
        window.close()


def test_detach_and_dock_mixer_and_piano_roll(tmp_path):
    app, window = _window(tmp_path)
    view = window.arrangement
    try:
        track = AudioTrack(
            name="Keys",
            uid="1" * 32,
            kind="instrument",
            instrument=Instrument(kind="synth"),
            clips=[MidiClip(name="Clip", beat=0.0, beats=4.0, notes=[MidiNote(pitch=60, start=0.0, length=1.0, velocity=100)])],
        )
        view.set_model(Arrangement(tracks=[track]))
        view.select(0, 0)

        view.show_panel("mixer")
        assert view.current_panel() == "mixer"
        view.detach_panel("mixer")
        assert "mixer" in view.detached
        assert view.mixer.detach_button.text() == "Dock"
        assert view.detached["mixer"].isVisible()
        # Closing the detached window should re-dock automatically instead of destroying it
        view.detached["mixer"].close()
        app.processEvents()
        assert "mixer" not in view.detached
        assert view.current_panel() == "mixer"
        assert view.mixer.detach_button.text() == "Pop Out"

        view.detach_panel("piano")
        assert "piano" in view.detached
        view.close_detached()
        app.processEvents()
        assert not view.detached
    finally:
        window.close()


def test_transport_toggle_requested_consumes_flag(monkeypatch):
    class _Dummy:
        transport_toggles = 2

    dummy = _Dummy()
    monkeypatch.setattr(engine_process, "_shared", dummy)
    assert engine_process.transport_toggle_requested() is True
    assert engine_process.transport_toggle_requested() is True
    assert engine_process.transport_toggle_requested() is False


def test_piano_roll_ghost_notes_toggle(tmp_path):
    _, window = _window(tmp_path)
    view = window.arrangement
    try:
        t1 = AudioTrack(
            name="Lead",
            uid="a" * 32,
            kind="instrument",
            instrument=Instrument(kind="synth"),
            clips=[MidiClip(name="L", beat=0.0, beats=4.0, notes=[MidiNote(pitch=72, start=0.0, length=1.0, velocity=100)])],
        )
        t2 = AudioTrack(
            name="Bass",
            uid="b" * 32,
            kind="instrument",
            instrument=Instrument(kind="synth"),
            clips=[MidiClip(name="B", beat=0.0, beats=4.0, notes=[MidiNote(pitch=48, start=0.0, length=2.0, velocity=110)])],
        )
        view.set_model(Arrangement(tracks=[t1, t2]))
        view.select(0, 0)
        view.show_panel("piano")
        assert view.piano.show_ghosts is False
        view.piano.toggle_ghosts(True)
        assert view.piano.show_ghosts is True
        assert view.piano.ghost_button.isChecked() is True
        # Ensure paint path executes cleanly with ghosts enabled
        view.piano.canvas.grab()
        view.piano.toggle_ghosts(False)
        assert view.piano.show_ghosts is False
    finally:
        window.close()


def test_mcu_controller_fader_pan_switches_and_bank(tmp_path):
    _, window = _window(tmp_path)
    view = window.arrangement
    try:
        tracks = [AudioTrack(name=f"T{i + 1}", uid=f"{i + 1:032x}") for i in range(10)]
        view.set_model(Arrangement(tracks=tracks))
        mcu = view.mcu
        assert mcu.enabled is False
        assert mcu.handle_message(0xE0, 0, 64) is False

        mcu.enabled = True
        assert McuController.is_mcu_message(0xE0 | (0 << 8) | (64 << 16)) is True
        assert McuController.is_mcu_message(0x90 | (16 << 8) | (127 << 16)) is True
        assert McuController.is_mcu_message(0x90 | (60 << 8) | (100 << 16)) is False

        # Fader 1 (ch 0) near 0 dB
        assert mcu.handle_message(0xE0, 0, 100) is True
        assert view.model.tracks[0].gain_db != 0.0
        # Mute track 1 (note 16)
        assert mcu.handle_message(0x90, 16, 127) is True
        assert view.model.tracks[0].mute is True
        # Solo track 2 (note 9)
        assert mcu.handle_message(0x90, 9, 127) is True
        assert view.model.tracks[1].solo is True
        # Relative VPot pan right on track 1 (CC 16)
        assert mcu.handle_message(0xB0, 16, 5) is True
        assert view.model.tracks[0].pan > 0.0
        # Bank +8 and mute track 9 (note 16 on bank 8 -> index 8? wait max_offset=2!)
        assert mcu.handle_message(0x90, 47, 127) is True
        assert mcu.bank_offset == 2
        assert mcu.handle_message(0x90, 16, 127) is True
        assert view.model.tracks[2].mute is True
        # Persist setting flag
        settings = MidiSettings(mcu=True)
        assert settings.mcu is True
    finally:
        window.close()
