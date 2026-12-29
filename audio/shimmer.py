import numpy as np
from scipy.signal import lfilter

from audio.cancellation import check_cancelled


class OctaveShimmer:
    def __init__(self, rate, channels, feedback=0.65):
        self.window = max(1024, round(rate * 0.052))
        self.window += self.window % 2
        self.delay = round(rate * 0.17) + self.window
        self.ring = np.zeros((self.delay + self.window + 1024, channels), dtype=np.float32)
        self.position = 0
        self.feedback = feedback
        damping = np.exp(-2 * np.pi * min(4200, rate * 0.35) / rate)
        self.b, self.a = [1 - damping], [1, -damping]
        self.state = np.zeros((1, channels))
        self.input_state = np.zeros((1, channels))

    def process(self, data):
        wet = np.empty_like(data)
        size = len(self.ring)
        for start in range(0, len(data), 512):
            block = data[start:start + 512]
            frames = self.position + np.arange(len(block))
            phase = frames % self.window
            weight = (np.sin(np.pi * phase / self.window) ** 2)[:, None]
            shifted = (self.ring[(frames - self.delay + phase) % size] * weight
                       + self.ring[(frames - self.delay + (phase + self.window // 2) % self.window) % size]
                       * (1 - weight))
            reflection = self.ring[(frames - self.delay + self.window // 4) % size, ::-1]
            combined = 0.84 * shifted + 0.16 * reflection
            filtered, self.state = lfilter(self.b, self.a, combined, axis=0, zi=self.state)
            # Dampen the input as well as the return so octave shifting stays dark.
            source, self.input_state = lfilter(self.b, self.a, block, axis=0, zi=self.input_state)
            self.ring[frames % size] = source + self.feedback * filtered[:, ::-1]
            wet[start:start + len(block)] = filtered
            self.position += len(block)
        return wet


def shimmer_return(data, rate, feedback, cancelled=None):
    processor = OctaveShimmer(rate, data.shape[1], feedback)
    wet = np.empty_like(data)
    for start in range(0, len(data), 8192):
        check_cancelled(cancelled)
        wet[start:start + 8192] = processor.process(data[start:start + 8192])
    return wet
