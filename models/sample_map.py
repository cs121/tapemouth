"""Recordings spread over the keyboard: velocity layers, alternating takes, loops, key switches and release sounds."""

from typing import Literal

from pydantic import ConfigDict, Field, model_serializer, model_validator

from models.base import Model
from models.drum_kit import Pitch, SampleID


class Partner(Model):
    """A second recording that a zone can turn into."""

    model_config = ConfigDict(frozen=True)

    sample_id: SampleID
    name: str = Field("", max_length=80)
    shift: float = Field(0, ge=-120, le=120, description="Semitones that bring it to the pitch of the first recording")


class Zone(Model):
    """One recording and the keys and velocities that play it. Places inside the recording are frames of its file."""

    sample_id: SampleID
    low: Pitch = 0
    high: Pitch = 127
    root: float = Field(60, ge=-60, le=187, description="Note that plays the recording at its own pitch")
    key_track: float = Field(1, ge=-1, le=2, description="0 plays every key at the same pitch")
    low_velocity: int = Field(1, ge=1, le=127)
    high_velocity: int = Field(127, ge=1, le=127)
    gain_db: float = Field(0, ge=-96, le=48)
    pan: float = Field(0, ge=-1, le=1)
    track: float = Field(1, ge=0, le=1, description="0 plays every velocity at the recorded level")
    shape: float = Field(1.4, ge=0.1, le=4, description="Exponent of the velocity curve")
    full: int = Field(127, ge=1, le=127, description="Velocity at which it reaches its recorded level")
    start: int = Field(0, ge=0)
    end: int = Field(0, ge=0, description="0 plays to the end of the file")
    loop: Literal["off", "on", "held", "one_shot"] = "off"
    loop_start: int = Field(0, ge=0)
    loop_end: int = Field(0, ge=0)
    loop_fade: int = Field(0, ge=0)
    turn: int = Field(0, ge=0, le=127, description="Place among the alternating takes")
    turns: int = Field(1, ge=1, le=128)
    on_release: bool = Field(False, description="Sounds when the key comes up")
    fall: float = Field(0, ge=0, le=60, description="Decibels per second a release sound loses while the key is held")
    group: int = Field(0, ge=0, le=2 ** 31)
    stopped_by: int = Field(0, ge=0, le=2 ** 31)
    articulation: int = Field(-1, ge=-1, le=63, description="-1 belongs to every articulation")
    release: float = Field(1, gt=0, le=50, description="Factor of the instrument's release time")
    fade_in: tuple[int, int] = Field((0, 0), description="Velocities between which the layer fades in")
    fade_out: tuple[int, int] = (0, 0)
    morph: Partner | None = None

    @model_validator(mode="after")
    def check_ranges(self):
        if self.low > self.high or self.low_velocity > self.high_velocity:
            raise ValueError("A zone needs a rising range of keys and velocities.")
        if self.turn >= self.turns:
            raise ValueError("A zone's turn lies behind the last one.")
        if self.end and self.start >= self.end:
            raise ValueError("A zone ends before it starts.")
        if self.loop in ("on", "held") and not (self.loop_start + 8 <= self.loop_end
                                                and self.loop_fade <= min(self.loop_start, self.loop_end - self.loop_start)):
            raise ValueError("The loop of a zone is too short.")
        return self

    @model_serializer(mode="wrap")
    def without_defaults(self, handler):
        """A piano has hundreds of zones, so only what differs from the defaults is written."""
        fields = type(self).model_fields
        return {name: value for name, value in handler(self).items()
                if name == "sample_id" or getattr(self, name) != fields[name].default}


class Articulation(Model):
    name: str = Field(min_length=1, max_length=60)
    key: int = Field(-1, ge=-1, le=127, description="Key switch, -1 without one")


class SampleMap(Model):
    """Replaced, never edited in place: undo steps and render copies share one map."""

    name: str = Field("Sampler", min_length=1, max_length=80)
    credit: str = Field("", max_length=400, description="Author and licence of the recordings")
    articulations: list[Articulation] = Field(default_factory=list, max_length=64)
    zones: list[Zone] = Field(min_length=1, max_length=16384)

    @model_validator(mode="after")
    def check_articulations(self):
        if any(zone.articulation >= max(1, len(self.articulations)) for zone in self.zones):
            raise ValueError("A zone refers to a missing articulation.")
        return self

    def __deepcopy__(self, memo):
        return self

    @property
    def switches(self):
        """{key: number of the articulation it selects}"""
        return {item.key: number for number, item in enumerate(self.articulations) if item.key >= 0}

    @property
    def keys(self):
        """The lowest and highest key with a sound."""
        played = [zone for zone in self.zones if not zone.on_release] or self.zones
        return min(zone.low for zone in played), max(zone.high for zone in played)

    def with_zones(self, zones):
        return self.model_copy(update={"zones": list(zones)})
