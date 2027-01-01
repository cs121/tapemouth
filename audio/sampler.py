"""Prepares the recordings of the sampler for the engine, spreads files over the keyboard and finds loops."""

from collections import OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
import re
import struct
from threading import Lock

import numpy as np
import soundfile as sf

from audio.engine_effects import identity
from audio.engine_process import Message
from audio.morph import MAX_SECONDS, STEPS as MORPH_STEPS, morph_steps
from audio.stream_cache import as_stereo, cache_for
from models.sample_map import Partner, SampleMap, Zone

ZONE = np.dtype([("file", "<i8")] + [(name, "<f8") for name in (  # native/oscillators.h: Zone
    "frames", "rate", "root", "key_track", "left", "right", "start", "end", "loop", "loop_start", "loop_end", "loop_fade",
    "low_key", "high_key", "low_velocity", "high_velocity", "in_low", "in_high", "out_low", "out_high", "turn", "turns",
    "on_release", "fall", "group", "stopped_by", "articulation", "track", "shape", "full", "release", "steps")])
LOOPS = {"off": 0, "on": 1, "held": 2, "one_shot": 3}
KEPT = 16  # maps whose files are known


@dataclass
class SampleData:
    """A map as the engine reads it."""

    key: int
    files: list
    rows: np.ndarray
    longest: dict = field(default_factory=dict)

    def message(self, instance):
        message = Message().key(instance, self.key).whole(len(self.files))
        for path in self.files:
            message.text(path)
        return message.array(self.rows, ZONE)

    def ring(self, pitch, everything, rate):
        """(frames that sound whatever the length of the note is, frames after its end, factor of the release)"""
        found = self.longest.get((pitch, everything))
        if found is None:
            rows = self.rows[(self.rows["low_key"] <= pitch) & (self.rows["high_key"] >= pitch)]
            seconds = (rows["end"] - rows["start"]) / rows["rate"] / 2.0 ** ((pitch - rows["root"]) * rows["key_track"] / 12)
            after = rows["on_release"] > 0
            whole = ~after if everything else ~after & (rows["loop"] == LOOPS["one_shot"])
            found = self.longest[pitch, everything] = (float(np.max(seconds[whole], initial=0)), float(np.max(seconds[after], initial=0)),
                                                       float(np.max(rows["release"], initial=0.01)))
        return round(found[0] * rate), round(found[1] * rate), found[2]


def zone_file(samples, sample_id):
    """The recording at its own sample rate. The engine changes the pitch while it reads."""
    def render(write):
        with sf.SoundFile(samples.path_for(sample_id)) as audio:
            for block in audio.blocks(blocksize=65536, dtype="float32", always_2d=True):
                write(block)

    return cache_for(samples).file(("zone", sample_id), render)


def morph_file(samples, zone):
    """The steps from the recording of a zone to its second one, one behind the other."""
    def render(write):
        (first, rate), (second, other_rate) = (samples.load_arrangement(name) for name in (zone.sample_id, zone.morph.sample_id))
        for step in morph_steps(as_stereo(first), as_stereo(second), rate, 2 ** (zone.morph.shift / 12) * other_rate / rate):
            write(step)

    return cache_for(samples).file(("morph", 1, zone.sample_id, zone.morph.sample_id, zone.morph.shift), render)


def partner(file, zone, samples):
    """The second recording for a morph, tuned to the one of the zone."""
    sample_id = samples.import_arrangement_file(file, file.stem)
    sounds = [samples.load_arrangement(name) for name in (zone.sample_id, sample_id)]
    if any(len(audio) > MAX_SECONDS * rate for audio, rate in sounds):
        raise ValueError(f"A morph takes recordings of up to {MAX_SECONDS} seconds.")
    notes = [detect_note(audio, rate) for audio, rate in sounds]
    shift = 0 if None in notes else round(notes[0] - notes[1], 3)
    return Partner(sample_id=sample_id, name=file.stem[:80], shift=shift)


class Maps:
    """Remembers prepared maps. Compilers, live playing and dialogs share them."""

    def __init__(self):
        self.known, self.lock, self.loading = OrderedDict(), Lock(), Lock()

    @staticmethod
    def name(instrument, samples):
        source = instrument.sample_map
        return id(samples), id(source) if source is not None else (instrument.sample_id, instrument.root)

    def ready(self, instrument, samples):
        with self.lock:
            return self.known.get(self.name(instrument, samples))

    def load(self, instrument, samples, progress=None):
        """Unpack every recording of the map once. This can take a while for a large piano."""
        if (found := self.ready(instrument, samples)) is not None:
            return found[1]
        with self.loading:
            if (found := self.ready(instrument, samples)) is not None:
                return found[1]
            source = instrument.zones
            data = prepare(source, samples, progress)
            with self.lock:
                self.known[self.name(instrument, samples)] = source, data  # keeps the map, so that its id stays its own
                while len(self.known) > KEPT:
                    self.known.popitem(last=False)
            return data

    def clear(self):
        with self.lock:
            self.known.clear()


MAPS = Maps()


def prepare(source, samples, progress=None):
    names = list(dict.fromkeys((zone.sample_id, zone.morph) if zone.morph else zone.sample_id for zone in source.zones))
    files, done = {}, 0
    with ThreadPoolExecutor(6) as pool:
        for name, path, rate in pool.map(lambda name: (name, *unpacked(samples, name)), names):
            files[name], done = (len(files), *path, rate), done + 1
            if progress is not None:
                progress(done, len(names))
    rows = []
    for zone in source.zones:
        number, _, frames, rate = files[(zone.sample_id, zone.morph) if zone.morph else zone.sample_id]
        end = min(zone.end or frames, frames)
        if zone.start >= end - 1:
            continue
        loop = zone.loop if zone.loop_end <= end or zone.loop not in ("on", "held") else "off"
        gain = 10 ** (zone.gain_db / 20)
        rows.append((number, frames, rate, zone.root, zone.key_track, gain * min(1, 1 - zone.pan), gain * min(1, 1 + zone.pan),
                     zone.start, end, LOOPS[loop], zone.loop_start, min(zone.loop_end, end), zone.loop_fade,
                     zone.low, zone.high, zone.low_velocity, zone.high_velocity, *zone.fade_in, *zone.fade_out, zone.turn, zone.turns,
                     zone.on_release, zone.fall, zone.group, zone.stopped_by, zone.articulation, zone.track, zone.shape, zone.full, zone.release, MORPH_STEPS if zone.morph else 1))
        if loop not in ("on", "held"):
            rows[-1] = (*rows[-1][:10], 0, 0, 0, *rows[-1][13:])
    if not rows:
        raise ValueError(f"{source.name} has no recording that can be played.")
    paths = [path for _, path, _, _ in files.values()]
    return SampleData(identity("samples", paths, rows), paths, np.array(rows, dtype=ZONE))


def playing_level(source, articulation, samples, velocity=100):
    """Typical loudness in dBFS of a few keys played firmly, or None when nothing sounds."""
    played = [zone for zone in source.zones if not zone.on_release and zone.articulation in (-1, articulation)
              and zone.low_velocity <= velocity <= zone.high_velocity and not zone.turn]
    played.sort(key=lambda zone: zone.root)
    levels = []
    for zone in played[::max(1, len(played) // 12)]:
        with sf.SoundFile(samples.path_for(zone.sample_id)) as audio:
            audio.seek(min(zone.start, audio.frames))
            data = audio.read(2 * audio.samplerate, always_2d=True)
            window = max(1, audio.samplerate // 5)
        energy = np.cumsum(np.append(0, (data ** 2).mean(axis=1)))
        if len(energy) <= window:
            window = max(1, len(energy) - 1)
        power = float((energy[window:] - energy[:-window]).max(initial=0)) / window
        strength = 1 - zone.track + zone.track * min(1, velocity / zone.full) ** zone.shape
        if power > 1e-10 and strength > 0:
            levels.append(10 * np.log10(power) + zone.gain_db + 20 * np.log10(strength))
    return float(np.median(levels)) if levels else None


def unpacked(samples, recording):
    """((file, frames), sample rate) of a recording, or of the steps to its partner."""
    sample_id, morph = (recording, None) if isinstance(recording, str) else recording
    path = samples.path_for(sample_id)
    if morph is not None:
        file, frames = morph_file(samples, Zone(sample_id=sample_id, morph=morph))
        return (file, frames // MORPH_STEPS), sf.info(path).samplerate
    return zone_file(samples, sample_id), sf.info(path).samplerate


# ------------------------------------------------------------------- mapping files
NOTE = re.compile(r"(?<![A-Za-z0-9])([A-Ga-g])([#bs♯]?)(-?\d)(?![0-9])")
NUMBER = re.compile(r"(?<![0-9A-Za-z])(\d{2,3})(?![0-9A-Za-z])")
LAYER = re.compile(r"(?:^|[^A-Za-z])(?:vl|vel|v|layer)(\d+)", re.I)
TURN = re.compile(r"(?:^|[^A-Za-z])(?:rr|r|take)(\d+)", re.I)
STEPS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}


def note_in(name):
    """The note a file is named after, where C4 is middle C as most libraries count, or a MIDI number."""
    if found := NOTE.search(name.replace("_", " ").replace("-", " ") if "-" not in name[-3:] else name.replace("_", " ")):
        step = STEPS[found[1].lower()] + {"#": 1, "s": 1, "♯": 1, "b": -1, "": 0}[found[2]]
        return step + 12 * (int(found[3]) + 1)
    if found := NUMBER.search(name):
        return int(found[1]) if 12 <= int(found[1]) <= 120 else None
    return None


def detect_note(audio, rate):
    """The pitch of a recording as a MIDI note with cents, or None without a clear pitch."""
    mono = np.asarray(audio, float).reshape(len(audio), -1).mean(axis=1)
    level = np.abs(mono)
    if not len(mono) or level.max() < 1e-4:
        return None
    first = int(np.argmax(level > 0.3 * level.max())) + round(0.05 * rate)
    part = mono[first:first + round(0.35 * rate)]
    if len(part) < round(0.06 * rate):
        part = mono[-round(0.35 * rate):]
    part = part - part.mean()
    size = 2 * len(part)
    power = np.fft.irfft(np.abs(np.fft.rfft(part, size)) ** 2)[:len(part)]
    total = np.cumsum(part[::-1] ** 2)[::-1] + np.cumsum(part ** 2)[::-1]
    match = 2 * power / np.maximum(total, 1e-12)
    low, high = max(2, int(rate / 4500)), min(len(part) // 2, int(rate / 25))
    if high <= low + 2:
        return None
    window = match[low:high]
    begin = int(np.argmax(window < 0.5 * window[0])) if np.any(window < 0.5 * window[0]) else 0
    top = window[begin:].max()
    if top < 0.6:
        return None
    lag = begin + int(np.argmax(window[begin:] > 0.94 * top)) + low
    while lag + 1 < high and match[lag + 1] > match[lag]:
        lag += 1
    a, b, c = match[lag - 1:lag + 2]
    lag += 0.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0
    return float(69 + 12 * np.log2(rate / lag / 440))


def file_loop(path):
    """(start, end) of the loop that is stored in a WAV file, or None."""
    try:
        with Path(path).open("rb") as file:
            if file.read(4) != b"RIFF" or len(file.read(8)) < 8:
                return None
            while len(head := file.read(8)) == 8:
                name, size = struct.unpack("<4sI", head)
                if name == b"smpl":
                    data = file.read(min(size, 4096))
                    if len(data) >= 60 and struct.unpack_from("<I", data, 28)[0]:
                        start, end = struct.unpack_from("<II", data, 44)
                        return (start, end + 1) if end > start + 8 else None
                    return None
                file.seek(size + size % 2, 1)
    except OSError:
        pass
    return None


def map_files(files, samples, name="Sampler", cancelled=None):
    """Spread recordings over the keyboard. File names give the note, velocity layer (v1, vl2) and take (rr1);
    without a note in the name its pitch is measured."""
    files = sorted(map(Path, files), key=lambda file: file.name.casefold())
    if not files:
        raise ValueError("Choose at least one audio file.")
    found = defaultdict(lambda: defaultdict(list))
    for file in files:
        if cancelled is not None and cancelled():
            raise ValueError("Import cancelled.")
        sample_id = samples.import_arrangement_file(file, file.stem)
        root = note_in(file.stem)
        if root is None:
            measured = detect_note(*samples.load_arrangement(sample_id))
            root = 60 if measured is None else round(measured, 2)
        layer, turn = LAYER.search(file.stem), TURN.search(file.stem)
        found[root][int(layer[1]) if layer else 0].append((int(turn[1]) if turn else 0, file, sample_id))
    roots, zones = sorted(found), []
    keys = [min(127, max(0, round(root))) for root in roots]
    for index, root in enumerate(roots):
        low = 0 if not index else (keys[index - 1] + keys[index]) // 2 + 1
        high = 127 if index == len(roots) - 1 else (keys[index] + keys[index + 1]) // 2
        layers = sorted(found[root])
        for number, layer in enumerate(layers):
            takes = sorted(found[root][layer], key=lambda take: take[0])
            for turn, (_, file, sample_id) in enumerate(takes):
                loop = file_loop(file)
                zones.append(Zone(sample_id=sample_id, root=root, low=low, high=max(low, high), turn=turn, turns=len(takes),
                                  low_velocity=1 + 127 * number // len(layers), high_velocity=127 * (number + 1) // len(layers),
                                  **({"loop": "on", "loop_start": loop[0], "loop_end": loop[1]} if loop else {})))
    return SampleMap(name=name[:80] or "Sampler", zones=zones)


# --------------------------------------------------------------------------- loops
def find_loop(audio, rate):
    """(start, end, crossfade) of a loop in the steady part of a recording, or None when it only dies away."""
    mono = np.asarray(audio, float).reshape(len(audio), -1).mean(axis=1)
    hop = max(1, rate // 100)
    count = len(mono) // hop
    if count < 40:
        return None
    level = np.sqrt((mono[:count * hop].reshape(count, hop) ** 2).mean(axis=1))
    smooth = np.convolve(level, np.ones(15) / 15, mode="same")
    loud = np.flatnonzero(smooth > 0.35 * smooth.max())
    first, last = (loud[0] + 25) * hop, (loud[-1] - 8) * hop
    if last - first < 0.4 * rate:
        return None
    window = round(0.05 * rate)
    fade = round(min(0.12 * rate, (last - first) / 5))
    begin = first + fade
    end = last - window
    if end - begin < 0.3 * rate:
        return None
    # The place near the end that continues like the beginning of the loop.
    piece = mono[begin:begin + window]
    area = mono[begin + round(0.25 * rate):end + window]
    size = len(area) + window
    match = np.fft.irfft(np.fft.rfft(area, size) * np.conj(np.fft.rfft(piece, size)), size)[:len(area) - window + 1]
    energy = np.convolve(area ** 2, np.ones(window), mode="valid")
    score = match / np.sqrt(np.maximum(energy * (piece ** 2).sum(), 1e-12))
    score *= 1 - 0.12 * np.linspace(1, 0, len(score))  # a longer loop repeats less audibly
    place = int(np.argmax(score))
    if score[place] < 0.5:
        return None
    return int(begin), int(begin + round(0.25 * rate) + place), int(fade)


def with_loops(source, samples, cancelled=None):
    """The map with a loop in every held recording that has none."""
    known, zones = {}, []
    for zone in source.zones:
        if cancelled is not None and cancelled():
            raise ValueError("Cancelled.")
        if zone.loop == "off" and not zone.on_release:
            if zone.sample_id not in known:
                known[zone.sample_id] = find_loop(*samples.load_arrangement(zone.sample_id))
            if (found := known[zone.sample_id]) and found[0] - found[2] > zone.start and not (zone.end and found[1] > zone.end):
                zone = zone.model_copy(update=dict(loop="on", loop_start=found[0], loop_end=found[1], loop_fade=found[2]))
        zones.append(zone)
    return source.with_zones(zones)
