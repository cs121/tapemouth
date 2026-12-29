"""Software instruments for MIDI tracks. Every field is a plain number or choice, so projects stay readable."""

from typing import Literal

from pydantic import Field, model_validator

from models.base import Model
from models.drum_kit import DrumKit

Waveform = Literal["sine", "triangle", "saw", "square", "noise"]


class Instrument(Model):
    kind: Literal["synth", "sampler", "drums"] = "synth"
    patch: str = Field("Init", min_length=1, max_length=80)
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
    # amplitude envelope, shared by the synth and the sampler
    attack: float = Field(0.005, ge=0, le=5)
    decay: float = Field(0.3, ge=0.001, le=10)
    sustain: float = Field(0.7, ge=0, le=1)
    release: float = Field(0.2, ge=0.005, le=8)
    # sampler
    sample_id: str = Field("", pattern=r"^(?:[a-f0-9]{64})?$")
    root: int = Field(60, ge=0, le=127, description="MIDI note that plays the sample at its original pitch")
    one_shot: bool = Field(False, description="Play the whole sample regardless of the note length")
    # drums
    kit: Literal["808", "studio", "industrial"] = "808"
    tune: float = Field(0, ge=-12, le=12)
    kit_decay: float = Field(1, ge=0.3, le=2.5)
    drum_kit: DrumKit | None = Field(None, description="Recorded kit that plays instead of the synthetic one")

    @model_validator(mode="after")
    def check_sampler(self):
        if self.kind == "sampler" and not self.sample_id:
            raise ValueError("The sampler needs a sample.")
        return self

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
