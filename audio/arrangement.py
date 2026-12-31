from dataclasses import dataclass

import numpy as np

from audio.effects import apply_effects
from audio.mixer import pan_gains
from audio.pitch import correct_pitch, pitch_shift
from audio.region_stretch import method
from audio.samples.time_pitch import transpose
from models.processing import SIDECHAIN_KINDS


@dataclass(frozen=True)
class TrackControls:
    gains: tuple[float, float]
    point_frames: tuple[float, ...]
    point_gains: tuple[float, ...]
    pan_frames: tuple[float, ...] = ()
    pan_values: tuple[float, ...] = ()


def automation_frames(clock, rate, points, field):
    """Keep ramps linear in beats by inserting a breakpoint at each tempo change."""
    beats = tuple(point.beat for point in points)
    values = tuple(getattr(point, field) for point in points)
    if len(beats) > 1 and len(clock.beats) > 1:
        extra = (beat for beat in clock.beats if beats[0] < beat < beats[-1])
        positions = sorted(set(beats).union(extra))
        values = tuple(np.interp(positions, beats, values))
        beats = positions
    return tuple(clock.seconds(beat) * rate for beat in beats), values


def mix_controls(arrangement, rate, track_index=None):
    clock = arrangement.clock
    solos = [track.solo or any(channel.solo for channel in track.drum_channels.values()) for track in arrangement.tracks]
    solo = any(on and not track.mute for on, track in zip(solos, arrangement.tracks))
    controls = []
    for index, track in enumerate(arrangement.tracks):
        audible = (not track.mute and (not solo or solos[index])) if track_index is None else track_index == index
        volume = track.volume if track.automation else ()
        pan_points = track.pan_points if track.automation else ()
        pan = (1, 1) if pan_points else pan_gains(track.pan, 2)
        vca = arrangement.vcas.get(track.vca)
        if vca is not None and vca.mute and track_index is None:
            audible = False
        gain = track.gain_db + (vca.gain_db if vca is not None else 0)
        gains = tuple(float(value * 10 ** (gain / 20)) for value in pan) if audible else (0.0, 0.0)
        controls.append(TrackControls(gains, *automation_frames(clock, rate, volume, "gain_db"),
                                      *automation_frames(clock, rate, pan_points, "pan")))
    master = 10 ** (arrangement.master_db / 20) if track_index is None else 1.0
    return tuple(controls), master


def drum_gains(channels):
    """{group: (left, right)} of the drum channels of a track. A solo silences the other drums."""
    solo = any(channel.solo and not channel.mute for channel in channels.values())
    return {group: tuple(float(value * 10 ** (channel.gain_db / 20)) for value in pan_gains(channel.pan, 2))
            if not channel.mute and (not solo or channel.solo) else (0.0, 0.0) for group, channel in channels.items()}


def clip_frames(clip, clock, rate):
    if clip.is_midi:
        return round(clock.seconds(clip.beat) * rate), 0, max(1, round(clock.span(clip.beat, clip.beat + clip.beats) * rate))
    first = round(clip.source_start * rate)
    last = max(first + 1, round(clip.end * rate))
    # Split regions share one source origin, so they meet at the same output sample.
    origin = round((clock.seconds(clip.beat) - clip.source_start) * rate)
    return origin + first, first, last


def region_frames(clip, clock, rate):
    """Frames a region occupies on the timeline including its loops, with the region delay applied."""
    start, first, last = clip_frames(clip, clock, rate)
    length = max(last - first, round(clock.span(clip.beat, clip.beat + clip.loop_beats) * rate))
    return start + round(clip.delay_ms * rate / 1000), length


def fade_curve(ramp, curve):
    """Bend a 0–1 ramp: positive curves rise early, negative curves rise late."""
    return ramp if not curve else ramp ** (2.0 ** (-2 * curve))


def process_region(data, clip, first, last, rate, samples, cancelled=None):
    """Apply the region parameters, effects and fades to one pass of an audio region."""
    if clip.flex_pitch:
        data = correct_pitch(data, clip.flex_pitch, first, rate, clip.algorithm != "classic")
    if clip.transpose:
        mode = method(clip, data, rate)
        data = transpose(data, clip.transpose, rate, mode) if mode else pitch_shift(data, clip.transpose, rate)
    if clip.effects:
        data = apply_effects(data, clip.effects, rate, np.random.default_rng(0), cancelled, samples)
    for field, direction in (("fade_in", 1), ("fade_out", -1)):
        length = round(clip.fade_duration(field) * rate)
        if length and len(data):
            anchor = round(clip.fade_anchor(field) * rate)
            offset = (first - anchor) if direction == 1 else (anchor - last)
            indices = np.arange(offset, offset + len(data), dtype=np.float32)
            if direction == -1:
                indices = indices[::-1]
            ramp = np.clip(indices / length, 0, 1)
            data *= fade_curve(ramp, getattr(clip, f"{field}_curve"))[:, None]
    if clip.gain_db:
        data = data * np.float32(10 ** (clip.gain_db / 20))
    return data


def side_chain_sources(arrangement):
    """Return {row: rows whose audio drives a plug-in on that track}."""
    rows = {track.uid: row for row, track in enumerate(arrangement.tracks) if track.uid}
    return {row: {rows[effect.sidechain] for effect in track.every_effect
                  if effect.enabled and effect.kind in SIDECHAIN_KINDS and effect.sidechain in rows} - {row}
            for row, track in enumerate(arrangement.tracks)}


def render_order(rows, sources):
    """Order rows so that side chain sources come first, adding sources that are not audible themselves."""
    order, visited = [], set()

    def visit(row):
        if row not in visited:
            visited.add(row)
            for source in sorted(sources[row]):
                visit(source)
            order.append(row)

    for row in rows:
        visit(row)
    return order
