"""The sound output of the application. Everything that sounds goes through the audio engine, which owns the device."""

from math import gcd
import os
from threading import Event, RLock, Thread
from time import sleep

import numpy as np
from scipy.signal import chirp, fftconvolve, resample_poly

from audio.buffer_playback import BufferPlayback, PlaybackFinished
from audio.devices import STANDARD, AudioSettings, split_label
from audio.engine_process import FEED, FEED_STOP, PING, EngineError, Message, shared
from audio.stream_cache import as_stereo

AHEAD = 0.03  # seconds of computed sound that wait in the engine
BLOCK = 256
LONGEST_WAY = 16000  # samples, as in Effect.round_trip


def click_sound(rate):
    time = np.arange(round(0.012 * rate)) / rate
    return (chirp(time, 1500, time[-1], 6000) * np.hanning(len(time))).astype(np.float32)


def converted(data, rate, target):
    """Fit a finished sound to the rate of the open device."""
    audio = as_stereo(np.asarray(data, dtype=np.float32).reshape(len(data), -1))
    if rate != target:
        common = gcd(int(rate), int(target))
        audio = resample_poly(audio, int(target) // common, int(rate) // common, axis=0).astype(np.float32)
    return np.ascontiguousarray(audio)


class Feed:
    """Computes sound on a thread, shortly before the engine needs it."""

    def __init__(self, process, rate, channels, callback, finished):
        self.process, self.rate, self.channels = process, rate, channels
        self.callback, self.finished = callback, finished
        self.stopped = Event()
        self.thread = Thread(target=self.run, name="AetherForge preview", daemon=True)
        self.thread.start()

    def run(self):
        ahead = max(2 * BLOCK, round(AHEAD * self.rate))
        waiting, playing = 0, True
        try:
            while not self.stopped.is_set() and (playing or waiting):
                if playing and waiting < ahead:
                    block = np.zeros((BLOCK, self.channels), dtype=np.float32)
                    try:
                        self.callback(block, BLOCK, None, None)
                    except PlaybackFinished:
                        playing = False
                    audio = np.clip(as_stereo(block), -1, 1)
                else:
                    sleep(BLOCK / self.rate / 2)
                    audio = ()
                waiting = self.process.ask(FEED, Message().array(audio, "<f4")).whole()
        except EngineError:
            pass
        if not self.stopped.is_set() and self.finished:
            self.finished()

    def close(self):
        self.stopped.set()
        if self.process.alive:
            self.process.ask(FEED_STOP)


class PreviewManager:
    def __init__(self, settings=None):
        self.settings = settings or AudioSettings()
        self.lock = RLock()
        self.source = ""  # label of the input that is open for recording
        self.feed = None
        self.playback = None
        self.underruns = 0
        self.attaching = False  # the device opens for live notes, nothing starts to play

    # ------------------------------------------------------------------ device
    @property
    def device(self):
        """What the driver reported when it was opened, or None while it is closed."""
        process = shared()
        return process.device

    @property
    def input(self):
        return self.source or self.settings.hardware_input

    def open(self, rate=48000):
        """Open the chosen output, unless it is open already, and return its sample rate."""
        with self.lock:
            process = shared()
            wanted = self.settings.output, self.settings.blocksize, self.settings.first_output, self.input, self.settings.hardware_input, rate
            if process.device is not None and process.opened == wanted:
                return round(process.device["rate"])
            if stand_in := os.environ.get("AETHERFORGE_AUDIO"):
                process.open_device(stand_in.capitalize(), rate=rate, buffer=self.settings.blocksize,
                                    wide=bool(self.settings.hardware_input))
            else:
                self.open_driver(process, rate)
            process.opened = wanted
            return round(process.device["rate"])

    def open_driver(self, process, rate):
        driver, name = split_label(self.settings.output)
        source_driver, source = split_label(self.input)
        if source and driver and source_driver != driver:
            raise EngineError("Choose the same driver for input and output in Settings → Audio.")
        available = {entry["driver"] for entry in process.devices() if not entry["input"]}
        drivers = [driver or source_driver] if driver or source else [d for d in STANDARD if d in available] or [""]
        failure = None
        for candidate in drivers:
            for wanted_rate, size in ((rate, self.settings.blocksize), (rate, 0), (48000, 0), (44100, 0)):
                try:
                    process.open_device(candidate, name, wanted_rate, size, self.settings.first_output, source,
                                        bool(self.settings.hardware_input))
                    return
                except EngineError as exc:
                    if not process.alive:
                        raise
                    failure = failure or exc
        raise failure

    def close(self):
        """Release the device, for example to open the control panel of its driver."""
        with self.lock:
            self.stop()
            process = shared()
            process.close_device()
            process.device = None

    def latency(self):
        """Seconds between a frame leaving the engine and being heard."""
        device = shared().device
        return device["latency"] / device["rate"] if device else 0.0

    def round_trip(self):
        """Seconds between a frame leaving the engine and coming back through the input, as the driver reports it."""
        device = shared().device
        return (device["latency"] + device.get("input_latency", 0)) / device["rate"] if device else 0.0

    def measure_way(self, output, source, wait=sleep):
        """Samples until a click that leaves through `output` is back on the input `source`, both counted from 0."""
        if not self.settings.hardware_input:
            raise ValueError("Choose an input for hardware inserts in Settings → Audio first.")
        rate = self.open(48000)
        click, length = 0.5 * click_sound(rate), round(0.5 * rate)
        process = shared()
        process.ask(PING, Message().whole(output, source, length).array(click, "<f4"))
        for _ in range(100):
            wait(0.02)
            answer = process.ask(PING, Message().whole(output, source, 0).array((), "<f4"))
            heard = np.frombuffer(answer.view, "<f4", answer.whole(), answer.at)
            if len(heard):
                break
        else:
            raise ValueError("The audio device delivered no signal.")
        match = np.abs(fftconvolve(heard, click[::-1], mode="valid"))
        place = int(match.argmax())
        if match[place] < 12 * np.median(match) + 1e-4 * np.sum(click ** 2):
            raise ValueError("The click did not come back. Check the cables, the chosen channels and the level of the device.")
        if place > LONGEST_WAY:
            raise ValueError("The sound takes too long to come back.")
        return place

    # ------------------------------------------------------------------ sound
    def arrangement_settings(self, settings):
        """The settings with the sample rate of the device."""
        return settings.model_copy(update={"sample_rate": self.open(settings.sample_rate), "channels": 2})

    def play(self, data, rate, loop=False):
        with self.lock:
            target = self.open(rate if self.playback is None and rate >= 44100 else 48000)
            player = BufferPlayback(converted(data, rate, target), target, loop)
            self.start_output(target, 2, player.callback, player.mark_finished)

    def start_output(self, rate, channels, callback, finished=None):
        """Play what `callback(output, frames, time, status)` computes, as long as it does not finish."""
        with self.lock:
            self.close_output()
            if self.open(rate) != rate:
                raise EngineError(f"The output does not run at {rate} Hz.")
            self.feed = Feed(shared(), rate, channels, callback, finished)

    def close_output(self):
        if self.feed is not None:
            feed, self.feed = self.feed, None
            feed.close()

    def start_arrangement(self, playback):
        with self.lock:
            self.close_output()
            playback.start()
            self.playback = playback

    def stop(self):
        if self.attaching and self.feed is None and self.playback is None:
            return
        with self.lock:
            self.close_output()
            if self.playback is not None:
                playback, self.playback = self.playback, None
                playback.stop()
