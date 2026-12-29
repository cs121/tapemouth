"""MIDI effects of an instrument track. They change the notes before the instrument plays them."""

from typing import Literal

from pydantic import Field

from models.base import Model

CHORDS = {
    "major": (0, 4, 7), "minor": (0, 3, 7), "sus2": (0, 2, 7), "sus4": (0, 5, 7), "major 7": (0, 4, 7, 11),
    "minor 7": (0, 3, 7, 10), "dominant 7": (0, 4, 7, 10), "diminished": (0, 3, 6), "fifth": (0, 7), "octave": (0, 12),
}
SCALES = {
    "major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10), "harmonic minor": (0, 2, 3, 5, 7, 8, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10), "phrygian": (0, 1, 3, 5, 7, 8, 10), "pentatonic major": (0, 2, 4, 7, 9),
    "pentatonic minor": (0, 3, 5, 7, 10), "blues": (0, 3, 5, 6, 7, 10), "whole tone": (0, 2, 4, 6, 8, 10),
}
TONICS = ("C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")
MIDI_FX_NAMES = {"arpeggiator": "Arpeggiator", "chord": "Chord Trigger", "repeater": "Note Repeater",
                 "randomizer": "Randomizer", "transposer": "Transposer", "velocity": "Velocity Processor"}
MIDI_FX_FIELDS = {"arpeggiator": ("arp_rate", "arp_order", "octaves", "gate"), "chord": ("chord",),
                  "repeater": ("arp_rate", "repeats", "echo_velocity", "echo_shift"),
                  "randomizer": ("pitch_random",), "transposer": ("shift", "scale", "tonic"),
                  "velocity": ("velocity_offset", "velocity_random")}
MAX_MIDI_FX = 8


class MidiFx(Model):
    kind: Literal["arpeggiator", "chord", "repeater", "randomizer", "transposer", "velocity"]
    enabled: bool = True
    arp_rate: Literal["1/4", "1/8", "1/8T", "1/16", "1/16T", "1/32"] = "1/16"
    arp_order: Literal["up", "down", "up/down", "as played", "random"] = "up"
    octaves: int = Field(1, ge=1, le=4)
    gate: float = Field(0.8, ge=0.1, le=1, description="Note length as a fraction of the step")
    chord: Literal["major", "minor", "sus2", "sus4", "major 7", "minor 7", "dominant 7", "diminished", "fifth",
                   "octave"] = "minor"
    shift: int = Field(0, ge=-24, le=24, description="Semitones")
    scale: Literal["off", "major", "minor", "harmonic minor", "dorian", "phrygian", "pentatonic major",
                   "pentatonic minor", "blues", "whole tone"] = Field("off", description="Move notes into this scale")
    tonic: Literal["C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"] = "C"
    repeats: int = Field(3, ge=1, le=16)
    echo_velocity: float = Field(0.75, ge=0.2, le=1, description="Velocity of each repeat relative to the one before")
    echo_shift: int = Field(0, ge=-12, le=12, description="Semitones added with each repeat")
    pitch_random: int = Field(0, ge=0, le=24, description="Largest random step in semitones")
    velocity_offset: int = Field(0, ge=-99, le=99)
    velocity_random: int = Field(0, ge=0, le=60)
