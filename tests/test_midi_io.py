import os
from time import monotonic, sleep

import numpy as np

from audio.generators.registry import GENERATORS
from audio.midi import MidiOutput, take_events
from models.preset import ExportSettings
from models.vault import VaultNote
from services.generation import Workstation


def test_midi_output_releases_shared_pitches_and_stops_held_notes():
    messages = []

    class Driver:
        def midiOutShortMsg(self, handle, message):
            messages.append(message)
            return 0

        def midiOutClose(self, handle):
            messages.append("close")

    output = MidiOutput.__new__(MidiOutput)
    output.driver = Driver()
    output.handle = 1
    output.channel = 16
    output.held = {}
    output.note("keys", 60, 100)
    output.note("thru", 60, 80)
    output.note("keys", 60, 0)
    assert messages == [0x643C9F]
    output.note("thru", 60, 0)
    output.note("keys", 62, 90)
    output.close()
    output.close()
    assert messages == [0x643C9F, 0x003C8F, 0x5A3E9F, 0x003E8F, "close"]

    notes = [VaultNote(note=60, start=0, duration=0.5, velocity=100),
             VaultNote(note=60, start=0.5, duration=0.25, velocity=80)]
    assert take_events(notes) == [(0, 100, 0, 60), (0.5, 0, 0, 60),
                                  (0.5, 80, 1, 60), (0.75, 0, 1, 60)]


def test_midi_devices_live_recording_thru_and_send_take(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialogButtonBox, QSpinBox
    from gui import midi_settings, vault_panel
    from gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    incoming = []
    sent = []
    now = [10.0]

    class Input:
        def __init__(self, index, enqueue):
            incoming.append((index, enqueue))

        def close(self):
            incoming.append("close")

    class Output:
        def __init__(self, index, channel):
            sent.append(("open", index, channel))

        def note(self, source, note, velocity):
            sent.append((source, note, velocity))

        def close(self):
            sent.append("close")

    def choose_devices():
        dialog = app.activeModalWidget()
        input_box, output_box = dialog.findChildren(QComboBox)
        input_box.setCurrentIndex(1)
        output_box.setCurrentIndex(1)
        dialog.findChild(QSpinBox).setValue(6)
        dialog.findChild(QCheckBox).setChecked(True)
        buttons = dialog.findChild(QDialogButtonBox)
        buttons.button(QDialogButtonBox.StandardButton.Save).click()
        if dialog.isVisible():
            dialog.reject()

    for module in (midi_settings, vault_panel):
        monkeypatch.setattr(module, "input_ports", lambda: [(4, "Keyboard")])
        monkeypatch.setattr(module, "output_ports", lambda: [(9, "Synth")])
    monkeypatch.setattr(vault_panel, "MidiInput", Input)
    monkeypatch.setattr(vault_panel, "MidiOutput", Output)
    monkeypatch.setattr(vault_panel, "monotonic", lambda: now[0])
    monkeypatch.setattr(window.preview, "arrangement_settings", lambda settings: settings)
    monkeypatch.setattr(window.preview, "start_output", lambda *args: None)
    panel = None
    try:
        QTimer.singleShot(0, choose_devices)
        assert window.configure_midi()
        panel = vault_panel.VaultPanel(window, GENERATORS["vault-resonance"], None, ExportSettings())
        panel.record.setChecked(True)
        panel.toggle_live()
        deadline = monotonic() + 25
        while panel.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert panel.player is not None, panel.status.text()
        index, receive = incoming[0]
        assert index == 4
        assert sent == [("open", 9, 6)]
        source = ("midi", 2, 60)
        receive(source, 60, 91)
        assert len(sent) == 1
        panel.poll_midi()
        assert sent[-1] == (source, 60, 91)
        panel.note_input("a", 64, 100)
        assert sent[-1] == (("screen", "a"), 64, 100)
        frames = np.empty((512, 2), dtype=np.float32)
        for _ in range(5):
            panel.player.callback(frames, len(frames), None, None)
        receive(source, 60, 0)
        panel.note_input("a", 64, 0)
        panel.poll_midi()
        panel.stop_live()
        assert incoming[-1] == sent[-1] == "close"
        assert [(note.note, note.velocity) for note in panel.notes] == [(60, 91), (64, 100)]

        panel.send_take()
        assert sent[-3:] == [("open", 9, 6), (0, 60, 91), (1, 64, 100)]
        assert panel.stop_button.isEnabled()
        panel.stop()
        assert sent[-1] == "close"
        assert not panel.midi_timer.isActive()
        panel.send_take()
        now[0] += 1
        panel.poll_midi()
        assert sent[-3:] == [(0, 60, 0), (1, 64, 0), "close"]
        assert panel.status.text() == "MIDI take sent"
    finally:
        if panel is not None:
            panel.reject()
        window.close()
