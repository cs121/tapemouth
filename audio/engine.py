import numpy as np

from audio.cancellation import check_cancelled
from audio.effects import apply_effects
from audio.envelopes import adsr
from audio.filters import apply_filter
from audio.generators.registry import generated_source_specification
from audio.mixer import add_layer, finalize
from audio.modulation import tremolo
from audio.motion import apply_motion
from audio.samples.sample_processor import process
from audio.synthesis import additive, ambient_calls, euclidean_drone, fm, granular, noise, spectral, subtractive
from audio.synthesis.vault_performance import render_notes
from models.preset import ExportSettings
from models.processing import Effect

OSCILLATORS = {"fm": fm.synthesize, "additive": additive.synthesize, "subtractive": subtractive.synthesize}
SPECTRAL = {"partial_bank": spectral.partial_bank, "band_noise": spectral.band_noise, "shaper": spectral.shaper}


class AudioEngine:
    def __init__(self, samples, elevenlabs=None):
        self.samples = samples
        self.elevenlabs = elevenlabs

    def source(self, layer, length, rate, rng, cancelled=None):
        if layer.kind in OSCILLATORS:
            return OSCILLATORS[layer.kind](layer, length, rate)
        if layer.kind in SPECTRAL:
            return SPECTRAL[layer.kind](layer, length, rate, rng)
        if layer.kind == "noise":
            return noise.synthesize(layer, length, rate, rng)
        if layer.kind == "ambient_calls":
            return ambient_calls.synthesize(layer, length, rate, rng, self.samples, cancelled)
        sample_id = layer.sample_id
        if layer.sample_pool:
            sample_id = layer.sample_pool[int(rng.integers(len(layer.sample_pool)))]
        if layer.kind in ("granular", "euclidean_drone"):
            sample, source_rate = self.samples.load(sample_id) if sample_id else (None, None)
            if layer.kind == "euclidean_drone":
                if layer.generated_source is not None:
                    sound = generated_source_specification(layer.generated_source)
                    sample, source_rate = self.render(sound, ExportSettings(sample_rate=rate), cancelled), rate
                return euclidean_drone.synthesize(layer, length, rate, rng, sample, source_rate, cancelled)
            return granular.synthesize(layer, length, rate, rng, sample, source_rate)
        sample, source_rate = self.samples.load(sample_id)
        return process(sample, source_rate, layer, length, rate, rng)

    def render(self, sound, settings, cancelled=None):
        if sound.vault_notes is not None:
            bus = render_notes(sound, settings, self.samples, cancelled)
            bus = tremolo(bus, sound.modulation, settings.sample_rate)
            return finalize(apply_effects(bus, sound.effects, settings.sample_rate,
                                          np.random.default_rng(sound.seed), cancelled, self.samples), settings)
        if sound.generator_type == "elevenlabs":
            if self.elevenlabs is None:
                raise ValueError("ElevenLabs provider is not configured.")
            bus = self.elevenlabs.source(sound, settings, cancelled)
            bus = tremolo(bus, sound.modulation, settings.sample_rate)
            rng = np.random.default_rng(sound.seed)
            return finalize(apply_effects(bus, sound.effects, settings.sample_rate, rng,
                                          cancelled, self.samples), settings)
        rate = settings.sample_rate
        source_frames = round(rate * sound.duration)
        total_frames = source_frames + round(rate * settings.tail_seconds)
        loop = sound.generator_type == "euclidean-drone" and total_frames == source_frames
        bus = np.zeros((total_frames, 2))
        active = [(index, layer) for index, layer in enumerate(sound.layers)
                  if layer.enabled and not layer.mute]
        solo = any(layer.solo for _, layer in active)
        for index, layer in active:
            check_cancelled(cancelled)
            start = round(layer.offset * rate)
            length = source_frames - start
            if length <= 0 or (solo and not layer.solo):
                continue
            rng = np.random.default_rng([sound.seed, index])
            data = self.source(layer, length, rate, rng, cancelled)
            shape = (len(data),) + (1,) * (data.ndim - 1)
            data = data * adsr(layer.envelope, len(data), rate).reshape(shape)
            data = apply_motion(data, layer, sound.event_motion, rate, source_frames, start)
            layer_loop = loop and start == 0
            processing_frames = total_frames - start
            if len(data) < processing_frames and (layer.effects or layer.filter.mode != "off"):
                pad = [(0, processing_frames - len(data))] + [(0, 0)] * (data.ndim - 1)
                data = np.pad(data, pad)
            if sound.event_motion.kind != "swing" or layer.modulation.motion != "air":
                cutoff_octaves = None
                if layer.kind == "euclidean_drone" and layer.filter.mode != "off" and layer.filter_depth:
                    cutoff_octaves = euclidean_drone.modulation(layer.rhythms.filter, length, rate, 0.05)
                    cutoff_octaves *= layer.filter_depth
                data = apply_filter(data, layer.filter, rate, cutoff_octaves, layer_loop, cancelled)
            data = tremolo(data, layer.modulation, rate, layer_loop)
            data = apply_effects(data, layer.effects, rate, rng, cancelled, self.samples, layer_loop)
            add_layer(bus, data, layer, start)
        master_rng = np.random.default_rng([sound.seed, 0xA37])
        bus = tremolo(bus, sound.modulation, rate, loop)
        check_cancelled(cancelled)
        effects = sound.effects
        if sound.generator_type == "vault-resonance" and sound.vault_parameters and sound.vault_parameters.shimmer:
            effects = [Effect(kind="shimmer", amount=0.67, mix=0.65 * sound.vault_parameters.shimmer), *effects]
        return finalize(apply_effects(bus, effects, rate, master_rng, cancelled, self.samples, loop), settings)


