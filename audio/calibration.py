"""Measure how late a recording lands, by playing clicks and recording them through the input."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import numpy as np
import soundfile as sf
from scipy.signal import chirp, fftconvolve

from audio.engine_graph import recording_mix
from audio.engine_session import EngineSession
from audio.preview_manager import PreviewManager
from audio.recording import AudioInput

CLICKS = 0.5, 0.95, 1.6, 1.9, 2.55  # seconds; the uneven gaps rule out a match one click too far
LENGTH = 3.4
EARLIEST, LATEST = -0.2, 0.6
PAUSES = 0.05, 0.057, 0.064, 0.071  # one run each, so that they start at different places of a device buffer
NO_SIGNAL = ("The clicks were not heard clearly. Turn up the speakers, check the input in the Recording Panel, "
             "and hold headphones against the microphone.")


def click_sound(rate):
    time = np.arange(round(0.012 * rate)) / rate
    return (chirp(time, 1500, time[-1], 6000) * np.hanning(len(time))).astype(np.float32)


class Clicks:
    """The clicks as one recording, which the transport of the engine plays."""

    def __init__(self, rate):
        self.sound = np.zeros(round(LENGTH * rate), dtype=np.float32)
        click = click_sound(rate)
        for second in CLICKS:
            start = round(second * rate)
            self.sound[start:start + len(click)] = 0.5 * click


def lateness(data, rate, begin):
    """Seconds by which the clicks come late in a recording whose first sample belongs to the song time `begin`."""
    match = np.abs(fftconvolve(data, click_sound(rate)[::-1], mode="valid"))
    floor = np.median(match) + 1e-9
    width = round((LATEST - EARLIEST) * rate)
    windows = np.zeros((len(CLICKS), width))
    for window, second in zip(windows, CLICKS):
        start = round((second - begin + EARLIEST) * rate)
        part = match[max(0, start):max(0, start + width)]
        window[max(0, -start):max(0, -start) + len(part)] = part
    place = int(windows.sum(axis=0).argmax())
    near = windows[:, max(0, place - round(0.002 * rate)):place + round(0.002 * rate)]
    if near.max(axis=1).min() < 12 * floor or near.max(axis=1).min() < 1e-3:
        raise ValueError(NO_SIGNAL)
    return place / rate + EARLIEST


def measure_run(preview, source, channels, pause, wait):
    capture = AudioInput(source, [channels], preview)
    clicks = Clicks(capture.rate)
    with TemporaryDirectory(prefix="aetherforge-") as folder:
        try:
            path = Path(folder) / "clicks.f32"
            np.repeat(clicks.sound[:, None], 2, axis=1).tofile(path)
            session = EngineSession(None, capture.rate)
            session.update(recording_mix(path, len(clicks.sound), capture.rate))
            wait(pause)
            session.play()
            capture.start_take(Path(folder), song=True)
            take = capture.take
            deadline = monotonic() + 3 * LENGTH
            while take.frames < LENGTH * capture.rate and not take.problem and not take.failure:
                if monotonic() > deadline:
                    raise ValueError("The audio device delivered no signal.")
                wait(0.02)
        finally:
            preview.stop()
            if capture.take is None:
                capture.close()
            else:
                paths, problem = capture.finish_take()
            session.halt()
            session.close()
        if problem:
            raise ValueError(f"Could not measure. {problem}")
        data, rate = sf.read(paths[0], dtype="float32", always_2d=True)
    return lateness(data.mean(axis=1), rate, capture.begin - preview.round_trip()), rate


def measure(settings, source, channels, *, wait=sleep):
    """Return the recording correction in input samples and the spread between the runs in seconds."""
    preview = PreviewManager(settings)
    runs = [measure_run(preview, source, channels, pause, wait) for pause in PAUSES]
    late = [seconds for seconds, _ in runs]
    correction = round((min(late) + max(late)) / 2 * runs[0][1])
    return max(-48000, min(48000, correction)), max(late) - min(late)
