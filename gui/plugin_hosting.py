"""VST3 and Audio Unit plug-ins of other makers: they stand in the insert slots like the built-in effects."""

from functools import partial
from pathlib import Path
from time import monotonic
from uuid import uuid4

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import QFileDialog, QInputDialog

from audio.engine_graph import places
from audio.engine_plugins import enlist, register, registered
from audio.engine_process import BEGIN, CHANGE, END, LATENCY_CHANGED, plugin_touches
from audio.plugin_catalog import SUFFIXES, PluginCatalog, standard_folders
from audio.sound_instruments import SOUND_EFFECTS, sound_effect
from gui.automation_writing import INSTRUMENT, automation_mode
from gui.plugin_manager import PluginManager, PluginPicker
from gui.worker import Worker
from models.arrangement import MAX_INSERTS
from models.processing import Effect

LOAD_PATIENCE = 300  # seconds until a plug-in that was asked for has to be there
MENU_ROOM = 24  # more plug-ins than this are sorted by maker


class PluginHosting:
    """Mixin for ArrangementView."""

    def init_hosting(self):
        self.awaited = None  # (plug-in, deadline) whose window opens as soon as it is loaded
        self.last_touched = None  # (track, parameter)
        self.preparing_sound = None  # the worker that opens the device

    # ------------------------------------------------------------- places
    def hosted(self):
        """(target, slot, plug-in, place in the engine) of every plug-in in the project."""
        def chain(target, owner, effects):
            for slot, (effect, place) in enumerate(zip(effects, places(owner, effects))):
                if effect.plugin is not None:
                    yield target, slot, effect.plugin, place

        for row, track in enumerate(self.model.tracks):
            uid = track.uid or row
            if track.plugin_instrument is not None:
                yield ("track", row), INSTRUMENT, track.plugin_instrument, (("track", uid), "instrument")
            yield from chain(("track", row), ("track", uid), track.effects)
            for group, drum in track.drum_mix.items():
                yield from chain(("drum", (row, group)), ("drum", uid, group), drum.effects)
        for name, bus in self.model.groups.items():
            yield from chain(("bus", name), ("bus", name), bus.effects)
        yield from chain(("master", None), ("output",), self.model.master_effects)

    def running_plugin(self, spec):
        """The instance of a plug-in that sounds, or None while the engine does not play it."""
        place = next((place for _, _, plugin, place in self.hosted() if plugin is spec), None)
        return None if place is None else self.project_sound.plugin(spec, place)

    def anchor_plugins(self):
        """Give tracks with plug-ins a name of their own, so that moving a track does not load them again."""
        for target, _, _, _ in self.hosted():
            if target[0] in ("track", "drum"):
                track = self.model.tracks[target[1] if target[0] == "track" else target[1][0]]
                track.uid = track.uid or uuid4().hex

    def collect_plugin(self, spec):
        """Take over the setting of one plug-in before it is closed, so that it comes back as it was."""
        if spec is not None and not self.project_sound.plugins_busy and (loaded := self.running_plugin(spec)) is not None:
            spec.state = loaded.read_state()

    def collect_plugins(self, *targets):
        """Take over what was changed in the windows of plug-ins, before the project is saved, exported or copied from.
        An edit of the given channels does not wait for a plug-in that is just loading."""
        if targets and self.project_sound.plugins_busy:
            return
        for target, _, spec, place in list(self.hosted()):
            if (not targets or target in targets) and (loaded := self.project_sound.plugin(spec, place)) is not None:
                spec.state = loaded.read_state()

    def plugin_missing(self, spec):
        path = registered(self.window.workstation.samples).get(spec.plugin_id)
        return not path or not Path(path).exists()

    # ------------------------------------------------------------- windows
    def open_hosted(self, spec):
        """Show the window of a plug-in. One that is still loading follows as soon as it is ready."""
        if not spec.enabled:
            self.window.fail(f"{spec.name} is off.")
            return
        if not self.project_sound.ready:
            self.awaited = spec, monotonic() + LOAD_PATIENCE
            self.window.statusBar().showMessage(f"Loading {spec.name}…")
            self.prepare_sound(self.window.fail)
            return
        try:
            self.attach_sound()
            loaded = self.running_plugin(spec)
            if loaded is None:
                self.awaited = spec, monotonic() + LOAD_PATIENCE
                self.window.statusBar().showMessage(f"Loading {spec.name}…")
                self.update_playing_effects()
            else:
                self.show_window(loaded)
        except (ValueError, RuntimeError, OSError) as exc:
            self.window.fail(str(exc))

    def show_window(self, loaded):
        """A plug-in may take its time to build its window. Neither the sound nor the application waits for it."""
        worker = Worker(loaded.show_editor)
        worker.signals.error.connect(self.window.fail, Qt.ConnectionType.QueuedConnection)
        self.opening_window = worker  # keeps its signals alive
        QThreadPool.globalInstance().start(worker)

    def follow_plugins(self):
        """Called with every display tick."""
        if self.awaited is not None:
            spec, deadline = self.awaited
            if (loaded := self.running_plugin(spec)) is not None or monotonic() > deadline:
                self.awaited = None
                if loaded is not None:
                    self.note_outputs()
                    self.window.statusBar().showMessage("Ready")
                    self.show_window(loaded)
        if touches := plugin_touches():
            self.take_touches(touches)
        self.note_outputs()

    def note_outputs(self):
        """An instrument tells the names of its outputs once it is loaded. Each can have a strip of its own."""
        for row, track in enumerate(self.model.tracks):
            spec = track.plugin_instrument
            if spec is None:
                continue
            loaded = self.project_sound.plugin(spec, (("track", track.uid or row), "instrument"))
            if loaded is None or (loaded.outputs, loaded.spare) == (spec.outputs, spec.spare):
                continue

            def note(model, key=spec.plugin_id, loaded=loaded):
                for other in model.tracks:
                    if other.plugin_instrument is not None and other.plugin_instrument.plugin_id == key:
                        other.plugin_instrument.outputs, other.plugin_instrument.spare = list(loaded.outputs), list(loaded.spare)

            self.window.note_fact(note)
            self.show_channels()

    # ------------------------------------------------------------- controls
    def take_touches(self, touches):
        """Movements in the window of a plug-in become automation in Touch and Latch, and one undo step otherwise."""
        running = {loaded.key: (target, slot, spec, loaded) for target, slot, spec, place in self.hosted()
                   if (loaded := self.project_sound.plugin(spec, place)) is not None}
        for number, what, control, value in touches:
            if number not in running:
                continue
            target, slot, spec, loaded = running[number]
            if what == LATENCY_CHANGED:
                loaded.latency = round(value)
                self.update_playing_effects()
                continue
            if control >= len(loaded.controls):
                continue
            name, known = loaded.control(control, value)
            track = self.model.tracks[target[1]] if target[0] == "track" else None
            if track is not None:
                self.last_touched = track, (slot, name)
                if what == BEGIN:
                    self.touched_hosted(track, slot, name)
            writes = track is not None and self.playback is not None and automation_mode(track) in ("touch", "latch")
            if what == BEGIN:
                self.begin_mix_gesture(spec)
                if writes and name not in spec.controls:
                    self.remember_control(spec, name, known)
            if writes and self.mix_gesture is spec and what in (BEGIN, CHANGE):
                self.write_automation(track, (slot, name), known.value)
            if what == END and self.mix_gesture is spec:
                if not writes:
                    if name in spec.controls:
                        spec.controls[name] = known
                    spec.state = loaded.read_state()
                self.end_mix_gesture(spec)

    @staticmethod
    def remember_control(spec, name, control):
        spec.controls = {**spec.controls, name: control}

    def hosted_controls(self, track, slot):
        """[(id, name)] of every control of a plug-in that can be automated, or of those the project knows."""
        spec = track.plugin_instrument if slot == INSTRUMENT else track.effects[slot].plugin
        loaded = self.running_plugin(spec)
        if loaded is None:
            return [(name, control.name) for name, control in spec.controls.items()]
        return [(control["id"], control["name"]) for control in loaded.controls if control["automatable"]]

    def show_hosted_control(self, track, slot, name):
        """Show the lane of a control. The project remembers its name and where it stands."""
        spec = track.plugin_instrument if slot == INSTRUMENT else track.effects[slot].plugin
        if name not in spec.controls and (loaded := self.running_plugin(spec)) is not None:
            _, control = loaded.control(loaded.numbers[name])
            self.change(lambda: self.remember_control(spec, name, control), live=True)
        if name in spec.controls:
            self.show_parameter((slot, name))

    # ------------------------------------------------------------- inserting
    def fill_hosted_menu(self, menu, instrument, choose):
        """The plug-ins of this computer. `choose` receives the plug-in."""
        samples = self.window.workstation.samples

        def pick(path, plugin):
            try:
                choose(enlist(samples, path, plugin))
            except (OSError, ValueError) as exc:
                self.window.fail(str(exc))

        found = PluginCatalog.of(samples).usable(instrument)
        makers = {}
        for path, plugin in found:
            makers.setdefault(plugin["maker"] or "Other", []).append((path, plugin))
        for maker in sorted(makers, key=str.casefold):
            section = menu if len(found) <= MENU_ROOM else menu.addMenu(maker)
            for path, plugin in makers[maker]:
                section.addAction(plugin["name"], lambda path=path, plugin=plugin: pick(path, plugin))
        menu.addSeparator()
        if len(found) > MENU_ROOM:
            menu.addAction("Search…", lambda: self.search_hosted(instrument, pick))
        menu.addAction("Choose File…", lambda: self.choose_hosted_file(instrument, choose))
        menu.addAction("Plug-in Manager…", lambda: PluginManager(self).exec())

    def fill_sound_effects(self, menu, target, index):
        """The effects that come with the program. They need no scan before."""
        for group, effects in SOUND_EFFECTS.items():
            section = menu.addMenu(group)
            section.setToolTipsVisible(True)
            for name, purpose in effects.items():
                section.addAction(name, partial(self.insert_sound_effect, target, index, name)).setToolTip(purpose)

    def insert_sound_effect(self, target, index, name):
        window = self.window
        window.start(f"Loading {name} (VST3)…", lambda: sound_effect(window.workstation, name),
                     lambda spec: self.insert_hosted(target, index, spec))

    def search_hosted(self, instrument, pick):
        picker = PluginPicker(self, self, instrument)
        picker.exec()
        if picker.chosen is not None:
            pick(*picker.chosen)

    def choose_hosted_file(self, instrument, choose):
        folder = next((folder for folder in standard_folders() if folder.is_dir()), Path.home())
        plugin_filter = "Plug-ins (*.vst3 *.component)" if len(SUFFIXES) > 1 else "VST3 Plug-ins (*.vst3)"
        path, _ = QFileDialog.getOpenFileName(self, "Add a plug-in", str(folder), plugin_filter)
        if not path:
            return
        # A bundle is a folder. The chosen file lies somewhere inside it.
        path = next((folder for folder in Path(path).parents if folder.suffix == ".vst3"), Path(path))
        try:
            spec, found = register(self.window.workstation.samples, path)
            if found != instrument:
                raise ValueError(f"{spec.name} is {'an instrument' if found else 'an effect'}.")
        except (ValueError, RuntimeError, OSError) as exc:
            self.window.fail(str(exc))
            return
        choose(spec)

    def insert_hosted(self, target, index, spec):
        """Put a plug-in into a slot. A missing one of the same name gets its place, so its settings are kept."""
        effects = list(self.effects_of(target))
        old = effects[index].plugin if index < len(effects) else None
        self.collect_plugin(old)
        if old is not None and old.name == spec.name and self.plugin_missing(old):
            spec = old.model_copy(update={"plugin_id": spec.plugin_id})
            effects[index] = effects[index].model_copy(update={"plugin": spec})
        else:
            effect = Effect(kind="external", mix=1, plugin=spec)
            if index < len(effects):
                effects[index] = effect
            elif len(effects) < MAX_INSERTS:
                effects.append(effect)
                index = len(effects) - 1
            else:
                self.window.fail(f"A channel can hold up to {MAX_INSERTS} plug-ins.")
                return
        self.set_effects(target, effects)
        self.open_hosted(self.effects_of(target)[index].plugin)

    def insert_instrument(self, row, spec):
        track = self.model.tracks[row]
        old = track.plugin_instrument
        self.collect_plugin(old)
        if old is not None and old.name == spec.name and self.plugin_missing(old):
            spec = old.model_copy(update={"plugin_id": spec.plugin_id})
        self.change(lambda: setattr(track, "plugin_instrument", spec))
        self.open_hosted(spec)

    # ------------------------------------------------------------- settings
    def fill_hosted_settings(self, menu, spec):
        """Settings that come with a plug-in and those the user saved."""
        group, loaded = f"plugin-{spec.plugin_id}", self.running_plugin(spec)
        store = self.settings_store

        def renew(action):
            """A new setting is one undo step."""
            self.collect_plugins()
            self.window.checkpoint()
            try:
                action()
            except (ValueError, OSError, IndexError, AttributeError) as exc:
                self.window.fail(str(exc))
            self.window.checkpoint()

        def program(number):
            loaded.choose_program(number)
            spec.state = loaded.read_state()

        def load(name):
            spec.state = store.load(group, name)[0].plugin.state
            if loaded is not None:
                loaded.write_state(spec.state)
                self.update_playing_effects()

        def save():
            name, ok = QInputDialog.getText(self, "Save Setting", "Name")
            if ok and name.strip():
                self.collect_plugins()
                try:
                    store.save(group, name, [Effect(kind="external", mix=1, plugin=spec.model_copy(
                        update={"parameter_automation": {}}))])
                except OSError as exc:
                    self.window.fail(str(exc))

        if any(track.plugin_instrument is spec for track in self.model.tracks):
            action = menu.addAction("Send MPE", lambda: self.change(lambda: setattr(spec, "mpe", not spec.mpe)))
            action.setToolTip("Every note gets a channel of its own with its bend, pressure and slide. The plug-in must understand MPE.")
            action.setCheckable(True)
            action.setChecked(spec.mpe)
            menu.addSeparator()
        programs = loaded.programs if loaded is not None else []
        for first in range(0, len(programs), 32):
            section = menu if len(programs) <= 32 else menu.addMenu(f"{first + 1} – {min(len(programs), first + 32)}")
            for number, name in enumerate(programs[first:first + 32], first):
                section.addAction(name or f"Setting {number + 1}", lambda number=number: renew(lambda: program(number)))
        saved = store.names(group)
        if programs and saved:
            menu.addSeparator()
        for name in saved:
            menu.addAction(name, lambda name=name: renew(lambda: load(name)))
        if programs or saved:
            menu.addSeparator()
        menu.addAction("Save Setting As…", save).setEnabled(loaded is not None)
        if saved:
            remove = menu.addMenu("Delete Setting")
            for name in saved:
                remove.addAction(name, lambda name=name: store.delete(group, name))
