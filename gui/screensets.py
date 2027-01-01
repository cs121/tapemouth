"""Screensets: the number keys 1 to 9 recall window layouts. A layout is kept up to date while it is in use."""

import json

from PySide6.QtWidgets import QApplication

from services.storage import atomic_write

SWITCHES = ("library_toggle", "inspector_toggle", "browser_toggle", "automation_toggle")


def clamp_to_screens(widget):
    """Ensure a floating/detached window lies inside a connected screen's available geometry."""
    screens = QApplication.screens()
    if not screens:
        return
    geo = widget.frameGeometry()
    for screen in screens:
        if screen.availableGeometry().intersects(geo):
            return
    avail = QApplication.primaryScreen().availableGeometry() if QApplication.primaryScreen() else screens[0].availableGeometry()
    w = min(widget.width(), avail.width())
    h = min(widget.height(), avail.height())
    x = max(avail.left(), min(widget.x(), avail.right() - w))
    y = max(avail.top(), min(widget.y(), avail.bottom() - h))
    widget.setGeometry(x, y, w, h)


class ScreensetController:
    def __init__(self, view):
        self.view = view
        self.screenset = 1

    @property
    def screenset_path(self):
        return self.view.window.workstation.root / "screensets.json"

    def load_screensets(self):
        try:
            layouts = json.loads(self.screenset_path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return layouts if isinstance(layouts, dict) else {}

    def layout_state(self):
        view = self.view
        if (panel := view.current_panel()) is not None:
            view.panel_heights[panel] = view.bottom.height()
        return {"panel": panel, "heights": dict(view.panel_heights),
                "switches": {name: getattr(view, name).isChecked() for name in SWITCHES},
                "global_tracks": view.timeline.global_tracks, "scale": view.timeline.scale, "lane": view.timeline.lane}

    def recall_screenset(self, number):
        """Keep the present layout under its number and open another. An unused number starts with the present layout."""
        view = self.view
        layouts = self.load_screensets()
        layouts[str(self.screenset)] = self.layout_state()
        layout = layouts.setdefault(str(number), layouts[str(self.screenset)])
        self.screenset = number
        try:
            atomic_write(self.screenset_path, json.dumps(layouts, indent=1).encode())
        except OSError as exc:
            view.window.fail(str(exc))
            return
        try:
            self.apply_layout(layout)
        except (KeyError, TypeError, ValueError, AttributeError):
            view.window.fail(f"Screenset {number} is damaged and was not opened.")
            return
        view.window.statusBar().showMessage(f"Screenset {number}")

    def apply_layout(self, layout):
        view = self.view
        for name in SWITCHES:
            if getattr(view, name).isChecked() != layout["switches"][name]:
                getattr(view, name).click()
        view.panel_heights |= {name: int(height) for name, height in layout["heights"].items() if name in view.panels}
        view.show_panel(layout["panel"] if layout["panel"] in view.panels else None)
        view.timeline.global_tracks = bool(layout["global_tracks"])
        view.timeline.set_scale(float(layout["scale"]))
        view.timeline.set_lane(int(layout["lane"]))
        view.refresh()


Screensets = ScreensetController
