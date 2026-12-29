"""Sound for the tests: what the engine plays and records."""

from time import monotonic, sleep

import numpy as np
from PySide6.QtWidgets import QApplication

from audio.engine_process import shared
from audio.engine_session import render_mix
from models.arrangement import Arrangement, AudioTrack
from models.preset import ExportSettings

RATE = 48000


def listen(window, seconds, sound=None):
    """Let the audio device play the next seconds while it records `sound`."""
    view, deadline = window.arrangement, monotonic() + 20
    while (view.live_render.worker is not None or view.live_render.timer.isActive()) and monotonic() < deadline:
        QApplication.processEvents()
        sleep(0.002)
    view.live.executor.submit(int).result()  # strokes that are still being prepared
    return shared().advance(round(seconds * RATE), sound)


def render_region(clip, instrument, seconds_per_beat, rate, samples=None):
    track = AudioTrack(name="Test", kind="instrument", instrument=instrument, clips=[clip])
    model = Arrangement(bpm=60 / seconds_per_beat, tracks=[track])
    return np.array(render_mix(model, samples, ExportSettings(sample_rate=rate, tail_seconds=1)))
