"""Plays the selected instrument track live. Its notes run through the inserts and the fader of the track."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Timer

from audio.engine_effects import identity
from audio.engine_graph import CONTROLLERS, EventList, drum_files
from audio.engine_process import EngineError
from audio.engine_session import ALL_OFF, NOTE_OFF, NOTE_ON, POLY_PRESSURE, SAMPLE_ON, TOUCH, WHEEL
from audio.instruments import BEND_RANGE
from audio.sampler import MAPS
from audio.stream_cache import cache_for
from models.arrangement import CONTROLS, NEUTRAL, TOUCH_RANGE


def loudness(velocity):
    return (velocity / 127) ** 1.4


class LiveInstrument:
    """`attach` returns the engine session that contains the track and opens the device when it is still closed."""

    def __init__(self, samples, attach):
        self.samples, self.attach = samples, attach
        self.instrument = self.strip = self.plugin = self.session = None
        self.drums = {}  # group: strip, while the drums of the kit have their own channels
        self.error = None
        self.wheels = {name: NEUTRAL.get(name, 0.0) for name in CONTROLS}
        self.pitches = {}
        self.strokes = Counter()
        self.executor = ThreadPoolExecutor(1, thread_name_prefix="AetherForge live notes")
        self.background = ThreadPoolExecutor(1, thread_name_prefix="AetherForge drum kit")
        self.preparing = None
        self.closed = False

    def set_instrument(self, instrument, strip=None, plugin=None, drums=None):
        if strip != self.strip or (drums or {}) != self.drums:
            self.all_off()
        self.plugin = plugin if plugin and plugin.enabled else None
        self.instrument, self.strip, self.drums = instrument, strip, drums or {}

    def open(self):
        """Raises EngineError without an audio device."""
        session = self.session
        if session is None or not (session.attached and session.process.alive and session.process.device):
            self.session = self.attach()
        return self.session

    # ------------------------------------------------------------------ wheels
    def wheel(self, name, value):
        """Pitch bend from -1 to 1, the others from 0 to 1. Also called on the MIDI thread."""
        self.wheels[name] = value
        if self.session is not None and self.strip is not None:
            self.send(WHEEL, bend=BEND_RANGE * self.wheels["pitch_bend"], gain=self.wheels["expression"] ** 2,
                      depth=min(1.0, sum(self.wheels[name] for name in ("modulation", "aftertouch", "breath"))),
                      key=CONTROLLERS.get(name, 0), velocity=value)

    def touch(self, key, bend, pressure, slide):
        """Move a single note, or one that is about to begin."""
        if self.session is not None and self.strip is not None and self.synthetic:
            self.send(TOUCH, key=self.number(key), bend=TOUCH_RANGE * bend, depth=pressure, gain=slide)

    def poly_pressure(self, pitch, value):
        """Per-note polyphonic aftertouch (0..1). Also called on the MIDI thread."""
        if self.session is not None and self.strip is not None and 0 <= pitch <= 127:
            self.send(POLY_PRESSURE, pitch=pitch, velocity=max(0.0, min(1.0, float(value))))

    # ------------------------------------------------------------------- notes
    @staticmethod
    def number(key):
        return identity(key) >> 1

    def send(self, kind, **values):
        try:
            self.session.command(kind, values.pop("strip", self.strip), **values)
        except EngineError as exc:
            self.error = str(exc)

    @property
    def synthetic(self):
        """The engine makes the sound itself."""
        return self.plugin is not None or self.instrument.kind != "drums"

    @property
    def loading(self):
        """The recordings of a new patch are still being unpacked."""
        return (self.plugin is None and self.instrument.kind == "sampler"
                and MAPS.ready(self.instrument, self.samples) is None)

    def note_on(self, key, pitch, velocity=96, seconds=0.0, delay=0.0):
        if self.instrument is None or not 0 <= pitch <= 127:
            return
        if self.loading:
            self.prepare_samples()
            return
        session = self.open()
        rate, number = session.rate, self.number(key)
        strip = self.drums.get(self.instrument.group_of(pitch), self.strip) if self.drums else self.strip
        self.pitches[key] = pitch, strip
        if self.synthetic:
            note = dict(strip=self.strip, pitch=pitch, key=number, velocity=velocity / 127, gain=loudness(velocity),
                        frames=round(seconds * rate), wait=round(delay * rate))
            if self.plugin is None and self.instrument.kind == "sampler" and self.instrument.sample_map is not None:
                note["articulation"] = self.instrument.sample_map.switches.get(pitch, -1)
            if self.plugin is None or not (delay or seconds):
                self.send(NOTE_ON, **note)
                return
            Timer(delay, self.send, (NOTE_ON,), note).start()
            Timer(delay + seconds, self.note_off, (key,)).start()
            return
        # A recording that is not in the cache yet is prepared off the interface thread.
        self.executor.submit(self.play_samples, self.instrument, strip, number, pitch, velocity, delay, rate)

    def play_samples(self, instrument, strip, number, pitch, velocity, delay, rate):
        try:
            stops = [0, 0]
            for note in getattr(instrument.drum_kit.piece(pitch) if instrument.recorded else None, "stops", ()):
                stops[note // 64] |= 1 << note % 64
            for path, left, right in self.files(instrument, pitch, velocity, rate):
                self.send(SAMPLE_ON, strip=strip, pitch=pitch, key=number, path=path, gain=left, right=right,
                          wait=round(delay * rate), stops=stops)
                stops = [0, 0]  # the other microphones of this stroke must not cut the first
        except (OSError, ValueError) as exc:
            self.error = str(exc)

    def files(self, instrument, pitch, velocity, rate):
        """Return [(file, left, right)] of a stroke."""
        events = EventList(cache_for(self.samples))
        stroke = self.strokes[pitch]
        self.strokes[pitch] += 1
        level = 1 if instrument.recorded else loudness(velocity)
        return [(events.files[number], left * level, right * level) for (number, _), left, right in
                drum_files(events, instrument, pitch, velocity, stroke, rate, self.samples)]

    def note_off(self, key):
        pitch, strip = self.pitches.pop(key, (0, None))
        if strip is None or self.session is None:
            return
        if self.instrument is not None and not self.synthetic:  # after a note that is still being prepared
            self.executor.submit(self.send, NOTE_OFF, strip=strip, pitch=pitch, key=self.number(key))
        else:
            self.send(NOTE_OFF, strip=strip, pitch=pitch, key=self.number(key))

    def play_note(self, pitch, velocity=96, seconds=0.35, delay=0.0):
        """Play one note of a known length, `delay` seconds from now."""
        self.note_on(("audition", pitch), pitch, velocity, seconds, delay)

    def follow(self):
        """Unpack the recordings of a sampler as soon as its track is selected."""
        if self.instrument is not None and self.loading:
            self.prepare_samples()

    def warm_up(self, pitches):
        """Prepare the visible octave so that the first key sounds at once."""
        instrument, rate = self.instrument, 48000 if self.session is None else self.session.rate
        if instrument is None or self.synthetic:
            return
        if instrument.recorded:
            if self.preparing != (instrument.drum_kit, instrument.tune, rate):
                self.preparing = instrument.drum_kit, instrument.tune, rate
                self.background.submit(self.prepare_kit, instrument, rate)
            return
        for pitch in pitches:
            self.executor.submit(self.prepare, instrument, pitch, rate)

    def prepare_samples(self):
        """Unpack the recordings of the sampler in the background. Keys stay silent until then."""
        if self.preparing is not self.instrument:
            self.preparing = self.instrument
            self.error = f"Loading the recordings of {self.instrument.patch}…"
            self.background.submit(self.load_samples, self.instrument)

    def load_samples(self, instrument):
        try:
            MAPS.load(instrument, self.samples)
            self.error = f"{instrument.patch} is ready"
        except (OSError, RuntimeError, ValueError) as exc:
            self.error = str(exc)
        if self.preparing is instrument:
            self.preparing = None

    def prepare_kit(self, instrument, rate):
        """Unpack every stroke of a recorded kit once, so that later none of them comes late."""
        kit, events = instrument.drum_kit, EventList(cache_for(self.samples))
        strokes = [(turn, piece.note, layer.high) for piece in kit.pieces for layer in piece.layers
                   for turn in range(len(layer.hits))]
        try:
            for turn, pitch, velocity in sorted(strokes, key=lambda stroke: (stroke[0], stroke[2] < 60)):
                if self.closed or self.instrument is None or self.instrument.drum_kit is not kit:
                    self.preparing = None
                    return
                drum_files(events, instrument, pitch, velocity, turn, rate, self.samples)
        except (OSError, ValueError) as exc:
            self.error = str(exc)

    def prepare(self, instrument, pitch, rate):
        try:
            self.files(instrument, pitch, 96, rate)
        except (OSError, ValueError) as exc:
            self.error = str(exc)

    def all_off(self):
        self.pitches.clear()
        if self.session is not None and self.strip is not None and self.session.process.alive:
            for strip in (self.strip, *self.drums.values()):
                self.send(ALL_OFF, strip=strip)

    def close(self):
        self.all_off()
        self.closed = True
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.background.shutdown(wait=False, cancel_futures=True)
        self.session = None
