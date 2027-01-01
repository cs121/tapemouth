"""Reads SFZ files: drum kits with microphones and chokes, and melodic instruments with layers, loops and key switches."""

from collections import Counter, defaultdict
from math import log10
from pathlib import Path, PureWindowsPath
import re

from audio.sampler import file_loop, playing_level
from models.drum_kit import HATS, DrumHit, DrumKit, DrumLayer, DrumMic, DrumPiece
from models.instrument import DRUM_NAMES, Instrument, note_name
from models.sample_map import Articulation, SampleMap, Zone

MAX_TEXT = 8 * 1024 * 1024
MAX_REGIONS = 16384
LEVEL = -21  # dBFS of one firmly played note
LEVELS = {"control": 0, "global": 1, "master": 2, "group": 3, "region": 4}
OPCODE = re.compile(r"([\w$#]+)=(.*?)(?=\s+[\w$#]+=|$)")
NOTE = re.compile(r"([a-g])([#b]?)(-?\d+)")
STEPS = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
DEFAULT_CC = {7: 100 / 127, 10: 0.5, 11: 1.0}
DIRECTIVE = re.compile(r'(#include\s+"[^"]+"|#define\s+\$\w+\s+\S+)')
DRUM_WORDS = re.compile(r"drum|kit\b|percussion|cymbal|snare|kick|tambourine|shaker|conga|bongo", re.I)


def inside(folder, name):
    """A path written in the file. Network and absolute paths are refused, they would leave the library."""
    windows = PureWindowsPath(name.strip())
    if windows.drive or windows.root:
        raise ValueError(f"The SFZ file refers to a file outside its folder: {name[:120]}")
    return (folder / Path(*windows.parts)).resolve()


def lines(path, folder, defines, depth=0, budget=None):
    """Lines of the file with its includes, comments removed and variables filled in."""
    budget = budget if budget is not None else [MAX_TEXT]
    if depth > 12:
        raise ValueError("The SFZ files include each other.")
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    budget[0] -= len(text)
    if budget[0] < 0:
        raise ValueError("The SFZ mapping is too large.")

    def filled(line):
        for name in sorted(defines, key=len, reverse=True) if "$" in line else ():
            line = line.replace(name, defines[name])
        return line

    for line in re.sub(r"/\*.*?\*/", "", text, flags=re.S).splitlines():
        for part in DIRECTIVE.split(line.split("//")[0]):
            if part.startswith("#define"):
                _, name, value = part.split(None, 2)
                defines[name] = filled(value)
            elif part.startswith("#include"):
                yield from lines(inside(folder, filled(part.split('"')[1])), folder, defines, depth + 1, budget)
            elif part := filled(part).strip():
                yield part


def includes(path):
    """Files that the mapping refers to, as far as they are already there."""
    found, open_files, defines = [], [path], {}
    while open_files:
        text = re.sub(r"/\*.*?\*/", "", open_files.pop().read_text(encoding="utf-8-sig", errors="replace"), flags=re.S)
        for part in (part for line in text.splitlines() for part in DIRECTIVE.split(line.split("//")[0])):
            if part.startswith("#define"):
                defines[part.split()[1]] = part.split()[2]
            elif part.startswith("#include"):
                name = part.split('"')[1].replace("\\", "/")
                for variable in sorted(defines, key=len, reverse=True):
                    name = name.replace(variable, defines[variable])
                target = inside(path.parent, name)
                if name not in found:
                    found.append(name)
                    if target.is_file():
                        open_files.append(target)
    return found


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


def curve(shape, x):
    """The response curves every player has: rising, bipolar, falling, falling bipolar, squared and square root."""
    return {1: 2 * x - 1, 2: 1 - x, 3: 1 - 2 * x, 4: x * x, 5: x ** 0.5, 6: (1 - x) ** 0.5}.get(shape, x)


class Region:
    """One recording and when it plays, with every controller at its starting position."""

    def __init__(self, opcodes, folder):
        self.opcodes = opcodes
        controllers = dict(DEFAULT_CC)
        for key in opcodes:
            if found := re.fullmatch(r"set_(hd)?cc(\d+)", key):
                controllers[int(found[2])] = number(opcodes, key, 0) / (1 if found[1] else 127)
        self.controllers = controllers
        shift = int(number(opcodes, "note_offset", 0) + 12 * number(opcodes, "octave_offset", 0))
        self.shift = shift
        self.sample = opcodes.get("sample", "")
        low = pitch(opcodes.get("lokey", opcodes.get("key", "0")))
        high = pitch(opcodes.get("hikey", opcodes.get("key", "127")))
        self.keys = range(max(0, low + shift), min(127, high + shift) + 1) if high >= 0 else range(0)
        self.low = max(1, round(number(opcodes, "lovel", 1)))
        self.high = min(127, round(number(opcodes, "hivel", 127)))
        self.turn = number(opcodes, "seq_position", 1), number(opcodes, "lorand", 0)
        self.used = bool(self.sample) and not self.sample.startswith("*") and self.low <= self.high and bool(self.keys)
        self.used &= not any(key.startswith(("on_locc", "on_hicc", "start_locc", "start_hicc")) for key in opcodes)
        self.used &= number(opcodes, "end", 0) >= 0 and opcodes.get("trigger", "attack") in ("attack", "first", "release", "release_key")
        self.on_release = opcodes.get("trigger", "attack").startswith("release")
        self.switch = pitch(opcodes["sw_last"]) + shift if "sw_last" in opcodes else None
        # Drums only play what sounds without touching a key switch.
        self.immediate = not self.on_release and (
            self.switch is None or self.switch == pitch(opcodes.get("sw_default", "-1")) + shift)
        gain = number(opcodes, "amplitude", 100) / 100
        decibels = number(opcodes, "volume", 0) + number(opcodes, "group_volume", 0) + number(opcodes, "global_volume", 0)
        for key in opcodes:
            if found := re.fullmatch(r"(lo|hi)(hd)?cc(\d+)", key):
                position = controllers.get(int(found[3]), 0) * (1 if found[2] else 127)
                limit = number(opcodes, key, 0 if found[1] == "lo" else 127)
                self.used &= position >= limit - 1e-6 if found[1] == "lo" else position <= limit + 1e-6
        decibels += self.moved("volume") + self.moved("gain")
        for _, part in self.moves("amplitude"):
            gain *= part / 100
        self.gain = min(16.0, max(0.0, gain) * 10 ** (decibels / 20))
        self.used &= self.gain > 1e-4
        full = [int(key[13:]) for key in opcodes if re.fullmatch(r"amp_velcurve_\d+", key) and number(opcodes, key, 0) >= 1]
        self.full = min(127, max(1, min(full))) if full else 127
        self.shape = 1.0 if full else 2.0
        self.track = min(1.0, max(0.0, (number(opcodes, "amp_veltrack", 100) + self.moved("amp_veltrack")) / 100))
        self.center = pitch(opcodes.get("pitch_keycenter", opcodes.get("key", "60"))) + shift
        self.keytrack = number(opcodes, "pitch_keytrack", 100) / 100
        self.tune = (number(opcodes, "transpose", 0) + number(opcodes, "tune", number(opcodes, "pitch", 0)) / 100
                     + (self.moved("tune") + self.moved("pitch")) / 100)
        turned = [value for controller, value in self.moves("pan") if controller != 10 or "pan_curvecc10" in opcodes]
        self.pan = min(1.0, max(-1.0, (number(opcodes, "pan", 0) + sum(turned)) / 100))
        self.group, self.off_by = opcodes.get("group", ""), opcodes.get("off_by", "")
        if self.used:
            self.path = inside(folder, opcodes.get("default_path", "") + self.sample)

    def moves(self, name):
        """[(controller, what it adds)] with every controller where the instrument puts it at first."""
        for key, value in self.opcodes.items():
            if (found := re.fullmatch(r"([a-z_]+?)_?(?:on)?cc(\d+)", key)) and found[1] == name:
                controller = int(found[2])
                shape = int(number(self.opcodes, f"{name}_curvecc{controller}", 0))
                yield controller, curve(shape, self.controllers.get(controller, 0.0)) * number(self.opcodes, key, 0)

    def moved(self, name):
        return sum(value for _, value in self.moves(name))

    def value(self, name, default):
        return number(self.opcodes, name, default) + self.moved(name)

    def tuning(self, key):
        return self.tune + (key - self.center) * self.keytrack


def drum_regions(path):
    """({key: [regions]}, pedalled) of what a kit plays with its starting settings. When only the pedal opens the hi-hat,
    a pressed pedal gives the closed one and a released pedal the open one, each on its own key."""
    closed, opened = HATS[0], HATS[-1]
    found, hats, moved = defaultdict(list), {closed: [], opened: []}, False
    for opcodes in regions(path):
        region = Region(opcodes, path.parent)
        if region.used and region.immediate:
            for key in region.keys:
                found[key].append(region)
        for key, pedal in ((closed, 127), (opened, 0)):
            region = Region({**opcodes, "set_cc4": pedal}, path.parent)
            if region.used and region.immediate and closed in region.keys:
                hats[key].append(region)
                moved |= number(opcodes, "locc4", 0) > 0 or number(opcodes, "hicc4", 127) < 127
    pedalled = moved and opened not in found and all(hats.values())
    return {**found, **hats} if pedalled else dict(found), pedalled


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
    found, pedalled = drum_regions(path)
    if skip_missing:
        found = {key: present for key, played in found.items() if (present := [region for region in played if region.path.is_file()])}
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
    chokes = not pedalled and any(offs[key] & groups[other] for key in HATS if key in found for other in HATS if other in found)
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


# ----------------------------------------------------------------- instruments
def take(region):
    """(turn, turns) of a recording that alternates with others, in order or at random."""
    in_order = max(1, min(32, int(number(region.opcodes, "seq_length", 1))))
    place = min(in_order, max(1, int(number(region.opcodes, "seq_position", 1)))) - 1
    low, high = number(region.opcodes, "lorand", 0), min(1.0, number(region.opcodes, "hirand", 1))
    chances = max(1, min(128 // in_order, round(1 / max(0.01, high - low))))
    return place + in_order * min(chances - 1, round(low * chances)), in_order * chances


def common(values, default):
    values = Counter(round(value, 4) for value in values)
    return values.most_common(1)[0][0] if values else default


def loop_of(region, path):
    """The loop fields of a zone. Without a word in the mapping the loop stored in the recording counts."""
    mode = region.opcodes.get("loop_mode", region.opcodes.get("loopmode", ""))
    if mode == "one_shot":
        return {"loop": "one_shot"}
    if mode == "no_loop":
        return {}
    start = region.opcodes.get("loop_start", region.opcodes.get("loopstart"))
    end = region.opcodes.get("loop_end", region.opcodes.get("loopend"))
    if start is None or end is None:
        found = file_loop(path)
        if found is None:
            return {}
        start, end = found[0] if start is None else start, found[1] - 1 if end is None else end
    start, end = int(float(start)), int(float(end)) + 1
    if end < start + 8:
        return {}
    fade = 0
    if seconds := number(region.opcodes, "loop_crossfade", 0):
        fade = min(end - start, start, round(seconds * 44100))
    return {"loop": "held" if mode == "loop_sustain" else "on", "loop_start": start, "loop_end": end, "loop_fade": max(0, fade)}


def between(value, low, high):
    return min(high, max(low, value))


def read_instrument(path, samples, cancelled=None, skip_missing=False, progress=None, name=None, credit="", start=""):
    """Import a melodic instrument with its recordings into the sample library. `start` names the first articulation."""
    path = Path(path)
    found = []
    for opcodes in regions(path):
        region = Region(opcodes, path.parent)
        if region.used and not (skip_missing and not region.path.is_file()):
            found.append(region)
    if len(found) > MAX_REGIONS:
        raise ValueError(f"The instrument has more than {MAX_REGIONS} recordings.")
    played = [region for region in found if not region.on_release]
    if not played:
        raise ValueError("This SFZ file plays nothing with its starting settings.")

    switches = list(dict.fromkeys(region.switch for region in found if region.switch is not None))[:64]
    labels = {region.switch: region.opcodes["sw_label"] for region in reversed(found) if "sw_label" in region.opcodes}
    articulations = [Articulation(key=between(key, -1, 127), name=articulation_name(labels.get(key, ""), key)) for key in switches]
    first = next((pitch(region.opcodes["sw_default"]) + region.shift for region in found if "sw_default" in region.opcodes), None)
    if len(switches) < 2:
        articulations, switches = [], []

    release = between(common((region.value("ampeg_release", 0.03) for region in played), 0.03), 0.02, 8)
    files, groups, zones = {}, {"": 0}, []
    for count, region in enumerate(found):
        if cancelled is not None and cancelled():
            raise ValueError("Import cancelled.")
        if region.path not in files:
            if not region.path.is_file():
                raise ValueError(f"A recording is missing: {region.path.name}")
            files[region.path] = samples.import_arrangement_file(region.path, region.path.stem)
        turn, turns = take(region)
        start = max(0, int(region.value("offset", 0)))
        end = max(0, int(number(region.opcodes, "end", -1)) + 1)
        fades = {}
        if "xfin_hivel" in region.opcodes:
            fades["fade_in"] = tuple(int(number(region.opcodes, key, 0)) for key in ("xfin_lovel", "xfin_hivel"))
        if "xfout_lovel" in region.opcodes:
            fades["fade_out"] = tuple(int(number(region.opcodes, key, 127)) for key in ("xfout_lovel", "xfout_hivel"))
        own = between(region.value("ampeg_release", release), 0.005, 40)
        zones.append(Zone(
            sample_id=files[region.path], low=region.keys[0], high=region.keys[-1], root=between(region.center - region.tune, -60, 187),
            key_track=between(region.keytrack, -1, 2), low_velocity=region.low, high_velocity=region.high,
            gain_db=between(20 * log10(region.gain), -96, 48), pan=region.pan, track=region.track, shape=region.shape, full=region.full,
            start=start if not end or start < end else 0, end=end, turn=turn, turns=turns, on_release=region.on_release,
            fall=between(number(region.opcodes, "rt_decay", 0), 0, 60), group=groups.setdefault(region.group, len(groups)),
            stopped_by=groups.setdefault(region.off_by, len(groups)),
            articulation=switches.index(region.switch) if region.switch in switches else -1,
            release=between(own / release, 0.02, 50), **loop_of(region, region.path), **fades))
        if progress is not None:
            progress(count + 1, len(found))

    cutoffs = [region.value("cutoff", 20000) for region in played if "cutoff" in region.opcodes]
    filtered = len(cutoffs) > len(played) / 2 and common(cutoffs, 20000) < 18000
    title = (name or path.stem)[:80] or "Instrument"
    source = SampleMap(name=title, credit=credit, articulations=articulations, zones=zones)
    chosen = switches.index(first) if first in switches else 0
    chosen = next((index for index, item in enumerate(articulations) if item.name == start), chosen)
    # Libraries are recorded at very different levels. Every instrument starts about as loud as the factory patches.
    level = playing_level(source, chosen, samples)
    return Instrument(
        kind="sampler", patch=title, volume_db=-6 if level is None else round(between(LEVEL - level, -40, 12), 1), sample_map=source,
        attack=between(common((region.value("ampeg_attack", 0) for region in played), 0), 0, 5),
        decay=between(common((region.value("ampeg_decay", 0.3) for region in played), 0.3), 0.001, 10),
        sustain=between(common((region.value("ampeg_sustain", 100) for region in played), 100) / 100, 0, 1), release=release,
        articulation=chosen, filter1="low 12" if filtered else "off",
        cutoff=between(common(cutoffs, 20000), 20, 20000) if filtered else 20000)


def articulation_name(label, key):
    """"C2 Sustain Vibrato" without the key it begins with."""
    words = label.split()
    if len(words) > 1 and NOTE.fullmatch(words[0].lower()):
        words = words[1:]
    return " ".join(words)[:60] or note_name(between(key, 0, 127))


def is_drum_kit(path):
    """Kits name themselves, ignore the pitch of the key, or let their hi-hats cut each other off."""
    path = Path(path)
    if DRUM_WORDS.search(path.stem):
        return True
    fixed = count = 0
    chokes = set()
    for opcodes in regions(path):
        region = Region(opcodes, path.parent)
        if region.used and region.immediate:
            count += 1
            fixed += region.keytrack == 0
            if region.off_by and len(region.keys) == 1 and region.keys[0] in HATS:
                chokes.add(region.keys[0])
    return bool(count) and (fixed > count / 2 or len(chokes) > 1)
