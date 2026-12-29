from abc import ABC, abstractmethod

from models.preset import SoundSpecification


class Generator(ABC):
    @abstractmethod
    def create(self) -> SoundSpecification:
        raise NotImplementedError

    def schema(self) -> dict:
        return {
            "defaults": self.create().model_dump(mode="json"),
            "specification": SoundSpecification.model_json_schema(),
        }
