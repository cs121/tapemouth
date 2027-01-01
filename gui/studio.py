"""Studio menu of the Tracks workspace."""

from PySide6.QtWidgets import QMenu

from gui.arrangement_mixer import channel_level
from gui.flex_time import FlexTimeDialog, prepare_flex
from gui.loop_grid import LoopGrid
from gui.region_studio import PitchDialog, ScoreDialog, analyse, prepare_score
from gui.spatial_mixer import SpatialDialog
from gui.studio_dialogs import PlayersDialog, StackDialog, TimingDialog


class StudioController:
    def __init__(self, view):
        self.view = view

    def toggle_stack(self, key):
        view = self.view

        def toggle():
            bus = view.model.groups[key]
            bus.collapsed = not bus.collapsed
            if bus.collapsed and any(key in view.model.bus_path(view.model.tracks[i].group) for i, _ in view.selected_clips | {view.selection}
                                     if i >= 0):
                view.select(next(iter(view.timeline.shown_rows()), -1), -1)

        view.change(toggle, live=True)

    def stack_level(self, key):
        return float(max(channel_level(self.view.playback, ("bus", key))))

    def solo_stack(self, key, state):
        view = self.view

        def solo():
            for track in view.model.tracks:
                if key in view.model.bus_path(track.group):
                    track.solo = state

        view.change(solo, live=True)

    def stack_menu(self, key, position):
        view = self.view
        menu = QMenu(view)
        collapsed = view.model.groups[key].collapsed
        menu.addAction("Open Track Stack" if collapsed else "Close Track Stack", lambda: self.toggle_stack(key))
        menu.addAction("Rename…", lambda: view.rename_target(("bus", key)))
        menu.addAction("Edit Members…", lambda: self.open_studio(StackDialog, key))
        menu.addAction("Flatten Stack", lambda: view.change(lambda: self.dissolve_stack(key)))
        menu.exec(position)

    def dissolve_stack(self, key):
        model = self.view.model
        bus = model.groups[key]
        outer = bus.output_bus
        bus.stack, bus.collapsed, bus.output_bus = False, False, None
        for track in model.tracks:
            if track.group == key:
                track.group = outer
        for other in model.groups.values():
            if other.output_bus == key:
                other.output_bus = outer

    def gather_stacks(self):
        """Order the tracks so that those of a stack, with the stacks inside it, stand together."""
        tree = {}
        for row, track in enumerate(self.view.model.tracks):
            place = tree
            for key in self.view.timeline.stack_path(row):
                place = place.setdefault(key, {})
            place[row] = track

        def flat(place):
            for item in place.values():
                yield from flat(item) if isinstance(item, dict) else (item,)

        self.view.model.tracks = list(flat(tree))

    def create_stack(self):
        if self.view.model.tracks:
            self.open_studio(StackDialog)

    def fill_studio(self, menu):
        view = self.view
        clip = view.clip()
        menu.addAction("Tempo Track && Time Signatures…", lambda: self.edit_timing())
        menu.addAction("Session Players…", lambda: self.open_studio(PlayersDialog))
        menu.addAction("Live Loops…", lambda: self.open_studio(LoopGrid)).setEnabled(bool(view.model.tracks))
        menu.addAction("Track Stacks…", self.create_stack).setEnabled(bool(view.model.tracks))
        menu.addSeparator()
        menu.addAction("Flex Time…", self.flex_time).setEnabled(clip is not None and not clip.is_midi)
        menu.addAction("Flex Pitch…", self.flex_pitch).setEnabled(clip is not None and not clip.is_midi)
        menu.addAction("Score…", self.score).setEnabled(clip is not None and clip.is_midi)
        menu.addSeparator()
        menu.addAction("Spatial Audio · Atmos / ADM…", lambda: self.open_studio(SpatialDialog)).setEnabled(
            bool(view.model.tracks))

    def open_studio(self, dialog, *args):
        view = self.view
        if view.recording:
            return
        view.window.stop()
        editor = dialog(view, *args)
        editor.exec()
        editor.deleteLater()

    def edit_timing(self, beat=None):
        self.open_studio(TimingDialog, self.view.playhead_beat() if beat is None else beat)

    def flex_time(self):
        view = self.view
        if not view.recording and (clip := view.clip()) is not None and not clip.is_midi:
            view.window.stop()
            view.window.start("Detecting transients…", lambda: prepare_flex(view, clip),
                              lambda result: self.open_studio(FlexTimeDialog, result))

    def flex_pitch(self):
        view = self.view
        if not view.recording and (clip := view.clip()) is not None and not clip.is_midi:
            view.window.stop()
            view.window.start("Detecting pitches…", lambda: analyse(view, clip),
                              lambda result: self.open_studio(PitchDialog, result))

    def score(self):
        view = self.view
        if not view.recording and (clip := view.clip()) is not None and clip.is_midi:
            view.window.stop()
            view.window.start("Engraving score…", lambda: prepare_score(view.model, clip),
                              lambda result: self.open_studio(ScoreDialog, result))


Studio = StudioController
