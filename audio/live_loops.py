"""Scene playback. Prepare the next cycle on a worker and switch buffers on its downbeat."""

from queue import Empty, SimpleQueue

import numpy as np

from audio.engine_session import render_mix


def scene_regions(model, active, bar, bars):
    clock = model.clock
    start, end = clock.downbeat(bar), clock.downbeat(bar + bars)
    copies = []
    for row, column in sorted(active.items()):
        region = model.tracks[row].cells.get(column)
        if region is None:
            continue
        clip = region.model_copy(deep=True, update={"beat": start, "loop_beats": 0, "mute": False})
        length = model.clip_beats(clip)
        if length < end - start - 1e-8:
            clip.loop_beats = end - start
        elif length > end - start + 1e-8:
            if clip.is_midi:
                clip = clip.cropped(clip.offset, clip.offset + end - start, start)
            else:
                clip = clip.cropped(clip.source_start, clip.source_start + clock.span(start, end), start)
        copies.append((row, clip))
    if not copies:
        raise ValueError("Choose a populated cell or scene first.")
    return copies


def render_scene(model, active, bar, bars, samples, settings, cancelled=None):
    for track in model.tracks:
        track.clips = []
    for row, clip in scene_regions(model, active, bar, bars):
        model.tracks[row].clips.append(clip)
    first, last = (round(model.clock.seconds(model.clock.downbeat(i)) * settings.sample_rate) for i in (bar, bar + bars))
    output = render_mix(model, samples, settings, cancelled=cancelled)[first:last]
    if len(output) < last - first:  # the sounds end before the scene does
        output = np.pad(output, ((0, last - first - len(output)), (0, 0)))
    if settings.channels == 1:
        output = output.mean(axis=1, keepdims=True)
    return np.clip(output, -1, 1)


class SceneStream:
    def __init__(self, audio, cells):
        self.audio, self.cells = audio, cells
        self.pending = SimpleQueue()
        self.position = 0

    def callback(self, output, frames, time_info, status):
        written = 0
        while written < frames:
            if self.position == len(self.audio):
                self.position = 0
                while True:
                    try:
                        self.audio, self.cells = self.pending.get_nowait()
                    except Empty:
                        break
            length = min(frames - written, len(self.audio) - self.position)
            output[written:written + length] = self.audio[self.position:self.position + length]
            self.position += length
            written += length
