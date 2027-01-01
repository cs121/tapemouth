from typing import Literal

from pydantic import Field, model_validator

from models.base import Model


class Filter(Model):
    mode: Literal["off", "lowpass", "highpass", "bandpass"] = "off"
    cutoff: float = Field(4000, ge=20, le=20000)
    resonance: float = Field(0.707, ge=0.2, le=12)
    modulation_depth: float = Field(0, ge=0, le=3, description="Cutoff LFO depth in octaves")
    modulation_rate: float = Field(3, ge=0.05, le=30)


EffectKind = Literal["reverb", "convolution", "delay", "distortion", "saturation", "bitcrusher",
                     "chorus", "phaser", "flanger", "eq", "lowpass", "highpass", "stereo_width", "shimmer",
                     "impact_rack", "spectral_rack", "tape_rack", "material_resonator", "filtered_delay",
                     "channel_eq", "compressor", "limiter", "noise_gate", "gain", "tremolo", "pitch_shift",
                     "external", "vintage_eq", "stereo_delay", "multiband", "de_esser", "transient", "auto_filter",
                     "amp", "rotary", "hardware"]
REAL_TIME_ONLY = ("external", "hardware")  # kinds that need a track, not a region or a sound
# The models of an effect. The first one is what a project without this setting used.
STYLES = {
    "compressor": ("clean", "fet", "opto", "bus"),
    "reverb": ("classic", "room", "hall", "plate", "chamber"),
    "phaser": ("classic", "vintage", "deep"),
    "vintage_eq": ("british", "american", "tube"),
    "stereo_delay": ("digital", "tape", "analog"),
    "auto_filter": ("lowpass", "bandpass", "highpass"),
    "amp": ("clean", "crunch", "lead", "bass"),
}
NOTE_VALUES = {"1/32": 1 / 8, "1/16T": 1 / 6, "1/16": 1 / 4, "1/16D": 3 / 8, "1/8T": 1 / 3, "1/8": 1 / 2, "1/8D": 3 / 4,
               "1/4T": 2 / 3, "1/4": 1.0, "1/4D": 1.5, "1/2": 2.0, "1/1": 4.0}  # in beats
NoteValue = Literal["off", "1/32", "1/16T", "1/16", "1/16D", "1/8T", "1/8", "1/8D", "1/4T", "1/4", "1/4D", "1/2", "1/1"]

RACK_NAMES = {"impact_rack": "Impact Designer", "spectral_rack": "Spectral Space", "tape_rack": "Broken Tape"}
RACK_MACROS = {
    "impact_rack": ("Pressure", "Edge", "Room"),
    "spectral_rack": ("Size", "Brightness", "Movement"),
    "tape_rack": ("Dirt", "Brightness", "Movement"),
}


class RackMixPoint(Model):
    beat: float = Field(ge=0, le=4000)
    mix: float = Field(ge=0, le=1)


class ParameterPoint(Model):
    beat: float = Field(ge=0, le=60000)
    value: float
    curve: float = Field(0.0, ge=-1.0, le=1.0)
    step: bool = False


def check_curves(curves, limits):
    for name, points in curves.items():
        low, high = limits(name)
        if len(points) > 1024 or any(a.beat >= b.beat for a, b in zip(points, points[1:])):
            raise ValueError("Automation needs up to 1024 points with strictly increasing beats.")
        if any(not low <= point.value <= high for point in points):
            raise ValueError(f"Automation of {name} leaves the range {low} to {high}.")


class PluginControl(Model):
    """A control of a plug-in that was moved or automated, so that it has a name while the plug-in is not loaded."""

    name: str = Field(max_length=200)
    value: float = Field(0, ge=0, le=1, description="Where it stands without automation")


MAX_OUTPUTS = 32  # of a plug-in instrument, each with a strip of its own


class ExternalPlugin(Model):
    """A project never authorizes loading a binary. Only manually registered local IDs can run."""

    plugin_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    name: str = Field(min_length=1, max_length=200)
    enabled: bool = True
    state: str = Field("", max_length=24_000_000, pattern=r"^[A-Za-z0-9+/=]*$", description="Everything the plug-in saves")
    parameters: dict[str, float] = Field(default_factory=dict, max_length=4096)
    controls: dict[str, PluginControl] = Field(default_factory=dict, max_length=256)
    mpe: bool = Field(False, description="An instrument gets every note on a channel of its own, with its own bend, pressure and slide")
    outputs: list[str] = Field(default_factory=list, max_length=MAX_OUTPUTS, description="Names of the outputs of an instrument")
    spare: list[int] = Field(default_factory=list, max_length=MAX_OUTPUTS, description="Outputs that it leaves off by itself")
    parameter_automation: dict[str, list[ParameterPoint]] = Field(
        default_factory=dict, description="Curves of an instrument. An effect keeps them itself.")

    @model_validator(mode="after")
    def check_parameters(self):
        if any(not 0 <= value <= 1 for value in self.parameters.values()):
            raise ValueError("Plug-in parameters use normalized values from 0 to 1.")
        check_curves(self.parameter_automation, self.parameter_range)
        return self

    def parameter_range(self, name):
        if name not in self.controls:
            raise ValueError(f"{self.name} has no control {name}.")
        return 0, 1

    def parameter(self, name):
        return self.controls[name].value

    def with_parameters(self, values):
        return self.model_copy(update={"controls": self.controls | {
            name: self.controls[name].model_copy(update={"value": value}) for name, value in values.items()}})


class EqBand(Model):
    shape: Literal["highpass", "lowshelf", "peak", "highshelf", "lowpass"] = "peak"
    enabled: bool = True
    frequency: float = Field(1000, ge=20, le=20000)
    gain_db: float = Field(0, ge=-24, le=24)
    q: float = Field(0.71, ge=0.1, le=30)
    dynamic_db: float = Field(0, ge=-18, le=18)
    threshold: float = Field(-18, ge=-60, le=0)


def default_bands():
    """The eight bands of the Channel EQ from low to high; both cut filters start disabled."""
    return [EqBand(shape="highpass", enabled=False, frequency=30), EqBand(shape="lowshelf", frequency=80),
            EqBand(frequency=200), EqBand(frequency=500), EqBand(frequency=1200), EqBand(frequency=3500),
            EqBand(shape="highshelf", frequency=8000), EqBand(shape="lowpass", enabled=False, frequency=17000)]


class Effect(Model):
    kind: EffectKind
    mix: float = Field(0.35, ge=0, le=1, description="Wet signal fraction")
    amount: float = Field(0.5, ge=0, le=1, description="Drive, depth, width, feedback or intensity by effect")
    rate: float = Field(1.4, ge=0.05, le=20, description="Modulation speed in Hz")
    frequency: float = Field(1800, ge=20, le=20000, description="EQ or filter center/cutoff in Hz")
    time: float = Field(0.16, ge=0.001, le=2, description="Delay time or reverb size in seconds")
    enabled: bool = True
    oversample: Literal[1, 2, 4, 8] = 1
    ir_sample_id: str = Field("", pattern=r"^(?:[a-f0-9]{64})?$", description="Imported mono or stereo impulse response")
    room_part: Literal["full", "early"] = "full"
    tone: float = Field(0.5, ge=0, le=1)
    motion: float = Field(0.5, ge=0, le=1)
    threshold: float = Field(-20, ge=-80, le=0, description="Dynamics threshold in dBFS")
    ratio: float = Field(4, ge=1, le=30)
    knee: float = Field(6, ge=0, le=24, description="Soft knee width in dB")
    attack_ms: float = Field(10, ge=0.1, le=250)
    release_ms: float = Field(120, ge=5, le=2000)
    makeup_db: float = Field(0, ge=-24, le=24, description="Output gain in dB")
    pan: float = Field(0, ge=-1, le=1, description="Balance of the Gain effect")
    semitones: float = Field(0, ge=-24, le=24)
    phase_invert: bool = False
    sidechain: str = Field("", pattern=r"^(?:[a-f0-9]{32})?$", description="Track whose level drives the dynamics")
    midi_source: str = Field("", pattern=r"^(?:[a-f0-9]{32})?$", description="Instrument track whose MIDI drives this plug-in")
    style: str = Field("", description="Model of the effect, one of STYLES; empty means the first one")
    detector_hz: float = Field(20, ge=20, le=500, description="The detector of a compressor ignores what lies below")
    predelay_ms: float = Field(0, ge=0, le=250)
    size: float = Field(0.5, ge=0, le=1)
    damping: float = Field(0.4, ge=0, le=1, description="How fast the treble of a room fades")
    low_cut: float = Field(20, ge=20, le=2000)
    high_cut: float = Field(20000, ge=500, le=20000)
    width: float = Field(1, ge=0, le=1)
    time_right: float = Field(0.25, ge=0.001, le=2)
    sync: NoteValue = Field("off", description="Note length that replaces the time")
    sync_right: NoteValue = "off"
    ping_pong: bool = False
    drive: float = Field(0, ge=0, le=1)
    low_db: float = Field(0, ge=-18, le=18)
    mid_db: float = Field(0, ge=-18, le=18)
    high_db: float = Field(0, ge=-18, le=18)
    low_hz: float = Field(100, ge=30, le=500)
    mid_hz: float = Field(1000, ge=200, le=7000)
    high_hz: float = Field(10000, ge=2000, le=18000)
    low_split: float = Field(120, ge=40, le=600)
    mid_split: float = Field(900, ge=200, le=3000)
    high_split: float = Field(5000, ge=1500, le=14000)
    low_threshold: float = Field(-24, ge=-60, le=0)
    low_mid_threshold: float = Field(-24, ge=-60, le=0)
    high_mid_threshold: float = Field(-24, ge=-60, le=0)
    high_threshold: float = Field(-24, ge=-60, le=0)
    low_mid_db: float = Field(0, ge=-18, le=18)
    high_mid_db: float = Field(0, ge=-18, le=18)
    punch: float = Field(0, ge=-1, le=1)
    sustain: float = Field(0, ge=-1, le=1)
    emphasis: float = Field(0.3, ge=0, le=1)
    sweep: float = Field(0.5, ge=-1, le=1, description="How far the level moves the filter")
    speaker: bool = True
    send_db: float = Field(0, ge=-24, le=24)
    return_db: float = Field(0, ge=-24, le=24)
    send_output: int = Field(2, ge=0, le=63, description="First channel of the audio device that a hardware insert sends to")
    return_input: int = Field(0, ge=0, le=63, description="First channel of the audio device that it comes back on")
    mono_path: bool = False
    round_trip: int = Field(0, ge=0, le=16000, description="Samples until the sound comes back, as measured")
    true_peak: bool = False
    plugin: ExternalPlugin | None = Field(None, description="The VST3 plug-in of the kind external")
    bands: list[EqBand] = Field(default_factory=list, max_length=8)
    automation: list[RackMixPoint] = Field(default_factory=list, max_length=128)
    macro_automation: dict[Literal["amount", "tone", "motion"], list[RackMixPoint]] = Field(default_factory=dict)
    parameter_automation: dict[str, list[ParameterPoint]] = Field(
        default_factory=dict, description="Curves of single controls, keyed like `parameters`")

    @model_validator(mode="after")
    def check_convolution(self):
        if self.kind == "convolution" and not self.ir_sample_id:
            raise ValueError("Convolution requires an imported impulse response.")
        if (self.kind == "external") != (self.plugin is not None):
            raise ValueError("Only an external effect names a plug-in, and it has to.")
        if self.style and self.style not in STYLES.get(self.kind, ()):
            raise ValueError(f"{self.kind} has no model named {self.style}.")
        for points in (self.automation, *self.macro_automation.values()):
            if any(a.beat >= b.beat for a, b in zip(points, points[1:])):
                raise ValueError("Automation needs strictly increasing beats.")
        if len({point.beat for points in self.macro_automation.values() for point in points}) > 12:
            raise ValueError("A rack supports up to 12 distinct macro automation beats.")
        check_curves(self.parameter_automation, self.parameter_range)
        return self

    @property
    def model(self):
        """The chosen model, or an empty text for effects with only one."""
        return self.style or STYLES.get(self.kind, ("",))[0]

    @property
    def parameters(self):
        """Names of the controls that can be automated. Bands of the Channel EQ read `band3.frequency`."""
        if self.plugin is not None:
            return ["mix", *self.plugin.controls]
        fields = [name for name in EFFECT_FIELDS[self.kind] if type(self).model_fields[name].annotation is float]
        bands = [f"band{index}.{name}" for index in range(len(self.bands))
                 for name in ("frequency", "gain_db", "q", "dynamic_db", "threshold")]
        return ["mix", *fields, *(bands if self.kind == "channel_eq" else ())]

    def parameter_range(self, name):
        if name not in self.parameters:
            raise ValueError(f"{self.kind} has no control named {name}.")
        if self.plugin is not None and name != "mix":
            return self.plugin.parameter_range(name)
        model, field = (EqBand, name.split(".")[1]) if "." in name else (type(self), name)
        limits = model.model_fields[field].metadata
        return (next(item.ge for item in limits if hasattr(item, "ge")),
                next(item.le for item in limits if hasattr(item, "le")))

    def parameter(self, name):
        if self.plugin is not None and name != "mix":
            return self.plugin.parameter(name)
        if "." in name:
            band, field = name.split(".")
            return getattr(self.bands[int(band[4:])], field)
        return getattr(self, name)

    def with_parameters(self, values):
        if self.plugin is not None:
            update = {"mix": values["mix"]} if "mix" in values else {}
            moved = {name: value for name, value in values.items() if name != "mix"}
            return self.model_copy(update=update | {"plugin": self.plugin.with_parameters(moved)})
        update = {name: value for name, value in values.items() if "." not in name}
        bands = list(self.bands)
        for name, value in values.items():
            if "." in name:
                band, field = name.split(".")
                bands[int(band[4:])] = bands[int(band[4:])].model_copy(update={field: value})
                update["bands"] = bands
        return self.model_copy(update=update)


class EventMotion(Model):
    kind: Literal["off", "swing", "impact"] = "off"
    peak: float = Field(0.42, ge=0.12, le=0.85, description="Time of peak speed, as a fraction of source duration")
    edge_hz: float = Field(2200, ge=200, le=7000, description="Peak frequency of the vortex tone")
    edge_tone: float = Field(0.012, ge=0, le=0.1, description="Amplitude of the vortex tone in the edge layer")


class Modulation(Model):
    motion: Literal["off", "air", "edge", "follow"] = "off"
    tremolo: float = Field(0, ge=0, le=1)
    rate: float = Field(4, ge=0.05, le=30)



SIDECHAIN_KINDS = ("compressor", "noise_gate", "auto_filter", "external")
DYNAMICS_FIELDS = ("threshold", "ratio", "knee", "attack_ms", "release_ms", "makeup_db")
# Parameters that change the sound of each effect. Editors show these; the rest stay at their defaults.
EFFECT_FIELDS = {
    "reverb": ("style", "time", "predelay_ms", "size", "damping", "low_cut", "high_cut", "motion", "width", "amount"), "convolution": ("ir_sample_id", "room_part", "time"),
    "delay": ("time", "amount"), "filtered_delay": ("time", "amount", "frequency"),
    "distortion": ("amount", "oversample"), "saturation": ("amount", "oversample"), "bitcrusher": ("amount",),
    "chorus": ("rate", "amount"), "flanger": ("rate", "amount"), "phaser": ("style", "rate", "amount", "frequency"),
    "eq": ("frequency", "amount"), "lowpass": ("frequency",), "highpass": ("frequency",),
    "stereo_width": ("amount",), "shimmer": ("amount",), "tremolo": ("rate", "amount"),
    "impact_rack": ("amount", "tone", "motion"), "spectral_rack": ("amount", "tone", "motion"),
    "tape_rack": ("amount", "tone", "motion"), "material_resonator": ("frequency", "amount", "tone", "motion"),
    "channel_eq": ("bands", "makeup_db"), "compressor": ("style", *DYNAMICS_FIELDS, "detector_hz"),
    "limiter": ("makeup_db", "threshold", "release_ms", "true_peak"), "noise_gate": ("threshold", "attack_ms", "release_ms"),
    "gain": ("makeup_db", "pan", "phase_invert"), "pitch_shift": ("semitones",), "external": (),
    "vintage_eq": ("style", "low_db", "low_hz", "mid_db", "mid_hz", "high_db", "high_hz", "drive"),
    "stereo_delay": ("style", "sync", "time", "sync_right", "time_right", "amount", "ping_pong", "low_cut", "high_cut",
                     "motion", "drive"),
    "multiband": ("low_split", "mid_split", "high_split", "ratio", "attack_ms", "release_ms", "low_threshold", "low_db",
                  "low_mid_threshold", "low_mid_db", "high_mid_threshold", "high_mid_db", "high_threshold", "high_db"),
    "de_esser": ("frequency", "threshold", "amount"), "transient": ("punch", "sustain", "makeup_db"),
    "auto_filter": ("style", "frequency", "emphasis", "sweep", "attack_ms", "release_ms", "motion", "rate", "drive"),
    "amp": ("style", "amount", "low_db", "mid_db", "high_db", "makeup_db", "speaker", "ir_sample_id"),
    "rotary": ("motion", "drive", "amount", "tone", "width"),
    "hardware": ("send_output", "return_input", "mono_path", "send_db", "return_db", "round_trip"),
}


def shown_fields(effect):
    """The controls that matter for the chosen model."""
    fields = EFFECT_FIELDS[effect.kind]
    if effect.kind == "reverb":
        hidden = ("predelay_ms", "size", "damping", "low_cut", "high_cut", "motion", "width") if effect.model == "classic" else ("amount",)
        return tuple(name for name in fields if name not in hidden)
    return fields
