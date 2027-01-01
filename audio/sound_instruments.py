"""The VST3 instruments and effects that come with the program. Recipes of the Sound Designer become initial states."""

from base64 import b64encode
from io import BytesIO
from struct import pack

import numpy as np

from audio.engine_plugins import enlist
from audio.engine_process import EngineProcess
from audio.generators.registry import generated_source_specification
from audio.plugin_catalog import PluginCatalog, instrument_folder, modified
from models.preset import ExportSettings

INSTRUMENTS = {"euclidean-drone": "Euclidean Drone", "vault-resonance": "Vault Resonance",
               "slice-sampler": "Slice Sampler", "material-resonator": "Material Resonator",
               "helix": "HELIX", "vintage-keys": "Vintage Keys", "drum-synth": "Drum Synth", "fm-six": "FM Six",
               "analog-five": "Analog Five"}
SOUND_EFFECTS = {  # by group, each with its purpose
    "EQ": {"Linear EQ": "Eight bands without phase shift, learns the sound of another recording",
           "Low and Air": "Adds a sub below and fresh overtones above",
           "Resonance Tamer": "Finds ringing and harsh frequencies and turns only them down",
           "Track Unmasker": "Makes room for another track, only where both get in each other's way",
           "Phase Align": "Brings two recordings of the same source into step"},
    "Dynamics": {"Multi Dynamics": "Compresses or lifts up to four frequency bands on their own",
                 "Vocal Rider": "Moves the fader of a voice, by itself and without compressing",
                 "Mastering Assistant": "Listens to a mix and sets tone, width and loudness, all of it open to change",
                 "Master Limiter": "Makes a mix loud, holds a ceiling and measures the loudness"},
    "Distortion": {"Colour Drive": "Six kinds of distortion for the whole sound or one region of it",
                   "Stompboxes": "A board with six places for twelve pedals"},
    "Modulation": {"Ensemble": "Makes one sound many: chorus, string machine, organ vibrato",
                   "Ring Shifter": "Bells, robots and shifted frequencies",
                   "Motion FX": "Two effects under one finger, or on a path in time with the song"},
    "Delay": {"Tap Delay": "Sixteen echoes to draw or tap, each with its own place, filter and pitch",
              "Beat Bender": "Repeats, reverses, stops and cuts the beat in steps"},
    "Stereo": {"Stereo Field": "Sets the width by frequency and shows what is lost in mono"},
    "Voice": {"Voice Tuner": "Puts a voice in tune and adds voices that sing along",
              "Chord Vocoder": "Lets a voice speak through chords or through another track"},
    "Repair": {"Audio Repair": "Takes hum, clicks, steady noise and the sound of the room out of a recording"},
    "Tools": {"Script FX": "An effect of your own in a few lines of text"}}


def _register(samples, name, instrument=True):
    """Only invoked by an explicit menu choice. Keep the project's local registration and blocklist rules."""
    path = instrument_folder() / f"{name}.vst3"
    catalog = PluginCatalog.of(samples)
    if not path.exists():
        raise ValueError(f"{name}.vst3 is missing. Reinstall Tapemouth or run python native/build.py --instruments.")
    if catalog.blocked(path):
        raise ValueError(f"{name} is blocked. Allow it in Settings → Plug-in Manager.")
    entry = catalog.entries.get(str(path))
    if not entry or entry["modified"] != modified(path):
        scanner = EngineProcess(quiet=True)
        try:
            catalog.examine_file(scanner, path)
            catalog.store()
        finally:
            scanner.close()
        entry = catalog.entries[str(path)]
    for plugin in entry["plugins"]:
        if plugin["instrument"] == instrument and plugin["maker"] == "Tapemouth" and plugin["name"] == name:
            return enlist(samples, path, plugin)
    raise ValueError(f"Cannot load {name}.vst3. " + (entry["problem"] or "Unexpected plug-in identity."))


def _component_state(data):
    """JUCE VST3PluginState wraps IComponent in MemoryBlock's little-endian six-bit encoding."""
    triplets = np.frombuffer(data + bytes(-len(data) % 3), dtype=np.uint8).reshape(-1, 3)
    a, b, c = triplets.T
    indices = np.column_stack((a & 63, (a >> 6) | ((b & 15) << 2), (b >> 4) | ((c & 3) << 4), c >> 2))
    alphabet = np.frombuffer(b".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+", dtype=np.uint8)
    encoded = alphabet[indices.ravel()[:(len(data) * 8 + 5) // 6]].tobytes()
    xml = (b"<VST3PluginState><IComponent>" + str(len(data)).encode() + b"." + encoded
           + b"</IComponent></VST3PluginState>")
    return b64encode(b"VC2!" + pack("<I", len(xml)) + xml + b"\0").decode()


def instrument_state(name, controls, sources, preset=""):
    """Same wire format as Instrument::getStateInformation. All sample names are display labels.
    Without controls, `preset` calls a sound that comes with the plug-in."""
    state = BytesIO()
    state.write(f"Tapemouth/1/{name}\0".encode())
    state.write(pack("<i", len(controls)))
    for key, value in controls.items():
        state.write(key.encode() + b"\0" + pack("<f", value))
    remaining = 12 * 1024 * 1024
    for index, label, (audio, rate) in sources:
        remaining -= audio.size * 2
        if remaining < 0 or len(audio) > 30 * rate or len(audio) < 2:
            raise ValueError("VST3 samples must fit in 12 MiB of 16-bit audio, up to 30 seconds per file.")
        state.write(pack("<i", index) + label[:100].replace("\0", "").encode() + b"\0")
        state.write(pack("<iii", rate, audio.shape[1], len(audio)))
        state.write(np.clip(np.rint(audio.T * 32768), -32768, 32767).astype("<i2").tobytes())
    state.write(pack("<i", -1) + preset.encode() + b"\0\0")
    return _component_state(state.getvalue())


def sound_effect(workstation, name):
    return _register(workstation.samples, name, instrument=False)


def _rhythm(prefix, rhythm):
    return {prefix + "Steps": rhythm.steps, prefix + "Hits": rhythm.hits, prefix + "Rotate": rhythm.rotation}


def sound_instrument(workstation, key, *, sound=None, kit=None, bpm=120):
    name = INSTRUMENTS[key]
    spec = _register(workstation.samples, name)
    controls, samples, sources = {}, [], []
    if key == "slice-sampler" and kit:  # without a kit it starts with its own drums and follows the song
        controls = {"bpm": kit.bpm, "bars": kit.bars}
        for pad, item in enumerate(kit.pads):
            controls.update(_rhythm(f"pad{pad + 1}", item.rhythm))
            samples.extend((8 * pad + i, sid) for i, sid in enumerate(item.samples))
    elif sound and key == "material-resonator":
        controls = dict(sound.recipe_parameters)
    elif sound and key == "vault-resonance" and sound.vault_parameters:
        params = sound.vault_parameters
        controls = {k: getattr(params, k) for k in ("attack", "hold", "decay", "sustain", "release", "movement",
                    "overtone", "texture", "activity", "distance", "space", "bpm", "shimmer")}
        controls.update(textureMode=1, width=0.4, root=params.note, length=params.call_length, detune=params.call_detune,
                        probability=params.call_probability, gap=params.call_min_gap, granular=params.granular_calls,
                        grainSize=params.grain_size * 1000, density=params.grain_density, spray=params.grain_spray,
                        lfo=params.call_lfo_rate, filter=params.call_filter_lfo, position=params.call_grain_lfo,
                        pan=params.call_pan_lfo)
        calls = next((layer for layer in sound.layers if layer.kind == "ambient_calls"), None)
        if calls:
            samples = list(enumerate(list(dict.fromkeys(filter(None, [calls.sample_id, *calls.sample_pool])))[:16]))
    elif sound and key == "euclidean-drone":
        layer = next((layer for layer in sound.layers if layer.kind == "euclidean_drone"), None)
        if layer:
            controls.update(cycle=sound.duration, cutoff=layer.filter.cutoff, depth=layer.filter_depth,
                            texture=layer.texture_depth, bend=layer.bend_depth, grainSize=1000 * layer.grain_size,
                            density=layer.density, spread=layer.pitch_spread, pan=layer.pan_spread,
                            start=layer.start, end=layer.end, reverse=layer.reverse, position=layer.position,
                            spray=layer.position_spread, shape=layer.grain_envelope == "triangle", pitch=layer.pitch)
            for i in range(4):
                controls[f"interval{i + 1}"] = layer.intervals[i % len(layer.intervals)]
            for prefix, rhythm in layer.rhythms:
                controls.update(_rhythm(prefix, rhythm))
            if layer.generated_source:
                source = generated_source_specification(layer.generated_source)
                if source.duration > 30:
                    raise ValueError("The VST3 drone source must be 30 seconds or shorter.")
                audio = workstation.engine.render(source, ExportSettings(sample_rate=48000))
                sources.append((0, source.name, (audio, 48000)))
            elif layer.sample_id or layer.sample_pool:
                samples.append((0, layer.sample_id or layer.sample_pool[0]))
    if controls:
        def audio_sources():
            yield from sources
            for index, sample_id in samples:
                yield index, workstation.samples.label(sample_id), workstation.samples.load(sample_id)
        spec.state = instrument_state(name, controls, audio_sources())
    return spec
