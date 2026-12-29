import os
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from api.main import create_app
from audio.generators.registry import GENERATORS
from audio.midi import MIDI_DATA, MidiInput, decode_note
from audio.shimmer import shimmer_return
from audio.synthesis.ambient_calls import render_call
from audio.synthesis.vault_performance import VaultPlayer, prepare_calls
from models.preset import ExportSettings, with_vault_notes
from models.vault import VaultNote
from services.generation import Workstation


def test_held_chord_gates_calls_and_releases(tmp_path):
    rate = 48000
    ws = Workstation(tmp_path)
    generator = GENERATORS["vault-resonance"]
    sound = generator.create({"duration": 2, "attack": 0.02, "release": 0.12, "space": 0,
                              "activity": 1, "call_probability": 1, "call_min_gap": 0.7})
    bank = prepare_calls(sound, rate, ws.samples)
    player = VaultPlayer(sound, rate, bank, capture=True)
    silent = player.process(512)
    assert not np.any(silent)
    for note in (48, 52, 55):
        player.enqueue(note, note, 90)
    heard = np.concatenate([player.process(512) for _ in range(20)])
    assert np.max(np.abs(heard)) > 0.1
    assert player.playing_calls
    scheduled = player.next_call
    for note in (48, 52, 55):
        player.enqueue(note, note, 0)
    player.process(512)
    assert player.next_call is None and len(player.release_voices) == 3
    assert all(start < scheduled for start, _, _ in player.playing_calls)
    take = player.take()
    assert [note.note for note in take] == [48, 52, 55]
    assert all(note.duration == 20 * 512 / rate for note in take)
    player.note_on(48, 48, 96)
    assert player.next_call >= player.last_call + round(rate * 0.7)
    song = with_vault_notes(sound, take)
    first = ws.engine.render(song, ExportSettings())
    np.testing.assert_array_equal(first, ws.engine.render(song, ExportSettings()))
    assert np.max(np.abs(first[:rate // 2])) > 0.1


def test_shimmer_octave_and_independent_call_modulation():
    rate = 16000
    time = np.arange(rate * 2) / rate
    tone = (0.25 * np.sin(2 * np.pi * 220 * time))[:, None]
    wet = shimmer_return(tone, rate, 0.62)
    levels = np.abs(np.fft.rfft(wet[rate:, 0]))
    assert np.max(levels[428:453]) > 2 * np.max(levels[212:229])
    tail = shimmer_return(np.concatenate((tone[:rate], np.zeros_like(tone))), rate, 0.62)
    assert np.max(np.abs(tail[rate + rate // 5:])) > 0.005

    call = GENERATORS["vault-resonance"].create().layers[-1]
    base = call.model_copy(update={"mode": "granular", "lfo_rate": 1.2})
    dry = render_call(base, rate, rate, np.random.default_rng(12), tone, rate)
    for field, value in (("filter_lfo", 2), ("grain_lfo", 0.8), ("pan_lfo", 0.8)):
        wet = render_call(base.model_copy(update={field: value}), rate, rate, np.random.default_rng(12), tone, rate)
        assert np.max(np.abs(wet - dry)) > 0.001
    active = np.all(np.abs(wet) > 1e-4, axis=1)
    assert np.std(wet[active, 0] / wet[active, 1]) > 0.03


def test_long_vault_take_reserves_release():
    rate = 48000
    sound = GENERATORS["vault-resonance"].create({"duration": 16, "release": 1.6, "activity": 0})
    player = VaultPlayer(sound, rate, prepare_calls(sound, rate, None), capture=True)
    player.note_on("first", 48, 100)
    player.position = 200 * rate
    player.note_off("first")
    player.note_on("last", 52, 100)
    player.position = 310 * rate
    notes = player.take()
    assert notes[0].duration == 200
    assert notes[1].start == 200 and notes[1].duration == 98.4
    assert with_vault_notes(sound, notes).duration == 300


def test_vault_changes_keep_held_voice_and_recording():
    rate = 48000
    sound = GENERATORS["vault-resonance"].create({"duration": 2, "overtone": 0, "activity": 0})
    player = VaultPlayer(sound, rate, prepare_calls(sound, rate, None), capture=True)
    player.note_on("held", 60, 100)
    player.process(512)
    started = player.voices["held"]
    player.update_parameters(sound.vault_parameters.model_copy(update={"overtone": 1, "bpm": 120, "shimmer": 0.1}))
    block = player.process(512)
    assert player.params.overtone == 1 and player.delays[-1] == rate * 45 // 120
    assert player.voices["held"] is player.captured["held"] is started
    assert np.any(block) and player.position == 1024


def test_midi_decoder_and_vault_api_sequence(tmp_path):
    assert decode_note(0x643C92) == (2, 60, 100)
    assert decode_note(0x003C92) == (2, 60, 0)
    assert decode_note(0x403C82) == (2, 60, 0)
    assert decode_note(0x007BB2) == (2, None, 0)
    assert decode_note(0x0000F8) is None
    received = []
    midi = MidiInput.__new__(MidiInput)
    midi.active = set()
    midi.sustained = {}
    midi.enqueue = lambda key, note, velocity: received.append((key, note, velocity))
    midi.process(None, MIDI_DATA, 0, 0x643C92, 0)
    midi.process(None, MIDI_DATA, 0, 0x604092, 0)
    midi.process(None, MIDI_DATA, 0, 0x007BB2, 0)
    assert [(note, velocity) for _, note, velocity in received[:2]] == [(60, 100), (64, 96)]
    assert {(note, velocity) for _, note, velocity in received[2:]} == {(60, 0), (64, 0)}
    notes = [VaultNote(note=note, start=0.05, duration=0.7).model_dump() for note in (48, 52, 55)]
    with TestClient(create_app(tmp_path)) as client:
        invalid = client.post("/api/v1/generations", json={"generator": "hybrid", "vault_notes": notes})
        assert invalid.status_code == 422
        response = client.post("/api/v1/generations", json={
            "generator": "vault-resonance", "vault_notes": notes, "seed": 8,
            "parameters": {"duration": 2, "attack": 0.02, "release": 0.5, "call_probability": 1,
                           "shimmer": 0.5, "call_grain_lfo": 0.4, "granular_calls": 1},
        })
        assert response.status_code == 202, response.text
        job_id = response.json()["job_id"]
        deadline = monotonic() + 25
        while monotonic() < deadline:
            job = client.get(f"/api/v1/jobs/{job_id}").json()
            if job["status"] in {"completed", "failed", "cancelled"}:
                break
            sleep(0.02)
        assert job["status"] == "completed", job
        preset = client.get(f"/api/v1/presets/{job['preset_ids'][0]}").json()
        assert preset["vault_notes"] == notes
        asset = client.get(f"/api/v1/assets/{job['asset_ids'][0]}").json()
        audio, rate = sf.read(Path(asset["file_path"]))
        assert audio.shape == (2 * rate, 2)
        assert np.max(np.abs(audio[rate // 10:])) > 0.08


def test_screen_keyboard_records_renderable_notes(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from gui.main_window import MainWindow
    from gui.vault_panel import VaultPanel

    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    panel = VaultPanel(window, GENERATORS["vault-resonance"], None, ExportSettings())
    monkeypatch.setattr(window.preview, "arrangement_settings", lambda settings: settings)
    monkeypatch.setattr(window.preview, "start_output", lambda *args: None)
    try:
        panel.show()
        panel.parameters_tabs.setCurrentIndex(3)
        panel.record.setChecked(True)
        panel.toggle_live()
        deadline = monotonic() + 25
        while panel.worker is not None and monotonic() < deadline:
            app.processEvents()
            sleep(0.005)
        assert panel.player is not None, panel.status.text()
        QTest.keyPress(panel.keys, Qt.Key.Key_A)
        QTest.keyPress(panel.keys, Qt.Key.Key_D)
        frames = np.empty((512, 2), dtype=np.float32)
        for _ in range(20):
            panel.player.callback(frames, len(frames), None, None)
        assert np.max(np.abs(frames)) > 0.03
        QTest.keyRelease(panel.keys, Qt.Key.Key_A)
        QTest.keyRelease(panel.keys, Qt.Key.Key_D)
        panel.stop_live()
        assert [note.note for note in panel.notes] == [48, 52]
        result = panel.make_sound()
        assert result.vault_notes == panel.notes
        window.set_sound(result, ExportSettings())
        assert window.current()[0].vault_notes == panel.notes
    finally:
        panel.reject()
        window.close()
