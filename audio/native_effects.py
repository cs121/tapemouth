"""Sends regions and sounds through effects that only the audio engine knows."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

KINDS = {"vintage_eq", "stereo_delay", "multiband", "de_esser", "transient", "auto_filter", "amp", "rotary"}
SETTLING = {"reverb": 10, "stereo_delay": 20, "phaser": 1}  # seconds after which a loop repeats itself


def runs_native(effect):
    """True for effects and models without a counterpart in audio/effects.py."""
    return (effect.kind in KINDS or effect.kind in ("reverb", "phaser") and effect.model != "classic"
            or effect.kind == "compressor" and (effect.model != "clean" or effect.detector_hz > 20.5)
            or effect.kind == "limiter" and effect.true_peak
            or effect.kind == "channel_eq" and any(b.enabled and abs(b.dynamic_db) > 0.01 for b in effect.bands))


def resolved(effects, bpm):
    """Regions are processed ahead, so a delay that follows the song gets the length it has at their beginning."""
    from audio.engine_effects import note_seconds
    result = []
    for effect in effects:
        update = {time: note_seconds(getattr(effect, sync), bpm) for time, sync in (("time", "sync"), ("time_right", "sync_right"))
                  if effect.kind == "stereo_delay" and getattr(effect, sync) != "off"}
        result.append(effect.model_copy(update=update | {"sync": "off", "sync_right": "off"}) if update else effect)
    return result


def native_effect(data, effect, rate, loop=False, key=None, samples=None):
    from audio.engine_effects import describe, identity
    from audio.engine_graph import recording_mix
    from audio.engine_session import EngineSession
    from models.musical_time import MusicalTime

    count = len(data)
    turns = 1 + int(np.ceil(SETTLING.get(effect.kind, 1) * rate / count)) if loop else 1
    turns = min(turns, 400)
    with TemporaryDirectory(prefix="aetherforge-") as folder:

        def track(name, sound):
            path = Path(folder) / f"{name}.f32"
            stereo = np.repeat(sound, 2, axis=1) if sound.shape[1] == 1 else sound
            np.tile(np.ascontiguousarray(stereo, np.float32), (turns, 1)).tofile(path)
            return recording_mix(path, count * turns, rate)

        mix = track("sound", data)
        spec = describe(effect.model_copy(update={"mix": 1.0}), "region", MusicalTime().clock, rate, False)
        mix.tracks[0].effects = [spec]
        mix.latency = mix.buses[0].latency = spec.latency
        mix.responses = {identity(*resp): resp for resp in spec.used_responses()}
        if key is not None:
            other = track("key", key)
            other.tracks[0].strip = identity("key")
            other.tracks[0].routes = []
            spec.key, mix.order = 1, [1, 0]
            mix.tracks.append(other.tracks[0])
        session = EngineSession(samples, rate)
        try:
            session.playing = True
            session.update(mix)
            wet = session.render()
        finally:
            session.close()
    wet = wet[-count:].astype(data.dtype if data.dtype.kind == "f" else np.float32)
    return wet[:, :1] if data.shape[1] == 1 else wet
