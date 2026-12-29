"""Free recorded instruments that are fetched on request. Every file is checked against a pinned version."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PureWindowsPath
import shutil
import urllib.parse
import urllib.request

from audio.patches import PATCHES, Patch
from audio.sfz import Region, read_sfz, regions
from audio.samples.sample_loader import SampleLibrary
from models.instrument import Instrument
from services.storage import atomic_write, sounds_root

HEADERS = {"User-Agent": "AetherForge-Audio"}
MAX_FILE = 64 * 1024 * 1024
WORKERS = 8


@dataclass(frozen=True)
class Pack:
    name: str
    repository: str
    version: str  # commit
    credit: str
    kits: tuple[tuple[str, str], ...]  # patch name, SFZ program
    megabytes: int
    mappings: str = "Programs/"
    skip: tuple[str, ...] = ()  # folders left out to keep the download small

    @property
    def page(self):
        return f"https://github.com/{self.repository}"


PACKS = (
    Pack("Virtuosity Drums", "sfzinstruments/virtuosity_drums", "9f04cf9a734527edfbb0a4eee1f674e45bbf71bc",
         "Virtuosity Drums by Versilian Studios and Karoryfer Samples, CC0 1.0",
         (("Virtuosity Drums", "Programs/02-full-kit.sfz"),), 293, skip=("Samples/perc/",)),
    Pack("Big Rusty Drums", "sfzinstruments/karoryfer.big-rusty-drums", "f07ce00df34a46b6b08375be56fe116cf15782bc",
         "Big Rusty Drums by Karoryfer Samples, CC0 1.0",
         (("Big Rusty Drums", "Programs/01-full.sfz"),), 418),
)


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


def needed(pack, files, folder):
    """Recordings that the pack's programs play with their starting settings."""
    names = {}
    for _, program in pack.kits:
        path = folder / program
        for opcodes in regions(path):
            region = Region(opcodes, path.parent)
            if region.used and region.path.is_relative_to(folder.resolve()):
                name = region.path.relative_to(folder.resolve()).as_posix()
                if name in files and not name.startswith(pack.skip or "\0"):
                    names[name] = None
    return list(names)


def available_patches():
    """The factory patches, with the installed recorded kits first among the drums."""
    library = SoundLibrary()
    kits = [(kit.instrument, kit.effects) for kit in map(library.load, library.names())]
    return PATCHES | {"Drum Kit": [*kits, *PATCHES["Drum Kit"]]}


class SoundLibrary:
    """Kits and their recordings in one folder that the sample library reads as a second source."""

    def __init__(self, root=None):
        self.root = Path(root or sounds_root())
        self.samples = SampleLibrary(self.root / "samples")
        self.patches = self.root / "patches"

    def names(self):
        return sorted((path.stem for path in self.patches.glob("*.json")), key=str.casefold)

    def load(self, name):
        return Patch.model_validate_json((self.patches / f"{name}.json").read_bytes())

    def installed(self, pack):
        return all((self.patches / f"{name}.json").is_file() for name, _ in pack.kits)

    def install(self, pack, progress=None, cancelled=None):
        folder = self.root / "downloads" / pack.name
        files = listing(pack)
        download(pack, [name for name in files if name.startswith(pack.mappings) and name.endswith(".sfz")],
                 files, folder, None, cancelled)
        names = needed(pack, files, folder)
        download(pack, names, files, folder, progress, cancelled)
        for name, program in pack.kits:
            kit = read_sfz(folder / program, self.samples, cancelled, skip_missing=True)
            kit = kit.model_copy(update={"name": name, "credit": f"{pack.credit}, {pack.page}"})
            patch = Patch(instrument=Instrument(kind="drums", patch=name, drum_kit=kit, volume_db=-4), effects=[])
            atomic_write(self.patches / f"{name}.json", patch.model_dump_json().encode())
        shutil.rmtree(folder)
