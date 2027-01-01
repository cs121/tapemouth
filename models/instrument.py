"""Software instruments for MIDI tracks. Every field is a plain number or choice, so projects stay readable."""

from typing import Literal

from pydantic import Field, model_validator

from models.base import Model
from models.drum_kit import DrumKit
from models.processing import ExternalPlugin
from models.sample_map import SampleMap, Zone

Waveform = Literal["sine", "triangle", "saw", "square", "noise", "wavetable", "string", "body"]
Warp = Literal["off", "bend", "sync", "pulse"]
FilterType = Literal["off", "low 12", "low 24", "band", "high", "notch"]
LfoShape = Literal["sine", "triangle", "saw", "square", "random"]
LfoSync = Literal["off", "4", "2", "1", "3/4", "2/3", "1/2", "3/8", "1/3", "1/4", "1/6", "1/8"]
Source = Literal["envelope 2", "lfo 1", "lfo 2", "velocity", "key", "wheel", "random"]
Target = Literal["pitch", "pitch 2", "shape 1", "shape 2", "warp 1", "warp 2", "mix", "fm", "noise", "cutoff", "cutoff 2",
                 "resonance", "drive", "volume", "pan", "morph"]
WAVETABLES = ("Basic Shapes", "Pulse Width", "Harmonic Sweep", "Resonant Saw", "Vowels", "Choir", "Digital FM", "Metal",
              "Organ", "Glass", "Growl", "Sync Sweep", "Hollow", "Spectral", "Digital Dust", "Bright Stack",
              "Bowed String", "Brass Bell", "Woodwind Reed", "Electric Piano")
DRAWN = "drawn:"  # up to eight spectra, 32 harmonics each, a hexadecimal digit per harmonic
TABLE = "|".join((*WAVETABLES, "[a-f0-9]{64}", f"{DRAWN}[a-f0-9]{{32}}(?:-[a-f0-9]{{32}}){{0,7}}"))


class Modulation(Model):
    """One connection. The amount reaches from -1 to 1 whatever the target is."""

    source: Source = "lfo 1"
    target: Target = "pitch"
    amount: float = Field(0, ge=-1, le=1)


class Instrument(Model):
    kind: Literal["synth", "sampler", "drums"] = "synth"
    patch: str = Field("Init", min_length=1, max_length=80)
    hosted: ExternalPlugin | None = Field(None, description="Plug-in that plays this sound. A track takes it over as its instrument.")
    volume_db: float = Field(-10, ge=-60, le=12)
    # synth
    osc1: Waveform = "saw"
    osc2: Waveform = "saw"
    osc_mix: float = Field(0.4, ge=0, le=1, description="0 plays oscillator 1, 1 plays oscillator 2")
    osc2_pitch: float = Field(0, ge=-24, le=24, description="Semitones")
    detune: float = Field(8, ge=0, le=50, description="Unison and oscillator detune in cents")
    voices: int = Field(2, ge=1, le=7)
    width: float = Field(0.5, ge=0, le=1)
    sub: float = Field(0, ge=0, le=1)
    noise: float = Field(0, ge=0, le=1)
    fm: float = Field(0, ge=0, le=10, description="FM index of oscillator 1")
    fm_ratio: float = Field(2, ge=0.25, le=12)
    fm_decay: float = Field(0.6, ge=0.01, le=8)
    cutoff: float = Field(6000, ge=20, le=20000, description="Filter cutoff in Hz")
    resonance: float = Field(0.8, ge=0.3, le=12)
    env_amount: float = Field(0, ge=-4, le=6, description="Filter envelope depth in octaves")
    filter_decay: float = Field(0.4, ge=0.01, le=8)
    vibrato: float = Field(0, ge=0, le=1, description="Depth in semitones")
    vibrato_rate: float = Field(5, ge=0.1, le=12)
    drive: float = Field(0, ge=0, le=1)
    table1: str = Field("Basic Shapes", pattern=f"^(?:{TABLE})$", description="Factory wavetable, drawn harmonics or the id of a sample")
    table2: str = Field("Basic Shapes", pattern=f"^(?:{TABLE})$")
    shape1: float = Field(0, ge=0, le=1, description="Position in the wavetable, pulse width, brightness or material")
    shape2: float = Field(0, ge=0, le=1)
    warp1: float = Field(0, ge=0, le=1, description="Bends the wavetable, or damps a string or body")
    warp2: float = Field(0, ge=0, le=1)
    warp_mode1: Warp = "off"
    warp_mode2: Warp = "off"
    # filters, modulation and voices, shared by the synth and the sampler
    filter1: FilterType = "low 12"
    filter2: FilterType = "off"
    cutoff2: float = Field(12000, ge=20, le=20000)
    resonance2: float = Field(0.7, ge=0.3, le=12)
    parallel: bool = Field(False, description="The filters lie side by side instead of one after the other")
    key_track: float = Field(0.5, ge=0, le=1, description="How far the cutoff follows the keyboard")
    velocity_track: float = Field(1.5, ge=0, le=4, description="Octaves the velocity opens the filter")
    filter_attack: float = Field(0, ge=0, le=8)
    filter_sustain: float = Field(0, ge=0, le=1)
    filter_release: float = Field(0.3, ge=0.005, le=8)
    lfo1_shape: LfoShape = "sine"
    lfo1_rate: float = Field(4, ge=0.02, le=40, description="Hertz")
    lfo1_sync: LfoSync = Field("off", description="Beats per cycle in place of the rate")
    lfo1_fade: float = Field(0, ge=0, le=8, description="Seconds until the LFO has its full depth")
    lfo2_shape: LfoShape = "triangle"
    lfo2_rate: float = Field(0.5, ge=0.02, le=40)
    lfo2_sync: LfoSync = "off"
    lfo2_fade: float = Field(0, ge=0, le=8)
    modulations: list[Modulation] = Field(default_factory=list, max_length=8)
    mode: Literal["poly", "mono", "legato"] = "poly"
    glide: float = Field(0, ge=0, le=3, description="Seconds")
    # amplitude envelope, shared by the synth and the sampler
    attack: float = Field(0.005, ge=0, le=5)
    decay: float = Field(0.3, ge=0.001, le=10)
    sustain: float = Field(0.7, ge=0, le=1)
    release: float = Field(0.2, ge=0.005, le=8)
    # sampler
    sample_id: str = Field("", pattern=r"^(?:[a-f0-9]{64})?$")
    root: int = Field(60, ge=0, le=127, description="MIDI note that plays the sample at its original pitch")
    one_shot: bool = Field(False, description="Play the whole sample regardless of the note length")
    grains: bool = Field(False, description="Play short pieces around the place that shape1 names, in any pitch at the same speed")
    grain_size: float = Field(0.12, ge=0.01, le=0.6, description="Seconds")
    grain_spray: float = Field(0.15, ge=0, le=1, description="How far the pieces scatter around their place")
    grain_speed: float = Field(0, ge=-2, le=2, description="How fast the place wanders, 1 is the original speed")
    morph: float = Field(0, ge=0, le=1, description="From the recording of a zone to its second one")
    sample_map: SampleMap | None = Field(None, description="Many recordings that play instead of the single sample")
    articulation: int = Field(0, ge=0, le=63)
    layer: float = Field(0, ge=0, le=1, description="Level of the oscillators beside the recordings")
    # drums
    kit: Literal["808", "studio", "industrial"] = "808"
    tune: float = Field(0, ge=-12, le=12)
    kit_decay: float = Field(1, ge=0.3, le=2.5)
    drum_kit: DrumKit | None = Field(None, description="Recorded kit that plays instead of the synthetic one")

    @model_validator(mode="before")
    @classmethod
    def leave_samples_unfiltered(cls, data):
        if isinstance(data, dict) and data.get("kind") == "sampler" and "filter1" not in data:
            return {**data, "filter1": "off"}
        return data

    @model_validator(mode="after")
    def check_sampler(self):
        if self.kind == "sampler" and not (self.sample_id or self.sample_map):
            raise ValueError("The sampler needs a sample.")
        return self

    @property
    def zones(self):
        """What the sampler plays. A single sample is a map with one zone."""
        if self.sample_map is not None:
            return self.sample_map
        return SampleMap(name=self.patch, zones=[Zone(sample_id=self.sample_id, root=self.root)])

    @property
    def morphs(self):
        return self.kind == "sampler" and self.sample_map is not None and any(zone.morph for zone in self.sample_map.zones)

    @property
    def recorded(self):
        return self.kind == "drums" and self.drum_kit is not None

    def group_of(self, pitch):
        return drum_group(pitch, self.drum_names().get(pitch, ""))

    @property
    def drum_groups(self):
        """The groups of drums this kit has, in the order of their channel strips."""
        found = {drum_group(note, name) for note, name in self.drum_names().items()}
        return [group for group in DRUM_GROUPS if group in found]

    def drum_names(self):
        """Names of the keys that play a drum."""
        return {piece.note: piece.name for piece in self.drum_kit.pieces} if self.recorded else DRUM_NAMES


NOTE_NAMES = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")


def note_name(pitch):
    """MIDI note 60 is C3, as in Logic."""
    return f"{NOTE_NAMES[pitch % 12]}{pitch // 12 - 2}"


DRUM_GROUPS = ("Kick", "Snare", "Hi-Hat", "Toms", "Cymbals", "Percussion")  # one channel strip each
GROUP_WORDS = (("Hi-Hat", ("hat", "hihat")), ("Kick", ("kick", "bass drum")), ("Toms", ("tom",)),
               ("Snare", ("snare", "rim", "side stick", "sidestick", "clap")),
               ("Cymbals", ("cymbal", "crash", "ride", "china", "splash")))
GROUP_NOTES = {"Kick": (35, 36), "Snare": (37, 38, 39, 40), "Hi-Hat": (42, 44, 46), "Toms": (41, 43, 45, 47, 48, 50),
               "Cymbals": (49, 51, 52, 53, 55, 57, 59)}


def drum_group(note, name=""):
    """The channel strip of a drum: by the name its kit gives it, otherwise by the General MIDI note."""
    words = name.lower()
    for group, keys in GROUP_WORDS:
        if any(key in words for key in keys):
            return group
    return next((group for group, notes in GROUP_NOTES.items() if note in notes), "Percussion")


DRUM_NAMES = {
    35: "Kick 2", 36: "Kick", 37: "Rimshot", 38: "Snare", 39: "Clap", 40: "Snare 2", 41: "Low Tom", 42: "Closed Hat",
    43: "Low Tom 2", 44: "Pedal Hat", 45: "Mid Tom", 46: "Open Hat", 47: "Mid Tom 2", 48: "High Tom", 49: "Crash",
    50: "High Tom 2", 51: "Ride", 54: "Tambourine", 56: "Cowbell", 57: "Crash 2", 59: "Ride 2", 70: "Shaker",
    75: "Claves",
}
