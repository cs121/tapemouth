"""Key commands: one table that feeds the menus, the shortcuts and the Key Commands window."""

import json
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QKeySequenceEdit, QLabel, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from services.storage import atomic_write


@dataclass
class Command:
    name: str
    group: str
    label: str
    action: QAction
    default: str


class CommandTable:
    """Actions work in one workspace ("tracks", "designer") or in both (None)."""

    def __init__(self, window, path):
        self.window = window
        self.path = path
        self.commands = {}
        self.scopes = {}
        try:
            self.custom = {str(key): str(value) for key, value in json.loads(path.read_text("utf-8")).items()}
        except (OSError, ValueError, AttributeError):
            self.custom = {}

    def add(self, name, group, label, callback, keys="", scope=None, *, checkable=False):
        action = QAction(label, self.window)
        action.triggered.connect(lambda *_: self.window.command_allowed(name) and callback())
        action.setCheckable(checkable)
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.window.addAction(action)
        self.commands[name] = Command(name, group, label.replace("&", "").rstrip("…"), action, keys)
        self.scopes[name] = scope
        self.apply(name)
        return action

    def __getitem__(self, name):
        return self.commands[name].action

    def apply(self, name):
        keys = self.custom.get(name, self.commands[name].default)
        self.commands[name].action.setShortcuts([QKeySequence(key) for key in keys.split(" | ") if key])

    def keys(self, name):
        return self.custom.get(name, self.commands[name].default)

    def set_workspace(self, scope):
        for name, own in self.scopes.items():
            self.commands[name].action.setEnabled(own is None or own == scope)

    def conflict(self, name, sequence):
        """Another command of the same workspace that already uses the sequence."""
        for other in self.commands:
            scopes = {self.scopes[name], self.scopes[other]}
            if other != name and (len(scopes) == 1 or None in scopes) and sequence in self.keys(other).split(" | "):
                return other
        return None

    def assign(self, name, sequence):
        if sequence and (other := self.conflict(name, sequence)):
            rest = [key for key in self.keys(other).split(" | ") if key != sequence]
            self.custom[other] = " | ".join(rest)
            self.apply(other)
        if sequence == self.commands[name].default:
            self.custom.pop(name, None)
        else:
            self.custom[name] = sequence
        self.apply(name)
        self.save()

    def reset(self):
        self.custom.clear()
        for name in self.commands:
            self.apply(name)
        self.save()

    def save(self):
        atomic_write(self.path, json.dumps(self.custom, indent=2).encode())


class KeyCommandsWindow(QDialog):
    def __init__(self, parent, table):
        super().__init__(parent)
        self.table = table
        self.setWindowTitle("Key Commands")
        self.resize(560, 620)
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search commands or keys")
        self.search.textChanged.connect(self.filter)
        layout.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(("Command", "Key"))
        self.tree.setColumnWidth(0, 360)
        self.tree.currentItemChanged.connect(self.show_command)
        layout.addWidget(self.tree, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Key"))
        self.edit = QKeySequenceEdit()
        self.edit.setMaximumSequenceLength(1)
        row.addWidget(self.edit, 1)
        for text, callback in (("Assign", self.assign), ("Remove", lambda: self.assign(clear=True)),
                               ("Restore All Defaults", self.reset)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.status = QLabel("Ctrl corresponds to Command and Alt to Option in Logic Pro.")
        self.status.setProperty("hint", True)
        layout.addWidget(self.status)
        self.fill()

    def fill(self):
        current = self.command_name()
        self.tree.clear()
        groups = {}
        for name, command in self.table.commands.items():
            if command.group not in groups:
                groups[command.group] = QTreeWidgetItem(self.tree, (command.group, ""))
                groups[command.group].setExpanded(True)
            keys = "  ,  ".join(QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
                                for key in self.table.keys(name).split(" | ") if key)
            item = QTreeWidgetItem(groups[command.group], (command.label, keys))
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            if name == current:
                self.tree.setCurrentItem(item)
        self.filter()

    def filter(self):
        needle = self.search.text().strip().casefold()
        for index in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(index)
            visible = 0
            for row in range(group.childCount()):
                item = group.child(row)
                match = needle in f"{item.text(0)} {item.text(1)}".casefold()
                item.setHidden(not match)
                visible += match
            group.setHidden(not visible)

    def command_name(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None

    def show_command(self):
        if (name := self.command_name()) is not None:
            self.edit.setKeySequence(QKeySequence(self.table.keys(name).split(" | ")[0]))

    def assign(self, clear=False):
        name = self.command_name()
        if name is None:
            return
        sequence = "" if clear else self.edit.keySequence().toString()
        other = self.table.conflict(name, sequence) if sequence else None
        try:
            self.table.assign(name, sequence)
        except OSError as exc:
            self.status.setText(str(exc))
            return
        self.status.setText(f"Removed {sequence} from {self.table.commands[other].label}." if other else "Saved.")
        self.fill()

    def reset(self):
        self.table.reset()
        self.fill()
