"""VST3 plug-ins inside the engine. A project never names a file: only plug-ins registered on this computer can load."""

from base64 import b64decode, b64encode
from dataclasses import dataclass, field
from itertools import count
import json
from pathlib import Path
import re
from uuid import uuid4

from audio.engine_process import (PLUGIN_DROP, PLUGIN_EDITOR, PLUGIN_LOAD, PLUGIN_PARAMETERS, PLUGIN_PROGRAM, PLUGIN_STATE, EngineError,
                                  Message, shared)
from audio.plugin_catalog import SUFFIXES, PluginCatalog, examine, shipped
from models.processing import MAX_OUTPUTS, ExternalPlugin, PluginControl
from services.storage import atomic_write

LOAD_TIMEOUT = 300  # some plug-ins ask for a licence before they are ready
CONTROLLER = re.compile(r"MIDI CC \d+\|\d+")
_numbers = count(1)
_started = {}  # number of a running plug-in: its id


def registry(samples):
    return samples.directory.parent / "local-plugins.json"


def locations(samples):
    """{id: [path, plug-in inside the file]}. Older registries only hold the path."""
    file = registry(samples)
    entries = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    return {key: [entry, ""] if isinstance(entry, str) else entry for key, entry in entries.items()}


def known(samples):
    """The registered plug-ins and those that come with the program."""
    return locations(samples) | {key: [path, ""] for key, path in shipped().items()}


def registered(samples):
    return {key: path for key, (path, _) in known(samples).items()}


def register(samples, path):
    """Only called after the user chose a local file. Return (plug-in, is it an instrument)."""
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in SUFFIXES:
        raise ValueError("Choose a VST3 plug-in or, on macOS, an Audio Unit (.component)." if len(SUFFIXES) > 1
                         else "Choose a VST3 plug-in (.vst3).")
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


def distinct(names):
    """The names of the outputs as the mixer shows them."""
    names = [name.strip()[:60] or f"Out {number}" for number, name in enumerate(names, 1)]
    return [name if names.count(name) == 1 else f"{name} {number}" for number, name in enumerate(names, 1)]


@dataclass
class Loaded:
    key: int
    latency: int
    instrument: bool
    process: object
    state: str = ""
    controls: list = field(default_factory=list)  # {id, name, value, automatable} of every control
    programs: list = field(default_factory=list)  # settings that come with the plug-in
    sidechain: bool = False
    midi: bool = False
    outputs: list = field(default_factory=list)  # names of the outputs of an instrument
    spare: list = field(default_factory=list)  # numbers of those that it leaves off by itself
    dropped: bool = False

    def __post_init__(self):
        self.numbers = {control["id"]: number for number, control in enumerate(self.controls)}
        for control in self.controls:  # stand-ins for the controllers of a keyboard, sixteen channels of them
            control["automatable"] &= CONTROLLER.fullmatch(control["name"]) is None

    @property
    def names(self):
        return [control["name"] for control in self.controls]

    def read_state(self):
        """The present setting. A plug-in that the next mix has just closed keeps the last one that is known."""
        try:
            self.state = b64encode(self.process.ask(PLUGIN_STATE, Message().key(self.key).data(b"")).data()).decode()
        except EngineError:
            if not self.dropped:
                raise
        return self.state

    def write_state(self, state):
        answer = self.process.ask(PLUGIN_STATE, Message().key(self.key).data(b64decode(state)))
        answer.data()
        self.latency = answer.whole()
        self.state = state

    def choose_program(self, number):
        self.process.ask(PLUGIN_PROGRAM, Message().key(self.key).whole(number))

    def turn(self, number, value=-1.0):
        """Move a control, or only ask for its position. Return where it stands now."""
        return self.process.ask(PLUGIN_PARAMETERS, Message().key(self.key).whole(1, number).real(value)).real()

    def control(self, number, value=None):
        """(id, name and value) as a project remembers a control."""
        control = self.controls[number]
        value = control["value"] if value is None else value
        return control["id"], PluginControl(name=control["name"] or f"Control {number + 1}", value=min(1, max(0, value)))

    def show_editor(self, opened=True):
        try:
            with self.process.long_request():
                self.process.ask(PLUGIN_EDITOR, Message().key(self.key).whole(opened), LOAD_TIMEOUT)
        except EngineError:
            if not self.dropped:
                raise


class PluginRack:
    """The running plug-ins of one engine session."""

    def __init__(self, samples, process, offline=False):
        self.samples, self.process, self.offline = samples, process, offline
        self.loaded = {}  # (place, plug-in, rate): Loaded
        self.used = set()
        self.may_start = True

    def begin(self):
        self.used = set()

    def load(self, spec, place, rate, instrument):
        slot = place, spec.plugin_id, rate
        self.used.add(slot)
        loaded = self.loaded.get(slot)
        if loaded is None:
            if not self.may_start:
                raise ValueError(f"{spec.name} is not loaded yet.")
            with self.process.long_request():
                loaded = self.loaded[slot] = self.start(spec, rate, instrument)
        elif spec.state and spec.state != loaded.state:
            loaded.write_state(spec.state)
        return loaded

    def start(self, spec, rate, instrument):
        path, uid = known(self.samples).get(spec.plugin_id, ("", ""))
        if path and PluginCatalog.of(self.samples).blocked(path):
            raise ValueError(f"{spec.name} is blocked. Allow it in Settings → Plug-in Manager or turn it off.")
        if not path or not Path(path).exists():
            raise ValueError(f"{spec.name} is not installed here. Choose it again in its slot or bypass it.")
        key = next(_numbers)
        _started[key] = spec.plugin_id
        info = json.loads(self.process.ask(PLUGIN_LOAD, Message().key(key).text(path).text(uid).real(rate)
                                           .whole(self.offline), LOAD_TIMEOUT).text())
        if info["instrument"] != instrument:
            self.process.ask(PLUGIN_DROP, Message().key(key))
            raise ValueError(f"{spec.name} is not {'an instrument' if instrument else 'an effect'}.")
        loaded = Loaded(key, info["latency"], instrument, self.process, controls=info["parameters"],
                        programs=info["programs"], sidechain=info["sidechain"],
                        midi=info.get("midi", False), outputs=distinct(info["outputs"][:MAX_OUTPUTS]),
                        spare=[number for number in info.get("spare", ()) if number < MAX_OUTPUTS])
        if spec.state:
            loaded.write_state(spec.state)
        elif spec.parameters:  # projects from before plug-ins kept their complete state
            wanted = {plain(name): value for name, value in spec.parameters.items()}
            pairs = [(index, wanted[plain(name)]) for index, name in enumerate(control["name"] for control in loaded.controls)
                     if plain(name) in wanted]
            message = Message().key(key).whole(len(pairs))
            for index, value in pairs:
                message.whole(index).real(value)
            self.process.ask(PLUGIN_PARAMETERS, message)
        return loaded

    def drop_unused(self):
        """Close what the last mix no longer contains. The sound that still runs keeps its own reference."""
        for slot in self.loaded.keys() - self.used:
            loaded = self.loaded.pop(slot)
            loaded.dropped = True
            self.process.ask(PLUGIN_DROP, Message().key(loaded.key))

    def find(self, spec, place, rate):
        return self.loaded.get((place, spec.plugin_id, rate))

    def close(self):
        self.used = set()
        if self.process.alive:
            self.drop_unused()
