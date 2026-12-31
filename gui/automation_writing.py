"""Automation curves of volume, pan and plug-in controls, and writing them while the project plays (Touch and Latch).

A parameter is "volume", "pan" or, for a plug-in, the pair (insert slot, control name). The slot of a plug-in instrument
is INSTRUMENT.
"""

from functools import partial

import numpy as np
from PySide6.QtWidgets import QMenu

from gui.controls import from_fraction, to_fraction
from gui.knob_panel import FIELDS, decibels, field_label, field_text, hertz
from models.arrangement import MAX_AUTOMATION_POINTS, PanPoint, VolumePoint
from models.processing import ExternalPlugin, ParameterPoint

MODES = (("Off", "off"), ("Read", "read"), ("Touch", "touch"), ("Latch", "latch"))
EDGE = 0.02  # beats between the old curve and the first written value
INSTRUMENT = -1
RETURN = 0.25  # beats to glide back to the old curve


def automation_mode(track):
    return track.automation_mode if track.automation else "off"


def device(track, slot):
    """The insert or plug-in instrument in a slot. Both offer their controls in the same way."""
    return track.plugin_instrument if slot == INSTRUMENT else track.effects[slot]


def device_kind(effect):
    """Tells whether a slot still holds the plug-in whose control is shown."""
    if isinstance(effect, ExternalPlugin):
        return effect.plugin_id
    return effect.kind if effect.plugin is None else effect.plugin.plugin_id


def with_device(track, slot, changed):
    """The fields of a track after a device was replaced."""
    if slot == INSTRUMENT:
        return {"plugin_instrument": changed}
    return {"effects": [changed if index == slot else effect for index, effect in enumerate(track.effects)]}


def curve_of(track, parameter):
    """List of (beat, value). Volume curves are relative to the fader."""
    if parameter == "volume":
        return [(point.beat, point.gain_db) for point in track.volume]
    if parameter == "pan":
        return [(point.beat, point.pan) for point in track.pan_points]
    slot, name = parameter
    return [(point.beat, point.value) for point in device(track, slot).parameter_automation.get(name, ())]


def store_curve(track, parameter, curve):
    curve = sorted(curve)
    if parameter == "volume":
        track.volume = [VolumePoint(beat=beat, gain_db=value) for beat, value in curve]
    elif parameter == "pan":
        track.pan_points = [PanPoint(beat=beat, pan=value) for beat, value in curve]
    else:
        for field, value in with_device(track, parameter[0], with_curve(device(track, parameter[0]), parameter[1], curve)).items():
            setattr(track, field, value)


def with_curve(effect, name, curve):
    curves = {key: points for key, points in effect.parameter_automation.items() if key != name}
    if curve:
        curves[name] = [ParameterPoint(beat=beat, value=value) for beat, value in curve]
    return effect.model_copy(update={"parameter_automation": curves})


def curve_value(track, parameter, beat):
    """Automation value at a beat, or None without a curve."""
    curve = curve_of(track, parameter)
    return float(np.interp(beat, *zip(*curve))) if curve else None


def static_value(track, parameter):
    if parameter in ("volume", "pan"):
        return track.gain_db if parameter == "volume" else track.pan
    return device(track, parameter[0]).parameter(parameter[1])


def hosted_control(effect, name):
    """What the project knows about a control of a plug-in of another maker, else None."""
    plugin = effect if isinstance(effect, ExternalPlugin) else effect.plugin
    return None if plugin is None else plugin.controls.get(name)


def control_label(effect, name):
    if (control := hosted_control(effect, name)) is not None:
        return control.name
    if "." in name:
        band, field = name.split(".")
        return f"Band {int(band[4:]) + 1} {({'gain_db': 'Gain', 'q': 'Q'}.get(field, 'Frequency'))}"
    return field_label(effect, name)


class ControlScale:
    """Maps a plug-in control to the height of its automation lane, with the response curve of its knob."""

    def __init__(self, effect, name):
        self.low, self.high = effect.parameter_range(name)
        if hosted_control(effect, name) is not None:
            self.format, self.curve = "{:.0%}".format, "linear"
            return
        field = name.split(".")[-1]
        _, self.format, self.curve = {"gain_db": (None, decibels, "linear"), "q": (None, "{:.2f}".format, "log")}.get(
            field, FIELDS.get(field, (None, hertz, "log")))
        if field == name and name in FIELDS:
            self.format = field_text(effect, name)

    def fraction(self, value):
        return to_fraction(value, self.low, self.high, self.curve)

    def value(self, fraction):
        value = from_fraction(max(0, min(1, fraction)), self.low, self.high, self.curve)
        return max(self.low, min(self.high, float(f"{value:.4g}")))


def thin(samples, tolerance):
    """Drop samples that a straight line between their neighbours reproduces within the tolerance."""
    beats, values = np.array(samples).T
    keep, spans = {0, len(samples) - 1}, [(0, len(samples) - 1)]
    while spans:
        first, last = spans.pop()
        if last - first < 2:
            continue
        error = np.abs(np.interp(beats[first:last + 1], beats[[first, last]], values[[first, last]])
                       - values[first:last + 1])
        worst = first + int(error.argmax())
        if error.max() > tolerance:
            keep.add(worst)
            spans += [(first, worst), (worst, last)]
    return [samples[index] for index in sorted(keep)]


class WritePass:
    def __init__(self, track, parameter, beat, value):
        self.track, self.parameter = track, parameter
        self.value = value
        self.samples = [(beat, value)]


class AutomationWriting:
    """Mixin for ArrangementView. Volume values here are fader positions, so they include the track's own gain."""

    def init_automation(self):
        self.writing = []

    def write_pass(self, track, parameter):
        return next((item for item in self.writing if item.track is track and item.parameter == parameter), None)

    def shown_value(self, track, parameter):
        """Position of a control on screen: it follows the automation during playback."""
        if (item := self.write_pass(track, parameter)) is not None:
            return item.value
        value = static_value(track, parameter)
        if self.playback is None or not track.automation:
            return value
        automated = curve_value(track, parameter, self.current_beat())
        if automated is None:
            return value
        return max(-80, min(12, value + automated)) if parameter == "volume" else automated

    def shown_effect(self, target, slot, effect):
        """A plug-in with its controls at the positions that are heard right now."""
        if target[0] != "track" or self.playback is None:
            return effect
        track = self.model.tracks[target[1]]
        moving = {name for name, points in effect.parameter_automation.items() if points} | {
            item.parameter[1] for item in self.writing if item.track is track and item.parameter[0] == slot}
        return effect.with_parameters({name: self.shown_value(track, (slot, name)) for name in moving})

    def write_effect(self, target, slot, effect):
        """Take the changed controls of a plug-in into the automation. False if they have to change the setting."""
        if target[0] != "track":
            return False
        track = self.model.tracks[target[1]]
        before = self.shown_effect(target, slot, track.effects[slot])
        changed = [name for name in effect.parameters if effect.parameter(name) != before.parameter(name)]
        if effect.with_parameters({name: before.parameter(name) for name in changed}) != before:
            return False  # a switch or a menu
        return all([self.write_automation(track, (slot, name), effect.parameter(name)) for name in changed])

    def write_automation(self, track, parameter, value):
        """Take a control movement into the automation. False means that it changes the static value instead."""
        if self.playback is None or automation_mode(track) not in ("touch", "latch"):
            return False
        beat, item = self.current_beat(), self.write_pass(track, parameter)
        if item is None:
            self.writing.append(WritePass(track, parameter, beat, value))
        else:
            item.value = value
        self.extend_automation()
        self.update_written(parameter)
        return True

    def update_written(self, *parameters):
        self.update_controls()
        if any(parameter not in ("volume", "pan") for parameter in parameters):
            self.update_playing_effects()

    def extend_automation(self):
        """Called with every display tick; held values overwrite older points on their way."""
        beat = self.current_beat() if self.writing else 0
        for item in tuple(self.writing):
            last = item.samples[-1][0]
            if beat < last:  # The cycle started over or the playhead was moved.
                self.commit_pass(item, last)
                item.samples = [(beat, item.value)]
            elif beat > last:
                item.samples.append((beat, item.value))
            else:
                item.samples[-1] = beat, item.value

    def finish_automation(self, everything=False):
        """End the passes of a released control. Latch keeps writing until playback stops."""
        ended = [item for item in self.writing if everything or automation_mode(item.track) != "latch"]
        if not ended:
            return
        self.extend_automation()
        for item in ended:
            self.commit_pass(item, item.samples[-1][0])
            self.writing.remove(item)
        self.update_written(*(item.parameter for item in ended))
        self.timeline.redraw()

    def commit_pass(self, item, end):
        track, parameter, start = item.track, item.parameter, item.samples[0][0]
        volume = parameter == "volume"
        if parameter in ("volume", "pan"):
            offset, low, high = (track.gain_db, -80, 12) if volume else (0, -1, 1)
            scale = None
        else:
            offset, scale = 0, ControlScale(device(track, parameter[0]), parameter[1])
            low, high = scale.low, scale.high
        old = curve_of(track, parameter)
        rest = 0 if volume else static_value(track, parameter)
        points = {}

        def add(beat, value):
            points[round(max(0, beat), 4)] = max(low, min(high, round(value, 3)))

        def before(beat):
            value = curve_value(track, parameter, beat)
            return rest if value is None else value

        kept = {beat: value for beat, value in old if beat < start - EDGE or beat > end + RETURN}
        if start > EDGE:
            add(start - EDGE, before(start - EDGE))
        if automation_mode(track) != "latch" or any(beat > end for beat, _ in old):
            add(end + RETURN, before(end + RETURN))
        edges, tolerance = dict(points), 0.2 if volume else 0.02 if scale is None else (high - low) / 1000
        while True:
            points = dict(edges)
            for beat, value in thin(item.samples, tolerance):
                add(beat, value - offset)
            merged = kept | points
            if len(merged) <= MAX_AUTOMATION_POINTS or tolerance > 1e6:
                break
            tolerance *= 2
        if len(merged) <= MAX_AUTOMATION_POINTS:
            store_curve(track, parameter, merged.items())
        else:
            self.window.fail(f"A track can hold up to {MAX_AUTOMATION_POINTS} automation points.")

    def sounding_model(self):
        """The model with the values that are being written in place of their curves."""
        if not self.writing:
            return self.model
        tracks = list(self.model.tracks)
        for item in self.writing:
            for row, track in enumerate(self.model.tracks):
                if track is item.track:
                    if item.parameter == "volume":
                        update = {"gain_db": item.value, "volume": []}
                    elif item.parameter == "pan":
                        update = {"pan": item.value, "pan_points": []}
                    else:
                        slot, name = item.parameter
                        update = with_device(tracks[row], slot, with_curve(
                            device(tracks[row], slot), name, []).with_parameters({name: item.value}))
                    tracks[row] = tracks[row].model_copy(update=update)
        return self.model.model_copy(update={"tracks": tracks})

    # ----------------------------------------------------------------- modes
    def set_automation_mode(self, row, mode):
        track = self.model.tracks[row]
        update = {"automation": mode != "off"} | ({"automation_mode": mode} if mode != "off" else {})

        def apply():
            self.finish_automation(everything=True)
            for key, value in update.items():
                setattr(track, key, value)

        self.change(apply, live=True)

    def automation_mode_menu(self, row, position):
        menu, current = QMenu(self), automation_mode(self.model.tracks[row])
        for label, mode in MODES:
            action = menu.addAction(label, partial(self.set_automation_mode, row, mode))
            action.setCheckable(True)
            action.setChecked(mode == current)
        menu.exec(position)
