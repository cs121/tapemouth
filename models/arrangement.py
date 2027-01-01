from math import ceil, floor
from typing import Literal, get_args

from pydantic import ConfigDict, Field, model_validator

from models.base import Model
from models.instrument import DRUM_GROUPS, Instrument
from models.chords import ChordMark
from models.musical_time import MAX_EVENTS, MusicalTime
from models.midi_fx import MAX_MIDI_FX, MidiFx
from models.preset import SoundSpecification
from models.processing import MAX_OUTPUTS, Effect, ExternalPlugin, ParameterPoint
from models.slice_kit import SliceKit

MAX_TRACKS = 128
MAX_CLIPS = 1024
MAX_NOTES = 65536
MAX_CONTROL_POINTS = 20000
CONTROLS = ("pitch_bend", "modulation", "aftertouch", "expression", "breath")
NEUTRAL = {"expression": 1.0}  # where a controller rests, 0 for all others
TOUCHES = ("bend", "pressure", "slide")  # of a single note
TOUCH_REST = {"bend": 0.0, "pressure": 0.0, "slide": 0.5}
TOUCH_RANGE = 48  # semitones, as MPE has it
MAX_TOUCH_POINTS = 4096
MAX_MARKERS = 128
MAX_ARRANGEMENT_SECONDS = 7200
MAX_START_BEAT = 16000  # 4000 bars of 4/4
MIN_EDIT_LENGTH = 0.001
MAX_AUTOMATION_POINTS = 16384
MAX_AUTOMATION_BEAT = MAX_START_BEAT + (MAX_ARRANGEMENT_SECONDS + 5) * 5
MAX_SAMPLE_EDITS = 64
MAX_TAKES = 32
MAX_ALTERNATIVES = 16
MAX_VCAS = 8
MAX_INSERTS = 16
MAX_SOURCE_FRAMES = 48000 * MAX_ARRANGEMENT_SECONDS
GroupID = Literal["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P"]
BUSES = get_args(GroupID)
SNAP_STEPS = {"beat": 1, "half": 0.5, "triplet": 1 / 3, "quarter": 0.25, "sixth": 1 / 6, "eighth": 0.125}
QUANTIZE_STEPS = {"1/4": 1, "1/8": 0.5, "1/8T": 1 / 3, "1/16": 0.25, "1/16T": 1 / 6, "1/32": 0.125}


class SampleEdit(Model):
    model_config = ConfigDict(frozen=True)

    kind: Literal["silence", "reverse", "normalize", "denoise"]
    start: int = Field(ge=0, lt=MAX_SOURCE_FRAMES)
    end: int = Field(gt=0, le=MAX_SOURCE_FRAMES)
    profile_start: int | None = Field(None, ge=0, lt=MAX_SOURCE_FRAMES)
    profile_end: int | None = Field(None, gt=0, le=MAX_SOURCE_FRAMES)
    reduction_db: float = Field(12, ge=3, le=30)

    @model_validator(mode="after")
    def check_nonempty(self):
        if self.start >= self.end:
            raise ValueError("A waveform edit must contain at least one sample.")
        if self.kind == "denoise":
            if self.profile_start is None or self.profile_end is None or self.profile_end <= self.profile_start:
                raise ValueError("Noise reduction needs a nonempty noise profile.")
        return self


class ClipLoop(Model):
    sample_rate: int = Field(ge=8000, le=192000)
    start: int = Field(ge=0, lt=MAX_SOURCE_FRAMES)
    end: int = Field(gt=0, le=MAX_SOURCE_FRAMES)
    crossfade_frames: int = Field(0, ge=0)

    @model_validator(mode="after")
    def check_loop(self):
        if not self.start < self.end or 2 * self.crossfade_frames >= self.end - self.start:
            raise ValueError("The loop needs a nonempty range and a crossfade shorter than half that range.")
        if self.crossfade_frames > 2 * self.sample_rate:
            raise ValueError("The loop crossfade can be at most two seconds.")
        return self

    def fits(self, start, end):
        return round(start * self.sample_rate) <= self.start < self.end <= round(end * self.sample_rate)


class RegionBase(Model):
    """Region parameters shared by audio and MIDI regions, shown at the top of the inspector."""

    name: str = Field(min_length=1, max_length=100)
    beat: float = Field(0, ge=0, le=MAX_START_BEAT)
    mute: bool = False
    loop_beats: float = Field(0, ge=0, le=MAX_AUTOMATION_BEAT, description="Total length with repeats; 0 plays once")
    delay_ms: float = Field(0, ge=-500, le=500)
    color: int | None = Field(None, ge=0, lt=64)


class Take(Model):
    """One recording in a take folder. Takes share a clock: second `t` of it is `t + offset` in this recording."""

    name: str = Field(min_length=1, max_length=100)
    sample_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    duration: float = Field(gt=0, le=MAX_ARRANGEMENT_SECONDS)
    offset: float = Field(0, ge=-2 * MAX_ARRANGEMENT_SECONDS, le=2 * MAX_ARRANGEMENT_SECONDS)
    sample_edits: list[SampleEdit] = Field(default_factory=list, max_length=MAX_SAMPLE_EDITS)


class PitchSegment(Model):
    """Detected note and correction in semitones, in source seconds so trimming is nondestructive."""

    start: float = Field(ge=0, lt=MAX_ARRANGEMENT_SECONDS)
    end: float = Field(gt=0, le=MAX_ARRANGEMENT_SECONDS)
    pitch: float = Field(ge=0, le=127)
    shift: float = Field(0, ge=-12, le=12)

    @model_validator(mode="after")
    def check_range(self):
        if self.end <= self.start:
            raise ValueError("A pitch segment must have positive length.")
        return self


class FlexMarker(Model):
    """A moved transient, in seconds of the recording: where it was played and where it is heard."""

    model_config = ConfigDict(frozen=True)

    source: float = Field(ge=0, le=MAX_ARRANGEMENT_SECONDS)
    target: float = Field(ge=0, le=MAX_ARRANGEMENT_SECONDS)


class StretchOrigin(Model):
    """The recording a stretched region was made from."""

    model_config = ConfigDict(frozen=True)

    sample_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    start: float = Field(ge=0, lt=MAX_ARRANGEMENT_SECONDS)
    end: float = Field(gt=0, le=MAX_ARRANGEMENT_SECONDS)
    factor: float = Field(1, gt=0, le=10, description="How much longer the region's file is")
    result: str = Field(pattern=r"^[a-f0-9]{64}$", description="The file this belongs to; another one in the region has no origin")


class AudioClip(RegionBase):
    algorithm: Literal["classic", "auto", "polyphonic", "rhythmic", "monophonic", "tape"] = Field(
        "classic", description="How length and pitch are changed; classic is the method of earlier versions")
    origin: StretchOrigin | None = None
    follow_bpm: float = Field(0, ge=0, le=2000, description="Tempo of the audio as it is; the region is stretched when the project leaves it")
    flex_time: list[FlexMarker] = Field(default_factory=list, max_length=4096)
    flex_pitch: list[PitchSegment] = Field(default_factory=list, max_length=8192)
    sample_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    duration: float = Field(gt=0, le=MAX_ARRANGEMENT_SECONDS, description="Original sample length in seconds")
    gain_db: float = Field(0, ge=-30, le=30)
    gain_points: list["VolumePoint"] = Field(default_factory=list, max_length=MAX_AUTOMATION_POINTS)
    transpose: float = Field(0, ge=-24, le=24, description="Semitones at unchanged length")
    fade_in_curve: float = Field(0, ge=-1, le=1)
    fade_out_curve: float = Field(0, ge=-1, le=1)
    fade_in: float = Field(0, ge=0, le=MAX_ARRANGEMENT_SECONDS)
    fade_out: float = Field(0, ge=0, le=MAX_ARRANGEMENT_SECONDS)
    source_start: float = Field(0, ge=0, lt=MAX_ARRANGEMENT_SECONDS)
    source_end: float | None = Field(None, gt=0, le=MAX_ARRANGEMENT_SECONDS)
    fade_in_start: float | None = Field(None, ge=0, le=MAX_ARRANGEMENT_SECONDS)
    fade_out_end: float | None = Field(None, ge=0, le=MAX_ARRANGEMENT_SECONDS)
    sample_edits: list[SampleEdit] = Field(default_factory=list, max_length=MAX_SAMPLE_EDITS)
    loop: ClipLoop | None = None
    effects: list[Effect] = Field(default_factory=list, max_length=8)
    generator: SoundSpecification | None = None
    sampler_kit: SliceKit | None = None
    frozen: bool = False
    takes: list[Take] = Field(default_factory=list, max_length=MAX_TAKES)
    take: int = Field(0, ge=0, lt=MAX_TAKES, description="Index of the take that is heard")

    @model_validator(mode="after")
    def check_source_range(self):
        if any(a.end > b.start for a, b in zip(self.flex_pitch, self.flex_pitch[1:])):
            raise ValueError("Pitch segments must be ordered and non-overlapping.")
        if any(a.source >= b.source or a.target >= b.target for a, b in zip(self.flex_time, self.flex_time[1:])):
            raise ValueError("Flex Time markers must stay in order.")
        if self.generator is not None and self.sampler_kit is not None:
            raise ValueError("A region may have only one generator source.")
        if not self.source_start < self.end <= self.duration:
            raise ValueError("The trim must leave a nonempty range inside the source.")
        if self.loop is not None and not self.loop.fits(self.source_start, self.end):
            raise ValueError("The loop must lie inside the clip's source range.")
        if self.takes and self.take >= len(self.takes):
            raise ValueError("The active take does not exist.")
        return self

    @property
    def is_midi(self):
        return False

    @property
    def generated(self):
        return self.generator is not None or self.sampler_kit is not None

    @property
    def end(self):
        return self.duration if self.source_end is None else self.source_end

    @property
    def length(self):
        return self.end - self.source_start

    @property
    def take_list(self):
        """The takes, unless the audio was replaced since, for example by time stretching."""
        return self.takes if self.takes and self.takes[self.take].sample_id == self.sample_id else []

    @property
    def source_key(self):
        return self.sample_id, tuple(self.sample_edits), tuple(self.flex_time)

    def fade_anchor(self, field):
        if field == "fade_in":
            return self.source_start if self.fade_in_start is None else self.fade_in_start
        return self.end if self.fade_out_end is None else self.fade_out_end

    def fade_duration(self, field):
        anchor = "fade_in_start" if field == "fade_in" else "fade_out_end"
        duration = getattr(self, field)
        return min(self.length, duration) if getattr(self, anchor) is None else duration

    def fade_boundary(self, field):
        anchor = self.fade_anchor(field)
        duration = self.fade_duration(field)
        return anchor + duration if field == "fade_in" else anchor - duration

    def visible_fade(self, field):
        if not getattr(self, field):
            return 0
        boundary = self.fade_boundary(field)
        length = boundary - self.source_start if field == "fade_in" else self.end - boundary
        return max(0, min(self.length, length))

    def cropped(self, start, end, beat):
        if (start, end, beat) == (self.source_start, self.end, self.beat):
            return self
        return self.model_copy(update={
            "source_start": start, "source_end": end, "beat": beat,
            "fade_in": self.fade_duration("fade_in"), "fade_out": self.fade_duration("fade_out"),
            "fade_in_start": self.fade_anchor("fade_in") if self.fade_in else None,
            "fade_out_end": self.fade_anchor("fade_out") if self.fade_out else None,
            "loop": self.loop if self.loop is not None and self.loop.fits(start, end) else None,
        })


class ControlPoint(Model):
    """A controller value that holds until the next point, as in a MIDI file."""

    beat: float = Field(ge=0, le=MAX_AUTOMATION_BEAT, description="Beats from the start of the region's content, or of a note")
    value: float = Field(ge=-1, le=1)


class NoteTouch(Model):
    """What a single note does on its own (MPE). The beats count from its start."""

    bend: list[ControlPoint] = Field(default_factory=list, max_length=MAX_TOUCH_POINTS, description="-1 to 1 for 48 semitones down and up")
    pressure: list[ControlPoint] = Field(default_factory=list, max_length=MAX_TOUCH_POINTS, description="0 to 1")
    slide: list[ControlPoint] = Field(default_factory=list, max_length=MAX_TOUCH_POINTS, description="0 to 1, at rest in the middle")

    @model_validator(mode="after")
    def check_order(self):
        for name in TOUCHES:
            points = getattr(self, name)
            if any(left.beat >= right.beat for left, right in zip(points, points[1:])):
                raise ValueError("The points of a note must be in strictly increasing beat order.")
        return self

    @classmethod
    def of(cls, moves):
        """From {name: [(beat, value)]}, or None for a note that never leaves its rest."""
        curves = {name: control_points(pairs, TOUCH_REST[name])[:MAX_TOUCH_POINTS] for name, pairs in moves.items()}
        return cls(**curves) if any(curves.values()) else None

    def scaled(self, factor):
        return NoteTouch.of({name: [(point.beat * factor, point.value) for point in getattr(self, name)] for name in TOUCHES})

    def later(self, beats):
        """The same movement for a note that begins `beats` later, or earlier."""
        curves = {}
        for name in TOUCHES:
            points, rest = getattr(self, name), TOUCH_REST[name]
            kept = [(point.beat - beats, point.value) for point in points if point.beat > beats]
            curves[name] = [(0, value_at(points, max(0, beats), rest)), *kept]
        return NoteTouch.of(curves)


class MidiNote(Model):
    pitch: int = Field(ge=0, le=127)
    start: float = Field(ge=0, le=MAX_AUTOMATION_BEAT, description="Beats from the start of the region's content")
    length: float = Field(gt=0, le=MAX_AUTOMATION_BEAT)
    velocity: int = Field(96, ge=1, le=127)
    touch: NoteTouch | None = None

    def stretched(self, factor):
        """The update for another length."""
        return {"touch": self.touch and self.touch.scaled(factor)}


def control_points(pairs, neutral=0.0):
    """Clean controller points from (beat, value) pairs. The later pair wins where two fall together."""
    cells = {round(beat * 96): (beat, value) for beat, value in sorted(pairs, key=lambda pair: pair[0])}
    points, last = [], neutral
    for beat, value in sorted(cells.values()):
        if abs(value - last) > 1e-4 or (points and value == neutral != last):
            points.append(ControlPoint(beat=max(0, beat), value=max(-1, min(1, value))))
            last = value
    return points[:MAX_CONTROL_POINTS]


def value_at(points, beat, neutral=0.0):
    return next((point.value for point in reversed(points) if point.beat <= beat + 1e-6), neutral)


def overlaid(points, added, end=None, neutral=0.0):
    """Replace the curve under `added`. With `end`, the former value returns there."""
    if not added:
        return points
    first, last = added[0][0], added[-1][0] if end is None else end
    kept = [(point.beat, point.value) for point in points if point.beat < first - 1e-6]
    resumed = [] if end is None else [(end, value_at(points, end, neutral))]
    return control_points([*kept, *added, *resumed, *((p.beat, p.value) for p in points if p.beat > last + 1e-6)], neutral)


class MidiClip(RegionBase):
    beats: float = Field(gt=0, le=MAX_AUTOMATION_BEAT, description="Visible length in beats")
    offset: float = Field(0, ge=0, le=MAX_AUTOMATION_BEAT, description="Content trimmed from the left, in beats")
    notes: list[MidiNote] = Field(default_factory=list, max_length=MAX_NOTES)
    pitch_bend: list[ControlPoint] = Field(default_factory=list, max_length=MAX_CONTROL_POINTS)
    modulation: list[ControlPoint] = Field(default_factory=list, max_length=MAX_CONTROL_POINTS)
    aftertouch: list[ControlPoint] = Field(default_factory=list, max_length=MAX_CONTROL_POINTS)
    expression: list[ControlPoint] = Field(default_factory=list, max_length=MAX_CONTROL_POINTS)
    breath: list[ControlPoint] = Field(default_factory=list, max_length=MAX_CONTROL_POINTS)
    cc: dict[int, list[ControlPoint]] = Field(default_factory=dict, description="Arbitrary MIDI CC lanes (0-127), including CC 64 sustain")
    transpose: int = Field(0, ge=-48, le=48)
    velocity: int = Field(0, ge=-99, le=99)
    quantize: Literal["off", "1/4", "1/8", "1/8T", "1/16", "1/16T", "1/32"] = "off"
    quantize_strength: float = Field(1, ge=0, le=1)
    swing: float = Field(0, ge=0, le=1)

    @property
    def is_midi(self):
        return True

    @property
    def generated(self):
        return False

    def quantized(self, start):
        step = QUANTIZE_STEPS.get(self.quantize)
        if step is None:
            return start
        index = floor(start / step + 0.5)
        target = (index + (self.swing * 0.5 if index % 2 else 0)) * step
        return start + (target - start) * self.quantize_strength

    def played(self):
        """Notes as heard: (note, start in beats from the region start, length, pitch, velocity)."""
        result = []
        for note in self.notes:
            start = self.quantized(note.start) - self.offset
            pitch = note.pitch + self.transpose
            if -1e-6 <= start < self.beats and 0 <= pitch <= 127:
                result.append((note, max(0, start), min(note.length, self.beats - start), pitch,
                               max(1, min(127, note.velocity + self.velocity))))
        return result

    def played_notes(self):
        return [note[1:] for note in self.played()]

    def played_controls(self, name):
        """Controller changes as heard: (beats from the region start, value). They return to rest at the region end."""
        points, neutral = getattr(self, name), NEUTRAL.get(name, 0.0)
        inside = [(point.beat - self.offset, point.value) for point in points
                  if 1e-6 < point.beat - self.offset < self.beats - 1e-6]
        start = value_at(points, self.offset, neutral)
        if not inside and start == neutral:
            return []
        return [(0.0, start), *inside, (self.beats, neutral)]

    @model_validator(mode="after")
    def check_control_order(self):
        for name in CONTROLS:
            points = getattr(self, name)
            if any(left.beat >= right.beat for left, right in zip(points, points[1:])):
                raise ValueError("Controller points must be in strictly increasing beat order.")
        for number, points in self.cc.items():
            if not 0 <= number <= 127:
                raise ValueError(f"MIDI CC number must be between 0 and 127, got {number}.")
            if any(left.beat >= right.beat for left, right in zip(points, points[1:])):
                raise ValueError(f"MIDI CC {number} points must be in strictly increasing beat order.")
        return self

    def cropped(self, start, end, beat):
        """Keep the content range [start, end) measured in beats from the content origin."""
        return self.model_copy(update={"offset": start, "beats": end - start, "beat": beat, "loop_beats": 0})


Region = AudioClip | MidiClip


class PanPoint(Model):
    beat: float = Field(ge=0, le=MAX_AUTOMATION_BEAT)
    pan: float = Field(ge=-1, le=1)
    curve: float = Field(0.0, ge=-1.0, le=1.0)
    step: bool = False


class Marker(Model):
    beat: float = Field(ge=0, le=MAX_AUTOMATION_BEAT)
    name: str = Field(min_length=1, max_length=60)
    color: int = Field(0, ge=0, lt=64)


class VolumePoint(Model):
    beat: float = Field(ge=0, le=MAX_AUTOMATION_BEAT)
    gain_db: float = Field(ge=-80, le=12)
    curve: float = Field(0.0, ge=-1.0, le=1.0)
    step: bool = False


class TrackAlternative(Model):
    """Another version of a track's regions. The active one is empty here because the track itself holds it."""

    name: str = Field(min_length=1, max_length=40)
    clips: list[Region] = Field(default_factory=list, max_length=MAX_CLIPS)


class SpatialPosition(Model):
    x: float = Field(0, ge=-1, le=1)
    y: float = Field(1, ge=-1, le=1)
    z: float = Field(0, ge=0, le=1)


SCENES = 8


class DrumChannel(Model):
    """The channel strip of one group of drums or one output of a plug-in. It feeds the strip of its track."""

    gain_db: float = Field(0, ge=-80, le=12)
    pan: float = Field(0, ge=-1, le=1)
    mute: bool = False
    solo: bool = False
    effects: list[Effect] = Field(default_factory=list, max_length=MAX_INSERTS)


PADS = tuple(f"Pad {number}" for number in range(1, 17))  # each with an output of its own
PAD_PLUGINS = "Slice Sampler", "Drum Synth"  # their main output holds all pads
OUTPUTS = tuple(f"Out {number}" for number in range(1, MAX_OUTPUTS + 1))  # of other plug-in instruments
StripGroup = Literal[(*DRUM_GROUPS, *PADS, *OUTPUTS)]


class AudioTrack(Model):
    cells: dict[int, Region] = Field(default_factory=dict, max_length=SCENES)
    plugin_instrument: ExternalPlugin | None = None
    spatial: SpatialPosition | None = None
    bed_channel: Literal["L", "R", "C", "LFE", "Lss", "Rss", "Lrs", "Rrs", "Lts", "Rts"] | None = None
    name: str = Field(min_length=1, max_length=100)
    gain_db: float = Field(0, ge=-80, le=12)
    input_gain_db: float = Field(0, ge=-24, le=24)
    phase_invert: bool = False
    frozen: bool = False
    frozen_sample_id: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")
    pan: float = Field(0, ge=-1, le=1)
    mute: bool = False
    solo: bool = False
    takes_open: bool = Field(False, description="Show the takes below the track")
    hidden: bool = Field(False, description="Left out of the tracks area and the mixer, still heard")
    effects: list[Effect] = Field(default_factory=list, max_length=MAX_INSERTS)
    clips: list[Region] = Field(default_factory=list, max_length=MAX_CLIPS)
    alternatives: list[TrackAlternative] = Field(default_factory=list, max_length=MAX_ALTERNATIVES)
    alternative: int = Field(0, ge=0, description="Index of the active alternative")
    kind: Literal["audio", "instrument"] = "audio"
    uid: str = Field("", pattern=r"^(?:[a-f0-9]{32})?$", description="Set once the track feeds a side chain or holds a plug-in")
    midi_channel: int = Field(1, ge=1, le=16, description="MIDI output channel (1-16) for software instruments")
    instrument: Instrument | None = None
    color: int | None = Field(None, ge=0, lt=64)
    icon: str = Field("", max_length=20)
    pan_points: list[PanPoint] = Field(default_factory=list, max_length=MAX_AUTOMATION_POINTS)
    automation: bool = Field(True, description="Read the automation curves")
    automation_mode: Literal["read", "touch", "latch"] = Field("read", description="Used while automation is on")
    midi_fx: list[MidiFx] = Field(default_factory=list, max_length=MAX_MIDI_FX)
    sends: dict[GroupID, float] = Field(default_factory=dict, description="Linear send level per bus")
    send_automation: dict[GroupID, list["ParameterPoint"]] = Field(default_factory=dict, description="Automated send level curves per bus")
    pre_sends: list[GroupID] = Field(default_factory=list, description="Sends that ignore the fader and the panorama")
    volume: list[VolumePoint] = Field(default_factory=list, max_length=MAX_AUTOMATION_POINTS)
    group: GroupID | None = None
    mix_group: int = Field(0, ge=0, le=8, description="Tracks of one group share fader moves, mute and solo")
    vca: int = Field(0, ge=0, le=MAX_VCAS, description="Number of the VCA fader that offsets the level")
    reverb_send: float = Field(0, ge=0, le=1)
    drum_mix: dict[StripGroup, DrumChannel] = Field(
        default_factory=dict, description="Empty while the kit is mixed as a whole")
    drums_open: bool = Field(False, description="Show the strips of the drums in the mixer")

    @model_validator(mode="before")
    @classmethod
    def plugins_are_inserts(cls, data):
        """Projects from before plug-ins could stand between the other inserts kept them in a list of their own."""
        if isinstance(data, dict) and "plugins" in data:
            data = dict(data)
            if plugins := data.pop("plugins"):
                data["effects"] = [*data.get("effects", ()), *(
                    {"kind": "external", "mix": 1, "enabled": plugin.get("enabled", True), "plugin": plugin}
                    for plugin in plugins)]
        return data

    @property
    def is_drums(self):
        return self.kind == "instrument" and self.instrument.kind == "drums" and not (
            self.plugin_instrument is not None and self.plugin_instrument.enabled)

    @property
    def has_pads(self):
        plugin = self.plugin_instrument
        return self.kind == "instrument" and plugin is not None and plugin.enabled and plugin.name in PAD_PLUGINS

    @property
    def is_multi_out_plugin(self):
        plugin = self.plugin_instrument
        return (self.kind == "instrument" and plugin is not None and plugin.enabled
                and (self.has_pads or len(plugin.outputs) > 1))

    @property
    def mixer_groups(self):
        if self.has_pads:
            return PADS
        plugin = self.plugin_instrument
        if self.kind == "instrument" and plugin is not None and plugin.enabled:
            return OUTPUTS[:len(plugin.outputs)] if len(plugin.outputs) > 1 else ()
        return self.instrument.drum_groups if self.is_drums else ()

    def group_name(self, group):
        """An output of a plug-in has the name that its maker gave it."""
        names = self.plugin_instrument.outputs if group in OUTPUTS and self.plugin_instrument is not None else ()
        return next((name for key, name in zip(OUTPUTS, names) if key == group), group)

    def default_strip(self, group):
        """Outputs that a plug-in leaves off often repeat the main one. Their strips begin muted."""
        spare = self.plugin_instrument.spare if group in OUTPUTS and self.plugin_instrument is not None else ()
        return DrumChannel(mute=group in OUTPUTS and OUTPUTS.index(group) in spare)

    @property
    def drum_channels(self):
        """{group: channel} of every drum the kit has, or nothing while it is mixed as a whole."""
        if not self.drum_mix:
            return {}
        return {group: self.drum_mix.get(group) or self.default_strip(group) for group in self.mixer_groups}

    @property
    def every_effect(self):
        return [*self.effects, *(effect for channel in self.drum_channels.values() for effect in channel.effects)]

    @property
    def every_clip(self):
        """The regions of all alternatives."""
        return [*self.clips, *self.cells.values(), *(clip for other in self.alternatives for clip in other.clips)]

    @property
    def played_effects(self):
        """The inserts, without the curves of their controls while the track ignores automation."""
        return self.effects if self.automation else [
            effect.model_copy(update={"parameter_automation": {}}) if effect.parameter_automation else effect
            for effect in self.effects]

    @property
    def played_plugin(self):
        """The plug-in instrument that is heard, without its curves while the track ignores automation."""
        plugin = self.plugin_instrument
        if plugin is None or not plugin.enabled:
            return None
        return plugin if self.automation else plugin.model_copy(update={"parameter_automation": {}})

    def play(self, instrument):
        """Take over a sound of the Library. One that a plug-in plays brings it along."""
        self.instrument = instrument.model_copy(update={"hosted": None}, deep=True)
        self.plugin_instrument = instrument.hosted and instrument.hosted.model_copy(deep=True)

    @model_validator(mode="after")
    def check_rules(self):
        if self.instrument is not None and self.instrument.hosted is not None:
            self.play(self.instrument)
        if any(left.beat >= right.beat for left, right in zip(self.volume, self.volume[1:])):
            raise ValueError("Volume automation points must be in strictly increasing beat order.")
        if any(left.beat >= right.beat for left, right in zip(self.pan_points, self.pan_points[1:])):
            raise ValueError("Pan automation points must be in strictly increasing beat order.")
        if any(not 0 <= level <= 2 for level in self.sends.values()):
            raise ValueError("Send levels range from 0 to 2.")
        if self.spatial and self.bed_channel:
            raise ValueError("A spatial track can feed either a bed channel or an object.")
        if any(not 0 <= scene < SCENES for scene in self.cells):
            raise ValueError("Invalid Live Loops scene.")
        if self.plugin_instrument and self.kind != "instrument":
            raise ValueError("A plug-in instrument needs a MIDI track.")
        if self.kind == "instrument" and self.instrument is None:
            raise ValueError("An instrument track needs an instrument.")
        if self.alternatives and self.alternative >= len(self.alternatives):
            raise ValueError("The active track alternative does not exist.")
        if any(clip.is_midi != (self.kind == "instrument") for clip in self.every_clip):
            raise ValueError("MIDI regions belong on instrument tracks and audio regions on audio tracks.")
        return self


class GroupBus(Model):
    stack: bool = False
    collapsed: bool = False
    gain_db: float = Field(0, ge=-80, le=12)
    input_gain_db: float = Field(0, ge=-24, le=24)
    phase_invert: bool = False
    volume: list[VolumePoint] = Field(default_factory=list, max_length=MAX_AUTOMATION_POINTS)
    effects: list[Effect] = Field(default_factory=list, max_length=MAX_INSERTS)
    name: str = Field("", max_length=40)
    mute: bool = False
    output_bus: GroupID | None = Field(None, description="Bus that it feeds instead of the stereo output")
    output_pair: int | None = Field(None, ge=0, le=30, description="Hardware stereo output pair (even channel index), or None for Stereo Out")


class VcaFader(Model):
    """Offsets the level of its tracks without carrying audio."""

    gain_db: float = Field(0, ge=-80, le=12)
    mute: bool = False
    name: str = Field("", max_length=40)


class Arrangement(MusicalTime):
    key: str = Field("C major", pattern=r"^[A-G][♯♭]? (major|minor)$")
    snap: Literal["off", "bar", "beat", "half", "triplet", "quarter", "sixth", "eighth"] = "beat"
    metronome: bool = False
    count_in: int = Field(1, ge=0, le=4, description="Bars counted in before recording")
    automation_follows: bool = Field(True, description="Automation moves with the regions")
    markers: list[Marker] = Field(default_factory=list, max_length=MAX_MARKERS)
    chords: list[ChordMark] = Field(default_factory=list, max_length=MAX_EVENTS)
    master_effects: list[Effect] = Field(default_factory=list, max_length=MAX_INSERTS)
    master_volume: list[VolumePoint] = Field(default_factory=list, max_length=MAX_AUTOMATION_POINTS)
    mono_master: bool = False
    notes: str = Field("", max_length=20000)
    master_db: float = Field(0, ge=-80, le=12)
    tracks: list[AudioTrack] = Field(default_factory=list, max_length=MAX_TRACKS)
    groups: dict[GroupID, GroupBus] = Field(default_factory=dict)
    vcas: dict[int, VcaFader] = Field(default_factory=dict, max_length=MAX_VCAS)
    reverb_time: float = Field(0.3, ge=0.025, le=2)
    reverb_return_db: float = Field(-6, ge=-80, le=12)
    hall_style: Literal["classic", "room", "hall", "plate", "chamber"] = "classic"  # new projects start with "hall"

    @model_validator(mode="after")
    def check_buses(self):
        for key in self.groups:
            last = self.bus_path(key)[-1]
            if last in self.groups and self.groups[last].output_bus is not None:
                raise ValueError("Buses feed each other in a circle.")
        return self

    def bus_path(self, key):
        """The bus itself and every bus that its sound runs through before the stereo output."""
        path = []
        while key is not None and key not in path:
            path.append(key)
            key = self.groups[key].output_bus if key in self.groups else None
        return path

    @property
    def has_routing(self):
        return bool(self.master_effects) or any(
            track.group or track.reverb_send or any(track.sends.values()) for track in self.tracks)

    def chord_at(self, beat):
        """The chord of the chord track at a position, or None before the first chord."""
        return max((chord for chord in self.chords if chord.beat <= beat + 1e-6), key=lambda chord: chord.beat, default=None)

    @property
    def bar_beats(self):
        """Length of a bar in quarter notes, the unit of every beat position."""
        return self.numerator * 4 / self.denominator

    @property
    def scale_pitches(self):
        tonic, mode = self.key.split()
        root = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[tonic[0]]
        root += {"♯": 1, "♭": -1}.get(tonic[1:], 0)
        steps = (0, 2, 4, 5, 7, 9, 11) if mode == "major" else (0, 2, 3, 5, 7, 8, 10)
        return {(root + step) % 12 for step in steps}

    def clip_beats(self, clip):
        """Length of one pass of a region in beats."""
        return clip.beats if clip.is_midi else self.clock.advance(clip.beat, clip.length) - clip.beat

    def clip_seconds(self, clip):
        return self.clock.span(clip.beat, clip.beat + clip.beats) if clip.is_midi else clip.length

    def region_beats(self, clip):
        """Length of a region in beats including its loops."""
        return max(self.clip_beats(clip), clip.loop_beats)

    @property
    def seconds_per_beat(self):
        return 60 / self.bpm

    def aligned_beat(self, beat):
        return min(MAX_START_BEAT, self.grid_beat(beat))

    @property
    def snap_step(self):
        return self.bar_beats if self.snap == "bar" else SNAP_STEPS.get(self.snap)

    def grid_beat(self, beat):
        if self.snap == "bar":
            number = self.clock.bar(max(0, beat))
            start, end = self.clock.downbeat(number), self.clock.downbeat(number + 1)
            return start if beat - start < end - beat else end
        step = self.snap_step
        if step is not None:
            beat = int(max(0, beat) / step + 0.5) * step
        return round(max(0, beat), 4)

    def beat_after(self, clip):
        step = self.snap_step or 0.0001
        end = clip.beat + self.region_beats(clip)
        if self.snap == "bar":
            return self.clock.ceil_bar(end)
        return round(ceil(end / step - 1e-9) * step, 4)

    @property
    def duration(self):
        clock = self.clock
        return max((clock.seconds(clip.beat)
                    + max(self.clip_seconds(clip), clock.span(clip.beat, clip.beat + clip.loop_beats))
                    for track in self.tracks for clip in track.clips), default=0)
