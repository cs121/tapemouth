"""Quarter-note positions, tempi and bar-aligned meter sections. A tempo ramp is a series of short constant steps."""

from bisect import bisect_right
from functools import lru_cache
from math import ceil, floor
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from models.base import Model

Denominator = Literal[2, 4, 8, 16]
MAX_EVENTS = 512
RAMP_STEP = 0.25  # beats
MAX_RAMP_STEPS = 256


class TempoChange(Model):
    model_config = ConfigDict(frozen=True)
    beat: float = Field(gt=0, le=60000)
    bpm: float = Field(ge=40, le=300)
    ramp: bool = Field(False, description="Glide to the tempo of the next change")


class MeterChange(Model):
    model_config = ConfigDict(frozen=True)
    beat: float = Field(gt=0, le=60000)
    numerator: int = Field(ge=1, le=16)
    denominator: Denominator


class TimeMap:
    """Snapshot for a running mix. Negative times extend the initial bar for count-in."""

    def __init__(self, bpm, tempos, numerator, denominator, meters, ramp=False):
        self.marks = (0, *(point.beat for point in tempos))  # changes set by the user
        self.tempi = (bpm, *(point.bpm for point in tempos))
        self.ramps = (*(ramp, *(point.ramp for point in tempos))[:-1], False)
        steps = []
        for i, (start, tempo) in enumerate(zip(self.marks, self.tempi)):
            count = 1
            if self.ramps[i]:
                count = max(1, min(MAX_RAMP_STEPS, ceil((self.marks[i + 1] - start) / RAMP_STEP)))
            width = (self.marks[i + 1] - start) / count if count > 1 else 0
            rise = (self.tempi[i + 1] - tempo) / count if count > 1 else 0
            steps += [(start + k * width, tempo + (k + 0.5) * rise) for k in range(count)]
        self.beats, self.bpms = zip(*steps)
        seconds = [0.]
        for i, beat in enumerate(self.beats[1:]):
            seconds.append(seconds[-1] + (beat - self.beats[i]) * 60 / self.bpms[i])
        self.times = tuple(seconds)
        self.starts = (0, *(point.beat for point in meters))
        self.signatures = ((numerator, denominator), *((p.numerator, p.denominator) for p in meters))
        self.sizes = tuple(n * 4 / d for n, d in self.signatures)
        bars = [0]
        for i, point in enumerate(meters):
            # A change in mid-bar closes a short measure, as in an imported MIDI pickup.
            bars.append(bars[-1] + max(1, ceil((point.beat - self.starts[i]) / self.sizes[i] - 1e-9)))
        self.numbers = tuple(bars)

    def bpm_at(self, beat):
        i = max(0, bisect_right(self.marks, beat) - 1)
        if not self.ramps[i]:
            return self.tempi[i]
        phase = (beat - self.marks[i]) / (self.marks[i + 1] - self.marks[i])
        return self.tempi[i] + max(0, phase) * (self.tempi[i + 1] - self.tempi[i])

    def seconds(self, beat):
        i = max(0, bisect_right(self.beats, beat) - 1)
        return self.times[i] + (beat - self.beats[i]) * 60 / self.bpms[i]

    def beat(self, seconds):
        i = max(0, bisect_right(self.times, seconds) - 1)
        return self.beats[i] + (seconds - self.times[i]) * self.bpms[i] / 60

    def span(self, start, end):
        return self.seconds(end) - self.seconds(start)

    def advance(self, beat, seconds):
        return self.beat(self.seconds(beat) + seconds)

    def meter(self, beat):
        return self.signatures[max(0, bisect_right(self.starts, beat) - 1)]

    def bar(self, beat):
        i = max(0, bisect_right(self.starts, beat) - 1)
        return self.numbers[i] + floor((beat - self.starts[i]) / self.sizes[i] + 1e-10)

    def downbeat(self, number):
        i = max(0, bisect_right(self.numbers, number) - 1)
        return self.starts[i] + (number - self.numbers[i]) * self.sizes[i]

    def ceil_bar(self, beat):
        number = self.bar(beat)
        return self.downbeat(number + (beat > self.downbeat(number) + 1e-9))

    def bars(self, start, end):
        for number in range(self.bar(start), self.bar(end) + 1):
            first = self.downbeat(number)
            yield number, first, self.downbeat(number + 1), 4 / self.meter(first)[1]


@lru_cache(maxsize=64)
def time_map(bpm, tempos=(), numerator=4, denominator=4, meters=(), ramp=False):
    return TimeMap(bpm, tempos, numerator, denominator, meters, ramp)


class MusicalTime(Model):
    bpm: float = Field(120, ge=40, le=300)
    bpm_ramp: bool = Field(False, description="Glide from the first tempo to the next change")
    numerator: int = Field(4, ge=1, le=16)
    denominator: Denominator = 4
    tempos: list[TempoChange] = Field(default_factory=list, max_length=MAX_EVENTS)
    meters: list[MeterChange] = Field(default_factory=list, max_length=MAX_EVENTS)

    @model_validator(mode="after")
    def check_time_order(self):
        for points in (self.tempos, self.meters):
            if any(a.beat >= b.beat for a, b in zip(points, points[1:])):
                raise ValueError("Tempo and meter changes need unique, increasing positions.")
        return self

    @property
    def clock(self):
        return time_map(self.bpm, tuple(self.tempos), self.numerator, self.denominator, tuple(self.meters),
                        self.bpm_ramp)
