"""Screensets: the number keys 1 to 9 recall window layouts. A layout is kept up to date while it is in use."""

import json

from services.storage import atomic_write

SWITCHES = ("library_toggle", "inspector_toggle", "browser_toggle", "automation_toggle")


class Screensets:
    screenset = 1

    @property
    def screenset_path(self):
        return self.window.workstation.root / "screensets.json"

    def load_screensets(self):
        try:
            layouts = json.loads(self.screenset_path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return layouts if isinstance(layouts, dict) else {}

    def layout_state(self):
        if (panel := self.current_panel()) is not None:
            self.panel_heights[panel] = self.bottom.height()
        return {"panel": panel, "heights": dict(self.panel_heights),
                "switches": {name: getattr(self, name).isChecked() for name in SWITCHES},
                "global_tracks": self.timeline.global_tracks, "scale": self.timeline.scale, "lane": self.timeline.lane}

    def recall_screenset(self, number):
        """Keep the present layout under its number and open another. An unused number starts with the present layout."""
        layouts = self.load_screensets()
        layouts[str(self.screenset)] = self.layout_state()
        layout = layouts.setdefault(str(number), layouts[str(self.screenset)])
        self.screenset = number
        try:
            atomic_write(self.screenset_path, json.dumps(layouts, indent=1).encode())
        except OSError as exc:
            self.window.fail(str(exc))
            return
        try:
            self.apply_layout(layout)
        except (KeyError, TypeError, ValueError, AttributeError):
            self.window.fail(f"Screenset {number} is damaged and was not opened.")
            return
        self.window.statusBar().showMessage(f"Screenset {number}")

    def apply_layout(self, layout):
        for name in SWITCHES:
            if getattr(self, name).isChecked() != layout["switches"][name]:
                getattr(self, name).click()
        self.panel_heights |= {name: int(height) for name, height in layout["heights"].items() if name in self.panels}
        self.show_panel(layout["panel"] if layout["panel"] in self.panels else None)
        self.timeline.global_tracks = bool(layout["global_tracks"])
        self.timeline.set_scale(float(layout["scale"]))
        self.timeline.set_lane(int(layout["lane"]))
        self.refresh()
