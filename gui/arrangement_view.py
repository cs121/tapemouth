"""Tracks workspace: ties the timeline, the panels and the playback engine to the arrangement model."""

from functools import partial
from math import log
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QPoint, QSignalBlocker, QSize, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QInputDialog, QLabel, QMenu, QMessageBox, QPushButton, QSlider, QSplitter, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget,
)

from app.theme import COLORS
from audio.engine_playback import EnginePlayback, ProjectSound
from audio.engine_plugins import culprit
from audio.engine_process import EngineError, device_loss, last_crash, plugin_shortcuts
from audio.plugin_catalog import PluginCatalog
from audio.engine_session import render_arrangement, render_to_file
from audio.flex_time import warp_peaks
from audio.live_instrument import LiveInstrument
from audio.midi_file import read_midi, write_midi
from audio.samples.sample_loader import AUDIO_MIDI_FILTER
from audio.samples.waveform_edit import apply_sample_edits
from gui.arrangement_mixer import ArrangementMixer, channel_level
from gui.arrangement_timeline import TOOLS, ArrangementTimeline, clip_peaks
from gui.automation_writing import INSTRUMENT, AutomationWriting
from gui.bounce_dialog import FILE_FILTER, BounceDialog, write_audio
from gui.browser_panel import BrowserPanel
from gui.channel_editing import ChannelEditing, fill_color_menu
from gui.chord_track import ChordController
from gui.chrome import Lcd, bar_row, caption, icon_button, local_bar, menu_button, segmented
from gui.clip_waveform import ClipWaveformEditor
from gui.generator_clips import GeneratorClips
from gui.icons import icon, pixmap
from gui.inspector import TrackInspector, number
from gui.library_panel import LibraryPanel
from gui.list_editor import edit_model
from gui.loop_browser import LOOP, LoopController
from gui.live_render import LiveRender
from gui.mcu import McuController
from gui.meters import MeterWindow, TunerWindow
from gui.midi_learn import MidiLearnController, attach_midi_learn
from gui.midi_recording import MidiRecording
from gui.new_tracks import NewTracksDialog
from gui.piano_roll import PianoRoll
from gui.plugin_hosting import PluginHosting
from gui.plugins import SettingsStore
from gui.recording_panel import RecordingPanel
from gui.region_editing import RegionEditing
from gui.region_stretching import StretchController
from gui.sections import SectionController
from gui.screensets import ScreensetController, clamp_to_screens
from gui.smart_controls import SmartControls
from gui.start_page import StartPage
from gui.step_sequencer import StepSequencer
from gui.takes import TakeController
from gui.studio import StudioController
from gui.worker import Worker
from models.arrangement import (
    MAX_CLIPS, MAX_MARKERS, MAX_NOTES, MAX_START_BEAT, MAX_TRACKS, Arrangement, AudioClip, AudioTrack, Marker, MidiClip,
)
from models.chords import ChordMark
from services.midi_instruments import instruments_for
from services.storage import atomic_write

KEYS = tuple(f"{tonic} {mode}" for mode in ("major", "minor")
             for tonic in ("C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B"))
SIGNATURES = ((4, 4), (3, 4), (2, 4), (5, 4), (6, 4), (7, 4), (6, 8), (7, 8), (9, 8), (12, 8), (2, 2))
SNAPS = (("Off", "off"), ("Bar", "bar"), ("Beat", "beat"), ("1/8", "half"), ("1/8 Triplet", "triplet"),
         ("1/16", "quarter"), ("1/16 Triplet", "sixth"), ("1/32", "eighth"))
PANEL_HEIGHTS = {"mixer": 560, "piano": 340, "steps": 340, "waveform": 260, "smart": 270, "recording": 130}
EDITORS = ("piano", "steps", "waveform")


def range_frames(model, settings, bounds, frame_count):
    first, last = (min(frame_count, round(model.clock.seconds(beat) * settings.sample_rate)) for beat in bounds)
    if last <= first:
        raise ValueError("Select a range within the arrangement.")
    return first, last


class ArrangementView(RegionEditing, ChannelEditing, PluginHosting,
                      AutomationWriting, GeneratorClips, MidiRecording, QWidget):
    plugin_offset = QPoint(28, 28)
    stepped = Signal(object, int, int)  # a played key for step input, possibly from the MIDI thread
    midi_cc_received = Signal(int, int, float)  # a raw CC message from the MIDI driver thread
    midi_mcu_received = Signal(int, int, int)  # a raw MCU short message from the MIDI driver thread
    controller_turned = Signal(int, int)  # from the MIDI thread

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.model = Arrangement(hall_style="hall")
        self.playback = None
        self.meters = self.tuner = None
        self.start_beat = 0.0
        self.live_render = LiveRender(self, window.pool, window.statusBar().showMessage)
        self.project_sound = ProjectSound(window.workstation.samples, window.preview)
        self.live = LiveInstrument(window.workstation.samples, self.attach_sound)
        self.settings_store = SettingsStore(window.workstation.root / "plugin-settings")
        self.plugin_windows = []
        self.detached = {}
        self._tick_count = 0
        self.copied_effects = []
        self.mix_gesture = None
        self.taps = []
        self.init_automation()
        self.init_hosting()
        self.group_clutch = False
        self.low_latency_mode = False
        self.low_latency_samples = 240  # ~5 ms @ 48 kHz
        self.ripple_mode = "off"
        self.selection = (-1, -1)
        self.selected_clips = set()
        self.selected_tracks = set()
        self.clipboard, self.clipboard_curves = [], []
        self.midi_editor = "piano"
        self.screensets = ScreensetController(self)
        self.sections = SectionController(self)
        self.chords = ChordController(self)
        self.studio = StudioController(self)
        self.takes = TakeController(self)
        self.loops = LoopController(self)
        self.stretching = StretchController(self)
        self.midi_learn = MidiLearnController(self)
        self.midi_cc_received.connect(self.midi_learn.handle_cc)
        self.mcu = McuController(self)
        self.midi_mcu_received.connect(self.mcu.handle_message)
        self.init_midi()
        self.init_controllers()
        self.build()
        self.set_model(self.model)

    def sounding_model(self):
        model = super().sounding_model()
        if self.loops.audition_track is None:
            return model
        return model.model_copy(update={"tracks": [*model.tracks, self.loops.audition_track]})

    # ------------------------------------------------- controller forwarding
    @property
    def screenset(self):
        return self.screensets.screenset

    @screenset.setter
    def screenset(self, value):
        self.screensets.screenset = value

    @property
    def screenset_path(self):
        return self.screensets.screenset_path

    def load_screensets(self):
        return self.screensets.load_screensets()

    def layout_state(self):
        return self.screensets.layout_state()

    def recall_screenset(self, number):
        return self.screensets.recall_screenset(number)

    def apply_layout(self, layout):
        return self.screensets.apply_layout(layout)

    def edit_section(self, action):
        return self.sections.edit_section(action)

    def fill_chords(self, menu, beat):
        return self.chords.fill_chords(menu, beat)

    def store_chords(self, chords):
        return self.chords.store_chords(chords)

    def edit_chord(self, chord, beat):
        return self.chords.edit_chord(chord, beat)

    def move_chord(self, chord, beat):
        return self.chords.move_chord(chord, beat)

    def analyze_chords(self):
        return self.chords.analyze_chords()

    def toggle_stack(self, key):
        return self.studio.toggle_stack(key)

    def stack_level(self, key):
        return self.studio.stack_level(key)

    def solo_stack(self, key, state):
        return self.studio.solo_stack(key, state)

    def stack_menu(self, key, position):
        return self.studio.stack_menu(key, position)

    def dissolve_stack(self, key):
        return self.studio.dissolve_stack(key)

    def gather_stacks(self):
        return self.studio.gather_stacks()

    def create_stack(self):
        return self.studio.create_stack()

    def fill_studio(self, menu):
        return self.studio.fill_studio(menu)

    def open_studio(self, dialog, *args):
        return self.studio.open_studio(dialog, *args)

    def edit_timing(self, beat=None):
        return self.studio.edit_timing(beat)

    def flex_time(self):
        return self.studio.flex_time()

    def flex_pitch(self):
        return self.studio.flex_pitch()

    def score(self):
        return self.studio.score()

    def add_recording(self, row, passes):
        return self.takes.add_recording(row, passes)

    def add_recordings(self, recordings):
        return self.takes.add_recordings(recordings)

    def load_clip_peaks(self, clips):
        return self.takes.load_clip_peaks(clips)

    def take_range(self, row, clip):
        return self.takes.take_range(row, clip)

    def choose_take(self, row, index, take):
        return self.takes.choose_take(row, index, take)

    def toggle_take_lanes(self, row=None):
        return self.takes.toggle_take_lanes(row)

    def swipe_take(self, row, number, first, last):
        return self.takes.swipe_take(row, number, first, last)

    def merged(self, clips, chosen):
        return self.takes.merged(clips, chosen)

    def step_take(self, direction):
        return self.takes.step_take(direction)

    def flatten_takes(self):
        return self.takes.flatten_takes()

    def unpack_takes(self, row, index):
        return self.takes.unpack_takes(row, index)

    def fill_takes(self, menu, row, index):
        return self.takes.fill_takes(menu, row, index)

    @property
    def auditioned(self):
        return self.loops.auditioned

    @auditioned.setter
    def auditioned(self, value):
        self.loops.auditioned = value

    @property
    def audition_track(self):
        return self.loops.audition_track

    @audition_track.setter
    def audition_track(self, value):
        self.loops.audition_track = value

    def audition_loop(self, name):
        return self.loops.audition_loop(name)

    def loop_track(self, loop, model, beat=0):
        return self.loops.loop_track(loop, model, beat)

    def prepare_loop(self, loop, use, beat=0):
        return self.loops.prepare_loop(loop, use, beat)

    def end_audition(self):
        return self.loops.end_audition()

    def insert_loop(self, name, row, beat):
        return self.loops.insert_loop(name, row, beat)

    def keep_loop(self):
        return self.loops.keep_loop()

    def browse_loops(self):
        return self.loops.browse_loops()

    def stretch_region(self, row, index, beats):
        return self.stretching.stretch_region(row, index, beats)

    def place_of(self, clip, row, index):
        return self.stretching.place_of(clip, row, index)

    def restretch(self, factors, finish=lambda clip: clip, message="Stretching region…", update=None, joined=False):
        return self.stretching.restretch(factors, finish, message, update, joined)

    def set_algorithm(self, name):
        return self.stretching.set_algorithm(name)

    def separate_stems(self):
        return self.stretching.separate_stems()

    def lay_stems(self, clip, row, index, tracks):
        return self.stretching.lay_stems(clip, row, index, tracks)

    def follow_tempo(self, on=None):
        return self.stretching.follow_tempo(on)

    def check_tempo(self):
        return self.stretching.check_tempo()

    def fit_followers(self):
        return self.stretching.fit_followers()

    def region_beats_of(self, use):
        return self.stretching.region_beats_of(use)

    def tempo_from_region(self):
        return self.stretching.tempo_from_region()

    def region_to_tempo(self):
        return self.stretching.region_to_tempo()

    # ----------------------------------------------------------------- build
    def build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.build_transport()
        self.timeline = ArrangementTimeline(self)
        self.connect_timeline()
        self.start_page = StartPage(self.timeline, self.window)
        self.columns = QSplitter(Qt.Orientation.Horizontal)
        self.columns.setHandleWidth(1)
        self.columns.setChildrenCollapsible(False)
        self.library = LibraryPanel(self, self.window.workstation.root)
        self.library.setMinimumWidth(220)
        self.inspector = TrackInspector(self)
        self.browser = BrowserPanel(self)
        self.browser.setMinimumWidth(220)
        self.stack = QSplitter(Qt.Orientation.Vertical)
        self.stack.setHandleWidth(3)
        self.stack.setChildrenCollapsible(False)
        self.editing_surface = QWidget()
        surface = QVBoxLayout(self.editing_surface)
        surface.setContentsMargins(0, 0, 0, 0)
        surface.setSpacing(0)
        surface.addWidget(self.build_local_menu())
        surface.addWidget(self.timeline, 1)
        self.bottom = QStackedWidget()
        self.mixer = ArrangementMixer(self)
        self.piano = PianoRoll(self)
        self.steps = StepSequencer(self)
        self.waveform_editor = ClipWaveformEditor(self)
        self.smart = SmartControls(self)
        self.recording_panel = RecordingPanel(self)
        self.panels = {"mixer": self.mixer, "piano": self.piano, "steps": self.steps,
                       "waveform": self.waveform_editor, "smart": self.smart, "recording": self.recording_panel}
        self.panel_heights = dict(PANEL_HEIGHTS)
        for panel in self.panels.values():
            self.bottom.addWidget(panel)
        self.bottom.hide()
        self.stack.addWidget(self.editing_surface)
        self.stack.addWidget(self.bottom)
        self.stack.setStretchFactor(0, 1)
        self.stack.setStretchFactor(1, 0)
        for widget in (self.library, self.inspector, self.stack, self.browser):
            self.columns.addWidget(widget)
        self.columns.setStretchFactor(2, 1)
        self.columns.setSizes([250, 224, 900, 270])
        self.library.hide()
        self.browser.hide()
        outer.addWidget(self.columns)
        self.build_view_toggles()

    def connect_timeline(self):
        timeline = self.timeline
        for signal, slot in (
            (timeline.selected, self.select), (timeline.selection_toggled, self.toggle_selection),
            (timeline.moved, self.move_clip), (timeline.edited, self.edit_clip),
            (timeline.range_selected, self.select_range), (timeline.seeked, self.seek),
            (timeline.switched, self.toggle), (timeline.imported, partial(self.import_files, onto=True)),
            (timeline.automation_edited, self.edit_automation), (timeline.waveform_requested, self.open_waveform_at),
        ):
            signal.connect(slot)

    def build_transport(self):
        """Transport, LCD and mode buttons; the main window shows them in the centre of its control bar."""
        def push(name, tip, callback, *, color=COLORS["text"], active=None, object_name="Transport", checkable=False):
            control = icon_button(name, tip, callback, checkable=checkable, object_name=object_name, color=color,
                                  active=active or color)
            control.setIconSize(QSize(16, 16))
            return control

        self.rewind_button = push("back", "Rewind one bar (,)", lambda: self.step_bar(-1))
        self.forward_button = push("forward", "Forward one bar (.)", lambda: self.step_bar(1))
        self.stop_button = push("stop", "Stop. Press again to go to the beginning (0)", self.stop_or_rewind)
        self.play_button = push("play", "Play (Space)", self.play, color=COLORS["play"], object_name="TransportPlay")
        self.record_button = push("record", "Record on the selected or armed track (R)", self.record,
                                  color=COLORS["record"], active="#ffffff", object_name="RecordButton", checkable=True)
        self.loop_button = push("cycle", "Cycle (C). Drag in the upper ruler to set the range.", self.toggle_cycle,
                                active="#fff3c4", object_name="LoopToggle", checkable=True)
        attach_midi_learn(self.play_button, self, ("transport", "play"), "Transport · Play / Stop")
        attach_midi_learn(self.stop_button, self, ("transport", "stop"), "Transport · Stop")
        attach_midi_learn(self.record_button, self, ("transport", "record"), "Transport · Record")
        attach_midi_learn(self.loop_button, self, ("transport", "cycle"), "Transport · Cycle")
        self.metronome_button = push("metronome", "Metronome click (K)", self.toggle_metronome, active="#ffffff",
                                     object_name="MetronomeToggle", checkable=True)
        self.count_button = push("count_in", "Count-in before recording (Shift+K)", self.toggle_count_in,
                                 active="#ffffff", object_name="MetronomeToggle", checkable=True)
        self.solo_button = QPushButton("S")
        self.solo_button.setObjectName("SoloToggle")
        self.solo_button.setCheckable(True)
        self.solo_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.solo_button.setToolTip("Lit while a track is soloed. Click to clear all solos.")
        self.solo_button.clicked.connect(self.clear_solo)

        lcd = self.lcd = Lcd()
        self.position = lcd.add(QLabel(), "BAR  BEAT  DIV  TICK", 136)
        self.position_time = lcd.add(QLabel(), "TIME", 100)
        self.bpm = number(40, 300, 1, 1)
        self.bpm.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bpm.setToolTip("Tempo of the current section. Add changes in Studio → Tempo Track.")
        self.bpm.valueChanged.connect(partial(self.set_project_field, "bpm"))
        lcd.add(self.bpm, "TEMPO", 56)
        self.signature = self.lcd_menu(self.fill_signatures, "Time signature")
        lcd.add(self.signature, "SIGNATURE", 50)
        self.key = self.lcd_menu(self.fill_keys, "Key signature for the Piano Roll scale")
        lcd.add(self.key, "KEY", 54)
        self.transport_bar = bar_row(
            segmented(self.rewind_button, self.forward_button, self.stop_button, self.play_button, self.record_button,
                      self.loop_button), lcd, segmented(self.count_button, self.metronome_button), self.solo_button,
            spacing=8)

    @staticmethod
    def lcd_menu(fill, tip):
        control = QToolButton()
        control.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        control.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        control.setToolTip(tip)
        menu = QMenu(control)

        def show():
            menu.clear()
            fill(menu)

        menu.aboutToShow.connect(show)
        control.setMenu(menu)
        return control

    def fill_signatures(self, menu):
        for numerator, denominator in SIGNATURES:
            menu.addAction(f"{numerator}/{denominator}", partial(self.set_signature, numerator, denominator))

    def fill_keys(self, menu):
        for key in KEYS:
            menu.addAction(key, partial(self.set_project_field, "key", key))

    def set_signature(self, numerator, denominator):
        def update():
            points = self.model.meters
            active = [p for p in points if p.beat <= self.current_beat()]
            if active:
                points[len(active) - 1] = active[-1].model_copy(update={"numerator": numerator, "denominator": denominator})
            else:
                self.model.numerator, self.model.denominator = numerator, denominator
        self.change(update, live=True)

    def build_view_toggles(self):
        """Panel switches at both ends of the control bar."""
        def toggle(name, tip, callback):
            control = icon_button(name, tip, callback, checkable=True)
            control.setIconSize(QSize(16, 16))
            return control

        self.library_toggle = toggle("library", "Library (Y)", lambda on: self.show_side(self.library, on))
        self.inspector_toggle = toggle("inspector", "Inspector (I)", lambda on: self.show_side(self.inspector, on))
        self.inspector_toggle.setChecked(True)
        self.smart_toggle = toggle("controls", "Smart Controls (B)", lambda on: self.show_panel("smart" if on else None))
        self.mixer_toggle = toggle("mixer", "Mixer (X)", self.show_mixer)
        self.editor_toggle = toggle("editors", "Editors (E)", lambda on: self.open_editor() if on else self.show_panel())
        self.browser_toggle = toggle("browser", "Browser, lists and notes (O)", lambda on: self.show_side(self.browser, on))
        self.left_bar = segmented(self.library_toggle, self.inspector_toggle, self.smart_toggle, self.mixer_toggle,
                                  self.editor_toggle)
        self.master_volume = QSlider(Qt.Orientation.Horizontal)
        self.master_volume.setRange(-600, 60)
        self.master_volume.setFixedWidth(84)
        self.master_volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.master_volume.setToolTip("Master volume")
        token = self.master_volume
        token.sliderPressed.connect(partial(self.begin_mix_gesture, token))
        token.sliderReleased.connect(partial(self.end_mix_gesture, token))
        token.valueChanged.connect(lambda value: self.set_channel_value(("master", None), "gain_db", value / 10, token))
        attach_midi_learn(self.master_volume, self, ("channel", "master", None, "gain_db"), "Master Volume")
        self.view_bar = bar_row(self.master_volume, segmented(self.browser_toggle))

    def build_local_menu(self):
        """Local menu bar of the tracks area: menus, automation, tools, snap and zoom."""
        self.automation_toggle = icon_button("automation", "Show automation (A)", self.show_automation, checkable=True)
        self.tool_button, self.command_button = QToolButton(), QToolButton()
        for control, choose, tip in ((self.tool_button, self.choose_tool, "Left-click tool (T)"),
                                     (self.command_button, self.choose_command_tool, "Ctrl-click tool")):
            control.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            control.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            control.setToolTip(tip)
            menu = QMenu(control)
            for name, label, hint in TOOLS:
                action = menu.addAction(icon(name), label, partial(choose, name))
                action.setToolTip(hint)
            control.setMenu(menu)
        self.snap = QComboBox()
        for label, value in SNAPS:
            self.snap.addItem(label, value)
        self.snap.setToolTip("Snap moves and edits to this grid")
        self.snap.currentIndexChanged.connect(lambda _: self.set_project_field("snap", self.snap.currentData()))
        self.zoom_x, self.zoom_y = QSlider(Qt.Orientation.Horizontal), QSlider(Qt.Orientation.Horizontal)
        self.zoom_x.setRange(0, 1000)
        self.zoom_y.setRange(34, 240)

        def zoom_control(slider, name, tip):
            slider.setMinimumWidth(32)
            slider.setMaximumWidth(76)
            slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            slider.setToolTip(tip)
            slider.setAccessibleName(tip.split(" (")[0])
            label = QLabel()
            label.setFixedSize(16, 16)
            label.setPixmap(pixmap(name, size=16, ratio=self.devicePixelRatioF()))
            label.setToolTip(tip)
            group = bar_row(label, slider, spacing=2)
            group.setMaximumWidth(label.width() + 2 + slider.maximumWidth())
            return group

        vertical = zoom_control(self.zoom_y, "zoom_y", "Vertical zoom (Alt+wheel)")
        horizontal = zoom_control(self.zoom_x, "zoom_x", "Horizontal zoom (Ctrl+wheel)")
        self.zoom_x.valueChanged.connect(lambda value: self.timeline.set_scale(2 * 600 ** (value / 1000)))
        self.zoom_y.valueChanged.connect(lambda value: self.timeline.set_lane(value))
        self.catch_button = icon_button("catch", "Catch playhead: scroll along during playback", self.toggle_catch,
                                        checkable=True)
        self.catch_button.setChecked(True)
        self.add_button = icon_button("new_track", "New tracks (Ctrl+Alt+N)", self.new_tracks)
        self.choose_tool("pointer")
        self.choose_command_tool("marquee")
        self.show_zoom()
        bar = local_bar(
            self.add_button, menu_button("Edit", self.fill_edit), menu_button("Functions", self.fill_functions),
            menu_button("View", self.fill_view), menu_button("Studio", self.fill_studio), self.automation_toggle,
            segmented(self.tool_button, self.command_button),
            trailing=(self.catch_button, caption("Snap"), self.snap, vertical, horizontal))
        bar.setProperty("tracks", True)
        bar.layout().setSpacing(3)
        return bar

    def fit_control_bar(self, width):
        """Drop the least important displays in narrow windows, measured with the current font."""
        transport = self.transport_bar.layout()
        buttons = [transport.itemAt(index).widget() for index in range(transport.count())]
        parts = [self.window.workspace_bar, self.left_bar, self.browser_toggle.parentWidget(),
                 *(widget for widget in buttons if widget is not self.lcd),
                 self.position.parentWidget(), self.bpm.parentWidget()]
        # Spacing and margins of the control bar, the transport row and the display around these parts.
        room = width - sum(part.sizeHint().width() for part in parts) - 120
        for widget, show in ((self.signature, self.lcd.set_shown), (self.key, self.lcd.set_shown),
                             (self.master_volume, QWidget.setVisible), (self.position_time, self.lcd.set_shown)):
            own = widget if widget is self.master_volume else widget.parentWidget()
            room -= own.sizeHint().width() + 17
            show(widget, room >= 0)

    # ----------------------------------------------------------------- menus
    def add_commands(self, menu, names):
        for name in names:
            if name is None:
                menu.addSeparator()
            else:
                menu.addAction(self.window.commands[name])

    def fill_edit(self, menu):
        self.add_commands(menu, ("undo", "redo", None, "cut", "copy", "paste", "delete", None, "select_all",
                                 "select_following", "select_on_track"))

    def fill_functions(self, menu):
        self.add_commands(menu, ("split", "join", "repeat", "loop_region", "mute_region", None, "trim_start",
                                 "trim_end", "move_to_playhead", None, "crossfade", "normalize_gain", "strip_silence",
                                 "convert_loops", "bounce_in_place"))

    def fill_view(self, menu):
        self.add_commands(menu, ("global_tracks", "seconds_ruler", None, "zoom_fit", "colors"))
        menu.addSeparator()
        for name, label in (("mixer", "Mixer"), ("piano", "Piano Roll")):
            text = f"Dock {label}" if name in self.detached else f"Detach {label}…"
            menu.addAction(text, partial(self.toggle_detach_panel, name))

    def region_menu(self, row, index, beat, position):
        menu = QMenu(self)
        if index < 0:
            menu.addAction("Paste at Playhead", self.paste_clips).setEnabled(bool(self.clipboard))
            track = self.model.tracks[row] if 0 <= row < len(self.model.tracks) else None
            if track is not None and track.kind == "instrument":
                menu.addAction("Create Empty MIDI Region", lambda: self.draw_region(row, beat, None))
            else:
                menu.addAction("Import Audio File…", lambda: self.choose_files(beat))
                menu.addAction("Add from Sample Library…", self.choose_sample)
                menu.addAction("Add Current Sound Designer Sound", self.add_designer_sound)
            menu.addSeparator()
            self.add_commands(menu, ("new_tracks", "select_all"))
        else:
            clip = self.model.tracks[row].clips[index]
            menu.addAction("Rename…", self.ask_region_name)
            menu.addAction("Open Editor", lambda: self.open_waveform_at(row, index))
            menu.addSeparator()
            self.add_commands(menu, ("cut", "copy", "paste", "delete", None, "split", "join", "repeat", "loop_region",
                                     "mute_region", "convert_loops", None, "bounce_in_place", "keep_loop"))
            if clip.is_midi:
                menu.addAction("Score…", self.score)
                menu.addAction("Extend to Full Bars", self.fit_to_bars)
                menu.addAction("Export as MIDI File…", self.export_midi)
            else:
                self.add_commands(menu, ("crossfade", "normalize_gain", "strip_silence"))
                if clip.take_list:
                    self.fill_takes(menu, row, index)
                self.add_commands(menu, ("tempo_from_region", "region_to_tempo", "follow_tempo", "separate_stems"))
                menu.addAction("Flex Time…", self.flex_time)
                menu.addAction("Flex Pitch…", self.flex_pitch)
                menu.addAction("Region Effects…", self.edit_clip_effects)
                menu.addAction("Convert to Sampler Track", lambda: self.sampler_track(clip.sample_id, clip.name))
                if clip.generated and not clip.frozen:
                    menu.addAction("Open Generator", self.open_generator_clip)
            fill_color_menu(menu.addMenu("Color"), self.color_regions)
        menu.exec(position)

    def header_menu(self, row, position):
        menu = QMenu(self)
        self.add_commands(menu, ("new_tracks", "new_audio_track", "new_instrument_track"))
        if row >= 0:
            track = self.model.tracks[row]
            menu.addSeparator()
            self.add_commands(menu, ("duplicate_track", "delete_track", "hide_track", "flatten_track", None, "select_on_track"))
            menu.addAction("Edit Effect Chain…", lambda: self.edit_effects(row))
            menu.addAction("Export Track as Audio File…", self.export_track).setEnabled(bool(track.clips))
            if track.kind == "instrument":
                menu.addAction("Export Track as MIDI File…", self.export_midi)
            self.fill_alternatives(menu.addMenu("Track Alternatives"), row)
            self.fill_group_menu(menu.addMenu("Group"), row)
            self.fill_vca_menu(menu.addMenu("VCA"), row)
            fill_color_menu(menu.addMenu("Color"), lambda color: self.change(
                lambda: setattr(track, "color", color), live=True))
        menu.addSeparator()
        self.add_commands(menu, ("delete_unused_tracks",))
        menu.exec(position)

    def ruler_menu(self, beat, position):
        menu = QMenu(self)
        menu.addAction("Tempo Track && Time Signatures…", lambda: self.edit_timing(beat))
        menu.addAction("Create Marker", lambda: self.create_marker(beat))
        self.fill_chords(menu.addMenu("Chord Track"), beat)
        self.add_commands(menu, ("cycle", "cycle_selection", "autopunch"))
        self.add_commands(menu.addMenu("Section in Cycle Range"), ("repeat_section", "insert_silence", "cut_section"))
        menu.addAction("Clear Cycle Range", lambda: self.set_range(None))
        menu.addSeparator()
        self.add_commands(menu, ("global_tracks", "seconds_ruler"))
        menu.exec(position)

    def ask_region_name(self):
        name, ok = QInputDialog.getText(self, "Rename Region", "Name", text=self.clip().name)
        if ok:
            self.rename_region(name)

    # ----------------------------------------------------------------- model
    def set_model(self, model, keep_view=False):
        cached = self.timeline.peaks
        row, index = self.selection
        armed = self.recording_panel.armed_rows() if keep_view else []
        midi_row = self.midi_armed_row() if keep_view else None
        if not keep_view:
            self.stop()
            self.close_plugins()
        self.writing.clear()
        self.model = self.timeline.arrangement = model
        if self.recording_panel.armed is not None:
            if (armed and len(armed) == len(self.recording_panel.targets)
                    and all(i < len(model.tracks) and model.tracks[i].kind == "audio" for i in armed)):
                self.recording_panel.targets = tuple(model.tracks[i] for i in armed)
                self.recording_panel.armed = self.recording_panel.targets[0]
                self.recording_panel.show_routes()
            else:
                self.recording_panel.disarm()
        self.midi_armed = model.tracks[midi_row] if midi_row is not None and midi_row < len(model.tracks) else None
        self.timeline.marquee = None
        if not keep_view:
            self.timeline.cursor = 0
            self.timeline.time_range = None
            self.timeline.loop = self.timeline.punch = False
            self.timeline.punch_bounds = None
            self.timeline.lane_controls.clear()
            self.anchor_plugins()
            self.timeline.horizontalScrollBar().setValue(0)
            self.timeline.verticalScrollBar().setValue(0)
        self.timeline.peaks = {}
        for track in model.tracks:
            for clip in track.every_clip:
                if not clip.is_midi and clip.source_key not in self.timeline.peaks:
                    peaks = cached.get(clip.source_key)
                    self.timeline.peaks[clip.source_key] = self.load_peaks(clip) if peaks is None else peaks
        if keep_view and self.playback is not None:
            self.update_controls()
            self.update_playing_effects()
        row = max(0, min(row if keep_view else 0, len(model.tracks) - 1)) if model.tracks else -1
        chosen = keep_view and row == self.selection[0] and 0 <= index < len(model.tracks[row].clips)
        self.select(row, index if chosen else -1)

    def load_peaks(self, clip):
        samples = self.window.workstation.samples
        try:
            if clip.sample_edits:
                data, _ = samples.load_arrangement(clip.sample_id)
                peaks = clip_peaks(apply_sample_edits(data, clip.sample_edits))
            else:
                peaks = samples.arrangement_overview(clip.sample_id)[1]
            return warp_peaks(peaks, clip.flex_time, clip.duration)
        except (ValueError, OSError, RuntimeError):
            return None

    def track(self):
        row = self.selection[0]
        return self.model.tracks[row] if 0 <= row < len(self.model.tracks) else None

    def clip(self):
        track, index = self.track(), self.selection[1]
        return track.clips[index] if track is not None and 0 <= index < len(track.clips) else None

    def select(self, track, clip):
        self.selected_tracks = {track} if track >= 0 else set()
        self.set_selection((track, clip), {(track, clip)} if clip >= 0 else set())

    def select_tracks(self, rows, active=None):
        valid = {r for r in rows if 0 <= r < len(self.model.tracks)}
        self.selected_tracks = valid
        if active is None:
            active = min(valid) if valid else -1
        self.set_selection((active, -1), set())

    def show_performance_monitor(self):
        from gui.performance_monitor import PerformanceMonitor
        dlg = getattr(self, "_perf_dialog", None)
        if dlg is None:
            dlg = self._perf_dialog = PerformanceMonitor(self)
        dlg.refresh()
        dlg.show()
        clamp_to_screens(dlg)
        dlg.raise_()
        dlg.activateWindow()

    def set_selection(self, active, selected):
        self.selection = self.timeline.selection = active
        self.selected_clips = self.timeline.selected_clips = selected
        self.refresh()

    def change(self, action, live=False, rerender=False):
        """Apply an edit as one undo step. `live` edits only touch mixer values, everything else renders a new mix."""
        try:
            self.window.checkpoint()
        except ValueError as exc:
            self.refresh()
            self.window.fail(str(exc))
            return
        if self.waveform_editor.preview is not None:
            self.window.stop()
        action()
        self.update_controls()
        if not live or rerender:
            self.update_playing_effects()
            self.check_tempo()
        self.refresh()
        try:
            for track in self.model.tracks:
                track.check_rules()
            self.window.checkpoint()
        except ValueError as exc:  # such a project could be saved but never be opened again
            self.window.restore(self.window.history[-1])
            self.window.fail(f"The change was taken back: {exc}")

    def set_project_field(self, key, value):
        if key == "bpm" and (active := [p for p in self.model.tempos if p.beat <= self.current_beat()]):
            if active[-1].bpm != value:
                def update():
                    self.model.tempos[len(active) - 1] = active[-1].model_copy(update={"bpm": value})
                self.change(update)
            return
        if getattr(self.model, key) != value:
            self.change(lambda: setattr(self.model, key, value), live=key not in ("bpm", "reverb_time", "hall_style"))

    # --------------------------------------------------------------- refresh
    def refresh(self):
        model = self.model
        self.start_page.update_page()
        with QSignalBlocker(self.snap):
            self.snap.setCurrentIndex(self.snap.findData(model.snap))
        tonic, mode = model.key.split()
        self.key.setText(tonic + ("m" if mode == "minor" else "maj"))
        self.metronome_button.setChecked(model.metronome)
        self.count_button.setChecked(bool(model.count_in))
        self.loop_button.setChecked(self.timeline.loop)
        self.record_button.setChecked(self.recording)
        self.add_button.setEnabled(len(model.tracks) < MAX_TRACKS)
        self.show_live_instrument()
        self.library.show_track(self.selection[0], self.track())
        self.recording_panel.refresh()
        self.refresh_editor()
        self.show_channels()
        self.browser.refresh()
        self.timeline.refresh()
        self.update_position(self.current_beat())

    def show_channels(self):
        """Refresh everything that displays mixer or plug-in values."""
        model = self.model
        self.solo_button.setChecked(any(track.solo for track in model.tracks))
        if not self.master_volume.isSliderDown():
            with QSignalBlocker(self.master_volume):
                self.master_volume.setValue(round(model.master_db * 10))
        if not self.inspector.isHidden():
            self.inspector.refresh()
        panel = self.current_panel()
        if panel == "mixer":
            self.mixer.refresh(model, self.selection[0])
        elif panel == "smart":
            self.smart.show_track(self.selection[0], self.track())
        self.smart.follow(self.selection[0], self.track())
        self.refresh_plugins()
        self.timeline.redraw()

    def refresh_editor(self):
        """The open editor follows the selected region and switches between its MIDI and audio form."""
        panel = self.current_panel()
        if panel not in EDITORS:
            return
        clip = self.clip() if len(self.selected_clips) == 1 else None
        if clip is not None and clip.is_midi != (panel != "waveform"):
            panel = self.midi_editor if clip.is_midi else "waveform"
            self.show_panel(panel)
            return
        if panel == "waveform":
            if self.waveform_editor.preview is not None and clip is not self.waveform_editor.clip:
                self.window.stop()
            self.waveform_editor.set_clip(clip)
        else:
            self.panels[panel].set_region(self.selection if clip is not None else None, clip)

    def show_zoom(self):
        with QSignalBlocker(self.zoom_x), QSignalBlocker(self.zoom_y):
            self.zoom_x.setValue(round(1000 * log(self.timeline.scale / 2) / log(600)))
            self.zoom_y.setValue(self.timeline.lane)

    # ---------------------------------------------------------------- panels
    def _set_detach_button(self, name, detached):
        panel = self.panels.get(name)
        button = getattr(panel, "detach_button", None)
        if button is not None:
            button.setText("Dock" if detached else "Pop Out")
            button.setToolTip(f"Dock {name.title()} back into main window" if detached
                              else f"Detach {name.title()} into a separate window")

    def detach_panel(self, name):
        """Move Mixer or Piano Roll into its own top-level window for multi-monitor setups."""
        if name not in ("mixer", "piano") or name in self.detached:
            return
        panel = self.panels[name]
        was_current = self.current_panel() == name
        if was_current:
            self.panel_heights[name] = self.bottom.height()
            self.bottom.hide()
        self.bottom.removeWidget(panel)
        view = self

        class _DetachedWindow(QWidget):
            def __init__(self):
                super().__init__(None, Qt.WindowType.Window)
                self._docking = False

            def closeEvent(self, event):
                if not self._docking:
                    self._docking = True
                    view.dock_panel(name)
                event.accept()

        win = _DetachedWindow()
        title = "Mixer" if name == "mixer" else "Piano Roll"
        win.setWindowTitle(f"Tapemouth — {title}")
        win.setWindowIcon(self.window.windowIcon())
        layout = QVBoxLayout(win)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(panel)
        panel.show()
        win.resize(960, 560) if name == "mixer" else win.resize(900, 480)
        clamp_to_screens(win)
        self.detached[name] = win
        self._set_detach_button(name, True)
        if name == "mixer":
            self.show_channels()
        else:
            self.refresh_editor()
        win.show()
        win.raise_()
        win.activateWindow()

    def dock_panel(self, name):
        """Return a detached panel window back to the bottom stack of the main window."""
        win = self.detached.pop(name, None)
        if win is None:
            return
        panel = self.panels[name]
        if win.layout() is not None:
            win.layout().removeWidget(panel)
        self.bottom.addWidget(panel)
        win._docking = True
        win.close()
        win.deleteLater()
        self._set_detach_button(name, False)
        self.show_panel(name)

    def toggle_detach_panel(self, name):
        if name in self.detached:
            self.dock_panel(name)
        else:
            self.detach_panel(name)

    def close_detached(self):
        for name in tuple(self.detached):
            self.dock_panel(name)

    def current_panel(self):
        """Name of the open bottom panel or None."""
        if self.bottom.isHidden():
            return None
        current = self.bottom.currentWidget()
        return next((name for name, panel in self.panels.items() if panel is current), None)

    def show_panel(self, name=None):
        """Open one of the panels below the tracks, or close them with None."""
        if name is not None and name in self.detached:
            win = self.detached[name]
            win.show()
            win.raise_()
            win.activateWindow()
            if name == "mixer":
                self.show_channels()
            else:
                self.refresh_editor()
            for control, names in ((self.smart_toggle, ("smart",)), (self.mixer_toggle, ("mixer",)),
                                   (self.editor_toggle, EDITORS)):
                if name in names:
                    control.setChecked(True)
            return
        before = self.current_panel()
        if before is not None:
            self.panel_heights[before] = self.bottom.height()
        if before == "waveform" and name != "waveform":
            if self.waveform_editor.preview is not None:
                self.window.stop()
            self.waveform_editor.set_clip(None)
        if name is None:
            self.bottom.hide()
            self.timeline.setFocus()
        else:
            self.bottom.setCurrentWidget(self.panels[name])
            self.bottom.show()
            height = min(self.panel_heights[name], round(self.stack.height() * (0.7 if name == "mixer" else 0.64)))
            self.stack.setSizes([max(160, self.stack.height() - height), height])
            if name in ("piano", "steps"):
                self.midi_editor = name
            self.refresh_editor()
            self.show_channels()
            if name == "recording":
                self.recording_panel.refresh_devices()
            if self.current_panel() == "piano":  # an audio region has opened the waveform editor instead
                self.piano.canvas.setFocus()
        for control, names in ((self.smart_toggle, ("smart",)), (self.mixer_toggle, ("mixer",)),
                               (self.editor_toggle, EDITORS)):
            control.setChecked(name in names or any(n in self.detached for n in names))

    def toggle_panel(self, name):
        self.show_panel(None if self.current_panel() == name else name)

    def show_side(self, panel, visible):
        panel.setVisible(visible)
        self.refresh()

    def show_mixer(self, visible):
        self.show_panel("mixer" if visible else None)

    def show_recording(self, visible):
        self.show_panel("recording" if visible else None)

    def toggle_recording_panel(self):
        self.toggle_panel("recording")

    def close_recording_panel(self):
        if self.current_panel() == "recording" and not self.recording_panel.recording:
            self.recording_panel.disarm()
            self.show_panel()

    def open_editor(self, name=None):
        """Open the editor that fits the selected region. Without a region the track decides."""
        clip, track = self.clip(), self.track()
        midi = clip.is_midi if clip is not None else track is not None and track.kind == "instrument"
        if clip is None and track is not None and track.clips and not self.selected_clips:
            self.select(self.selection[0], 0)
        self.show_panel((name or self.midi_editor) if midi else "waveform")

    def switch_midi_editor(self, name):
        self.midi_editor = name
        self.open_editor(name)

    def toggle_editor(self, name=None):
        if self.current_panel() in ((name,) if name else EDITORS):
            self.show_panel()
        else:
            self.open_editor(name)

    def waveform_is_open(self):
        return self.current_panel() == "waveform"

    def open_waveform(self):
        if self.clip() is not None and len(self.selected_clips) == 1:
            self.open_editor()

    def close_waveform(self):
        if self.waveform_is_open():
            self.show_panel()

    def open_waveform_at(self, row, index):
        self.select(row, index)
        clip = self.clip()
        if clip.generated and not clip.frozen:
            self.open_generator_clip()
        else:
            self.open_editor()

    def show_automation(self, visible):
        self.timeline.automation = visible
        self.automation_toggle.setChecked(visible)
        self.timeline.redraw()

    def toggle_global_tracks(self):
        self.timeline.global_tracks = not self.timeline.global_tracks
        self.timeline.refresh()

    def toggle_seconds(self):
        self.timeline.seconds_ruler = not self.timeline.seconds_ruler
        self.timeline.redraw()

    def toggle_catch(self):
        self.timeline.catch = self.catch_button.isChecked()

    def choose_tool(self, name):
        self.timeline.tool = name
        self.timeline.marquee = None
        self.tool_button.setIcon(icon(name))
        self.timeline.redraw()

    def choose_command_tool(self, name):
        self.timeline.command_tool = name
        self.command_button.setIcon(icon(name))

    def tool_menu(self):
        """The tool menu opens at the mouse pointer, as with T in Logic."""
        self.tool_button.menu().exec(self.cursor().pos())

    def color_menu(self):
        menu = QMenu(self)
        fill_color_menu(menu, self.color_tracks)
        menu.exec(self.cursor().pos())

    def zoom(self, factor):
        self.timeline.set_scale(self.timeline.scale * factor)

    def zoom_tracks(self, change):
        self.timeline.set_lane(self.timeline.lane + change)

    def zoom_fit(self):
        """Zoom to the selection or the whole project; press again to return."""
        timeline = self.timeline
        if timeline.zoom_stack:
            scale, value = timeline.zoom_stack.pop()
            timeline.set_scale(scale)
            timeline.horizontalScrollBar().setValue(value)
            return
        regions = [clip for _, _, clip in self.selected_regions()] or [
            clip for track in self.model.tracks for clip in track.clips]
        if regions:
            timeline.zoom_stack.append((timeline.scale, timeline.horizontalScrollBar().value()))
            timeline.zoom_to(min(clip.beat for clip in regions),
                             max(clip.beat + self.model.region_beats(clip) for clip in regions))

    def reveal_selection(self):
        timeline = self.timeline
        timeline.update_scrollbars()
        y, scrollbar = timeline.y(self.selection[0]), timeline.verticalScrollBar()
        if y < timeline.ruler:
            scrollbar.setValue(scrollbar.value() + y - timeline.ruler)
        elif y + timeline.lane > timeline.viewport().height():
            scrollbar.setValue(scrollbar.value() + y + timeline.lane - timeline.viewport().height())

    # -------------------------------------------------------------- position
    def current_beat(self):
        playback = self.playback
        if playback is None:
            return self.timeline.cursor
        return max(0, playback.prepared.clock.beat(playback.transport_frame() / playback.prepared.rate))

    def playhead_beat(self):
        """Playhead position on the grid while playing, exact while stopped."""
        return self.timeline.cursor if self.playback is None else self.model.grid_beat(self.current_beat())

    def beat_text(self, beat):
        """Logic's position notation: bar, beat, sixteenth division and tick (240 per division)."""
        model = self.model
        clock = model.clock
        beat = round(beat * 960) / 960
        bar = clock.bar(beat)
        ticks = round((beat - clock.downbeat(bar)) * 960)
        beat_index, rest = divmod(ticks, 3840 // clock.meter(beat)[1])
        division, tick = divmod(rest, 240)
        return f"{bar + 1} {beat_index + 1} {division + 1} {tick + 1}"

    def update_position(self, beat):
        bar, count, division, tick = self.beat_text(beat).split()
        self.position.setText(f"{bar:>3} {count} {division} {tick:>3}")
        clock = self.model.clock
        if not self.bpm.hasFocus() or self.playback is None:
            with QSignalBlocker(self.bpm):
                self.bpm.setValue(clock.bpm_at(beat))
        n, d = clock.meter(beat)
        self.signature.setText(f"{n}/{d}")
        minutes, seconds = divmod(clock.seconds(beat), 60)
        self.position_time.setText(f"{int(minutes):02}:{seconds:06.3f}")

    def seek(self, beat):
        beat = max(0, beat)
        self.timeline.cursor = beat
        if self.playback is not None:
            if self.recording:
                return
            prepared = self.playback.prepared
            self.start_beat = beat
            self.playback.seek(round(prepared.clock.seconds(beat) * prepared.rate))
        self.timeline.refresh()
        self.update_position(beat)

    def ask_position(self):
        text, ok = QInputDialog.getText(self, "Go to Position", "Bar, beat, division, tick",
                                        text=self.beat_text(self.current_beat()))
        if not ok:
            return
        try:
            self.seek(self.parse_position(text))
            self.timeline.reveal_beat(self.timeline.cursor)
        except ValueError:
            self.window.fail("Enter a position such as 5 or 5 3 1.")

    def parse_position(self, text):
        """Inverse of `beat_text`; missing parts count from 1."""
        parts = [int(part) for part in text.replace(".", " ").split()]
        if not 1 <= len(parts) <= 4 or min(parts) < 1:
            raise ValueError("Invalid position")
        bar, beat, division, tick = (*parts, 1, 1, 1)[:4]
        first = self.model.clock.downbeat(bar - 1)
        return min(MAX_START_BEAT, first + (beat - 1) * 4 / self.model.clock.meter(first)[1]
                   + (division - 1) / 4 + (tick - 1) / 960)

    def tap_tempo(self):
        """Set the tempo from the average of the last taps; a pause of two seconds starts over."""
        now = monotonic()
        self.taps = [*(tap for tap in self.taps[-4:] if now - self.taps[-1] < 2), now]
        if len(self.taps) >= 3:
            interval = (self.taps[-1] - self.taps[0]) / (len(self.taps) - 1)
            self.set_project_field("bpm", float(round(max(40, min(300, 60 / interval)))))

    def step_bar(self, direction):
        clock, beat = self.model.clock, self.current_beat()
        number = clock.bar(beat)
        if direction > 0 or abs(beat - clock.downbeat(number)) < 1e-6:
            number += direction
        self.seek(clock.downbeat(max(0, number)))

    def rewind(self):
        self.seek(0)
        self.timeline.horizontalScrollBar().setValue(0)

    def stop_or_rewind(self):
        if self.recording:
            self.stop_recording()
        elif self.playback is not None or self.waveform_editor.preview is not None:
            self.window.stop()
        elif self.timeline.loop and self.timeline.cursor != self.timeline.time_range[0]:
            self.seek(self.timeline.time_range[0])
        else:
            self.rewind()

    # ----------------------------------------------------------------- cycle
    def set_range(self, bounds, loop=None):
        self.timeline.time_range = bounds
        self.timeline.loop = bounds is not None and (self.timeline.loop if loop is None else loop)
        self.show_cycle()

    def select_range(self, bounds):
        """A range drawn in the ruler switches the cycle on."""
        if self.playback is None and (self.timeline.time_range is None or bounds[0] != self.timeline.time_range[0]):
            self.timeline.cursor = bounds[0]
        self.set_range(bounds, True)

    def toggle_cycle(self):
        if self.timeline.time_range is None:
            self.timeline.time_range = 0.0, self.model.clock.downbeat(4)
        self.set_range(self.timeline.time_range, not self.timeline.loop)

    def toggle_autopunch(self):
        """While on, a recording keeps only what lies inside the punch range. It starts as the cycle range."""
        if self.timeline.punch_bounds is None:
            self.timeline.punch_bounds = self.timeline.time_range or (0.0, self.model.clock.downbeat(4))
        self.timeline.punch = not self.timeline.punch
        self.show_cycle()
        self.window.statusBar().showMessage("Autopunch on: recording keeps the marked range" if self.timeline.punch
                                            else "Autopunch off")

    def punch_range(self):
        return self.timeline.punch_bounds if self.timeline.punch else None

    def cycle_selection(self):
        if self.timeline.marquee is not None:
            self.select_range(self.timeline.marquee[:2])
        elif regions := self.selected_regions():
            self.select_range((min(clip.beat for _, _, clip in regions),
                               max(clip.beat + self.model.region_beats(clip) for _, _, clip in regions)))

    def show_cycle(self):
        timeline = self.timeline
        self.loop_button.setChecked(timeline.loop)
        if self.playback is not None and not self.recording:
            self.playback.set_cycle(self.cycle_frames(self.playback.prepared) if timeline.loop else None)
        timeline.refresh()
        self.update_position(self.current_beat())

    def cycle_frames(self, prepared):
        return tuple(round(prepared.clock.seconds(beat) * prepared.rate) for beat in self.timeline.time_range)

    # --------------------------------------------------------------- markers
    def create_marker(self, beat=None):
        if len(self.model.markers) >= MAX_MARKERS:
            self.window.fail(f"A project can hold up to {MAX_MARKERS} markers.")
            return
        beat = self.playhead_beat() if beat is None else beat
        name, ok = QInputDialog.getText(self, "Create Marker", "Name", text=f"Marker {len(self.model.markers) + 1}")
        if ok and name.strip():
            self.timeline.global_tracks = True
            self.change(lambda: self.model.markers.append(
                Marker(beat=beat, name=name.strip()[:60], color=len(self.model.markers) * 3 % 24)), live=True)

    def edit_marker(self, marker, beat):
        """Double-click in the marker lane: create, rename, or delete with an empty name."""
        if marker is None:
            self.create_marker(beat)
            return
        name, ok = QInputDialog.getText(self, "Rename Marker", "Name (empty deletes the marker)", text=marker.name)
        if ok:
            markers = self.model.markers
            index = next(number for number, other in enumerate(markers) if other is marker)
            replacement = [marker.model_copy(update={"name": name.strip()[:60]})] if name.strip() else []
            self.change(lambda: markers.__setitem__(slice(index, index + 1), replacement), live=True)

    def move_marker(self, marker, beat):
        if isinstance(marker, ChordMark):
            self.move_chord(marker, beat)
            return
        index = next(number for number, other in enumerate(self.model.markers) if other is marker)
        self.change(lambda: self.model.markers.__setitem__(index, marker.model_copy(update={"beat": beat})), live=True)

    def step_marker(self, direction):
        beat = self.current_beat()
        beats = sorted(marker.beat for marker in self.model.markers
                       if (marker.beat > beat + 0.01 if direction > 0 else marker.beat < beat - 0.3))
        if beats:
            self.seek(beats[0 if direction > 0 else -1])

    # ------------------------------------------------------------- new tracks
    def new_tracks(self):
        if not self.track_room():
            return
        dialog = NewTracksDialog(self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            tracks = dialog.tracks()
            if self.track_room(len(tracks)):
                self.insert_tracks(tracks)
        dialog.deleteLater()

    # ---------------------------------------------------------------- import
    def choose_files(self, beat=None):
        files, _ = QFileDialog.getOpenFileNames(self, "Import Audio or MIDI", filter=AUDIO_MIDI_FILTER)
        if files:
            self.import_files(files, self.selection[0], self.playhead_beat() if beat is None else beat)

    def import_files(self, paths, row, beat, onto=False):
        midi = [path for path in map(Path, paths) if path.suffix.lower() in (".mid", ".midi")]
        audio = [path for path in map(Path, paths) if path not in midi]
        for path in midi:
            self.import_midi(path, row if onto else -1, beat)
        if not audio:
            return

        def load():
            clips, position = [], self.model.aligned_beat(beat)
            for path in audio:
                if position > MAX_START_BEAT:
                    raise ValueError("The imported regions exceed the arrangement's start range.")
                sample_id = self.window.workstation.samples.import_arrangement_file(path)
                clip, peaks = self.load_clip(sample_id, path.stem, position)
                clips.append((clip, peaks))
                position = self.model.beat_after(clip)
            return clips

        self.import_clips(load, row, len(audio))

    def import_midi(self, path, row, beat):
        """Import a MIDI file. A single part goes to the target instrument track, otherwise each part gets its own
        with the instrument that fits it best."""
        try:
            song = read_midi(path.read_bytes())
        except (OSError, ValueError) as exc:
            self.window.fail(str(exc))
            return
        if not song.parts:
            self.window.fail("The MIDI file contains no notes.")
            return
        model, first_import = self.model, not self.model.duration
        beat = model.aligned_beat(beat)
        onto = (0 <= row < len(model.tracks) and model.tracks[row].kind == "instrument" and len(song.parts) == 1)
        if not onto and not self.track_room(len(song.parts)):
            return
        timing = model.model_copy()
        if first_import:
            song.apply_time(timing, beat)
        sounds = [] if onto else instruments_for(song.parts)
        names = [part.name or (path.stem if onto else sounds[number][0].patch) for number, part in enumerate(song.parts)]
        regions = []
        for name, part in zip(names, song.parts):
            end = max(note.start + note.length for note in part.notes)
            regions.append(MidiClip(name=name[:100], beat=beat, beats=timing.clock.ceil_bar(beat + end) - beat,
                                    notes=part.notes[:MAX_NOTES], **part.curves()))

        def add():
            if first_import:
                song.apply_time(model, beat)
                if model.tempos or model.meters:
                    self.timeline.global_tracks = True
            if onto:
                model.tracks[row].clips.append(regions[0])
                self.select(row, len(model.tracks[row].clips) - 1)
                return
            for (instrument, effects), region, part in zip(sounds, regions, song.parts):
                model.tracks.append(AudioTrack(name=region.name, kind="instrument", instrument=instrument,
                                               midi_channel=part.channel + 1, effects=effects, clips=[region]))
            self.select(len(model.tracks) - 1, 0)

        if onto and not self.room_for({row: 1}):
            return
        self.change(add)
        self.window.statusBar().showMessage(f"Imported {path.name}")

    def choose_sample(self):
        if selection := self.window.sample_selection(arrangement=True):
            self.insert_sample(*selection, self.selection[0], self.playhead_beat())

    def insert_sample(self, sample_id, name, row, beat):
        if sample_id.startswith(LOOP):
            self.insert_loop(sample_id.removeprefix(LOOP), row, beat)
            return
        self.import_clips(lambda: [self.load_clip(sample_id, name, beat)], row, 1)

    def preview_sample(self, sample_id):
        def play():
            data, rate = self.window.workstation.samples.load_arrangement(sample_id)
            return self.window.play_audio(data[:rate * 10], rate)

        self.window.stop()
        self.window.start("Opening sample preview…", play, lambda _: None)

    def load_clip(self, sample_id, name, beat):
        duration, peaks = self.window.workstation.samples.arrangement_overview(sample_id)
        return AudioClip(name=(name or "Audio")[:100], sample_id=sample_id, duration=duration, algorithm="auto",
                         beat=self.model.aligned_beat(beat)), peaks

    def import_clips(self, operation, row, count):
        tracks = self.model.tracks
        row = row if 0 <= row < len(tracks) and tracks[row].kind == "audio" else len(tracks)
        if row == MAX_TRACKS or (row == len(tracks) and count > MAX_CLIPS) or (
                row < len(tracks) and len(tracks[row].clips) + count > MAX_CLIPS):
            self.window.fail(f"Use up to {MAX_TRACKS} tracks and {MAX_CLIPS} regions per track.")
            return
        self.window.start("Importing audio…", operation, partial(self.add_imported, row))

    def add_imported(self, row, clips):
        def add():
            if row == len(self.model.tracks):
                self.model.tracks.append(AudioTrack(name=clips[0][0].name))
            track = self.model.tracks[row]
            for clip, peaks in clips:
                self.timeline.peaks[clip.source_key] = peaks
                track.clips.append(clip)
            self.select(row, len(track.clips) - 1)
            self.reveal_selection()
        self.change(add)

    # -------------------------------------------------------------- playback
    def play(self):
        self.start_playback(self.begin_playback)

    def start_playback(self, started, recording=False):
        """Render the mix in the background, open the output and call `started(playback)`."""
        self.window.stop()
        timeline, cursor = self.timeline, self.timeline.cursor
        cycle = timeline.time_range if timeline.loop and not (recording and timeline.punch) else None
        if cycle is not None and (recording or not cycle[0] <= cursor < cycle[1]):
            cursor = cycle[0]
        count_in = self.model.count_in if recording else 0

        def prepare(model, settings):
            settings = self.window.preview.arrangement_settings(settings)
            session = self.project_sound.sync(model, settings)
            clock = model.clock
            start = round(clock.seconds(cursor) * settings.sample_rate)
            bounds = tuple(round(clock.seconds(b) * settings.sample_rate) for b in cycle) if cycle else None
            before = clock.downbeat(clock.bar(cursor) - count_in) + cursor - clock.downbeat(clock.bar(cursor))
            endless = recording or model.metronome or start >= session.mix.frames
            playback = EnginePlayback(session, settings, start, cycle=bounds, endless=endless,
                                      preroll=round(clock.span(before, cursor) * settings.sample_rate),
                                      click=model.metronome or recording)
            self.window.preview.start_arrangement(playback)
            return playback

        def begin(playback):
            self.start_beat = cursor
            started(playback)

        self.run_render("Preparing mixer playback…", prepare, begin)

    def begin_playback(self, playback):
        self.playback = playback
        self.begin_capture(playback)
        self.play_button.setChecked(True)
        self.window.statusBar().showMessage("Cycling" if playback.loop else "Playing")

    def update_controls(self):
        """Send faders and effects to the engine, which is heard with the next device buffer."""
        if self.project_sound.active and not self.project_sound.update_controls(self.sounding_model()):
            self.update_playing_effects()
        if self.playback is not None:
            self.playback.set_metronome(self.model, self.recording)

    def update_playing_effects(self, draft=None):
        """Hand the changed project to the engine, whether it plays or only waits for live notes."""
        if not self.project_sound.active:
            return
        model = self.sounding_model().model_copy(deep=True)
        if draft is not None:
            row, clip_index, effects = draft
            track = model.tracks[row]
            target = track if clip_index is None else track.clips[clip_index]
            target.effects = [effect.model_copy(deep=True) for effect in effects]
        settings = self.project_sound.settings
        self.live_render.request(lambda cancelled: self.project_sound.sync(model, settings, cancelled), lambda _: None,
                                 urgent=True)

    def attach_sound(self):
        """Open the output for live notes and monitoring while the project is stopped."""
        if self.preparing_sound is not None:  # the window must not wait for it
            raise EngineError("The audio device and the plug-ins are not ready yet.")
        _, settings = self.window.current()
        return self.project_sound.attach(self.sounding_model(), settings)

    def prepare_sound(self, failed):
        """Do the same in the background. A driver takes a second to open, a large plug-in much longer to load."""
        if self.preparing_sound is not None:
            return
        _, settings = self.window.current()
        model = self.sounding_model().model_copy(deep=True)
        worker = self.preparing_sound = Worker(lambda: self.project_sound.attach(model, settings))

        def finish(message=None):
            self.preparing_sound = None
            if message is None:
                self.update_playing_effects()  # what was changed in the meantime
                self.sound(self.live.open)
            else:
                self.awaited = None
                failed(message)

        worker.signals.result.connect(lambda _: finish(), Qt.ConnectionType.QueuedConnection)
        worker.signals.error.connect(finish, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(worker)

    def tick(self):
        self._tick_count += 1
        heavy = (self._tick_count % 2) == 0
        for code in plugin_shortcuts():
            if code == 0:
                self.window.toggle_play()
            elif code == 1:
                self.record()
            elif code == 2:
                self.toggle_cycle()
            elif code == 3:
                self.window.undo()
            elif code == 4:
                self.window.redo()
            elif code == 5:
                self.window.save_project()
        if self.live.error:
            self.window.statusBar().showMessage(self.live.error)
            self.live.error = None
        if (loss := device_loss()) is not None:
            self.device_lost(loss)
        if (crash := last_crash()) is not None:
            self.engine_crashed(crash)
        playback = self.playback
        if heavy:
            self.follow_plugins()
            self.recording_panel.tick()
            self.waveform_editor.tick()
            for window in self.plugin_windows:
                window.follow_sound(playback)
        if playback is None:
            return
        self.window.preview.underruns = playback.underruns
        if playback.finished:
            alive = playback.session.process.alive
            self.window.stop()
            self.seek(self.start_beat)
            self.window.statusBar().showMessage("Playback finished" if alive else
                                                "The audio engine has stopped, perhaps because of a plug-in. Play starts it again.")
            return
        self.extend_automation()
        beat = self.current_beat()
        if heavy:
            for window in self.plugin_windows:
                window.follow_automation()
            if self.meters is not None and self.meters.isVisible():
                self.meters.follow(playback)
        self.timeline.show_playhead(beat, playback.levels)
        self.update_position(beat)
        self.show_levels()
        if self.piano.isVisible():
            self.piano.canvas.show_playhead(beat)
        if self.steps.isVisible():
            self.steps.show_playhead(beat)

    def engine_crashed(self, crash):
        """Name the plug-in that ended the engine, auto-bypass it cleanly, and offer to block it."""
        self.stop_recording()
        found = culprit(self.window.workstation.samples, crash)
        if found is None:
            self.window.statusBar().showMessage(
                "The audio engine has stopped, perhaps because of a plug-in. Play starts it again.")
            return
        key, path = found
        specs = [(target, slot, spec) for target, slot, spec, _ in self.hosted() if spec.plugin_id == key]
        name = specs[0][2].name if specs else Path(path).stem
        if specs:
            # Automatically bypass the crashing plug-in so the project stays playable without losing its state.
            self.change(lambda: self.turn_off(specs))
            self.update_playing_effects()
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(self, "Plug-in Crash", (
            f"{name} has crashed and was automatically bypassed (its settings were kept).\n\n"
            "Also block it in the Plug-in Manager? Settings → Plug-in Manager allows it again."),
            buttons.Yes | buttons.No, buttons.Yes)
        if answer == buttons.Yes:
            PluginCatalog.of(self.window.workstation.samples).block(path, problem="Crashed while playing")
        self.window.statusBar().showMessage(f"{name} bypassed after crash. Press Play to go on.")

    def turn_off(self, places):
        for target, slot, spec in places:
            if slot == INSTRUMENT:
                spec.enabled = False
            else:
                effects = list(self.effects_of(target))
                effects[slot] = effects[slot].model_copy(update={"enabled": False})
                self.store_effects(target, effects)

    def device_lost(self, reason):
        """Stop, but keep what was recorded. The next Play or Record opens the device again."""
        busy, recorded = self.playback is not None or self.recording, self.recording_panel.recording
        self.stop_recording()
        if not recorded and self.recording_panel.input is not None:
            self.recording_panel.disarm()
            self.refresh()
        advice = f"{reason} Check its connection and Settings → Audio, then press Play again."
        if busy:
            self.window.fail(f"{advice}\n\nThe recording up to this point is kept." if recorded else advice)
        else:
            self.window.statusBar().showMessage(advice)

    def toggle_meters(self):
        if self.meters is None:
            self.meters = MeterWindow(self.window)
        self.meters.setVisible(not self.meters.isVisible())

    def toggle_tuner(self):
        if self.tuner is None:
            self.tuner = TunerWindow(self.window, self.recording_panel.heard)
        self.tuner.setVisible(not self.tuner.isVisible())

    def show_levels(self):
        level_of = partial(channel_level, self.playback)
        if self.mixer.isVisible():
            self.mixer.set_levels(level_of)
        if self.inspector.isVisible():
            self.inspector.set_levels(level_of)

    def stop(self):
        self.audition_track = self.auditioned = None
        self.live_render.cancel()
        self.arpeggiator.clear()
        self.live.all_off()
        playback = self.playback
        wrote = bool(self.writing)
        self.finish_automation(everything=True)
        if playback is not None:
            self.timeline.cursor = self.start_beat if playback.finished else self.current_beat()
        take = self.take_midi()
        self.playback = None
        self.waveform_editor.stop()
        self.timeline.playhead = self.timeline.levels = self.timeline.recording_row = None
        self.piano.canvas.show_playhead(None)
        self.steps.show_playhead(None)
        level_of = partial(channel_level, None)
        self.mixer.set_levels(level_of)
        self.inspector.set_levels(level_of)
        self.timeline.redraw()
        self.update_position(self.timeline.cursor)
        if take is not None:
            self.store_midi_take(take)
        self.record_button.setChecked(self.recording)
        if playback is not None:
            self.show_channels()
            self.refresh_plugins()
        if wrote:
            self.window.checkpoint()

    def toggle_metronome(self):
        self.set_project_field("metronome", not self.model.metronome)

    def toggle_count_in(self):
        self.set_project_field("count_in", 0 if self.model.count_in else 1)

    def clear_solo(self):
        self.clear_switches("solo")
        self.solo_button.setChecked(False)

    # ------------------------------------------------------------- recording
    @property
    def recording(self):
        return self.recording_panel.recording or self.midi_take is not None

    def armed_row(self):
        row = self.recording_panel.armed_row() if self.recording_panel.armed is not None else None
        return self.midi_armed_row() if row is None else row

    def armed_rows(self):
        rows = self.recording_panel.armed_rows()
        midi = self.midi_armed_row()
        return rows or ([midi] if midi is not None else [])

    def toggle_arm(self, row):
        track, panel = self.model.tracks[row], self.recording_panel
        if self.recording:
            return
        self.select_track(row)
        if track.kind == "instrument":
            self.midi_armed = None if self.midi_armed is track else track
            panel.disarm()
        else:
            self.midi_armed = None
            same = row in panel.armed_rows()
            if panel.armed is not None:
                panel.disarm()
            if not same:
                if not panel.devices.count():
                    panel.refresh_devices()
                if panel.devices.count():
                    panel.toggle_arm()
                else:
                    self.window.fail("No audio input is available.")
        self.refresh()

    def record(self):
        """Record on the armed track, or arm and record the selected one."""
        if self.recording:
            self.stop_recording()
            return
        row = self.armed_row()
        if row is None:
            if self.track() is None:
                self.window.fail("Create a track to record on.")
                self.refresh()
                return
            row = self.selection[0]
            self.toggle_arm(row)
            if self.armed_row() != row:
                self.record_button.setChecked(False)
                return
        if (punch := self.punch_range()) is not None and self.timeline.cursor >= punch[1]:
            self.window.fail("The playhead is behind the punch range.")
            self.record_button.setChecked(False)
            return
        begin = self.begin_midi_take if self.model.tracks[row].kind == "instrument" else self.begin_audio_take

        if self.model.tracks[row].kind == "audio" and not self.recording_panel.ensure_input():
            self.record_button.setChecked(False)
            return

        def started(playback):
            self.begin_playback(playback)
            begin(row, playback)
            if self.recording:
                self.timeline.recording_row = row
                self.timeline.recording_start = max(self.start_beat, (self.punch_range() or (0, 0))[0])
            self.refresh()
            if not self.recording:
                self.window.stop()
            else:
                name = self.recording_panel.target_name() if self.recording_panel.armed else self.model.tracks[row].name
                self.window.statusBar().showMessage(f"Recording on {name}")

        self.start_playback(started, recording=True)

    def begin_audio_take(self, row, playback):
        self.recording_panel.toggle_take(playback)

    def stop_recording(self):
        if self.recording_panel.recording:
            self.recording_panel.finish()
        self.window.stop()

    def set_recording_lock(self, locked):
        """While audio is recorded only the transport stays available."""
        for widget in (self.editing_surface, self.library, self.inspector, self.browser, self.window.menuBar(),
                       self.window.workspaces.tabBar(), self.rewind_button, self.forward_button, self.loop_button,
                       self.window.workspace_bar, self.left_bar, self.view_bar, self.bpm, self.signature):
            widget.setEnabled(not locked)

    # ---------------------------------------------------------------- export
    def run_render(self, status, operation, finished):
        try:
            _, settings = self.window.current()
        except ValueError as exc:
            self.window.fail(str(exc))
            return
        self.collect_plugins()
        model = self.model.model_copy(deep=True)
        self.window.start(status, lambda: operation(model, settings), finished)

    def edit_export_settings(self):
        try:
            _, settings = self.window.current()
        except ValueError as exc:
            self.window.fail(str(exc))
            return
        updated = edit_model(self, settings, "Arrangement WAV settings", excluded=("godot", "metadata"))
        if updated is not None and updated != settings:
            self.change(lambda: self.window.set_export_settings(updated), live=True)

    def bounce(self):
        """Bounce dialog of the project (Ctrl+B)."""
        if not self.model.duration:
            self.window.fail("The project is empty.")
            return
        _, settings = self.window.current()
        track = self.track()
        dialog = BounceDialog(self, settings, self.timeline.time_range is not None, bool(track and track.clips))
        accepted = dialog.exec() == dialog.DialogCode.Accepted
        source, suffix = dialog.source.currentData(), dialog.format.currentData()
        bounds = self.timeline.time_range if dialog.range.currentData() else None
        include_buses = dialog.include_buses.isChecked()
        result = dialog.result_settings()
        dialog.deleteLater()
        if not accepted:
            return
        name = Path(self.window.project_name()).stem
        if source == "stems":
            self.export_stems(suffix, bounds, result, include_buses=include_buses)
        elif source == "track":
            self.export(self.selection[0], f"{track.name}{suffix}", bounds, result)
        else:
            self.export(None, f"{name}{suffix}", bounds, result)

    def export_mix(self):
        if self.model.duration:
            self.export(None, "Arrangement.wav")

    def export_track(self):
        track = self.track()
        if track is not None and track.clips:
            self.export(self.selection[0], f"Track {self.selection[0] + 1}.wav")

    def export_range(self):
        if self.timeline.time_range is not None and self.model.duration:
            self.export(None, "Range.wav", bounds=self.timeline.time_range)

    def render_part(self, model, settings, row, bounds):
        data = render_arrangement(model, self.window.workstation.samples, settings, row)
        if bounds is None:
            return data
        first, last = range_frames(model, settings, bounds, len(data))
        return data[first:last]

    def export(self, row, default, bounds=None, settings=None):
        default_suffix = Path(default).suffix.lower()
        chosen_filter = next((entry for entry in FILE_FILTER.split(";;") if f"*{default_suffix})" in entry), "")
        filename, _ = QFileDialog.getSaveFileName(self, "Bounce", default, FILE_FILTER, chosen_filter)
        if not filename:
            return
        path = Path(filename)
        if not path.suffix:
            path = path.with_suffix(Path(default).suffix)

        def write(model, current):
            chosen = settings or current
            render_to_file(model, self.window.workstation.samples, chosen, path, row, bounds=bounds)

        self.run_render("Bouncing…", write, lambda _: self.window.statusBar().showMessage(f"Exported {path}"))

    def export_stems(self, suffix, bounds, settings, *, include_buses=False):
        directory = QFileDialog.getExistingDirectory(self, "Folder for the track files")
        if not directory:
            return
        folder = Path(directory)

        def write(model, _):
            rows = [row for row, track in enumerate(model.tracks) if track.clips]
            for row in rows:
                name = SettingsStore.file_name(f"{row + 1:02} {model.tracks[row].name}")
                if include_buses:
                    soloed_tracks = [
                        t.model_copy(update={"solo": (i == row), "mute": False if i == row else True})
                        for i, t in enumerate(model.tracks)
                    ]
                    stem_model = model.model_copy(update={"tracks": soloed_tracks})
                    render_to_file(stem_model, self.window.workstation.samples, settings,
                                   folder / f"{name}{suffix}", None, bounds=bounds)
                else:
                    render_to_file(model, self.window.workstation.samples, settings,
                                   folder / f"{name}{suffix}", row, bounds=bounds)
            return len(rows)

        self.run_render("Exporting tracks…", write,
                        lambda count: self.window.statusBar().showMessage(f"Exported {count} tracks to {folder}"))

    def toggle_low_latency(self):
        self.low_latency_mode = not self.low_latency_mode
        limit = self.low_latency_samples if self.low_latency_mode else 0
        self.project_sound.low_latency_samples = limit
        self.update_playing_effects()
        self.window.statusBar().showMessage(
            "Low-Latency Monitoring on: high-latency inserts bypassed" if self.low_latency_mode
            else "Low-Latency Monitoring off"
        )

    def toggle_mono_master(self):
        self.change(lambda: setattr(self.model, "mono_master", not self.model.mono_master), live=True, rerender=True)
        self.window.statusBar().showMessage("Master Mono check on" if self.model.mono_master else "Master Stereo")

    def set_ripple_mode(self, mode):
        if mode in ("off", "track", "all"):
            self.ripple_mode = mode
            self.window.statusBar().showMessage(f"Ripple editing: {mode.title()}")

    def freeze_track(self, row=None):
        """Non-destructively freeze a track to audio so its instrument and inserts free CPU & RAM."""
        row = self.selection[0] if row is None else row
        if not 0 <= row < len(self.model.tracks):
            return
        track = self.model.tracks[row]
        if track.frozen:
            self.unfreeze_track(row)
            return
        if not track.clips:
            self.window.fail("Add regions to the track before freezing it.")
            return
        _, settings = self.window.current()
        samples = self.window.workstation.samples

        def render_freeze():
            from audio.engine_session import render_mix
            from tempfile import NamedTemporaryFile
            import soundfile as sf
            from pathlib import Path

            data = render_mix(self.model, samples, settings.model_copy(update={"tail_seconds": 1.0}), row)
            with NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            try:
                sf.write(tmp_path, data, settings.sample_rate, format="WAV", subtype="FLOAT")
                return samples.import_arrangement_file(tmp_path, f"{track.name} (Frozen)")
            finally:
                tmp_path.unlink(missing_ok=True)

        def done(sample_id):
            def apply():
                self.model.tracks[row].frozen = True
                self.model.tracks[row].frozen_sample_id = sample_id
            self.change(apply)
            self.window.statusBar().showMessage(f"Froze track '{track.name}'")

        self.window.start(f"Freezing {track.name}…", render_freeze, done)

    def unfreeze_track(self, row=None):
        row = self.selection[0] if row is None else row
        if not 0 <= row < len(self.model.tracks):
            return
        track = self.model.tracks[row]
        if not track.frozen:
            return

        def apply():
            self.model.tracks[row].frozen = False
            self.model.tracks[row].frozen_sample_id = None

        self.change(apply)
        self.window.statusBar().showMessage(f"Unfroze track '{track.name}'")

    def export_midi(self):
        """Export the selected instrument track, or all of them when an audio track is selected."""
        track = self.track()
        rows = {self.selection[0]} if track is not None and track.kind == "instrument" else None
        filename, _ = QFileDialog.getSaveFileName(self, "Export MIDI", f"{track.name if rows else 'Project'}.mid",
                                                  "MIDI (*.mid)")
        if filename:
            try:
                atomic_write(Path(filename).with_suffix(".mid"), write_midi(self.model, rows))
            except (OSError, ValueError) as exc:
                self.window.fail(str(exc))
            else:
                self.window.statusBar().showMessage(f"Exported {filename}")

    def close_audio(self):
        self.midi_learn.cancel_learn(silent=True)
        self.midi_learn._end_gesture()
        self.live_render.cancel()
        self.close_plugins()
        for window in (self.meters, self.tuner, self.typing):
            if window is not None:
                window.close()
        self.close_midi()
        self.recording_panel.disarm()
        try:
            self.arpeggiator.close()
            self.live.close()
            self.project_sound.close()
        except (OSError, ValueError) as exc:
            self.window.statusBar().showMessage(str(exc))
