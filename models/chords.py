"""Chords of the chord track: names, pitches and detection from played notes."""

import re
from typing import Literal

from pydantic import Field

from models.base import Model
from models.midi_fx import TONICS

QUALITIES = {
    "": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10),
    "sus2": (0, 2, 7), "sus4": (0, 5, 7), "dim": (0, 3, 6), "aug": (0, 4, 8), "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9),
    "m7♭5": (0, 3, 6, 10), "dim7": (0, 3, 6, 9), "add9": (0, 4, 7, 14), "9": (0, 4, 7, 10, 14),
    "m9": (0, 3, 7, 10, 14), "5": (0, 7),
}
SPELLINGS = {"maj": "", "min": "m", "-": "m", "min7": "m7", "-7": "m7", "M7": "maj7", "sus": "sus4", "°": "dim",
             "o": "dim", "+": "aug", "°7": "dim7", "ø": "m7♭5"}
LETTERS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


class ChordMark(Model):
    """A chord that lasts until the next one."""

    beat: float = Field(ge=0)
    root: int = Field(ge=0, le=11)
    quality: Literal["", "m", "7", "maj7", "m7", "sus2", "sus4", "dim", "aug", "6", "m6", "m7♭5", "dim7", "add9", "9",
                     "m9", "5"] = ""

    @property
    def name(self):
        return TONICS[self.root] + self.quality

    @property
    def pitches(self):
        """Pitches above C, starting with the root."""
        return [self.root + step for step in QUALITIES[self.quality]]


def parse_chord(text, beat=0.0):
    """Read names such as Dm7, F#m, B♭maj7 or Gsus4."""
    match = re.fullmatch(r"([A-Ga-g])([#♯b♭]?)(.*)", text.strip())
    if match is None:
        raise ValueError("Enter a chord such as C, Dm7, F♯m or Gsus4.")
    letter, accidental, quality = match.groups()
    quality = quality.strip().replace("b5", "♭5")
    quality = SPELLINGS.get(quality, quality)
    if quality not in QUALITIES:
        raise ValueError(f"Unknown chord type: {quality}. Available: {', '.join(filter(None, QUALITIES))}.")
    root = LETTERS[letter.upper()] + {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(accidental, 0)
    return ChordMark(beat=beat, root=root % 12, quality=quality)


def detect_chord(notes, beat=0.0):
    """The chord that explains the notes best, given as (weight, pitch). None if no chord fits well."""
    weights = [0.0] * 12
    for weight, pitch in notes:
        weights[pitch % 12] += weight
    total = sum(weights)
    if not total or sum(weight > 0.04 * total for weight in weights) < 2:
        return None
    bass = min(pitch for _, pitch in notes) % 12
    best, result = 0.6, None
    for root in range(12):
        for quality, steps in QUALITIES.items():
            tones = {(root + step) % 12 for step in steps}
            missing = sum(weights[tone] <= 0.04 * total for tone in tones)
            score = sum(weights[tone] for tone in tones) / total - 0.17 * missing + (0.1 if root == bass else 0)
            if score > best + 1e-9:
                best, result = score, ChordMark(beat=beat, root=root, quality=quality)
    return result
