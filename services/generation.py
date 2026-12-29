from dataclasses import dataclass
from pathlib import Path

from audio.cancellation import check_cancelled
from audio.engine import AudioEngine
from audio.generators.registry import GENERATORS, generated_source_specification
from audio.renderer import wav_bytes
from audio.samples.sample_loader import MAX_SAMPLE_SECONDS, SampleLibrary
from models.preset import ExportSettings, with_vault_notes
from services.randomization import vary
from services.asset_manager import AssetManager
from services.preset_manager import PresetManager
from services.elevenlabs import ElevenLabsProvider


@dataclass
class Workstation:
    root: Path

    def __post_init__(self):
        self.samples = SampleLibrary(self.root / "samples")
        self.engine = AudioEngine(self.samples, ElevenLabsProvider(self.root / "providers" / "elevenlabs"))
        self.presets = PresetManager(self.root / "presets")
        self.assets = AssetManager(self.root / "assets", self.root / "exports")

    def export(self, sound, settings, target=None, parent=None, cancelled=None, request=None):
        data = self.engine.render(sound, settings, cancelled)
        check_cancelled(cancelled)
        preset = self.presets.save(sound, parent, request)
        return preset, self.assets.save(preset, data, settings, target)

    def render_sample(self, sound, cancelled=None):
        if sound.generator_type == "elevenlabs":
            raise ValueError("Use existing ElevenLabs audio from the sample library.")
        settings = ExportSettings(bit_depth=32)
        data = self.engine.render(sound, settings, cancelled)
        check_cancelled(cancelled)
        long_render = sound.generator_type == "vault-resonance" and sound.duration > MAX_SAMPLE_SECONDS
        return self.samples.import_bytes(wav_bytes(data, settings), sound.name, arrangement=long_render)

    def resolve(self, request):
        key = request.specification.generator_type if request.specification else request.generator
        if key not in GENERATORS:
            raise ValueError(f"Unknown generator: {key}")
        if request.specification:
            if request.parameters:
                raise ValueError("Use either specification or generator parameters.")
            for layer in request.specification.layers:
                if layer.kind == "euclidean_drone" and layer.generated_source is not None:
                    generated_source_specification(layer.generated_source)
            if request.vault_notes is not None:
                if request.specification.vault_notes is not None:
                    raise ValueError("Provide Vault notes either in the specification or in the generation request.")
                return with_vault_notes(request.specification, request.vault_notes)
            return request.specification
        generator = GENERATORS[key]
        if request.parameters and not hasattr(generator, "parameters"):
            raise ValueError(f"{key} takes a full specification instead of recipe parameters.")
        sound = generator.create(request.parameters) if request.parameters else generator.create()
        if key == "elevenlabs" and request.description:
            sound.elevenlabs.prompt = request.description
        return with_vault_notes(sound, request.vault_notes) if request.vault_notes is not None else sound

    def specifications(self, request):
        original = self.resolve(request)
        seed = original.seed if request.seed is None else request.seed
        for index in range(request.count):
            current = (seed + index) % 2**32
            sound = vary(original, current, request.variation)
            if request.count > 1:
                sound.name = f"{original.name[:95]} {index + 1:02}"
            yield sound





