from pydantic import Field

from audio.generators.base_generator import Generator
from models.base import Model
from models.layer import Envelope, NoiseLayer
from models.processing import Effect
from models.preset import SoundSpecification


class ResonatorParameters(Model):
    duration: float = Field(1.6, ge=0.1, le=5)
    frequency: float = Field(240, ge=30, le=2400)
    material: float = Field(0.65, ge=0, le=1, description="From woody to metallic modes")
    damping: float = Field(0.35, ge=0, le=1)
    size: float = Field(0.5, ge=0, le=1)
    excitation: float = Field(0.2, ge=0, le=1, description="From a sharp impulse to a longer noise burst")


class MaterialResonator(Generator):
    parameters = ResonatorParameters

    def create(self, parameters=None):
        p = self.parameters.model_validate(parameters or {})
        excitation = NoiseLayer(name="Excitation", color="white", cutoff=14500, gain_db=-2,
                                envelope=Envelope(attack=0, decay=0.002 + 0.09 * p.excitation,
                                                  sustain=0, release=0))
        return SoundSpecification(name="Material Resonator", category="Sound design", duration=p.duration,
                                  generator_type="material-resonator", layers=[excitation],
                                  recipe_parameters=p.model_dump(),
                                  effects=[Effect(kind="material_resonator", mix=1, frequency=p.frequency,
                                                  amount=p.material, tone=p.damping, motion=p.size)])

    def schema(self):
        return super().schema() | {"parameters": self.parameters.model_json_schema()}
