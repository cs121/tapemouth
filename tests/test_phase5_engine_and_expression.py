"""Phase 5 tests: real-time C++ tape resampling, polyphonic aftertouch (0xA0) and 16-track DSP headroom benchmark."""

from time import perf_counter

import numpy as np
import pytest
import soundfile as sf

import audio.engine_graph as engine_graph
from audio.engine_graph import Compiler
from audio.engine_process import EngineProcess
from audio.engine_session import ALL_OFF, NOTE_ON, POLY_PRESSURE, EngineSession, render_arrangement
from audio.midi import MidiInput, decode_poly_pressure
from models.arrangement import Arrangement, AudioClip, AudioTrack, GroupBus, MidiClip, MidiNote
from models.instrument import Instrument, Modulation
from models.preset import ExportSettings
from models.processing import Effect
from services.generation import Workstation

RATE = 48000


def _write_sine_wav(path, freq, seconds, rate=RATE):
    t = np.arange(int(round(seconds * rate)), dtype=np.float32) / rate
    x = 0.25 * np.sin(2 * np.pi * freq * t)
    sf.write(path, np.column_stack([x, x]), rate, subtype="FLOAT")
    return path


def _peak_hz(audio, rate=RATE):
    mono = audio[:, 0] if audio.ndim == 2 else audio
    window = np.hanning(len(mono))
    spectrum = np.abs(np.fft.rfft(mono * window))
    freqs = np.fft.rfftfreq(len(mono), 1.0 / rate)
    return float(freqs[int(np.argmax(spectrum))])


@pytest.mark.parametrize("semitones,expected_hz", [
    (12, 880.0),
    (-12, 220.0),
    (7, 440.0 * (2 ** (7 / 12))),
])
def test_realtime_cpp_tape_resampling_ram_and_streamed(tmp_path, monkeypatch, semitones, expected_hz):
    ws = Workstation(tmp_path / f"tape_{semitones}")
    wav = _write_sine_wav(tmp_path / f"src_{semitones}.wav", 440.0, 2.0)
    sample_id = ws.samples.import_arrangement_file(wav, "Tone")
    duration, _ = ws.samples.arrangement_overview(sample_id)

    def forbid_offline(*_args, **_kwargs):
        raise AssertionError("process_region must NOT be called for real-time C++ tape resampling")

    monkeypatch.setattr(engine_graph, "process_region", forbid_offline)

    arr = Arrangement(bpm=120, tracks=[
        AudioTrack(name="Tape", kind="audio", clips=[
            AudioClip(name="Tone", sample_id=sample_id, duration=duration,
                      beat=0.0, algorithm="tape", transpose=semitones),
        ]),
    ])
    out = render_arrangement(arr, ws.samples, ExportSettings(sample_rate=RATE, tail_seconds=0.0))
    # For +12 st, source ends at 1.0 s inside the 2.0 s clip; measure the active first 0.5 s.
    seg = out[int(0.1 * RATE):int(0.6 * RATE)]
    assert np.abs(seg).max() > 0.05
    peak = _peak_hz(seg)
    assert abs(peak - expected_hz) / expected_hz < 0.015


def test_realtime_cpp_tape_resampling_streamed_long_file(tmp_path, monkeypatch):
    ws = Workstation(tmp_path / "tape_stream")
    # 12 s @ 48 kHz = 576,000 frames (> kInlineMaxFrames = 524,288 -> streamed via StreamReader)
    wav = _write_sine_wav(tmp_path / "long_tone.wav", 440.0, 12.0)
    sample_id = ws.samples.import_arrangement_file(wav, "LongTone")
    duration, _ = ws.samples.arrangement_overview(sample_id)

    def forbid_offline(*_args, **_kwargs):
        raise AssertionError("process_region must NOT be called for streamed real-time tape resampling")

    monkeypatch.setattr(engine_graph, "process_region", forbid_offline)

    arr = Arrangement(bpm=120, tracks=[
        AudioTrack(name="LongTape", kind="audio", clips=[
            AudioClip(name="LongTone", sample_id=sample_id, duration=duration,
                      beat=0.0, algorithm="tape", transpose=12),
        ]),
    ])
    out = render_arrangement(arr, ws.samples, ExportSettings(sample_rate=RATE, tail_seconds=0.0))
    # At 2x speed, 0..5.5 s of output reads 0..11 s of the streamed file continuously.
    for start_s in (0.5, 2.5, 4.5):
        seg = out[int(start_s * RATE):int((start_s + 0.5) * RATE)]
        assert np.sqrt(np.mean(seg ** 2)) > 0.05, f"silence gap at {start_s}s"
        peak = _peak_hz(seg)
        assert abs(peak - 880.0) / 880.0 < 0.015


def test_polyphonic_aftertouch_midi_and_per_voice_synth(tmp_path):
    notes, controls, ccs, polys = [], [], [], []
    device = MidiInput.__new__(MidiInput)
    device.active = set()
    device.sustained = {}
    device.enqueue = lambda *args: notes.append(args)
    device.control = lambda *args: controls.append(args)
    device.cc = lambda *args: ccs.append(args)
    device.poly_pressure = lambda *args: polys.append(args)
    device.port = None

    # 0xA2 = poly pressure ch 3, note 60, value 95
    msg = 0xA2 | (60 << 8) | (95 << 16)
    assert decode_poly_pressure(msg) == (2, 60, 95 / 127)
    device.receive(msg)
    assert len(polys) == 1 and polys[0] == (2, 60, 95 / 127)
    assert not notes and not controls and not ccs

    ws = Workstation(tmp_path / "poly_at")
    synth = Instrument(
        kind="synth",
        osc1="saw",
        cutoff=280.0,
        filter1="low 24",
        resonance=1.2,
        env_amount=0.0,
        attack=0.005,
        decay=0.1,
        sustain=1.0,
        release=0.2,
        modulations=[Modulation(source="wheel", target="cutoff", amount=1.0)],
    )
    arr = Arrangement(bpm=120, tracks=[AudioTrack(name="Synth", kind="instrument", instrument=synth)])

    def run_case(pressure_pitch):
        process = EngineProcess(quiet=True)
        try:
            session = EngineSession(ws.samples, RATE, process)
            process.open_device("Manual", rate=RATE)
            mix = Compiler(ws.samples, RATE, None).compile(arr, ExportSettings(sample_rate=RATE, tail_seconds=0))
            session.update(mix)
            session.play()
            strip_key = mix.tracks[0].strip
            block = 256

            def step(frames):
                return process.advance(frames)

            # Warm graph
            step(block)
            session.command(NOTE_ON, strip_key, pitch=60, key=1001, velocity=0.8, gain=0.7, frames=0)
            session.command(NOTE_ON, strip_key, pitch=64, key=1002, velocity=0.8, gain=0.7, frames=0)
            chunks = [step(block) for _ in range(16)]
            if pressure_pitch is not None:
                session.command(POLY_PRESSURE, strip_key, pitch=pressure_pitch, velocity=1.0)
            chunks.extend(step(block) for _ in range(48))
            session.command(ALL_OFF, strip_key)
            return np.concatenate(chunks, axis=0)
        finally:
            process.close()

    base = run_case(None)
    unheld = run_case(72)
    pressed = run_case(60)

    def high_freq_energy(data):
        seg = data[int(0.12 * RATE):]
        mono = seg[:, 0]
        spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
        freqs = np.fft.rfftfreq(len(mono), 1.0 / RATE)
        return float(np.sum(spec[freqs > 1500] ** 2))

    # Pressure on an unheld note must not alter output at all.
    assert np.allclose(unheld, base, atol=1e-6)
    # Pressure on held note 60 opens its filter strongly via wheel -> cutoff modulation.
    assert high_freq_energy(pressed) > high_freq_energy(base) * 3.0


def test_realtime_16_track_dsp_headroom_benchmark(tmp_path):
    ws = Workstation(tmp_path / "bench")
    wav = _write_sine_wav(tmp_path / "bench_src.wav", 330.0, 4.0)
    sample_id = ws.samples.import_arrangement_file(wav, "BenchTone")
    duration, _ = ws.samples.arrangement_overview(sample_id)

    notes = [
        MidiNote(pitch=48 + (i % 4) * 5, start=i * 0.5, length=0.45, velocity=95)
        for i in range(16)
    ]
    tracks = []
    # 8 polyphonic synth tracks with EQ + Compressor + hall send
    for i in range(8):
        tracks.append(AudioTrack(
            name=f"Synth {i + 1}",
            kind="instrument",
            instrument=Instrument(kind="synth", osc1="saw", cutoff=1800.0 + i * 200.0, voices=3),
            effects=[Effect(kind="channel_eq"), Effect(kind="compressor")],
            reverb_send=0.15,
            clips=[MidiClip(name="Part", beat=0.0, beats=8.0, notes=notes)],
        ))
    # 4 real-time tape-resampled audio tracks
    for i in range(4):
        tracks.append(AudioTrack(
            name=f"Tape {i + 1}",
            kind="audio",
            clips=[AudioClip(name="Tone", sample_id=sample_id, duration=duration,
                             beat=0.0, algorithm="tape", transpose=(i - 2) * 3)],
        ))
    # 4 bus-routed synth tracks with bus compression
    for i in range(4):
        tracks.append(AudioTrack(
            name=f"BusTrack {i + 1}",
            kind="instrument",
            group="A",
            instrument=Instrument(kind="synth", osc1="square", cutoff=1400.0),
            clips=[MidiClip(name="BusPart", beat=0.0, beats=8.0, notes=notes)],
        ))

    arr = Arrangement(
        bpm=120,
        tracks=tracks,
        groups={"A": GroupBus(name="Bus A", effects=[Effect(kind="compressor")])},
    )
    from audio.engine_graph import Compiler
    from audio.engine_session import EngineSession

    settings = ExportSettings(sample_rate=RATE, tail_seconds=0.0)
    session = EngineSession(ws.samples, RATE)
    try:
        mix = Compiler(ws.samples, RATE).compile(arr, settings)
        session.playing = True
        session.update(mix)
        started = perf_counter()
        out = session.render()
        elapsed = perf_counter() - started
    finally:
        session.close()
    audio_seconds = len(out) / RATE
    speed = audio_seconds / max(elapsed, 1e-6)

    assert audio_seconds >= 3.9
    assert np.abs(out).max() > 0.05
    print(f"\n[Benchmark] 16-track render: {audio_seconds:.2f}s audio in {elapsed:.3f}s ({speed:.1f}x real-time)")
    assert speed >= 6.0, f"16-track render too slow: {speed:.2f}x real-time ({elapsed:.2f}s for {audio_seconds:.2f}s)"
