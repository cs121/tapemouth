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
                     "channel_eq", "compressor", "limiter", "noise_gate", "gain", "tremolo", "pitch_shift"]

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
    beat: float = Field(ge=0, le=4000)
    value: float


class EqBand(Model):
    shape: Literal["highpass", "lowshelf", "peak", "highshelf", "lowpass"] = "peak"
    enabled: bool = True
    frequency: float = Field(1000, ge=20, le=20000)
    gain_db: float = Field(0, ge=-24, le=24)
    q: float = Field(0.71, ge=0.1, le=30)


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
    bands: list[EqBand] = Field(default_factory=list, max_length=8)
    automation: list[RackMixPoint] = Field(default_factory=list, max_length=128)
    macro_automation: dict[Literal["amount", "tone", "motion"], list[RackMixPoint]] = Field(default_factory=dict)
    parameter_automation: dict[str, list[ParameterPoint]] = Field(
        default_factory=dict, description="Curves of single controls, keyed like `parameters`")

    @model_validator(mode="after")
    def check_convolution(self):
        if self.kind == "convolution" and not self.ir_sample_id:
            raise ValueError("Convolution requires an imported impulse response.")
        for points in (self.automation, *self.macro_automation.values()):
            if any(a.beat >= b.beat for a, b in zip(points, points[1:])):
                raise ValueError("Automation needs strictly increasing beats.")
        if len({point.beat for points in self.macro_automation.values() for point in points}) > 12:
            raise ValueError("A rack supports up to 12 distinct macro automation beats.")
        for name, points in self.parameter_automation.items():
            low, high = self.parameter_range(name)
            if len(points) > 1024 or any(a.beat >= b.beat for a, b in zip(points, points[1:])):
                raise ValueError("Automation needs up to 1024 points with strictly increasing beats.")
            if any(not low <= point.value <= high for point in points):
                raise ValueError(f"Automation of {name} leaves the range {low} to {high}.")
        return self

    @property
    def parameters(self):
        """Names of the controls that can be automated. Bands of the Channel EQ read `band3.frequency`."""
        fields = [name for name in EFFECT_FIELDS[self.kind] if type(self).model_fields[name].annotation is float]
        bands = [f"band{index}.{name}" for index in range(len(self.bands)) for name in ("frequency", "gain_db", "q")]
        return ["mix", *fields, *(bands if self.kind == "channel_eq" else ())]

    def parameter_range(self, name):
        if name not in self.parameters:
            raise ValueError(f"{self.kind} has no control named {name}.")
        model, field = (EqBand, name.split(".")[1]) if "." in name else (type(self), name)
        limits = model.model_fields[field].metadata
        return (next(item.ge for item in limits if hasattr(item, "ge")),
                next(item.le for item in limits if hasattr(item, "le")))

    def parameter(self, name):
        if "." in name:
            band, field = name.split(".")
            return getattr(self.bands[int(band[4:])], field)
        return getattr(self, name)

    def with_parameters(self, values):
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



SIDECHAIN_KINDS = ("compressor", "noise_gate")
DYNAMICS_FIELDS = ("threshold", "ratio", "knee", "attack_ms", "release_ms", "makeup_db")
# Parameters that change the sound of each effect. Editors show these; the rest stay at their defaults.
EFFECT_FIELDS = {
    "reverb": ("time", "amount"), "convolution": ("ir_sample_id", "room_part", "time"),
    "delay": ("time", "amount"), "filtered_delay": ("time", "amount", "frequency"),
    "distortion": ("amount", "oversample"), "saturation": ("amount", "oversample"), "bitcrusher": ("amount",),
    "chorus": ("rate", "amount"), "flanger": ("rate", "amount"), "phaser": ("rate", "amount", "frequency"),
    "eq": ("frequency", "amount"), "lowpass": ("frequency",), "highpass": ("frequency",),
    "stereo_width": ("amount",), "shimmer": ("amount",), "tremolo": ("rate", "amount"),
    "impact_rack": ("amount", "tone", "motion"), "spectral_rack": ("amount", "tone", "motion"),
    "tape_rack": ("amount", "tone", "motion"), "material_resonator": ("frequency", "amount", "tone", "motion"),
    "channel_eq": ("bands", "makeup_db"), "compressor": DYNAMICS_FIELDS,
    "limiter": ("makeup_db", "threshold", "release_ms"), "noise_gate": ("threshold", "attack_ms", "release_ms"),
    "gain": ("makeup_db", "pan", "phase_invert"), "pitch_shift": ("semitones",),
}
