"""Names, categories, starting values and settings of the effect plug-ins, plus their channel strip menu."""

import re

from PySide6.QtWidgets import QMenu
from pydantic import TypeAdapter

from models.processing import REAL_TIME_ONLY, Effect, default_bands
from services.storage import atomic_write

PLUGIN_NAMES = {
    "channel_eq": "Channel EQ", "eq": "Single Band EQ", "lowpass": "Low Pass", "highpass": "High Pass",
    "compressor": "Compressor", "limiter": "Limiter", "noise_gate": "Noise Gate", "gain": "Gain",
    "delay": "Echo", "filtered_delay": "Tape Delay", "reverb": "Reverb", "convolution": "Space Designer",
    "shimmer": "Shimmer", "distortion": "Distortion", "saturation": "Overdrive", "bitcrusher": "Bitcrusher",
    "chorus": "Chorus", "flanger": "Flanger", "phaser": "Phaser", "tremolo": "Tremolo",
    "stereo_width": "Stereo Spread", "pitch_shift": "Pitch Shifter", "impact_rack": "Impact Designer",
    "spectral_rack": "Spectral Space", "tape_rack": "Broken Tape", "material_resonator": "Material Resonator",
    "vintage_eq": "Vintage EQ", "stereo_delay": "Stereo Delay", "multiband": "Multiband Compressor", "de_esser": "De-Esser",
    "transient": "Transient Shaper", "auto_filter": "Auto Filter", "amp": "Guitar Amp", "rotary": "Rotor Cabinet",
    "hardware": "Hardware Insert",
}


def effect_name(effect):
    return PLUGIN_NAMES[effect.kind] if effect.plugin is None else effect.plugin.name


CATEGORIES = (
    ("Amps", ("amp", "rotary")), ("Delay", ("stereo_delay", "delay", "filtered_delay")),
    ("Distortion", ("bitcrusher", "distortion", "saturation")),
    ("Dynamics", ("compressor", "multiband", "limiter", "noise_gate", "de_esser", "transient")),
    ("EQ", ("channel_eq", "vintage_eq", "eq")), ("Filter", ("auto_filter", "highpass", "lowpass")), ("Imaging", ("stereo_width",)),
    ("Modulation", ("chorus", "flanger", "phaser", "tremolo")), ("Pitch", ("pitch_shift",)),
    ("Reverb", ("reverb", "shimmer", "convolution")),
    ("Sound Design", ("impact_rack", "spectral_rack", "tape_rack", "material_resonator")), ("Utility", ("gain", "hardware")),
)
# Insert effects start fully wet, time and modulation effects start blended.
STARTING_VALUES = {
    "channel_eq": {"mix": 1}, "eq": {"mix": 1}, "lowpass": {"mix": 1, "frequency": 6000},
    "highpass": {"mix": 1, "frequency": 80}, "compressor": {"mix": 1}, "noise_gate": {"mix": 1, "threshold": -50,
                                                                                    "attack_ms": 1},
    "limiter": {"mix": 1, "threshold": -1, "release_ms": 80, "true_peak": True}, "gain": {"mix": 1}, "tremolo": {"mix": 1, "rate": 5},
    "stereo_width": {"mix": 1, "amount": 0.65}, "pitch_shift": {"mix": 1}, "bitcrusher": {"mix": 1, "amount": 0.35},
    "distortion": {"mix": 0.5, "amount": 0.3, "oversample": 4}, "saturation": {"mix": 1, "oversample": 4,
                                                                             "amount": 0.25},
    "reverb": {"style": "hall", "time": 0.4, "size": 0.55, "motion": 0.3, "low_cut": 100, "mix": 0.25},
    "vintage_eq": {"mix": 1, "drive": 0.2}, "multiband": {"mix": 1, "ratio": 2.5, "attack_ms": 12},
    "stereo_delay": {"style": "digital", "sync": "1/8D", "sync_right": "1/8D", "time": 0.375, "time_right": 0.375, "amount": 0.4,
                     "motion": 0, "mix": 0.25},
    "de_esser": {"mix": 1, "frequency": 6000, "threshold": -30, "amount": 0.35}, "transient": {"mix": 1},
    "auto_filter": {"mix": 1, "frequency": 800, "motion": 0, "attack_ms": 5, "release_ms": 150}, "amp": {"mix": 1},
    "rotary": {"mix": 1, "motion": 0.0, "amount": 0.7, "drive": 0.15},
    "hardware": {"mix": 1},
    "delay": {"time": 0.375, "mix": 0.25},
    "filtered_delay": {"time": 0.375, "mix": 0.3}, "chorus": {"rate": 0.8, "mix": 0.4},
    "flanger": {"rate": 0.3}, "phaser": {"style": "vintage", "rate": 0.4, "frequency": 900, "mix": 0.6},
    "impact_rack": {"mix": 0.65, "frequency": 220}, "spectral_rack": {"mix": 0.65, "frequency": 220},
    "tape_rack": {"mix": 0.65, "frequency": 220}, "material_resonator": {"mix": 0.65, "frequency": 220},
}


def eq(*changes, makeup_db=0.0):
    bands = default_bands()
    for index, update in changes:
        bands[index] = bands[index].model_copy(update={"enabled": True} | update)
    return {"bands": bands, "makeup_db": makeup_db}


def comp(style, threshold, ratio, attack_ms, release_ms, makeup_db, knee=6.0, detector_hz=20.0, mix=1.0):
    return dict(style=style, threshold=float(threshold), ratio=float(ratio), attack_ms=float(attack_ms), release_ms=float(release_ms),
                makeup_db=float(makeup_db), knee=float(knee), detector_hz=float(detector_hz), mix=mix)


def room(style, time, size, mix, damping=0.4, predelay_ms=0.0, low_cut=120.0, high_cut=20000.0, motion=0.3, width=1.0):
    return dict(style=style, time=time, size=size, mix=mix, damping=damping, predelay_ms=float(predelay_ms), low_cut=low_cut,
                high_cut=high_cut, motion=motion, width=width)


def echoes(style, left, right, amount, mix, ping_pong=False, low_cut=20.0, high_cut=20000.0, motion=0.0, drive=0.0):
    """`left` and `right` are note lengths, or seconds."""
    update = dict(style=style, amount=amount, mix=mix, ping_pong=ping_pong, low_cut=low_cut, high_cut=high_cut, motion=motion, drive=drive)
    for time, sync, value in (("time", "sync", left), ("time_right", "sync_right", right)):
        update |= {sync: value} if isinstance(value, str) else {sync: "off", time: value}
    return update


def console(style, low, low_hz, mid, mid_hz, high, high_hz, drive=0.2):
    return dict(style=style, low_db=float(low), low_hz=float(low_hz), mid_db=float(mid), mid_hz=float(mid_hz), high_db=float(high),
                high_hz=float(high_hz), drive=drive)


def bands(ratio, attack_ms, release_ms, *levels, splits=(120.0, 900.0, 5000.0)):
    """`levels` holds threshold and gain of each band from low to high."""
    names = ("low_threshold", "low_db", "low_mid_threshold", "low_mid_db", "high_mid_threshold", "high_mid_db", "high_threshold", "high_db")
    return dict(zip(("low_split", "mid_split", "high_split"), splits), ratio=ratio, attack_ms=attack_ms, release_ms=release_ms,
                **dict(zip(names, map(float, levels))))


def amplifier(style, amount, bass, middle, treble, makeup_db=0.0):
    return dict(style=style, amount=amount, low_db=float(bass), mid_db=float(middle), high_db=float(treble), makeup_db=float(makeup_db))


FACTORY_SETTINGS = {
    "channel_eq": {
        "Vocal Presence": eq((0, {"frequency": 90}), (3, {"frequency": 350, "gain_db": -2.5}),
                             (5, {"frequency": 4200, "gain_db": 3}), (6, {"frequency": 10000, "gain_db": 2})),
        "Warm Vocal": eq((0, {"frequency": 80}), (2, {"frequency": 180, "gain_db": 2}), (4, {"frequency": 900, "gain_db": -2}),
                         (6, {"frequency": 9000, "gain_db": 1.5})),
        "Speech": eq((0, {"frequency": 100}), (2, {"frequency": 220, "gain_db": -3}), (5, {"frequency": 3200, "gain_db": 3.5})),
        "Kick Weight": eq((1, {"frequency": 65, "gain_db": 4}), (3, {"frequency": 380, "gain_db": -5}),
                          (5, {"frequency": 3800, "gain_db": 3})),
        "Snare Crack": eq((0, {"frequency": 90}), (2, {"frequency": 200, "gain_db": 3}), (3, {"frequency": 550, "gain_db": -3}),
                          (5, {"frequency": 5000, "gain_db": 4})),
        "Hi-Hat Clean": eq((0, {"frequency": 320}), (4, {"frequency": 1300, "gain_db": -2}), (6, {"frequency": 10000, "gain_db": 2.5})),
        "Bass Definition": eq((0, {"frequency": 32}), (1, {"frequency": 80, "gain_db": 2}), (2, {"frequency": 250, "gain_db": -3.5}),
                              (4, {"frequency": 900, "gain_db": 3})),
        "Acoustic Guitar": eq((0, {"frequency": 80}), (2, {"frequency": 210, "gain_db": -3}), (5, {"frequency": 5000, "gain_db": 2}),
                              (6, {"frequency": 11000, "gain_db": 2.5})),
        "Electric Guitar": eq((0, {"frequency": 95}), (3, {"frequency": 420, "gain_db": -2}), (5, {"frequency": 2600, "gain_db": 2.5}),
                              (7, {"frequency": 11000})),
        "Piano Space": eq((0, {"frequency": 45}), (3, {"frequency": 330, "gain_db": -2.5}), (6, {"frequency": 9000, "gain_db": 2})),
        "Synth Pad Bed": eq((0, {"frequency": 160}), (4, {"frequency": 2500, "gain_db": -3, "q": 0.6}), (6, {"frequency": 12000, "gain_db": 2})),
        "Remove Mud": eq((0, {"frequency": 35}), (2, {"frequency": 260, "gain_db": -4, "q": 1.1})),
        "Master Polish": eq((0, {"frequency": 25}), (1, {"frequency": 70, "gain_db": 1}), (3, {"frequency": 350, "gain_db": -1}),
                            (6, {"frequency": 12000, "gain_db": 1.5})),
        "Small Speaker": eq((0, {"frequency": 380}), (4, {"frequency": 1500, "gain_db": 5}), (7, {"frequency": 4200})),
        "Behind a Wall": eq((1, {"frequency": 140, "gain_db": 3}), (7, {"frequency": 520})),
        "Air": eq((6, {"frequency": 11000, "gain_db": 5})),
    },
    "compressor": {
        "Gentle Glue": comp("clean", -18, 2, 30, 180, 2, 10), "Punchy Drums": comp("clean", -20, 5, 22, 70, 4, 3),
        "Voice Leveler": comp("clean", -26, 3.5, 6, 140, 6, 8), "Smash": comp("clean", -38, 12, 1, 60, 12, 2),
        "Vocal Opto": comp("opto", -24, 4, 10, 60, 6), "Vocal FET": comp("fet", -20, 4, 4, 80, 5),
        "Vocal in Your Face": comp("fet", -28, 8, 1.5, 50, 10), "Bass Hold": comp("opto", -22, 5, 15, 80, 5),
        "Slap Bass": comp("fet", -18, 6, 8, 60, 5), "Snare Snap": comp("fet", -18, 6, 18, 60, 4),
        "Kick Punch": comp("fet", -16, 4, 25, 80, 3), "Drum Bus": comp("bus", -18, 4, 20, 100, 3, 6, 90),
        "Parallel Drums": comp("fet", -36, 16, 0.5, 60, 14, mix=0.35), "Mix Bus Glue": comp("bus", -14, 2, 30, 120, 1.5, 6, 80),
        "Acoustic Guitar": comp("opto", -22, 3, 12, 70, 4), "Piano Even": comp("opto", -20, 2.5, 20, 90, 3),
        "Duck under Key": comp("clean", -34, 8, 2, 180, 0),
    },
    "limiter": {
        "Game Asset −1 dB": {"threshold": -1, "makeup_db": 3, "release_ms": 80},
        "Loud": {"threshold": -0.5, "makeup_db": 8, "release_ms": 50},
        "Streaming −1 dB": {"threshold": -1, "makeup_db": 4, "release_ms": 120},
        "Safety": {"threshold": -0.3, "makeup_db": 0, "release_ms": 120},
    },
    "reverb": {
        "Small Room": room("room", 0.09, 0.25, 0.2), "Drum Room": room("room", 0.16, 0.5, 0.22, 0.3, 5),
        "Wooden Studio": room("room", 0.12, 0.6, 0.2, 0.6), "Bathroom": room("room", 0.24, 0.15, 0.3, 0.1),
        "Vocal Plate": room("plate", 0.38, 0.5, 0.2, 0.3, 30, 220), "Bright Plate": room("plate", 0.5, 0.6, 0.25, 0.1, 15, 200),
        "Snare Plate": room("plate", 0.26, 0.4, 0.25, 0.35, 0, 250), "Stone Chamber": room("chamber", 0.6, 0.5, 0.3, 0.3),
        "Warm Chamber": room("chamber", 0.4, 0.45, 0.22, 0.65, 15), "Concert Hall": room("hall", 0.48, 0.6, 0.25, 0.4, 25),
        "Ballad Hall": room("hall", 0.65, 0.7, 0.28, 0.45, 45, 180, 9000.0), "Cathedral": room("hall", 1.5, 1.0, 0.4, 0.5, 40),
        "Dark Void": room("hall", 2.0, 1.0, 0.65, 0.85, 20, 40, 3500.0, 0.8), "Endless Pad": room("hall", 2.0, 0.9, 0.5, 0.2, 0, 200, 14000.0, 1.0),
    },
    "stereo_delay": {
        "Quarter Echo": echoes("digital", "1/4", "1/4", 0.35, 0.22), "Dotted Eighth": echoes("digital", "1/8D", "1/8D", 0.4, 0.25, high_cut=9000.0),
        "Ping-Pong Eighths": echoes("digital", "1/8", "1/8", 0.5, 0.28, True), "Wide Dotted": echoes("digital", "1/8D", "1/4", 0.4, 0.25),
        "Slapback": echoes("tape", 0.095, 0.105, 0.1, 0.28, motion=0.1, drive=0.2),
        "Tape Throw": echoes("tape", "1/4", "1/4", 0.6, 0.3, False, 200.0, 6000.0, 0.25, 0.35),
        "Dub Echo": echoes("analog", "1/4D", "1/4D", 0.8, 0.35, False, 180.0, 3000.0, 0.2, 0.5),
        "Doubler": echoes("digital", 0.017, 0.029, 0.0, 0.4, motion=0.15), "Vocal Depth": echoes("analog", "1/8", "1/4", 0.3, 0.16, low_cut=250.0),
        "Long Trails": echoes("tape", "1/2", "1/4D", 0.75, 0.3, True, 150.0, 7000.0, 0.3),
    },
    "vintage_eq": {
        "British Drums": console("british", 3, 80, -2, 400, 3, 10000, 0.35), "Vocal Air": console("tube", 0, 100, 1, 3000, 4, 12000),
        "Warm Bass": console("tube", 4, 60, 0, 700, -1, 8000, 0.35), "Guitar Bite": console("american", -1, 150, 3, 2500, 2, 8000, 0.3),
        "Snare Body": console("american", 3, 200, -2, 600, 3, 7000, 0.3), "Mix Sweetener": console("tube", 1.5, 50, 0, 1000, 1.5, 14000, 0.15),
        "Console Color": console("british", 0, 100, 0, 1000, 0, 10000, 0.5),
    },
    "multiband": {
        "Master Gentle": bands(1.8, 25.0, 160.0, -22, 0.5, -22, 0, -24, 0, -28, 0.5),
        "Master Dense": bands(3.0, 12.0, 110.0, -26, 3, -28, 2.5, -30, 3, -34, 3.5),
        "Tight Low End": bands(4.0, 15.0, 120.0, -24, 2, -10, 0, -10, 0, -10, 0),
        "Tame Harshness": bands(3.0, 4.0, 90.0, 0, 0, 0, 0, -30, 0, -34, 0, splits=(120.0, 2200.0, 6500.0)),
        "Voice Polish": bands(2.5, 8.0, 110.0, -30, -1, -26, 1, -28, 2, -32, 2, splits=(150.0, 1000.0, 5500.0)),
    },
    "de_esser": {"Soft": {"frequency": 6000.0, "threshold": -28.0, "amount": 0.25}, "Female Voice": {"frequency": 7000.0, "threshold": -32.0, "amount": 0.4},
                 "Male Voice": {"frequency": 5200.0, "threshold": -32.0, "amount": 0.4}, "Cymbals": {"frequency": 8500.0, "threshold": -30.0, "amount": 0.35}},
    "transient": {"More Attack": {"punch": 0.4}, "Drum Snap": {"punch": 0.6, "sustain": -0.2}, "Dry Drums": {"sustain": -0.6},
                  "Bigger Room": {"sustain": 0.5}, "Soften": {"punch": -0.5}},
    "auto_filter": {
        "Funk Wah": {"style": "bandpass", "frequency": 450.0, "emphasis": 0.55, "sweep": 0.6, "motion": 0.0, "attack_ms": 5.0, "release_ms": 140.0},
        "Slow Sweep": {"frequency": 900.0, "emphasis": 0.35, "sweep": 0.0, "motion": 0.7, "rate": 0.1},
        "Pulsing Filter": {"frequency": 700.0, "emphasis": 0.45, "sweep": 0.0, "motion": 0.6, "rate": 4.0},
        "Closing Hits": {"frequency": 6000.0, "emphasis": 0.3, "sweep": -0.7, "motion": 0.0, "attack_ms": 2.0, "release_ms": 200.0},
        "Radio Sweep": {"style": "highpass", "frequency": 500.0, "emphasis": 0.4, "sweep": 0.0, "motion": 0.5, "rate": 0.2},
    },
    "amp": {
        "Clean Room": amplifier("clean", 0.35, 0, 0, 2), "Edge of Breakup": amplifier("clean", 0.85, 1, 1, 1),
        "Blues Crunch": amplifier("crunch", 0.4, 1, 2, 1), "Rock Rhythm": amplifier("crunch", 0.75, 2, -1, 3),
        "Singing Lead": amplifier("lead", 0.55, 0, 3, 1), "Metal Scoop": amplifier("lead", 0.8, 4, -6, 4),
        "Round Bass": amplifier("bass", 0.25, 2, -1, 0), "Growling Bass": amplifier("bass", 0.7, 1, 3, 2),
    },
    "rotary": {
        "Slow Chorale": {"motion": 0.0, "drive": 0.1, "amount": 0.7, "tone": 0.5}, "Fast Tremolo": {"motion": 1.0, "drive": 0.1, "amount": 0.7, "tone": 0.5},
        "Rock Organ": {"motion": 1.0, "drive": 0.6, "amount": 0.8, "tone": 0.55}, "Guitar Swirl": {"motion": 0.55, "drive": 0.0, "amount": 0.6, "tone": 0.65},
    },
    "delay": {"Slapback": {"time": 0.09, "amount": 0.2, "mix": 0.3}, "Long Trails": {"time": 0.6, "amount": 0.75, "mix": 0.35}},
    "noise_gate": {"Tight Drums": {"threshold": -35, "attack_ms": 0.5, "release_ms": 60},
                   "Room Noise": {"threshold": -55, "attack_ms": 3, "release_ms": 250},
                   "Guitar Noise": {"threshold": -48, "attack_ms": 1, "release_ms": 180}},
    "phaser": {"Slow Swirl": {"style": "vintage", "rate": 0.15, "amount": 0.7, "frequency": 800.0},
               "Electric Piano": {"style": "vintage", "rate": 0.6, "amount": 0.5, "frequency": 1000.0},
               "Jet": {"style": "deep", "rate": 0.08, "amount": 0.9, "frequency": 1200.0}},
    "chorus": {"Subtle Width": {"rate": 0.4, "amount": 0.25, "mix": 0.3}, "Eighties": {"rate": 0.9, "amount": 0.6, "mix": 0.5}},
    "saturation": {"Warmth": {"amount": 0.12, "mix": 0.6}, "Hot Tape": {"amount": 0.45, "mix": 0.8}, "Bass Harmonics": {"amount": 0.5, "mix": 0.4}},
}
CHAIN = TypeAdapter(list[Effect])


def configured(kind, setting=None, **values):
    return new_effect(kind).model_copy(update=(FACTORY_SETTINGS[kind][setting] if setting else {}) | values)


def channel_settings():
    """Channel strip settings for audio tracks, buses and the stereo output: {category: {name: effects}}."""
    c = configured
    return {
        "Voice": {
            "Natural Voice": [c("channel_eq", "Vocal Presence"), c("compressor", "Vocal Opto"), c("de_esser", "Soft"), c("reverb", "Vocal Plate", mix=0.1)],
            "Pop Lead": [c("channel_eq", "Vocal Presence"), c("compressor", "Vocal FET"), c("compressor", "Vocal Opto", makeup_db=3.0),
                         c("de_esser", "Female Voice"), c("vintage_eq", "Vocal Air"), c("stereo_delay", "Vocal Depth"), c("reverb", "Vocal Plate", mix=0.14)],
            "Ballad": [c("channel_eq", "Warm Vocal"), c("compressor", "Vocal Opto"), c("de_esser", "Soft"), c("reverb", "Ballad Hall")],
            "Rap": [c("channel_eq", "Speech"), c("compressor", "Vocal in Your Face", makeup_db=7.0), c("de_esser", "Male Voice"), c("saturation", "Warmth")],
            "Backing Vocals": [c("channel_eq", "Air"), c("compressor", "Voice Leveler"), c("de_esser", "Female Voice"), c("stereo_delay", "Doubler"),
                               c("reverb", "Bright Plate")],
            "Podcast": [c("noise_gate", "Room Noise"), c("channel_eq", "Speech"), c("compressor", "Voice Leveler"), c("de_esser", "Male Voice"),
                        c("limiter", "Safety")],
            "Radio Message": [c("channel_eq", "Small Speaker"), c("saturation", amount=0.45), c("compressor", "Smash", makeup_db=8.0)],
            "Demon": [c("pitch_shift", semitones=-7.0), c("saturation", amount=0.3), c("reverb", "Stone Chamber")],
        },
        "Drums & Impacts": {
            "Punch": [c("channel_eq", "Kick Weight"), c("compressor", "Punchy Drums")],
            "Kick": [c("channel_eq", "Kick Weight"), c("compressor", "Kick Punch"), c("transient", "More Attack", punch=0.25)],
            "Snare": [c("channel_eq", "Snare Crack"), c("compressor", "Snare Snap"), c("reverb", "Snare Plate", mix=0.12)],
            "Drum Bus": [c("vintage_eq", "British Drums"), c("compressor", "Drum Bus"), c("saturation", "Warmth"), c("reverb", "Drum Room", mix=0.08)],
            "Parallel Power": [c("compressor", "Parallel Drums"), c("transient", "Drum Snap")],
            "Crushed": [c("compressor", "Smash"), c("bitcrusher", mix=0.3)],
            "Impact Designer": [c("impact_rack"), c("limiter", "Safety")],
        },
        "Bass": {
            "Solid Bass": [c("channel_eq", "Bass Definition"), c("compressor", "Bass Hold"), c("saturation", "Bass Harmonics", mix=0.2)],
            "Bass Amp": [c("compressor", "Bass Hold"), c("amp", "Round Bass")],
            "Dirty Bass": [c("amp", "Growling Bass"), c("compressor", "Slap Bass"), c("channel_eq", "Bass Definition")],
        },
        "Guitar": {
            "Clean Chorus": [c("compressor", "Acoustic Guitar"), c("amp", "Clean Room"), c("chorus", "Subtle Width"), c("reverb", "Warm Chamber")],
            "Crunch Rhythm": [c("noise_gate", "Guitar Noise"), c("amp", "Rock Rhythm"), c("channel_eq", "Electric Guitar")],
            "Lead with Echo": [c("noise_gate", "Guitar Noise"), c("amp", "Singing Lead"), c("stereo_delay", "Quarter Echo"), c("reverb", "Concert Hall", mix=0.12)],
            "Funk Wah": [c("auto_filter", "Funk Wah"), c("amp", "Clean Room"), c("compressor", "Slap Bass")],
            "Acoustic": [c("channel_eq", "Acoustic Guitar"), c("compressor", "Acoustic Guitar"), c("reverb", "Wooden Studio", mix=0.12)],
        },
        "Keys & Synths": {
            "Studio Piano": [c("channel_eq", "Piano Space"), c("compressor", "Piano Even"), c("reverb", "Concert Hall", mix=0.14)],
            "Electric Piano": [c("phaser", "Electric Piano"), c("vintage_eq", "Console Color"), c("reverb", "Warm Chamber")],
            "Wide Pad": [c("channel_eq", "Synth Pad Bed"), c("chorus", "Eighties"), c("reverb", "Endless Pad", mix=0.3)],
            "Dotted Lead": [c("compressor", "Gentle Glue"), c("stereo_delay", "Dotted Eighth"), c("reverb", "Bright Plate", mix=0.15)],
            "Pulsing Pad": [c("auto_filter", "Pulsing Filter"), c("stereo_delay", "Ping-Pong Eighths")],
        },
        "Ambience": {
            "Behind a Wall": [c("channel_eq", "Behind a Wall"), c("reverb", "Small Room")],
            "Dark Hall": [c("lowpass", frequency=3200.0), c("reverb", "Cathedral")],
            "Frozen Space": [c("spectral_rack"), c("stereo_width")],
            "Dub Space": [c("stereo_delay", "Dub Echo"), c("reverb", "Dark Void", mix=0.25)],
        },
        "Send Effects": {
            "Vocal Plate": [c("reverb", "Vocal Plate", mix=1.0)], "Large Hall": [c("reverb", "Ballad Hall", mix=1.0)],
            "Short Room": [c("reverb", "Drum Room", mix=1.0)], "Dotted Echo": [c("stereo_delay", "Dotted Eighth", mix=1.0)],
            "Tape Echo": [c("stereo_delay", "Tape Throw", mix=1.0)],
        },
        "Mastering": {
            "Game Asset": [c("channel_eq"), c("compressor", "Gentle Glue"), c("limiter", "Game Asset −1 dB")],
            "Song Balanced": [c("channel_eq", "Master Polish"), c("compressor", "Mix Bus Glue"), c("multiband", "Master Gentle"), c("limiter", "Streaming −1 dB")],
            "Song Warm": [c("vintage_eq", "Mix Sweetener"), c("compressor", "Mix Bus Glue"), c("saturation", "Warmth", mix=0.3), c("limiter", "Streaming −1 dB")],
            "Song Loud": [c("channel_eq", "Master Polish"), c("multiband", "Master Dense"), c("limiter", "Loud", makeup_db=5.0)],
            "Loud and Dense": [c("compressor", "Gentle Glue"), c("saturation", mix=0.3), c("limiter", "Loud")],
        },
    }


def new_effect(kind, ir_sample_id=""):
    values = dict(STARTING_VALUES.get(kind, {}))
    if kind == "channel_eq":
        values["bands"] = default_bands()
    if kind == "convolution":
        values["ir_sample_id"] = ir_sample_id
    return Effect(kind=kind, **values)


def fill_plugin_menu(menu, choose, live=True):
    """Add the categories of the insert menu; `choose` receives the effect kind. Sounds and regions are not `live`."""
    for category, kinds in CATEGORIES:
        section = menu.addMenu(category)
        for kind in (kind for kind in kinds if live or kind not in REAL_TIME_ONLY):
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
