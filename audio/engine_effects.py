"""Describes inserts for the engine: kind, options, parameters with their curves, and impulse responses."""

from dataclasses import dataclass, field
from hashlib import blake2b
from math import gcd

import numpy as np
from scipy.signal import resample_poly

from audio.effect_racks import rack_chain
from audio.resonator import mode_response
from models.processing import EFFECT_FIELDS, Effect, ParameterPoint

(GAIN, FILTER, CHANNEL_EQ, COMPRESSOR, GATE, LIMITER, TREMOLO, DELAY, DRIVE, CRUSH, CHORUS, PHASER, WIDTH, SHIMMER,
 CONVOLUTION, PITCH, RACK, PLUGIN) = range(18)
SHAPES = {"lowpass": 0, "highpass": 1, "allpass": 2, "peak": 3, "lowshelf": 4, "highshelf": 5}
KINDS = {
    "gain": GAIN, "eq": FILTER, "lowpass": FILTER, "highpass": FILTER, "channel_eq": CHANNEL_EQ,
    "compressor": COMPRESSOR, "noise_gate": GATE, "limiter": LIMITER, "tremolo": TREMOLO, "delay": DELAY,
    "filtered_delay": DELAY, "distortion": DRIVE, "saturation": DRIVE, "bitcrusher": CRUSH, "chorus": CHORUS,
    "flanger": CHORUS, "phaser": PHASER, "stereo_width": WIDTH, "shimmer": SHIMMER, "reverb": CONVOLUTION,
    "convolution": CONVOLUTION, "material_resonator": CONVOLUTION, "pitch_shift": PITCH,
    "impact_rack": RACK, "spectral_rack": RACK, "tape_rack": RACK,
}
RESPONSE_FIELDS = {"reverb": ("time",), "convolution": ("time",), "material_resonator": ("frequency", "amount", "tone", "motion")}
RESPONSE_STEPS = 24


def identity(*parts):
    return int.from_bytes(blake2b(repr(parts).encode(), digest_size=8).digest(), "little") or 1


def latency(kind, rate, option):
    """Frames an effect looks ahead. native/effects.h computes the same numbers."""
    if kind in (COMPRESSOR, GATE):
        return 48
    if kind == LIMITER:
        return (max(3, round(rate * 0.003)) | 1) - 1 + 32
    if kind == DRIVE:
        return 20 if option > 1 else 0
    return int(rate * 0.02) if kind == PITCH else 0


@dataclass
class EffectSpec:
    node: int
    kind: int
    option: int
    params: list  # (value, frames, values)
    mix: tuple
    responses: list = field(default_factory=list)  # (frame, response key)
    children: list = field(default_factory=list)
    latency: int = 0
    plugin: int = 0
    key: int = -1
    delay: int = 0
    key_delay: int = 0
    steers: list = field(default_factory=list)  # (control of the plug-in, frames, values)

    def write(self, message):
        message.key(self.node).whole(self.kind, self.option).key(self.plugin)
        message.whole(self.key, self.delay, self.key_delay, self.latency)
        write_param(message, self.mix)
        message.whole(len(self.params))
        for param in self.params:
            write_param(message, param)
        message.whole(len(self.responses))
        for frame, response in self.responses:
            message.real(frame).key(identity(*response))
        message.whole(len(self.children))
        for child in self.children:
            child.write(message)
        if self.kind == PLUGIN:
            write_steers(message, self.steers)

    def used_responses(self):
        yield from (response for _, response in self.responses)
        for child in self.children:
            yield from child.used_responses()


def write_param(message, param):
    value, frames, values = param
    message.real(value).curve(frames, values)


def write_steers(message, steers):
    message.whole(len(steers))
    for control, frames, values in steers:
        message.whole(control).curve(frames, values)


class Curves:
    """Reads the automation of an effect as curves over frames. Ramps stay straight in beats across tempo changes."""

    def __init__(self, effect, clock, rate, automated=True):
        self.effect, self.clock, self.rate = effect, clock, rate
        self.points = {}
        if automated:
            self.points = {name: [(p.beat, p.value) for p in points]
                           for name, points in effect.parameter_automation.items() if points}
        if automated and isinstance(effect, Effect):
            for name, points in effect.macro_automation.items():
                if points:
                    self.points.setdefault(name, [(p.beat, p.mix) for p in points])
            if effect.automation:
                self.points.setdefault("mix", [(p.beat, p.mix) for p in effect.automation])

    def beats(self, name):
        beats, values = zip(*self.points[name])
        extra = [beat for beat in self.clock.beats if beats[0] < beat < beats[-1]]
        marks = sorted({*beats, *extra})
        return marks, np.interp(marks, beats, values)

    def param(self, name, change=lambda value: value):
        value = change(self.effect.parameter(name))
        if name not in self.points:
            return value, (), ()
        marks, values = self.beats(name)
        return value, [self.clock.seconds(beat) * self.rate for beat in marks], [change(value) for value in values]


    def steers(self, controls):
        """The curves of a plug-in. `controls` numbers its controls by their ids; an unknown one is left out."""
        return [(controls[name], *self.param(name)[1:]) for name in self.points if name in controls]


def fixed(value):
    return float(value), (), ()


def describe(effect, owner, clock, rate, automated=True):
    """Return the EffectSpec of an insert. `owner` names its place, which keeps its state across changes."""
    kind, name = KINDS[effect.kind], effect.kind
    curves = Curves(effect, clock, rate, automated)
    read = curves.param
    option, responses, children = 1, [], []
    if kind == GAIN:
        params = [read("makeup_db"), read("pan"), fixed(effect.phase_invert)]
    elif kind == FILTER:
        gain = read("amount", lambda amount: 24 * (amount - 0.5)) if name == "eq" else fixed(0)
        params = [fixed(SHAPES["peak" if name == "eq" else name]), read("frequency"), gain, fixed(0.707)]
    elif kind == CHANNEL_EQ:
        params = [read("makeup_db")]
        for index in range(8):
            if index < len(effect.bands):
                band = effect.bands[index]
                params += [fixed(SHAPES[band.shape]), fixed(band.enabled),
                           *(read(f"band{index}.{part}") for part in ("frequency", "gain_db", "q"))]
            else:
                params += [fixed(SHAPES["peak"]), fixed(0), fixed(1000), fixed(0), fixed(0.71)]
    elif kind in (COMPRESSOR, GATE):
        fields = EFFECT_FIELDS[name]
        params = [read(part) if part in fields else fixed(effect.parameter(part) if part != "makeup_db" else 0)
                  for part in ("threshold", "ratio", "knee", "attack_ms", "release_ms", "makeup_db")]
    elif kind == LIMITER:
        params = [read("makeup_db"), read("threshold"), read("release_ms")]
    elif kind == TREMOLO:
        params = [read("rate"), read("amount")]
    elif kind == DELAY:
        params = [read("time"), read("amount"), read("frequency") if name == "filtered_delay" else fixed(0)]
    elif kind == DRIVE:
        option = effect.oversample
        params = [read("amount"), fixed(name == "saturation")]
    elif kind == CHORUS:
        params = [read("rate"), read("amount"), fixed(name == "flanger")]
    elif kind == PHASER:
        params = [read("rate"), read("amount"), read("frequency")]
    elif kind == CONVOLUTION:
        params = [read("amount") if name == "reverb" else fixed(1)]
        responses = response_steps(effect, curves, rate)
    elif kind == PITCH:
        params = [read("semitones")]
    elif kind == RACK:
        params = []
        children = [describe(child, (owner, index), clock, rate) for index, child in enumerate(rack_children(effect, curves))]
        option = sum(child.latency for child in children)
    else:
        params = [read("amount")]
    frames = option if kind == RACK else latency(kind, rate, option)
    return EffectSpec(identity(owner, kind, option, rate), kind, option, params, read("mix"), responses, children, frames)


def rack_children(rack, curves):
    """The effects inside a rack. Their controls follow straight lines while a macro moves along one."""
    beats = sorted({beat for name in ("amount", "tone", "motion") if name in curves.points
                    for beat, _ in curves.points[name]})
    if not beats:
        return rack_chain(rack)

    def at(beat):
        values = {name: float(np.interp(beat, *zip(*curves.points[name])))
                  for name in ("amount", "tone", "motion") if name in curves.points}
        return rack_chain(rack.model_copy(update=values))

    chains = [at(beat) for beat in beats]
    children = []
    for index, child in enumerate(chains[0]):
        automation = {}
        for name in ("mix", "amount", "rate", "frequency", "time"):
            values = [chain[index].parameter(name) for chain in chains]
            if len(set(values)) > 1:
                automation[name] = [ParameterPoint(beat=beat, value=value) for beat, value in zip(beats, values)]
        children.append(child.model_copy(update={"parameter_automation": automation}))
    return children


# ---------------------------------------------------------------- impulse responses
def response_steps(effect, curves, rate):
    names = [name for name in RESPONSE_FIELDS[effect.kind] if name in curves.points
             and (effect.kind != "convolution" or effect.room_part == "early")]
    if not names:
        return [(0.0, response_key(effect, rate))]
    marks = sorted({beat for name in names for beat, _ in curves.points[name]})
    if len(marks) > 1:
        marks = sorted({*marks, *np.linspace(marks[0], marks[-1], RESPONSE_STEPS).tolist()})
    steps = []
    for beat in marks:
        values = {name: float(np.interp(beat, *zip(*curves.points[name]))) for name in names}
        steps.append((curves.clock.seconds(beat) * rate, response_key(effect.with_parameters(values), rate)))
    return steps


def response_key(effect, rate):
    if effect.kind == "reverb":
        return "reverb", round(effect.time, 4), rate
    if effect.kind == "convolution":
        early = effect.room_part == "early"
        return "convolution", effect.ir_sample_id, round(effect.time, 4) if early else 8.0, early, rate
    return ("resonator", round(effect.frequency, 2), round(effect.amount, 4), round(effect.tone, 4),
            round(effect.motion, 4), rate)


def reverb_response(seconds, rate, rng=None):
    size = max(2, round(rate * seconds * 4))
    impulse = (rng or np.random.default_rng(870)).normal(size=(size, 2))
    impulse *= np.exp(-np.linspace(0, 6, size))[:, None]
    return impulse / max(1, np.sqrt(size / 12))


def room_response(sample_id, seconds, early, rate, samples):
    if samples is None:
        raise ValueError("Convolution requires a sample library.")
    response, source_rate = samples.load(sample_id)
    response = response[:max(1, round(seconds * source_rate))]
    if source_rate != rate:
        common = gcd(source_rate, rate)
        response = resample_poly(response, rate // common, source_rate // common, axis=0)
    if response.shape[1] == 1:
        response = np.repeat(response, 2, axis=1)
    if early:
        fade = min(len(response), max(1, round(rate * 0.008)))
        response[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return response / max(1, float(np.max(np.linalg.norm(response, axis=0))))


def render_response(key, samples):
    if key[0] == "reverb":
        return reverb_response(key[1], key[2])
    if key[0] == "convolution":
        return room_response(*key[1:], samples)
    return np.repeat(mode_response(key[5], *key[1:5])[:, None], 2, axis=1)
