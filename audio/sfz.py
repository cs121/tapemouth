"""Reads the part of the SFZ format that drum libraries use: velocity layers, round robin, microphones and chokes."""

from collections import defaultdict
from pathlib import Path, PureWindowsPath
import re

from models.drum_kit import HATS, DrumHit, DrumKit, DrumLayer, DrumMic, DrumPiece
from models.instrument import DRUM_NAMES, note_name

MAX_TEXT = 8 * 1024 * 1024
LEVELS = {"control": 0, "global": 1, "master": 2, "group": 3, "region": 4}
OPCODE = re.compile(r"([\w$]+)=(.*?)(?=\s+[\w$]+=|$)")
NOTE = re.compile(r"([a-g])([#b]?)(-?\d+)")
STEPS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
DEFAULT_CC = {7: 100, 10: 64, 11: 127}


def inside(folder, name):
    """A path written in the file. Network and absolute paths are refused, they would leave the library."""
    windows = PureWindowsPath(name.strip())
    if windows.drive or windows.root:
        raise ValueError(f"The kit refers to a file outside its folder: {name[:120]}")
    return (folder / Path(*windows.parts)).resolve()


def lines(path, folder, defines, depth=0, budget=None):
    """Lines of the file with its includes, comments removed and variables filled in."""
    budget = budget if budget is not None else [MAX_TEXT]
    if depth > 12:
        raise ValueError("The kit's files include each other.")
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    budget[0] -= len(text)
    if budget[0] < 0:
        raise ValueError("The kit's mapping is too large.")
    for line in re.sub(r"/\*.*?\*/", "", text, flags=re.S).splitlines():
        line = line.split("//")[0].strip()
        if line.startswith("#define"):
            parts = line.split(None, 2)
            if len(parts) == 3:
                defines[parts[1]] = parts[2].strip()
            continue
        for name in sorted(defines, key=len, reverse=True) if "$" in line else ():
            line = line.replace(name, defines[name])
        if found := re.match(r'#include\s+"([^"]+)"', line):
            yield from lines(inside(folder, found[1]), folder, defines, depth + 1, budget)
        elif line:
            yield line


def regions(path):
    """Yield the opcodes of every region, with those of its group, master and global section."""
    sections = [{} for _ in LEVELS]
    level = None
    for line in lines(path, path.parent, {}):
        for piece in re.split(r"(<\w+>)", line):
            if header := re.fullmatch(r"<(\w+)>", piece):
                if level == 4:
                    yield {key: value for section in sections for key, value in section.items()}
                level = LEVELS.get(header[1])  # <curve>, <effect> and others are skipped
                if level is not None:
                    for number in range(max(1, level), len(sections)):
                        sections[number] = {}
            elif level is not None:
                for key, value in OPCODE.findall(piece.strip()):
                    sections[level][key] = value.strip()
    if level == 4:
        yield {key: value for section in sections for key, value in section.items()}


def number(opcodes, name, default):
    try:
        return float(opcodes.get(name, default))
    except ValueError:
        return float(default)


def pitch(value):
    if found := NOTE.fullmatch(value.lower()):
        return STEPS[found[1]] + {"#": 1, "b": -1, "": 0}[found[2]] + 12 * (int(found[3]) + 1)
    try:
        return int(float(value))
    except ValueError:
        return -1


class Region:
    """One recording and when it plays, with every controller at its starting position."""

    def __init__(self, opcodes, folder):
        controllers = dict(DEFAULT_CC)
        controllers.update({int(key[6:]): number(opcodes, key, 0) for key in opcodes if re.fullmatch(r"set_cc\d+", key)})
        self.sample = opcodes.get("sample", "")
        low = pitch(opcodes.get("lokey", opcodes.get("key", "0")))
        high = pitch(opcodes.get("hikey", opcodes.get("key", "127")))
        self.keys = range(max(0, low), min(127, high) + 1) if high >= 0 else range(0)
        self.low = max(1, round(number(opcodes, "lovel", 1)))
        self.high = min(127, round(number(opcodes, "hivel", 127)))
        self.turn = number(opcodes, "seq_position", 1), number(opcodes, "lorand", 0)
        self.used = bool(self.sample) and not self.sample.startswith("*") and self.low <= self.high
        self.used &= opcodes.get("trigger", "attack") in ("attack", "first")
        if "sw_last" in opcodes:
            self.used &= pitch(opcodes["sw_last"]) == pitch(opcodes.get("sw_default", "-1"))
        gain = number(opcodes, "amplitude", 100) / 100
        decibels = number(opcodes, "volume", 0) + number(opcodes, "group_volume", 0) + number(opcodes, "global_volume", 0)
        for key in opcodes:
            if found := re.fullmatch(r"(lo|hi)cc(\d+)", key):
                position = controllers.get(int(found[2]), 0)
                limit = number(opcodes, key, 0 if found[1] == "lo" else 127)
                self.used &= position >= limit if found[1] == "lo" else position <= limit
            elif found := re.fullmatch(r"(amplitude|volume|gain)_(?:on)?cc(\d+)", key):
                part = controllers.get(int(found[2]), 0) / 127 * number(opcodes, key, 0)
                if found[1] == "amplitude":
                    gain *= part / 100
                else:
                    decibels += part
        self.gain = min(16.0, gain * 10 ** (decibels / 20))
        self.used &= self.gain > 1e-4
        curve = [int(key[13:]) for key in opcodes if re.fullmatch(r"amp_velcurve_\d+", key) and number(opcodes, key, 0) >= 1]
        self.full = min(127, max(1, min(curve))) if curve else 127
        self.shape = 1.0 if curve else 2.0
        self.track = min(1.0, max(0.0, number(opcodes, "amp_veltrack", 100) / 100))
        self.center = pitch(opcodes.get("pitch_keycenter", opcodes.get("key", "60")))
        self.keytrack = number(opcodes, "pitch_keytrack", 100) / 100
        self.tune = number(opcodes, "transpose", 0) + number(opcodes, "tune", number(opcodes, "pitch", 0)) / 100
        self.pan = min(1.0, max(-1.0, number(opcodes, "pan", 0) / 100))
        self.group, self.off_by = opcodes.get("group", ""), opcodes.get("off_by", "")
        if self.used:
            self.path = inside(folder, opcodes.get("default_path", "") + self.sample)

    def tuning(self, key):
        return self.tune + (key - self.center) * self.keytrack


def microphones(strokes):
    """Regions that sound together are the microphones of one stroke. Their folders name them."""
    names = {}
    for together in strokes:
        folders = [region.path.parent.parts for region in together]
        shared = set(folders[0]).intersection(*folders[1:]) if len(together) > 1 else ()
        for region, parts in zip(together, folders):
            own = [part for part in parts if part not in shared]
            names[region.path] = own[0] if len(together) > 1 and own else None
    known = {name for name in names.values() if name}
    for path, name in names.items():
        if name is None:  # a drum recorded by one microphone still belongs to that microphone's fader
            names[path] = next((part for part in path.parent.parts if part in known), "Main")
    return names


def read_layers(key, found, names, mics, load):
    """Split the velocity range wherever a region begins or ends and collect the strokes of every part."""
    edges = sorted({region.low - 1 for region in found} | {region.high for region in found})
    layers = []
    for low, high in zip(edges, edges[1:]):
        strokes = defaultdict(list)
        for region in found:
            if region.low <= high and region.high > low:
                strokes[region.turn].append(region)
        if not strokes:
            continue
        lead = [{names[region.path]: region for region in strokes[turn]} for turn in sorted(strokes)]
        used = [name for name in mics if all(name in stroke for stroke in lead)] or [next(iter(lead[0]))]
        lead = [stroke for stroke in lead if all(name in stroke for name in used)]
        first = [lead[0][name] for name in used]
        layers.append(DrumLayer(
            high=high, full=first[0].full, shape=first[0].shape, track=first[0].track,
            mics=[mics.index(name) for name in used], gains=[region.gain for region in first],
            hits=[DrumHit(samples=[load(stroke[name].path) for name in used]) for stroke in lead[:32]]))
    return layers


def read_sfz(path, samples, cancelled=None, skip_missing=False):
    """Import a drum kit with its recordings into the sample library. `skip_missing` leaves out absent recordings."""
    path = Path(path)
    found = defaultdict(list)
    for opcodes in regions(path):
        region = Region(opcodes, path.parent)
        if region.used and not (skip_missing and not region.path.is_file()):
            for key in region.keys:
                found[key].append(region)
    if not found:
        raise ValueError("This SFZ file plays no drums with its starting settings.")
    strokes = []
    for played in found.values():
        turns = defaultdict(list)
        for region in played:
            turns[region.low, region.high, region.turn].append(region)
        strokes.extend(turns.values())
    names = microphones(strokes)
    mics = list(dict.fromkeys(names.values()))[:8]
    loaded = {}

    def load(file):
        if cancelled is not None and cancelled():
            raise ValueError("Import cancelled.")
        if file not in loaded:
            if not file.is_file():
                raise ValueError(f"The kit's recording is missing: {file.name}")
            loaded[file] = samples.import_arrangement_file(file, file.stem)
        return loaded[file]

    pieces = []
    groups = {key: {region.group for region in played if region.group} for key, played in found.items()}
    offs = {key: {region.off_by for region in played if region.off_by} for key, played in found.items()}
    chokes = any(offs[key] & groups[other] for key in HATS if key in found for other in HATS if other in found)
    for key, played in sorted(found.items()):
        played = [region for region in played if names[region.path] in mics]
        if not played:
            continue
        stops = [other for other in found if other != key and offs[key] & groups[other]][:16]
        if key in HATS and not chokes:
            stops = [other for other in HATS if other != key and other in found]
        pieces.append(DrumPiece(note=key, name=DRUM_NAMES.get(key, note_name(key)), stops=stops, pan=played[0].pan,
                                tune=max(-24, min(24, played[0].tuning(key))),
                                layers=read_layers(key, played, names, mics, load)))
    return DrumKit(name=path.stem[:80] or "Drum Kit", mics=[DrumMic(name=name[:40]) for name in mics], pieces=pieces)
