from queue import Empty, SimpleQueue

import numpy as np


class PlaybackFinished(Exception):
    """Raised by a player after its last block."""


class BufferPlayback:
    """Keep one output stream and exchange rendered audio at its current position."""

    def __init__(self, audio, rate, loop=False):
        self.audio = audio
        self.rate = rate
        self.loop = loop
        self.position = 0
        self.finished = False
        self.updates = SimpleQueue()

    def update(self, audio):
        self.updates.put(audio)

    def mark_finished(self):
        self.finished = True

    def callback(self, output, frames, _time, _status):
        loop = self.loop
        old_audio, old_position = self.audio, self.position
        while True:
            try:
                self.audio = self.updates.get_nowait()
            except Empty:
                break
        if loop:
            self.position %= len(self.audio)
        output.fill(0)
        written = 0
        while written < frames and self.position < len(self.audio):
            count = min(frames - written, len(self.audio) - self.position)
            output[written:written + count] = self.audio[self.position:self.position + count]
            written += count
            self.position += count
            if loop and self.position == len(self.audio):
                self.position = 0
        if self.audio is not old_audio:
            count = min(frames, len(old_audio) - old_position, max(2, round(0.012 * self.rate)))
            if count > 0:
                phase = np.linspace(0, 1, count, dtype=np.float32)[:, None]
                output[:count] = old_audio[old_position:old_position + count] * (1 - phase) + output[:count] * phase
        if not loop and self.position >= len(self.audio):
            raise PlaybackFinished
