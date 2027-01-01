"""Help inside the program: the manual, the command search and the tour."""

from copy import deepcopy
from functools import partial
import os
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QKeySequence, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTextBrowser,
    QVBoxLayout,
)

from app.config import APP_NAME, VERSION
from gui.lessons import DESIGNER, LESSONS, first_steps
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
    "ClipWaveformEditor": "audio-bearbeiten", "PluginManager": "plug-ins", "SoundManager": "instrumente", "BounceDialog": "speichern-und-exportieren",
    "ArrangementTimeline": "spuren-und-regionen", "WaveformView": "sound-designer", "SpectrumView": "sound-designer",
    "SpectrogramView": "sound-designer",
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
        self.window = window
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
        self.page.setOpenLinks(False)
        self.page.anchorClicked.connect(self.follow)
        self.page.document().setDefaultStyleSheet("td, th { padding: 4px 10px; }")
        self.page.document().setDocumentMargin(18)
        layout.addWidget(self.page, 3)
        self.open("erste-schritte")

    def open(self, key, heading=None):
        self.search.clear()
        self.list.setCurrentRow(list(self.chapters).index(key))
        block = self.page.document().begin()
        while heading and block.isValid():
            if block.blockFormat().headingLevel() and block.text() == heading:
                self.page.setTextCursor(QTextCursor(block))
                self.page.verticalScrollBar().setValue(round(self.page.document().documentLayout().blockBoundingRect(block).top()) - 12)
                break
            block = block.next()

    def follow(self, url):
        """`chapter:key/Heading` turns to a place in the manual, `lesson:Name` starts a lesson, anything else is a web page."""
        target = url.path(QUrl.ComponentFormattingOption.FullyDecoded)
        if url.scheme() == "chapter":
            self.open(*target.split("/", 1))
        elif url.scheme() == "lesson":
            self.window.start_tour(target)
            if self.window.tour is not None:
                self.close()
        else:
            QDesktopServices.openUrl(url)

    def show_chapter(self):
        if (item := self.list.currentItem()) is not None:
            self.page.setMarkdown(self.chapters[item.data(Qt.ItemDataRole.UserRole)][1])
            self.color_links()
            self.find_next()

    def color_links(self):
        """Markdown brings the dark blue of a white page."""
        look = QTextCharFormat()
        look.setForeground(QColor("#6cb2ff"))
        block = self.page.document().begin()
        while block.isValid():
            pieces = block.begin()
            while not pieces.atEnd():
                piece = pieces.fragment()
                if piece.charFormat().isAnchor():
                    cursor = QTextCursor(self.page.document())
                    cursor.setPosition(piece.position())
                    cursor.setPosition(piece.position() + piece.length(), QTextCursor.MoveMode.KeepAnchor)
                    cursor.mergeCharFormat(look)
                pieces += 1
            block = block.next()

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
        self._refs = []
        self.entries = self.collect(window, self._refs)
        self.chosen = None
        self.fill()

    @staticmethod
    def collect(window, keep=None):
        found, seen = [], set()

        def walk(menu, path):
            if keep is not None:
                keep.append(menu)
            menu.aboutToShow.emit()  # some menus are filled when they open
            actions = menu.actions()
            if keep is not None:
                keep.extend(actions)
            for action in actions:
                label = action.text().replace("&&", "\0").replace("&", "").replace("\0", "&")
                if action.menu() is not None:
                    walk(action.menu(), (*path, label))
                elif label and not action.isSeparator() and action not in seen:
                    seen.add(action)
                    found.append((label.rstrip("…"), "  ›  ".join(path), action))

        bar_actions = window.menuBar().actions()
        if keep is not None:
            keep.extend(bar_actions)
        for action in bar_actions:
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

    def __init__(self, window, steps):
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
        end = QPushButton("End")
        end.clicked.connect(self.finish)
        row = QHBoxLayout()
        row.addWidget(self.count, 1)
        row.addWidget(end)
        row.addWidget(self.next)
        for part in (self.title, self.text):
            layout.addWidget(part)
        layout.addLayout(row)
        view = window.arrangement
        self.steps = steps(view)
        self.step, self.before = -1, None
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.watch)
        window.installEventFilter(self)
        if steps is first_steps and view.model.tracks:
            self.step = 0
        self.advance()
        self.clock.start(200)
        self.show()

    def advance(self):
        self.step += 1
        if self.step >= len(self.steps):
            self.finish()
            return
        title, text, _, state = self.steps[self.step]
        self.before = deepcopy(state())
        self.title.setText(title)
        self.text.setText(text)
        self.count.setText(f"{self.step + 1} of {len(self.steps)}")
        self.next.setText("Done" if self.step == len(self.steps) - 1 else "Next")
        self.place()

    def watch(self):
        now = self.steps[self.step][3]()
        if now is True or (now is not False and now != self.before):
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
        opened = self.may_discard()
        if opened:
            self.replace_sound(self.default_sound(), arrangement=make())
            self.mark_saved(None)
            self.workspaces.setCurrentIndex(0)
            view = self.arrangement
            view.timeline.zoom_stack.clear()
            view.zoom_fit()
            view.timeline.setFocus()
            self.statusBar().showMessage(f"{name}. Press Space to play." if name in DEMOS else f"New project: {name}")
        return opened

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
        self.open_manual("sound-designer" if self.workspaces.currentIndex() == DESIGNER else "erste-schritte")

    def find_command(self):
        search = CommandSearch(self)
        search.move(self.mapToGlobal(QPoint((self.width() - search.width()) // 2, 90)))
        search.search.setFocus()
        search.exec()
        chosen = search.chosen
        search.deleteLater()
        if chosen is not None:
            chosen.trigger()

    def start_tour(self, lesson="First Steps"):
        steps, project = LESSONS[lesson]
        if project is not None and not self.open_starter(*project):
            return
        if self.tour is not None:
            self.tour.finish()
        self.workspaces.setCurrentIndex(0)
        self.tour = Tour(self, steps)

    def fill_lessons(self, menu):
        for name, (_, project) in LESSONS.items():
            action = menu.addAction(name, partial(self.start_tour, name))
            action.setStatusTip(f"Opens {project[0]} and waits until each step was done" if project else "Waits until each step was done")
        menu.addSeparator()
        menu.addAction("All Tutorials", partial(self.open_manual, "tutorials"))

    def report_problem(self):
        QDesktopServices.openUrl(QUrl(f"{PROJECT_PAGE}/issues"))

    def export_diagnostics(self):
        from services.diagnostics import export_diagnostics as write_diagnostics

        default_path = str(Path.home() / "tapemouth-diagnostics.zip")
        chosen, _ = QFileDialog.getSaveFileName(self, "Export Diagnostic Report", default_path, "ZIP Archive (*.zip)")
        if not chosen:
            return None
        arrangement = getattr(getattr(self, "arrangement", None), "model", None)
        extra = {}
        if arrangement is not None:
            extra["tracks"] = len(arrangement.tracks)
            extra["buses"] = len(arrangement.groups)
            extra["plugins"] = sum(
                (1 if t.plugin_instrument is not None else 0) + sum(1 for e in t.effects if e.plugin is not None)
                for t in arrangement.tracks
            )
        last_error = getattr(getattr(self, "arrangement", None), "last_engine_error", None)
        if last_error:
            extra["last_engine_error"] = str(last_error)
        try:
            out = write_diagnostics(chosen, self.workstation, getattr(self.preview, "settings", None), extra=extra)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"Could not export diagnostic report:\n{exc}")
            return None
        self.statusBar().showMessage(f"Diagnostic report saved to {out}")
        QMessageBox.information(self, APP_NAME, f"Diagnostic report exported locally to:\n{out}\n\nNo data was sent over the network.")
        return out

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
        self.fill_lessons(menu.addMenu("Lessons"))
        self.fill_starters(menu.addMenu("Demo Songs"), DEMOS)
        menu.addAction("Key Commands", partial(self.open_manual, KEYS_CHAPTER))
        menu.addSeparator()
        menu.addAction("Check for Updates…", self.check_updates)
        self.desktop_action = menu.addAction("", self.toggle_desktop_entry)
        menu.aboutToShow.connect(self.name_desktop_entry)
        self.name_desktop_entry()
        menu.addAction("Export Diagnostic Report…", self.export_diagnostics)
        menu.addAction("Report a Problem…", self.report_problem)
        version = menu.addAction(f"{APP_NAME} {VERSION}")
        version.setEnabled(False)

    def fill_template_menu(self, menu):
        self.fill_starters(menu, TEMPLATES)
