"""The VST3 plug-ins of this computer. Each file is examined in a process of its own, so a broken one harms nothing."""

from hashlib import md5
import json
import os
from pathlib import Path
import sys
from threading import RLock

from audio.engine_process import PLUGIN_SCAN, ROOT, EngineError, EngineProcess, Message
from services.storage import atomic_write

SCAN_TIMEOUT = 60
SUFFIXES = (".vst3", ".component") if sys.platform == "darwin" else (".vst3",)


def instrument_folder():
    return (ROOT if getattr(sys, "frozen", False) else ROOT / "build" / "engine") / "VST3"


def shipped_id(name):
    """The id of a plug-in that comes with the program. It is the same on every computer, so that projects find it anywhere."""
    return md5(f"Tapemouth/{name}".encode(), usedforsecurity=False).hexdigest()


def shipped():
    """{id: path} of the plug-ins that come with the program. They need no scan and no registration."""
    return {shipped_id(path.stem): str(path) for path in instrument_folder().glob("*.vst3")}


def standard_folders():
    bundled = [instrument_folder()] if instrument_folder().is_dir() else []
    if sys.platform == "win32":
        folders = [Path(os.environ.get("CommonProgramFiles", "C:/Program Files/Common Files")) / "VST3"]
        if "LOCALAPPDATA" in os.environ:
            folders.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Common" / "VST3")
        return bundled + folders
    if sys.platform == "darwin":
        return bundled + [Path(root) / "Library/Audio/Plug-Ins/VST3" for root in (Path.home(), "/")]
    return bundled + [Path.home() / ".vst3", Path("/usr/lib/vst3"), Path("/usr/local/lib/vst3")]


def plugin_files(folder):
    """Every plug-in below a folder. A bundle is a folder itself and is not searched."""
    for root, folders, files in os.walk(folder):
        for name in [*folders, *files]:
            if name.lower().endswith(SUFFIXES):
                yield Path(root) / name
        folders[:] = [name for name in folders if not name.lower().endswith(SUFFIXES)]


def modified(path):
    """The time of the binary, because installers often leave the folder of a bundle as it is."""
    files = [path] if path.is_file() else [file for file in path.glob("Contents/*/*") if file.is_file()]
    return max((file.stat().st_mtime for file in files), default=path.stat().st_mtime)


def examine(process, path, timeout=SCAN_TIMEOUT):
    found = json.loads(process.ask(PLUGIN_SCAN, Message().text(path), timeout).text())
    if not found:
        raise ValueError(f"{path.name} contains no plug-in for this system.")
    return found


class PluginCatalog:
    """Stored next to the sample library: {path: {plugins, modified, problem, blocked}}."""

    _shared = {}

    @classmethod
    def of(cls, samples):
        folder = samples.directory.parent
        return cls._shared.setdefault(folder, cls(folder))

    def __init__(self, folder):
        self.file = Path(folder) / "plugin-catalog.json"
        self.lock = RLock()
        try:
            data = json.loads(self.file.read_text("utf-8"))
            self.entries, self.folders = dict(data["plugins"]), list(data["folders"])
        except (OSError, ValueError, KeyError, TypeError):
            self.entries, self.folders = {}, []

    def store(self):
        with self.lock:
            atomic_write(self.file, json.dumps({"folders": self.folders, "plugins": self.entries}, indent=2).encode())

    def add_folder(self, folder):
        if str(folder) not in self.folders:
            self.folders.append(str(folder))
            self.store()

    def blocked(self, path):
        return self.entries.get(str(path), {}).get("blocked", False)

    def block(self, path, blocked=True, problem=""):
        with self.lock:
            entry = self.entries.setdefault(str(path), {"plugins": [], "modified": 0})
            entry["blocked"], entry["problem"] = blocked, problem
            if not blocked and not entry["plugins"]:
                entry["modified"] = 0  # the next scan tries again
            self.store()

    def record(self, path, plugins):
        with self.lock:
            self.entries[str(path)] = {"plugins": plugins, "modified": modified(path), "problem": "",
                                       "blocked": self.blocked(path)}
            self.store()

    def usable(self, instruments):
        """[(path, plug-in)] that may be loaded, by name."""
        found = [(path, plugin) for path, entry in list(self.entries.items()) if not entry.get("blocked")
                 for plugin in entry["plugins"] if plugin["instrument"] == instruments and Path(path).exists()]
        return sorted(found, key=lambda item: item[1]["name"].casefold())

    # ------------------------------------------------------------------ scan
    def scan(self, progress=None, cancelled=lambda: False):
        """Examine new and changed files. One that crashes or hangs is blocked. Return the number examined."""
        files = list(dict.fromkeys(path for folder in [*standard_folders(), *map(Path, self.folders)]
                                   for path in plugin_files(folder)))
        with self.lock:
            for path in [path for path in self.entries if not Path(path).exists()]:
                del self.entries[path]
        wanted = [path for path in files if (entry := self.entries.get(str(path))) is None
                  or not entry.get("blocked") and entry["modified"] != modified(path)]
        process = None
        try:
            for number, path in enumerate(wanted):
                if cancelled():
                    break
                if progress is not None:
                    progress(number, len(wanted), path.stem)
                if process is None or not process.alive:
                    process = EngineProcess(quiet=True)
                self.examine_file(process, path)
        finally:
            if process is not None:
                process.close()
            self.store()
        return len(wanted)

    def examine_file(self, process, path):
        entry = {"plugins": [], "modified": modified(path), "blocked": False, "problem": ""}
        try:
            entry["plugins"] = examine(process, path)
        except EngineError as exc:
            if process.alive and "does not answer" not in str(exc):
                entry["problem"] = str(exc)
            else:
                entry["blocked"] = True
                entry["problem"] = "Did not respond" if process.alive else "Crashed during the scan"
                process.kill()
        except ValueError:
            entry["problem"] = "Not for this system"
        with self.lock:
            self.entries[str(path)] = entry
