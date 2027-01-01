"""Library: patches for instrument tracks and channel strip settings for audio tracks."""

from contextlib import suppress
import json
from pathlib import Path
from threading import Event

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPushButton, QVBoxLayout

from audio.patches import Patch
from audio.stream_cache import cache_for
from gui.chrome import caption
from gui.icons import icon
from gui.plugins import SettingsStore, channel_settings
from gui.sound_manager import SoundManager, offer_sounds
from gui.track_icons import CATEGORY_ICONS
from gui.worker import Worker
from services.project_pack import sample_keys
from services.sound_library import PACKS, SoundLibrary, available_patches, recordings
from services.storage import atomic_write

USER = "User"
MISSING = "missing"  # category of recorded instruments that can be downloaded


class Download:
    """An instrument on its way. The worker writes `share`, the panel shows it."""

    def __init__(self, pack):
        self.pack, self.share, self.cancelled = pack, None, Event()
        self.worker = Worker(lambda: SoundLibrary().install(pack, self.progress, self.cancelled.is_set))

    def progress(self, done, total):
        self.share = done / total

    def state(self):
        if self.cancelled.is_set():
            return "stopping…"
        if self.share is None:
            return "waiting…"
        return f"{self.share:.0%}" if self.share < 1 else "installing…"


class LibraryPanel(QFrame):
    downloads_changed = Signal()

    def __init__(self, view, root):
        super().__init__()
        self.setObjectName("SidePanel")
        self.view = view
        self.root = Path(root)
        self.instrument = None
        self.shown = None
        self.downloads = {}  # by the name of the pack
        self.batch = {}  # {name of a pack: megabytes} since the queue was last empty
        self.failed = {}  # {name of a pack: message}
        self.quiet = False  # downloads that continue after a restart report problems without a dialog
        self.closing = False
        self.manager = None
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.progress_clock = QTimer(self)
        self.progress_clock.setInterval(250)
        self.progress_clock.timeout.connect(self.show_progress)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        title = QLabel("Library")
        title.setObjectName("PanelTitle")
        layout.addWidget(title)
        self.track = caption("")
        layout.addWidget(self.track)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search Sounds")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill_entries)
        layout.addWidget(self.search)
        columns = QHBoxLayout()
        columns.setSpacing(0)
        self.categories, self.entries = QListWidget(), QListWidget()
        self.categories.setObjectName("LibraryCategories")
        self.categories.setIconSize(QSize(16, 16))
        self.categories.setWordWrap(True)
        self.categories.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.categories.setMinimumWidth(104)
        self.categories.currentRowChanged.connect(self.fill_entries)
        self.entries.itemClicked.connect(self.choose)
        self.entries.itemDoubleClicked.connect(self.create_track)
        self.entries.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.entries.customContextMenuRequested.connect(self.show_menu)
        self.entries.setToolTip("Click to load. Double-click a patch without an instrument track to create one.")
        columns.addWidget(self.categories, 4)
        columns.addWidget(self.entries, 6)
        layout.addLayout(columns, 1)
        buttons = QHBoxLayout()
        save, self.delete_button = QPushButton("Save…"), QPushButton("Delete")
        save.setToolTip("Save the selected channel strip as a user patch")
        save.clicked.connect(self.save)
        self.delete_button.clicked.connect(self.delete)
        buttons.addWidget(self.delete_button)
        buttons.addStretch()
        buttons.addWidget(save)
        layout.addLayout(buttons)
        self.more = QPushButton("Sound Library…")
        self.more.setIcon(icon("download"))
        self.more.setToolTip("Download several recorded instruments at once")
        self.more.clicked.connect(self.open_manager)
        layout.addWidget(self.more)

    def show_track(self, row, track):
        instrument = track is None or track.kind == "instrument"
        self.track.setText("No track selected" if track is None else f"Track {row + 1}: {track.name}")
        if instrument != self.instrument:
            self.instrument = instrument
            self.content = available_patches() if instrument else channel_settings()
            self.categories.clear()
            self.categories.addItems([*self.content, USER])
            for index in range(self.categories.count()):
                item = self.categories.item(index)
                item.setIcon(icon(CATEGORY_ICONS.get(item.text(), "library")))
            self.categories.setCurrentRow(0)
        current = track.instrument.patch if track is not None and track.instrument else None
        if current != self.shown:
            self.shown = current
            self.mark_current()

    def mark_current(self):
        for index in range(self.entries.count()):
            if self.entries.item(index).text() == self.shown:
                self.entries.setCurrentRow(index)
                return

    @property
    def folder(self):
        return self.root / ("patches" if self.instrument else "channel-settings")

    def user_names(self):
        return sorted((path.stem for path in self.folder.glob("*.json")), key=str.casefold)

    def names(self, category):
        if category == USER:
            return self.user_names()
        entries = self.content[category]
        return [entry[0].patch for entry in entries] if self.instrument else list(entries)

    def fill_entries(self):
        if self.instrument is None or self.categories.currentItem() is None:
            return
        needle = self.search.text().strip().casefold()
        categories = [*self.content, USER] if needle else [self.categories.currentItem().text()]
        self.entries.clear()
        for category in categories:
            for name in self.names(category):
                if needle in name.casefold():
                    self.entries.addItem(name)
                    self.entries.item(self.entries.count() - 1).setData(Qt.ItemDataRole.UserRole, category)
            if self.instrument:
                self.add_missing(needle, category)
        self.delete_button.setEnabled(USER in categories)
        self.mark_current()

    def add_missing(self, needle, category):
        library = SoundLibrary()
        for number, pack in enumerate(PACKS):
            if pack.category == category and needle in pack.name.casefold() and not library.installed(pack):
                self.entries.addItem(self.missing_text(pack))
                item = self.entries.item(self.entries.count() - 1)
                item.setData(Qt.ItemDataRole.UserRole, MISSING)
                item.setData(Qt.ItemDataRole.UserRole + 1, number)
                item.setForeground(self.palette().placeholderText())
                item.setIcon(icon("download"))
                item.setToolTip(f"Recorded instrument. Click to download, click again to stop.\n{pack.credit}")

    def missing_text(self, pack):
        running = self.downloads.get(pack.name)
        return f"{pack.name}  ·  {running.state() if running else f'{pack.megabytes} MB'}"

    def show_progress(self):
        for index in range(self.entries.count()):
            item = self.entries.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == MISSING:
                item.setText(self.missing_text(PACKS[item.data(Qt.ItemDataRole.UserRole + 1)]))
        done, share = self.progress()
        self.more.setText(f"Downloading {done + 1} of {len(self.batch)}  ·  {share:.0%}" if self.downloads else "Sound Library…")
        self.downloads_changed.emit()

    def progress(self):
        """(finished instruments, share of all megabytes) of the running downloads."""
        arrived = sum(megabytes * ((self.downloads[name].share or 0) if name in self.downloads else 1) for name, megabytes in self.batch.items())
        return sum(name not in self.downloads for name in self.batch), arrived / max(1, sum(self.batch.values()))

    # ------------------------------------------------------- all instruments at once
    @property
    def queue_file(self):
        """What is still to be downloaded. The file also tells that the first start is over."""
        return self.root / "sound-downloads.json"

    def remember(self):
        if not self.closing:
            with suppress(OSError):  # then the downloads end with this session
                atomic_write(self.queue_file, json.dumps([*self.downloads, *self.failed]).encode())

    def welcome(self):
        """Offer all recorded instruments on the first start, and later continue what was interrupted."""
        missing = [pack for pack in PACKS if not SoundLibrary().installed(pack)]
        try:
            waiting = json.loads(self.queue_file.read_text("utf-8"))
        except FileNotFoundError:
            self.remember()
            if missing and (answer := offer_sounds(self, missing)):
                self.start(missing) if answer == "all" else self.open_manager(missing)
        except (OSError, ValueError):  # damaged: nothing continues by itself
            self.remember()
        else:
            self.start([pack for pack in missing if pack.name in waiting], quiet=True)

    def open_manager(self, chosen=()):
        if self.manager is None:
            self.manager = SoundManager(self)
        self.manager.choose(chosen or ())
        self.manager.show()
        self.manager.raise_()

    def download(self, pack):
        """Fetch an instrument in the background, or offer to stop it."""
        if (running := self.downloads.get(pack.name)) is not None:
            answer = QMessageBox.question(self, "Download Sounds", (
                f"Stop downloading {pack.name}?\n\nFinished files are kept, so that it can continue later."))
            if answer == QMessageBox.StandardButton.Yes:
                running.cancelled.set()
                self.show_progress()
            return
        answer = QMessageBox.question(self, "Download Sounds", (
            f"Download {pack.name} ({pack.megabytes} MB) from\n{pack.page}?\n\n"
            f"When you first play it, its recordings are unpacked. That takes several times this space on the disk.\n\n{pack.credit}"),
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Ok:
            return
        self.start([pack])

    def start(self, packs, quiet=False):
        """Fetch instruments one after the other in the background."""
        packs = [pack for pack in packs if pack.name not in self.downloads]
        if not packs:
            return
        if not self.downloads:
            self.batch = {}
        self.quiet = quiet
        for pack in packs:
            self.fetch(pack)
        self.remember()
        self.progress_clock.start()
        self.show_progress()

    def fetch(self, pack):
        running = self.downloads[pack.name] = Download(pack)
        self.batch[pack.name] = pack.megabytes
        self.failed.pop(pack.name, None)
        running.worker.signals.result.connect(lambda _: self.downloaded(pack), Qt.ConnectionType.QueuedConnection)
        running.worker.signals.error.connect(lambda text: self.downloaded(pack, text), Qt.ConnectionType.QueuedConnection)
        self.pool.start(running.worker)

    def stop_all(self):
        """End every download. What was fetched stays, so that it can continue later."""
        for running in self.downloads.values():
            running.cancelled.set()
        self.failed.clear()
        self.show_progress()

    def downloaded(self, pack, error=None):
        running = self.downloads.pop(pack.name)
        stopped = running.cancelled.is_set()
        if stopped:
            self.batch.pop(pack.name, None)
        elif error is not None:
            self.failed[pack.name] = error
        self.remember()
        if not self.downloads:
            self.progress_clock.stop()
        if error is None and self.instrument:
            self.content = available_patches()
        self.fill_entries()
        self.show_progress()
        show = self.view.window.statusBar().showMessage
        show(f"{'Installed' if error is None else 'Stopped downloading' if stopped else 'Could not download'} {pack.name}")
        if self.failed and not self.downloads:
            name, reason = next(iter(self.failed.items()))
            text = f"{name}: {reason}"
            if len(self.failed) > 1:
                text = f"{len(self.failed)} instruments could not be downloaded. {text}"
            text += "\n\nSound Library… continues where it stopped."
            show(text.replace("\n\n", " ")) if self.quiet else self.view.window.fail(text)

    def downloaded_here(self, item):
        return bool(self.instrument) and item.data(Qt.ItemDataRole.UserRole) not in (USER, MISSING) and item.text() in SoundLibrary().names()

    def show_menu(self, position):
        item = self.entries.itemAt(position)
        if item is not None and self.downloaded_here(item):
            name, menu = item.text(), QMenu(self)
            menu.addAction("Delete Download…", lambda: self.delete_download(name))
            menu.exec(self.entries.viewport().mapToGlobal(position))

    def delete_download(self, name):
        library, cache = SoundLibrary(), cache_for(self.view.window.workstation.samples)
        try:
            if not recordings(library.load(name).instrument).isdisjoint(sample_keys(self.view.model)):
                self.view.window.fail(f"This project uses {name}. Choose another sound for its tracks first.")
                return
            size = sum(path.stat().st_size for path in library.files(name, cache))
            answer = QMessageBox.question(self, "Delete Download", (
                f"Delete {name} and free {size / 1e6:,.0f} MB?\n\nOther projects and your own patches that use it need it again. You can download it at any time."))
            if answer != QMessageBox.StandardButton.Yes:
                return
            library.remove(name, cache)
        except (OSError, ValueError) as exc:
            self.view.window.fail(str(exc))
        else:
            self.content = available_patches()
            self.fill_entries()
            self.view.window.statusBar().showMessage(f"Deleted {name}")

    def stop_downloads(self):
        """Before the window closes. The next start continues."""
        self.closing = True
        for running in self.downloads.values():
            running.cancelled.set()
        self.pool.waitForDone(10_000)

    def load(self, item):
        """Return (instrument or None, effects) for a list entry."""
        category, name = item.data(Qt.ItemDataRole.UserRole), item.text()
        if category == USER:
            data = (self.folder / f"{name}.json").read_bytes()
            if self.instrument:
                patch = Patch.model_validate_json(data)
                return patch.instrument, patch.effects
            return None, self.view.settings_store.load("channel-settings", name)
        if self.instrument:
            return next(entry for entry in self.content[category] if entry[0].patch == name)
        return None, self.content[category][name]

    def choose(self, item):
        if item.data(Qt.ItemDataRole.UserRole) == MISSING:
            self.download(PACKS[item.data(Qt.ItemDataRole.UserRole + 1)])
            return
        track = self.view.track()
        if track is None:
            return
        try:
            instrument, effects = self.load(item)
        except (OSError, ValueError) as exc:
            self.view.window.fail(str(exc))
            return
        if instrument is None:
            self.view.set_effects(("track", self.view.selection[0]), effects)
        else:
            self.view.load_patch(self.view.selection[0], instrument, effects)

    def create_track(self, item):
        if self.instrument and self.view.track() is None and item.data(Qt.ItemDataRole.UserRole) != MISSING:
            instrument, effects = self.load(item)
            self.view.add_instrument_track(instrument, effects)

    def save(self):
        track = self.view.track()
        if track is None:
            return
        name, ok = QInputDialog.getText(self, "Save Patch", "Name",
                                        text=track.instrument.patch if track.instrument else track.name)
        name = SettingsStore.file_name(name)
        if not ok:
            return
        try:
            if self.instrument:
                self.view.collect_plugin(track.plugin_instrument)
                patch = Patch(instrument=track.instrument.model_copy(update={"patch": name, "hosted": track.plugin_instrument}), effects=track.effects)
                atomic_write(self.folder / f"{name}.json", patch.model_dump_json(indent=2).encode())
            else:
                self.view.settings_store.save("channel-settings", name, track.effects)
        except OSError as exc:
            self.view.window.fail(str(exc))
        else:
            self.fill_entries()
            self.view.window.statusBar().showMessage(f"Saved patch {name}")

    def delete(self):
        item = self.entries.currentItem()
        if item is not None and item.data(Qt.ItemDataRole.UserRole) == USER:
            (self.folder / f"{item.text()}.json").unlink(missing_ok=True)
            self.fill_entries()
