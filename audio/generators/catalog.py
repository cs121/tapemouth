from pydantic import Field, create_model

from audio.generators.base_generator import Generator
from models.layer import AdditiveLayer, FMLayer, GranularLayer, Model, NoiseLayer, SubtractiveLayer
from models.processing import Effect, Filter, Modulation
from models.preset import SoundSpecification


class RecipeGenerator(Generator):
    def __init__(self, name, category, values):
        self.name = name
        self.category = category
        self.key = name.lower().replace(" ", "-")
        duration, frequency, ratio, sweep, cutoff, decay, texture = values
        self.parameters = create_model(
            f"{name.replace(' ', '')}Parameters",
            __base__=Model,
            duration=(float, Field(duration, ge=max(0.05, duration / 3), le=min(10, duration * 3))),
            frequency=(float, Field(frequency, ge=max(20, frequency / 2), le=min(2000, frequency * 2))),
            ratio=(float, Field(ratio, ge=max(0.1, ratio / 2), le=min(8, ratio * 2))),
            sweep=(float, Field(sweep, ge=max(-24, sweep - 10), le=min(24, sweep + 10))),
            cutoff=(float, Field(cutoff, ge=max(20, cutoff / 3), le=min(20000, cutoff * 3))),
            decay=(float, Field(decay, ge=0.02, le=5)),
            texture=(float, Field(texture, ge=0, le=1)),
            weight=(float, Field(0.72, ge=0, le=1, description="Low-frequency weight")),
            grit=(float, Field(0.74, ge=0, le=1, description="Noisy, granular transient texture")),
            drive=(float, Field(0.58, ge=0, le=1, description="Parallel saturation and clipping")),
        )

    def create(self, parameters=None):
        p = self.parameters.model_validate(parameters or {})
        decay = min(p.decay, p.duration)
        attack = min(p.duration * 0.12, 0.025)
        envelope = {"attack": attack, "decay": decay, "sustain": 0.06, "release": decay / 2}
        layers = self.layers(p, envelope)
        layers.extend(self.character_layers(p))
        effects = self.master(p)
        if p.drive:
            effects.insert(0, Effect(kind="saturation", amount=p.drive * 0.62, mix=p.drive * 0.55))
        return SoundSpecification(name=self.name, category=self.category, generator_type=self.key,
                                  duration=p.duration, layers=layers, effects=effects,
                                  recipe_parameters=p.model_dump())

    def character_layers(self, p):
        layers = []
        long_bed = self.key in ("wind", "dungeon-atmosphere", "magical-ambience", "portal")
        airy = self.key in ("sword-swing", "dagger-slash", "bow-release")
        impact = self.category == "Impacts" or "impact" in self.key or self.key == "critical-hit"
        if p.weight:
            decay = min(p.duration * (0.65 if long_bed else 0.40), p.decay, 0.85)
            attack = min(0.40, p.duration * 0.18) if long_bed else (0.024 if airy else 0.003)
            layers.append(FMLayer(
                name="Low pressure", frequency=max(38, min(91, p.frequency * 0.46)),
                sweep=0 if long_bed else 16, pitch_decay=max(0.025, decay * 0.66),
                ratio=1, index=0.12 + 0.4 * p.drive,
                gain_db=(-25 if airy else -20) + 13 * p.weight,
                envelope={"attack": attack, "decay": decay, "sustain": 0.18 if long_bed else 0.01,
                          "release": min(0.34, p.duration * 0.32)},
                filter=Filter(mode="lowpass", cutoff=235, resonance=0.8),
            ))
        if p.grit:
            layers.append(NoiseLayer(
                name="Grit and debris", color="pink", cutoff=min(12500, max(1400, p.cutoff * 1.18)),
                gain_db=-25 + 17 * p.grit + (2 if airy else 0),
                envelope={"attack": min(0.24, p.duration * 0.13) if long_bed else (0.025 if airy else 0.001),
                          "decay": min(p.duration * 0.55, p.decay * (0.62 if impact else 1.1)),
                          "sustain": 0.2 if long_bed else 0.035, "release": min(0.32, p.duration * 0.30)},
                filter=Filter(mode="bandpass", cutoff=max(280, min(2600, p.cutoff * 0.36)),
                              resonance=0.72, modulation_depth=1.15 if airy else 0.48,
                              modulation_rate=min(26, 1.15 / p.duration)),
                modulation=Modulation(tremolo=0.22 + 0.38 * p.grit, rate=26 if not long_bed else 8),
                effects=[
                    Effect(kind="distortion", amount=0.36 * p.drive, mix=0.30 * p.drive),
                    Effect(kind="bitcrusher", amount=0.36 + 0.20 * p.grit, mix=0.34 * p.grit),
                ],
            ))
        return layers

    def master(self, p):
        return []

    def schema(self):
        return {**super().schema(), "parameters": self.parameters.model_json_schema()}

    def body(self, p, envelope):
        return FMLayer(name="Body", frequency=max(20, p.frequency * (1 - 0.18 * p.weight)),
                       ratio=p.ratio, sweep=p.sweep, index=1 + 6 * p.texture,
                       gain_db=-9 - 4 * p.grit, envelope=envelope)

    def air(self, p, envelope, color="pink"):
        return NoiseLayer(name="Texture", color=color, cutoff=p.cutoff,
                          gain_db=-25 + 16 * p.texture + 5 * p.grit, envelope=envelope)


class WeaponGenerator(RecipeGenerator):
    def layers(self, p, envelope):
        body = self.body(p, envelope)
        air = self.air(p, envelope, "white")
        if self.key in ("sword-swing", "dagger-slash"):
            fast = self.key == "dagger-slash"
            body.gain_db = -24 if fast else -26
            air.name = "Low sweeping air"
            air.color = "pink"
            air.gain_db = -8 + 3 * p.weight
            air.envelope.attack = p.duration * (0.17 if fast else 0.28)
            air.envelope.decay = min(p.duration * 0.48, p.decay)
            air.filter = Filter(mode="bandpass", cutoff=min(900, max(260, p.cutoff * 0.105)),
                                resonance=0.78, modulation_depth=1.15,
                                modulation_rate=min(24, 0.72 / p.duration))
            edge = NoiseLayer(
                name="Bright blade swish", color="white", cutoff=min(18000, max(5500, p.cutoff * 1.65)),
                offset=p.duration * (0.17 if fast else 0.30), gain_db=(-13 if fast else -15) + 3 * p.grit,
                envelope={"attack": 0.001, "decay": min(0.052, p.duration * 0.18),
                          "sustain": 0, "release": 0.02},
                filter=Filter(mode="bandpass", cutoff=max(2800, min(7500, p.cutoff * 0.83)),
                              resonance=1.05, modulation_depth=0.6,
                              modulation_rate=min(30, 2.1 / p.duration)),
            )
            return [body, air, edge]
        if self.key == "bow-release":
            body.gain_db = -12
            air.envelope.attack = p.duration * 0.09
            air.filter = Filter(mode="bandpass", cutoff=p.cutoff * 0.45, resonance=0.85,
                                modulation_depth=1.35, modulation_rate=min(30, 0.8 / p.duration))
        return [body, air]

    def master(self, p):
        if self.key == "critical-hit":
            return [Effect(kind="delay", time=0.085, amount=0.52, mix=0.22)]
        return []


class MagicGenerator(RecipeGenerator):
    def layers(self, p, envelope):
        echo = envelope | {"attack": min(p.duration / 4, 0.12)}
        air = self.air(p, echo)
        if self.key in ("fireball", "poison-explosion", "lightning-strike"):
            air.color = "white"
            air.filter = Filter(mode="bandpass", cutoff=p.cutoff * 0.5, modulation_depth=1.2)
        if self.key in ("teleport", "ice-projectile", "magic-charge"):
            overtone = AdditiveLayer(name="Chimes", frequency=min(4000, p.frequency * 1.498),
                                     pan=0.35, gain_db=-14, envelope=echo)
        else:
            overtone = FMLayer(name="Overtone", frequency=min(2000, p.frequency * 1.498),
                              ratio=1.25, index=1.4, pan=0.35, gain_db=-17, envelope=echo)
        overtone.gain_db -= 6 * p.grit
        return [self.body(p, envelope), air, overtone]

    def master(self, p):
        if self.key in ("teleport", "ice-projectile", "arcane-blast", "shadow-spell"):
            return [Effect(kind="reverb", time=min(0.42, p.duration / 3), amount=0.65, mix=0.21)]
        if self.key in ("lightning-strike", "fireball"):
            return [Effect(kind="saturation", amount=p.texture * 0.33, mix=0.25)]
        return []


class CreatureGenerator(RecipeGenerator):
    def layers(self, p, envelope):
        body = self.body(p, envelope)
        body.feedback = min(1.5, p.texture + 0.45 * p.grit)
        body.modulation = Modulation(tremolo=0.2 + 0.45 * p.texture, rate=16 if self.key == "demon-roar" else 9)
        return [body, self.air(p, envelope, "brown"),
                FMLayer(name="Throat", frequency=max(20, p.frequency * 0.53),
                        ratio=2.7, index=2, gain_db=-12, envelope=envelope)]


class ImpactGenerator(RecipeGenerator):
    def layers(self, p, envelope):
        transient = envelope | {"attack": 0.001, "decay": min(p.decay, 0.11), "sustain": 0}
        if self.key in ("glass-shatter", "stone-break"):
            debris = GranularLayer(name="Fragments", frequency=min(2000, p.frequency * 1.4),
                                   grain_size=0.027, density=60, pitch_spread=10,
                                   gain_db=-17, offset=min(0.08, p.duration / 5), envelope=envelope)
        else:
            debris = NoiseLayer(name="Debris", color="brown", cutoff=p.cutoff / 3,
                               gain_db=-17, offset=min(0.08, p.duration / 5), envelope=envelope)
        return [self.body(p, envelope), self.air(p, transient, "white"), debris]


class EnvironmentGenerator(RecipeGenerator):
    def layers(self, p, envelope):
        swell = envelope | {"attack": min(p.duration / 3, 1), "sustain": 0.5}
        body = self.body(p, swell)
        body.gain_db = -15 - p.texture * 30
        air = self.air(p, swell, "brown")
        if self.key == "portal":
            reflections = SubtractiveLayer(name="Resonant field", frequency=p.frequency * 0.5,
                                           gain_db=-16, envelope=swell,
                                           filter=Filter(mode="lowpass", cutoff=p.cutoff, resonance=2,
                                                         modulation_depth=1.5, modulation_rate=0.4))
        else:
            reflections = NoiseLayer(name="Reflections", cutoff=p.cutoff * 0.72,
                                     pan=-0.55, gain_db=-18, envelope=swell)
        if self.key in ("wind", "dungeon-atmosphere"):
            air.filter = Filter(mode="bandpass", cutoff=p.cutoff * 0.52,
                                modulation_depth=1.1, modulation_rate=0.35)
        return [body, air, reflections]

    def master(self, p):
        return [Effect(kind="reverb", time=min(0.9, p.duration / 3), amount=0.45, mix=0.16)]


# duration, fundamental, modulator ratio, pitch sweep, cutoff, decay, texture
RECIPES = {
    (WeaponGenerator, "Weapons"): {
        "Sword Swing": (.38, 340, 2.41, 20, 6800, .21, .87),
        "Sword Impact": (.63, 255, 3.31, 7, 7200, .33, .72),
        "Heavy Sword Impact": (1.1, 92, 2.95, 13, 4600, .54, .73),
        "Axe Impact": (.78, 128, 2.71, 9, 3200, .39, .81),
        "Hammer Impact": (.92, 65, 1.72, 14, 2100, .43, .68),
        "Dagger Slash": (.21, 590, 3.12, 19, 9800, .12, .9),
        "Bow Release": (.31, 210, 1.91, 8, 2900, .16, .58),
        "Projectile Impact": (.27, 154, 1.35, 12, 5300, .08, .62),
        "Critical Hit": (.95, 410, 2.17, -7, 7300, .43, .69),
    },
    (MagicGenerator, "Magic"): {
        "Fireball": (1.25, 94, 1.45, 16, 4500, .52, .88),
        "Ice Projectile": (.75, 580, 2.89, 12, 8400, .42, .47),
        "Lightning Strike": (.83, 126, 5.17, 19, 11500, .31, .98),
        "Poison Explosion": (1.36, 84, 2.28, -8, 2600, .64, .76),
        "Arcane Blast": (1.1, 280, 1.5, 14, 6200, .49, .59),
        "Shadow Spell": (1.6, 68, 2.61, -13, 1400, .87, .72),
        "Teleport": (.9, 490, 1.66, -20, 5400, .52, .42),
        "Magic Charge": (2.4, 210, 1.25, -19, 3700, 1.55, .32),
    },
    (CreatureGenerator, "Creatures"): {
        "Monster Growl": (1.6, 61, 1.73, 7, 1100, .95, .77),
        "Demon Roar": (2.1, 43, 2.45, 12, 1900, 1.2, .89),
        "Creature Attack": (.78, 114, 2.32, -5, 2800, .44, .8),
        "Undead Death": (1.85, 76, 1.63, 14, 1250, 1.18, .57),
        "Boss Ability": (2.6, 54, 3.71, -17, 4100, 1.57, .93),
        "Creature Footsteps": (.42, 49, 1.24, 6, 780, .23, .72),
    },
    (ImpactGenerator, "Impacts"): {
        "Light Impact": (.25, 188, 1.43, 7, 4800, .13, .42),
        "Heavy Impact": (.87, 54, 1.32, 18, 2200, .45, .68),
        "Explosion": (1.9, 37, 1.82, 21, 4300, 1.02, .98),
        "Stone Break": (.96, 103, 2.94, 12, 3600, .48, .91),
        "Metal Collision": (1.43, 430, 3.68, 6, 9000, .78, .61),
        "Glass Shatter": (.84, 920, 2.69, 11, 13200, .46, .94),
    },
    (EnvironmentGenerator, "Environments"): {
        "Portal": (2.8, 108, 1.44, -15, 3200, 1.44, .48),
        "Magical Ambience": (4.0, 162, 1.33, -3, 5200, 2.15, .28),
        "Dungeon Atmosphere": (4.7, 39, 2.28, 3, 920, 2.9, .68),
        "Wind": (4.0, 31, 1.2, 0, 2700, 2.3, .99),
        "Environmental Destruction": (2.8, 48, 1.81, 14, 3600, 1.43, .91),
    },
}


def catalog():
    generators = [factory(name, category, values)
                  for (factory, category), recipes in RECIPES.items()
                  for name, values in recipes.items()]
    return {generator.key: generator for generator in generators}




