from math import gcd
from queue import Empty, SimpleQueue

import numpy as np
from scipy.signal import resample_poly

from audio.synthesis.euclidean_drone import hit_steps


def load_pads(kit, samples, rate, channels=2):
    loaded = {}
    pads = []
    for pad in kit.pads:
        variants = []
        for sample_id in pad.samples:
            if sample_id not in loaded:
                audio, source_rate = samples.load(sample_id)
                if source_rate != rate:
                    common = gcd(source_rate, rate)
                    audio = resample_poly(audio, rate // common, source_rate // common, axis=0)
                if audio.shape[1] != channels:
                    audio = (audio.mean(axis=1, keepdims=True) if channels == 1
                             else np.repeat(audio, 2, axis=1))
                loaded[sample_id] = audio.astype(np.float32, copy=False)
            variants.append(loaded[sample_id])
        pads.append(variants)
    return pads


def render_pattern(kit, pads, rate):
    frames = round(kit.bars * 4 * 60 * rate / kit.bpm)
    mix = np.zeros((frames, 2), dtype=np.float32)
    for pad, variants in zip(kit.pads, pads):
        if not variants:
            continue
        for hit, step in enumerate(hit_steps(pad.rhythm)):
            position = round(frames * step / pad.rhythm.steps)
            audio = variants[hit % len(variants)]
            # Fold tails over the loop boundary, including long one-shots.
            offset = 0
            while offset < len(audio):
                take = audio[offset:offset + frames - position]
                mix[position:position + len(take)] += take * 0.7
                offset += len(take)
                position = 0
    return np.clip(mix, -1, 1, out=mix)


class SlicePlayer:
    def __init__(self, pads):
        self.pads = pads
        self.notes = SimpleQueue()
        self.round_robin = [0] * len(pads)
        self.voices = []

    def trigger(self, pad, velocity):
        if 0 <= pad < len(self.pads) and velocity:
            self.notes.put((pad, velocity))

    def callback(self, output, frames, _time, _status):
        output.fill(0)
        for _ in range(128):
            try:
                pad, velocity = self.notes.get_nowait()
            except Empty:
                break
            if variants := self.pads[pad]:
                index = self.round_robin[pad]
                self.round_robin[pad] = (index + 1) % len(variants)
                self.voices.append((variants[index], 0, velocity / 127 * 0.7))
        continuing = []
        for audio, offset, gain in self.voices[-32:]:
            piece = audio[offset:offset + frames]
            output[:len(piece)] += piece * gain
            if offset + frames < len(audio):
                continuing.append((audio, offset + frames, gain))
        self.voices = continuing
        np.clip(output, -1, 1, out=output)
