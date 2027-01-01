"""Free recorded instruments that are fetched on request. Every file is checked against a pinned version."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
from pathlib import Path, PureWindowsPath
import posixpath
import shutil
import urllib.parse
import urllib.request

from audio.drum_kit import stroke_key
from audio.patches import PATCHES, Patch
from audio.sampler import MAPS
from audio.sfz import Region, includes, read_instrument, read_sfz, regions
from audio.samples.sample_loader import SampleLibrary
from models.instrument import Instrument
from services.storage import atomic_write, sounds_root

HEADERS = {"User-Agent": "AetherForge-Audio"}
MAX_FILE = 64 * 1024 * 1024
WORKERS = 8
SAMPLE_RATES = 44100, 48000, 88200, 96000, 176400, 192000  # a kit is unpacked for the rate it plays at


@dataclass(frozen=True)
class Pack:
    name: str
    repository: str
    version: str  # commit
    credit: str
    patches: tuple[tuple[str, str], ...]  # patch name, SFZ program
    megabytes: int
    category: str = "Drum Kit"
    skip: tuple[str, ...] = ()  # folders left out to keep the download small
    start: str = ""  # articulation it begins with, when not the one of the program

    @property
    def page(self):
        return f"https://github.com/{self.repository}"


def source(repository, version, credit, *entries):
    """One pack for every instrument of a collection: (category, name, program, megabytes[, first articulation])."""
    return [Pack(name, repository, version, credit, ((name, program),), megabytes, category, start="".join(start))
            for category, name, program, megabytes, *start in entries]


EDGE, REED, FREE = (f"Aerophones/{kind} Aerophones" for kind in ("Edge-blown", "Reed", "Free"))
ZITHERS, HARPS, MALLETS = "Chordophones/Zithers", "Chordophones/Composite Chordophones", "Idiophones/Struck Idiophones"

PACKS = (
    Pack("Virtuosity Drums", "sfzinstruments/virtuosity_drums", "9f04cf9a734527edfbb0a4eee1f674e45bbf71bc",
         "Virtuosity Drums by Versilian Studios and Karoryfer Samples, CC0 1.0",
         (("Virtuosity Drums", "Programs/02-full-kit.sfz"),), 293, skip=("Samples/perc/",)),
    Pack("Big Rusty Drums", "sfzinstruments/karoryfer.big-rusty-drums", "f07ce00df34a46b6b08375be56fe116cf15782bc",
         "Big Rusty Drums by Karoryfer Samples, CC0 1.0",
         (("Big Rusty Drums", "Programs/01-full.sfz"),), 418),
    *source("sfzinstruments/SalamanderGrandPiano", "3382bf9496bba2486f5ab0de55a264d1dfc38404",
            "Salamander Grand Piano by Alexander Holm, retuned by Markus Fiedler, mapped by kinwie, CC BY 3.0",
            ("Piano", "Salamander Grand Piano", "Salamander Grand Piano V3.sfz", 712)),
    *source("sgossner/VCSL", "1c8769679c4bda22cd7d8f493dc4c248623b1ceb",
            "Versilian Community Sample Library by Versilian Studios and contributors, CC0 1.0",
            ("Piano", "Steinway Grand Piano", f"{ZITHERS}/Grand Piano, Steinway B.sfz", 543),
            ("Piano", "Upright Piano", f"{ZITHERS}/Upright Piano, Knight.sfz", 392),
            ("Keys", "Harpsichord", f"{ZITHERS}/Harpsichord, French.sfz", 93),
            ("Keys", "Pipe Organ", f"{EDGE}/Pipe Organ - Keyswitch.sfz", 132),
            ("Guitar", "Strumstick", f"{HARPS}/Strumstick.sfz", 85),
            ("Strings", "Concert Harp", f"{HARPS}/Concert Harp.sfz", 73),
            ("Winds & Brass", "Tenor Saxophone", f"{REED}/Tenor Saxophone - Keyswitch.sfz", 134),
            ("Winds & Brass", "Alto Recorder", f"{EDGE}/Baroque Alto Recorder - Keyswitch.sfz", 54),
            ("Winds & Brass", "Harmonica", f"{FREE}/Harmonica-Hohner-Special20-C - Keyswitch.sfz", 21),
            ("Mallets", "Vibraphone", f"{MALLETS}/Vibraphone - Keyswitch.sfz", 95, "Soft Mallets"),
            ("Mallets", "Marimba", f"{MALLETS}/Marimba.sfz", 31),
            ("Mallets", "Xylophone", f"{MALLETS}/Xylophone - Keyswitch.sfz", 25),
            ("Mallets", "Glockenspiel", f"{MALLETS}/Glockenspiel.sfz", 16),
            ("Mallets", "Tubular Bells", f"{MALLETS}/Tubular Bells 1.sfz", 62),
            ("Mallets", "Hand Chimes", f"{MALLETS}/Hand Chimes.sfz", 41),
            ("Mallets", "Kalimba", "Idiophones/Plucked Idiophones/Kalimba, Kenya.sfz", 21),
            ("Mallets", "Timpani", "Membranophones/Struck Membranophones/Timpani 1 - Keyswitch.sfz", 78)),
    *source("sgossner/VSCO-2-CE", "6dd651d55dde97fd4028699be9d4481f26917891",
            "VSCO 2 Community Edition by Versilian Studios, CC0 1.0",
            ("Piano", "Small Upright Piano", "VSUpright1.sfz", 148),
            ("Strings", "Solo Violin", "SViolin-KS.sfz", 129),
            ("Strings", "Violin Section", "ViolinEns-KS.sfz", 95),
            ("Strings", "Viola Section", "ViolaEns-KS.sfz", 136),
            ("Strings", "Cello Section", "CelloEns-KS.sfz", 177),
            ("Strings", "Contrabass", "Contrabass-KS.sfz", 149),
            ("Winds & Brass", "Flute", "Flute-KS.sfz", 115),
            ("Winds & Brass", "Oboe", "OboeSusVib.sfz", 23),
            ("Winds & Brass", "Clarinet", "Clarinet-KS.sfz", 63),
            ("Winds & Brass", "Bassoon", "BassoonSus.sfz", 34),
            ("Winds & Brass", "Trumpet", "TrumpetSus.sfz", 39),
            ("Winds & Brass", "French Horn", "FHornSus.sfz", 48),
            ("Winds & Brass", "Trombone", "TromboneSus.sfz", 57),
            ("Winds & Brass", "Tuba", "Tuba-KS.sfz", 39)),
    *source("sfzinstruments/jlearman.jRhodes3d", "4508215a0ec6613a2af19d6f4dc7b329e0e7bba0", "jRhodes3d by Jeffrey Learman, CC BY 4.0",
            ("Keys", "Rhodes Piano", "jRhodes3d-st.sfz", 36)),
    *source("sfzinstruments/GregSullivan.E-Pianos", "8c3e581acda3594b553948ff0222d4f84a698376", "E-Pianos by Greg Sullivan, CC BY 3.0",
            ("Keys", "Wurlitzer Piano", "Wurlitzer EP200/Wurlitzer EP200.sfz", 2),
            ("Keys", "Pianet", "Pianet T/Pianet T.sfz", 8),
            ("Keys", "Electric Grand Piano", "CP80/CP80.sfz", 10)),
    *source("sfzinstruments/karoryfer.emilyguitar", "b4920dc662fd9cad6dcaccdeecffdd91c8725d8c", "Emilyguitar by Karoryfer Samples, CC0 1.0",
            ("Guitar", "Electric Guitar", "emily_clean.sfz", 118)),
    *source("sfzinstruments/karoryfer.black-and-green-guitars", "b3b3249d37dc977a1a297bd2dc053e6d9b6b805c",
            "Black And Green Guitars by Karoryfer Samples, CC0 1.0",
            ("Guitar", "Twang Guitar", "Programs/01-green_keyswitch.sfz", 336)),
    *source("sfzinstruments/karoryfer.growlybass", "4f483268fc66b5a6d5781d421c0d11b8d08d3fc6", "Growlybass by Karoryfer Samples, CC0 1.0",
            ("Bass", "Electric Bass", "growlybass_clean.sfz", 175)),
    *source("sfzinstruments/karoryfer.meatbass", "ac9e859564bda286ab5ec672d00ff1aa2fef2895", "Meatbass by Karoryfer Samples, CC0 1.0",
            ("Bass", "Upright Bass", "Programs/04_pizz.sfz", 121)),
)
CATEGORIES = ("Piano", "Keys", "Bass", "Guitar", "Strings", "Winds & Brass", "Mallets", "Lead", "Pad", "Pluck", "Game FX", "Drum Kit")


def fetch(url, limit=MAX_FILE):
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as answer:
        data = answer.read(limit + 1)
    if len(data) > limit:
        raise ValueError("A file of the sound library is larger than expected.")
    return data


def listing(pack):
    """Return {path: (checksum, size)} of the pinned version."""
    url = f"https://api.github.com/repos/{pack.repository}/git/trees/{pack.version}?recursive=1"
    answer = json.loads(fetch(url))
    if answer.get("truncated"):
        raise ValueError("The file list of the sound library is incomplete.")
    return {entry["path"]: (entry["sha"], entry["size"]) for entry in answer["tree"] if entry["type"] == "blob"}


def checksum(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def inside_pack(folder, name):
    # Only the name is checked. Resolving it on disk fails while another download creates the same folder.
    path = PureWindowsPath(name)
    if not path.parts or path.anchor or ".." in path.parts or ":" in name:
        raise ValueError(f"The sound library contains an invalid path: {name[:120]}")
    return folder.joinpath(*path.parts)


def download(pack, names, files, folder, progress=None, cancelled=None):
    """Fetch files that are not in the folder yet, so that an interrupted download continues."""
    total, done = sum(files[name][1] for name in names), 0

    def one(name):
        if cancelled is not None and cancelled():
            raise ValueError("Download cancelled.")
        target, (expected, size) = inside_pack(folder, name), files[name]
        if target.is_file() and target.stat().st_size == size and checksum(target.read_bytes()) == expected:
            return size
        url = f"https://raw.githubusercontent.com/{pack.repository}/{pack.version}/{urllib.parse.quote(name)}"
        for attempt in range(4):
            try:
                data = fetch(url)
                break
            except OSError:
                if attempt == 3 or cancelled is not None and cancelled():
                    raise
        if checksum(data) != expected:
            raise ValueError(f"The downloaded file does not match its checksum: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(target, data)
        return size

    with ThreadPoolExecutor(WORKERS) as pool:
        try:
            for size in pool.map(one, names):
                done += size
                if progress is not None:
                    progress(done, total)
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise


def fetch_mappings(pack, files, folder, cancelled=None):
    """Fetch the programs of a pack and the files they include."""
    wanted = {program for _, program in pack.patches}
    while missing := sorted(name for name in wanted if not inside_pack(folder, name).is_file()):
        if unknown := [name for name in missing if name not in files]:
            raise ValueError(f"The sound library has no {unknown[0]}.")
        download(pack, missing, files, folder, None, cancelled)
        for _, program in pack.patches:
            wanted |= {posixpath.normpath(posixpath.join(posixpath.dirname(program), name)) for name in includes(folder / program)}


def needed(pack, files, folder):
    """Recordings that the pack's programs play with their starting settings."""
    names, root = {}, folder.resolve()
    for _, program in pack.patches:
        path = folder / program
        for opcodes in regions(path):
            region = Region(opcodes, path.parent)
            if region.used and (region.immediate or pack.category != "Drum Kit") and region.path.is_relative_to(root):
                name = region.path.relative_to(root).as_posix()
                if name in files and not name.startswith(pack.skip or "\0"):
                    names[name] = None
    return list(names)


def recordings(instrument):
    if instrument.kind == "drums":
        return {name for piece in instrument.drum_kit.pieces for layer in piece.layers for hit in layer.hits for name in hit.samples}
    return {source.sample_id for zone in instrument.zones.zones for source in (zone, zone.morph) if source is not None}


@lru_cache(maxsize=256)
def parsed(path, changed):
    """A piano has hundreds of recordings, so its patch is only read again after a change."""
    return Patch.model_validate_json(path.read_bytes())


def available_patches():
    """{category: [(instrument, effects)]} with the installed recorded instruments first."""
    library, found = SoundLibrary(), {category: [] for category in CATEGORIES}
    categories = {inst.patch: category for category, items in PATCHES.items() for inst, _ in items}
    categories |= {name: pack.category for pack in PACKS for name, _ in pack.patches}
    replaced = set()
    for name in library.names():
        try:
            entry = library.load(name)
        except (OSError, ValueError):  # one damaged file must not hide the others
            continue
        found[categories.get(name, "Drum Kit" if entry.instrument.kind == "drums" else "Keys")].append((entry.instrument, entry.effects))
        replaced.add(entry.instrument.patch)
    return {category: [*recorded, *(item for item in PATCHES.get(category, ()) if item[0].patch not in replaced)]
            for category, recorded in found.items()}


class SoundLibrary:
    """Recorded instruments in one folder that the sample library reads as a second source."""

    def __init__(self, root=None):
        self.root = Path(root or sounds_root())
        self.samples = SampleLibrary(self.root / "samples")
        self.patches = self.root / "patches"

    def names(self):
        return sorted((path.stem for path in self.patches.glob("*.json")), key=str.casefold)

    def load(self, name):
        path = self.patches / f"{name}.json"
        return parsed(path, path.stat().st_mtime_ns)

    def installed(self, pack):
        return all((self.patches / f"{name}.json").is_file() for name, _ in pack.patches)

    def files(self, name, cache):
        """What only this instrument takes up: its recordings and what `cache` unpacked from them."""
        instrument = self.load(name).instrument
        names = recordings(instrument)
        for other in self.names():
            if other != name:
                with suppress(OSError, ValueError):  # a damaged file plays nothing
                    names -= recordings(self.load(other).instrument)
        keys = [("zone", sample) for sample in names]
        if instrument.kind == "drums":
            keys += [stroke_key(piece, sample, 0, rate) for piece in instrument.drum_kit.pieces for layer in piece.layers
                     for hit in layer.hits for sample in hit.samples if sample in names for rate in SAMPLE_RATES]
        paths = [self.samples.directory / f"{sample}{end}" for sample in names for end in ("", ".name")]
        return [path for path in dict.fromkeys([*paths, *map(cache.path, keys)]) if path.is_file()]

    def remove(self, name, cache):
        files = self.files(name, cache)
        (self.patches / f"{name}.json").unlink()
        MAPS.clear()
        for path in files:
            cache.remove(path)

    def install(self, pack, progress=None, cancelled=None):
        folder = self.root / "downloads" / pack.name
        files = listing(pack)
        fetch_mappings(pack, files, folder, cancelled)
        names = needed(pack, files, folder)
        download(pack, names, files, folder, progress, cancelled)
        credit = f"{pack.credit}, {pack.page}"
        for name, program in pack.patches:
            if pack.category == "Drum Kit":
                kit = read_sfz(folder / program, self.samples, cancelled, skip_missing=True)
                instrument = Instrument(kind="drums", patch=name, volume_db=-4,
                                        drum_kit=kit.model_copy(update={"name": name, "credit": credit}))
            else:
                instrument = read_instrument(folder / program, self.samples, cancelled, skip_missing=True, name=name,
                                             credit=credit, start=pack.start)
            atomic_write(self.patches / f"{name}.json", Patch(instrument=instrument, effects=[]).model_dump_json().encode())
        shutil.rmtree(folder)
