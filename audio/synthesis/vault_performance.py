from dataclasses import dataclass
from queue import Empty, SimpleQueue

import numpy as np

from audio.cancellation import check_cancelled
from audio.shimmer import OctaveShimmer
from audio.synthesis.ambient_calls import render_call
from models.vault import MAX_VAULT_SECONDS, MIN_VAULT_BPM, VaultNote, VaultParameters


@dataclass
class Voice:
    note: int
    velocity: int
    start: int
    released: int | None = None


def prepare_calls(sound, rate, samples, cancelled=None):
    layer = next((layer for layer in sound.layers if layer.kind == "ambient_calls" and layer.enabled and not layer.mute), None)
    if layer is None or not layer.events_per_minute:
        return (), 0, 0, 0
    originals = tuple(dict.fromkeys(sample for sample in (layer.sample_id, *layer.sample_pool) if sample))
    rng = np.random.default_rng([sound.seed, 3261])
    frames = max(1, round(layer.event_length * rate))
    base = layer.model_copy(update={"event_detune": 0})
    voices = []
    for sample in originals or (None,) * 4:
        check_cancelled(cancelled)
        data, source_rate = samples.load(sample) if sample else (None, None)
        prepared = render_call(base, frames, rate, rng, data, source_rate, cancelled)
        voices.append(prepared.astype(np.float32))
    return tuple(voices), layer.events_per_minute, layer.event_detune, 10 ** (layer.gain_db / 20)


class VaultPlayer:
    def __init__(self, sound, rate, calls, capture=False):
        self.params = sound.vault_parameters or VaultParameters()
        self.rate = rate
        self.position = 0
        self.voices = {}
        self.release_voices = []
        self.commands = SimpleQueue()
        self.parameter_updates = SimpleQueue()
        self.call_updates = SimpleQueue()
        self.capture = capture
        self.captured = {}
        self.completed = []
        self.next_call = None
        self.last_call = None
        self.playing_calls = []
        self.call_bank, self.call_events, self.call_detune, self.call_gain = calls
        self.minimum_call_gap = round(rate * self.params.call_min_gap)
        self.call_gap = max(1, round(rate * max(self.params.call_min_gap, 60 / max(self.call_events, 0.01))))
        self.rng = np.random.default_rng([sound.seed, 8927])
        phase = 2 * np.pi * np.arange(2048) / 2048
        self.bass_table = (0.48 * np.sin(phase) + 0.25 * np.sin(2 * phase)).astype(np.float32)
        self.upper_wave = np.sin(phase).astype(np.float32)
        self.upper_table = self.upper_wave * (0.19 * self.params.overtone + 0.1 * self.params.texture)
        self.shimmer = OctaveShimmer(rate, 2)
        beat_delay = round(rate * 45 / self.params.bpm)
        self.delays = (round(rate * 0.047), round(rate * 0.078), beat_delay)
        self.room = np.zeros((round(rate * 45 / MIN_VAULT_BPM) + 1024, 2), dtype=np.float32)
        self.previous_output = None

    def update_parameters(self, params):
        table = self.upper_wave * (0.19 * params.overtone + 0.1 * params.texture)
        self.parameter_updates.put((params, table))

    def update_calls(self, calls):
        self.call_updates.put(calls)

    def apply_updates(self):
        changed = False
        while True:
            try:
                self.params, self.upper_table = self.parameter_updates.get_nowait()
                changed = True
            except Empty:
                break
        while True:
            try:
                self.call_bank, self.call_events, self.call_detune, self.call_gain = self.call_updates.get_nowait()
                changed = True
            except Empty:
                break
        if changed:
            self.minimum_call_gap = round(self.rate * self.params.call_min_gap)
            self.call_gap = max(1, round(self.rate * max(self.params.call_min_gap, 60 / max(self.call_events, 0.01))))
            self.delays = (*self.delays[:2], round(self.rate * 45 / self.params.bpm))
            if self.next_call is not None:
                self.next_call = max(self.next_call, self.position)
        return changed

    def enqueue(self, key, note, velocity):
        self.commands.put((key, note, velocity))

    def drain_commands(self):
        while True:
            try:
                key, note, velocity = self.commands.get_nowait()
            except Empty:
                return
            if key is None:
                for active in tuple(self.voices):
                    self.note_off(active)
            elif velocity:
                self.note_on(key, note, velocity)
            else:
                self.note_off(key)

    def note_on(self, key, note, velocity):
        if key in self.voices:
            self.note_off(key)
        if len(self.voices) >= 16:
            self.note_off(next(iter(self.voices)))
        if not self.voices:
            self.next_call = self.position + round(self.rate * 0.12)
            if self.last_call is not None:
                self.next_call = max(self.next_call, self.last_call + self.minimum_call_gap)
        voice = Voice(note, velocity, self.position)
        self.voices[key] = voice
        if self.capture and len(self.completed) + len(self.captured) < 256:
            self.captured[key] = voice

    def note_off(self, key):
        voice = self.voices.pop(key, None)
        if voice is None:
            return
        voice.released = self.position
        self.release_voices.append(voice)
        del self.release_voices[:-16]
        if key in self.captured:
            self.completed.append(self.captured.pop(key))
        if not self.voices:
            self.next_call = None

    def take(self):
        self.drain_commands()
        voices = [*self.completed, *self.captured.values()]
        if not voices:
            return []
        origin = min(voice.start for voice in voices)
        limit = origin + round((MAX_VAULT_SECONDS - self.params.release) * self.rate)
        notes = []
        for voice in sorted(voices, key=lambda item: item.start):
            end = min(self.position if voice.released is None else voice.released, limit)
            if end > voice.start:
                notes.append(VaultNote(note=voice.note, start=(voice.start - origin) / self.rate,
                                       duration=(end - voice.start) / self.rate, velocity=voice.velocity))
        return notes

    def held_envelope(self, age):
        p = self.params
        attack = np.clip(age / p.attack, 0, 1)
        decay = np.clip((age - p.attack - p.hold) / p.decay, 0, 1)
        return attack * (1 - decay * (1 - p.sustain))

    def add_voices(self, bus, frames):
        voices = (*self.voices.values(), *self.release_voices)
        if not voices:
            return
        p = self.params
        notes = np.array([voice.note for voice in voices])[:, None]
        start = np.array([voice.start for voice in voices])[:, None]
        velocity = np.array([voice.velocity for voice in voices])[:, None]
        time = (frames - start) / self.rate
        envelope = self.held_envelope(time)
        if self.release_voices:
            released = np.array([voice.released for voice in self.release_voices])[:, None]
            release_start = len(self.voices)
            held_time = (released - start[release_start:]) / self.rate
            envelope[release_start:] = self.held_envelope(held_time) * np.clip(
                1 - (frames - released) / (self.rate * p.release), 0, 1)
        frequency = (440 * 2 ** ((notes - 69) / 12)).astype(np.float32)
        modulation_phase = 2 * np.pi * 0.19 * time[:, [0, -1]] + 0.13 * notes
        bend = 0.0175 * p.movement * np.sin(modulation_phase)
        modulation = bend[:, :1] + (bend[:, 1:] - bend[:, :1]) * (np.arange(len(frames)) / max(1, len(frames) - 1))
        # Two periodic wavetables keep the callback cost bounded as polyphony increases.
        bass_index = np.floor((frequency * time * 0.5 + modulation) * 2048).astype(np.int64) & 2047
        tone = self.bass_table[bass_index]
        band = (2.01 * frequency < self.rate * 0.46)
        upper_index = np.floor((frequency * time * 2.005 + 2.3 * modulation) * 2048).astype(np.int64) & 2047
        tone += band * self.upper_table[upper_index]
        pan = 0.44 * p.movement * np.sin(2 * np.pi * 0.13 * time[:, :1] + notes)
        gain = 0.19 * (velocity / 127) ** 1.25
        sample = gain * tone * envelope
        bus[:, 0] += np.sum(sample * (1 - np.maximum(pan, 0)), axis=0)
        bus[:, 1] += np.sum(sample * (1 + np.minimum(pan, 0)), axis=0)

    def add_calls(self, bus, frames):
        end = self.position + len(frames)
        while self.call_bank and self.params.activity and self.next_call is not None and self.next_call < end:
            start = self.next_call
            self.next_call += self.call_gap
            if self.rng.random() < self.params.call_probability:
                self.last_call = start
                data = self.call_bank[int(self.rng.integers(len(self.call_bank)))]
                note = min(voice.note for voice in self.voices.values())
                pitch = np.clip(note - self.params.note + self.rng.uniform(-self.call_detune, self.call_detune), -24, 24)
                self.playing_calls.append((start, data, 2 ** (pitch / 12)))
        active = []
        for start, data, speed in self.playing_calls:
            indices = (frames - start) * speed
            valid = (indices >= 0) & (indices <= len(data) - 1)
            positions = indices[valid]
            left = positions.astype(int)
            right = np.minimum(left + 1, len(data) - 1)
            gain = (positions - left)[:, None]
            bus[valid] += self.call_gain * (data[left] * (1 - gain) + data[right] * gain)
            if (end - start) * speed < len(data):
                active.append((start, data, speed))
        self.playing_calls = active

    def process(self, length):
        if not length:
            return np.empty((0, 2), dtype=np.float32)
        changed = self.apply_updates()
        self.drain_commands()
        frames = self.position + np.arange(length)
        bus = np.zeros((length, 2), dtype=np.float32)
        self.release_voices = [voice for voice in self.release_voices
                               if self.position < voice.released + self.params.release * self.rate]
        self.add_voices(bus, frames)
        p = self.params
        if p.space:
            size = len(self.room)
            early, late, echo = [self.room[(frames - delay) % size, ::-1] for delay in self.delays]
            wet = early * 0.4 + late * 0.36 + echo * 0.24
            self.room[frames % size] = bus + wet * 0.49
            bus += wet * (0.65 * p.space)
        if p.shimmer:
            bus += self.shimmer.process(bus) * (0.65 * p.shimmer)
        self.add_calls(bus, frames)
        self.position += length
        result = np.tanh(bus)
        if changed and self.previous_output is not None:
            count = min(64, length)
            result[:count] += (self.previous_output - result[0]) * np.linspace(1, 0, count, dtype=np.float32)[:, None]
            np.clip(result[:count], -1, 1, out=result[:count])
        self.previous_output = result[-1].copy()
        return result

    def callback(self, output, frames, _time, _status):
        for start in range(0, frames, 512):
            target = output[start:start + 512]
            block = self.process(len(target))
            target[:] = block if target.shape[1] == 2 else block.mean(axis=1, keepdims=True)


def render_notes(sound, settings, samples, cancelled=None):
    rate = settings.sample_rate
    length = round(rate * sound.duration) + round(rate * settings.tail_seconds)
    player = VaultPlayer(sound, rate, prepare_calls(sound, rate, samples, cancelled))
    events = []
    for key, note in enumerate(sound.vault_notes):
        start = round(note.start * rate)
        end = max(start + 1, round((note.start + note.duration) * rate))
        events.extend(((start, key, note.note, note.velocity), (end, key, note.note, 0)))
    output = np.empty((length, 2), dtype=np.float32)
    current = 0
    for frame, key, note, velocity in sorted(events) + [(length, None, 0, 0)]:
        frame = min(frame, length)
        for offset in range(current, frame, 512):
            check_cancelled(cancelled)
            count = min(512, frame - offset)
            output[offset:offset + count] = player.process(count)
        if key is not None:
            player.enqueue(key, note, velocity)
        current = frame
    return output
