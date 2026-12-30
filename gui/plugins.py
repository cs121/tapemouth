"""Names, categories, starting values and settings of the effect plug-ins, plus their channel strip menu."""

import re

from PySide6.QtWidgets import QMenu
from pydantic import TypeAdapter

from models.processing import Effect, default_bands
from services.storage import atomic_write

PLUGIN_NAMES = {
    "channel_eq": "Channel EQ", "eq": "Single Band EQ", "lowpass": "Low Pass", "highpass": "High Pass",
    "compressor": "Compressor", "limiter": "Limiter", "noise_gate": "Noise Gate", "gain": "Gain",
    "delay": "Echo", "filtered_delay": "Tape Delay", "reverb": "Reverb", "convolution": "Space Designer",
    "shimmer": "Shimmer", "distortion": "Distortion", "saturation": "Overdrive", "bitcrusher": "Bitcrusher",
    "chorus": "Chorus", "flanger": "Flanger", "phaser": "Phaser", "tremolo": "Tremolo",
    "stereo_width": "Stereo Spread", "pitch_shift": "Pitch Shifter", "impact_rack": "Impact Designer",
    "spectral_rack": "Spectral Space", "tape_rack": "Broken Tape", "material_resonator": "Material Resonator",
}


def effect_name(effect):
    return PLUGIN_NAMES[effect.kind] if effect.plugin is None else effect.plugin.name


CATEGORIES = (
    ("Delay", ("delay", "filtered_delay")), ("Distortion", ("bitcrusher", "distortion", "saturation")),
    ("Dynamics", ("compressor", "limiter", "noise_gate")), ("EQ", ("channel_eq", "eq")),
    ("Filter", ("highpass", "lowpass")), ("Imaging", ("stereo_width",)),
    ("Modulation", ("chorus", "flanger", "phaser", "tremolo")), ("Pitch", ("pitch_shift",)),
    ("Reverb", ("reverb", "shimmer", "convolution")),
    ("Sound Design", ("impact_rack", "spectral_rack", "tape_rack", "material_resonator")), ("Utility", ("gain",)),
)
# Insert effects start fully wet, time and modulation effects start blended.
STARTING_VALUES = {
    "channel_eq": {"mix": 1}, "eq": {"mix": 1}, "lowpass": {"mix": 1, "frequency": 6000},
    "highpass": {"mix": 1, "frequency": 80}, "compressor": {"mix": 1}, "noise_gate": {"mix": 1, "threshold": -50,
                                                                                    "attack_ms": 1},
    "limiter": {"mix": 1, "threshold": -1, "release_ms": 80}, "gain": {"mix": 1}, "tremolo": {"mix": 1, "rate": 5},
    "stereo_width": {"mix": 1, "amount": 0.65}, "pitch_shift": {"mix": 1}, "bitcrusher": {"mix": 1, "amount": 0.35},
    "distortion": {"mix": 0.5, "amount": 0.3, "oversample": 4}, "saturation": {"mix": 1, "oversample": 4,
                                                                             "amount": 0.25},
    "reverb": {"time": 0.7, "mix": 0.25}, "delay": {"time": 0.375, "mix": 0.25},
    "filtered_delay": {"time": 0.375, "mix": 0.3}, "chorus": {"rate": 0.8, "mix": 0.4},
    "flanger": {"rate": 0.3}, "phaser": {"rate": 0.4, "frequency": 900, "mix": 0.6},
    "impact_rack": {"mix": 0.65, "frequency": 220}, "spectral_rack": {"mix": 0.65, "frequency": 220},
    "tape_rack": {"mix": 0.65, "frequency": 220}, "material_resonator": {"mix": 0.65, "frequency": 220},
}


def eq(*changes, makeup_db=0.0):
    bands = default_bands()
    for index, update in changes:
        bands[index] = bands[index].model_copy(update={"enabled": True} | update)
    return {"bands": bands, "makeup_db": makeup_db}


FACTORY_SETTINGS = {
    "channel_eq": {
        "Vocal Presence": eq((0, {"frequency": 90}), (3, {"frequency": 350, "gain_db": -2.5}),
                             (5, {"frequency": 4200, "gain_db": 3}), (6, {"frequency": 10000, "gain_db": 2})),
        "Kick Weight": eq((1, {"frequency": 65, "gain_db": 4}), (3, {"frequency": 380, "gain_db": -5}),
                          (5, {"frequency": 3800, "gain_db": 3})),
        "Remove Mud": eq((0, {"frequency": 35}), (2, {"frequency": 260, "gain_db": -4, "q": 1.1})),
        "Small Speaker": eq((0, {"frequency": 380}), (4, {"frequency": 1500, "gain_db": 5}), (7, {"frequency": 4200})),
        "Behind a Wall": eq((1, {"frequency": 140, "gain_db": 3}), (7, {"frequency": 520})),
        "Air": eq((6, {"frequency": 11000, "gain_db": 5})),
    },
    "compressor": {
        "Gentle Glue": {"threshold": -18, "ratio": 2, "knee": 10, "attack_ms": 30, "release_ms": 180, "makeup_db": 2},
        "Punchy Drums": {"threshold": -20, "ratio": 5, "knee": 3, "attack_ms": 22, "release_ms": 70, "makeup_db": 4},
        "Voice Leveler": {"threshold": -26, "ratio": 3.5, "knee": 8, "attack_ms": 6, "release_ms": 140,
                          "makeup_db": 6},
        "Smash": {"threshold": -38, "ratio": 12, "knee": 2, "attack_ms": 1, "release_ms": 60, "makeup_db": 12},
    },
    "limiter": {
        "Game Asset −1 dB": {"threshold": -1, "makeup_db": 3, "release_ms": 80},
        "Loud": {"threshold": -0.5, "makeup_db": 8, "release_ms": 50},
        "Safety": {"threshold": -0.3, "makeup_db": 0, "release_ms": 120},
    },
    "reverb": {
        "Small Room": {"time": 0.12, "amount": 0.5, "mix": 0.2}, "Stone Chamber": {"time": 0.6, "amount": 0.7, "mix": 0.3},
        "Cathedral": {"time": 1.8, "amount": 0.9, "mix": 0.4}, "Dark Void": {"time": 2, "amount": 1, "mix": 0.65},
    },
    "delay": {"Slapback": {"time": 0.09, "amount": 0.2, "mix": 0.3}, "Long Trails": {"time": 0.6, "amount": 0.75, "mix": 0.35}},
    "noise_gate": {"Tight Drums": {"threshold": -35, "attack_ms": 0.5, "release_ms": 60},
                   "Room Noise": {"threshold": -55, "attack_ms": 3, "release_ms": 250}},
}
CHAIN = TypeAdapter(list[Effect])


def configured(kind, setting=None, **values):
    return new_effect(kind).model_copy(update=(FACTORY_SETTINGS[kind][setting] if setting else {}) | values)


def channel_settings():
    """Channel strip settings for audio tracks, buses and the stereo output: {category: {name: effects}}."""
    return {
        "Voice": {
            "Natural Voice": [configured("channel_eq", "Vocal Presence"), configured("compressor", "Voice Leveler")],
            "Radio Message": [configured("channel_eq", "Small Speaker"), configured("saturation", amount=0.45),
                              configured("compressor", "Smash", makeup_db=8.0)],
            "Demon": [configured("pitch_shift", semitones=-7.0), configured("saturation", amount=0.3),
                      configured("reverb", "Stone Chamber")],
        },
        "Drums & Impacts": {
            "Punch": [configured("channel_eq", "Kick Weight"), configured("compressor", "Punchy Drums")],
            "Crushed": [configured("compressor", "Smash"), configured("bitcrusher", mix=0.3)],
            "Impact Designer": [configured("impact_rack"), configured("limiter", "Safety")],
        },
        "Ambience": {
            "Behind a Wall": [configured("channel_eq", "Behind a Wall"), configured("reverb", "Small Room")],
            "Dark Hall": [configured("lowpass", frequency=3200.0), configured("reverb", "Cathedral")],
            "Frozen Space": [configured("spectral_rack"), configured("stereo_width")],
        },
        "Mastering": {
            "Game Asset": [configured("channel_eq"), configured("compressor", "Gentle Glue"),
                           configured("limiter", "Game Asset −1 dB")],
            "Loud and Dense": [configured("compressor", "Gentle Glue"), configured("saturation", mix=0.3),
                               configured("limiter", "Loud")],
        },
    }


def new_effect(kind, ir_sample_id=""):
    values = dict(STARTING_VALUES.get(kind, {}))
    if kind == "channel_eq":
        values["bands"] = default_bands()
    if kind == "convolution":
        values["ir_sample_id"] = ir_sample_id
    return Effect(kind=kind, **values)


def fill_plugin_menu(menu, choose):
    """Add the categories of the insert menu; `choose` receives the effect kind."""
    for category, kinds in CATEGORIES:
        section = menu.addMenu(category)
        for kind in kinds:
            section.addAction(PLUGIN_NAMES[kind], lambda kind=kind: choose(kind))


def plugin_menu(parent, choose, effect=None, *, remove=None, bypass=None, open_window=None):
    menu = QMenu(parent)
    if effect is not None:
        menu.addAction("No Plug-in", remove)
        menu.addSeparator()
        menu.addAction(f"Open {effect_name(effect)}", open_window)
        action = menu.addAction("Bypass", bypass)
        action.setCheckable(True)
        action.setChecked(not effect.enabled)
        menu.addSeparator()
    fill_plugin_menu(menu, choose)
    return menu


class SettingsStore:
    """User settings of plug-ins and channel strips as small JSON files below the workstation folder."""

    def __init__(self, root):
        self.root = root

    @staticmethod
    def file_name(name):
        return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:80] or "Setting"

    def names(self, group):
        return sorted((path.stem for path in (self.root / group).glob("*.json")), key=str.casefold)

    def save(self, group, name, effects):
        folder = self.root / group
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write(folder / f"{self.file_name(name)}.json", CHAIN.dump_json(effects, indent=2))

    def load(self, group, name):
        return CHAIN.validate_json((self.root / group / f"{name}.json").read_bytes())

    def delete(self, group, name):
        (self.root / group / f"{name}.json").unlink(missing_ok=True)
