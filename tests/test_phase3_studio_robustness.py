"""Phase 3 tests: lock-free disk streaming, direct C++ PCM-24 WAV recording, and multi-channel output routing."""

from threading import Event

import numpy as np
import pytest
import soundfile as sf

from audio.engine_graph import EVENT, ChannelSpec, Compiler, EngineMix, Events, identity, synth_values
from audio.engine_process import INPUT, EngineProcess, Message
from audio.engine_session import EngineSession, render_mix
from audio.preview_manager import PreviewManager
from audio.recording import AudioInput, NativeTake
from models.arrangement import Arrangement, AudioClip, AudioTrack, GroupBus
from models.musical_time import MusicalTime
from models.preset import ExportSettings
from services.generation import Workstation


def test_lock_free_disk_streaming_long_file(tmp_path):
    """Files larger than kInlineMaxFrames stream via lock-free seqlock slots deterministically."""
    rate = 48000
    frames = 600_000  # > 524,288 inline threshold (4.8 MiB stereo float32)
    path = tmp_path / "long_stream.f32"
    audio = np.zeros((frames, 2), dtype="<f4")
    # Distinct markers across 8192-frame streaming blocks (start, mid, end).
    markers = [(0, 0.25, -0.25), (100_000, 0.5, 0.1), (320_000, -0.6, 0.4), (frames - 1024, 0.75, -0.5)]
    for pos, left, right in markers:
        audio[pos : pos + 512, 0] = left
        audio[pos : pos + 512, 1] = right
    audio.tofile(path)

    data = np.zeros(1, EVENT)
    data["frames"], data["left"], data["right"] = frames, 1.0, 1.0
    data["in_power"] = data["out_power"] = 1.0
    events = Events(identity("stream", str(path)), [str(path)], data, [], frames)
    track = ChannelSpec(strip=identity("t0"), events=events, synth=synth_values(None), routes=[[0, 0, 1.0, False]])
    output = ChannelSpec(strip=identity("out"), synth=synth_values(None))
    mix = EngineMix(rate, frames, MusicalTime().clock, [track], [output], [0], {}, 0, (), {})

    process = EngineProcess(quiet=True)
    try:
        session = EngineSession(None, rate, process)
        session.playing = True
        process.open_device("Manual", rate=rate)
        session.update(mix)
        session.play()
        # Advance across start, seek to middle, and seek near end (sample 200 is past the 128-frame seek fade).
        head = process.advance(2048)
        np.testing.assert_allclose(head[200], [0.25, -0.25], atol=1e-6)

        session.play(first=320_000)
        mid = process.advance(2048)
        np.testing.assert_allclose(mid[200], [-0.6, 0.4], atol=1e-6)

        session.play(first=frames - 1024)
        tail = process.advance(1024)
        np.testing.assert_allclose(tail[200], [0.75, -0.5], atol=1e-6)

        # Offline render of a long imported WAV file via render_mix matches too.
        wav = tmp_path / "long_stream.wav"
        sf.write(wav, audio, rate, subtype="FLOAT")
        ws = Workstation(tmp_path / "lib")
        sample_id = ws.samples.import_arrangement_file(wav, "Long")
        model = Arrangement(bpm=120, tracks=[AudioTrack(name="Long", clips=[
            AudioClip(name="Long", sample_id=sample_id, duration=frames / rate)
        ])])
        rendered = render_mix(model, ws.samples, ExportSettings(sample_rate=rate, tail_seconds=0), process=process)
        for pos, left, right in markers:
            np.testing.assert_allclose(rendered[pos + 100], [left, right], atol=1e-5)
    finally:
        process.close()


def test_direct_cpp_multitrack_wav_recording(tmp_path, monkeypatch):
    """Recording writes PCM-24 WAV directly from C++ without streaming raw PCM over TCP."""
    rate = 48000
    frames = 4096
    process = EngineProcess(quiet=True)
    monkeypatch.setattr("audio.recording.shared", lambda: process)
    try:
        preview = PreviewManager()
        monkeypatch.setattr(preview, "open", lambda rate=rate: process.open_device("Manual", rate=rate) and rate)
        process.open_device("Manual", rate=rate)
        capture = AudioInput("Test · Manual", ((0,), (1, 2)), preview)
        raw_tcp_during_take = []
        original_on_input = capture.process.on_input

        def spy_input(block):
            raw_tcp_during_take.append(block)
            original_on_input(block)

        capture.process.on_input = spy_input
        capture.start_take(tmp_path, song=False)
        assert isinstance(capture.take, NativeTake)

        expected = np.stack([
            0.2 * np.sin(np.linspace(0, 20, frames, dtype=np.float32)),
            0.4 * np.cos(np.linspace(0, 15, frames, dtype=np.float32)),
            -0.3 * np.linspace(0, 1, frames, dtype=np.float32),
        ], axis=1)
        process.advance(frames, expected)

        # No raw PCM blocks should have crossed TCP during native recording.
        assert raw_tcp_during_take == []
        assert capture.take.frames == frames
        assert capture.channel_peaks[1] > 0.35

        paths, warning = capture.finish_take()
        assert warning is None
        assert len(paths) == 2

        mono, r0 = sf.read(paths[0], dtype="float32", always_2d=True)
        stereo, r1 = sf.read(paths[1], dtype="float32", always_2d=True)
        assert r0 == rate and r1 == rate
        assert sf.info(paths[0]).subtype == "PCM_24"
        assert sf.info(paths[1]).subtype == "PCM_24"
        assert mono.shape == (frames, 1) and stereo.shape == (frames, 2)
        np.testing.assert_allclose(mono[:, 0], expected[:, 0], atol=1e-6)
        np.testing.assert_allclose(stereo, expected[:, 1:3], atol=1e-6)
    finally:
        process.close()


def test_multichannel_hardware_bus_output_routing(tmp_path):
    """A bus with output_pair=2 routes exclusively to hardware outputs 3-4 while Stereo Out stays on 1-2."""
    rate = 48000
    ws = Workstation(tmp_path / "lib")
    main_wav = tmp_path / "main.wav"
    aux_wav = tmp_path / "aux.wav"
    sf.write(main_wav, np.full((rate, 2), 0.4, dtype=np.float32), rate, subtype="FLOAT")
    sf.write(aux_wav, np.full((rate, 2), 0.7, dtype=np.float32), rate, subtype="FLOAT")
    main_id = ws.samples.import_arrangement_file(main_wav, "Main")
    aux_id = ws.samples.import_arrangement_file(aux_wav, "Aux")

    model = Arrangement(
        bpm=120,
        tracks=[
            AudioTrack(name="Main", clips=[AudioClip(name="M", sample_id=main_id, duration=1.0)]),
            AudioTrack(name="Cue", group="A", clips=[AudioClip(name="A", sample_id=aux_id, duration=1.0)]),
        ],
        groups={"A": GroupBus(name="Cue", output_pair=2)},
    )

    process = EngineProcess(quiet=True)
    try:
        session = EngineSession(ws.samples, rate, process)
        session.playing = True
        process.open_device("Manual", rate=rate)
        mix = Compiler(ws.samples, rate, None).compile(model, ExportSettings(sample_rate=rate, tail_seconds=0))
        session.update(mix)
        session.play()
        out = process.advance(1024, output_channels=4)
        assert out.shape == (1024, 4)
        np.testing.assert_allclose(out[-256:, 0:2], 0.4, atol=1e-5)
        np.testing.assert_allclose(out[-256:, 2:4], 0.7, atol=1e-5)
    finally:
        process.close()
