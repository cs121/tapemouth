"""Track and channel strip commands: tracks, instruments, inserts, sends, buses and automation."""

from functools import partial
from uuid import uuid4

from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QInputDialog, QMenu

from app.theme import PALETTE
from audio.arrangement import render_order, side_chain_sources
from audio.engine_session import render_arrangement
from audio.patches import PATCHES
from audio.renderer import wav_bytes
from gui.automation_writing import INSTRUMENT, control_label, curve_of, device, device_kind, hosted_control, store_curve
from gui.drum_designer import edit_drum_kit, import_sfz
from gui.effect_body import STYLE_NAMES
from gui.icons import icon
from gui.plugin_window import PluginWindow
from gui.plugins import channel_settings, effect_name, new_effect
from gui.region_editing import isolated
from gui.track_icons import TRACK_ICONS
from models.arrangement import (
    BUSES, MAX_ALTERNATIVES, MAX_AUTOMATION_POINTS, MAX_INSERTS, MAX_TRACKS, MAX_VCAS, AudioTrack, GroupBus, MidiClip, TrackAlternative,
    NEUTRAL, DrumChannel, VcaFader, overlaid,
)
from models.instrument import Instrument
from models.midi_fx import MAX_MIDI_FX, MIDI_FX_NAMES, MidiFx
from models.preset import ExportSettings
from models.processing import EFFECT_FIELDS, shown_fields
from services.sound_library import available_patches

HALL_SIZES = (("Closet", 0.05), ("Room", 0.15), ("Chamber", 0.3), ("Hall", 0.6), ("Cathedral", 1.2), ("Cavern", 2.0))


def fill_color_menu(menu, choose):
    for index, color in enumerate(PALETTE):
        swatch = QPixmap(14, 14)
        swatch.fill(QColor(color))
        menu.addAction(QIcon(swatch), f"Color {index + 1}", lambda index=index: choose(index))
    menu.addSeparator()
    menu.addAction("Automatic", lambda: choose(None))


class ChannelEditing:
    """Mixin for ArrangementView. A target is ("track", row), ("drum", (row, group)), ("bus", key),
    ("master", None) or ("region", row, index)."""

    # ---------------------------------------------------------------- tracks
    def track_room(self, count=1):
        if len(self.model.tracks) + count > MAX_TRACKS:
            self.window.fail(f"A project can hold up to {MAX_TRACKS} tracks.")
            return False
        return True

    def add_track(self):
        number = 1 + sum(track.kind == "audio" for track in self.model.tracks)
        self.insert_tracks([AudioTrack(name=f"Audio {number}")])

    def add_instrument_track(self, instrument=None, effects=(), name=None, *, plugin=None):
        if plugin is not None:
            instrument = Instrument(patch=plugin.name[:80])
        if instrument is None:
            instrument, effects = PATCHES["Keys"][0]
        self.insert_tracks([AudioTrack(name=(name or instrument.patch)[:100], kind="instrument",
                                       instrument=instrument.model_copy(deep=True), plugin_instrument=plugin,
                                       effects=[effect.model_copy(deep=True) for effect in effects])])

    def insert_tracks(self, tracks):
        """Insert below the selected track and select the first new track."""
        if not self.track_room(len(tracks)):
            return
        row = self.selection[0] + 1 if self.track() is not None else len(self.model.tracks)

        def add():
            self.model.tracks[row:row] = tracks
            self.anchor_plugins()
            self.select(row, -1)
            self.reveal_selection()

        self.change(add)

    def duplicate_track(self, with_regions=False):
        if self.track() is not None:
            self.collect_plugins(("track", self.selection[0]))
            copy = self.track().model_copy(deep=True, update={"uid": ""})
            if not with_regions:
                copy.clips = []
                copy.cells = {}
            self.insert_tracks([copy])

    def remove_track(self):
        row = self.selection[0]
        if self.track() is None:
            return

        self.collect_plugins(("track", row))

        def remove():
            self.close_plugins(("track", row))
            self.model.tracks.pop(row)
            self.select(min(row, len(self.model.tracks) - 1), -1)

        self.change(remove)

    def remove_unused_tracks(self):
        keep = [track for track in self.model.tracks if track.every_clip]
        if len(keep) < len(self.model.tracks):
            def remove():
                self.close_plugins()
                self.model.tracks[:] = keep
                self.select(min(self.selection[0], len(keep) - 1), -1)
            self.change(remove)

    def move_track(self, row, target):
        """Move a track in front of the track at `target`."""
        if target in (row, row + 1):
            return

        def move():
            self.close_plugins()
            track = self.model.tracks.pop(row)
            position = target - (target > row)
            self.model.tracks.insert(position, track)
            self.join_stack(position)
            self.select(position, -1)

        self.change(move)

    def join_stack(self, row):
        """A track dropped between the members of a stack joins it. One dropped away from them leaves its stack."""
        track, stack_of = self.model.tracks[row], self.timeline.stack_of
        above = stack_of(row - 1) if row else None
        below = stack_of(row + 1) if row + 1 < len(self.model.tracks) else None
        own = stack_of(row)
        if above is not None and above == below:
            track.group = above
        elif own is not None and own not in (above, below) and any(
                other.group == own for other in self.model.tracks if other is not track):
            track.group = None

    def select_track(self, row):
        """Select a track. Its regions stay selected only when they lie on it."""
        if row != self.selection[0]:
            self.select(row, -1)
        self.mixer.reveal(row)

    def step_track(self, direction):
        if self.model.tracks:
            rows = self.timeline.shown_rows()
            following = [row for row in rows if (row - self.selection[0]) * direction > 0]
            if following:
                self.select(min(following) if direction > 0 else max(following), -1)
            self.reveal_selection()

    def hide_track(self):
        """Hide the selected track, or bring it back while hidden tracks are shown. It keeps playing."""
        track, row = self.track(), self.selection[0]
        if track is None:
            return

        def switch():
            track.hidden = not track.hidden
            rows = self.timeline.shown_rows()
            if row not in rows:
                self.select(min(rows, key=lambda other: abs(other - row), default=-1), -1)

        self.change(switch, live=True)
        if track.hidden:
            self.window.statusBar().showMessage(f"{track.name} is hidden and still plays. Press H to show hidden tracks.")

    def toggle_hidden_tracks(self):
        self.timeline.show_hidden = not self.timeline.show_hidden
        if self.track() is not None and self.selection[0] not in self.timeline.shown_rows():
            self.select(next(iter(self.timeline.shown_rows()), -1), -1)
        self.refresh()
        count = sum(track.hidden for track in self.model.tracks)
        self.window.statusBar().showMessage(
            f"Hidden tracks are {'shown' if self.timeline.show_hidden else 'hidden'} ({count})")

    def unhide_tracks(self):
        if any(track.hidden for track in self.model.tracks):
            self.change(lambda: [setattr(track, "hidden", False) for track in self.model.tracks], live=True)

    def rename_track(self, row, text):
        text = text.strip()[:100]
        if text and text != self.model.tracks[row].name:
            self.change(lambda: setattr(self.model.tracks[row], "name", text), live=True)

    def rename_target(self, target):
        kind, key = target
        if kind not in ("track", "bus", "vca"):
            return
        name, ok = QInputDialog.getText(self, "Rename Channel", "Name", text=self.target_name(target))
        if ok and kind == "track":
            self.rename_track(key, name)
        elif ok and kind == "vca":
            self.change(lambda: self.store_vca(key, {"name": name.strip()[:40]}), live=True)
        elif ok:
            self.set_bus(key, {"name": name.strip()[:40]})

    def color_tracks(self, color):
        if self.selected_clips:
            self.color_regions(color)
        elif self.track() is not None:
            self.change(lambda: setattr(self.track(), "color", color), live=True)

    def icon_menu(self, row):
        track = self.model.tracks[row]

        def choose(name):
            if track.icon != name:
                self.change(lambda: setattr(track, "icon", name), live=True)

        menu = QMenu(self)
        automatic = menu.addAction("Automatic", partial(choose, ""))
        automatic.setCheckable(True)
        automatic.setChecked(not track.icon)
        menu.addSeparator()
        for name in TRACK_ICONS:
            label = "FX" if name == "fx" else name.title()
            action = menu.addAction(icon(name), label, partial(choose, name))
            if track.icon == name:
                font = action.font()
                font.setBold(True)
                action.setFont(font)
        menu.addSeparator()
        fill_color_menu(menu.addMenu("Color"), lambda color: self.change(
            lambda: setattr(self.model.tracks[row], "color", color), live=True))
        return menu

    def group_rows(self, row):
        """The tracks that a fader or switch on `row` moves along, itself first."""
        selected = getattr(self, "selected_tracks", set())
        if len(selected) > 1 and row in selected:
            return [row, *(sorted(r for r in selected if r != row and 0 <= r < len(self.model.tracks)))]
        group = self.model.tracks[row].mix_group
        others = [other for other, track in enumerate(self.model.tracks) if other != row and track.mix_group == group]
        return [row, *(others if group and not self.group_clutch else ())]

    def toggle_group_clutch(self):
        self.group_clutch = not self.group_clutch
        self.window.statusBar().showMessage("Group clutch on: groups are ignored" if self.group_clutch
                                            else "Group clutch off")

    def set_group(self, row, group):
        if self.model.tracks[row].mix_group != group:
            self.change(lambda: setattr(self.model.tracks[row], "mix_group", group), live=True)

    # ---------------------------------------------------------- alternatives
    def swap_alternative(self, track, index):
        track.alternatives[track.alternative].clips = track.clips
        track.clips = track.alternatives[index].clips
        track.alternatives[index].clips = []
        track.alternative = index

    def choose_alternative(self, row, index):
        """Swap the regions of a track for those of another alternative. The channel strip stays."""
        track = self.model.tracks[row]
        if index == track.alternative or self.recording:
            return

        def switch():
            self.swap_alternative(track, index)
            self.select(row, -1)

        self.change(switch)

    def new_alternative(self, row, copy=False):
        track = self.model.tracks[row]
        if self.recording or len(track.alternatives) >= MAX_ALTERNATIVES:
            return

        def add():
            if not track.alternatives:
                track.alternatives = [TrackAlternative(name="A")]
                track.alternative = 0
            used = {other.name for other in track.alternatives}
            name = next(letter for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if letter not in used)
            clips = [clip.model_copy(deep=True) for clip in track.clips] if copy else []
            track.alternatives.append(TrackAlternative(name=name, clips=clips))
            self.swap_alternative(track, len(track.alternatives) - 1)
            self.select(row, -1)

        self.change(add)

    def rename_alternative(self, row):
        track = self.model.tracks[row]
        active = track.alternatives[track.alternative]
        name, ok = QInputDialog.getText(self, "Rename Alternative", "Name", text=active.name)
        if ok and (name := name.strip()[:40]):
            self.change(lambda: setattr(active, "name", name), live=True)

    def remove_alternatives(self, row):
        """Delete the inactive alternatives."""
        def remove():
            self.model.tracks[row].alternatives, self.model.tracks[row].alternative = [], 0
        self.change(remove, live=True)

    def fill_alternatives(self, menu, row):
        track = self.model.tracks[row]
        for index, other in enumerate(track.alternatives):
            action = menu.addAction(other.name, partial(self.choose_alternative, row, index))
            action.setCheckable(True)
            action.setChecked(index == track.alternative)
        menu.addSeparator()
        room = len(track.alternatives) < MAX_ALTERNATIVES
        menu.addAction("New", partial(self.new_alternative, row)).setEnabled(room)
        menu.addAction("Duplicate", partial(self.new_alternative, row, True)).setEnabled(room)
        menu.addAction("Rename…", partial(self.rename_alternative, row)).setEnabled(bool(track.alternatives))
        menu.addAction("Delete Inactive", partial(self.remove_alternatives, row)).setEnabled(bool(track.alternatives))

    def fill_group_menu(self, menu, row):
        for group in range(9):
            names = [track.name for track in self.model.tracks if group and track.mix_group == group]
            action = menu.addAction(("No Group" if not group else f"Group {group}")
                                    + (f"   {', '.join(names[:3])}{'…' if len(names) > 3 else ''}" if names else ""),
                                    partial(self.set_group, row, group))
            action.setCheckable(True)
            action.setChecked(self.model.tracks[row].mix_group == group)

    def group_menu(self, row, position):
        menu = QMenu(self)
        self.fill_group_menu(menu, row)
        menu.addSeparator()
        self.fill_vca_menu(menu.addMenu("VCA"), row)
        menu.exec(position)

    def toggle(self, row, key):
        state = not getattr(self.model.tracks[row], key)

        def apply():
            for member in self.group_rows(row):
                setattr(self.model.tracks[member], key, state)

        self.change(apply, live=True)

    def clear_switches(self, key):
        """Turn off every solo or mute at once."""
        if any(getattr(channel, key) for track in self.model.tracks for channel in (track, *track.drum_mix.values())):
            def clear():
                for track in self.model.tracks:
                    setattr(track, key, False)
                    track.drum_mix = {group: drum.model_copy(update={key: False}) for group, drum in track.drum_mix.items()}
            self.change(clear, live=True)

    # ---------------------------------------------------------------- mixing
    def begin_mix_gesture(self, token):
        try:
            self.window.checkpoint()
        except ValueError as exc:
            self.window.fail(str(exc))
            return
        self.mix_gesture = token

    def end_mix_gesture(self, token):
        if token is self.mix_gesture and token is not None:
            self.finish_automation()
            self.mix_gesture = None
            self.window.checkpoint()

    def gesture_change(self, action, token, live=True):
        """Apply a change; changes inside a running gesture share one undo step."""
        if token is None or token is not self.mix_gesture:
            self.change(action, live=live)
            return
        action()
        if live:
            self.update_controls()
        else:
            self.update_playing_effects()
        self.show_channels()

    def set_mix_value(self, row, field, value, token):
        if row is not None and field == "gain_db" and len(rows := self.group_rows(row)) > 1:
            step = value - self.shown_value(self.model.tracks[row], "volume")
            places = [(member, self.shown_value(self.model.tracks[member], "volume") + step) for member in rows[1:]]
            self.set_one_value(row, field, value, token)
            for member, place in places:
                self.set_one_value(member, field, round(max(-80, min(12, place)), 2), token)
        else:
            self.set_one_value(row, field, value, token)

    def set_one_value(self, row, field, value, token):
        target, field = (self.model, "master_db") if row is None else (self.model.tracks[row], field)
        if row is not None and token is not None and token is self.mix_gesture:
            if self.write_automation(target, "volume" if field == "gain_db" else field, value):
                self.show_channels()
                return
            if field == "gain_db":
                # A fader that follows its curve shows the sum; moving it shifts the whole curve.
                value = round(max(-80, min(12, value + target.gain_db - self.shown_value(target, "volume"))), 2)
        if getattr(target, field) != value:
            self.gesture_change(lambda: setattr(target, field, value), token)

    def set_track_value(self, row, field, value):
        self.set_mix_value(row, field, value, None)

    def set_channel_value(self, target, field, value, token):
        kind, key = target
        self.touched_channel(target, field)
        if kind == "track":
            self.set_mix_value(key, field, value, token)
        elif kind == "master":
            self.set_mix_value(None, field, value, token)
        elif kind == "drum":
            if getattr(self.drum(key), field) != value:
                self.gesture_change(lambda: self.store_drum(key, {field: value}), token)
        elif kind == "hall":
            if self.model.reverb_return_db != value:
                self.gesture_change(lambda: setattr(self.model, "reverb_return_db", value), token, live=False)
        elif kind == "vca":
            if self.vca(key).gain_db != value:
                self.gesture_change(lambda: self.store_vca(key, {"gain_db": value}), token)
        elif self.bus(key).gain_db != value:
            self.gesture_change(lambda: self.store_bus(key, {"gain_db": value}), token, live=False)

    # ------------------------------------------------------------- drum strips
    def drum(self, key):
        """The channel of a group of drums. `key` is (row, group)."""
        return self.model.tracks[key[0]].drum_mix.get(key[1]) or DrumChannel()

    def store_drum(self, key, update):
        track = self.model.tracks[key[0]]
        track.drum_mix = track.drum_mix | {key[1]: self.drum(key).model_copy(update=update)}

    def toggle_drum(self, key, field):
        self.change(lambda: self.store_drum(key, {field: not getattr(self.drum(key), field)}), live=True)

    def toggle_drum_strips(self, row):
        """Show or hide a strip for each drum. They keep working while they are hidden."""
        track = self.model.tracks[row]

        def toggle():
            track.drums_open = not track.drums_open
            if track.drums_open:
                track.drum_mix = {group: track.drum_mix.get(group) or DrumChannel() for group in track.mixer_groups}
            elif all(channel == DrumChannel() for channel in track.drum_mix.values()):
                track.drum_mix = {}  # nothing was changed, so the kit is one channel again

        for group in track.drum_mix:
            self.close_plugins(("drum", (row, group)))
        self.change(toggle)
        if track.drums_open and self.current_panel() != "mixer":  # the arrow is on the strip of the inspector as well
            self.show_panel("mixer")

    # ------------------------------------------------------------ VCA faders
    def vca(self, number):
        return self.model.vcas.get(number, VcaFader())

    def vca_name(self, number):
        return self.vca(number).name or f"VCA {number}"

    def store_vca(self, number, update):
        self.model.vcas = self.model.vcas | {number: self.vca(number).model_copy(update=update)}

    def set_vca(self, row, number):
        if self.model.tracks[row].vca != number:
            self.change(lambda: setattr(self.model.tracks[row], "vca", number), live=True)

    def fill_vca_menu(self, menu, row):
        for number in range(MAX_VCAS + 1):
            action = menu.addAction(self.vca_name(number) if number else "No VCA", partial(self.set_vca, row, number))
            action.setCheckable(True)
            action.setChecked(self.model.tracks[row].vca == number)

    def vca_menu(self, row, position):
        menu = QMenu(self)
        self.fill_vca_menu(menu, row)
        menu.exec(position)

    # ----------------------------------------------------------------- buses
    def bus(self, key):
        return self.model.groups.get(key, GroupBus())

    def bus_name(self, key):
        return self.bus(key).name or f"Bus {BUSES.index(key) + 1}"

    def store_bus(self, key, update):
        self.model.groups = self.model.groups | {key: self.bus(key).model_copy(update=update)}

    def set_bus(self, key, update):
        self.change(lambda: self.store_bus(key, update))

    def set_bus_output(self, letter, pair):
        self.set_bus(letter, {"output_pair": pair, "output_bus": None})

    def set_bus_output_bus(self, letter, target_bus):
        if target_bus == letter:
            return
        # Reject cycles before mutating.
        seen = {letter}
        cur = target_bus
        while cur is not None:
            if cur in seen:
                self.window.fail(f"Cannot route Bus {letter} to Bus {target_bus}: that creates a feedback cycle.")
                return
            seen.add(cur)
            cfg = self.model.groups.get(cur)
            cur = cfg.output_bus if cfg is not None else None
        self.set_bus(letter, {"output_bus": target_bus, "output_pair": None})

    def set_output(self, row, bus):
        if self.model.tracks[row].group != bus:
            self.change(lambda: setattr(self.model.tracks[row], "group", bus))

    def set_send(self, row, bus, level, replaces=None):
        """Add, move or (with level None) remove a send. `bus` is a letter or "hall"."""
        track = self.model.tracks[row]
        sends, hall = dict(track.sends), track.reverb_send
        for key in {bus if level is None else replaces} - {None}:
            hall = 0 if key == "hall" else hall
            sends.pop(key, None)
        if level is not None:
            if bus == "hall":
                hall = level
            else:
                sends[bus] = level
        early = [key for key in dict.fromkeys(bus if key == replaces else key for key in track.pre_sends) if key in sends]

        def apply():
            track.sends, track.reverb_send, track.pre_sends = sends, hall, early

        self.change(apply)

    def set_pre_fader(self, row, bus, on):
        track = self.model.tracks[row]
        early = [key for key in track.pre_sends if key != bus] + ([bus] if on else [])
        self.change(lambda: setattr(track, "pre_sends", early))

    def set_send_level(self, row, bus, level, token):
        track = self.model.tracks[row]
        self.touched_send(row, bus)
        level = max(0.001, round(level, 3))
        if bus == "hall":
            self.gesture_change(lambda: setattr(track, "reverb_send", level), token, live=False)
        elif bus is not None:
            self.gesture_change(lambda: setattr(track, "sends", track.sends | {bus: level}), token, live=False)

    # --------------------------------------------------------------- effects
    def effect_owner(self, target):
        kind, *place = target
        if kind == "track":
            return self.model.tracks[place[0]] if place[0] < len(self.model.tracks) else None
        if kind == "drum":
            return self.drum(place[0]) if place[0][0] < len(self.model.tracks) else None
        if kind == "region":
            row, index = place
            clips = self.model.tracks[row].clips if row < len(self.model.tracks) else ()
            return clips[index] if index < len(clips) and not clips[index].is_midi else None
        return None

    def effects_of(self, target):
        """Insert chain of a target, or None when it cannot hold effects."""
        if target[0] == "bus":
            return self.bus(target[1]).effects
        if target[0] == "master":
            return self.model.master_effects
        owner = self.effect_owner(target)
        return None if owner is None else owner.effects

    def store_effects(self, target, effects):
        if target[0] == "bus":
            self.store_bus(target[1], {"effects": effects})
        elif target[0] == "master":
            self.model.master_effects = effects
        elif target[0] == "drum":
            self.store_drum(target[1], {"effects": effects})
        else:
            self.effect_owner(target).effects = effects

    def set_effects(self, target, effects):
        self.close_plugins(target)
        self.collect_plugins(target)

        def store():
            self.store_effects(target, [effect.model_copy(deep=True) for effect in effects])
            self.anchor_plugins()

        self.change(store)

    def set_effect(self, target, index, effect, token):
        effects = list(self.effects_of(target))
        for name in effect.parameters if self.learns() else ():
            if effect.parameter(name) != effects[index].parameter(name):
                self.touched_insert(target, effect, name)
        if token is not None and token is self.mix_gesture and self.write_effect(target, index, effect):
            self.refresh_plugins()
            return
        if effects[index] != effect:
            effects[index] = effect
            self.gesture_change(lambda: self.store_effects(target, effects), token, live=False)

    def insert_effect(self, target, index, kind, show=True):
        """Insert a plug-in, or replace the one in the slot."""
        effects = list(self.effects_of(target))
        sample_id = ""
        if kind == "convolution":
            selection = self.window.sample_selection(arrangement=True)
            if not selection:
                return
            sample_id = selection[0]
        effect = new_effect(kind, sample_id)
        if index < len(effects):
            effects[index] = effect
        elif len(effects) < MAX_INSERTS:
            index = len(effects)
            effects.append(effect)
        else:
            self.window.fail(f"A channel can hold up to {MAX_INSERTS} plug-ins.")
            return
        self.set_effects(target, effects)
        if show:
            self.open_plugin(target, index)

    def side_chain_tracks(self, target):
        """Tracks that may drive a plug-in on `target`; a track that listens to the target itself would be a loop."""
        sources = side_chain_sources(self.model)
        own = target[1] if target[0] == "track" else target[1][0] if target[0] == "drum" else None
        return [(row, track) for row, track in enumerate(self.model.tracks)
                if row != own and (own is None or own not in render_order([row], sources))]

    def set_side_chain(self, target, index, row):
        """Drive a plug-in with the audio of another track; None listens to the channel itself."""
        effects = list(self.effects_of(target))

        def apply():
            uid = ""
            if row is not None:
                track = self.model.tracks[row]
                uid = track.uid = track.uid or uuid4().hex
            effects[index] = effects[index].model_copy(update={"sidechain": uid})
            self.store_effects(target, effects)

        self.change(apply)

    def fill_side_chain(self, menu, target, index):
        menu.clear()
        used = self.effects_of(target)[index].sidechain
        for row, track in [(None, None), *self.side_chain_tracks(target)]:
            action = menu.addAction("None" if track is None else f"{row + 1}  {track.name}",
                                    partial(self.set_side_chain, target, index, row))
            action.setCheckable(True)
            action.setChecked(used == (track.uid if track is not None else "") and (track is None or bool(track.uid)))

    def set_midi_source(self, target, index, row):
        """Drive an insert plug-in with the MIDI of an instrument track; None disables MIDI input."""
        effects = list(self.effects_of(target))

        def apply():
            uid = ""
            if row is not None:
                track = self.model.tracks[row]
                uid = track.uid = track.uid or uuid4().hex
            effects[index] = effects[index].model_copy(update={"midi_source": uid})
            self.store_effects(target, effects)

        self.change(apply)

    def fill_midi_source(self, menu, target, index):
        menu.clear()
        used = self.effects_of(target)[index].midi_source
        sources = [(None, None), *((row, track) for row, track in enumerate(self.model.tracks)
                                   if track.kind == "instrument")]
        for row, track in sources:
            action = menu.addAction("None" if track is None else f"{row + 1}  {track.name}",
                                    partial(self.set_midi_source, target, index, row))
            action.setCheckable(True)
            action.setChecked(used == (track.uid if track is not None else "") and (track is None or bool(track.uid)))

    def remove_effect(self, target, index):
        effects = list(self.effects_of(target))
        self.collect_plugin(effects.pop(index).plugin)
        self.set_effects(target, effects)

    def bypass_effect(self, target, index):
        effects = self.effects_of(target)
        if index < len(effects):
            effect = effects[index]
            self.collect_plugin(effect.plugin)
            self.set_effect(target, index, effect.model_copy(update={"enabled": not effect.enabled}), None)

    def move_effect(self, source, index, target, position, copy):
        """Drag an insert to another slot; Alt copies."""
        self.collect_plugins(source, target)
        origin = list(self.effects_of(source))
        effect = origin[index]
        if source == target:
            if not copy:
                origin.pop(index)
            if len(origin) < MAX_INSERTS:
                origin.insert(min(position, len(origin)), effect.model_copy(deep=True))
                self.set_effects(target, origin)
            return
        chain = list(self.effects_of(target))
        if len(chain) >= MAX_INSERTS:
            self.window.fail(f"A channel can hold up to {MAX_INSERTS} plug-ins.")
            return
        chain.insert(min(position, len(chain)), effect.model_copy(deep=True))
        self.close_plugins(source)
        self.close_plugins(target)

        def move():
            if not copy:
                origin.pop(index)
                self.store_effects(source, origin)
            self.store_effects(target, chain)
            self.anchor_plugins()

        self.change(move)

    def open_channel_eq(self, target):
        effects = self.effects_of(target)
        index = next((number for number, effect in enumerate(effects) if effect.kind == "channel_eq"), None)
        if index is None:
            self.insert_effect(target, len(effects), "channel_eq")
        else:
            self.open_plugin(target, index)

    def open_plugin(self, target, index):
        if (plugin := self.effects_of(target)[index].plugin) is not None:
            self.open_hosted(plugin)
            return
        window = next((window for window in self.plugin_windows if (window.target, window.index) == (target, index)),
                      None)
        if window is None:
            window = PluginWindow(self, target, index)
            self.plugin_windows.append(window)
            count = len(self.plugin_windows)
            window.move(self.window.geometry().center() + self.plugin_offset * count)
        window.show()
        window.raise_()

    def playing_node(self, playback, target, index):
        """The number under which the engine runs an insert, or None while it does not."""
        mix, (kind, *place) = playback.prepared, target
        if kind == "track":
            number = place[0]
        elif kind == "drum":
            number = mix.drums.get(place[0])
        elif kind == "bus":
            number = mix.names.get(place[0])
        else:
            number = -1 if kind == "master" else None
        channels, effects = mix.buses if kind in ("bus", "master") else mix.tracks, self.effects_of(target)
        if number is None or number >= len(channels) or not effects[index].enabled:
            return None
        running, at = channels[number].effects, sum(effect.enabled for effect in effects[:index])
        return running[at].node if at < len(running) else None

    def plugin_closed(self, window):
        if window in self.plugin_windows:
            self.plugin_windows.remove(window)

    def close_plugins(self, target=None):
        for window in list(self.plugin_windows):
            belongs = target is not None and target[0] == "track" and window.target[0] == "drum" and window.target[1][0] == target[1]
            if target is None or window.target == target or belongs:
                window.close()

    def refresh_plugins(self):
        for window in list(self.plugin_windows):
            window.refresh()

    def target_name(self, target):
        kind, *place = target
        if kind == "bus":
            return self.bus_name(place[0])
        if kind == "vca":
            return self.vca_name(place[0])
        if kind == "master":
            return "Stereo Out"
        if kind == "drum":
            track = self.model.tracks[place[0][0]]
            return f"{track.name} · {track.group_name(place[0][1])}"
        return self.effect_owner(target).name

    def setting_menu(self, target, position):
        """Channel strip settings: factory chains, saved chains and copy/paste."""
        menu = QMenu(self)
        if target[0] == "hall":
            for label, size in HALL_SIZES:
                action = menu.addAction(f"{label}  ({size:g} s)", partial(self.set_project_field, "reverb_time", size))
                action.setCheckable(True)
                action.setChecked(size == self.model.reverb_time)
            menu.addSeparator()
            for style, (label, tip) in STYLE_NAMES["reverb"].items():
                action = menu.addAction(label, partial(self.set_project_field, "hall_style", style))
                action.setToolTip(tip)
                action.setCheckable(True)
                action.setChecked(style == self.model.hall_style)
            menu.exec(position)
            return
        for category, chains in channel_settings().items():
            section = menu.addMenu(category)
            for name, effects in chains.items():
                section.addAction(name, lambda effects=effects: self.set_effects(target, effects))
        if names := self.settings_store.names("channel-settings"):
            section = menu.addMenu("User Settings")
            for name in names:
                section.addAction(name, partial(self.load_setting, target, name))
        menu.addSeparator()
        menu.addAction("Copy Channel Strip Setting", lambda: self.copy_setting(target))
        paste = menu.addAction("Paste Channel Strip Setting", lambda: self.set_effects(target, self.copied_effects))
        paste.setEnabled(bool(self.copied_effects))
        menu.addAction("Save Channel Strip Setting As…", lambda: self.save_setting(target))
        menu.addAction("Reset Channel Strip", lambda: self.set_effects(target, []))
        if target[0] == "track":
            menu.addSeparator()
            menu.addAction("Edit Effect Chain…", lambda: self.edit_effects(target[1]))
        menu.exec(position)

    def copy_setting(self, target):
        self.collect_plugins()
        self.copied_effects = [effect.model_copy(deep=True) for effect in self.effects_of(target)]

    def load_setting(self, target, name):
        try:
            self.set_effects(target, self.settings_store.load("channel-settings", name))
        except (OSError, ValueError) as exc:
            self.window.fail(str(exc))

    def save_setting(self, target):
        name, ok = QInputDialog.getText(self, "Save Channel Strip Setting", "Name", text=self.target_name(target))
        if ok and name.strip():
            self.collect_plugins()
            try:
                self.settings_store.save("channel-settings", name, self.effects_of(target))
            except OSError as exc:
                self.window.fail(str(exc))

    # ----------------------------------------------------------- instruments
    def open_instrument(self, row):
        self.select_track(row)
        self.show_panel("smart")

    def edit_instrument_plugin(self, row):
        self.open_hosted(self.model.tracks[row].plugin_instrument)

    def instrument_menu(self, row, position):
        menu = QMenu(self)
        for category, patches in available_patches().items():
            section = menu.addMenu(category)
            for instrument, effects in patches:
                section.addAction(instrument.patch, partial(self.load_patch, row, instrument, effects))
        menu.addSeparator()
        menu.addAction("Sampler…", lambda: self.choose_instrument_sample(row))
        menu.addAction("Import SFZ…", lambda: import_sfz(self, row))
        if self.model.tracks[row].instrument.kind == "drums":
            menu.addAction("Edit Drum Kit…", lambda: edit_drum_kit(self, row))
        self.fill_hosted_menu(menu.addMenu("VST3 / AU"), True, partial(self.insert_instrument, row))
        if (plugin := self.model.tracks[row].plugin_instrument) is not None:
            menu.addSeparator()
            menu.addAction(f"Open {plugin.name}", lambda: self.edit_instrument_plugin(row))
            self.fill_hosted_settings(menu.addMenu("Settings"), plugin)
            action = menu.addAction("Bypass", lambda: self.change(lambda: setattr(plugin, "enabled", not plugin.enabled)))
            action.setCheckable(True)
            action.setChecked(not plugin.enabled)
            menu.addAction(f"Remove {plugin.name}", lambda: self.change(
                lambda: setattr(self.model.tracks[row], "plugin_instrument", None)))
        menu.exec(position)

    def set_midi_fx(self, row, effects):
        self.change(lambda: setattr(self.model.tracks[row], "midi_fx", effects))

    def edit_midi_fx(self, row, index, update, token):
        track = self.model.tracks[row]
        effects = [effect.model_copy(update=update) if number == index else effect
                   for number, effect in enumerate(track.midi_fx)]
        if effects != track.midi_fx:
            self.gesture_change(lambda: setattr(track, "midi_fx", effects), token, live=False)

    def midi_fx_menu(self, row, position):
        """Chain of the MIDI FX slot: open, bypass and remove its effects or add another one."""
        menu, effects = QMenu(self), self.model.tracks[row].midi_fx

        def add(kind):
            self.set_midi_fx(row, [*effects, MidiFx(kind=kind)])
            self.open_instrument(row)

        for index, effect in enumerate(effects):
            section = menu.addMenu(MIDI_FX_NAMES[effect.kind] + ("" if effect.enabled else "  (off)"))
            others = [other for other in effects if other is not effect]
            toggled = [other.model_copy(update={"enabled": not other.enabled}) if other is effect else other
                       for other in effects]
            section.addAction("Show in Smart Controls", partial(self.open_instrument, row))
            section.addAction("Bypass" if effect.enabled else "Turn On", partial(self.set_midi_fx, row, toggled))
            if index:
                order = [*effects[:index - 1], effect, effects[index - 1], *effects[index + 1:]]
                section.addAction("Move Up", partial(self.set_midi_fx, row, order))
            section.addAction("Remove", partial(self.set_midi_fx, row, others))
        if effects:
            menu.addSeparator()
        if len(effects) < MAX_MIDI_FX:
            for kind, name in MIDI_FX_NAMES.items():
                menu.addAction(name, partial(add, kind))
        menu.exec(position)

    def load_patch(self, row, instrument, effects):
        """Replace instrument and inserts. A track still named after its patch follows the new name."""
        track = self.model.tracks[row]
        self.close_plugins(("track", row))

        def load():
            if track.name == track.instrument.patch:
                track.name = instrument.patch
            track.instrument = instrument.model_copy(deep=True)
            track.plugin_instrument = None
            track.effects = [effect.model_copy(deep=True) for effect in effects]

        self.change(load)

    def edit_instrument(self, row, update, token):
        track = self.model.tracks[row]
        instrument = track.instrument.model_copy(update=update)
        if instrument != track.instrument:
            self.touched_instrument(instrument, update)
            self.gesture_change(lambda: setattr(track, "instrument", instrument), token, live=False)

    def choose_instrument_sample(self, row):
        if selection := self.window.sample_selection(arrangement=True):
            sample_id, name = selection
            track = self.model.tracks[row]
            sampler = (track.instrument.model_copy(update={"sample_id": sample_id, "sample_map": None, "patch": name[:80]})
                       if track.instrument.kind == "sampler" else self.sampler(sample_id, name))
            def load():
                track.instrument = sampler
                track.plugin_instrument = None
            self.change(load)

    @staticmethod
    def sampler(sample_id, name):
        return Instrument(kind="sampler", patch=name[:80] or "Sampler", sample_id=sample_id, volume_db=-6, sustain=1)

    def sampler_track(self, sample_id, name):
        self.add_instrument_track(self.sampler(sample_id, name), name=name)

    # ---------------------------------------------------------- track bounce
    def flatten_track(self):
        """Replace the track by its rendered audio, with the inserts printed (Logic: Bounce Track in Place)."""
        track, row = self.track(), self.selection[0]
        if track is None or not track.clips:
            return
        samples = self.window.workstation.samples
        settings = ExportSettings(bit_depth=32, tail_seconds=2 if track.effects else 0)
        source, seconds = isolated(self.model, track, {
            "gain_db": 0, "pan": 0, "volume": [], "pan_points": [], "sends": {}, "pre_sends": [], "group": None, "reverb_send": 0,
            "mute": False, "solo": False}, settings.tail_seconds)

        def render():
            data = render_arrangement(source, samples, settings, 0)[:round(seconds * settings.sample_rate)]
            sample_id = samples.import_bytes(wav_bytes(data, settings), track.name, arrangement=True)
            return self.load_clip(sample_id, track.name, 0)

        def finished(result):
            clip, peaks = result
            self.timeline.peaks[clip.source_key] = peaks
            self.close_plugins(("track", row))
            flat = track.model_copy(update={"kind": "audio", "instrument": None, "midi_fx": [], "effects": [],
                                            "clips": [clip], "plugin_instrument": None,
                                            "cells": {} if track.kind == "instrument" else track.cells,
                                            "alternatives": [], "alternative": 0})

            def apply():
                self.model.tracks[row] = flat
                self.select(row, 0)

            self.change(apply)

        self.window.start("Bouncing track in place…", render, finished)

    # ------------------------------------------------------------ automation
    def edit_automation(self, row, previous, point):
        """Move, add or (with `point` None) remove a point of the curve shown on a track. A point is (beat, value)."""
        track, parameter = self.model.tracks[row], self.timeline.parameter(row)
        curve = curve_of(track, parameter)
        keyframes = dict(curve)
        if point is not None:
            if previous is not None and point[0] != previous and point[0] in keyframes:
                return
            if previous is None and point[0] not in keyframes and len(keyframes) >= MAX_AUTOMATION_POINTS:
                self.window.fail(f"A track can hold up to {MAX_AUTOMATION_POINTS} automation points.")
                return
        if previous is not None:
            keyframes.pop(previous, None)
        if point is not None:
            keyframes[point[0]] = point[1]
        points = sorted(keyframes.items())
        if points != curve:
            self.set_curve(track, parameter, points)

    def set_curve(self, track, parameter, points):
        self.change(lambda: store_curve(track, parameter, points), live=parameter in ("volume", "pan"))

    def automation_menu(self, position):
        menu = QMenu(self)
        self.fill_automation_menu(menu)
        menu.exec(position)

    def fill_automation_menu(self, menu):
        """Parameters of the selected track; a dot marks those with a curve."""
        row, track = self.selection[0], self.track()
        current = self.timeline.automation_param if track is None else self.timeline.parameter(row)

        def add(section, label, parameter):
            written = track is not None and bool(curve_of(track, parameter))
            action = section.addAction(label + ("  ●" if written else ""), partial(self.show_parameter, parameter))
            action.setCheckable(True)
            action.setChecked(current == parameter)

        add(menu, "Volume", "volume")
        add(menu, "Pan", "pan")
        if track is None:
            return
        if self.last_touched is not None and self.last_touched[0] is track:
            slot, name = self.last_touched[1]
            label = next((label for key, label in self.hosted_controls(track, slot) if key == name), name)
            menu.addAction(f"Last Touched: {label}", partial(self.show_hosted_control, track, slot, name))
        if track.effects or track.played_plugin is not None:
            menu.addSeparator()
        if track.played_plugin is not None:
            self.fill_control_menu(menu.addMenu(track.plugin_instrument.name), add, track, INSTRUMENT)
        for slot, effect in enumerate(track.effects):
            section = menu.addMenu(f"{slot + 1}  {effect_name(effect)}")
            if effect.plugin is not None:
                add(section, control_label(effect, "mix"), (slot, "mix"))
                self.fill_control_menu(section, add, track, slot)
                continue
            for name in effect.parameters:
                hidden = name in EFFECT_FIELDS[effect.kind] and name not in shown_fields(effect) and name not in effect.parameter_automation
                if not hidden and ("." not in name or effect.bands[int(name.split(".")[0][4:])].enabled):
                    add(section, control_label(effect, name), (slot, name))
        menu.addSeparator()
        menu.addAction("Delete Automation of This Parameter", lambda: self.set_curve(
            track, current, [])).setEnabled(bool(curve_of(track, current)))

    def fill_control_menu(self, menu, add, track, slot):
        """The controls of a plug-in, those with a curve first and long lists in parts."""
        effect, controls = device(track, slot), self.hosted_controls(track, slot)
        written = [name for name in effect.parameter_automation if hosted_control(effect, name) is not None]
        for name in written:
            add(menu, control_label(effect, name), (slot, name))
        if written:
            menu.addSeparator()
        controls = [(name, label) for name, label in controls if name not in written]
        if not controls and not written:
            menu.addAction("Press Play once to load its controls").setEnabled(False)
        for first in range(0, len(controls), 30):
            part = controls[first:first + 30]
            section = menu if len(controls) <= 30 else menu.addMenu(f"{part[0][1][:24]} – {part[-1][1][:24]}")
            for name, label in part:
                section.addAction(label or "Control", partial(self.show_hosted_control, track, slot, name))

    def show_parameter(self, parameter):
        """Volume and pan show on every track, a plug-in control only on the selected one."""
        row = self.selection[0]
        if parameter in ("volume", "pan"):
            self.timeline.automation_param = parameter
            self.timeline.lane_controls.pop(row, None)
        else:
            slot, name = parameter
            self.timeline.lane_controls[row] = slot, name, device_kind(device(self.model.tracks[row], slot))
        self.timeline.redraw()

    # ------------------------------------------------------------- MIDI edit
    def merge_midi(self, row, beat, end, notes, curves):
        """Add recorded notes and wheel moves: overdub into an overlapping region or create a new one."""
        track = self.model.tracks[row]
        for index, clip in enumerate(track.clips):
            if clip.beat <= beat < clip.beat + clip.beats:
                shift = beat - clip.beat + clip.offset
                merged = clip.notes + [note.model_copy(update={"start": note.start + shift}) for note in notes]
                moved = {name: overlaid(getattr(clip, name), [(point.beat + shift, point.value) for point in points], neutral=NEUTRAL.get(name, 0.0))
                         for name, points in curves.items()}
                self.edit_clip(row, index, clip.model_copy(update={
                    **moved, "notes": merged, "beats": max(clip.beats, end - clip.beat), "loop_beats": 0}))
                self.select(row, index)
                return
        if notes:  # a wheel moved on its own only belongs into a region that is already there
            self.insert_regions([(row, MidiClip(name=track.name, beat=beat, beats=end - beat, notes=notes, **curves))])
