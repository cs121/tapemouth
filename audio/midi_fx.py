"""Applies MIDI effects to notes given as (start in beats, length, pitch, velocity)."""

from random import Random

from models.arrangement import QUANTIZE_STEPS
from models.midi_fx import CHORDS, SCALES, TONICS


def arpeggio_order(held, effect):
    """Pitch and velocity sequence of the held notes, which arrive in playing order."""
    notes = held if effect.arp_order == "as played" else sorted(held)
    notes = [(pitch + 12 * octave, velocity) for octave in range(effect.octaves) for pitch, velocity in notes]
    if effect.arp_order == "down":
        notes.reverse()
    elif effect.arp_order == "up/down":
        notes += notes[-2:0:-1]
    return notes


def arpeggiate(notes, effect):
    step, random = QUANTIZE_STEPS[effect.arp_rate], Random(0)
    # Every note covers whole steps, so even a very short one plays once.
    waiting = []
    for start, length, pitch, velocity in sorted(notes):
        first = round(start / step)
        waiting.append((first, max(first + 1, round((start + length) / step)), pitch, velocity))
    waiting.sort(key=lambda note: note[0])
    result, held, index, position, count = [], [], 0, 0, 0
    while index < len(waiting) or held:
        if not held:
            position, count = max(position, waiting[index][0]), 0
        before = held
        held = [note for note in held if note[1] > position]
        while index < len(waiting) and waiting[index][0] <= position:
            if waiting[index][1] > position:
                held.append(waiting[index])
            index += 1
        if not held:
            continue
        if not any(note in before for note in held):
            count = 0
        order = arpeggio_order(list(dict.fromkeys((pitch, velocity) for *_, pitch, velocity in held)), effect)
        pitch, velocity = random.choice(order) if effect.arp_order == "random" else order[count % len(order)]
        result.append((position * step, step * effect.gate, pitch, velocity))
        position, count = position + 1, count + 1
    return result


def into_scale(pitch, effect):
    """The nearest note of the scale, the lower one when two are equally near."""
    if effect.scale == "off":
        return pitch
    root, steps = TONICS.index(effect.tonic), SCALES[effect.scale]
    return next(pitch + step for step in (0, -1, 1, -2, 2, -3, 3) if (pitch + step - root) % 12 in steps)


def echoes(notes, effect):
    step = QUANTIZE_STEPS[effect.arp_rate]
    return sorted((start + index * step, length, pitch + index * effect.echo_shift,
                   max(1, round(velocity * effect.echo_velocity ** index)))
                  for start, length, pitch, velocity in notes for index in range(effect.repeats + 1))


def apply_midi_fx(notes, effects, seed=0):
    """Random values repeat for the same seed. With None they differ each time, as for live notes."""
    for effect in effects:
        if not effect.enabled:
            continue
        if effect.kind == "arpeggiator":
            notes = arpeggiate(notes, effect)
        elif effect.kind == "chord":
            notes = [(start, length, pitch + interval, velocity) for start, length, pitch, velocity in notes
                     for interval in CHORDS[effect.chord]]
        elif effect.kind == "transposer":
            notes = [(start, length, into_scale(pitch + effect.shift, effect), velocity)
                     for start, length, pitch, velocity in notes]
        elif effect.kind == "repeater":
            notes = echoes(notes, effect)
        elif effect.kind == "randomizer":
            random, spread = Random(seed), effect.pitch_random
            notes = [(start, length, pitch + random.randint(-spread, spread), velocity)
                     for start, length, pitch, velocity in notes]
        else:
            random, spread = Random(seed), effect.velocity_random
            notes = [(start, length, pitch, max(1, min(127, velocity + effect.velocity_offset
                                                       + random.randint(-spread, spread))))
                     for start, length, pitch, velocity in notes]
    return [note for note in notes if 0 <= note[2] <= 127]


def split_arpeggiator(effects):
    """Return (effects in front, first active arpeggiator or None, effects behind). Others are left out."""
    active = [effect for effect in effects if effect.enabled]
    index = next((index for index, effect in enumerate(active) if effect.kind == "arpeggiator"), None)
    if index is None:
        return active, None, []
    return active[:index], active[index], [effect for effect in active[index:] if effect.kind != "arpeggiator"]


def live_notes(effects, pitch, velocity):
    """What one played key starts without an arpeggiator: (delay in beats, pitch, velocity)."""
    return [(start, number, level) for start, _, number, level in
            apply_midi_fx([(0, 1, pitch, velocity)], effects, seed=None)]
