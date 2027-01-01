import os
from threading import Event

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from app.theme import build_dark_theme
from audio.engine_effects import COMPRESSOR, GAIN, EffectSpec, identity
from audio.engine_graph import EVENT, ChannelSpec, EngineMix, Events, synth_values
from audio.engine_process import INPUT, EngineError, EngineProcess, Message
from audio.engine_session import EngineSession
from models.musical_time import MusicalTime


def test_high_latency_pdc_and_route_delay(tmp_path):
    """Routes up to 65000 samples and side-chain effect delays up to 32000 samples are accepted and sample-accurate."""
    rate = 48000
    delay = 24000
    effect_delay = 20000
    path = tmp_path / "impulse.f32"
    impulse = np.zeros((rate, 2), dtype="<f4")
    impulse[0] = 0.5
    impulse.tofile(path)

    data = np.zeros(1, EVENT)
    data["frames"], data["left"], data["right"] = rate, 1.0, 1.0
    data["in_power"] = data["out_power"] = 1.0
    events = Events(identity("impulse", str(path)), [str(path)], data, [], rate)

    source = ChannelSpec(
        strip=identity("src"),
        events=events,
        synth=synth_values(None),
        routes=[[0, delay, 1.0, False]],
    )
    compressor = EffectSpec(
        node=identity("comp"),
        kind=COMPRESSOR,
        option=0,
        params=[(v, (), ()) for v in (0.0, 1.0, 0.0, 5.0, 50.0, 0.0, 20.0)],
        mix=(1.0, (), ()),
        latency=48,
        key=0,
        delay=effect_delay,
        key_delay=effect_delay,
    )
    target = ChannelSpec(
        strip=identity("dst"),
        synth=synth_values(None),
        effects=[compressor],
        routes=[[0, 0, 0.0, False]],
    )
    output = ChannelSpec(strip=identity("out"), synth=synth_values(None))
    mix = EngineMix(rate, rate, MusicalTime().clock, [source, target], [output], [0, 1], {}, 0, (), {})

    process = EngineProcess(quiet=True)
    try:
        session = EngineSession(None, rate, process)
        session.playing = True
        process.open_device("Manual", rate=rate)
        session.update(mix)
        session.play()
        audio = process.advance(rate)
        assert int(np.argmax(np.abs(audio[:, 0]))) == delay
        assert np.isclose(audio[delay, 0], 0.5, atol=1e-6)
        assert np.allclose(audio[:delay], 0.0)

        # Non-sidechain effects do not allocate a delay ring and must reject non-zero delay.
        bad_gain = EffectSpec(
            node=identity("gain"),
            kind=GAIN,
            option=0,
            params=[(0.0, (), ()), (0.0, (), ()), (0.0, (), ())],
            mix=(1.0, (), ()),
            delay=effect_delay,
        )
        bad_target = ChannelSpec(strip=identity("dst"), synth=synth_values(None), effects=[bad_gain])
        bad_mix = EngineMix(rate, rate, MusicalTime().clock, [source, bad_target], [output], [0, 1], {}, 0, (), {})
        with pytest.raises(EngineError, match="Invalid effect"):
            session.update(bad_mix)
    finally:
        process.close()


def test_lazy_multitrack_recording_ring():
    """The lazily allocated recording ring handles 16 channels without sample loss."""
    rate = 48000
    channels = 16
    frames = 2048
    received = []
    lost = []
    done = Event()

    def on_input(block):
        lost.append(block.lost)
        received.append(block.data.copy())
        if sum(len(chunk) for chunk in received) >= frames:
            done.set()

    process = EngineProcess(quiet=True)
    try:
        process.on_input = on_input
        process.open_device("Manual", rate=rate)
        process.ask(INPUT, Message().key(0).array(list(range(channels)), "<i8").whole(0))
        expected = np.arange(frames * channels, dtype=np.float32).reshape(frames, channels) / 100000.0
        process.advance(frames, expected)
        assert done.wait(5), "Timed out waiting for recorded input blocks"
        actual = np.concatenate(received, axis=0)
        assert sum(lost) == 0
        np.testing.assert_array_equal(actual[:frames], expected)
    finally:
        process.close()


def test_cross_platform_theme_fonts():
    """Windows keeps Segoe UI/Consolas; Linux uses portable font stacks with explicit font-family rules."""
    win = build_dark_theme("win32")
    linux = build_dark_theme("linux")
    assert '"Segoe UI"' in win and '"Consolas"' in win
    assert "Segoe UI" not in linux and "Consolas" not in linux
    assert "font-family:" in linux
    for line in linux.splitlines():
        if "font:" in line:
            assert "," not in line, f"Multi-family font shorthand breaks Qt QSS: {line}"

    QApplication.instance() or QApplication([])
    widget = QWidget()
    try:
        widget.setStyleSheet(win)
        widget.setStyleSheet(linux)
    finally:
        widget.deleteLater()
