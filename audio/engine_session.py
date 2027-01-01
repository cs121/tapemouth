"""One project inside the engine: sends what changed, moves the transport and renders to memory."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from time import perf_counter

import numpy as np

from audio.engine_effects import render_response
from audio.engine_graph import Compiler
from audio.engine_plugins import PluginRack
from audio.engine_process import (CLOSE, COMMAND, CREATE, DROP, EVENTS, GRAPH, HALT, INSPECT, LISTEN, PATCH, PLAY, RENDER, RESPONSE, SAMPLES,
                                  WAVETABLE, Message, shared)
from audio.mixer import finalize

NOTE_ON, NOTE_OFF, ALL_OFF, WHEEL, SAMPLE_ON, POLY_PRESSURE = range(6)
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
                      mix.latency, self.preroll, self.loop, self.endless, self.click, self.playing)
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

    def patch(self, strip_gains=(), node_params=()):
        """Send lock-free gain and insert scalar parameter updates without rebuilding the graph."""
        if not strip_gains and not node_params:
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
            self.process.ask(RENDER, Message().key(self.key).text(path)
                             .whole(self.mix.latency, self.mix.frames, solo, self.mix.transport_end), OFFLINE_TIMEOUT)
            return np.fromfile(path, "<f4").reshape(-1, 2)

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
