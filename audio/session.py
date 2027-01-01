"""Generate editable, repeatable accompaniment from scale degrees in the project key."""

from random import Random

from models.arrangement import AudioTrack, MidiClip, MidiNote
from services.sound_library import default_patch

PLAYERS = ("Drums", "Bass", "Keys")
STYLES = ("Pop", "House", "Shuffle")


def session_tracks(model, first_bar, bars, degrees, players=PLAYERS, style="Pop", intensity=70, seed=1, follow=False):
    """With `follow`, the chord track decides. The scale degrees then only fill the time before its first chord."""
    if not degrees or any(degree not in range(1, 8) for degree in degrees):
        raise ValueError("Enter scale degrees 1 through 7 separated by spaces.")
    if not players:
        raise ValueError("Select at least one player.")
    tonic = model.key.split()[0]
    root = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[tonic[0]]
    root += {"♯": 1, "♭": -1}.get(tonic[1:], 0)
    scale = sorted((pitch - root) % 12 for pitch in model.scale_pitches)
    start, end = model.clock.downbeat(first_bar), model.clock.downbeat(first_bar + bars)

    def tone(index):
        return root + scale[index % 7] + 12 * (index // 7)

    def harmony(at, degree):
        mark = model.chord_at(at) if follow else None
        return [tone(degree + step) for step in (0, 2, 4)] if mark is None else mark.pitches

    result = []
    for player in players:
        rng = Random(seed + PLAYERS.index(player))
        notes = []

        def play(at, gate, pitch, accent=0):
            velocity = max(1, min(127, round(45 + intensity * 0.65) + accent + rng.randint(-6, 6)))
            notes.append(MidiNote(pitch=pitch, start=at - start, length=min(gate, end - at), velocity=velocity))

        for i in range(bars):
            bar = first_bar + i
            first, last = model.clock.downbeat(bar), model.clock.downbeat(bar + 1)
            n, d = model.clock.meter(first)
            pulse = 12 / d if d == 8 and n >= 6 and n % 3 == 0 else 4 / d
            degree = degrees[i % len(degrees)] - 1
            chord = None
            for j in range(n):
                at = first + j * pulse
                if at >= last - 1e-8:
                    break
                before, chord = chord, harmony(at, degree)
                changed = chord != before
                offbeat = at + pulse * (2 / 3 if style == "Shuffle" else 0.5)
                extra = offbeat < last - 1e-8 and rng.random() < intensity / 100
                if player == "Drums":
                    play(at, 0.12, 42, -17)
                    if j % 2:
                        play(at, 0.18, 38, 6)
                    if not j % 2 or style == "House":
                        play(at, 0.2, 36, 12)
                    if extra:
                        fill = (i + 1) % 4 == 0 and at + pulse >= last
                        play(offbeat, 0.15, 45 if fill else 46 if style == "House" else 42, -11)
                elif player == "Bass":
                    pitch = 36 + (chord[min(2, len(chord) - 1)] if j == 2 and intensity > 50 and not changed else chord[0])
                    play(at, pulse * (0.4 if extra else 0.85), pitch, 5 if not j else 0)
                    if extra:
                        play(offbeat, pulse * 0.24, 36 + rng.choice(chord), -9)
                elif changed or style == "House" or extra:
                    attack = offbeat if style == "House" and offbeat < last else at
                    for pitch in chord:
                        play(attack, min(last - attack, pulse * (0.96 if not j else 0.5)), 60 + pitch, -6)

        instrument, effects = default_patch("Drum Kit" if player == "Drums" else player)
        name = f"{style} {player}"
        clip = MidiClip(name=name, beat=start, beats=end - start, notes=sorted(notes, key=lambda note: note.start))
        result.append(AudioTrack(name=name, kind="instrument", instrument=instrument.model_copy(deep=True),
                                 effects=[effect.model_copy(deep=True) for effect in effects], clips=[clip]))
    return result
