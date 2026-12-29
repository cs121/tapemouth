"""Shared window chrome: panel header bars, segmented button groups and the LCD display."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from gui.icons import icon


def clear(widget):
    """Mark a pure layout container as transparent so it takes the colour of whatever it sits on."""
    widget.setProperty("clear", True)
    return widget


def discard(widget):
    """Remove a widget from its layout for good. It keeps its parent: an orphan could pop up as a window."""
    if (parent := widget.parentWidget()) is not None and parent.layout() is not None:
        parent.layout().removeWidget(widget)
    widget.hide()
    widget.deleteLater()


def bar_row(*widgets, spacing=6):
    """Transparent horizontal container for placing several controls in the control bar."""
    box = clear(QWidget())
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(spacing)
    for widget in widgets:
        row.addWidget(widget) if widget is not None else row.addSpacing(10)
    return box


def heading(text):
    """Small upper-case section caption used inside inspectors."""
    label = QLabel(text.upper())
    label.setProperty("heading", True)
    return label


def hint(text):
    label = QLabel(text)
    label.setProperty("hint", True)
    label.setWordWrap(True)
    return label


def caption(text):
    label = QLabel(text)
    label.setProperty("hint", True)
    return label


def menu_button(label, fill):
    """Flat menu title of an editor's local menu bar; `fill(menu)` runs each time it opens."""
    button = QToolButton()
    button.setText(f"{label}  ▾")
    button.setProperty("menu", True)
    button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    menu = QMenu(button)

    def show():
        menu.clear()
        fill(menu)

    menu.aboutToShow.connect(show)
    button.setMenu(menu)
    return button


def local_bar(*widgets, trailing=()):
    """Local menu bar at the top of the tracks area and each editor."""
    bar = panel_bar(None, *widgets, trailing=trailing)
    bar.setObjectName("LocalMenu")
    bar.layout().setContentsMargins(6, 3, 8, 3)
    return bar


def icon_button(name, tip, callback, *, checkable=False, object_name="IconToggle", color="#e3e3e5", active="#ffffff"):
    button = QPushButton()
    button.setIcon(icon(name, color, active=active))
    button.setObjectName(object_name)
    button.setCheckable(checkable)
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" (")[0])
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.clicked.connect(callback)
    return button


def tool_buttons(tools, choose):
    """Exclusive tool buttons; `choose` receives the tool name. The buttons are kept in `group.buttons`."""
    exclusive = QButtonGroup()
    exclusive.setExclusive(True)
    buttons = {}
    for name, tip in tools:
        button = icon_button(name, tip, lambda _=False, name=name: choose(name), checkable=True)
        exclusive.addButton(button)
        buttons[name] = button
    group = segmented(*buttons.values())
    group.buttons = buttons
    exclusive.setParent(group)
    buttons[tools[0][0]].setChecked(True)
    return group


def editor_tabs(view, current):
    """Switch between the MIDI editors, shown at the left of both local menu bars."""
    buttons = []
    for name, label in (("piano", "Piano Roll"), ("steps", "Steps")):
        button = QPushButton(label)
        button.setObjectName("ViewToggle")
        button.setCheckable(True)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setChecked(name == current)
        button.clicked.connect(lambda _=False, name=name, button=button: (
            button.setChecked(name == current), view.switch_midi_editor(name)))
        buttons.append(button)
    return segmented(*buttons)


def panel_bar(title=None, *widgets, trailing=()):
    """A thin header strip above a content area: title on the left, tools after it, `trailing` right-aligned."""
    bar = QFrame()
    bar.setObjectName("PanelBar")
    row = QHBoxLayout(bar)
    row.setContentsMargins(10, 4, 8, 4)
    row.setSpacing(6)
    if title:
        label = QLabel(title)
        label.setObjectName("PanelTitle")
        row.addWidget(label)
        row.addSpacing(8)
    for widget in widgets:
        row.addWidget(widget, widget.property("stretch") or 0) if widget is not None else row.addSpacing(10)
    row.addStretch()
    for widget in trailing:
        row.addWidget(widget) if widget is not None else row.addSpacing(10)
    return bar


def segmented(*buttons):
    """Glue buttons into one segmented control (rounded only at the outer ends)."""
    group = QWidget()
    group.setProperty("segmented", True)
    row = QHBoxLayout(group)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    for index, button in enumerate(buttons):
        button.setProperty("first", index == 0)
        button.setProperty("last", index == len(buttons) - 1)
        row.addWidget(button)
    group.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
    return group


def info_label():
    """Description in a local menu bar that gives way when the bar gets narrow."""
    label = caption("")
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    label.setProperty("stretch", 1)
    return label


def caption_label(text):
    label = QLabel(text)
    label.setObjectName("LcdCaption")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class Lcd(QFrame):
    """Dark display in the middle of the control bar; each cell is a big value over a small caption."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Lcd")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(8, 3, 8, 3)
        self.row.setSpacing(8)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def add(self, widget, caption, min_width=0):
        cell = clear(QWidget())
        column = QVBoxLayout(cell)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        widget.setProperty("lcd", True)
        if isinstance(widget, QLabel):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if min_width:
            widget.setMinimumWidth(min_width)
        column.addWidget(widget)
        column.addWidget(caption_label(caption))
        if self.row.count():
            divider = QFrame()
            divider.setObjectName("LcdDivider")
            divider.setFixedWidth(1)
            self.row.addWidget(divider)
        self.row.addWidget(cell)
        return widget

    def set_shown(self, widget, shown):
        """Show or hide a cell together with the divider before it."""
        cell = widget.parentWidget()
        cell.setVisible(shown)
        self.row.itemAt(self.row.indexOf(cell) - 1).widget().setVisible(shown)


class PageStack(QStackedWidget):
    """Stacked pages that take the size of the current page instead of the largest one."""

    def __init__(self, *pages):
        super().__init__()
        self.setProperty("clear", True)
        for page in pages:
            self.addWidget(page)
        self.currentChanged.connect(lambda _index: self.updateGeometry())

    def sizeHint(self):
        return self.currentWidget().sizeHint()

    def minimumSizeHint(self):
        return self.currentWidget().minimumSizeHint()
