"""The project as it sounds: one session of the engine that lives as long as the window, and its transport."""

from threading import RLock

import numpy as np

from audio.arrangement import drum_gains, mix_controls
from audio.engine_effects import describe, identity
from audio.engine_graph import Compiler, drum_strip, places
from audio.engine_plugins import PluginRack
from audio.engine_process import PLAY, Message
from audio.engine_session import EngineSession

FIRST_BUS = 257  # native/engine.h: tracks from 0, buses from here, and the output right after the last track


def track_strip(track, row):
    return identity(("track", track.uid or row))


def _patchable_effect(effect):
    """Whether an insert supports lock-free scalar parameter patching via kPatch."""
    if not effect.enabled or effect.plugin is not None:
        return False
    return effect.kind not in ("reverb", "convolution", "material_resonator", "impact_rack", "spectral_rack", "tape_rack", "hardware")


def _effect_topology(effect):
    """Fields that require a full graph rebuild when changed."""
    if effect.plugin is not None:
        return (effect.kind, effect.enabled, effect.plugin.plugin_id, effect.plugin.enabled, effect.plugin.state,
                tuple(sorted(effect.plugin.parameters.items())),
                tuple((k, v.value) for k, v in sorted(effect.plugin.controls.items())),
                tuple((k, tuple((p.beat, p.value) for p in pts))
                      for k, pts in sorted(effect.plugin.parameter_automation.items())),
                effect.mix, effect.sidechain, effect.midi_source)
    if not _patchable_effect(effect):
        return (effect.kind, effect.enabled, effect.style, _freeze_value(effect))
    return (
        effect.kind, effect.enabled, effect.style, effect.oversample, effect.true_peak, effect.ir_sample_id, effect.room_part,
        effect.sidechain, effect.midi_source, effect.sync, effect.sync_right,
        tuple((b.shape, b.enabled) for b in effect.bands),
        tuple((p.beat, p.mix) for p in effect.automation),
        tuple((k, tuple((p.beat, p.mix) for p in pts)) for k, pts in sorted(effect.macro_automation.items())),
        tuple((k, tuple((p.beat, p.value) for p in pts)) for k, pts in sorted(effect.parameter_automation.items())),
    )


def _freeze_value(v):
    if isinstance(v, list):
        return tuple(_freeze_value(x) for x in v)
    if isinstance(v, dict):
        return tuple(sorted((k, _freeze_value(val)) for k, val in v.items()))
    if hasattr(v, "__dict__") and hasattr(type(v), "model_fields"):
        return tuple((k, _freeze_value(val)) for k, val in v.__dict__.items())
    return v


def _instrument_key(inst):
    """Fast hashable signature for Instrument without recursive reflection."""
    if inst is None:
        return None
    d = inst.__dict__
    mods = d.get("modulations")
    mod_key = tuple((m.source, m.target, m.amount) for m in mods) if mods else ()
    return (
        id(d.get("sample_map")), id(d.get("drum_kit")), mod_key,
        *(v for k, v in d.items() if k not in ("modulations", "sample_map", "drum_kit")),
    )


def _effect_scalars(effect, place, clock, rate):
    """Compute (node_id, mix, tuple(params)) for a patchable effect."""
    spec = describe(effect, place, clock, rate, automated=True)
    # Record only scalar (non-automated) params; automated ones keep their curve.
    mix_val = spec.mix[0] if not spec.mix[1] else None
    params = tuple((i, float(p[0])) for i, p in enumerate(spec.params) if not p[1])
    return spec.node, mix_val, params


def _effect_fast_key(effect):
    """Lightweight tuple identifying scalar values of a patchable effect."""
    return (
        effect.mix, effect.amount, effect.rate, effect.frequency, effect.time, effect.time_right,
        effect.tone, effect.motion, effect.threshold, effect.ratio, effect.knee, effect.attack_ms,
        effect.release_ms, effect.makeup_db, effect.pan, effect.semitones, effect.phase_invert,
        effect.detector_hz, effect.predelay_ms, effect.size, effect.damping, effect.low_cut,
        effect.high_cut, effect.width, effect.ping_pong, effect.drive,
        effect.low_db, effect.mid_db, effect.high_db, effect.low_hz, effect.mid_hz, effect.high_hz,
        effect.low_split, effect.mid_split, effect.high_split,
        effect.low_threshold, effect.low_mid_threshold, effect.high_mid_threshold, effect.high_threshold,
        effect.low_mid_db, effect.high_mid_db, effect.punch, effect.sustain, effect.emphasis,
        effect.sweep, effect.speaker,
        tuple((b.frequency, b.gain_db, b.q, getattr(b, "dynamic_db", 0.0), getattr(b, "threshold", -18.0))
              for b in effect.bands),
    )


def _snapshot(model, rate):
    """Build (topology_key, strip_gains_dict, effect_map_dict) for fast-path update_controls diffing."""
    controls, master = mix_controls(model, rate)
    track_topos = []
    strip_gains = {}
    send_levels = {}  # (strip_id, bus_name) -> level
    effect_map = {}  # place_key -> (owner, effect_fast_key, effect)
    has_pre_send_mute = []
    for row, (track, ctrl) in enumerate(zip(model.tracks, controls)):
        owner = ("track", track.uid or row)
        strip_id = identity(owner)
        strip_gains[strip_id] = (float(ctrl.gains[0]), float(ctrl.gains[1]))
        if track.pre_sends:
            has_pre_send_mute.append((row, bool(ctrl.gains[0] or ctrl.gains[1])))
        inst_key = _instrument_key(track.instrument) if track.kind == "instrument" else None
        drum_topo = tuple(
            (group, tuple(_effect_topology(e) for e in ch.effects))
            for group, ch in track.drum_channels.items()
        )
        d_gains = drum_gains(track.drum_channels) if track.drum_channels else {}
        for group, (l, r) in d_gains.items():
            strip_gains[drum_strip(track, row, group)] = (float(l), float(r))
        # Record non-structural send levels so dragging sends stays on the lock-free kPatch path.
        for bus_name, lvl in track.sends.items():
            if bus_name not in track.pre_sends and bus_name != track.group:
                send_levels[(strip_id, bus_name)] = float(lvl)
        if track.reverb_send:
            send_levels[(strip_id, None)] = float(track.reverb_send)
        track_topos.append((
            track.uid, track.kind, track.midi_channel, track.group,
            track.frozen, track.frozen_sample_id,
            track.input_gain_db, track.phase_invert,
            tuple(sorted(b for b, lvl in track.sends.items() if lvl and b not in track.pre_sends and b != track.group)) if track.sends else (),
            tuple(sorted((b, float(track.sends.get(b, 0.0))) for b in track.pre_sends)) if track.pre_sends else (),
            tuple(sorted((b, tuple((p.beat, p.value, p.curve, p.step) for p in pts))
                         for b, pts in track.send_automation.items())) if track.send_automation else (),
            bool(track.reverb_send), track.automation,
            tuple((p.beat, p.gain_db, p.curve, p.step) for p in track.volume) if track.volume else (),
            tuple((p.beat, p.pan, p.curve, p.step) for p in track.pan_points) if track.pan_points else (),
            inst_key, _freeze_value(track.played_plugin),
            tuple(_effect_topology(e) for e in track.played_effects),
            drum_topo,
        ))
        for effect, place in zip(track.played_effects, places(owner, track.played_effects)):
            if _patchable_effect(effect):
                effect_map[place] = (_effect_fast_key(effect), effect)
        for group, ch in track.drum_channels.items():
            d_owner = ("drum", track.uid or row, group)
            for effect, place in zip(ch.effects, places(d_owner, ch.effects)):
                if _patchable_effect(effect):
                    effect_map[place] = (_effect_fast_key(effect), effect)

    members = Compiler.members(model)
    bus_names = sorted(members, key=lambda name: (name is None, name or ""))
    bus_topos = []
    for name in bus_names:
        if name is None:
            bus_topos.append((None, model.hall_style, model.reverb_time))
            strip_gains[identity("bus", None)] = (float(10 ** (model.reverb_return_db / 20)),) * 2
        else:
            cfg = model.groups.get(name)
            effects = cfg.effects if cfg is not None else ()
            gain = 0.0 if (cfg is not None and cfg.mute) else float(10 ** ((cfg.gain_db if cfg is not None else 0.0) / 20))
            out_pair = cfg.output_pair if cfg is not None else None
            out_bus = cfg.output_bus if cfg is not None else None
            b_pre = (getattr(cfg, "input_gain_db", 0.0), getattr(cfg, "phase_invert", False)) if cfg is not None else (0.0, False)
            b_vol = tuple((p.beat, p.gain_db, p.curve, p.step) for p in cfg.volume) if cfg is not None else ()
            bus_topos.append((name, out_pair, out_bus, b_pre, b_vol, tuple(_effect_topology(e) for e in effects)))
            strip_gains[identity("bus", name)] = (gain, gain)
            for effect, place in zip(effects, places(("bus", name), effects)):
                if _patchable_effect(effect):
                    effect_map[place] = (_effect_fast_key(effect), effect)

    strip_gains[identity("output")] = (float(master), float(master))
    master_topo = tuple(_effect_topology(e) for e in model.master_effects)
    for effect, place in zip(model.master_effects, places(("output",), model.master_effects)):
        if _patchable_effect(effect):
            effect_map[place] = (_effect_fast_key(effect), effect)

    topo = (
        tuple(track_topos),
        tuple(bus_topos),
        master_topo,
        tuple(has_pre_send_mute),
        getattr(model, "mono_master", False),
        tuple((p.beat, p.gain_db, p.curve, p.step) for p in getattr(model, "master_volume", ())),
        model.hall_style,
        model.reverb_time,
        len(model.tempos),
        tuple((t.beat, t.bpm) for t in model.tempos),
        model.bpm,
    )
    return topo, strip_gains, effect_map, send_levels


class ProjectSound:
    """Keeps the engine in step with the project. Mixes are compiled on worker threads, one at a time."""

    def __init__(self, samples, preview):
        self.samples, self.preview = samples, preview
        self.lock = RLock()
        self.session = self.compiler = self.settings = None
        self.order = []
        self.low_latency_samples = 0
        self._patch_state = None  # (topo, strip_gains, effect_map, send_levels, node_scalars)

    @property
    def active(self):
        return self.session is not None and self.session.process.alive and self.session.mix is not None

    @property
    def ready(self):
        """Whether live notes can start at once: the device is open and the plug-ins of the project are loaded."""
        return self.active and self.session.process.device is not None

    def compile(self, model, settings, cancelled=None, drafts=None):
        """Return (session, mix) for the device's sample rate."""
        with self.lock:
            rate = settings.sample_rate
            if self.session is None or not self.session.process.alive or self.session.rate != rate:
                self.close()
                session = EngineSession(self.samples, rate)
                self.compiler = Compiler(self.samples, rate, PluginRack(self.samples, session.process))
                self.session = session
            self.compiler.plugins.begin()
            mix = self.compiler.compile(model, settings, drafts=drafts, cancelled=cancelled,
                                        low_latency_samples=self.low_latency_samples)
            return self.session, mix

    def sync(self, model, settings, cancelled=None, drafts=None):
        """Let the engine play the current state of the project. A running song goes on without a gap."""
        with self.lock:
            session, mix = self.compile(model, settings, cancelled, drafts)
            session.update(mix)
            self.compiler.plugins.drop_unused()
            self.settings, self.order = settings, [track_strip(track, row) for row, track in enumerate(model.tracks)]
            self._patch_state = None
            if not drafts:
                topo, gains, effects, sends = _snapshot(model, settings.sample_rate)
                self._patch_state = (topo, gains, effects, sends, {})
            return session

    def update_controls(self, model):
        """Apply faders, sends and effects at once. Uses lock-free kPatch deltas when topology is unchanged."""
        if not self.active or not self.lock.acquire(blocking=False):
            return False
        try:
            if self.order != [track_strip(track, row) for row, track in enumerate(model.tracks)]:
                return False
            # Fast path: only strip gains/pans/mutes/solos/VCAs, send levels, or built-in insert scalars changed.
            if self._patch_state is not None:
                prev_topo, prev_gains, prev_effects, prev_sends, node_cache = self._patch_state
                rate = self.settings.sample_rate
                topo, gains, effects, sends = _snapshot(model, rate)
                if topo == prev_topo:
                    changed_strips = [
                        (sid, lr[0], lr[1])
                        for sid, lr in gains.items()
                        if prev_gains.get(sid) != lr
                    ]
                    changed_sends = []
                    bus_names = self.session.mix.names if self.session.mix is not None else {}
                    for (sid, bus_name), lvl in sends.items():
                        if prev_sends.get((sid, bus_name)) != lvl and bus_name in bus_names:
                            changed_sends.append((sid, bus_names[bus_name], lvl))
                    changed_nodes = []
                    clock = model.clock
                    for place, (fast_key, effect) in effects.items():
                        prev_entry = prev_effects.get(place)
                        if prev_entry is None or prev_entry[0] != fast_key:
                            node_id, mix_val, params = _effect_scalars(effect, place, clock, rate)
                            old_scalars = node_cache.get(place)
                            if old_scalars is None:
                                changed_nodes.append((node_id, mix_val, params))
                            else:
                                old_mix, old_params = old_scalars
                                diff_mix = mix_val if mix_val != old_mix else None
                                old_map = dict(old_params)
                                diff_params = [(idx, val) for idx, val in params if old_map.get(idx) != val]
                                if diff_mix is not None or diff_params:
                                    changed_nodes.append((node_id, diff_mix, diff_params))
                            node_cache[place] = (mix_val, params)
                    if changed_strips or changed_nodes or changed_sends:
                        self.session.patch(changed_strips, changed_nodes, changed_sends)
                    self._patch_state = (topo, gains, effects, sends, node_cache)
                    return True
            self.compiler.plugins.may_start = False  # that takes seconds, so the complete update does it in the background
            self.session.update(self.compiler.compile(model, self.settings, keep=True,
                                                      low_latency_samples=self.low_latency_samples))
            topo, gains, effects, sends = _snapshot(model, self.settings.sample_rate)
            self._patch_state = (topo, gains, effects, sends, {})
            return True
        except ValueError:  # such as a blocked plug-in: the complete update reports it
            return False
        finally:
            self.compiler.plugins.may_start = True
            self.lock.release()

    def attach(self, model, settings):
        """Make the tracks sound while the transport stands still, for live playing and monitoring."""
        with self.lock:
            self.preview.attaching = True
            try:
                settings = self.preview.arrangement_settings(settings)
            finally:
                self.preview.attaching = False
            if not self.active or self.session.rate != settings.sample_rate:
                self.sync(model, settings)
            if not self.session.attached:
                self.session.process.ask(PLAY, Message().key(self.session.key))
                self.session.attached = True
            return self.session

    def plugin(self, spec, place):
        return self.compiler.plugins.find(spec, place, self.session.rate) if self.active else None

    @property
    def plugins_busy(self):
        """True while a plug-in is being loaded or builds its window. No other one answers meanwhile."""
        session = self.session
        return session is not None and session.process.long_requests > 0

    def close(self):
        with self.lock:
            if self.session is not None:
                self.compiler.plugins.close()
                self.session.close()
            self.session = self.compiler = None


class EnginePlayback:
    """A running transport. Created stopped; the output starts it."""

    def __init__(self, session, settings, start, *, cycle=None, preroll=0, endless=False, click=False):
        self.session, self.settings = session, settings
        self.begin = dict(first=start, cycle=cycle, preroll=preroll, endless=endless, click=click)

    def start(self):
        self.session.play(**self.begin)

    def stop(self):
        if self.session.process.alive and not self.session.closed:
            self.session.stop()

    @property
    def prepared(self):
        return self.session.mix

    @property
    def finished(self):
        reading = self.session.reading()
        return not self.session.process.alive or self.session.closed or bool(
            reading is not None and self.session.playing and reading["finished"])

    @property
    def loop(self):
        return self.session.loop

    @property
    def first(self):
        return self.session.first

    @property
    def last(self):
        return self.session.last if self.session.loop else self.prepared.frames

    def transport_frame(self):
        return self.session.position()

    @property
    def underruns(self):
        reading = self.session.reading()
        return 0 if reading is None else int(reading["underruns"])

    @property
    def levels(self):
        """Peaks of every track and, in the last row, of the stereo output."""
        reading, count = self.session.reading(), len(self.prepared.tracks) + 1
        return np.zeros((count, 2), np.float32) if reading is None else reading["levels"][:2 * count].reshape(-1, 2)

    def drum_level(self, row, group):
        place = self.prepared.drums.get((row, group))
        return (0, 0) if place is None else tuple(self.levels[place])

    def bus_level(self, name):
        reading, row = self.session.reading(), self.prepared.names.get(name)
        return (0, 0) if reading is None or row is None else tuple(reading["levels"][2 * (FIRST_BUS + row):][:2].tolist())

    def seek(self, frame):
        self.session.seek(max(0, frame))

    def set_cycle(self, bounds):
        self.session.cycle(bounds)

    def set_metronome(self, model, recording=False):
        self.session.metronome(model.metronome or recording)
