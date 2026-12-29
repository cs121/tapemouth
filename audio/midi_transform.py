"""MIDI Transform: choose notes by condition and change their position, pitch, velocity and length."""

from dataclasses import dataclass, field
from random import Random

TICKS = 960  # per quarter note
SHORTEST = 1 / 64
OPERATIONS = {
    "position": ("Keep", "Add", "Random ±", "Quantize"),
    "pitch": ("Keep", "Add", "Random ±", "Set to", "Flip around"),
    "velocity": ("Keep", "Add", "Random ±", "Set to", "Scale %", "Ramp"),
    "length": ("Keep", "Add", "Random ±", "Set to", "Scale %", "Quantize"),
}
PLACES = ("All positions", "On the beat", "Off the beat")


@dataclass
class Transform:
    """Positions and lengths are in ticks. An operation is (name, value, end value of a ramp)."""

    pitches: tuple = (0, 127)
    velocities: tuple = (1, 127)
    place: str = PLACES[0]
    operations: dict = field(default_factory=dict)


PRESETS = {
    "Humanize": Transform(operations={"position": ("Random ±", 12, 0), "velocity": ("Random ±", 10, 0),
                                      "length": ("Random ±", 12, 0)}),
    "Crescendo": Transform(operations={"velocity": ("Ramp", 40, 115)}),
    "Fixed Velocity": Transform(operations={"velocity": ("Set to", 96, 0)}),
    "Scaled Velocity": Transform(operations={"velocity": ("Scale %", 80, 0)}),
    "Fixed Note Length": Transform(operations={"length": ("Set to", 240, 0)}),
    "Quantize Note Length": Transform(operations={"length": ("Quantize", 240, 0)}),
    "Random Pitch": Transform(operations={"pitch": ("Random ±", 5, 0)}),
    "Reverse Pitch": Transform(operations={"pitch": ("Flip around", 60, 0)}),
    "Accent the Beat": Transform(place=PLACES[1], operations={"velocity": ("Add", 18, 0)}),
    "Transposition": Transform(operations={"pitch": ("Add", 12, 0)}),
}


def matching(notes, transform, place_of):
    """Indices of the notes that meet the conditions. `place_of(note)` is the distance in beats from a beat."""
    low, high = transform.pitches
    soft, loud = transform.velocities
    result = []
    for index, note in enumerate(notes):
        on_beat = place_of(note) < 0.02
        if (low <= note.pitch <= high and soft <= note.velocity <= loud
                and (transform.place == PLACES[0] or on_beat == (transform.place == PLACES[1]))):
            result.append(index)
    return result


def transformed(notes, indices, transform, seed=None):
    """All notes, with the operations applied to the chosen ones."""
    random, chosen = Random(seed), set(indices)
    starts = [notes[index].start for index in chosen]
    first, last = (min(starts), max(starts)) if starts else (0, 0)

    def operate(name, value, phase, scale=1):
        kind, amount, end = transform.operations.get(name, ("Keep", 0, 0))
        amount, end = amount * scale, end * scale
        if kind == "Add":
            return value + amount
        if kind == "Random ±":
            spread = random.uniform(-amount, amount)
            return value + (spread if scale != 1 else round(spread))
        if kind == "Set to":
            return amount
        if kind == "Scale %":
            return value * amount / scale / 100
        if kind == "Flip around":
            return 2 * amount - value
        if kind == "Ramp":
            return amount + (end - amount) * phase
        if kind == "Quantize" and amount > 0:
            return round(value / amount) * amount
        return value

    def limited(value, low, high):
        return max(low, min(high, round(value)))

    result = []
    for index, note in enumerate(notes):
        if index in chosen:
            phase = (note.start - first) / (last - first) if last > first else 0
            note = note.model_copy(update={
                "start": max(0.0, operate("position", note.start, phase, 1 / TICKS)),
                "pitch": limited(operate("pitch", note.pitch, phase), 0, 127),
                "velocity": limited(operate("velocity", note.velocity, phase), 1, 127),
                "length": max(SHORTEST, operate("length", note.length, phase, 1 / TICKS))})
        result.append(note)
    return result
