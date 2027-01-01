"""Translates an arrangement into the graph that the engine plays. Nothing is rendered here except single notes and
regions whose processing needs their whole recording, and those are kept in the streaming cache."""

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from math import ceil, gcd
from typing import get_args

import numpy as np
from scipy.signal import resample_poly

from audio.arrangement import (clip_frames, drum_gains, mix_controls, process_region, render_order,
                               side_chain_sources)
from audio.cancellation import check_cancelled
from audio.drum_kit import CHOKE_SECONDS, drum_level, drum_parts
from audio.engine_effects import Curves, EffectSpec, PLUGIN, describe, identity, write_steers
from audio.engine_process import Message
from audio.flex_time import warp
from audio.instruments import BEND_RANGE, drum_note
from audio.midi import NUMBERS
from audio.midi_fx import apply_midi_fx
from audio.native_effects import resolved
from audio.region_stretch import method
from audio.sampler import MAPS
from audio.samples.waveform_edit import apply_sample_edits
from audio.stream_cache import cache_for
from audio.wavetables import table_file
from models.arrangement import CONTROLS, NEUTRAL, GroupBus
from models.instrument import FilterType, LfoShape, Source, Target, Warp, Waveform
from models.musical_time import MusicalTime
from models.processing import SIDECHAIN_KINDS, Effect

EVENT = np.dtype([(name, "<i8") for name in ("start", "frames", "gate", "reach", "audio")]
                 + [(name, "<f8") for name in ("left", "right", "velocity", "in_length", "in_at", "in_power",
                                               "out_length", "out_at", "out_power")]
                 + [(name, "<i8") for name in ("cut", "pitch", "turn", "control", "articulation", "tied")]
                 + [("rate", "<f8"), ("source_frames", "<i8"), ("stretch_mode", "<i8")])
RECORDINGS, SYNTH, INSTRUMENT_PLUGIN = range(3)
MAX_CHANNELS = 256  # native/engine.h: kMaxTracks
SYNTH_FIELDS = ("osc1", "osc2", "voices", "osc_mix", "osc2_pitch", "detune", "width", "sub", "noise", "fm", "fm_ratio",
                "fm_decay", "cutoff", "resonance", "env_amount", "filter_decay", "vibrato", "vibrato_rate", "drive",
                "attack", "decay", "sustain", "release", "shape1", "shape2", "warp1", "warp2", "warp_mode1", "warp_mode2",
                "filter1", "filter2", "cutoff2", "resonance2", "parallel", "key_track", "velocity_track", "filter_attack",
                "filter_sustain", "filter_release", "lfo1_shape", "lfo1_rate", "lfo1_fade", "lfo2_shape", "lfo2_rate",
                "lfo2_fade", "mode", "glide", "layer", "articulation", "one_shot",
                "grains", "grain_size", "grain_spray", "grain_speed", "morph")  # native/graph.h: Synth
CHOICES = {name: {value: float(number) for number, value in enumerate(values)} for names, values in (
    (("osc1", "osc2"), get_args(Waveform)), (("warp_mode1", "warp_mode2"), get_args(Warp)),
    (("filter1", "filter2"), get_args(FilterType)), (("lfo1_shape", "lfo2_shape"), get_args(LfoShape)),
    (("mode",), ("poly", "mono", "legato"))) for name in names}
SOURCES, TARGETS = get_args(Source), get_args(Target)
CONTROLLERS = {**NUMBERS, "aftertouch": 128}  # MIDI numbers for plug-ins, 128 is the pressure of the channel
REACH = {"fm": 10, "cutoff": 6, "cutoff 2": 6, "resonance": 10}  # of a full modulation, in the unit of its target
MODULATIONS = 8
SYNTH_SIZE = len(SYNTH_FIELDS) + 3 * MODULATIONS + 2
MAX_DELAY = 32000
LOOP_FADE = 0.004


@dataclass
class Events:
    key: int
    files: list
    data: np.ndarray
    controls: list
    end: int = 0

    def message(self, instance):
        message = Message().key(instance, self.key).whole(len(self.files))
        for path in self.files:
            message.text(path)
        message.array(self.data, EVENT)
        message.whole(len(self.controls))
        for origin, bend, depth, level, raw in self.controls:
            message.whole(origin).curve(*bend).curve(*depth).curve(*level).whole(len(raw))
            for number, curve in raw:
                message.whole(number).curve(*curve)
        return message


class EventList:
    """Collects what a track plays."""

    def __init__(self, cache):
        self.cache = cache
        self.files, self.numbers, self.rows, self.controls = [], {}, [], []
        self.end = 0

    def number(self, key, render):
        path, frames = self.cache.file(key, render)
        if path not in self.numbers:
            self.numbers[path] = len(self.files)
            self.files.append(path)
        return self.numbers[path], frames

    def add(self, start, frames, *, audio=-1, first=0, gate=0, left=1.0, right=1.0, velocity=0.0,
            fade_in=(0, 0, 1), fade_out=(0, 0, 1), cut=0, pitch=0, turn=0, control=0, articulation=-1, tied=0,
            rate=1.0, source_frames=0, stretch_mode=0):
        if frames > 0:
            source = -1 if audio < 0 else audio << 40 | first
            self.rows.append((start, frames, gate, 0, source, left, right, velocity, *fade_in, *fade_out,
                              min(cut, frames), pitch, turn, control, articulation, tied, float(rate), int(source_frames),
                              int(stretch_mode)))
            self.end = max(self.end, start + frames)

    def finish(self, rate, rows=None):
        rows = sorted(self.rows if rows is None else rows)
        key = identity(rate, tuple(rows), self.files, repr(self.controls))
        return Events(key, self.files, np.array(rows, dtype=EVENT) if rows else np.zeros(0, EVENT), self.controls, self.end)

    def split(self, rate, group_of):
        """{group: events}. Drums choke each other before they are taken apart."""
        parts = {}
        for row in self.rows:
            parts.setdefault(group_of(row[15]), []).append(row)
        return {group: self.finish(rate, rows) for group, rows in parts.items()}


# -------------------------------------------------------------------- regions
def source_file(clip, rate, samples, events, draft=None):
    def render(write):
        plain = not clip.sample_edits and not clip.flex_time
        if draft is None and plain and samples.read_blocks(clip.sample_id, rate, 0, samples.frames(clip.sample_id),
                                                           lambda first, block: write(block)):
            return None
        data, source_rate = draft if draft is not None else samples.load_arrangement(clip.sample_id)
        data = apply_sample_edits(data, clip.sample_edits)
        data = warp(data, clip.flex_time, source_rate, method(clip, data, source_rate) if clip.flex_time else "")
        if source_rate != rate:
            common = gcd(rate, source_rate)
            data = resample_poly(data, rate // common, source_rate // common, axis=0)
        return data

    origin = clip.sample_id if draft is None else ("draft", identity(np.asarray(draft[0]).tobytes(), draft[1]))
    key = "source", origin, [edit.model_dump() for edit in clip.sample_edits], [m.model_dump() for m in clip.flex_time], rate
    if clip.flex_time and clip.algorithm != "classic":
        key += clip.algorithm,
    return key, events.number(key, render)


def add_audio_region(events, clip, clock, rate, samples, cancelled, draft=None):
    start, first, last = clip_frames(clip, clock, rate)
    start += round(clip.delay_ms * rate / 1000)
    key, (audio, frames) = source_file(clip, rate, samples, events, draft)
    begin, last = first, min(last, frames)
    event_rate, event_source_frames, event_stretch_mode = 1.0, 0, 0
    has_gain_points = bool(getattr(clip, "gain_points", None))
    realtime_tape = clip.algorithm == "tape" and clip.transpose and not clip.flex_pitch and not clip.effects and not has_gain_points
    realtime_stretch = (
        clip.algorithm not in ("classic", "tape") and clip.follow_bpm > 0
        and not clip.flex_pitch and not clip.effects and not has_gain_points
    )
    if realtime_tape:
        event_rate = max(0.125, min(4.0, 2.0 ** (clip.transpose / 12.0)))
        event_source_frames = max(0, frames - first)
    elif realtime_stretch:
        proj_bpm = clock.bpm_at(clip.beat)
        speed = max(0.125, min(4.0, proj_bpm / clip.follow_bpm))
        if abs(speed - 1.0) > 1e-4:
            event_rate = speed
            event_source_frames = max(0, frames - first)
            event_stretch_mode = 1
    elif clip.flex_pitch or clip.transpose or clip.effects or has_gain_points:
        clip = clip.model_copy(update={"effects": resolved(clip.effects, clock.bpm_at(clip.beat))})
        plain = clip.model_copy(update={"fade_in": 0, "fade_out": 0, "gain_db": 0})
        path = events.files[audio]

        def render(_):
            data = np.fromfile(path, "<f4", 2 * (last - first), offset=8 * first).reshape(-1, 2)
            return process_region(data, plain, first, last, rate, samples, cancelled)

        processing = [clip.transpose, [p.model_dump() for p in clip.flex_pitch],
                      [e.model_dump_json() for e in clip.effects],
                      [p.model_dump() for p in clip.gain_points]]
        if clip.algorithm != "classic" and (clip.transpose or clip.flex_pitch):
            processing.append(clip.algorithm)
        audio, _ = events.number(("region", key, first, last, processing), render)
        begin = 0
    fades = {}
    for name, sign in (("fade_in", 1), ("fade_out", -1)):
        length = round(clip.fade_duration(name) * rate)
        if length:
            anchor = round(clip.fade_anchor(name) * rate)
            power = 2.0 ** (-2 * getattr(clip, f"{name}_curve"))
            fades[name] = length, first - anchor if sign == 1 else anchor - first - 1, power
    gain = 10 ** (clip.gain_db / 20)
    period = last - first
    if event_stretch_mode == 1 and event_rate != 1.0:
        period = max(1, round(period / event_rate))
    total = max(period, round(clock.span(clip.beat, clip.beat + clip.loop_beats) * rate))
    for offset in range(0, total, max(1, period)):
        length = min(period, total - offset)
        events.add(start + offset, length, audio=audio, first=begin, left=gain, right=gain,
                   cut=round(LOOP_FADE * rate) if length < period else 0,
                   rate=event_rate, source_frames=event_source_frames, stretch_mode=event_stretch_mode, **fades)


def wheel_curves(clip, clock, rate, origin, used=()):
    """What the wheels do during a pass of a region: pitch bend in semitones, vibrato depth and level for the own instruments,
    and [(number, curve)] for a plug-in. `used` names what other regions of the track move, so that it returns to rest here.
    A step becomes a ramp of 8 ms."""
    half = 0.004 * rate

    def curve(points, scale):
        frames, values = [], []
        for beat, value in points[:-1]:  # tails keep the last value
            at = clock.seconds(clip.beat + beat) * rate + origin
            if frames:
                at = max(at, frames[-1] + 2)
                frames += [max(frames[-1] + 1, at - half), at + half]
                values += [values[-1], value * scale]
            else:
                frames.append(at)
                values.append(value * scale)
        return frames, values

    def played(name):
        rest = NEUTRAL.get(name, 0.0)
        return clip.played_controls(name) or ([(0.0, rest), (clip.beats, rest)] if name in used else [])

    bend = curve(played("pitch_bend"), BEND_RANGE)
    extra_cc = []
    if getattr(clip, "cc", None):
        for number, pts in sorted(clip.cc.items()):
            if pts:
                pairs = [(0.0, pts[0].value), *((p.beat - clip.offset, p.value) for p in pts
                         if 1e-6 < p.beat - clip.offset < clip.beats - 1e-6), (clip.beats, 0.0)]
                extra_cc.append((int(number), curve(pairs, 1)))
    if used:
        raw = [(CONTROLLERS[name], curve(played(name), 1)) for name in CONTROLS[1:] if name in used]
        raw_nums = {num for num, _ in raw}
        raw.extend((num, c) for num, c in extra_cc if num not in raw_nums)
        return bend, ([], []), ([], []), raw
    depths = [found for name in ("modulation", "aftertouch", "breath") if (found := curve(clip.played_controls(name), 1))[0]]
    if len(depths) > 1:
        marks = sorted({at for frames, _ in depths for at in frames})
        depths = [(marks, np.minimum(1, sum(np.interp(marks, *depth) for depth in depths)))]
    frames, level = curve(clip.played_controls("expression"), 1)
    return bend, depths[0] if depths else ([], []), (frames, [value * value for value in level]), extra_cc


def add_midi_region(events, track, clip, clock, rate, samples, cancelled):
    """Every pass of a looped region is written out, because a tempo change can alter its note lengths."""
    varying = len(clock.beats) > 1 and clip.loop_beats > clip.beats
    total = max(clip.beats, clip.loop_beats)
    if total / clip.beats > 8192:
        raise ValueError("Too many MIDI loop passes. Increase the cell length.")
    delay = round(clip.delay_ms * rate / 1000)
    base = round(clock.seconds(clip.beat) * rate) + delay
    end = base + round(clock.span(clip.beat, clip.beat + total) * rate) if clip.loop_beats > clip.beats else None
    for repeat in range(ceil(total / clip.beats - 1e-9)):
        check_cancelled(cancelled)
        at = repeat * clip.beats
        if varying:
            part = clip.model_copy(update={"beat": clip.beat + at, "beats": min(clip.beats, total - at)})
            start = round((clock.seconds(part.beat) - clock.seconds(clip.beat)) * rate) + base
        else:
            part, start = clip, base + round(at / clip.beats * max(1, clock.span(clip.beat, clip.beat + clip.beats) * rate))
        partial = not varying and total - at < clip.beats - 1e-9
        add_notes(events, track, part, start, end if partial else None, clock, rate, samples)


def add_notes(events, track, clip, start, end, clock, rate, samples):
    instrument = track.instrument
    notes = sorted((note for note in apply_midi_fx(clip.played_notes(), track.midi_fx) if note[0] < clip.beats),
                   key=lambda note: note[0])
    hosted = track.played_plugin is not None

    def frame(beat):
        return round(clock.span(clip.beat, clip.beat + beat) * rate)

    if hosted or instrument.kind != "drums":
        control = 0
        used = {name for name in CONTROLS for other in track.clips if other.is_midi and getattr(other, name)} if hosted else ()
        curves = wheel_curves(clip, clock, rate, start - clock.seconds(clip.beat) * rate, used)
        if curves[3] or any(frames for frames, _ in curves[:3]):
            events.controls.append((start, *curves))
            control = len(events.controls)
        placed = []
        for beat, length, pitch, velocity in notes:
            at = start + frame(beat)
            gate = max(1, start + frame(beat + length) - at)
            gate = gate if end is None else min(gate, end - at)
            if gate > 0:
                placed.append((at, gate, pitch, velocity))
        add_played_notes(events, instrument, placed, control, hosted, rate, samples)
        return
    strokes, ringing = Counter(), {}
    for beat, length, pitch, velocity in notes:
        at = start + frame(beat)
        loudness = (velocity / 127) ** 1.4
        room = None if end is None else end - at
        if room is not None and room <= 0:
            continue
        row = len(events.rows)
        for stopped in ((instrument.drum_kit.piece(pitch).stops if instrument.drum_kit.piece(pitch) else ())
                        if instrument.recorded else ()):
            for index in ringing.pop(stopped, ()):
                events.rows[index] = choked(events.rows[index], at, rate)
        for audio, left, right in drum_files(events, instrument, pitch, velocity, strokes[pitch], rate, samples):
            number, frames = audio
            frames, cut = (frames, 0) if room is None or frames <= room else (room, round(LOOP_FADE * rate))
            events.add(at, frames, audio=number, left=left * loudness if not instrument.recorded else left,
                       right=right * loudness if not instrument.recorded else right, cut=cut, pitch=pitch)
        strokes[pitch] += 1
        ringing.setdefault(pitch, []).extend(range(row, len(events.rows)))


def add_played_notes(events, instrument, notes, control, hosted, rate, samples):
    """Notes for a plug-in, the synthesizer or the sampler, which all sound inside the engine."""
    sampler = instrument.kind == "sampler" and not hosted
    data = MAPS.load(instrument, samples) if sampler else None
    switches = instrument.sample_map.switches if sampler and instrument.sample_map is not None else {}
    style, strokes = -1, Counter()
    notes = sorted(notes, key=lambda note: (note[0], note[2] not in switches))
    if instrument.mode != "poly" and not hosted:
        notes = one_at_a_time([note for note in notes if note[2] not in switches], [note for note in notes if note[2] in switches])
    for at, gate, pitch, velocity, *tied in notes:
        if pitch in switches:
            style = switches[pitch]
            continue
        loudness = (velocity / 127) ** 1.4
        tail = 0 if hosted else max(1, round(instrument.release * rate * 1.2))
        sustain_end = at + gate
        if not hosted and control and control <= len(events.controls):
            for num, (c_frames, c_vals) in events.controls[control - 1][4]:
                if num == 64 and c_frames:
                    if float(np.interp(sustain_end, c_frames, c_vals)) >= 0.5:
                        for cf, cv in zip(c_frames, c_vals):
                            if cf > sustain_end and cv < 0.5:
                                sustain_end = min(int(cf), at + gate + 60 * rate)
                                break
                    break
        length = (sustain_end - at) + tail
        if sampler:
            once = instrument.one_shot and not instrument.grains
            whole, after, factor = data.ring(pitch, once, rate) if not instrument.grains else (0, 0, 1)
            length = max(gate + round(tail * factor), whole, gate + after)
            gate = max(gate, whole) if once else gate
        events.add(at, length, gate=gate, left=loudness, right=loudness, velocity=velocity / 127, pitch=pitch,
                   control=control, turn=strokes[pitch], articulation=style, tied=int(any(tied)))
        strokes[pitch] += 1


def one_at_a_time(notes, switches=()):
    """Overlapping notes for one voice: the latest key wins, and when it comes up the one before sounds again."""
    marks = sorted([(at, 1, index) for index, (at, *_) in enumerate(notes)] + [(note[0] + note[1], 0, index) for index, note in enumerate(notes)])
    result, held, current = list(switches), [], None

    def close(at):
        if current is not None and at > current[0]:
            begin, index, tied = current
            result.append((begin, at - begin, *notes[index][2:4], tied))

    for at, down, index in marks:
        if down:
            close(at)
            tied = bool(held)
            held.append(index)
            current = at, index, tied
        else:
            top = held[-1] == index
            held.remove(index)
            if top:
                close(at)
                current = (at, held[-1], True) if held else None
    return sorted(result, key=lambda note: (note[0], len(note)))


def choked(row, at, rate):
    fade = max(1, round(CHOKE_SECONDS * rate))
    frames = max(0, at - row[0]) + fade
    if frames >= row[1]:
        return row
    row = list(row)
    row[1], row[14] = frames, fade
    return tuple(row)


def drum_files(events, instrument, pitch, velocity, stroke, rate, samples):
    """Return [((file, frames), left, right)]: one entry per microphone of a recorded kit."""
    if instrument.recorded:
        level = drum_level(instrument.drum_kit, pitch, velocity)
        return [(events.number(key, render), left * level, right * level)
                for key, render, left, right in drum_parts(instrument.drum_kit, pitch, velocity, stroke, instrument.tune, rate, samples)]
    key = "drum", instrument.kit, round(instrument.tune, 3), round(instrument.kit_decay, 3), pitch, rate
    return [(events.number(key, lambda _: drum_note(instrument, pitch, rate)), 1.0, 1.0)]


# -------------------------------------------------------------------- channels
@dataclass
class ChannelSpec:
    strip: int
    events: Events | None = None
    source: int = RECORDINGS
    midi_channel: int = 1
    output_pair: int = -1
    synth: tuple = (0.0,) * SYNTH_SIZE
    samples: object = None  # SampleData
    tables: tuple = (0, 0)  # wavetables of the two oscillators
    plugin: tuple = (0, 0)  # node, loaded instance
    steers: list = field(default_factory=list)  # automation of the plug-in instrument
    effects: list = field(default_factory=list)
    routes: list = field(default_factory=list)  # [bus, delay, level, taken before the fader]
    feeds: list = field(default_factory=list)  # [row, delay]: channels that arrive here, such as the drums of a kit
    latency: int = 0  # of the arriving signal
    total: int = 0  # after the inserts
    left: float = 1.0
    right: float = 1.0
    pre_gain: float = 1.0
    volume: tuple = ((), ())
    pan: tuple = ((), ())

    def write(self, message):
        structure = identity(self.strip, self.source, self.plugin, [effect.node for effect in self.effects])
        message.key(self.strip, structure, self.events.key if self.events else 0).whole(self.source, self.midi_channel, self.output_pair)
        message.array(self.synth, "<f8").key(self.samples.key if self.samples else 0, *self.tables)
        if self.source == INSTRUMENT_PLUGIN:
            message.key(*self.plugin)
            write_steers(message, self.steers)
        message.whole(len(self.effects))
        for effect in self.effects:
            effect.write(message)
        message.whole(len(self.routes))
        for route in self.routes:
            bus, delay, level, early = route[:4]
            curve = route[4] if len(route) > 4 else ((), ())
            message.whole(bus, delay).real(level).whole(early).curve(*curve)
        message.whole(len(self.feeds))
        for feed in self.feeds:
            message.whole(*feed)
        message.whole(self.latency).real(self.left, self.right, self.pre_gain).curve(*self.volume).curve(*self.pan)


@dataclass
class EngineMix:
    """What the engine plays. It is cheap to make: a knob or fader change reuses the events of every track."""

    rate: int
    frames: int
    clock: object
    tracks: list
    buses: list
    order: list
    names: dict  # bus: index
    latency: int
    controls: tuple
    responses: dict
    drums: dict = field(default_factory=dict)  # (row, group): index of its channel
    tables: dict = field(default_factory=dict)  # key: file of the wavetable
    transport_end: int = -1  # stop tempo-driven instruments before rendering the tail
    mono_master: bool = False

    def events(self):
        return {track.events.key: track.events for track in self.tracks if track.events}

    def sample_maps(self):
        return {track.samples.key: track.samples for track in self.tracks if track.samples}


def synth_values(instrument, bpm=120):
    if instrument is None:
        return (0.0,) * (SYNTH_SIZE - 1) + (1.0,)
    values = {name: getattr(instrument, name) for name in SYNTH_FIELDS}
    for name in ("lfo1", "lfo2"):
        if (beats := getattr(instrument, f"{name}_sync")) != "off":
            values[f"{name}_rate"] = bpm / 60 / Fraction(beats)
    numbers = [CHOICES[name][value] if name in CHOICES else float(value) for name, value in values.items()]
    wheel = False
    for number in range(MODULATIONS):
        if number < len(instrument.modulations):
            item = instrument.modulations[number]
            # A pitch amount grows with its cube, so that both a fine vibrato and two octaves can be set.
            amount = 24 * item.amount ** 3 if item.target.startswith("pitch") else item.amount * REACH.get(item.target, 1)
            numbers += [SOURCES.index(item.source), TARGETS.index(item.target), amount]
            wheel |= item.source == "wheel" and item.amount != 0
        else:
            numbers += [0, 0, 0]
    return (*map(float, numbers), float(not wheel), 10 ** (instrument.volume_db / 20))


def places(owner, effects):
    """Names the place of every insert. It keeps the state of an effect, and the running plug-in, while the chain is rearranged."""
    counts = Counter()
    for effect in effects:
        kind = (effect.kind,) if effect.plugin is None else (effect.kind, effect.plugin.plugin_id)
        yield (owner, *kind, counts[kind])
        counts[kind] += 1


def hall_effect(arrangement):
    """The reverb that all tracks share."""
    if arrangement.hall_style == "classic":
        return Effect(kind="reverb", time=arrangement.reverb_time, mix=1, amount=0.8)
    return Effect(kind="reverb", style=arrangement.hall_style, time=arrangement.reverb_time, mix=1, motion=0.3, low_cut=120,
                  size=min(1.0, 0.2 + arrangement.reverb_time * 0.6))


def drum_strip(track, row, group):
    return identity(("drum", track.uid or row, group))


def playable(track):
    """The fields that decide what a track plays, without the ones the engine applies while it plays."""
    instrument = track.instrument
    if instrument is not None and track.kind == "instrument":
        if track.played_plugin is not None:
            return "plug-in"
        if instrument.kind == "synth":
            return "synth", instrument.release, instrument.mode
        if instrument.kind == "sampler":
            return ("sampler", instrument.release, instrument.mode, instrument.one_shot, instrument.grains, instrument.sample_id, instrument.root,
                    instrument.sample_map)
        return instrument.model_copy(update={"volume_db": 0, "patch": "Init"})
    return None


class Compiler:
    """Builds mixes and remembers the events of the last one."""

    def __init__(self, samples, rate, plugins=None):
        self.samples, self.rate, self.plugins = samples, rate, plugins
        self.cache = cache_for(samples)
        self.known = {}  # row: (clips, instrument, midi effects, clock, events, are the drums apart)

    def track_events(self, row, track, clock, cancelled, drafts, keep):
        found = {number: draft for (index, number), draft in drafts.items() if index == row}
        played = playable(track)
        known = self.known.get(row)
        apart = bool(track.drum_channels) and track.is_drums  # a plug-in takes a single MIDI stream
        known = known if known is not None and known[5] == apart else None
        if keep and known is not None and known[3] is clock:
            return known[4]
        if (known is not None and not found and known[3] is clock and known[1] == played and known[2] == track.midi_fx
                and known[0] == track.clips):
            return known[4]
        events = EventList(self.cache)
        for number, clip in enumerate(track.clips):
            check_cancelled(cancelled)
            if clip.mute:
                continue
            if clip.is_midi:
                add_midi_region(events, track, clip, clock, self.rate, self.samples, cancelled)
            else:
                add_audio_region(events, clip, clock, self.rate, self.samples, cancelled, found.get(number))
        result = events.split(self.rate, track.instrument.group_of) if apart else {None: events.finish(self.rate)}
        if not found:
            self.known[row] = [clip.model_copy(deep=True) for clip in track.clips], played, list(track.midi_fx), clock, result, apart
        return result

    def inserts(self, effects, owner, clock, automated=True, rows=None):
        specs = []
        for effect, place in zip(effects, places(owner, effects)):
            if not effect.enabled:
                continue
            if effect.plugin is None:
                specs.append(describe(effect, place, clock, self.rate, automated))
                continue
            loaded, curves = self.plugins.load(effect.plugin, place, self.rate, False), Curves(effect, clock, self.rate, automated)
            midi = rows.get(effect.midi_source, -1) if rows and effect.midi_source else -1
            specs.append(EffectSpec(identity(owner, "plugin", loaded.key, loaded.latency), PLUGIN, 0, [], curves.param("mix"),
                                    latency=loaded.latency, plugin=loaded.key, midi=midi, steers=curves.steers(loaded.numbers)))
        return specs

    def compile(self, arrangement, settings, track_index=None, drafts=None, cancelled=None, keep=False,
                separate=(), low_latency_samples=0):
        """With `keep` the notes and regions of the last mix stay, for changes of faders and effects.
        The rows in `separate` reach the output only through their sends.
        With `low_latency_samples > 0`, non-instrument inserts whose look-ahead exceeds that limit are bypassed."""
        from audio.arrangement import automation_frames
        from models.arrangement import AudioClip

        clock, rate = arrangement.clock, self.rate
        controls, master = mix_controls(arrangement, rate, track_index)
        rows = {track.uid: row for row, track in enumerate(arrangement.tracks) if track.uid}
        sources = side_chain_sources(arrangement)
        order = render_order(range(len(arrangement.tracks)), sources)
        needed = {row for row, control in enumerate(controls) if any(control.gains)}
        for row in tuple(needed):
            needed |= sources[row]
        if track_index is not None:
            for row in tuple(needed):
                for effect in arrangement.tracks[row].every_effect:
                    if effect.enabled and effect.midi_source in rows:
                        needed.add(rows[effect.midi_source])
        channels, ends, drums, tables = [], [], {}, {}
        for row, (track, control) in enumerate(zip(arrangement.tracks, controls)):
            owner = "track", track.uid or row
            pre_gain = (-1.0 if getattr(track, "phase_invert", False) else 1.0) * (10.0 ** (getattr(track, "input_gain_db", 0.0) / 20.0))
            channel, events = ChannelSpec(identity(owner), midi_channel=track.midi_channel, pre_gain=pre_gain), {}
            if getattr(track, "frozen", False) and getattr(track, "frozen_sample_id", None):
                frozen_id = track.frozen_sample_id
                frozen_dur = self.samples.frames(frozen_id) / rate
                frozen_ev = EventList(self.cache)
                frozen_clip = AudioClip(name="Frozen", sample_id=frozen_id, duration=frozen_dur, beat=0.0)
                add_audio_region(frozen_ev, frozen_clip, clock, rate, self.samples, cancelled)
                finished = frozen_ev.finish(rate)
                ends.append(finished.end)
                channel.events = finished if (track_index is None or row in needed) else None
                channel.synth = synth_values(None)
                channel.left, channel.right = control.gains
                channel.volume = control.point_frames, control.point_gains
                channel.pan = control.pan_frames, control.pan_values
                channels.append(channel)
                continue
            if track.clips:
                events = self.track_events(row, track, clock, cancelled, drafts or {}, keep)
                ends.append(max((part.end for part in events.values()), default=0))  # a stem is as long as the mix
                if track_index is not None and row not in needed:
                    events = {}
                channel.events = events.get(None)
            if track.kind == "instrument" and track.instrument is not None:
                channel.synth = synth_values(track.instrument, clock.bpms[0])
                if (plugin := track.played_plugin) is not None:
                    loaded = self.plugins.load(plugin, (owner, "instrument"), rate, True)
                    channel.steers = Curves(plugin, clock, rate).steers(loaded.numbers)
                    channel.source, channel.plugin = INSTRUMENT_PLUGIN, (identity(owner, "source", loaded.key), loaded.key)
                    channel.total = loaded.latency
                    channel.synth = (*channel.synth[:-1], 1.0)  # the volume belongs to the sound it replaces
                elif track.instrument.kind != "drums":
                    channel.source = SYNTH
                    channel.tables = self.wavetables(track.instrument, tables)
                    if track.instrument.kind == "sampler":
                        channel.samples = self.sample_map(track.instrument, keep)
            else:
                channel.synth = synth_values(None)
            inserts = self.inserts(track.played_effects, owner, clock, rows=rows)
            if low_latency_samples > 0:
                inserts = [spec for spec in inserts if spec.latency <= low_latency_samples]
            channel.effects = inserts
            channel.left, channel.right = control.gains
            channel.volume = control.point_frames, control.point_gains
            channel.pan = control.pan_frames, control.pan_values
            channels.append(channel)
            if track.drum_channels:
                drums[row] = self.drum_strips(track, row, events, clock, rows)
                for _, _, strip in drums[row] if channel.source == INSTRUMENT_PLUGIN else ():
                    strip.total = loaded.latency  # the outputs of a plug-in are late, not their sum
                    channel.total = 0
        order = self.connect(channels, arrangement.tracks, drums, order, rows)

        shared = track_index is None
        members = self.members(arrangement) if shared else {}
        # Ensure target buses referenced via output_bus are included even with no direct tracks.
        if shared:
            queue = list(members.keys())
            while queue:
                bname = queue.pop()
                if bname is None:
                    continue
                cfg = arrangement.groups.get(bname)
                if cfg is not None and cfg.output_bus and cfg.output_bus not in members:
                    members[cfg.output_bus] = []
                    queue.append(cfg.output_bus)
        # Topological sort of buses by output_bus so upstream buses align before downstream buses.
        bus_keys = sorted(members, key=lambda name: (name is None, name or ""))
        topo_buses, visiting, visited = [], set(), set()

        def visit_bus(bname):
            if bname in visited:
                return
            if bname in visiting:
                raise ValueError(f"Bus routing cycle detected involving bus {bname}.")
            visiting.add(bname)
            if bname is not None:
                cfg = arrangement.groups.get(bname)
                if cfg is not None and cfg.output_bus in members:
                    visit_bus(cfg.output_bus)
            visiting.remove(bname)
            visited.add(bname)
            topo_buses.append(bname)

        for bname in bus_keys:
            visit_bus(bname)
        names = {name: index for index, name in enumerate(topo_buses)}
        bus_incoming = {name: [(row, level) for row, level in members[name]] for name in topo_buses}
        buses = []
        bus_latencies = {}
        # Compute latencies upstream -> downstream: reverse of visit_bus order (wait: visit_bus appends targets FIRST? No: visit_bus recurses to output_bus BEFORE appending!).
        # So upstream sources (fed by tracks, not output_bus targets) appear AFTER their targets in topo_buses. Reverse gives upstream-first!
        upstream_first = list(reversed(topo_buses))
        name_to_spec = {}
        for name in upstream_first:
            config = arrangement.groups.get(name, GroupBus()) if name is not None else None
            effects = [hall_effect(arrangement)] if config is None else config.effects
            gain = arrangement.reverb_return_db if config is None else config.gain_db
            pre_gain = 1.0 if config is None else (-1.0 if config.phase_invert else 1.0) * (10.0 ** (config.input_gain_db / 20.0))
            bus_vol = automation_frames(clock, rate, config.volume, "gain_db") if (config is not None and config.volume) else ((), ())
            bus = ChannelSpec(identity("bus", name), synth=synth_values(None), pre_gain=pre_gain, volume=bus_vol,
                              output_pair=config.output_pair if config is not None and config.output_pair is not None else -1)
            bus_inserts = self.inserts(effects, ("bus", name), clock, rows=rows)
            if low_latency_samples > 0:
                bus_inserts = [spec for spec in bus_inserts if spec.latency <= low_latency_samples]
            bus.effects = bus_inserts
            bus.left = bus.right = 0.0 if config is not None and config.mute else 10 ** (gain / 20)
            src_latencies = [channels[row].total for row, _ in bus_incoming[name]]
            src_latencies += [bus_latencies[up] for up in upstream_first if up is not None and up != name
                              and (uc := arrangement.groups.get(up)) is not None and uc.output_bus == name]
            bus.latency = max(src_latencies, default=0)
            self.align(bus, effects, rows, None, channels)
            bus_latencies[name] = bus.total
            name_to_spec[name] = bus
        # Emit buses in `names` index order and wire track & bus-to-bus routes.
        for name in topo_buses:
            bus = name_to_spec[name]
            for row, level in members[name]:
                wait, track = bus.latency - channels[row].total, arrangement.tracks[row]
                send_auto = track.send_automation.get(name, ()) if (name is not None and track.automation) else ()
                send_curve = automation_frames(clock, rate, send_auto, "value") if send_auto else ((), ())
                early = name in track.pre_sends and name in track.sends
                if early and any(controls[row].gains):  # a muted track is silent there as well
                    channels[row].routes.append([names[name], wait, track.sends[name], True, send_curve])
                level -= track.sends[name] if early else 0
                if level or send_auto:
                    channels[row].routes.append([names[name], wait, level, False, send_curve])
            buses.append(bus)
        for name in topo_buses:
            if name is None:
                continue
            config = arrangement.groups.get(name)
            if config is not None and config.output_bus in names and config.output_bus != name:
                target_name = config.output_bus
                target = name_to_spec[target_name]
                wait = max(0, target.latency - name_to_spec[name].total)
                name_to_spec[name].routes.append([names[target_name], wait, 1.0, False, ((), ())])
        master_vol = automation_frames(clock, rate, arrangement.master_volume, "gain_db") if (shared and arrangement.master_volume) else ((), ())
        output = ChannelSpec(identity("output"), synth=synth_values(None), left=master, right=master, volume=master_vol)
        master_inserts = self.inserts(arrangement.master_effects if shared else (), ("output",), clock, rows=rows)
        if low_latency_samples > 0:
            master_inserts = [spec for spec in master_inserts if spec.latency <= low_latency_samples]
        output.effects = master_inserts
        direct = [channel for row, (channel, track) in enumerate(zip(channels, arrangement.tracks))
                  if not (shared and track.group) and row not in separate]
        routed_buses = [
            name_to_spec[name] for name in topo_buses
            if name_to_spec[name].output_pair < 0
            and not (name is not None and (cfg := arrangement.groups.get(name)) is not None and cfg.output_bus in names)
        ]
        output.latency = max((channel.total for channel in [*direct, *routed_buses]), default=0)
        self.align(output, arrangement.master_effects if shared else (), rows, None, channels)
        for channel in [*direct, *routed_buses]:
            channel.routes.append([len(buses), output.latency - channel.total, 1.0, False, ((), ())])
        buses.append(output)

        hosted = any(channel.source == INSTRUMENT_PLUGIN for channel in channels)
        transport_end = round(arrangement.duration * rate) if hosted and ends else -1
        frames = max(1, transport_end, max(ends, default=0)) + round(settings.tail_seconds * rate) if ends else 0
        responses = {}
        for channel in [*channels, *buses]:
            for effect in channel.effects:
                responses.update((identity(*key), key) for key in effect.used_responses())
        places = {(row, group): number for row, strips in drums.items() for group, number in strips.items()}
        return EngineMix(rate, frames, clock, channels, buses, order, names, output.total, (controls, master), responses,
                         places, tables, transport_end, mono_master=bool(shared and arrangement.mono_master))

    def sample_map(self, instrument, keep):
        """The recordings of a sampler. A knob must not wait until those of a new patch are unpacked."""
        if keep and MAPS.ready(instrument, self.samples) is None:
            raise ValueError("The recordings of this instrument are still being loaded.")
        return MAPS.load(instrument, self.samples)

    def wavetables(self, instrument, tables):
        keys = [0, 0]
        for place, (shape, name) in enumerate(((instrument.osc1, instrument.table1), (instrument.osc2, instrument.table2))):
            if shape == "wavetable":
                path = table_file(name, self.samples)
                keys[place] = identity("wavetable", path)
                tables[keys[place]] = path
        return tuple(keys)

    def drum_strips(self, track, row, events, clock, rows=None):
        """[(group, effects of the model, channel)]"""
        strips, gains = [], drum_gains(track.drum_channels)
        for group, settings in track.drum_channels.items():
            channel = ChannelSpec(drum_strip(track, row, group), events.get(group), synth=synth_values(track.instrument))
            channel.effects = self.inserts(settings.effects, ("drum", track.uid or row, group), clock, rows=rows)
            channel.left, channel.right = gains[group]
            strips.append((group, settings.effects, channel))
        return strips

    def connect(self, channels, tracks, drums, order, rows):
        """Append the drums, line up all latencies and return the order in which each channel finds its sources ready."""
        complete = []
        for row in order:
            track = channels[row]
            if row in drums:
                places = {}
                for group, effects, channel in drums[row]:
                    self.align(channel, effects, rows, row, channels)
                    places[group] = len(channels)
                    channels.append(channel)
                track.latency = max(channels[place].total for place in places.values())
                track.feeds = [[place, track.latency - channels[place].total] for place in places.values()]
                complete += places.values()
                drums[row] = places
            self.align(track, tracks[row].effects, rows, row, channels)
            complete.append(row)
        if len(channels) > MAX_CHANNELS:
            raise ValueError(f"The mixer holds {MAX_CHANNELS} channels. Close the drum channels of a track.")
        return complete

    @staticmethod
    def members(arrangement):
        """Return {bus: [(row, level)]}. `None` is the shared hall."""
        members = {}
        for row, track in enumerate(arrangement.tracks):
            levels = dict(track.sends)
            for bus_name in getattr(track, "send_automation", ()):
                levels.setdefault(bus_name, 0.0)
            if track.group:
                levels[track.group] = levels.get(track.group, 0) + 1
            levels[None] = track.reverb_send
            for bus, level in levels.items():
                if level or (bus in getattr(track, "send_automation", ())):
                    members.setdefault(bus, []).append((row, level))
        return members

    @staticmethod
    def align(channel, effects, rows, row, channels):
        """Add up the look-ahead and let a side chain and the signal it controls meet at the same moment."""
        at = channel.latency + channel.total
        for spec, effect in zip(channel.effects, [effect for effect in effects if effect.enabled]):
            key = rows.get(effect.sidechain) if effect.sidechain and effect.kind in SIDECHAIN_KINDS else None
            if key is not None and key != row:
                spec.key = key
                spec.delay = min(MAX_DELAY, max(0, channels[key].total - at))
                at += spec.delay
                spec.key_delay = min(2 * MAX_DELAY, max(0, at - channels[key].total))
            at += spec.latency
        channel.total = at


def recording_mix(path, frames, rate):
    """A song that only plays one finished stereo file."""
    data = np.zeros(1, EVENT)
    data["frames"], data["left"], data["right"] = frames, 1, 1
    data["in_power"] = data["out_power"] = 1
    events = Events(identity("recording", str(path)), [str(path)], data, [], frames)
    track = ChannelSpec(identity("recording"), events, synth=synth_values(None), routes=[[0, 0, 1.0, False]])
    output = ChannelSpec(identity("output"), synth=synth_values(None))
    return EngineMix(rate, frames, MusicalTime().clock, [track], [output], [0], {}, 0, (), {})
