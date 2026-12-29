from audio.generators.base_generator import Generator
from models.layer import EuclideanDroneLayer, GeneratedSource
from models.preset import SoundSpecification


class EuclideanDroneGenerator(Generator):
    def create(self):
        layer = EuclideanDroneLayer(name="Drone source", generated_source=GeneratedSource(generator="magical-ambience"))
        return SoundSpecification(name="Euclidean Drone", category="Ambience", generator_type="euclidean-drone",
                                  duration=16, layers=[layer])
