"""Plays the arpeggiator of an instrument track while keys are held down."""

from math import floor
from random import Random
from threading import Condition, Thread
from time import monotonic

from audio.midi_fx import apply_midi_fx, arpeggio_order
from models.arrangement import QUANTIZE_STEPS

LATE = 0.25  # a chord struck this much of a step after the grid still belongs to it


class LiveArpeggiator:
    """`settings()` returns (arpeggiator, effects behind it, tempo) or None.

    `clock()` returns the audible song position in beats, or None while the project is stopped. Notes follow the grid
    of a running song. Without one, the first key starts the pattern. A "repeater" in place of the arpeggiator plays
    all held notes on every step. `echo(pitch, velocity, delay, seconds)` plays repeats added by effects behind it.
    """

    def __init__(self, play, release, echo, settings, clock):
        self.play, self.release_note, self.echo = play, release, echo
        self.settings, self.clock = settings, clock
        self.changed = Condition()
        self.held = {}  # {key: ((pitch, velocity), ...)} in playing order
        self.last = ()
        self.struck = self.closing = False
        self.random = Random()
        self.thread = None

    def press(self, key, notes):
        with self.changed:
            self.held[key] = tuple(notes)
            self.last, self.struck = tuple(self.held.values()), True
            if self.thread is None:
                self.thread = Thread(target=self.run, name="AetherForge arpeggiator", daemon=True)
                self.thread.start()
            self.changed.notify_all()

    def lift(self, key):
        with self.changed:
            if self.held.pop(key, None) is not None:
                self.last = tuple(self.held.values()) or self.last
                self.changed.notify_all()

    def clear(self):
        with self.changed:
            self.held.clear()
            self.struck = False
            self.changed.notify_all()

    def close(self):
        with self.changed:
            self.closing = True
            self.changed.notify_all()
        if self.thread is not None:
            self.thread.join(1)

    def wait(self, deadline, condition):
        """Sleep until the deadline. Returns True when the condition ended it early."""
        with self.changed:
            return self.changed.wait_for(lambda: self.closing or condition(), max(0, deadline - monotonic()))

    def on_grid(self, deadline, step, seconds_per_beat, first):
        """Move the time of a note onto the grid of a running song."""
        now, beat = monotonic(), self.clock()
        if beat is None:
            return deadline
        if first:
            phase = beat / step - floor(beat / step)
            return now if phase < LATE else now + (1 - phase) * step * seconds_per_beat
        line = round((beat + (deadline - now) / seconds_per_beat) / step) * step
        return now + (line - beat) * seconds_per_beat

    def run(self):
        while True:
            with self.changed:
                self.changed.wait_for(lambda: self.closing or self.struck or self.held)
            if self.closing:
                return
            self.play_pattern()

    def play_pattern(self):
        count, deadline = 0, monotonic()
        while (settings := self.settings()) is not None:
            effect, behind, bpm = settings
            step, seconds_per_beat = QUANTIZE_STEPS[effect.arp_rate], 60 / bpm
            deadline = self.on_grid(deadline, step, seconds_per_beat, count == 0)
            if self.wait(deadline, lambda: not (self.held or self.struck)):
                return
            with self.changed:
                self.struck = False
                chord = [note for notes in self.last for note in notes]
            chosen = list(dict.fromkeys(chord))
            if effect.kind == "arpeggiator":
                order = arpeggio_order(chosen, effect)
                chosen = [self.random.choice(order) if effect.arp_order == "random" else order[count % len(order)]]
            notes = apply_midi_fx([(0, 1, *note) for note in chosen], behind, seed=None)
            voices = [(("arpeggio", number), note) for number, note in enumerate(note for note in notes if not note[0])]
            started = monotonic()
            for voice, (_, _, sounding, level) in voices:
                self.play(voice, sounding, level)
            for delay, _, sounding, level in notes:
                if delay:
                    self.echo(sounding, level, delay * seconds_per_beat, step * seconds_per_beat * effect.gate)
            self.wait(started + step * seconds_per_beat * effect.gate, lambda: False)
            for voice, _ in voices:
                self.release_note(voice)
            # Counting on from the planned time keeps the tempo even when a note starts late.
            count, deadline = count + 1, max(deadline + step * seconds_per_beat, started)
            with self.changed:
                if self.closing or not (self.held or self.struck):
                    return
        self.clear()
