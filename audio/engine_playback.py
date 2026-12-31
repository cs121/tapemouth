"""The project as it sounds: one session of the engine that lives as long as the window, and its transport."""

from threading import RLock

import numpy as np

from audio.engine_effects import identity
from audio.engine_graph import Compiler
from audio.engine_plugins import PluginRack
from audio.engine_process import PLAY, Message
from audio.engine_session import EngineSession

FIRST_BUS = 257  # native/engine.h: tracks from 0, buses from here, and the output right after the last track


def track_strip(track, row):
    return identity(("track", track.uid or row))


class ProjectSound:
    """Keeps the engine in step with the project. Mixes are compiled on worker threads, one at a time."""

    def __init__(self, samples, preview):
        self.samples, self.preview = samples, preview
        self.lock = RLock()
        self.session = self.compiler = self.settings = None
        self.order = []

    @property
    def active(self):
        return self.session is not None and self.session.process.alive and self.session.mix is not None

    @property
    def ready(self):
        """Whether live notes can start at once: the device is open and the plug-ins of the project are loaded."""
        return self.active and self.session.process.device is not None

    def compile(self, model, settings, cancelled=None, drafts=None):
        """Return (session, mix) for the device's sample rate."""
        with self.lock:
            rate = settings.sample_rate
            if self.session is None or not self.session.process.alive or self.session.rate != rate:
                self.close()
                session = EngineSession(self.samples, rate)
                self.compiler = Compiler(self.samples, rate, PluginRack(self.samples, session.process))
                self.session = session
            self.compiler.plugins.begin()
            mix = self.compiler.compile(model, settings, drafts=drafts, cancelled=cancelled)
            return self.session, mix

    def sync(self, model, settings, cancelled=None, drafts=None):
        """Let the engine play the current state of the project. A running song goes on without a gap."""
        with self.lock:
            session, mix = self.compile(model, settings, cancelled, drafts)
            session.update(mix)
            self.compiler.plugins.drop_unused()
            self.settings, self.order = settings, [track_strip(track, row) for row, track in enumerate(model.tracks)]
            return session

    def update_controls(self, model):
        """Apply faders and effects at once. Returns False when the notes or regions have to be looked at again."""
        if not self.active or not self.lock.acquire(blocking=False):
            return False
        try:
            if self.order != [track_strip(track, row) for row, track in enumerate(model.tracks)]:
                return False
            self.compiler.plugins.may_start = False  # that takes seconds, so the complete update does it in the background
            self.session.update(self.compiler.compile(model, self.settings, keep=True))
            return True
        except ValueError:  # such as a blocked plug-in: the complete update reports it
            return False
        finally:
            self.compiler.plugins.may_start = True
            self.lock.release()

    def attach(self, model, settings):
        """Make the tracks sound while the transport stands still, for live playing and monitoring."""
        with self.lock:
            self.preview.attaching = True
            try:
                settings = self.preview.arrangement_settings(settings)
            finally:
                self.preview.attaching = False
            if not self.active or self.session.rate != settings.sample_rate:
                self.sync(model, settings)
            if not self.session.attached:
                self.session.process.ask(PLAY, Message().key(self.session.key))
                self.session.attached = True
            return self.session

    def plugin(self, spec, place):
        return self.compiler.plugins.find(spec, place, self.session.rate) if self.active else None

    @property
    def plugins_busy(self):
        """True while a plug-in is being loaded or builds its window. No other one answers meanwhile."""
        session = self.session
        return session is not None and session.process.long_requests > 0

    def close(self):
        with self.lock:
            if self.session is not None:
                self.compiler.plugins.close()
                self.session.close()
            self.session = self.compiler = None


class EnginePlayback:
    """A running transport. Created stopped; the output starts it."""

    def __init__(self, session, settings, start, *, cycle=None, preroll=0, endless=False, click=False):
        self.session, self.settings = session, settings
        self.begin = dict(first=start, cycle=cycle, preroll=preroll, endless=endless, click=click)

    def start(self):
        self.session.play(**self.begin)

    def stop(self):
        if self.session.process.alive and not self.session.closed:
            self.session.stop()

    @property
    def prepared(self):
        return self.session.mix

    @property
    def finished(self):
        reading = self.session.reading()
        return not self.session.process.alive or self.session.closed or bool(
            reading is not None and self.session.playing and reading["finished"])

    @property
    def loop(self):
        return self.session.loop

    @property
    def first(self):
        return self.session.first

    @property
    def last(self):
        return self.session.last if self.session.loop else self.prepared.frames

    def transport_frame(self):
        return self.session.position()

    @property
    def underruns(self):
        reading = self.session.reading()
        return 0 if reading is None else int(reading["underruns"])

    @property
    def levels(self):
        """Peaks of every track and, in the last row, of the stereo output."""
        reading, count = self.session.reading(), len(self.prepared.tracks) + 1
        return np.zeros((count, 2), np.float32) if reading is None else reading["levels"][:2 * count].reshape(-1, 2)

    def drum_level(self, row, group):
        place = self.prepared.drums.get((row, group))
        return (0, 0) if place is None else tuple(self.levels[place])

    def bus_level(self, name):
        reading, row = self.session.reading(), self.prepared.names.get(name)
        return (0, 0) if reading is None or row is None else tuple(reading["levels"][2 * (FIRST_BUS + row):][:2].tolist())

    def seek(self, frame):
        self.session.seek(max(0, frame))

    def set_cycle(self, bounds):
        self.session.cycle(bounds)

    def set_metronome(self, model, recording=False):
        self.session.metronome(model.metronome or recording)
