"""Drum kits made of recordings: velocity layers, alternating hits and several microphones per drum."""

from typing import Annotated

from pydantic import Field, model_validator

from models.base import Model

SampleID = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Pitch = Annotated[int, Field(ge=0, le=127)]
HATS = (42, 44, 46)  # closed, pedal and open hi-hat of General MIDI cut each other off


class DrumHit(Model):
    """One recorded stroke, with a file for each microphone of its layer."""

    samples: list[SampleID] = Field(min_length=1, max_length=8)


class DrumLayer(Model):
    high: int = Field(127, ge=1, le=127, description="Loudest velocity this layer plays")
    full: int = Field(127, ge=1, le=127, description="Velocity at which it reaches its recorded level")
    shape: float = Field(1.4, ge=0.1, le=4, description="Exponent of the velocity curve")
    track: float = Field(1, ge=0, le=1, description="0 plays every velocity at the recorded level")
    mics: list[Annotated[int, Field(ge=0, le=7)]] = Field(default_factory=lambda: [0], min_length=1, max_length=8)
    gains: list[Annotated[float, Field(ge=0, le=16)]] = Field(default_factory=lambda: [1.0], min_length=1, max_length=8)
    hits: list[DrumHit] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def check_mics(self):
        if len(self.gains) != len(self.mics) or any(len(hit.samples) != len(self.mics) for hit in self.hits):
            raise ValueError("Every stroke of a layer needs one file per microphone.")
        return self

    def level(self, velocity):
        return 1 - self.track + self.track * min(1, velocity / self.full) ** self.shape


class DrumPiece(Model):
    note: Pitch
    name: str = Field("Drum", min_length=1, max_length=40)
    gain_db: float = Field(0, ge=-40, le=12)
    pan: float = Field(0, ge=-1, le=1)
    tune: float = Field(0, ge=-24, le=24)
    damp: float = Field(0, ge=0, le=1, description="Shortens the ring")
    stops: list[Pitch] = Field(default_factory=list, max_length=16, description="Notes this drum cuts off")
    layers: list[DrumLayer] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def check_layers(self):
        highs = [layer.high for layer in self.layers]
        if highs != sorted(set(highs)):
            raise ValueError("Velocity layers must rise.")
        return self

    def layer(self, velocity):
        return next((layer for layer in self.layers if velocity <= layer.high), self.layers[-1])


class DrumMic(Model):
    name: str = Field("Main", min_length=1, max_length=40)
    gain_db: float = Field(0, ge=-60, le=12)


class DrumKit(Model):
    """Replaced, never edited in place: undo steps and render copies share one kit instead of copying its file list."""

    name: str = Field("Drum Kit", min_length=1, max_length=80)
    credit: str = Field("", max_length=400, description="Author and licence of the recordings")
    mics: list[DrumMic] = Field(default_factory=lambda: [DrumMic()], min_length=1, max_length=8)
    pieces: list[DrumPiece] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_pieces(self):
        if len({piece.note for piece in self.pieces}) != len(self.pieces):
            raise ValueError("Each note plays one drum.")
        if any(mic >= len(self.mics) for piece in self.pieces for layer in piece.layers for mic in layer.mics):
            raise ValueError("A layer refers to a missing microphone.")
        return self

    def __deepcopy__(self, memo):
        return self

    def piece(self, note):
        return next((piece for piece in self.pieces if piece.note == note), None)

    def with_piece(self, piece):
        """The kit with this drum added or replaced."""
        others = [other for other in self.pieces if other.note != piece.note]
        return self.model_copy(update={"pieces": sorted([*others, piece], key=lambda item: item.note)})
