"""Help inside the program: the manual, the command search and the tour."""

from functools import partial
import os
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTextBrowser,
    QVBoxLayout, QWidget,
)

from app.config import APP_NAME, VERSION
from app.theme import COLORS
from gui.starters import DEMOS, TEMPLATES
from services import desktop_integration

HELP = Path(__file__).parent / "assets" / "help"
PROJECT_PAGE = "https://github.com/cs121/tapemouth"
KEYS_CHAPTER = "tastenbefehle"
# The chapter for a part of the window, by the class of the widget under the mouse.
CHAPTERS = {
    "StartPage": "erste-schritte", "RecordingPanel": "aufnahme", "LibraryPanel": "instrumente", "SmartControls": "instrumente",
    "InstrumentWindow": "instrumente", "LoopPage": "instrumente", "PianoRoll": "noten-und-midi", "StepSequencer": "noten-und-midi",
    "ArrangementMixer": "mixer-und-effekte", "ChannelStrip": "mixer-und-effekte", "PluginWindow": "mixer-und-effekte",
    "ClipWaveformEditor": "audio-bearbeiten", "PluginManager": "plug-ins", "BounceDialog": "speichern-und-exportieren",
    "ArrangementTimeline": "spuren-und-regionen",
}


def chapters():
    """{key: (title, Markdown)} in reading order."""
    found = {}
    for path in sorted(HELP.glob("*.md")):
        text = path.read_text("utf-8")
        found[path.stem.split("-", 1)[1]] = (text.splitlines()[0].lstrip("# "), text)
    return found


def key_text(table, name):
    return ", ".join(QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
                     for key in table.keys(name).split(" | ") if key)


def key_table(table):
    """The key commands as they are assigned now."""
    lines, groups = ["# Tastenbefehle", "", "**Edit → Key Commands…** (Alt+K) ändert die Belegung."], {}
    for name, command in table.commands.items():
        if keys := key_text(table, name):
            groups.setdefault(command.group, []).append(f"| {command.label} | {keys.replace('|', chr(92) + '|')} |")
    for group, rows in groups.items():
        lines += ["", f"## {group}", "", "| Befehl | Taste |", "| --- | --- |", *rows]
    return "\n".join(lines)


class Manual(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle(f"{APP_NAME} Manual")
        self.resize(980, 720)
        self.chapters = chapters() | {KEYS_CHAPTER: ("Tastenbefehle", key_table(window.commands))}
        layout = QHBoxLayout(self)
        side = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the manual")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.find_next)
        self.list = QListWidget()
        for key, (title, _) in self.chapters.items():
            item = QListWidgetItem(title, self.list)
            item.setData(Qt.ItemDataRole.UserRole, key)
        self.list.currentItemChanged.connect(self.show_chapter)
        side.addWidget(self.search)
        side.addWidget(self.list, 1)
        layout.addLayout(side, 1)
        self.page = QTextBrowser()
        self.page.setOpenExternalLinks(True)
        self.page.document().setDefaultStyleSheet("td, th { padding: 4px 10px; }")
        self.page.document().setDocumentMargin(18)
        layout.addWidget(self.page, 3)
        self.open("erste-schritte")

    def open(self, key):
        self.search.clear()
        self.list.setCurrentRow(list(self.chapters).index(key))

    def show_chapter(self):
        if (item := self.list.currentItem()) is not None:
            self.page.setMarkdown(self.chapters[item.data(Qt.ItemDataRole.UserRole)][1])
            self.find_next()

    def filter(self):
        needle, first = self.search.text().strip().casefold(), None
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setHidden(needle not in self.chapters[item.data(Qt.ItemDataRole.UserRole)][1].casefold())
            first = item if first is None and not item.isHidden() else first
        if first is not None and (self.list.currentItem() is None or self.list.currentItem().isHidden()):
            self.list.setCurrentItem(first)
        elif needle:
            self.page.moveCursor(self.page.textCursor().MoveOperation.Start)
            self.find_next()

    def find_next(self):
        needle = self.search.text().strip()
        if needle and not self.page.find(needle):
            self.page.moveCursor(self.page.textCursor().MoveOperation.Start)
            self.page.find(needle)


# -------------------------------------------------------------- command search
class CommandSearch(QDialog):
    """Every menu entry in one list. Typing narrows it, Return runs the first match."""

    def __init__(self, window):
        super().__init__(window, Qt.WindowType.Popup)
        self.resize(520, 380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a command")
        self.search.textChanged.connect(self.fill)
        self.search.returnPressed.connect(self.run)
        self.search.installEventFilter(self)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(self.run)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        self.entries = self.collect(window)
        self.chosen = None
        self.fill()

    @staticmethod
    def collect(window):
        found, seen = [], set()

        def walk(menu, path):
            menu.aboutToShow.emit()  # some menus are filled when they open
            for action in menu.actions():
                label = action.text().replace("&&", "\0").replace("&", "").replace("\0", "&")
                if action.menu() is not None:
                    walk(action.menu(), (*path, label))
                elif label and not action.isSeparator() and action not in seen:
                    seen.add(action)
                    found.append((label.rstrip("…"), "  ›  ".join(path), action))

        for action in window.menuBar().actions():
            walk(action.menu(), (action.text().replace("&", ""),))
        for command in window.commands.commands.values():  # a few commands have a key but no menu entry
            if command.action not in seen:
                found.append((command.label, command.group, command.action))
        return found

    def fill(self):
        words = self.search.text().casefold().split()
        matches = [entry for entry in self.entries if entry[2].isEnabled() and all(
            word in f"{entry[0]} {entry[1]}".casefold() for word in words)]
        if words:  # names that begin with the text first, then names that contain it, then matches of the menu path
            matches.sort(key=lambda entry: (not entry[0].casefold().startswith(words[0]), words[0] not in entry[0].casefold()))
        self.list.clear()
        for label, path, action in matches:
            keys = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            item = QListWidgetItem(f"{label}      {path}" + (f"      {keys}" if keys else ""), self.list)
            item.setData(Qt.ItemDataRole.UserRole, action)
        self.list.setCurrentRow(0)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if event.key() == Qt.Key.Key_Down else -1
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
            return True
        return False

    def run(self, *_):
        if (item := self.list.currentItem()) is not None:
            self.chosen = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


# ------------------------------------------------------------------------ tour
class Tour(QFrame):
    """A small card that waits until each step was done. The place it talks about gets a frame."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setObjectName("TourCard")
        self.setFixedWidth(340)
        self.frame = QFrame(window)
        self.frame.setObjectName("TourFrame")
        self.frame.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        self.title, self.text, self.count = QLabel(), QLabel(), QLabel()
        self.title.setObjectName("StartHeading")
        self.text.setWordWrap(True)
        self.count.setProperty("hint", True)
        self.next = QPushButton("Next")
        self.next.clicked.connect(self.advance)
        end = QPushButton("End Tour")
        end.clicked.connect(self.finish)
        row = QHBoxLayout()
        row.addWidget(self.count, 1)
        row.addWidget(end)
        row.addWidget(self.next)
        for part in (self.title, self.text):
            layout.addWidget(part)
        layout.addLayout(row)
        view = window.arrangement
        self.steps = (
            ("Open a song", "Click a demo song or a template on this page.",
             lambda: view.start_page, lambda: bool(view.model.tracks)),
            ("Listen", "Press Space to play and again to stop. A click in the lower part of the ruler moves the playhead.",
             lambda: view.play_button, lambda: view.playback is not None),
            ("Change a sound", "Click a track, then press Y for the Library. Every patch you click replaces the sound of the track.",
             lambda: view.library if view.library.isVisible() else view.library_toggle, self.sound_changed),
            ("Mix", "Press X for the mixer and move a fader. Empty slots add effects.",
             lambda: view.mixer if view.mixer.isVisible() else view.timeline, view.mixer.isVisible),
            ("Play yourself", "Select a track with an instrument and press Ctrl+K. The computer keyboard now plays it, and R records.",
             lambda: view.timeline, lambda: view.typing is not None and view.typing.isVisible()),
            ("Keep it", "Ctrl+S saves the project, Ctrl+B writes the finished song. Ctrl+Z takes back any step.\n\n"
             "F1 explains the area under the mouse, Ctrl+Shift+P finds every command.", lambda: None, lambda: False),
        )
        self.step, self.before = -1, None
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.watch)
        window.installEventFilter(self)
        if view.model.tracks:
            self.step = 0
        self.advance()
        self.clock.start(200)
        self.show()

    def instruments(self):
        return [track.instrument and track.instrument.patch for track in self.window.arrangement.model.tracks]

    def sound_changed(self):
        return self.instruments() != self.before

    def advance(self):
        self.step += 1
        if self.step >= len(self.steps):
            self.finish()
            return
        title, text, _, _ = self.steps[self.step]
        self.before = self.instruments()
        self.title.setText(title)
        self.text.setText(text)
        self.count.setText(f"{self.step + 1} of {len(self.steps)}")
        self.next.setText("Done" if self.step == len(self.steps) - 1 else "Next")
        self.place()

    def watch(self):
        if self.steps[self.step][3]():
            self.advance()
        else:
            self.place()

    def place(self):
        window = self.window
        self.adjustSize()
        self.move(window.width() - self.width() - 24, window.height() - self.height() - 48)
        target = self.steps[self.step][2]()
        self.frame.setVisible(target is not None and target.isVisible())
        if self.frame.isVisible():
            self.frame.setGeometry(QRect(target.mapTo(window, QPoint()), target.size()).adjusted(-3, -3, 3, 3))
            self.frame.raise_()
        self.raise_()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.place()
        return False

    def finish(self):
        self.clock.stop()
        self.window.removeEventFilter(self)
        self.window.tour = None
        self.frame.deleteLater()
        self.deleteLater()


# ---------------------------------------------------------------------- window
class Help:
    """Mixin of the main window."""

    tour = manual = None

    def open_starter(self, name, make):
        """Begin a new project with a template or a demo song."""
        if self.may_discard():
            self.replace_sound(self.default_sound(), arrangement=make())
            self.mark_saved(None)
            self.workspaces.setCurrentIndex(0)
            view = self.arrangement
            view.timeline.zoom_stack.clear()
            view.zoom_fit()
            view.timeline.setFocus()
            self.statusBar().showMessage(f"{name}. Press Space to play." if name in DEMOS else f"New project: {name}")

    def arrangement_tracks(self):
        self.arrangement.new_tracks()

    def fill_starters(self, menu, starters):
        for name, (*_, make) in starters.items():
            menu.addAction(name, partial(self.open_starter, name, make))

    def open_manual(self, chapter="erste-schritte"):
        if self.manual is not None:
            self.manual.close()
            self.manual.deleteLater()
        self.manual = Manual(self)
        self.manual.open(chapter)
        self.manual.show()

    def help_here(self):
        """The chapter about the part of the window below the mouse."""
        widget = QApplication.widgetAt(QCursor.pos())
        while widget is not None:
            for kind in type(widget).__mro__:
                if kind.__name__ in CHAPTERS:
                    return self.open_manual(CHAPTERS[kind.__name__])
            widget = widget.parentWidget()
        self.open_manual()

    def find_command(self):
        search = CommandSearch(self)
        search.move(self.mapToGlobal(QPoint((self.width() - search.width()) // 2, 90)))
        search.search.setFocus()
        search.exec()
        chosen = search.chosen
        search.deleteLater()
        if chosen is not None:
            chosen.trigger()

    def start_tour(self):
        if self.tour is None:
            self.workspaces.setCurrentIndex(0)
            self.tour = Tour(self)

    def report_problem(self):
        QDesktopServices.openUrl(QUrl(f"{PROJECT_PAGE}/issues"))

    def name_desktop_entry(self):
        place = "Start Menu" if os.name == "nt" else "Applications Menu"
        self.desktop_action.setText(f"Remove from {place}" if desktop_integration.installed() else f"Add to {place}")
        self.desktop_action.setStatusTip("Also opens project files by double-click. Only for this user, without administrator rights.")

    def toggle_desktop_entry(self):
        added = not desktop_integration.installed()
        self.start("Changing the desktop entry…", desktop_integration.install if added else desktop_integration.uninstall,
                   lambda _: self.statusBar().showMessage(
                       "Added. Project files now open by double-click." if added else "Removed. The program folder and your projects stay."))

    def check_updates(self):
        def show(found):
            if found is None:
                self.statusBar().showMessage(f"{APP_NAME} {VERSION} is the newest version.")
            elif QMessageBox.question(self, APP_NAME, f"Version {found[0]} is available. Open its page?") == QMessageBox.StandardButton.Yes:
                QDesktopServices.openUrl(QUrl(found[1]))

        self.start("Looking for a newer version…", desktop_integration.newer_version, show)

    def build_help_menu(self, bar):
        menu = bar.addMenu("&Help")
        for name in ("find_command", None, "manual", "help_here", "tour"):
            menu.addSeparator() if name is None else menu.addAction(self.commands[name])
        self.fill_starters(menu.addMenu("Demo Songs"), DEMOS)
        menu.addAction("Key Commands", partial(self.open_manual, KEYS_CHAPTER))
        menu.addSeparator()
        menu.addAction("Check for Updates…", self.check_updates)
        self.desktop_action = menu.addAction("", self.toggle_desktop_entry)
        menu.aboutToShow.connect(self.name_desktop_entry)
        self.name_desktop_entry()
        menu.addAction("Report a Problem…", self.report_problem)
        version = menu.addAction(f"{APP_NAME} {VERSION}")
        version.setEnabled(False)

    def fill_template_menu(self, menu):
        self.fill_starters(menu, TEMPLATES)
