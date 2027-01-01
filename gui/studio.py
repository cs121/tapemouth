"""Studio menu of the Tracks workspace."""

from PySide6.QtWidgets import QMenu

from gui.arrangement_mixer import channel_level
from gui.flex_time import FlexTimeDialog, prepare_flex
from gui.loop_grid import LoopGrid
from gui.region_studio import PitchDialog, ScoreDialog, analyse, prepare_score
from gui.spatial_mixer import SpatialDialog
from gui.studio_dialogs import PlayersDialog, StackDialog, TimingDialog


class Studio:
    def toggle_stack(self, key):
        def toggle():
            bus = self.model.groups[key]
            bus.collapsed = not bus.collapsed
            if bus.collapsed and any(key in self.model.bus_path(self.model.tracks[i].group) for i, _ in self.selected_clips | {self.selection}
                                     if i >= 0):
                self.select(next(iter(self.timeline.shown_rows()), -1), -1)
        self.change(toggle, live=True)

    def stack_level(self, key):
        return float(max(channel_level(self.playback, ("bus", key))))

    def solo_stack(self, key, state):
        def solo():
            for track in self.model.tracks:
                if key in self.model.bus_path(track.group):
                    track.solo = state
        self.change(solo, live=True)

    def stack_menu(self, key, position):
        menu = QMenu(self)
        collapsed = self.model.groups[key].collapsed
        menu.addAction("Open Track Stack" if collapsed else "Close Track Stack", lambda: self.toggle_stack(key))
        menu.addAction("Rename…", lambda: self.rename_target(("bus", key)))
        menu.addAction("Edit Members…", lambda: self.open_studio(StackDialog, key))
        menu.addAction("Flatten Stack", lambda: self.change(lambda: self.dissolve_stack(key)))
        menu.exec(position)

    def dissolve_stack(self, key):
        bus = self.model.groups[key]
        outer = bus.output
        bus.stack, bus.collapsed, bus.output = False, False, None
        for track in self.model.tracks:
            if track.group == key:
                track.group = outer
        for other in self.model.groups.values():
            if other.output == key:
                other.output = outer

    def gather_stacks(self):
        """Order the tracks so that those of a stack, with the stacks inside it, stand together."""
        tree = {}
        for row, track in enumerate(self.model.tracks):
            place = tree
            for key in self.timeline.stack_path(row):
                place = place.setdefault(key, {})
            place[row] = track

        def flat(place):
            for item in place.values():
                yield from flat(item) if isinstance(item, dict) else (item,)

        self.model.tracks = list(flat(tree))

    def create_stack(self):
        if self.model.tracks:
            self.open_studio(StackDialog)

    def fill_studio(self, menu):
        clip = self.clip()
        menu.addAction("Tempo Track && Time Signatures…", lambda: self.edit_timing())
        menu.addAction("Session Players…", lambda: self.open_studio(PlayersDialog))
        menu.addAction("Live Loops…", lambda: self.open_studio(LoopGrid)).setEnabled(bool(self.model.tracks))
        menu.addAction("Track Stacks…", self.create_stack).setEnabled(bool(self.model.tracks))
        menu.addSeparator()
        menu.addAction("Flex Time…", self.flex_time).setEnabled(clip is not None and not clip.is_midi)
        menu.addAction("Flex Pitch…", self.flex_pitch).setEnabled(clip is not None and not clip.is_midi)
        menu.addAction("Score…", self.score).setEnabled(clip is not None and clip.is_midi)
        menu.addSeparator()
        menu.addAction("Spatial Audio · Atmos / ADM…", lambda: self.open_studio(SpatialDialog)).setEnabled(
            bool(self.model.tracks))

    def open_studio(self, dialog, *args):
        if self.recording:
            return
        self.window.stop()
        editor = dialog(self, *args)
        editor.exec()
        editor.deleteLater()

    def edit_timing(self, beat=None):
        self.open_studio(TimingDialog, self.playhead_beat() if beat is None else beat)

    def flex_time(self):
        if not self.recording and (clip := self.clip()) is not None and not clip.is_midi:
            self.window.stop()
            self.window.start("Detecting transients…", lambda: prepare_flex(self, clip),
                              lambda result: self.open_studio(FlexTimeDialog, result))

    def flex_pitch(self):
        if not self.recording and (clip := self.clip()) is not None and not clip.is_midi:
            self.window.stop()
            self.window.start("Detecting pitches…", lambda: analyse(self, clip),
                              lambda result: self.open_studio(PitchDialog, result))

    def score(self):
        if not self.recording and (clip := self.clip()) is not None and clip.is_midi:
            self.window.stop()
            self.window.start("Engraving score…", lambda: prepare_score(self.model, clip),
                              lambda result: self.open_studio(ScoreDialog, result))
