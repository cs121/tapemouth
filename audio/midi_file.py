"""Standard MIDI file import and export for MIDI regions."""

from dataclasses import dataclass, field

from models.musical_time import MAX_EVENTS, TempoChange, MeterChange
from audio.midi import FINGER_REST, decode_touch, decode_wheel, touch_message, wheel_message
from models.arrangement import CONTROLS, MAX_AUTOMATION_BEAT, MAX_NOTES, NEUTRAL, TOUCHES, MidiNote, NoteTouch, control_points

DIVISION = 480
MAX_BYTES = 16 * 1024 * 1024


@dataclass
class MidiPart:
    name: str
    channel: int
    program: int | None = None  # General MIDI instrument, None when the file names none
    hint: str = ""  # track and instrument name, when they describe this part alone
    notes: list = field(default_factory=list)
    wheels: dict = field(default_factory=dict)
    cc: dict = field(default_factory=dict)

    def curves(self):
        result = {name: control_points(pairs, NEUTRAL.get(name, 0.0)) for name, pairs in self.wheels.items()}
        if self.cc:
            result["cc"] = {num: control_points(pairs, 0.0) for num, pairs in self.cc.items() if pairs}
        return result


@dataclass
class MidiSong:
    parts: list
    bpm: float | None = None
    signature: tuple | None = None
    markers: list = field(default_factory=list)
    tempos: dict = field(default_factory=dict)
    meters: dict = field(default_factory=dict)
    programs: dict = field(default_factory=dict)  # {channel: first program}, some files choose them all in one track

    def apply_time(self, model, offset=0):
        def bounded(bpm):
            return round(max(40, min(300, bpm)), 3)

        if self.bpm:
            model.bpm = bounded(self.bpm)
        model.bpm_ramp = False
        if self.signature:
            model.numerator, model.denominator = self.signature
        model.tempos = [TempoChange(beat=beat + offset, bpm=bounded(bpm))
                        for beat, bpm in sorted(self.tempos.items()) if beat + offset <= MAX_AUTOMATION_BEAT][:MAX_EVENTS]
        model.meters = [MeterChange(beat=beat + offset, numerator=n, denominator=d)
                        for beat, (n, d) in sorted(self.meters.items()) if beat + offset <= MAX_AUTOMATION_BEAT][:MAX_EVENTS]


class Reader:
    def __init__(self, data):
        self.data = data
        self.position = 0

    def take(self, count):
        if self.position + count > len(self.data):
            raise ValueError("The MIDI file ends unexpectedly.")
        chunk = self.data[self.position:self.position + count]
        self.position += count
        return chunk

    def number(self, count):
        return int.from_bytes(self.take(count), "big")

    def variable(self):
        value = 0
        for _ in range(4):
            byte = self.number(1)
            value = value << 7 | byte & 127
            if byte < 128:
                return value
        raise ValueError("The MIDI file contains an invalid length.")


def read_midi(data):
    if len(data) > MAX_BYTES:
        raise ValueError("The MIDI file exceeds 16 MiB.")
    reader = Reader(data)
    if reader.take(4) != b"MThd":
        raise ValueError("This is not a standard MIDI file.")
    header = Reader(reader.take(reader.number(4)))
    header.number(2)
    tracks, division = header.number(2), header.number(2)
    if division & 0x8000 or not division:
        raise ValueError("MIDI files with SMPTE time are not supported.")
    song = MidiSong([])
    for _ in range(tracks):
        if reader.position >= len(data):
            break
        kind, length = reader.take(4), reader.number(4)
        body = reader.take(length)
        if kind == b"MTrk":
            read_track(Reader(body), division, song)
    for part in song.parts:
        if part.program is None:
            part.program = song.programs.get(part.channel)
    return song


def read_track(reader, division, song):
    """Add one part for every channel and instrument of the track. In an MPE track all channels are one part."""
    mpe, chosen, fingers, moves = False, {}, {}, {}
    time, status, name, instrument = 0, 0, "", ""
    held, parts, programs, wheels, ccs = {}, {}, {}, {}, {}

    def release(channel, pitch, end):
        start, velocity, program = held.pop((channel, pitch))
        touch = NoteTouch.of({name: [((at - start) / division, values[place]) for at, values in moves.pop((channel, pitch), ())]
                              for place, name in enumerate(TOUCHES)})
        channel = 0 if mpe else channel
        part = parts.setdefault((channel, program), MidiPart("", channel, program))
        beat = start / division
        if len(part.notes) < MAX_NOTES and beat < MAX_AUTOMATION_BEAT:
            part.notes.append(MidiNote(pitch=pitch, start=beat, length=max(1 / 64, (end - start) / division),
                                       velocity=velocity, touch=touch))

    while reader.position < len(reader.data):
        time += reader.variable()
        byte = reader.number(1)
        if byte >= 0x80:
            status = byte
        else:
            reader.position -= 1
        if status == 0xFF:
            kind = reader.number(1)
            content = reader.take(reader.variable())
            if kind == 3 and not name:
                name = content.decode("utf-8", "replace").strip()
            elif kind == 4 and not instrument:
                instrument = content.decode("utf-8", "replace").strip()
            elif kind == 6:
                song.markers.append((time / division, content.decode("utf-8", "replace").strip()))
            elif kind == 0x51 and len(content) == 3:
                bpm = 60_000_000 / max(1, int.from_bytes(content, "big"))
                if time:
                    song.tempos[time / division] = bpm
                else:
                    song.bpm = bpm
            elif kind == 0x58 and len(content) >= 2 and 1 <= content[0] <= 16 and 1 <= content[1] <= 4:
                meter = content[0], 2 ** content[1]
                if time:
                    song.meters[time / division] = meter
                else:
                    song.signature = meter
            elif kind == 0x2F:
                break
        elif status in (0xF0, 0xF7):
            reader.take(reader.variable())
        elif status >= 0x80:
            command, channel = status & 0xF0, status & 15
            first = reader.number(1) & 127
            second = reader.number(1) & 127 if command not in (0xC0, 0xD0) else 0
            if command in (0x80, 0x90):
                if (channel, first) in held:
                    release(channel, first, time)
                if command == 0x90 and second:
                    held[channel, first] = time, second, programs.get(0 if mpe else channel)
                    if mpe and channel:
                        moves[channel, first] = [(time, fingers.get(channel, FINGER_REST))]
            elif command == 0xC0:
                programs[channel] = first
                song.programs.setdefault(channel, first)
            elif command == 0xB0 and first in (100, 101):
                chosen[channel, first] = second
            elif command == 0xB0 and first == 6 and channel == 0 and (chosen.get((0, 101)), chosen.get((0, 100))) == (0, 6):
                mpe = second > 0  # the MPE Configuration Message
            elif mpe and channel and (move := decode_touch(command, first, second)) is not None:
                finger = list(fingers.get(channel, FINGER_REST))
                finger[move[0]] = move[1]
                fingers[channel] = tuple(finger)
                for key, moved in moves.items():
                    if key[0] == channel:
                        moved.append((time, fingers[channel]))
            elif (wheel := decode_wheel(command, first, second)) is not None and time / division < MAX_AUTOMATION_BEAT:
                name_of_wheel, value = wheel
                wheels.setdefault(channel, {}).setdefault(name_of_wheel, []).append((time / division, value))
            elif command == 0xB0 and first not in (120, 123) and time / division < MAX_AUTOMATION_BEAT:
                ccs.setdefault(channel, {}).setdefault(first, []).append((time / division, second / 127.0))
        else:
            raise ValueError("The MIDI file contains an event without a status.")
    for channel, pitch in tuple(held):
        release(channel, pitch, time)
    found = sorted((part for part in parts.values() if part.notes), key=lambda part: part.channel)
    for part in found:
        if len(found) == 1:  # otherwise it is the name of the song
            part.name, part.hint = name, f"{name} {instrument}".strip()
        part.wheels = wheels.get(part.channel, {})
        part.cc = ccs.get(part.channel, {})
        part.notes.sort(key=lambda note: (note.start, note.pitch))
        song.parts.append(part)


def encode_variable(value):
    groups = [value & 127]
    while value := value >> 7:
        groups.append(value & 127 | 128)
    return bytes(reversed(groups))


def encode_track(events):
    """Events are (tick, order, bytes); releases sort before attacks on the same tick."""
    body, time = bytearray(), 0
    for tick, _, message in sorted(events, key=lambda event: event[:2]):
        body += encode_variable(tick - time) + message
        time = tick
    body += b"\x00\xff\x2f\x00"
    return b"MTrk" + len(body).to_bytes(4, "big") + bytes(body)


def meta(kind, content):
    return b"\xff" + bytes([kind]) + encode_variable(len(content)) + content


def touched_events(notes):
    """MPE: every note of (first and last tick, pitch, velocity, touch, beat) on the channel that has rested longest."""
    events, free = [], [0] * 16  # the tick at which each channel is free
    for first, last, pitch, velocity, touch, beat in sorted(notes, key=lambda note: note[:3]):
        channel = min(range(1, 16), key=lambda number: free[number])
        free[channel] = max(free[channel], last)
        for place, name in enumerate(TOUCHES):
            points = getattr(touch, name) if touch is not None else []
            if not points or points[0].beat > 0:
                events.append((first, 2, touch_message(name, channel, FINGER_REST[place])))
            events += [(tick, 2 if tick == first else 4, touch_message(name, channel, point.value)) for point in points
                       if (tick := round((beat + point.beat) * DIVISION)) <= last]
        events.append((first, 3, bytes([0x90 | channel, pitch, velocity])))
        events.append((last, 1, bytes([0x80 | channel, pitch, 0])))
    return events


def write_midi(arrangement, rows=None):
    """Export the MIDI regions of a project (or of some track rows) with loops, tempo and markers."""
    clock = arrangement.clock
    tempo = round(60_000_000 / clock.bpms[0])
    conductor = [(0, 0, meta(0x51, tempo.to_bytes(3, "big"))),
                 (0, 0, meta(0x58, bytes([arrangement.numerator, arrangement.denominator.bit_length() - 1, 24, 8])))]
    conductor += [(round(beat * DIVISION), 0, meta(0x51, round(60_000_000 / bpm).to_bytes(3, "big")))
                  for beat, bpm in zip(clock.beats[1:], clock.bpms[1:])]
    conductor += [(round(p.beat * DIVISION), 0, meta(0x58, bytes((p.numerator, p.denominator.bit_length() - 1, 24, 8))))
                  for p in arrangement.meters]
    conductor += [(round(marker.beat * DIVISION), 1, meta(6, marker.name.encode())) for marker in arrangement.markers]
    chunks = [encode_track(conductor)]
    for row, track in enumerate(arrangement.tracks):
        if track.kind != "instrument" or (rows is not None and row not in rows):
            continue
        channel = track.midi_channel - 1 if track.midi_channel != 1 else (
            9 if track.instrument.kind == "drums" else (len(chunks) - 1) % 9)
        events = [(0, 0, meta(3, track.name.encode()))]
        mpe = any(note.touch is not None for clip in track.clips if not clip.mute for note in clip.notes)
        if mpe:
            channel, touched = 0, []
            events += [(0, 0, bytes([0xB0, number, value])) for number, value in ((101, 0), (100, 6), (6, 15), (101, 127), (100, 127))]
        for clip in track.clips:
            if clip.mute:
                continue
            total = arrangement.region_beats(clip)
            repeat = 0.0
            while repeat < total - 1e-6:
                for note, start, length, pitch, velocity in clip.played():
                    if repeat + start < total:
                        first = round((clip.beat + repeat + start) * DIVISION)
                        last = max(first + 1, round((clip.beat + min(total, repeat + start + length)) * DIVISION))
                        if mpe:
                            touched.append((first, last, pitch, velocity, note.touch, clip.beat + repeat + start))
                            continue
                        events.append((first, 3, bytes([0x90 | channel, pitch, velocity])))
                        events.append((last, 1, bytes([0x80 | channel, pitch, 0])))
                for control in CONTROLS:
                    changes = [(beat, value) for beat, value in clip.played_controls(control) if repeat + beat < total]
                    if changes:
                        changes.append((min(clip.beats, total - repeat), NEUTRAL.get(control, 0)))
                    events += [(round((clip.beat + repeat + beat) * DIVISION), 2, wheel_message(control, channel, value))
                               for beat, value in changes]
                for cc_num, pts in getattr(clip, "cc", {}).items():
                    for pt in pts:
                        if repeat + pt.beat < total:
                            val = max(0, min(127, round(pt.value * 127)))
                            events.append((round((clip.beat + repeat + pt.beat) * DIVISION), 2,
                                           bytes([0xB0 | channel, int(cc_num), val])))
                repeat += clip.beats
        if mpe:
            events += touched_events(touched)
        chunks.append(encode_track(events))
    header = b"MThd" + (6).to_bytes(4, "big") + (1).to_bytes(2, "big") + len(chunks).to_bytes(2, "big")
    return header + DIVISION.to_bytes(2, "big") + b"".join(chunks)
