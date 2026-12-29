from audio.generators.base_generator import Generator
from models.layer import AdditiveLayer, AmbientCallsLayer, EuclideanDroneLayer, Partial
from models.preset import SoundSpecification
from models.processing import Effect, Filter, Modulation
from models.vault import VaultParameters


class VaultResonance(Generator):
    name = "Vault Resonance"
    parameters = VaultParameters

    def schema(self):
        return {**super().schema(), "parameters": self.parameters.model_json_schema()}

    def create(self, parameters=None):
        p = self.parameters.model_validate(parameters if parameters is not None else {})
        root = 440 * 2 ** ((p.note - 69) / 12)
        bed_envelope = {"attack": min(4, p.duration * 0.24), "decay": 2.5,
                        "sustain": 0.8, "release": min(4, p.duration * 0.23)}
        room = Effect(kind="reverb", mix=0.48 * p.space, time=0.36 + 1.55 * p.space, amount=0.76)
        echo = Effect(kind="delay", time=45 / p.bpm, amount=0.52, mix=0.24 * p.space)
        layers = [
            AdditiveLayer(name="Stone pressure", frequency=root / 2, gain_db=-18, envelope=bed_envelope,
                          partials=[Partial(), Partial(harmonic=2, amplitude=0.28),
                                    Partial(harmonic=3, amplitude=0.16, detune=4),
                                    Partial(harmonic=5, amplitude=0.07, detune=-8)],
                          filter=Filter(mode="lowpass", cutoff=420, modulation_depth=0.75 * p.movement,
                                        modulation_rate=0.11)),
            AdditiveLayer(name="Upper reflections", frequency=root * 2, gain_db=-30 + 15 * p.overtone,
                          enabled=p.overtone > 0, envelope=bed_envelope,
                          partials=[Partial(amplitude=0.51), Partial(harmonic=1, amplitude=0.38,
                                                                    detune=4 + 23 * p.movement),
                                    Partial(harmonic=2, amplitude=0.19, detune=-19),
                                    Partial(harmonic=3, amplitude=0.10, detune=11)],
                          modulation=Modulation(tremolo=0.36 * p.movement, rate=0.19),
                          effects=[Effect(kind="chorus", mix=0.48 * p.movement, rate=0.18, amount=0.62), echo, room]),
            EuclideanDroneLayer(name="Mineral haze", frequency=root, gain_db=-28 + 12 * p.texture,
                                enabled=p.texture > 0, envelope=bed_envelope, density=7 + 17 * p.texture,
                                grain_size=0.35 + 0.31 * p.texture, texture_depth=p.texture,
                                pitch_spread=3.1 * p.movement, bend_depth=3.6 * p.movement,
                                position_spread=0.08 + 0.85 * p.texture, pan_spread=0.18 + 0.75 * p.movement,
                                intervals=[0, -12, 7, -5], effects=[room]),
            AmbientCallsLayer(name="Distant voices", frequency=115, gain_db=-16,
                              pitch=max(-24, min(24, p.note - 48)), enabled=p.activity > 0,
                              events_per_minute=72 * p.activity, distance=p.distance,
                              event_length=p.call_length, event_detune=p.call_detune, grain_size=p.grain_size,
                              grain_density=p.grain_density, grain_spray=p.grain_spray,
                              lfo_rate=p.call_lfo_rate, filter_lfo=p.call_filter_lfo,
                              grain_lfo=p.call_grain_lfo, pan_lfo=p.call_pan_lfo,
                              mode="granular" if p.granular_calls else "raw"),
        ]
        return SoundSpecification(name=self.name, category="Ambience", generator_type="vault-resonance",
                                  duration=p.duration, layers=layers, vault_parameters=p)
