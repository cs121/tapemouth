from collections import deque
from contextlib import ExitStack
import os
from pathlib import Path
from queue import Empty, SimpleQueue
from tempfile import NamedTemporaryFile
from threading import Event, RLock, Thread
from time import time

import numpy as np
import soundfile as sf

from audio.engine_process import INPUT, Message, shared
from models.arrangement import MAX_ARRANGEMENT_SECONDS, MAX_SOURCE_FRAMES

BUFFER_SECONDS = 10  # how long the disk may stall before a take ends


def interrupted_takes(directory):
    """Takes that a crash or an error left behind, oldest first, as (path, seconds)."""
    takes = []
    for path in directory.glob("take-*.wav"):
        try:
            os.rename(path, path)  # refused on Windows while another window of the program still records
            info, changed = sf.info(path), path.stat().st_mtime
        except (OSError, RuntimeError):
            continue
        if info.frames and (os.name == "nt" or time() - changed > 5):
            takes.append((changed, path, info.duration))
    return [(path, seconds) for _, path, seconds in sorted(takes)]


class DiskTake:
    """One bounded queue and writer keep every destination on the same frame."""

    def __init__(self, directory, rate, widths):
        directory.mkdir(parents=True, exist_ok=True)
        self.widths = widths
        self.paths = []
        try:
            for _ in widths:
                with NamedTemporaryFile(prefix="take-", suffix=".wav", dir=directory, delete=False) as file:
                    self.paths.append(Path(file.name))
        except OSError:
            for path in self.paths:
                path.unlink(missing_ok=True)
            raise
        self.rate = rate
        self.limit = min(rate * MAX_ARRANGEMENT_SECONDS, MAX_SOURCE_FRAMES)
        self.frames = 0
        self.problem = None
        self.failure = None
        self.written = 0
        self.pending = SimpleQueue()
        self.done = Event()
        self.thread = Thread(target=self.write, name="AetherForge disk recording")
        self.thread.start()

    def push(self, block, overflow=False):
        if self.problem or self.failure or self.frames >= self.limit:
            return
        length = min(len(block), self.limit - self.frames)
        if self.frames + length - self.written > BUFFER_SECONDS * self.rate:
            self.problem = "The disk writer could not keep up. Saved the recorded prefix."
            return
        self.pending.put(block[:length].copy())
        self.frames += length
        if overflow:
            self.problem = "The input device reported dropped samples. Saved the recorded take."

    def write(self):
        try:
            with ExitStack() as stack:
                outputs = [stack.enter_context(sf.SoundFile(path, mode="w", samplerate=self.rate,
                                                            channels=width, format="WAV", subtype="PCM_24"))
                           for path, width in zip(self.paths, self.widths)]
                while True:
                    try:
                        block = self.pending.get(timeout=0.05)
                    except Empty:
                        if self.done.is_set():
                            break
                        continue
                    first = 0
                    for output, width in zip(outputs, self.widths):
                        output.write(np.ascontiguousarray(block[:, first:first + width]))
                        first += width
                    self.written += len(block)
        except (OSError, RuntimeError, ValueError) as exc:
            self.failure = str(exc)

    def finish(self):
        self.done.set()
        self.thread.join()
        if self.failure is not None:
            raise OSError(f"Could not finish recording. Recovery files: {self.paths[0].parent}\n{self.failure}")
        if not self.frames:
            for path in self.paths:
                path.unlink(missing_ok=True)
            raise ValueError("No input samples were recorded.")
        return self.paths


class AudioInput:
    """The armed inputs. The engine records them together with the song position, so a take lands where it was played."""

    HISTORY = 2  # seconds that are kept, because a take starts with the song and not with its button

    def __init__(self, source, routes, preview, *, monitors=(), sound=None):
        """`routes` holds the channels per track. `monitors` names the strips through which they are heard."""
        self.preview = preview
        self.widths = tuple(map(len, routes))
        self.channels = tuple(channel for route in routes for channel in route)
        if not routes or any(width not in (1, 2) for width in self.widths) or min(self.channels) < 0:
            raise ValueError("Choose a mono or stereo input per track.")
        self.lock = RLock()
        self.take = self.begin = None
        self.waiting = False
        self.frames = 0
        self.history = deque()
        preview.source = source
        try:
            self.rate = preview.open()
        except ValueError:
            preview.source = ""
            raise
        self.recent = np.zeros(round(self.rate * 0.13), dtype=np.float32)  # for the tuner
        self.levels = np.zeros(2, dtype=np.float32)
        self.channel_peaks = np.zeros(len(self.channels), dtype=np.float32)
        self.overloads = np.zeros(len(self.channels), dtype=bool)
        self.clipped = False
        self.process = shared()
        self.process.on_input = self.receive
        message = Message().key(sound.key if monitors else 0).array(self.channels, "<i8").whole(len(monitors))
        for strip, route in zip(monitors, routes):
            message.key(strip).whole(route[0], route[-1]).real(1.0)
        self.process.ask(INPUT, message)

    def receive(self, block):
        """Called on the connection's thread about sixty times a second."""
        data = block.data
        if data.shape[1] != len(self.channels):
            return  # sent before the inputs were changed
        stamp, song, rolling = block.end
        with self.lock:
            entry = self.frames, data, song - stamp if rolling else None
            self.frames += len(data)
            self.measure(data)
            self.history.append(entry)
            while self.history[0][0] < self.frames - self.HISTORY * self.rate:
                self.history.popleft()
            if self.take is not None:
                self.store(*entry, block.lost)

    def store(self, first, data, offset, lost=False):
        if self.waiting:
            if offset is None:
                return
            self.waiting, self.begin = False, (first + offset) / self.rate
        self.take.push(data, lost)

    def measure(self, data):
        peak = np.max(np.abs(data), axis=0)
        decay = 0.03 ** (len(data) / self.rate)
        self.channel_peaks = np.maximum(self.channel_peaks * decay, peak)
        self.overloads |= peak >= 0.9999
        self.clipped |= bool(np.any(self.overloads))
        if len(peak) > 2:
            peak = np.array([peak[::2].max(), peak[1::2].max()])
        self.levels = np.maximum(self.levels * decay, peak)
        self.recent = np.concatenate((self.recent, data[:, 0]))[-len(self.recent):]

    def start_take(self, directory, song=False):
        """Record from now on or, with `song`, from the moment the running song started."""
        with self.lock:
            self.clipped = False
            self.overloads.fill(False)
            self.take, self.begin, self.waiting = DiskTake(directory, self.rate, self.widths), None, song
            if song:
                run = []
                for entry in reversed(self.history):
                    if entry[2] is None or run and entry[2] != run[-1][2]:
                        break
                    run.append(entry)
                for entry in reversed(run):
                    self.store(*entry)

    def close(self):
        """Stop listening. The device goes on without its input, so the microphone is free again."""
        self.process.on_input = None
        self.preview.source = ""
        if self.process.alive:
            self.process.ask(INPUT, Message().key(0).array((), "<i8").whole(0))
            self.preview.open(self.rate)

    def finish_take(self):
        warning = None
        with self.lock:
            take, self.take = self.take, None
        try:
            self.close()
        except (OSError, ValueError) as exc:
            warning = f"Input closed with an error: {exc}"
        return take.finish(), take.problem or warning
