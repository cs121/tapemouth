"""Sound Library: all recorded instruments with their sizes, to download many of them at once."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QProgressBar, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from app.config import APP_NAME
from gui.icons import icon
from gui.track_icons import CATEGORY_ICONS
from services.sound_library import CATEGORIES, PACKS, SoundLibrary, space


def amount(megabytes):
    return f"{megabytes / 1000:.1f} GB" if megabytes >= 1000 else f"{megabytes} MB"


def enough_room(packs):
    """Text about the free space and whether it is enough."""
    wanted, free = space(packs)
    text = f"{free / 1e9:,.0f} GB free"
    return (text, True) if free > wanted else (f"Not enough space: {wanted / 1e9:.1f} GB needed, {text}", False)


def offer_sounds(parent, packs):
    """Ask once on the first start. Returns "all", "choose" or None."""
    text, fits = enough_room(packs)
    box = QMessageBox(parent.window())
    box.setWindowTitle(APP_NAME)
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(f"Download all {len(packs)} recorded instruments?")
    box.setInformativeText(
        f"Pianos, strings, winds, guitars, drum kits and more: {amount(sum(pack.megabytes for pack in packs))} ({text}).\n\n"
        "They arrive in the background while you work, and continue after a restart. "
        "Playing them unpacks them, which takes up to 20 GB more. "
        "Tapemouth already has sounds of every kind without them.\n\n"
        "You find this again under Settings → Sound Library.")
    everything = box.addButton("Download All", QMessageBox.ButtonRole.AcceptRole)
    choose = box.addButton("Choose…", QMessageBox.ButtonRole.ActionRole)
    later = box.addButton("Not Now", QMessageBox.ButtonRole.RejectRole)
    everything.setEnabled(fits)
    box.setDefaultButton(everything if fits else choose)
    box.setEscapeButton(later)
    box.exec()
    return {everything: "all", choose: "choose"}.get(box.clickedButton())


class SoundManager(QDialog):
    """The library panel runs the downloads, so they go on when this window is closed."""

    def __init__(self, panel):
        super().__init__(panel.window())
        self.panel = panel
        self.setWindowTitle("Sound Library")
        self.resize(560, 620)
        layout = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Instrument", "Size", "Status"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 80), (2, 130)):
            self.tree.header().setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.tree.setColumnWidth(column, width)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        layout.addWidget(self.tree, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        layout.addWidget(self.progress)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.stop, self.install, close = QPushButton("Stop"), QPushButton(), QPushButton("Close")
        for button, action in ((self.stop, panel.stop_all), (self.install, self.download), (close, self.close)):
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, action=action: action())
        row.addWidget(self.stop)
        row.addStretch()
        row.addWidget(self.install)
        row.addWidget(close)
        layout.addLayout(row)

        self.groups, self.items = {}, {}
        for category in CATEGORIES:
            if packs := [pack for pack in PACKS if pack.category == category]:
                group = self.groups[category] = QTreeWidgetItem(self.tree, [category])
                group.setIcon(0, icon(CATEGORY_ICONS.get(category, "library")))
                for pack in packs:
                    item = self.items[pack.name] = QTreeWidgetItem(group, [pack.name, amount(pack.megabytes)])
                    item.setToolTip(0, f"{pack.credit}\n{pack.page}")
        self.tree.expandAll()
        self.tree.itemChanged.connect(self.toggled)
        panel.downloads_changed.connect(lambda: self.isVisible() and self.refresh())
        self.refresh()

    def choose(self, packs):
        names = {pack.name for pack in packs}
        self.refresh()
        for name, item in self.items.items():
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(0, Qt.CheckState.Checked if name in names else Qt.CheckState.Unchecked)

    def toggled(self, item, _column=0):
        """A category checks everything in it that can be downloaded."""
        if item in self.groups.values():
            self.tree.blockSignals(True)
            for index in range(item.childCount()):
                if item.child(index).flags() & Qt.ItemFlag.ItemIsUserCheckable:
                    item.child(index).setCheckState(0, item.checkState(0))
            self.tree.blockSignals(False)
        self.show_choice()

    def missing(self):
        """Packs that are neither installed nor on their way."""
        return [pack for pack in PACKS if self.items[pack.name].flags() & Qt.ItemFlag.ItemIsUserCheckable]

    def chosen(self):
        return [pack for pack in self.missing() if self.items[pack.name].checkState(0) == Qt.CheckState.Checked]

    def refresh(self):
        library, running = SoundLibrary(), self.panel.downloads
        self.tree.blockSignals(True)
        for pack in PACKS:
            item, state = self.items[pack.name], running.get(pack.name)
            installed = state is None and library.installed(pack)
            failure = self.panel.failed.get(pack.name, "")
            item.setText(2, state.state() if state else "Installed" if installed else "Failed" if failure else "")
            item.setToolTip(2, failure)
            if state or installed:
                item.setData(0, Qt.ItemDataRole.CheckStateRole, None)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            elif not item.flags() & Qt.ItemFlag.ItemIsUserCheckable or item.data(0, Qt.ItemDataRole.CheckStateRole) is None:
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Unchecked)
        for category, group in self.groups.items():
            packs = [pack for pack in PACKS if pack.category == category]
            done = sum(self.items[pack.name].text(2) == "Installed" for pack in packs)
            group.setText(1, amount(sum(pack.megabytes for pack in packs)))
            group.setText(2, f"{done} of {len(packs)} installed")
        self.tree.blockSignals(False)
        self.show_choice()

    def show_choice(self, *_):
        """One button: it takes the checked instruments, or all when none is checked."""
        packs, every = self.chosen(), self.missing()
        self.tree.blockSignals(True)
        for category, group in self.groups.items():
            free = sum(pack.category == category for pack in every)
            checked = sum(pack.category == category for pack in packs)
            group.setFlags(Qt.ItemFlag.ItemIsEnabled | (Qt.ItemFlag.ItemIsUserCheckable if free else Qt.ItemFlag.NoItemFlags))
            group.setData(0, Qt.ItemDataRole.CheckStateRole, None if not free else Qt.CheckState.Unchecked if not checked
                          else Qt.CheckState.Checked if checked == free else Qt.CheckState.PartiallyChecked)
        self.tree.blockSignals(False)
        wanted = packs or every
        text, fits = enough_room([*wanted, *(pack for pack in PACKS if pack.name in self.panel.downloads)])
        label = f"Download {len(packs)}" if packs else "Download All"
        self.install.setText(f"{label}  ·  {amount(sum(pack.megabytes for pack in wanted))}" if wanted
                             else "Downloading…" if self.panel.downloads else "Everything Installed")
        self.install.setEnabled(bool(wanted) and fits)
        busy = bool(self.panel.downloads)
        done, share = self.panel.progress()
        self.stop.setVisible(busy)
        self.progress.setVisible(busy)
        self.progress.setValue(round(100 * share))
        total = sum(self.panel.batch.values())
        self.status.setText(f"Downloading {done + 1} of {len(self.panel.batch)}  ·  {amount(round(share * total))} of {amount(total)}  ·  {text}"
                            if busy else text)

    def download(self):
        self.panel.start(self.chosen() or self.missing())
