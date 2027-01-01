"""One project inside the engine: sends what changed, moves the transport and renders to memory."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from time import perf_counter

import numpy as np

from audio.engine_effects import render_response
from audio.engine_graph import Compiler
from audio.engine_plugins import PluginRack
from audio.engine_process import (CLOSE, COMMAND, CREATE, DROP, EVENTS, GRAPH, HALT, INSPECT, LISTEN, PATCH, PERF, PLAY, RENDER, RESPONSE, SAMPLES,
                                  WAVETABLE, Message, shared)
from audio.mixer import finalize

NOTE_ON, NOTE_OFF, ALL_OFF, WHEEL, SAMPLE_ON, POLY_PRESSURE, TOUCH = range(7)
OFFLINE_TIMEOUT = 3600


def click(rate, frequency):
    time = np.arange(round(rate * 0.045)) / rate
    return (0.32 * np.sin(2 * np.pi * frequency * time) * np.exp(-time / 0.009)).astype(np.float32)


class EngineSession:
    def __init__(self, samples, rate, process=None):
        self.process = process or shared()
        self.samples, self.rate = samples, rate
        self.lock = RLock()
        self.key = next(self.process.instances)
        self.events, self.responses, self.sounds = set(), set(), set()
        self.mix = None
        self.mixes = self.seeks = self.cycles = 0
        self.target = self.first = self.last = self.preroll = 0
        self.loop = self.endless = self.click = self.playing = False
        self.fades = 0, 0
        self.sent = self.placed = 0  # graphs handed over, and the one with the latest jump
        self.attached = self.closed = False
        self.process.ask(CREATE, Message().key(self.key).whole(rate)
                         .array(click(rate, 1760), "<f4").array(click(rate, 1174), "<f4"))

    def update(self, mix):
        """Hand a compiled mix to the engine. Only events and responses it does not know yet are sent."""
        with self.lock:
            self.send_mix(mix)

    def send_mix(self, mix):
        events = mix.events()
        for key, item in events.items():
            if key not in self.events:
                self.process.ask(EVENTS, item.message(self.key))
        for key, source in mix.responses.items():
            if key not in self.responses:
                audio = render_response(source, self.samples)
                self.process.ask(RESPONSE, Message().key(self.key, key).array(audio, "<f4"))
        maps = mix.sample_maps()
        for key, item in maps.items():
            if key not in self.sounds:
                self.process.ask(SAMPLES, item.message(self.key))
        for key, path in mix.tables.items():
            if key not in self.sounds:
                self.process.ask(WAVETABLE, Message().key(self.key, key).text(path))
        sounds = maps.keys() | mix.tables.keys()
        gone = self.events - events.keys() | self.responses - mix.responses.keys() | self.sounds - sounds
        self.events, self.responses, self.sounds = set(events), set(mix.responses), sounds
        self.mix = mix
        self.mixes += 1
        self.publish()
        if gone:  # the graphs in use keep their own references
            self.process.send(DROP, Message().key(self.key).array(sorted(gone), "<u8"))

    def publish(self):
        mix, clock = self.mix, self.mix.clock
        message = Message().key(self.key, self.mixes, self.seeks, self.cycles)
        message.whole(mix.frames, self.target, self.first, self.last if self.loop else mix.frames, *self.fades,
                      mix.latency, self.preroll, self.loop, self.endless, self.click, self.playing, mix.mono_master)
        message.array(np.column_stack((clock.beats, clock.times, clock.bpms)), "<f8", 3)
        message.array([(start, 4 / beat, count) for start, (count, beat) in zip(clock.starts, clock.signatures)], "<f8", 3)
        message.whole(len(mix.tracks), len(mix.buses))
        for channel in [*mix.tracks, *mix.buses]:
            channel.write(message)
        message.array(mix.order, "<i8")
        self.sent += 1
        self.process.ask(GRAPH, message)

    # ------------------------------------------------------------------ transport
    def play(self, first=0, *, cycle=None, preroll=0, endless=False, click=False):
        with self.lock:
            self.target, self.preroll, self.endless, self.click, self.playing = first, preroll, endless, click, True
            self.loop = cycle is not None
            self.first, self.last = cycle or (first, 0)
            self.cycles += 1
            self.jump()
            self.process.ask(PLAY, Message().key(self.key))
            self.attached = True

    def jump(self):
        self.seeks += 1
        self.placed = self.sent + 1
        self.publish()

    def seek(self, frame):
        with self.lock:
            self.target, self.preroll = frame, 0
            self.jump()

    def metronome(self, on):
        with self.lock:
            if self.click != on:
                self.click = on
                self.endless |= on
                self.publish()

    def cycle(self, bounds):
        with self.lock:
            self.set_cycle(bounds)

    def set_cycle(self, bounds):
        self.loop = bounds is not None
        if bounds is not None:
            self.first, self.last = bounds
        self.cycles += 1
        self.publish()

    def stop(self):
        """Stop the transport. Live notes and the tails of effects go on."""
        with self.lock:
            self.playing = False
            self.publish()

    def halt(self):
        self.process.ask(HALT)
        self.attached = False

    def reading(self):
        return self.process.readings.get(self.key, (None, 0))[0]

    def position(self):
        """The frame that is heard now, extrapolated between two reports."""
        reading, at = self.process.readings.get(self.key, (None, 0))
        if reading is None or reading["version"] < self.placed:
            return self.target - self.preroll
        frame = int(reading["position"]) - int(reading["preroll"]) - self.mix.latency
        if reading["playing"]:
            frame += round(min(0.1, perf_counter() - at) * self.rate)
        return frame

    def listen(self, since):
        """Return (frame count, the output since the count `since`). Older sound than a second or so is gone."""
        answer = self.process.ask(LISTEN, Message().key(self.key).whole(since))
        head, count = answer.whole(), answer.whole()
        return head, np.frombuffer(answer.view, "<f4", count, answer.at).reshape(-1, 2)

    def inspect(self, node, frames=0):
        """Return (the gain reduction of up to four bands in dB, the latest `frames` of the sound after an insert)."""
        answer = self.process.ask(INSPECT, Message().key(self.key, node).whole(frames))
        reduction = np.frombuffer(answer.view, "<f4", 4)
        answer.at = 16
        answer.whole()
        return reduction, np.frombuffer(answer.view, "<f4", answer.whole(), answer.at)

    def perf(self):
        """Return per-track/bus CPU load, XRun count, and active voice count from the engine."""
        answer = self.process.ask(PERF, Message().key(self.key))
        load = float(np.frombuffer(answer.view, "<f4", 1, answer.at)[0])
        answer.at += 4
        xruns = int(answer.whole())
        voices = int(answer.whole())
        tc = int(answer.whole())
        tracks = np.frombuffer(answer.view, "<f4", tc, answer.at).tolist() if tc > 0 else []
        answer.at += 4 * tc
        bc = int(answer.whole())
        buses = np.frombuffer(answer.view, "<f4", bc, answer.at).tolist() if bc > 0 else []
        return {"load": load, "xruns": xruns, "voices": voices, "tracks": tracks, "buses": buses}

    def patch(self, strip_gains=(), node_params=(), send_gains=()):
        """Send lock-free gain, insert scalar parameter, and send-level updates without rebuilding the graph."""
        if not strip_gains and not node_params and not send_gains:
            return
        message = Message().key(self.key).whole(len(strip_gains))
        for strip_id, left, right in strip_gains:
            message.key(strip_id).real(left, right)
        message.whole(len(node_params))
        for node_id, mix, params in node_params:
            has_mix = mix is not None
            message.key(node_id).whole(int(has_mix)).real(0.0 if not has_mix else float(mix)).whole(len(params))
            for idx, val in params:
                message.whole(idx).real(val)
        if send_gains:
            message.whole(len(send_gains))
            for strip_id, bus_index, level in send_gains:
                message.key(strip_id).whole(bus_index).real(float(level))
        self.process.send(PATCH, message)

    def command(self, kind, strip, *, pitch=0, key=0, frames=0, wait=0, velocity=0.0, gain=1.0, right=None, release=-1.0,
                bend=0.0, depth=0.0, stops=(0, 0), path="", articulation=-1):
        self.process.send(COMMAND, Message().key(self.key).whole(kind).key(strip).whole(pitch, key, frames, wait)
                          .real(velocity, gain, gain if right is None else right, release, bend, depth).key(*stops).text(path).whole(articulation))

    # ------------------------------------------------------------------ offline
    def render(self, solo=-1):
        """Render the current mix from its first frame, faster than real time, and return it."""
        with TemporaryDirectory() as folder:
            path = Path(folder) / "mix.f32"
            self.render_path(path, solo)
            return np.fromfile(path, "<f4").reshape(-1, 2)

    def render_path(self, path, solo=-1):
        """Render the current mix directly to an interleaved stereo float32 file on disk."""
        self.process.ask(RENDER, Message().key(self.key).text(path)
                         .whole(self.mix.latency, self.mix.frames, solo, self.mix.transport_end), OFFLINE_TIMEOUT)

    def close(self):
        self.closed = True
        if self.process.alive:
            self.process.ask(CLOSE, Message().key(self.key))


def render_mix(arrangement, samples, settings, track_index=None, *, process=None, drafts=None, cancelled=None,
               separate=()):
    """The sum before the loudness and peak settings of an export."""
    if not arrangement.duration:
        raise ValueError("Import audio into the arrangement first.")
    session = EngineSession(samples, settings.sample_rate, process)
    rack = PluginRack(samples, session.process, offline=True)
    try:
        mix = Compiler(samples, settings.sample_rate, rack).compile(arrangement, settings, track_index, drafts, cancelled,
                                                                     separate=separate)
        session.playing = True
        session.update(mix)
        return session.render()
    finally:
        rack.close()
        session.close()


def render_arrangement(arrangement, samples, settings, track_index=None, **options):
    return finalize(render_mix(arrangement, samples, settings, track_index, **options), settings)


def _stream_frames(raw_path, first, count):
    """Yield interleaved stereo float32 chunks without loading the whole file into RAM."""
    chunk = 65536
    with open(raw_path, "rb") as handle:
        handle.seek(first * 8)
        remaining = count
        while remaining > 0:
            take = min(chunk, remaining)
            data = np.fromfile(handle, "<f4", 2 * take)
            if not len(data):
                break
            yield data.reshape(-1, 2)
            remaining -= len(data) // 2


def _measure_stream_gain(raw_path, first, count, settings):
    """Compute scalar gain from streaming 2-pass peak (and optional LUFS) measurement."""
    fade_in = min(count, round(settings.fade_in * settings.sample_rate))
    fade_out = min(count, round(settings.fade_out * settings.sample_rate))
    peak = 0.0
    pos = 0
    for block in _stream_frames(raw_path, first, count):
        if settings.channels == 1:
            block = block.mean(axis=1, keepdims=True)
        n = len(block)
        if fade_in and pos < fade_in:
            block = block.copy()
            end = min(n, fade_in - pos)
            block[:end] *= (np.arange(pos, pos + end, dtype=np.float32) / fade_in)[:, None]
        if fade_out and pos + n > count - fade_out:
            block = block.copy()
            start = max(0, count - fade_out - pos)
            idx = np.arange(pos + start, pos + n, dtype=np.float32)
            block[start:] *= ((count - 1 - idx) / fade_out)[:, None]
        local = float(np.max(np.abs(block))) if len(block) else 0.0
        if local > peak:
            peak = local
        pos += n
    gain = 1.0
    if settings.lufs:
        try:
            import pyloudnorm as pyln
        except ImportError as exc:
            raise ValueError("LUFS normalization requires pyloudnorm. Install requirements-loudness.txt.") from exc
        if count <= settings.sample_rate * 300:
            data = np.fromfile(raw_path, "<f4", 2 * count, offset=first * 8).reshape(-1, 2)
            if settings.channels == 1:
                data = data.mean(axis=1, keepdims=True)
            if fade_in:
                data = data.copy()
                data[:fade_in] *= np.linspace(0, 1, fade_in, endpoint=False)[:, None]
            if fade_out:
                if not fade_in:
                    data = data.copy()
                data[-fade_out:] *= np.linspace(0, 1, fade_out, endpoint=False)[::-1, None]
            frames = max(len(data), int(settings.sample_rate * 0.4))
            measurement = np.pad(data, ((0, frames - len(data)), (0, 0)))
            loudness = pyln.Meter(settings.sample_rate).integrated_loudness(measurement)
            if np.isfinite(loudness):
                gain = 10 ** ((settings.lufs_target - loudness) / 20)
                peak *= gain
        else:
            # Streaming approximate RMS-based fallback for extremely long (>5 min) renders to stay bounded in RAM.
            sq_sum, total = 0.0, 0
            for block in _stream_frames(raw_path, first, count):
                if settings.channels == 1:
                    block = block.mean(axis=1, keepdims=True)
                sq_sum += float(np.sum(np.square(block, dtype=np.float64)))
                total += block.size
            if total > 0 and sq_sum > 0:
                rms_db = 10.0 * np.log10(sq_sum / total) - 0.691
                gain = 10 ** ((settings.lufs_target - rms_db) / 20)
                peak *= gain
    ceiling = 10 ** ((-1 if settings.normalize else -3) / 20)
    if peak and (settings.normalize or peak > ceiling):
        gain *= ceiling / peak
    return gain


def render_to_file(arrangement, samples, settings, path, track_index=None, *, bounds=None, process=None,
                   drafts=None, cancelled=None, separate=()):
    """Stream-render an arrangement directly to WAV/FLAC/MP3/OGG without loading the full mix into RAM."""
    import soundfile as sf
    from math import gcd
    from scipy.signal import resample_poly
    from services.storage import replace_file

    if not arrangement.duration:
        raise ValueError("Import audio into the arrangement first.")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    session = EngineSession(samples, settings.sample_rate, process)
    rack = PluginRack(samples, session.process, offline=True)
    with TemporaryDirectory() as folder:
        raw_path = Path(folder) / "mix.f32"
        tmp_out = path.with_name(f".{path.name}.tmp")
        try:
            mix = Compiler(samples, settings.sample_rate, rack).compile(
                arrangement, settings, track_index, drafts, cancelled, separate=separate)
            session.playing = True
            session.update(mix)
            session.render_path(raw_path)
            total_frames = raw_path.stat().st_size // 8
            if bounds is not None:
                first, last = (min(total_frames, max(0, round(arrangement.clock.seconds(b) * settings.sample_rate)))
                               for b in bounds)
                if last <= first:
                    raise ValueError("Select a range within the arrangement.")
            else:
                first, last = 0, total_frames
            count = last - first
            gain = _measure_stream_gain(raw_path, first, count, settings)
            fade_in = min(count, round(settings.fade_in * settings.sample_rate))
            fade_out = min(count, round(settings.fade_out * settings.sample_rate))
            suffix = path.suffix.lower()
            out_rate = settings.sample_rate
            if suffix == ".flac":
                fmt, subtype = "FLAC", ("PCM_16" if settings.bit_depth == 16 else "PCM_24")
            elif suffix == ".mp3":
                fmt, subtype = "MP3", "MPEG_LAYER_III"
                if out_rate > 48000:
                    out_rate = 48000
            elif suffix == ".ogg":
                fmt, subtype = "OGG", "VORBIS"
            else:
                fmt = "WAV"
                subtype = {16: "PCM_16", 24: "PCM_24", 32: "FLOAT"}[settings.bit_depth]
            extra = {"bitrate_mode": "CONSTANT", "compression_level": 0.0} if suffix == ".mp3" else {}
            rng = np.random.default_rng(0) if settings.dither and settings.bit_depth in (16, 24) and fmt in ("WAV", "FLAC") else None
            lsb = 1.0 / (2 ** (settings.bit_depth - 1))
            with sf.SoundFile(tmp_out, "w", out_rate, settings.channels, format=fmt, subtype=subtype, **extra) as out:
                pos = 0
                for block in _stream_frames(raw_path, first, count):
                    if settings.channels == 1:
                        block = block.mean(axis=1, keepdims=True)
                    n = len(block)
                    block = block * gain
                    if fade_in and pos < fade_in:
                        end = min(n, fade_in - pos)
                        block[:end] *= (np.arange(pos, pos + end, dtype=np.float32) / fade_in)[:, None]
                    if fade_out and pos + n > count - fade_out:
                        start = max(0, count - fade_out - pos)
                        idx = np.arange(pos + start, pos + n, dtype=np.float32)
                        block[start:] *= ((count - 1 - idx) / fade_out)[:, None]
                    if suffix == ".mp3" and settings.sample_rate > 48000:
                        common = gcd(48000, settings.sample_rate)
                        block = resample_poly(block, 48000 // common, settings.sample_rate // common, axis=0)
                    if rng is not None:
                        block = block + (rng.random(block.shape) - rng.random(block.shape)) * lsb
                    out.write(np.clip(block, -1.0, 1.0).astype(np.float32, copy=False))
                    pos += n
            replace_file(tmp_out, path)
            return count
        except BaseException:
            tmp_out.unlink(missing_ok=True)
            raise
        finally:
            rack.close()
            session.close()
