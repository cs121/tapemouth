from typing import Literal

from pydantic import Field, model_validator

from models.layer import Model


class RandomRule(Model):
    path: str = Field(pattern=(r"^(duration|layers\.[0-9]{1,2}\."
                               r"([a-z_]+(\.[a-z_]+)?|rhythms\.(filter|texture|bend|transpose)\.(steps|hits|rotation)))$"))
    minimum: float
    maximum: float
    weight: Literal["uniform", "low", "center", "high"] = "uniform"

    @model_validator(mode="after")
    def check_bounds(self):
        if self.minimum > self.maximum:
            raise ValueError("Randomization minimum must not exceed maximum")
        return self


class Randomization(Model):
    locks: list[str] = Field(default_factory=list, max_length=64)
    rules: list[RandomRule] = Field(default_factory=list, max_length=64)
