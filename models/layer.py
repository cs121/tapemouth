from typing import Annotated, Literal

from pydantic import Field, model_validator

from models.base import Model
from models.processing import Effect, Filter, Modulation


class Envelope(Model):
    attack: float = Field(0.008, ge=0, le=5)
    decay: float = Field(0.18, ge=0, le=10)
    sustain: float = Field(0.24, ge=0, le=1)
    release: float = Field(0.12, ge=0, le=5)


class LayerBase(Model):
    name: str = Field("Layer", min_length=1, max_length=80)
    gain_db: float = Field(-9, ge=-80, le=12)
    pan: float = Field(0, ge=-1, le=1)
    offset: float = Field(0, ge=0, le=10)
    pitch: float = Field(0, ge=-24, le=24, description="Semitones")
    enabled: bool = True
    mute: bool = False
    solo: bool = False
    envelope: Envelope = Field(default_factory=Envelope)
    filter: Filter = Field(default_factory=Filter)
    effects: list[Effect] = Field(default_factory=list, max_length=8)
    modulation: Modulation = Field(default_factory=Modulation)


class FMLayer(LayerBase):
    kind: Literal["fm"] = "fm"
    frequency: float = Field(180, ge=20, le=2000, description="Carrier frequency in Hz")
    ratio: float = Field(2.1, ge=0.1, le=8, description="Modulator / carrier frequency")
    index: float = Field(3.5, ge=0, le=12, description="Initial modulation index in radians")
    sweep: float = Field(12, ge=-24, le=24, description="Initial pitch offset in semitones")
    pitch_decay: float = Field(0.2, ge=0.005, le=5, description="Time in seconds to reach about 9% of the initial pitch offset")
    oversample: Literal[1, 2, 4, 8] = 1
    feedback: float = Field(0, ge=0, le=1.5, description="Previous modulator sample fed back into its phase, in radians")


class NoiseLayer(LayerBase):
    kind: Literal["noise"] = "noise"
    color: Literal["white", "pink", "brown"] = "pink"
    cutoff: float = Field(4300, ge=20, le=20000, description="Low-pass cutoff in Hz")


class SampleLayer(LayerBase):
    kind: Literal["sample"] = "sample"
    sample_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    sample_pool: list[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]] = Field(default_factory=list, max_length=16)
    start: float = Field(0, ge=0, lt=1, description="Start fraction")
    end: float = Field(1, gt=0, le=1, description="End fraction")
    stretch: float = Field(1, ge=0.5, le=2, description="Duration multiplier independent of pitch")
    random_start: float = Field(0, ge=0, le=1, description="Maximum random fraction of the selected region to skip")
    fade_in: float = Field(0, ge=0, le=5)
    fade_out: float = Field(0, ge=0, le=5)
    reverse: bool = False
    loop: bool = False

    @model_validator(mode="after")
    def check_range(self):
        if self.end <= self.start:
            raise ValueError("Sample end must be after start")
        return self


class Partial(Model):
    harmonic: int = Field(1, ge=1, le=64)
    amplitude: float = Field(1, ge=0, le=1)
    phase: float = Field(0, ge=0, le=1, description="Phase in cycles")
    detune: float = Field(0, ge=-600, le=600, description="Inharmonic detuning in cents")
    decay_seconds: float = Field(0, ge=0, le=5, description="Modal amplitude time constant; 0 sustains")


class AdditiveLayer(LayerBase):
    kind: Literal["additive"] = "additive"
    frequency: float = Field(180, ge=20, le=4000)
    partials: list[Partial] = Field(default_factory=lambda: [
        Partial(), Partial(harmonic=2, amplitude=0.45), Partial(harmonic=3, amplitude=0.22),
    ], min_length=1, max_length=32)


class SubtractiveLayer(LayerBase):
    kind: Literal["subtractive"] = "subtractive"
    frequency: float = Field(110, ge=20, le=4000)
    waveform: Literal["sine", "saw", "square", "triangle"] = "saw"
    filter: Filter = Field(default_factory=lambda: Filter(mode="lowpass", cutoff=1800, resonance=1.5))


class GranularLayer(LayerBase):
    kind: Literal["granular"] = "granular"
    sample_id: str = Field("", pattern=r"^(?:[0-9a-f]{64})?$", description="Empty uses a sine grain source")
    sample_pool: list[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]] = Field(default_factory=list, max_length=16)
    frequency: float = Field(240, ge=20, le=2000)
    grain_size: float = Field(0.055, ge=0.005, le=0.3)
    density: float = Field(32, ge=1, le=160)
    position: float = Field(0.25, ge=0, le=1)
    position_spread: float = Field(0.2, ge=0, le=1)
    pitch_spread: float = Field(3, ge=0, le=12)
    grain_envelope: Literal["hann", "triangle"] = "hann"


class AmbientCallsLayer(LayerBase):
    kind: Literal["ambient_calls"] = "ambient_calls"
    sample_id: str = Field("", pattern=r"^(?:[0-9a-f]{64})?$", description="Empty uses original synthesized calls")
    sample_pool: list[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]] = Field(default_factory=list, max_length=16)
    mode: Literal["raw", "granular"] = "raw"
    events_per_minute: float = Field(24, ge=0, le=120, description="Average rate of seeded events")
    event_length: float = Field(2, ge=0.1, le=5, description="Maximum event length in seconds")
    event_detune: float = Field(2.4, ge=0, le=12, description="Random transposition of each event, in semitones")
    grain_size: float = Field(0.115, ge=0.005, le=0.3)
    grain_density: float = Field(28, ge=1, le=160)
    grain_spray: float = Field(0.33, ge=0, le=1)
    lfo_rate: float = Field(0.23, ge=0.02, le=5)
    filter_lfo: float = Field(0, ge=0, le=3)
    grain_lfo: float = Field(0, ge=0, le=1)
    pan_lfo: float = Field(0, ge=0, le=1)
    frequency: float = Field(92, ge=20, le=500, description="Pitch of the synthesized source")
    distance: float = Field(0.4, ge=0, le=1, description="Damping and level falloff of distant calls")
    envelope: Envelope = Field(default_factory=lambda: Envelope(attack=0, decay=0, sustain=1, release=0))


class EuclideanRhythm(Model):
    steps: int = Field(ge=1, le=32)
    hits: int = Field(ge=0, le=32, description="Zero turns this modulation off")
    rotation: int = Field(ge=0, le=31)

    @model_validator(mode="after")
    def check_pattern(self):
        if self.hits > self.steps or self.rotation >= self.steps:
            raise ValueError("Hits may equal steps; rotation must be less than steps.")
        return self


class DroneRhythms(Model):
    filter: EuclideanRhythm = Field(default_factory=lambda: EuclideanRhythm(steps=8, hits=4, rotation=0))
    texture: EuclideanRhythm = Field(default_factory=lambda: EuclideanRhythm(steps=7, hits=2, rotation=1))
    bend: EuclideanRhythm = Field(default_factory=lambda: EuclideanRhythm(steps=4, hits=2, rotation=1))
    transpose: EuclideanRhythm = Field(default_factory=lambda: EuclideanRhythm(steps=9, hits=3, rotation=1))


class GeneratedSource(Model):
    generator: str = Field(pattern=r"^[a-z][a-z0-9-]{0,79}$")
    parameters: dict[str, float] = Field(default_factory=dict, max_length=32)
    seed: int = Field(0, ge=0, lt=2**32)


class EuclideanDroneLayer(LayerBase):
    kind: Literal["euclidean_drone"] = "euclidean_drone"
    envelope: Envelope = Field(default_factory=lambda: Envelope(attack=0, decay=0, sustain=1, release=0))
    filter: Filter = Field(default_factory=lambda: Filter(mode="lowpass", cutoff=800))
    effects: list[Effect] = Field(default_factory=lambda: [Effect(kind="reverb", time=2, amount=0.85, mix=0.32)],
                                  max_length=9)
    sample_id: str = Field("", pattern=r"^(?:[0-9a-f]{64})?$", description="Source from the sample library")
    sample_pool: list[Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]] = Field(default_factory=list, max_length=16)
    generated_source: GeneratedSource | None = None
    frequency: float = Field(110, ge=20, le=2000, description="Synthesized pad frequency in Hz")
    start: float = Field(0, ge=0, lt=1, description="Source start fraction")
    end: float = Field(1, gt=0, le=1, description="Source end fraction")
    reverse: bool = False
    crossfade: float = Field(1, ge=0, le=5, description="Source loop crossfade in seconds")
    grain_size: float = Field(0.45, ge=0.005, le=0.75, description="Grain length in seconds")
    density: float = Field(14, ge=1, le=160, description="Grains per second at rest")
    position: float = Field(0, ge=0, le=1, description="Initial position in the selected source region")
    position_spread: float = Field(0.04, ge=0, le=5, description="Grain position jitter in seconds")
    pitch_spread: float = Field(0, ge=0, le=12, description="Random pitch variation per grain in semitones")
    pan_spread: float = Field(0.3, ge=0, le=1, description="Random stereo spread per grain")
    grain_envelope: Literal["hann", "triangle"] = "hann"
    filter_depth: float = Field(3.321928, ge=-6, le=6, description="A · Cutoff change in octaves")
    texture_depth: float = Field(1, ge=0, le=1, description="B · Amount of grain texture modulation")
    bend_depth: float = Field(1.25, ge=0, le=12, description="C · Pitch bend in semitones")
    intervals: list[float] = Field(default_factory=lambda: [12, -12, 7, -5], min_length=1, max_length=32,
                                   description="D · Repeating transposition sequence in semitones")
    rhythms: DroneRhythms = Field(default_factory=DroneRhythms)

    @model_validator(mode="before")
    @classmethod
    def migrate_room(cls, value):
        if not isinstance(value, dict) or "room_mix" not in value:
            return value
        value = dict(value)
        room_mix = value.pop("room_mix")
        room = Effect(kind="reverb", time=2, amount=0.85, mix=room_mix)
        value["effects"] = ([room] if room.mix else []) + value.get("effects", [])
        if value.get("filter") in (None, Filter().model_dump()):
            value["filter"] = Filter(mode="lowpass", cutoff=800)
        return value

    @model_validator(mode="after")
    def check_source(self):
        if self.end <= self.start:
            raise ValueError("Source end must be after start.")
        if self.generated_source is not None and (self.sample_id or self.sample_pool):
            raise ValueError("Choose either a generator or a library sample for the source.")
        if any(not -36 <= interval <= 36 for interval in self.intervals):
            raise ValueError("Transposition intervals must be between -36 and 36 semitones.")
        return self


class CurvePoint(Model):
    time: float = Field(0, ge=0, le=30, description="Seconds from the start of the layer")
    value: float = Field(0, ge=-120, le=48000, description="dB, Hz or drive, by curve")


Curve = Annotated[list[CurvePoint], Field(min_length=1, max_length=64)]


def _ascending(curve):
    if any(later.time < earlier.time for earlier, later in zip(curve, curve[1:])):
        raise ValueError("Curve times must not decrease")


def _flat_envelope():
    return Envelope(attack=0, decay=0, sustain=1, release=0)


def _default_curve(value):
    return lambda: [CurvePoint(value=value)]


class PartialTrack(Model):
    frequency: Curve = Field(default_factory=_default_curve(440), description="Hz")
    level_db: Curve = Field(default_factory=_default_curve(-12), description="Sine amplitude in dB")

    @model_validator(mode="after")
    def check_curves(self):
        _ascending(self.frequency)
        _ascending(self.level_db)
        return self


class PartialBankLayer(LayerBase):
    kind: Literal["partial_bank"] = "partial_bank"
    envelope: Envelope = Field(default_factory=_flat_envelope)
    tracks: list[PartialTrack] = Field(default_factory=lambda: [PartialTrack()], min_length=1, max_length=32)


class NoiseBand(Model):
    low: float = Field(200, ge=20, le=24000)
    high: float = Field(2000, ge=20, le=24000)
    level_db: Curve = Field(default_factory=_default_curve(-18), description="RMS of this band in dB")

    @model_validator(mode="after")
    def check_band(self):
        if self.high <= self.low:
            raise ValueError("A noise band must end above its start")
        _ascending(self.level_db)
        return self


class BandNoiseLayer(LayerBase):
    kind: Literal["band_noise"] = "band_noise"
    envelope: Envelope = Field(default_factory=_flat_envelope)
    window: Literal[256, 1024] = Field(1024, description="Shorter follows attacks, longer resolves low bands")
    bands: list[NoiseBand] = Field(default_factory=lambda: [NoiseBand()], min_length=1, max_length=32)


class ShaperLayer(LayerBase):
    """A sine through a Chebyshev transfer curve, so each harmonic's amplitude is set directly."""
    kind: Literal["shaper"] = "shaper"
    envelope: Envelope = Field(default_factory=_flat_envelope)
    frequency: Curve = Field(default_factory=_default_curve(110), description="Hz")
    level_db: Curve = Field(default_factory=_default_curve(-12), description="Output amplitude in dB")
    drive: Curve = Field(default_factory=_default_curve(1), description="Input amplitude; below 1 is darker")
    harmonics: list[float] = Field(default_factory=lambda: [1.0, 0.5, 0.25], min_length=1, max_length=32,
                                   description="Amplitude of each harmonic at full drive")

    @model_validator(mode="after")
    def check_curves(self):
        _ascending(self.frequency)
        _ascending(self.level_db)
        _ascending(self.drive)
        return self


Layer = Annotated[
    FMLayer | NoiseLayer | SampleLayer | AdditiveLayer | SubtractiveLayer | GranularLayer
    | AmbientCallsLayer | EuclideanDroneLayer | PartialBankLayer | BandNoiseLayer | ShaperLayer,
    Field(discriminator="kind"),
]




