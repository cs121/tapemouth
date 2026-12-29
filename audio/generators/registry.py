from audio.generators.base_generator import Generator
from audio.generators.catalog import catalog
from audio.generators.euclidean_drone import EuclideanDroneGenerator
from audio.generators.material_resonator import MaterialResonator
from audio.generators.vault_resonance import VaultResonance
from models.layer import FMLayer, NoiseLayer
from models.preset import SoundSpecification


class FMGenerator(Generator):
    def create(self):
        return SoundSpecification(name="FM Strike", generator_type="fm", layers=[
            FMLayer(name="Carrier"),
        ])


class NoiseGenerator(Generator):
    def create(self):
        return SoundSpecification(name="Noise Sweep", generator_type="noise", layers=[
            NoiseLayer(name="Noise", color="white"),
        ])


class HybridGenerator(Generator):
    def create(self):
        return SoundSpecification(name="Arc Strike", layers=[
            FMLayer(name="Metal body"),
            FMLayer(name="Low resonance", frequency=59, ratio=1.5, index=1.4, gain_db=-13),
            NoiseLayer(name="Air", color="pink", cutoff=3400, gain_db=-12, pan=-0.32),
            NoiseLayer(name="Transient", color="white", cutoff=8200, gain_db=-16, pan=0.28,
                       envelope={"attack": 0.001, "decay": 0.07, "sustain": 0, "release": 0.03}),
        ])


class ElevenLabsGenerator(Generator):
    def create(self):
        return SoundSpecification(name="ElevenLabs Sound Effect", category="Cloud audio",
                                  generator_type="elevenlabs", duration=2, layers=[])


RECIPE_GENERATORS = catalog()

GENERATORS = {"fm": FMGenerator(), "noise": NoiseGenerator(), "hybrid": HybridGenerator(),
              **RECIPE_GENERATORS, "euclidean-drone": EuclideanDroneGenerator(),
              "vault-resonance": VaultResonance(), "material-resonator": MaterialResonator(),
              "elevenlabs": ElevenLabsGenerator()}

SOURCE_GENERATORS = {key: generator for key, generator in GENERATORS.items()
                     if key not in ("elevenlabs", "euclidean-drone")}


def generated_source_specification(source):
    generator = SOURCE_GENERATORS.get(source.generator)
    if generator is None:
        raise ValueError(f"Unknown local source generator: {source.generator}")
    if source.parameters and not hasattr(generator, "parameters"):
        raise ValueError(f"{source.generator} takes no recipe parameters.")
    sound = generator.create(source.parameters) if source.parameters else generator.create()
    sound.seed = source.seed
    return sound

