"""VST3 plug-ins inside the engine. A project never names a file: only plug-ins registered on this computer can load."""

from base64 import b64decode, b64encode
from dataclasses import dataclass, field
from itertools import count
import json
from pathlib import Path
import re
from uuid import uuid4

from audio.engine_process import PLUGIN_DROP, PLUGIN_EDITOR, PLUGIN_LOAD, PLUGIN_PARAMETERS, PLUGIN_STATE, Message, shared
from audio.plugin_catalog import SUFFIXES, PluginCatalog, examine
from models.arrangement import ExternalPlugin
from services.storage import atomic_write

_numbers = count(1)
_started = {}  # number of a running plug-in: its id


def registry(samples):
    return samples.directory.parent / "local-plugins.json"


def locations(samples):
    """{id: [path, plug-in inside the file]}. Older registries only hold the path."""
    file = registry(samples)
    entries = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    return {key: [entry, ""] if isinstance(entry, str) else entry for key, entry in entries.items()}


def registered(samples):
    return {key: path for key, (path, _) in locations(samples).items()}


def register(samples, path):
    """Only called after the user chose a local file. Return (plug-in, is it an instrument)."""
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in SUFFIXES:
        raise ValueError("Choose a VST3 plug-in or, on macOS, an Audio Unit (.component).")
    found = examine(shared(), path)
    PluginCatalog.of(samples).record(path, found)
    return enlist(samples, path, found[0]), found[0]["instrument"]


def enlist(samples, path, plugin):
    """Give a plug-in of the catalogue the id under which projects on this computer refer to it."""
    entries, path, uid = locations(samples), str(path), plugin["uid"]
    key = next((key for key, (file, inside) in entries.items() if file == path and inside in ("", uid)), uuid4().hex)
    entries[key] = [path, uid]
    atomic_write(registry(samples), json.dumps(entries, indent=2).encode())
    return ExternalPlugin(plugin_id=key, name=plugin["name"][:200])


def culprit(samples, crash):
    """The (id, path) of the plug-in that brought the engine down, or None if nothing points to one."""
    number, module = crash
    paths = registered(samples)
    key = _started.get(number)
    if key is None and module:
        key = next((key for key, path in paths.items() if module.lower().startswith(path.lower())), None)
    return (key, paths[key]) if key in paths else None


def plain(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


@dataclass
class Loaded:
    key: int
    latency: int
    instrument: bool
    process: object
    state: str = ""
    names: list = field(default_factory=list)

    def read_state(self):
        self.state = b64encode(self.process.ask(PLUGIN_STATE, Message().key(self.key).data(b"")).data()).decode()
        return self.state

    def write_state(self, state):
        self.process.ask(PLUGIN_STATE, Message().key(self.key).data(b64decode(state)))
        self.state = state

    def show_editor(self, opened=True):
        self.process.ask(PLUGIN_EDITOR, Message().key(self.key).whole(opened))


class PluginRack:
    """The running plug-ins of one engine session."""

    def __init__(self, samples, process):
        self.samples, self.process = samples, process
        self.loaded = {}  # (place, plug-in, rate): Loaded
        self.used = set()

    def begin(self):
        self.used = set()

    def load(self, spec, place, rate, instrument):
        slot = place, spec.plugin_id, rate
        self.used.add(slot)
        loaded = self.loaded.get(slot)
        if loaded is None:
            loaded = self.loaded[slot] = self.start(spec, rate, instrument)
        elif spec.state and spec.state != loaded.state:
            loaded.write_state(spec.state)
        return loaded

    def start(self, spec, rate, instrument):
        path, uid = locations(self.samples).get(spec.plugin_id, ("", ""))
        if path and PluginCatalog.of(self.samples).blocked(path):
            raise ValueError(f"{spec.name} is blocked. Allow it in Settings → Plug-in Manager or turn it off.")
        if not path or not Path(path).exists():
            raise ValueError(f"{spec.name} is not installed here. Add it again in Studio → Plug-ins or bypass it.")
        key = next(_numbers)
        _started[key] = spec.plugin_id
        info = json.loads(self.process.ask(PLUGIN_LOAD, Message().key(key).text(path).text(uid).real(rate)).text())
        if info["instrument"] != instrument:
            self.process.ask(PLUGIN_DROP, Message().key(key))
            raise ValueError(f"{spec.name} is not {'an instrument' if instrument else 'an effect'}.")
        loaded = Loaded(key, info["latency"], instrument, self.process, names=[p["name"] for p in info["parameters"]])
        if spec.state:
            loaded.write_state(spec.state)
        elif spec.parameters:  # projects from before plug-ins kept their complete state
            wanted = {plain(name): value for name, value in spec.parameters.items()}
            pairs = [(index, wanted[plain(name)]) for index, name in enumerate(loaded.names) if plain(name) in wanted]
            message = Message().key(key).whole(len(pairs))
            for index, value in pairs:
                message.whole(index).real(value)
            self.process.ask(PLUGIN_PARAMETERS, message)
        return loaded

    def drop_unused(self):
        """Close what the last mix no longer contains. The sound that still runs keeps its own reference."""
        for slot in self.loaded.keys() - self.used:
            self.process.ask(PLUGIN_DROP, Message().key(self.loaded.pop(slot).key))

    def find(self, spec, place, rate):
        return self.loaded.get((place, spec.plugin_id, rate))

    def close(self):
        self.used = set()
        if self.process.alive:
            self.drop_unused()
