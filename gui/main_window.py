from difflib import unified_diff
from pathlib import Path
from secrets import randbits
from urllib.error import URLError
from time import monotonic

import shiboken6

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFrame, QInputDialog, QLabel,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QLineEdit,
    QPushButton, QScrollArea, QSizePolicy, QSplitter, QTabWidget, QToolBar, QVBoxLayout, QWidget,
)

from app.config import APP_NAME
from app.theme import COLORS
from gui.chrome import Lcd, PageStack, bar_row, heading as chrome_heading, panel_bar, segmented
from gui.help import Help
from gui.icons import icon
from audio.analysis import playback_spectra, spectrum
from audio.buffer_playback import BufferPlayback
from audio.generators.registry import GENERATORS, RECIPE_GENERATORS, SOURCE_GENERATORS
from audio.devices import AudioSettings
from audio.preview_manager import PreviewManager
from audio.renderer import waveform
from audio.samples.sample_loader import AUDIO_FILTER, MAX_SAMPLE_SECONDS
from audio.sound_instruments import INSTRUMENTS, sound_instrument
from gui.arrangement_view import ArrangementView
from gui.command_setup import TRANSPORT, build_commands, build_menus
from gui.commands import KeyCommandsWindow
from gui.recipe_catalog import RECIPE_CATALOG, RECIPE_CATALOG_NAME, RecipeCatalogDialog
from gui.slice_sampler import SliceSampler
from gui.euclidean_drone_panel import EuclideanDronePanel
from gui.jobs_view import remote_jobs, show_jobs
from gui.list_editor import edit_model
from gui.live_render import LiveRender
from gui.midi_settings import edit_midi_settings
from gui.mixer_panel import edit_mix
from gui.parameter_panel import ParameterPanel
from gui.project_session import ProjectSession
from gui.spectrum_view import SpectrumView
from gui.spectrogram_view import SpectrogramView
from gui.waveform_view import WaveformView
from gui.vault_panel import VaultPanel
from gui.worker import Worker
from models.layer import (
    AdditiveLayer, AmbientCallsLayer, EuclideanDroneLayer, FMLayer, GeneratedSource, GranularLayer, NoiseLayer, SampleLayer,
    SubtractiveLayer,
)
from models.preset import ExportSettings, GenerationRequest, SoundSpecification
from models.project import Project
from services.job_manager import JobManager
from services.randomization import vary
from services.credentials import save_api_key
from models.slice_kit import SliceKit


class MainWindow(Help, ProjectSession, QMainWindow):
    def __init__(self, workstation):
        super().__init__()
        self.workstation = workstation
        self.preview = PreviewManager(AudioSettings.load(workstation.root))
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.designer_playback = None
        self.designer_updates = LiveRender(self, self.pool, self.statusBar().showMessage)
        self.worker = None
        self.parent_preset = None
        self.rendered = None
        self.rendered_loop = False
        self.comparison = None
        self.playback_start = None
        self.job_manager = JobManager(workstation, history=workstation.root / "jobs" / "desktop")
        try:
            self.job_manager.open_history()
        except RuntimeError:  # another window keeps the list of renders, this one goes without
            self.job_manager.history = None
        self.active_job = None
        self.history = []
        self.future = []
        self.clock = QTimer(self)
        self.clock.setInterval(16)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        self.job_clock = QTimer(self)
        self.job_clock.setInterval(250)
        self.job_clock.timeout.connect(self.update_job)
        self.job_clock.start()
        self.focus = None
        self.init_session()
        self.resize(1480, 920)
        self.setMinimumSize(1100, 680)
        self.build_ui()
        self.set_sound(self.default_sound(), ExportSettings())
        self.refresh_presets()
        self.checkpoint()
        self.mark_saved(None)
        self.statusBar().showMessage("Ready")

    def build_ui(self):
        self.workspaces = QTabWidget()
        self.workspaces.setObjectName("Workspaces")
        self.workspaces.tabBar().hide()
        self.setCentralWidget(self.workspaces)
        self.arrangement = ArrangementView(self)
        self.workspaces.addTab(self.arrangement, "Arrangement")
        self.designer = self.build_designer()
        self.workspaces.addTab(self.designer, "Sound Designer")
        self.commands = build_commands(self)
        build_menus(self)
        self.build_control_bar()
        self.workspaces.currentChanged.connect(self.switch_workspace)
        self.switch_workspace(0)

    @staticmethod
    def default_sound():
        return GENERATORS["hybrid"].create()

    # -------------------------------------------------------------- commands
    def command_allowed(self, name):
        """Key commands rest during renders; while recording only the transport works."""
        return self.worker is None and (name in TRANSPORT or not self.arrangement.recording)

    def edit_key_commands(self):
        dialog = KeyCommandsWindow(self, self.commands)
        dialog.exec()
        dialog.deleteLater()

    # ------------------------------------------------------------ control bar
    def build_control_bar(self):
        self.toolbar = QToolBar("Control Bar")
        self.toolbar.setObjectName("ControlBar")
        self.toolbar.setMovable(False)
        self.toolbar.setFloatable(False)
        self.toolbar.toggleViewAction().setVisible(False)
        self.addToolBar(self.toolbar)

        self.workspace_buttons = QButtonGroup(self)
        tabs = []
        for index, (label, tip) in enumerate((("Tracks", "Arrangement of audio tracks (Ctrl+1)"),
                                              ("Sound Designer", "Layered sound design (Ctrl+2)"))):
            tab = QPushButton(label)
            tab.setObjectName("WorkspaceTab")
            tab.setCheckable(True)
            tab.setToolTip(tip)
            self.workspace_buttons.addButton(tab, index)
            tabs.append(tab)
        tabs[0].setChecked(True)
        self.workspace_buttons.idClicked.connect(self.workspaces.setCurrentIndex)

        self.transport_stack = PageStack(self.arrangement.transport_bar, self.designer_transport)
        self.view_stack = PageStack(self.arrangement.view_bar, self.designer_views)
        self.panel_stack = PageStack(self.arrangement.left_bar, bar_row())
        self.workspace_bar = segmented(*tabs)
        row = bar_row(self.workspace_bar, self.panel_stack, self.transport_stack, self.view_stack, spacing=10)
        row.layout().insertStretch(3)
        row.layout().insertStretch(2)
        row.setMinimumWidth(1)  # A toolbar moves widgets that do not fit into an overflow menu and hides them.
        row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(row)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrangement.fit_control_bar(event.size().width())

    def click_toggle(self, name):
        """Show or hide the library or inspector of the current workspace."""
        designer = self.workspaces.currentIndex() == 1
        toggles = {"library": (self.arrangement.library_toggle, self.library_toggle),
                   "inspector": (self.arrangement.inspector_toggle, self.designer_inspector_toggle)}
        toggles[name][designer].click()

    def toggle_play(self):
        if self.workspaces.currentIndex() == 0:
            if self.arrangement.recording:
                self.arrangement.stop_recording()
            elif self.arrangement.playback is not None or self.arrangement.waveform_editor.preview is not None:
                self.stop()
            else:
                self.arrangement.play()
        elif self.playback_start is not None:
            self.stop()
        else:
            self.play()

    # --------------------------------------------------------- sound designer
    def build_designer(self):
        layout = QSplitter(Qt.Orientation.Horizontal)
        layout.setHandleWidth(1)

        # Library: generators grouped by category, then presets
        self.library = QFrame()
        self.library.setObjectName("SidePanel")
        self.library.setMinimumWidth(190)
        column = QVBoxLayout(self.library)
        column.setContentsMargins(8, 4, 8, 8)
        column.setSpacing(5)
        column.addWidget(chrome_heading("Generators"))
        self.generator_search = QLineEdit()
        self.generator_search.setPlaceholderText("Search generators")
        self.generator_search.setClearButtonEnabled(True)
        self.generator_search.textChanged.connect(self.filter_generators)
        column.addWidget(self.generator_search)
        self.generators = QListWidget()
        self.generators.setToolTip("Double-click to load a generator or open the recipe catalog.")
        browser_generators = {key: generator.create() for key, generator in GENERATORS.items()
                              if key not in INSTRUMENTS and key not in RECIPE_GENERATORS}
        by_category = {"Sound recipes": [(RECIPE_CATALOG_NAME, RECIPE_CATALOG)],
                       "VST3 Instruments": [(name, f"vst3:{key}") for key, name in INSTRUMENTS.items()]}
        for key, spec in browser_generators.items():
            by_category.setdefault(spec.category, []).append((spec.name, key))
        header_font = QFont(self.generators.font())
        header_font.setBold(True)
        header_font.setPointSizeF(header_font.pointSizeF() - 1)
        for category in sorted(by_category):
            header = QListWidgetItem(category.upper())
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            header.setFont(header_font)
            header.setForeground(QColor(COLORS["text_dim"]))
            self.generators.addItem(header)
            for name, key in sorted(by_category[category]):
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setToolTip(f"{category} / {name}")
                if key.startswith("vst3:"):
                    item.setToolTip(f"{category} / {name} — Create a new instrument track")
                if key == RECIPE_CATALOG:
                    item.setData(Qt.ItemDataRole.UserRole + 1, [
                        f"{recipe.category} / {recipe.name}".casefold() for recipe in RECIPE_GENERATORS.values()])
                self.generators.addItem(item)
        self.generators.itemDoubleClicked.connect(self.open_generator)
        column.addWidget(self.generators, 3)
        configure = QPushButton("Configure Recipe…")
        configure.setToolTip("Set the recipe parameters of the selected generator before loading it")
        configure.clicked.connect(self.configure_generator)
        column.addWidget(configure)

        column.addWidget(chrome_heading("Presets"))
        self.presets = QListWidget()
        self.presets.setToolTip("Double-click to load a preset revision")
        self.presets.itemDoubleClicked.connect(self.open_preset)
        column.addWidget(self.presets, 2)
        save, refresh = QPushButton("Save Preset"), QPushButton("Refresh")
        save.setProperty("primary", True)
        save.clicked.connect(self.save_preset)
        refresh.clicked.connect(self.refresh_presets)
        column.addWidget(bar_row(save, refresh))
        layout.addWidget(self.library)

        # Inspector: the selected layer, the whole sound and its WAV settings
        self.inspector = QTabWidget()
        self.inspector.setObjectName("InspectorTabs")
        self.inspector.setDocumentMode(True)
        self.inspector.setMinimumWidth(290)
        self.layer_scroll = self.scroll_tab("Layer")
        self.sound_scroll = self.scroll_tab("Sound")
        self.export_scroll = self.scroll_tab("WAV Export")
        inspector_panel = QFrame()
        inspector_panel.setObjectName("SidePanel")
        inspector_column = QVBoxLayout(inspector_panel)
        inspector_column.setContentsMargins(0, 2, 0, 0)
        inspector_column.addWidget(self.inspector)
        self.inspector_panel = inspector_panel
        layout.addWidget(inspector_panel)

        # Main area: monitor on top, layer rack below
        center = QSplitter(Qt.Orientation.Vertical)
        center.setHandleWidth(1)
        monitor = QWidget()
        monitor_layout = QVBoxLayout(monitor)
        monitor_layout.setContentsMargins(0, 0, 0, 0)
        monitor_layout.setSpacing(0)
        self.wave = WaveformView()
        self.spectrum = SpectrumView()
        self.spectrogram = SpectrogramView()
        self.playhead = self.wave.addLine(x=0, pen=COLORS["playhead"])
        charts = QTabWidget()
        charts.setDocumentMode(True)
        charts.addTab(self.wave, "Waveform")
        charts.addTab(self.spectrum, "Spectrum")
        charts.addTab(self.spectrogram, "Spectrogram")
        self.render_info = QLabel("Not rendered")
        self.render_info.setProperty("hint", True)
        charts.setCornerWidget(self.render_info, Qt.Corner.TopRightCorner)
        monitor_layout.addWidget(charts)
        center.addWidget(monitor)

        rack = QWidget()
        rack_layout = QVBoxLayout(rack)
        rack_layout.setContentsMargins(0, 0, 0, 0)
        rack_layout.setSpacing(0)
        self.kind = QComboBox()
        self.kind.addItems(["FM", "Noise", "Additive", "Subtractive", "Granular", "Drone", "Ambient calls"])
        self.kind.setToolTip("Type of the next layer")
        add = QPushButton("+ Add")
        add.setToolTip("Add a layer of the chosen type")
        add.clicked.connect(self.add_layer)
        rack_buttons = []
        for label, callback, tip in (
            ("Import Sample…", self.import_sample, "Add a sample layer from an audio file"),
            ("Duplicate", self.duplicate_layer, "Duplicate the selected layer"),
            ("Remove", self.remove_layer, "Remove the selected layer"),
        ):
            control = QPushButton(label)
            control.setToolTip(tip)
            control.clicked.connect(callback)
            rack_buttons.append(control)
        mixer = QPushButton("Layer Mixer…")
        mixer.setToolTip("Balance gain, pan, mute and solo of all layers")
        mixer.clicked.connect(self.open_mixer)
        rack_layout.addWidget(panel_bar("Layers", segmented(self.kind, add), None, rack_buttons[0],
                                        segmented(*rack_buttons[1:]), trailing=(mixer,)))
        self.layers = QListWidget()
        self.layers.setObjectName("LayerRack")
        self.layers.currentRowChanged.connect(self.select_layer)
        rack_layout.addWidget(self.layers)
        center.addWidget(rack)
        center.setSizes([470, 250])
        layout.addWidget(center)

        layout.setChildrenCollapsible(False)
        layout.setSizes([210, 310, 700])
        layout.setStretchFactor(2, 1)
        self.build_designer_controls()
        return layout

    def build_designer_controls(self):
        """Transport, LCD and panel switches shown in the control bar while the Sound Designer is active."""
        controls = []
        for name, callback, tip, color in (
            ("stop", self.stop, "Stop", COLORS["text"]),
            ("play", self.play, "Render and play (Space)", COLORS["play"]),
            ("replay", self.replay, "Replay the last render without rendering again", COLORS["text"]),
        ):
            control = QPushButton()
            control.setIcon(icon(name, color))
            control.setIconSize(QSize(16, 16))
            control.setObjectName("TransportPlay" if name == "play" else "Transport")
            control.setToolTip(tip)
            control.clicked.connect(callback)
            controls.append(control)
        self.designer_cycle = QPushButton()
        self.designer_cycle.setIcon(icon("cycle", COLORS["text"], active="#fff3c4"))
        self.designer_cycle.setIconSize(QSize(16, 16))
        self.designer_cycle.setObjectName("LoopToggle")
        self.designer_cycle.setCheckable(True)
        self.designer_cycle.setToolTip("Loop Sound Designer preview")
        self.designer_cycle.toggled.connect(self.set_designer_cycle)
        controls.append(self.designer_cycle)
        render = QPushButton("Render")
        render.setIcon(icon("render"))
        render.setIconSize(QSize(16, 16))
        render.setToolTip("Render without playing (Ctrl+R)")
        render.clicked.connect(lambda: self.render())
        send = QPushButton("To Tracks")
        send.setToolTip("Render this sound onto the Tracks workspace at the playhead (Ctrl+Shift+T)")
        send.clicked.connect(self.send_to_tracks)
        lcd = Lcd()
        self.lcd_sound = lcd.add(QLabel(), "SOUND", 150)
        self.lcd_sound.setStyleSheet("font-size: 11pt;")
        self.lcd_length = lcd.add(QLabel("—"), "LENGTH", 84)
        self.lcd_format = lcd.add(QLabel("—"), "FORMAT", 96)
        self.designer_transport = bar_row(segmented(*controls), lcd, segmented(render, send), spacing=10)

        def toggle(label, widget, tip):
            control = QPushButton(label)
            control.setObjectName("ViewToggle")
            control.setCheckable(True)
            control.setChecked(True)
            control.setToolTip(tip)
            control.toggled.connect(widget.setVisible)
            return control

        self.library_toggle = toggle("Library", self.library, "Show or hide the library (Y)")
        self.designer_inspector_toggle = toggle("Inspector", self.inspector_panel,
                                                "Show or hide the inspector (I)")
        self.designer_views = bar_row(segmented(self.library_toggle, self.designer_inspector_toggle))

    def scroll_tab(self, title):
        scroll = QScrollArea()
        scroll.setObjectName("Inspector")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inspector.addTab(scroll, title)
        return scroll

    @staticmethod
    def layer_label(layer):
        kind = {"fm": "FM"}.get(layer.kind, layer.kind.replace("_", " ").title())
        muted = not getattr(layer, "enabled", True) or getattr(layer, "mute", False)
        return f"{layer.name}   ·   {kind}" + ("   ·   muted" if muted else "")

    def style_layer_item(self, row):
        item = self.layers.item(row)
        layer = self.sound.layers[row]
        item.setText(self.layer_label(layer))
        muted = not getattr(layer, "enabled", True) or getattr(layer, "mute", False)
        item.setForeground(QColor(COLORS["text_faint"] if muted else COLORS["text"]))

    def set_sound(self, sound, settings=None, parent=None):
        self.sound = sound
        self.parent_preset = parent
        self.layer_index = -1
        self.layer_panel = None
        self.sound_panel = ParameterPanel(sound, excluded=("layers", "vault_parameters", "vault_notes",
                                                           "recipe_parameters"))
        self.sound_scroll.setWidget(self.sound_panel)
        self.sound_panel.changed.connect(self.update_designer_preview)
        self.lcd_sound.setText(self.lcd_sound.fontMetrics().elidedText(sound.name, Qt.TextElideMode.ElideRight, 220))
        self.lcd_sound.setToolTip(sound.name)
        if settings is not None:
            self.set_export_settings(settings)
        self.refresh_layers(0)
        self.update_designer_preview()

    def set_export_settings(self, settings):
        self.export_panel = ParameterPanel(settings)
        self.export_scroll.setWidget(self.export_panel)

    def refresh_layers(self, row):
        self.layers.blockSignals(True)
        self.layers.clear()
        for index, _ in enumerate(self.sound.layers):
            self.layers.addItem("")
            self.style_layer_item(index)
        self.layers.setCurrentRow(row)
        self.layers.blockSignals(False)
        self.layer_index = -1
        self.select_layer(row)

    def commit_layer(self):
        if self.layer_index >= 0:
            layer = self.sound.layers[self.layer_index]
            self.sound.layers[self.layer_index] = type(layer).model_validate(
                layer.model_dump(include={"kind", "rhythms"}) | self.layer_panel.values())
            self.style_layer_item(self.layer_index)

    def select_layer(self, row):
        if row < 0 or row >= len(self.sound.layers):
            self.layer_scroll.setWidget(QWidget())
            return
        try:
            self.commit_layer()
        except ValueError as exc:
            self.fail(str(exc))
            self.layers.blockSignals(True)
            self.layers.setCurrentRow(self.layer_index)
            self.layers.blockSignals(False)
            return
        self.layer_index = row
        layer = self.sound.layers[row]
        self.layer_panel = ParameterPanel(layer, excluded=("kind", "rhythms"))
        self.layer_panel.changed.connect(self.update_designer_preview)
        if isinstance(layer, EuclideanDroneLayer):
            rhythms = QPushButton("Edit Euclidean Rhythms…")
            rhythms.clicked.connect(self.edit_selected_drone)
            self.layer_panel.layout().insertRow(0, rhythms)
        self.layer_scroll.setWidget(self.layer_panel)
        # Wide rows such as the effect list must not push the values out of view.
        self.inspector.setMinimumWidth(min(440, self.layer_panel.minimumSizeHint().width() + 18))
        self.inspector.setCurrentWidget(self.layer_scroll)

    def current(self):
        self.commit_layer()
        sound = SoundSpecification.model_validate(
            {**self.sound_panel.values(), "layers": self.sound.layers,
             "vault_parameters": self.sound.vault_parameters, "vault_notes": self.sound.vault_notes,
             "recipe_parameters": self.sound.recipe_parameters})
        settings = ExportSettings.model_validate(self.export_panel.values())
        return sound, settings

    def switch_workspace(self, index):
        self.stop()
        if index != 0:
            self.arrangement.close_recording_panel()
        self.commands.set_workspace("designer" if index else "tracks")
        self.transport_stack.setCurrentIndex(index)
        self.panel_stack.setCurrentIndex(index)
        self.view_stack.setCurrentIndex(index)
        if (tab := self.workspace_buttons.button(index)) is not None:
            tab.setChecked(True)

    def export_workspace(self):
        if self.workspaces.currentWidget() is self.arrangement:
            self.arrangement.export_mix()
        else:
            self.export()

    def send_to_tracks(self):
        """Render the current Sound Designer sound directly onto the Tracks workspace at the playhead."""
        try:
            self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        self.workspaces.setCurrentIndex(0)
        self.arrangement.add_designer_sound()

    def configure_midi(self):
        changed = edit_midi_settings(self, self.workstation.root / "midi.json")
        if self.session_enabled:
            self.arrangement.open_midi()
        return changed

    def configure_elevenlabs(self):
        key, ok = QInputDialog.getText(self, "ElevenLabs", "API key (stored encrypted for your Windows account)",
                                      QLineEdit.EchoMode.Password)
        if ok:
            try:
                save_api_key(key)
                self.statusBar().showMessage("ElevenLabs API key saved")
            except (ValueError, OSError, RuntimeError) as exc:
                self.fail(str(exc))

    def open_generator(self, item):
        key = item.data(Qt.ItemDataRole.UserRole)
        if key == RECIPE_CATALOG:
            self.open_recipe_catalog()
        elif key and key.startswith("vst3:"):
            self.open_sound_instrument(key.removeprefix("vst3:"))
        elif key is not None:
            self.replace_sound(GENERATORS[key].create())

    def filter_generators(self, text):
        """Show generators whose name or category contains `text`; hide category headers left empty."""
        needle = text.strip().casefold()
        header, header_visible = None, False
        for row in range(self.generators.count()):
            item = self.generators.item(row)
            if item.data(Qt.ItemDataRole.UserRole) is None:
                if header is not None:
                    header.setHidden(not header_visible)
                header, header_visible = item, False
                continue
            visible = not needle or needle in item.toolTip().casefold()
            if not visible and item.data(Qt.ItemDataRole.UserRole) == RECIPE_CATALOG:
                visible = any(needle in label for label in item.data(Qt.ItemDataRole.UserRole + 1))
            item.setHidden(not visible)
            header_visible |= visible
        if header is not None:
            header.setHidden(not header_visible)
        if self.generators.currentItem() and self.generators.currentItem().isHidden():
            self.generators.setCurrentRow(-1)

    def open_mixer(self):
        try:
            sound, _ = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        result = edit_mix(self, sound)
        if result is not None:
            self.replace_sound(result, parent=self.parent_preset)

    def configure_generator(self):
        item = self.generators.currentItem()
        if not item or item.data(Qt.ItemDataRole.UserRole) is None:
            self.fail("Select a generator in the library.")
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if key == RECIPE_CATALOG:
            self.open_recipe_catalog()
            return
        if key.startswith("vst3:"):
            self.open_generator(item)
            return
        generator = GENERATORS[key]
        if not hasattr(generator, "parameters"):
            self.open_generator(item)
            return
        self.configure_recipe(generator)

    def configure_recipe(self, generator):
        default = generator.create()
        same_recipe = self.sound.generator_type == default.generator_type
        values = self.sound.recipe_parameters if same_recipe else {}
        try:
            parameters = generator.parameters.model_validate(values)
        except ValueError as exc:
            self.fail(str(exc))
            return
        parameters = edit_model(self, parameters, default.name)
        if parameters is not None:
            self.workspaces.setCurrentIndex(1)
            sound = generator.create(parameters.model_dump())
            if same_recipe:
                sound.seed = int(self.sound_panel.fields["seed"]())
            self.replace_sound(sound)

    def open_recipe_catalog(self):
        try:
            dialog = RecipeCatalogDialog(self, search=self.generator_search.text(), current=self.sound.generator_type,
                                         parameters=self.sound.recipe_parameters)
        except ValueError as exc:
            self.fail(str(exc))
            return
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result_recipe is not None:
            key, parameters = dialog.result_recipe
            self.workspaces.setCurrentIndex(1)
            sound = RECIPE_GENERATORS[key].create(parameters)
            if self.sound.generator_type == key:
                sound.seed = int(self.sound_panel.fields["seed"]())
            self.replace_sound(sound)
        dialog.deleteLater()

    def open_sound_instrument(self, key, kit=None):
        view = self.arrangement
        if not view.track_room():
            return
        try:
            current, _ = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        sound = current if current.generator_type == key else None
        bpm = view.model.bpm

        def loaded(spec):
            self.workspaces.setCurrentIndex(0)
            view.add_instrument_track(plugin=spec)
            if view.track() and view.track().plugin_instrument is spec:
                view.edit_instrument_plugin(view.selection[0])

        self.start(f"Loading {INSTRUMENTS[key]} (VST3)…",
                   lambda: sound_instrument(self.workstation, key, sound=sound, kit=kit, bpm=bpm), loaded)

    def open_euclidean_drone(self):
        self.show_euclidean_drone(edit_layer=False)

    def edit_selected_drone(self):
        self.show_euclidean_drone(edit_layer=True)

    def show_euclidean_drone(self, edit_layer):
        try:
            current, settings = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        row = None
        if edit_layer or current.generator_type == "euclidean-drone":
            if self.layer_index >= 0 and isinstance(current.layers[self.layer_index], EuclideanDroneLayer):
                row = self.layer_index
            else:
                row = next((index for index, layer in enumerate(current.layers)
                            if isinstance(layer, EuclideanDroneLayer)), None)
        parent = self.parent_preset if row is not None else None
        if row is None:
            current = GENERATORS["euclidean-drone"].create()
            row = 0
        panel = EuclideanDronePanel(self, current, row, settings)
        if panel.exec() == QDialog.DialogCode.Accepted and panel.result_sound is not None:
            self.workspaces.setCurrentIndex(1)
            self.replace_sound(panel.result_sound, parent=parent)
            self.layers.setCurrentRow(row)
        panel.deleteLater()

    def open_vault(self):
        try:
            current, settings = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        original = current if current.generator_type == "vault-resonance" else None
        panel = VaultPanel(self, GENERATORS["vault-resonance"], original, settings)
        if panel.exec() == QDialog.DialogCode.Accepted and panel.result_sound is not None:
            self.workspaces.setCurrentIndex(1)
            self.replace_sound(panel.result_sound, parent=self.parent_preset if original is not None else None)
        panel.deleteLater()

    def add_layer(self):
        factory = {"FM": FMLayer, "Noise": NoiseLayer, "Additive": AdditiveLayer,
                   "Subtractive": SubtractiveLayer, "Granular": GranularLayer, "Drone": EuclideanDroneLayer,
                   "Ambient calls": AmbientCallsLayer}
        name = self.kind.currentText()
        self.insert_layer(factory[name](name=name))

    def insert_layer(self, layer):
        try:
            if self.sound.generator_type == "elevenlabs":
                raise ValueError("ElevenLabs uses the prompt in the Sound tab. Export its WAV and import it into a local recipe to add layers.")
            self.commit_layer()
            if len(self.sound.layers) >= 16:
                raise ValueError("A sound can contain at most 16 layers.")
            self.checkpoint()
            self.sound.layers.append(layer)
            self.refresh_layers(len(self.sound.layers) - 1)
            self.checkpoint()
        except ValueError as exc:
            self.fail(str(exc))

    def duplicate_layer(self):
        if not self.sound.layers:
            self.fail("Select a local layer first.")
            return
        try:
            self.commit_layer()
            self.insert_layer(self.sound.layers[self.layer_index].model_copy(deep=True))
        except ValueError as exc:
            self.fail(str(exc))

    def remove_layer(self):
        if len(self.sound.layers) <= 1:
            self.fail("Keep at least one layer in the rack.")
            return
        try:
            self.checkpoint()
        except ValueError as exc:
            self.fail(str(exc))
            return
        row = self.layer_index
        self.sound = self.history[-1][0].sound.model_copy(deep=True)
        self.sound.layers.pop(row)
        config = self.sound.randomization
        config.rules = [rule.model_copy(update={"path": path}) for rule in config.rules
                        if (path := self.remove_layer_path(rule.path, row)) is not None]
        config.locks = [path for lock in config.locks
                        if (path := self.remove_layer_path(lock, row)) is not None]
        self.sound_panel = ParameterPanel(self.sound, excluded=("layers", "vault_parameters", "vault_notes",
                                                               "recipe_parameters"))
        self.sound_scroll.setWidget(self.sound_panel)
        self.refresh_layers(min(row, len(self.sound.layers) - 1))
        self.checkpoint()

    def import_sample(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Import sample", filter=AUDIO_FILTER)
        if filename:
            path = Path(filename)
            self.start("Importing sample…",
                       lambda: SampleLayer(sample_id=self.workstation.samples.import_file(path), name=path.stem[:80]),
                       self.insert_layer)

    def open_slice_sampler(self, kit=None, target=None):
        draft = kit.model_copy(deep=True) if kit else SliceKit(bpm=self.arrangement.model.bpm)
        dialog = SliceSampler(self, draft, editing=target is not None)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.result_audio is not None:
                self.workspaces.setCurrentIndex(0)
                self.arrangement.add_slice_pattern(*dialog.result_audio, target=target)
            elif dialog.as_instrument:
                self.open_sound_instrument("slice-sampler", kit=dialog.kit)
        dialog.deleteLater()

    def sample_selection(self, arrangement=False, parent=None):
        entries = self.workstation.samples.list_ids(arrangement=arrangement)
        if not entries:
            QMessageBox.warning(parent or self, APP_NAME, "Import a sample to populate the library.")
            return None
        labels = [self.workstation.samples.label(sample_id) for sample_id in entries]
        choice, ok = QInputDialog.getItem(parent or self, "Sample library", "Sample", labels, editable=False)
        return (entries[labels.index(choice)], choice.split("  ·  ")[0]) if ok else None

    def choose_sample(self):
        if selection := self.sample_selection():
            sample_id, name = selection
            self.insert_layer(SampleLayer(sample_id=sample_id, name=name[:80]))

    def select_sample_layer(self):
        if self.layer_index >= 0 and self.sound.layers[self.layer_index].kind in (
                "sample", "granular", "euclidean_drone", "ambient_calls"):
            return True
        self.fail("Select a Sample, Granular, Drone or Ambient calls layer.")
        return False

    def assign_sample_source(self, sample_id):
        self.assign_source(sample_id=sample_id)

    def assign_source(self, sample_id="", generated_source=None, sample_pool=None):
        try:
            self.checkpoint()
            layer = self.sound.layers[self.layer_index]
            layer.sample_id = sample_id
            layer.sample_pool = [] if sample_pool is None else sample_pool
            if isinstance(layer, EuclideanDroneLayer):
                layer.generated_source = generated_source
            self.refresh_layers(self.layer_index)
            self.checkpoint()
        except ValueError as exc:
            self.fail(str(exc))

    def set_sample_source(self):
        if self.select_sample_layer() and (selection := self.sample_selection()):
            self.assign_sample_source(selection[0])

    def import_sample_source(self):
        if not self.select_sample_layer():
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Import source", filter=AUDIO_FILTER)
        if filename:
            self.start("Importing sample…", lambda: self.workstation.samples.import_file(Path(filename)),
                       self.assign_sample_source)

    def import_call_bank(self):
        if self.layer_index < 0 or self.sound.layers[self.layer_index].kind != "ambient_calls":
            self.fail("Select an Ambient calls layer.")
            return
        filenames, _ = QFileDialog.getOpenFileNames(self, "Import call bank", filter=AUDIO_FILTER)
        if not filenames:
            return
        if len(filenames) > 16:
            self.fail("The call bank holds up to 16 recordings.")
            return

        def load():
            return list(dict.fromkeys(self.workstation.samples.import_file(Path(path)) for path in filenames))

        self.start("Importing call bank…", load, lambda ids: self.assign_source(sample_pool=ids))

    def drone_layer(self):
        if self.layer_index >= 0 and isinstance(self.sound.layers[self.layer_index], EuclideanDroneLayer):
            self.commit_layer()
            return self.sound.layers[self.layer_index]
        raise ValueError("Select a Drone layer.")

    def choose_drone_generator(self):
        try:
            current = self.drone_layer().generated_source
        except ValueError as exc:
            self.fail(str(exc))
            return
        keys = [RECIPE_CATALOG, *(key for key in sorted(SOURCE_GENERATORS) if key not in RECIPE_GENERATORS)]
        labels = [RECIPE_CATALOG_NAME, *(SOURCE_GENERATORS[key].create().name for key in keys[1:])]
        index = keys.index(current.generator) if current and current.generator in keys else 0
        label, ok = QInputDialog.getItem(self, "Drone source", "Local generator", labels, index, editable=False)
        if not ok:
            return
        key = keys[labels.index(label)]
        if key == RECIPE_CATALOG:
            try:
                dialog = RecipeCatalogDialog(self, current=current.generator if current else None,
                                             parameters=current.parameters if current else None)
            except ValueError as exc:
                self.fail(str(exc))
                return
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result_recipe is not None:
                recipe_key, parameters = dialog.result_recipe
                seed = current.seed if current and current.generator == recipe_key else 0
                self.assign_source(generated_source=GeneratedSource(generator=recipe_key,
                                                                    parameters=parameters, seed=seed))
            dialog.deleteLater()
            return
        generator = SOURCE_GENERATORS[key]
        current = current if current and current.generator == key else GeneratedSource(generator=key)
        if hasattr(generator, "parameters"):
            try:
                parameters = generator.parameters.model_validate(current.parameters)
            except ValueError as exc:
                self.fail(str(exc))
                return
            edited = edit_model(self, parameters, label)
            if edited is None:
                return
            current = GeneratedSource(generator=key, parameters=edited.model_dump(), seed=current.seed)
        self.assign_source(generated_source=current)

    def choose_preset_source(self):
        if not self.select_sample_layer():
            return
        try:
            presets = [preset for preset in self.workstation.presets.list()
                       if preset.generator_type != "elevenlabs" and preset.duration <= MAX_SAMPLE_SECONDS]
        except (OSError, ValueError) as exc:
            self.fail(str(exc))
            return
        if not presets:
            self.fail(f"Save a local preset up to {MAX_SAMPLE_SECONDS} seconds to use it as a sample source.")
            return
        labels = [f"{preset.name}  ·  v{preset.preset_version}  ·  {str(preset.preset_id)[:8]}" for preset in presets]
        label, ok = QInputDialog.getItem(self, "Preset source", "Render preset into the sample library", labels,
                                         editable=False)
        if ok:
            sound = presets[labels.index(label)].specification()
            self.start("Rendering preset to sample…", lambda: self.workstation.render_sample(sound),
                       self.assign_sample_source)

    def choose_asset_source(self):
        if not self.select_sample_layer():
            return
        try:
            presets = {preset.preset_id: preset.name for preset in self.workstation.presets.list()}
            assets = [asset for asset in self.workstation.assets.list()
                      if asset.duration <= 30 and Path(asset.file_path).is_file()]
        except (OSError, ValueError) as exc:
            self.fail(str(exc))
            return
        if not assets:
            self.fail("Export a WAV to use it as a sample source.")
            return
        names = [presets.get(asset.preset_id, "Exported audio") for asset in assets]
        labels = [f"{name}  ·  {asset.duration:.2f} s  ·  {str(asset.asset_id)[:8]}"
                  for name, asset in zip(names, assets)]
        label, ok = QInputDialog.getItem(self, "Exported source", "Import to the sample library", labels,
                                         editable=False)
        if ok:
            index = labels.index(label)
            path = Path(assets[index].file_path)
            self.start("Importing exported audio…", lambda: self.workstation.samples.import_file(path, names[index]),
                       self.assign_sample_source)

    def reset_drone_source(self):
        try:
            self.drone_layer()
            self.assign_source()
        except ValueError as exc:
            self.fail(str(exc))

    def render_current_sample(self):
        try:
            sound, _ = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        library = "arrangement sample library" if sound.duration > MAX_SAMPLE_SECONDS else "sample library"
        self.start("Rendering current sound to sample…", lambda: self.workstation.render_sample(sound),
                   lambda _: self.statusBar().showMessage(f"Added {sound.name} to the {library}"))

    def preview_sample(self):
        if selection := self.sample_selection():
            self.stop()
            def operation():
                data, rate = self.workstation.samples.load(selection[0])
                data = data[:rate * 10]
                return self.preview_result(data, rate, play=True)

            self.start("Opening sample preview…", operation, self.show_render)

    def refresh_presets(self):
        try:
            presets = self.workstation.presets.list()
        except (OSError, ValueError) as exc:
            self.fail(str(exc))
            return
        self.presets.clear()
        for preset in sorted(presets, key=lambda item: (item.name.casefold(), -item.preset_version)):
            self.presets.addItem(f"{preset.name}  ·  v{preset.preset_version}")
            self.presets.item(self.presets.count() - 1).setData(Qt.ItemDataRole.UserRole, preset.preset_id)

    def open_preset(self, item):
        try:
            preset = self.workstation.presets.get(item.data(Qt.ItemDataRole.UserRole))
            self.replace_sound(preset.specification(), parent=preset)
        except (OSError, ValueError) as exc:
            self.fail(str(exc))

    def save_preset(self):
        try:
            sound, _ = self.current()
            self.parent_preset = self.workstation.presets.save(sound, self.parent_preset)
            self.refresh_presets()
            self.statusBar().showMessage(f"Saved preset version {self.parent_preset.preset_version}")
        except (OSError, ValueError) as exc:
            self.fail(str(exc))

    def _intern_plugin_states(self, project):
        """Deduplicate identical Base64 VST3 state strings across undo snapshots to keep RAM lean."""
        pool = getattr(self, "_state_pool", None)
        if pool is None:
            pool = self._state_pool = {}

        def intern(spec):
            if spec is not None and spec.state:
                key = hash(spec.state)
                cached = pool.get(key)
                if cached == spec.state:
                    spec.state = cached
                else:
                    pool[key] = spec.state

        for track in project.arrangement.tracks:
            intern(track.plugin_instrument)
            for effect in track.every_effect:
                intern(effect.plugin)
        for bus in project.arrangement.groups.values():
            for effect in bus.effects:
                intern(effect.plugin)
        for effect in project.arrangement.master_effects:
            intern(effect.plugin)

    def _snapshot_project(self):
        sound, settings = self.current()
        arr = self.arrangement.model
        # Reuse already-copied immutable tracks when unchanged from the previous history entry.
        prev = self.history[-1][0] if self.history else None
        if prev is not None and prev.arrangement == arr:
            arr_copy = prev.arrangement
        else:
            prev_tracks = prev.arrangement.tracks if prev is not None else ()
            tracks = []
            for i, track in enumerate(arr.tracks):
                if i < len(prev_tracks) and prev_tracks[i] == track:
                    tracks.append(prev_tracks[i])
                else:
                    tracks.append(track.model_copy(deep=True))
            arr_copy = arr.model_copy(deep=True, update={"tracks": tracks}) if len(tracks) != len(arr.tracks) else (
                arr.model_copy(update={"tracks": tracks,
                                       "groups": {k: v.model_copy(deep=True) for k, v in arr.groups.items()},
                                       "vcas": {k: v.model_copy(deep=True) for k, v in arr.vcas.items()},
                                       "master_effects": [e.model_copy(deep=True) for e in arr.master_effects],
                                       "markers": [m.model_copy(deep=True) for m in arr.markers],
                                       "chords": [c.model_copy(deep=True) for c in arr.chords],
                                       "tempos": [t.model_copy(deep=True) for t in arr.tempos],
                                       "meters": [m.model_copy(deep=True) for m in arr.meters]}))
        sound_copy = prev.sound if prev is not None and prev.sound == sound else sound.model_copy(deep=True)
        settings_copy = prev.export_settings if prev is not None and prev.export_settings == settings else settings.model_copy(deep=True)
        snapshot = Project(sound=sound_copy, export_settings=settings_copy, arrangement=arr_copy)
        self._intern_plugin_states(snapshot)
        return snapshot

    def checkpoint(self):
        snapshot = self._snapshot_project()
        state = snapshot, self.parent_preset
        if not self.history or state != self.history[-1]:
            self.history.append(state)
            del self.history[:-100]
            self.future.clear()
        self.update_title()

    def note_fact(self, note):
        """Add what a plug-in told about itself to every state of the project, so that it is no change to undo or save."""
        for project in (*(state[0] for state in (*self.history, *self.future)), self.saved):
            if project is not None:
                note(project.arrangement)
        note(self.arrangement.model)

    def restore(self, state):
        project, parent = state
        self.set_sound(project.sound.model_copy(deep=True), project.export_settings, parent)
        if self.arrangement.model != project.arrangement:
            self.arrangement.set_model(project.arrangement.model_copy(deep=True), keep_view=True)

    def replace_sound(self, sound, settings=None, parent=None, arrangement=None):
        try:
            self.checkpoint()
        except ValueError as exc:
            self.fail(str(exc))
            return
        self.set_sound(sound, settings, parent)
        if arrangement is not None:
            self.stop()
            self.arrangement.set_model(arrangement)
        self.checkpoint()

    def undo(self):
        try:
            self.checkpoint()
        except ValueError as exc:
            self.fail(str(exc))
            return
        if len(self.history) > 1:
            self.future.append(self.history.pop())
            self.restore(self.history[-1])
            self.update_title()

    def redo(self):
        try:
            self.checkpoint()
        except ValueError as exc:
            self.fail(str(exc))
            return
        if self.future:
            self.history.append(self.future.pop())
            self.restore(self.history[-1])
            self.update_title()

    @staticmethod
    def remove_layer_path(path, removed):
        parts = path.split(".")
        if len(parts) < 2 or parts[0] != "layers" or not parts[1].isdigit():
            return path
        index = int(parts[1])
        if index == removed:
            return None
        if index > removed:
            parts[1] = str(index - 1)
        return ".".join(parts)

    def randomize(self):
        amount, ok = QInputDialog.getDouble(self, "Randomize", "Variation amount", 0.5, 0, 1, 2)
        if ok:
            try:
                sound, _ = self.current()
                self.replace_sound(vary(sound, randbits(32), amount), parent=self.parent_preset)
            except ValueError as exc:
                self.fail(str(exc))

    def duplicate_preset(self):
        try:
            sound, _ = self.current()
            self.parent_preset = self.workstation.presets.save(sound)
            self.refresh_presets()
            self.statusBar().showMessage("Saved an independent preset")
        except (ValueError, OSError) as exc:
            self.fail(str(exc))

    def compare_versions(self):
        item = self.presets.currentItem()
        if item is None:
            self.fail("Select a preset revision in the library.")
            return
        try:
            child = self.workstation.presets.get(item.data(Qt.ItemDataRole.UserRole))
            if not child.parent_id:
                self.fail("This revision has no parent.")
                return
            parent = self.workstation.presets.get(child.parent_id)
        except (ValueError, OSError) as exc:
            self.fail(str(exc))
            return
        lines = unified_diff(parent.specification().model_dump_json(indent=2).splitlines(),
                             child.specification().model_dump_json(indent=2).splitlines(),
                             f"Version {parent.preset_version}", f"Version {child.preset_version}",
                             lineterm="")
        dialog = QDialog(self)
        dialog.setWindowTitle("Preset revision comparison")
        dialog.resize(700, 480)
        layout = QVBoxLayout(dialog)
        diff = QPlainTextEdit("\n".join(lines) or "The sound parameters match.")
        diff.setReadOnly(True)
        layout.addWidget(diff)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def capture_a(self):
        try:
            sound, settings = self.current()
            self.comparison = sound.model_copy(deep=True), settings
            self.statusBar().showMessage("Captured A. Play current to audition B.")
        except ValueError as exc:
            self.fail(str(exc))

    def play_a(self):
        if self.comparison is None:
            self.fail("Capture an A snapshot first.")
        else:
            self.render_snapshot(*self.comparison, play=True)

    def render(self, play=False):
        try:
            sound, settings = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return

        self.render_snapshot(sound, settings, play, live=play and sound.generator_type != "elevenlabs")

    def render_snapshot(self, sound, settings, play, live=False):
        self.stop()
        loop = sound.generator_type == "euclidean-drone" or (live and self.designer_cycle.isChecked())

        def operation():
            playback_settings = self.preview.arrangement_settings(settings) if live else settings
            data = self.workstation.engine.render(sound, playback_settings)
            return self.preview_result(data, playback_settings.sample_rate, play=play and not live, loop=loop)

        self.start("Rendering…", operation, self.start_designer_preview if live else self.show_render)

    def start_designer_preview(self, result):
        data, rate, *_, loop = result
        player = BufferPlayback(data, rate, loop)
        self.show_render(result)
        try:
            self.preview.start_output(rate, data.shape[1], player.callback, player.mark_finished)
        except (OSError, RuntimeError, ValueError) as exc:
            self.fail(str(exc))
            return
        self.designer_playback = player
        self.playback_start = monotonic()
        if player.loop and not self.designer_cycle.isChecked():
            self.designer_cycle.setChecked(True)

    def set_designer_cycle(self, enabled):
        if self.designer_playback is not None:
            self.designer_playback.loop = enabled
            self.rendered_loop = enabled

    def update_designer_preview(self):
        player = self.designer_playback
        if player is None or player.finished:
            return
        try:
            sound, settings = self.current()
        except ValueError:
            return
        if sound.generator_type == "elevenlabs":
            return
        settings = settings.model_copy(update={"sample_rate": player.rate, "channels": player.audio.shape[1]})

        def render(cancelled):
            data = self.workstation.engine.render(sound, settings, cancelled)
            return self.preview_result(data, player.rate, loop=player.loop)

        def publish(result):
            if self.designer_playback is player and not player.finished:
                player.update(result[0])
                self.show_render(result, preserve_position=True)

        self.designer_updates.request(render, publish)

    def preview_result(self, data, rate, play=False, loop=False):
        points = waveform(data, rate)
        overview = spectrum(data, rate)
        frames = playback_spectra(data, rate)
        started, error = None, None
        if play:
            try:
                started = self.play_audio(data, rate, loop)
            except Exception as exc:
                error = str(exc)
        return data, rate, points, overview, frames, started, error, loop

    def play_audio(self, data, rate, loop=False):
        self.preview.play(data, rate, loop=loop)
        return monotonic()

    def begin_playhead(self, started):
        self.playhead.setValue(0)
        self.playback_start = started
        self.statusBar().showMessage("Looping last render" if self.rendered_loop else "Playing last render")

    def tick(self):
        self.arrangement.tick()
        if self.playback_start is None or self.rendered is None:
            return
        data, rate = self.rendered
        duration = len(data) / rate
        player = self.designer_playback
        elapsed = (player.position / player.rate if player is not None
                   else monotonic() - self.playback_start)
        looping = player.loop if player is not None else self.rendered_loop
        if looping:
            elapsed %= duration
        self.playhead.setValue(min(elapsed, duration))
        hop, frequencies, levels = self.spectrum_frames
        frame = min(int(elapsed * rate) // hop, len(levels) - 1)
        self.spectrum.display((frequencies, levels[frame]))
        if (player is not None and player.finished) or (player is None and elapsed >= duration):
            self.playback_start = None
            self.designer_playback = None
            self.designer_updates.cancel()

    def show_render(self, result, preserve_position=False):
        data, rate, points, frequency, self.spectrum_frames, started, error, self.rendered_loop = result
        self.spectrum_overview = frequency
        self.rendered = data, rate
        self.wave.display(points, len(data) / rate)
        self.spectrum.display(frequency)
        self.spectrogram.display(self.spectrum_frames, rate, len(data) / rate)
        if not preserve_position:
            self.playhead.setValue(0)
            self.playback_start = started
        channels = {1: "Mono", 2: "Stereo"}.get(data.shape[1], f"{data.shape[1]} ch")
        self.lcd_length.setText(f"{len(data) / rate:.3f}s")
        self.lcd_format.setText(f"{rate / 1000:g}k {channels}")
        self.render_info.setText(f"{len(data) / rate:.3f} s  ·  {rate:,} Hz  ·  {channels}   ")
        self.statusBar().showMessage(f"{len(data) / rate:.3f} s  ·  {rate:,} Hz  ·  {data.shape[1]} ch")
        if error:
            self.fail(error)

    def play(self):
        self.render(play=True)

    def replay(self):
        if self.rendered is None:
            self.play()
        else:
            self.stop()
            data, rate = self.rendered
            loop = self.rendered_loop
            self.start("Opening audio output…", lambda: self.play_audio(data, rate, loop), self.begin_playhead)

    def stop(self):
        self.designer_updates.cancel()
        self.designer_playback = None
        self.preview.stop()
        self.arrangement.stop()
        self.playback_start = None
        self.playhead.setValue(0)
        if self.rendered is not None:
            self.spectrum.display(self.spectrum_overview)
        self.statusBar().showMessage("Playback stopped")

    def export(self):
        try:
            sound, settings = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        if settings.godot:
            filename = QFileDialog.getExistingDirectory(self, "Godot export directory")
        else:
            filename, _ = QFileDialog.getSaveFileName(self, "Export WAV", "Sound.wav", "WAV (*.wav)")
        if filename:
            parent = self.parent_preset
            self.start("Exporting WAV…",
                       lambda: self.workstation.export(sound, settings, Path(filename), parent),
                       lambda result: self.exported(result, filename))

    def exported(self, result, filename):
        self.parent_preset, _ = result
        self.refresh_presets()
        self.checkpoint()
        self.statusBar().showMessage(f"Exported {filename}")

    def batch_export(self):
        if self.active_job is not None:
            self.fail("A desktop batch is already in progress.")
            return
        try:
            sound, settings = self.current()
        except ValueError as exc:
            self.fail(str(exc))
            return
        count, ok = QInputDialog.getInt(self, "Batch export", "Variants", 3, 1, 50)
        if not ok:
            return
        amount, ok = QInputDialog.getDouble(self, "Batch export", "Variation amount", 0.5, 0, 1, 2)
        if not ok:
            return
        directory = QFileDialog.getExistingDirectory(self, "Batch export directory")
        if not directory:
            return
        request = GenerationRequest(specification=sound, export_settings=settings, count=count, variation=amount)
        try:
            self.active_job = self.job_manager.submit(request, parent=self.parent_preset,
                                                      target=Path(directory)).job_id
        except (OSError, OverflowError) as exc:
            self.fail(str(exc))

    def cancel_batch(self):
        if self.active_job is not None:
            self.job_manager.cancel(self.active_job)

    def update_job(self):
        if self.active_job is None:
            return
        job = self.job_manager.get(self.active_job)
        self.statusBar().showMessage(f"Batch {job.status}  ·  {job.progress:.0%}")
        if job.status in ("completed", "failed", "cancelled"):
            self.active_job = None
            self.refresh_presets()
            if job.error:
                self.fail(job.error)

    def view_jobs(self):
        def operation():
            try:
                return remote_jobs()
            except URLError:
                return []

        self.start("Reading render jobs…", operation,
                   lambda remote: show_jobs(self, self.job_manager.list(), remote))

    def start(self, status, operation, callback):
        self.statusBar().showMessage(status)
        self.focus = QApplication.focusWidget()
        self.centralWidget().setEnabled(False)
        self.menuBar().setEnabled(False)
        self.toolbar.setEnabled(False)
        self.worker = Worker(operation)
        self.result_callback = callback
        self.worker.signals.result.connect(self.finished, Qt.ConnectionType.QueuedConnection)
        self.worker.signals.error.connect(self.failed)
        self.pool.start(self.worker)

    def finished(self, result):
        callback = self.result_callback
        self.ready()
        callback(result)

    def failed(self, message):
        self.ready()
        self.fail(message)

    def ready(self):
        self.worker = None
        self.centralWidget().setEnabled(True)
        self.menuBar().setEnabled(True)
        self.toolbar.setEnabled(True)
        if self.focus is not None and shiboken6.isValid(self.focus) and self.isActiveWindow():
            self.focus.setFocus()
        self.focus = None
        self.statusBar().showMessage("Ready")

    def fail(self, message):
        QMessageBox.warning(self, APP_NAME, message)

    def closeEvent(self, event):
        if self.worker is not None:
            self.statusBar().showMessage("Wait for the current operation to finish.")
            event.ignore()
        elif self.arrangement.recording:
            self.statusBar().showMessage("Stop the recording before closing.")
            event.ignore()
        elif not self.may_discard():
            event.ignore()
        else:
            self.remove_autosave()
            self.autosave_lock.unlock()
            self.session_enabled = False
            self.clock.stop()
            self.designer_updates.cancel()
            self.arrangement.library.stop_downloads()
            self.arrangement.close_detached()
            self.arrangement.close_recording_panel()
            self.arrangement.close_audio()
            self.job_manager.close()
            self.preview.stop()
            super().closeEvent(event)









