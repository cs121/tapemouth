"""Builds the folder default-sounds: free recordings that replace computed sounds and come with every package.

python packaging_hooks/default_sounds.py [target] [folder with the packages]

Every package is fetched in a pinned version and checked. The recordings are stored as 16 bit FLAC."""

from io import BytesIO
import os
from pathlib import Path
import re
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from audio.patches import PATCHES, Patch  # noqa: E402
from audio.samples.sample_loader import SampleLibrary  # noqa: E402
from audio.sfz import Region, inside, read_instrument, read_sfz, regions  # noqa: E402
from models.drum_kit import DrumHit, DrumKit, DrumLayer, DrumPiece  # noqa: E402
from models.instrument import DRUM_NAMES, Instrument  # noqa: E402
from models.sample_map import SampleMap, Zone  # noqa: E402
from packaging_hooks.modelled_sounds import MODELS, RATE, recordings_of  # noqa: E402
from services.sound_library import HEADERS, Pack, download, fetch_mappings, listing, needed, recordings  # noqa: E402

FREEPATS = "{} by the FreePats project, CC0 1.0"
SOURCES = {name: (f"freepats/{name}", version, program, FREEPATS.format(title)) for name, version, program, title in (
    ("synth-bass-1", "17095d4d23e960b0566489dc506cc858e3b50e0b", "SynthBass1 20190723.sfz", "Synth Bass 1"),
    ("synth-bass-lead", "426f32da700c42a4071b5061ee3bb2fc92de0680", "SynthBassLead 20200522.sfz", "Synth Bass & Lead"),
    ("synth-brass-1", "a2d2111daae3e45761c5cabd480f4c60258bd645", "SynthBrass1 20210426.sfz", "Synth Brass 1"),
    ("synth-fifths", "7ee6901252a818c257c387bdf89a0a52cc5cb3fc", "SynthFifths 20200519.sfz", "Synth Fifths"),
    ("synth-goblins", "f6034596936ddb8f94832106a6d13c19d7ac07ea", "SynthGoblins 20200612.sfz", "Synth Goblins"),
    ("synth-pad-bowed", "1646e448ff4cfa966496af3e07a68d7778c85d58", "SynthPadBowed 20190719.sfz", "Synth Pad Bowed"),
    ("synth-pad-choir", "b801f7fc3eee44f575cd480750aea4f6a16a07a9", "SynthPadChoir 20200516.sfz", "Synth Pad Choir"),
    ("synth-scifi", "b630598bd2832bcf69a8d8ff7cc61f90f2b51421", "SynthSciFi 20200517.sfz", "Synth Sci-Fi"),
    ("synth-soundtrack", "ecfc6372bf5ece4183b81ced3380758d60bcb4d9", "SynthSoundtrack 20200521.sfz", "Synth Soundtrack"),
    ("synth-square", "6d204b085af42f023770a3add2eeea9f9dbc5f14", "SynthSquare 20200512.sfz", "Synth Square"),
    ("synth-strings-1", "c0ecbfd69cc242703c6342fcb3a7ffe8cd493ec7", "SynthStrings1 20200528.sfz", "Synth Strings 1"),
    ("synth-strings-2", "1f4f3ba29bcbbb182fa9843f3e3acb463155e9aa", "SynthStrings2 20200528.sfz", "Synth Strings 2"),
    ("sweep-pad", "ed3e294fcec8c3ea3ec84471f8c7a75bc09eba04", "SweepPad 20190813.sfz", "Sweep Pad"),
    ("new-age", "f277fa2463180f2aee6f481c3d08644533f3ce98", "NewAge 20190730.sfz", "New Age"),
    ("synthesizer-percussion", "39bbabce8e0e10aa259d5d94fca329f668733185", "SynthesizerPercussion-20220718.sfz", "Synthesizer Percussion"),
    ("ukulele1", "86d345f6f7b79a106ace98eca0da19b087786dba", "Ukulele 20260811.sfz", "Ukulele"),
    ("spanish-classical-guitar", "6f4eb1b092acc88f5448cea1a0001bd07b971af8", "SpanishClassicalGuitar-20190618.sfz", "Spanish Classical Guitar"),
    ("glass", "8b2fd2c0dfc334b6c16eaac418c8e73020be1105", "Glass-20191227.sfz", "Glasses of Water"))}
VCSL, VSCO = "VCSL by Versilian Studios, CC0 1.0", "VSCO 2 Community Edition by Versilian Studios, CC0 1.0"
SOURCES |= {
    "electric-bass": ("freepats/electric-bass-YR", "8dcb7ea9116f417273ef8c030d15e7b3aa654301", "", FREEPATS.format("Electric Bass YR")),
    "upright-piano": ("freepats/upright-piano-KW", "570f6c60ed2eff67accad3b85d5b452e57a3ad28", "", FREEPATS.format("Upright Piano KW")),
    "old-piano": ("freepats/old-piano-FB", "9707673c65d8a52d7b374af807384005564a89f2", "", FREEPATS.format("Old Piano FB")),
    "celesta": ("Digital-Defiance/copyist-celesta", "b156e4645c686e75b4e742081f220b77414f33bd", "", "A Sampled Celesta by Neil Bickford, CC0 1.0"),
    "steel-guitar": ("sfzinstruments/Discord-SFZ-GM-Bank", "7a9c478fe331f94f246d33332f0adedb25bbbe27", "", "Martin HD28 by Jeff Learman, CC0 1.0"),
    "vsco": ("sgossner/VSCO-2-CE", "6dd651d55dde97fd4028699be9d4481f26917891", "", VSCO),
    "vcsl": ("sgossner/VCSL", "1c8769679c4bda22cd7d8f493dc4c248623b1ceb", "", VCSL),
    "virtuosity": ("sfzinstruments/virtuosity_drums", "9f04cf9a734527edfbb0a4eee1f674e45bbf71bc", "Programs/02-full-kit.sfz",
                   "Virtuosity Drums by Versilian Studios and Karoryfer Samples, CC0 1.0"),
}
# Collections are large. Only the files that match are fetched.
FILES = {
    "electric-bass": r"\.(sfz|flac)$", "upright-piano": r"samples/|\.sfz$", "old-piano": r"small", "celesta": r"\.wav$",
    "steel-guitar": r"026-Acoustic Guitar \(steel\)",
    "vsco": r"(Violin|Viola|Cello) Section/spic/.*RR[12]\.wav|(Violin|Viola|Cello)EnsSpic\.sfz|Brass/Trumpet/sus/|TrumpetSus\.sfz|Tenor Trombone/sus/|TromboneSus\.sfz",
    "vcsl": r"/(Bass Drum 1|Claps|Woodblock|Hand Bells, Nepalese|Finger Cymbals|Gong 1|Anvil|Brake Drum|Cowbells|Ratchet)(/|\.sfz)"
            r"|/Bell Tree( - (Individual|Stroke)\.sfz|/(Individual|Stroke)/)",
}
SOURCES["steel-drum"] = ("sfzinstruments/jlearman.SteelDrum", "dc15a36ad69a43b0d240fcbd0cc78fbc61b2b47e", "jSteelDrum-noxfade.sfz", "jSteelDrum by Jeff Learman, public domain (Unlicense)")

# The sounds that each package takes over, with their volume. The volumes were measured against the computed sound.
SOUNDS = {
    "synth-bass-1": {"Reese Bass": -6.6, "Acid Line": -3.6, "Synthwave Bass": -3.6, "Rubber Bass": -1.5, "Hollow Bass": -5.5,
                     "Sequencer Bass": 0},
    "synth-bass-lead": {"Deep Sub Bass": -6.5, "Dub Weight": -5.1, "Analog Bass": -4,
                        "Growl Bass": -7, "Wobble Bass": -7.2, "FM Bass": -4.7, "Neuro Tear": -6.8, "Classic Lead": -5.1, "Sync Lead": -8, "Mono Saw": -8.5,
                        "Screaming Sync": -6.6, "Distorted Lead": -7.6},
    "synth-square": {"House Organ Bass": -5.1, "Pulse Width Bass": -8.5, "Chip Square": -8.2, "Portamento Solo": -9.2, "Game Boy Pulse": -8.6,
                     "Chip Arp": -10, "Dream Lead": -7.8, "Sequence Pluck": -3.8},
    "synth-brass-1": {"Synth Brass": -8.9, "Deep House Stab": -4.6},
    "synth-strings-1": {"Warm Pad": -10.3, "Synth Strings": -8.1, "Trance Gate": -18.2, "Pulse Pad": -16.1, "Tape Strings": -17.7},
    "synth-strings-2": {"Super Saw": -5.9, "Festival Saws": -4, "Analog Dawn": -10.1, "Trance Pluck": 4.6, "Clean Pluck": 3.5, "Disco Strings": -5.8},
    "sweep-pad": {"Low Drone": -13.1, "Analog Sweep": -12.7, "Sixteenth Shimmer": -14.3, "Tape Memory": -25.7},
    "new-age": {"Glass Pad": -7.9, "Soft Triangle Pad": -12.1, "Bright Horizon": -8.8, "Soft Pluck": -7.5, "Future Pluck": -9.5},
    "synth-pad-bowed": {"Cold Void": -12.8, "Hollow Moon": -10, "Frozen Lake": -9.4},
    "synth-pad-choir": {"Talking Bass": -8.7, "Vocal Lead": -9.5, "Talk Box": -11.7, "Synth Choir": -13, "Boys Choir": -17.5, "Dark Choir": -16.4},
    "synth-scifi": {"Wavetable Lead": -7.6, "Laser Harp": -6.2, "Space Station": -14.1, "Data Stream": -11.4, "Energy Field": -8},
    "synth-soundtrack": {"Evolving Spectrum": -11.5, "Movie Swell": -12.3},
    "synth-goblins": {"Dust Pad": -14.6, "Portal": -5.2, "Swarm": -2.8},
    "synth-fifths": {"Hoover": -6.6},
    "glass": {"Glass Bells": -2.7, "Glass Pluck": -0.6},
    "steel-drum": {"Steel Drum": -4.8},
    "ukulele1": {"Synth Ukulele": -1.3},
    "spanish-classical-guitar": {"Synth Nylon String": -6.9},
    "synthesizer-percussion": {"808 Kit": -2.5, "Trap Kit": -3.3, "Dance Kit": -7.7, "Lo-Fi Kit": -3.4, "Dub Kit": -1.5},
    "acoustic-kit": {"Studio Kit": -0.6, "Boss Fight Kit": -2.1, "Tight Kit": -2.2, "Rock Room Kit": -1.3, "Pocket Kit": -3.1, "Crushed Kit": -6.9, "Radio Kit": 7.7},
    "metal-kit": {"Industrial Kit": -2.5, "Factory Kit": -0.6},
    "picked-bass": {"Picked Bass": -6.1, "Slap Machine": -7.9, "Metal Bass": -13.9},
    "finger-bass": {"Muted Bass": -2.7},
    "upright-piano": {"House Piano": -11.9, "Phase Piano": -4.2},
    "old-piano": {"Felt Keys": -11.9, "Lo-Fi Keys": -7},
    "celesta": {"Celeste Synth": -13},
    "steel-guitar": {"Metal Pick": -1, "Synth Palm Mute": -10.6, "Synth Slide Guitar": 2.5},
    "twelve-string": {"Synth Twelve String": -8.2},
    "spiccato": {"Synth Spiccato": -5.6},
    "horns": {"Synth Horn Section": -9.1},
    "wood-blocks": {"Wood Blocks": -3.5},
    "bell-tree": {"Magic Chime": -1.2},
    "impact": {"Impact Boom": -12.9},
    "organ-full": {"Synth Organ": -12.6}, "organ-dark": {"Dark Synth Organ": -15.5}, "organ-jazz": {"Drawbar Jazz": -19.4}, "organ-rock": {"Rock Organ": -11.3},
    "organ-gospel": {"Gospel Organ": -17.8}, "organ-ballad": {"Slow Rotor Organ": -16.7},
    "clavinet": {"Synth Clav": -14.4, "Funk Clav": -9.3}, "toy-piano": {"Toy Piano": -11.9}, "music-box": {"Synth Music Box": -15.6}, "bells": {"Synth Bells": -13.1},
    "gamelan": {"Gamelan": -9.5}, "marimba": {"Marimba Pluck": -10.9}, "koto": {"Koto Dream": -9.7}, "harp": {"Harp Cloud": -12.8},
    "metal-drops": {"Metal Drops": -6.8}, "water-drops": {"Water Drops": -2.6},
    "pan-flute": {"Synth Pan Flute": -10.9}, "breath-lead": {"Breath Lead": -9.9}, "whistle": {"Whistle": -11.2}, "theremin": {"Theremin": -11.7},
    "sub": {"808 Sub": -14.2, "Trap Glide 808": -14.3},
    "blip": {"UI Blip": 1.1}, "alarm": {"Alarm": -17.5}, "laser": {"Laser Shot": -5.3}, "reactor": {"Reactor Hum": -8.1}, "wind": {"Wind Texture": -0.5},
    "coin": {"Coin": -7.2}, "power-up": {"Power Up": -7.2}, "servo": {"Servo Motor": -14.9}, "heartbeat": {"Heartbeat": -11.2}, "riser": {"Riser": 7.9},
    "downlifter": {"Downlifter": -7.5},
}
# They die away by themselves, or carry their whole movement, and need no filter.
NATURAL = ("glass", "steel-drum", "ukulele1", "spanish-classical-guitar", "celesta", "twelve-string", "spiccato", "wood-blocks", "bell-tree", "impact",
           "clavinet", "toy-piano", "music-box", "bells", "gamelan", "marimba", "koto", "harp", "metal-drops", "water-drops", "sub", "blip", "laser",
           "coin", "power-up", "riser", "downlifter")
FREE = ("wind", "alarm", "servo", "heartbeat", "reactor")  # endless, and they move by themselves
# Keys of the percussion package and the General MIDI drums they move to
DRUMS = {48: 36, 49: 35, 50: 38, 51: 40, 52: 42, 53: 44, 54: 46, 55: 49, 56: 51, 57: 41, 58: 43, 59: 45, 60: 47, 61: 48, 62: 50, 63: 39, 64: 70,
         65: 82, 66: 75}
GAINS = {39: -3, 42: -9, 44: -9, 46: -10, 49: -9, 51: -12, 70: -12, 82: -12, 75: -8}  # all its recordings are equally loud
TAKES = 2
MIDDLE = 72
MOVING = {"shape 1", "warp 1", "shape 2", "warp 2"}  # movement of a wavetable becomes movement of the filter


def melodic(old, source, credit, volume, natural, attack=0.001):
    """The computed sound with recordings in place of its oscillators. Its filters, envelopes and movement stay."""
    source = SampleMap(name=old.patch, credit=credit, zones=source.zones)
    if natural:
        return Instrument(kind="sampler", patch=old.patch, volume_db=volume, mode=old.mode, glide=old.glide, filter1="off", attack=attack, sustain=1,
                          release=max(old.release, 0.3) if attack < 0.01 else old.release, sample_map=source,
                          modulations=[move for move in old.modulations if move.source == "random" and move.target in ("pan", "pitch")])
    moves, seen = [], set()
    for move in old.modulations:
        if move.target in MOVING:
            move = move.model_copy(update=dict(target="cutoff", amount=move.amount * 0.5))
        elif move.target == "mix":  # the octave of the second oscillator
            move = move.model_copy(update=dict(target="pitch", amount=1))
        elif move.target in ("fm", "noise", "pitch 2"):
            continue
        if (move.source, move.target) not in seen:
            seen.add((move.source, move.target))
            moves.append(move)
    return old.model_copy(update=dict(kind="sampler", volume_db=volume, modulations=moves, fm=0, noise=0, sub=0, sample_map=source))


def stretched(zones):
    """At most two alternating takes without noises, and the outer recordings also play the keys beyond them."""
    zones = [zone.model_copy(update=dict(turns=min(TAKES, zone.turns))) for zone in zones if zone.turn < TAKES]
    low = high = min((key for zone in zones for key in (zone.low, zone.high, MIDDLE) if zone.low <= key <= zone.high), key=lambda key: abs(key - MIDDLE))
    # Only keys without a gap around the middle count, noises lie apart.
    while reached := [zone for zone in zones if zone.low <= high + 1 and zone.high >= low - 1 and (zone.low < low or zone.high > high)]:
        low, high = min(low, *(zone.low for zone in reached)), max(high, *(zone.high for zone in reached))
    zones = [zone for zone in zones if low <= zone.low and zone.high <= high]
    low, high = min(zone.low for zone in zones), max(zone.high for zone in zones)
    return [zone.model_copy(update=dict(low=0 if zone.low == low else zone.low, high=127 if zone.high == high else zone.high)) for zone in zones]


def drums(old, kit, credit, volume, electronic=True):
    pieces = [] if electronic else list(kit.pieces)
    for piece in kit.pieces if electronic else ():
        note = DRUMS[piece.note]
        pieces.append(piece.model_copy(update=dict(note=note, name=DRUM_NAMES.get(note, "Percussion"), gain_db=GAINS.get(note, 0),
                                                   stops=[46] if note in (42, 44) else [])))
    return old.model_copy(update=dict(volume_db=volume, drum_kit=kit.model_copy(update=dict(name=old.patch, credit=credit, pieces=pieces))))


class Compact(SampleLibrary):
    """Stores every recording with 16 bits."""

    def import_arrangement_file(self, path, name=None):
        data, rate = sf.read(path, dtype="float32", always_2d=True)
        buffer = BytesIO()
        sf.write(buffer, data, rate, format="FLAC", subtype="PCM_16")
        return self.import_bytes(buffer.getvalue(), name or path.stem, arrangement=True)


# --------------------------------------------------------------- recordings made ready
def store(samples, sound, rate, name):
    """Save a recording at full level, so that 16 bits are enough for a quiet one."""
    buffer = BytesIO()
    sf.write(buffer, 0.9 * sound / max(1e-9, np.abs(sound).max()), rate, format="FLAC", subtype="PCM_16")
    return samples.import_bytes(buffer.getvalue(), name, arrangement=True)


def onset(sound, rate):
    """Where a recording begins to sound, a moment before its first loud frame."""
    level = np.abs(sound - sound.mean(axis=0)).max(axis=1)
    return max(0, int(np.argmax(level > 0.1 * level.max())) - round(0.004 * rate))


def excerpt(path, length=None):
    """The beginning of a recording with a short fade at its end."""
    sound, rate = sf.read(path, dtype="float64", always_2d=True)
    sound = sound[onset(sound, rate):]
    sound = sound[:round(length * rate) if length else None]
    fade = min(len(sound), round(0.15 * len(sound)))
    sound[len(sound) - fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
    return sound, rate


def program(samples, path, length=None, loop=None, low=0, high=127, **changes):
    """The zones of an SFZ program between two keys, shortened, with a loop between two times if wanted."""
    done, zones = {}, []
    for zone in stretched(read_instrument(path, samples).sample_map.zones):
        if zone.high < low or zone.low > high or zone.on_release:
            continue
        update = dict(low=max(low, zone.low), high=min(high, zone.high)) | changes
        if length:
            key = zone.sample_id, zone.start
            if key not in done:
                sound, rate = sf.read(samples.path_for(zone.sample_id), dtype="float64", always_2d=True)
                sound, places = sound[max(zone.start, onset(sound, rate)):], {}
                if loop:
                    first, last = round(loop[0] * rate), round(min(loop[1], 0.8 * len(sound) / rate) * rate)
                    sound = sound[:last + round(0.05 * rate)]
                    places = dict(loop="on", loop_start=first, loop_end=last, loop_fade=min(first, (last - first) // 2, round(0.4 * rate)))
                else:
                    sound = sound[:round(length * rate)]
                    fade = len(sound) // 4
                    sound[len(sound) - fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
                peak = np.abs(sound).max()
                done[key] = store(samples, sound, rate, samples.label(zone.sample_id)), 20 * np.log10(peak / 0.9), places
            made, gain, places = done[key]
            update |= dict(sample_id=made, start=0, end=0, gain_db=zone.gain_db + gain, loop="off", loop_start=0, loop_end=0, loop_fade=0) | places
        zones.append(zone.model_copy(update=update))
    return zones


def spread(roots):
    """(root, lowest, highest key) with the borders halfway between the roots."""
    roots = sorted(set(roots))
    borders = [0, *((first + second) // 2 + 1 for first, second in zip(roots, roots[1:])), 128]
    return {root: (low, high - 1) for root, low, high in zip(roots, borders, borders[1:])}


def modelled(samples, name):
    made = list(recordings_of(name))
    keys = spread(root for root, *_ in made)
    zones = []
    for root, turn, turns, sound, loop in made:
        places = dict(loop="on", loop_start=loop[0], loop_end=loop[1]) if loop else {}
        low, high = keys[root]
        zones.append(Zone(sample_id=store(samples, sound, RATE, f"{name} {root}"), low=low, high=high, root=root, turn=turn, turns=turns, **places))
    return zones


def celesta(samples, folder):
    files = {int(path.name[:3]): path for path in folder.glob("samples/*.wav")}
    return [Zone(sample_id=store(samples, *excerpt(files[root]), f"Celesta {root}"), low=low, high=high, root=root)
            for root, (low, high) in spread(files).items()]


def twelve_string(samples, folder):
    """Six pairs of strings: every note with its octave, from the 24th key on with its own slightly detuned twin."""
    zones = []
    for zone in program(samples, folder / "Discord GM/Melodic/026-Acoustic Guitar (steel).sfz"):
        sound, rate = sf.read(samples.path_for(zone.sample_id), dtype="float64", always_2d=True)
        if zone.loop == "on":  # played on for five seconds while it dies away
            cycle = sound[zone.loop_start:zone.loop_end]
            sound = np.concatenate([sound[:zone.loop_start], np.tile(cycle, (1 + 5 * rate // len(cycle), 1))])[:5 * rate]
            sound *= 10 ** (-np.maximum(0, np.arange(len(sound)) - zone.loop_start)[:, None] / (2.5 * rate))
            sound[-rate // 2:] *= np.linspace(1, 0, rate // 2)[:, None]
        ratio = (2 if zone.root < 59 else 1) * 2 ** (4 / 1200)
        places, late = np.arange(0, len(sound) - 1, ratio), round(0.012 * rate)
        twin = np.stack([np.interp(places, np.arange(len(sound)), channel) for channel in sound.T], axis=1)
        both = np.zeros((len(sound) + late, sound.shape[1]))
        both[:len(sound)] += sound
        both[late:late + len(twin)] += 0.7 * twin
        zones.append(zone.model_copy(update=dict(sample_id=store(samples, both, rate, f"Twelve String {zone.root:.0f}"), end=0,
                                                      loop="off", loop_start=0, loop_end=0, loop_fade=0)))
    return zones


def spiccato(samples, folder):
    return [zone for name, low, high in (("CelloEnsSpic", 0, 54), ("ViolaEnsSpic", 55, 66), ("ViolinEnsSpic", 67, 127))
            for zone in program(samples, folder / f"{name}.sfz", 0.9, low=low, high=high)]


def levelled(samples, zones, level):
    """Every recording as loud as the others while it is held, in dB."""
    made = []
    for zone in zones:
        sound, _ = sf.read(samples.path_for(zone.sample_id), dtype="float64", always_2d=True)
        loudness = 10 * np.log10(np.mean(sound[zone.loop_start:zone.loop_end] ** 2))
        made.append(zone.model_copy(update=dict(gain_db=level - loudness)))
    return made


def horns(samples, folder):
    trumpets = program(samples, folder / "TrumpetSus.sfz", 4, (1.2, 3.6), low=53, pan=0.25, low_velocity=1, high_velocity=127)
    trombones = program(samples, folder / "TromboneSus.sfz", 4, (1.2, 3.6), high=66, pan=-0.25, low_velocity=1, high_velocity=127)
    loud = [[zone for zone in zones if not any(other.sample_id != zone.sample_id and other.low == zone.low and other.gain_db > zone.gain_db
                                               for other in zones)] for zones in (trumpets, trombones)]
    return levelled(samples, loud[0] + loud[1], -8)


def wood_blocks(samples, folder):
    folder, zones = folder / "Idiophones/Struck Idiophones/Woodblock", []
    for low, high, names in ((1, 54, ("pp_rr1", "pp_rr2")), (55, 96, ("mp",)), (97, 127, ("ff",))):
        for turn, name in enumerate(names):
            zones.append(Zone(sample_id=store(samples, *excerpt(folder / f"wood_click_{name}.wav"), f"Woodblock {name}"), root=76.6,
                              low_velocity=low, high_velocity=high, turn=turn, turns=len(names)))
    return zones


def bell_tree(samples, folder):
    files = sorted((folder / "Idiophones/Struck Idiophones/Bell Tree/Stroke").glob("*.wav"))
    return [Zone(sample_id=store(samples, *excerpt(path), path.stem), turn=turn, turns=len(files)) for turn, path in enumerate(files)]


def impact(samples, folder):
    """A gong, a concert bass drum and a falling sub tone."""
    gong, rate = excerpt(folder / "Idiophones/Struck Idiophones/Gong 1/gong_fff.wav", length=5)
    drum, other = excerpt(folder / "Membranophones/Struck Membranophones/Bass Drum 1/BDrumNew_hit_v7_rr1_Sum.wav")
    assert rate == other
    time = np.arange(len(gong)) / rate
    sound = 0.35 * gong.mean(axis=1) / np.abs(gong).max()
    sound[:len(drum)] += drum.mean(axis=1)[:len(sound)] / np.abs(drum).max()
    sound += 0.8 * np.sin(2 * np.pi * np.cumsum(34 + 60 * np.exp(-time / 0.12)) / rate) * np.exp(-time / 0.7)
    return [Zone(sample_id=store(samples, np.tanh(1.4 * sound), rate, "Impact"))]


# ------------------------------------------------------------------------- drum kits
LAYERS = (50, 100, 127)  # loudest velocity of the three layers of a kit
# note: (key in the recorded kit, tuning)
ACOUSTIC = {35: (35, 0), 36: (36, 0), 37: (88, 0), 38: (38, 0), 40: (40, 0), 41: (41, -2), 43: (41, 0), 45: (41, 3), 47: (48, -2), 48: (48, 0),
            50: (48, 2), 42: (42, 0), 44: (44, 0), 46: (46, 0), 49: (49, 0), 51: (51, 0), 53: (53, 0), 57: (57, 0), 59: (59, 0), 54: (54, 0),
            56: (56, 0), 70: (70, 0), 75: (75, 0)}
METAL = {36: ("Membranophones/Struck Membranophones/Bass Drum 1", 0, 3, 0), 38: ("Brake Drum", 1, 0, 0), 37: ("Anvil", 0, 0, -4), 40: ("Anvil", 1, 5, -3),
         39: ("Claps", 0, 0, 0), 42: ("Finger Cymbals", 0, 7, -9), 46: ("Finger Cymbals", 0, 0, -9), 41: ("Brake Drum", 2, -9, -2),
         45: ("Brake Drum", 2, -5, -2), 48: ("Brake Drum", 2, 0, -2), 49: ("Gong 1", 1, 9, -5), 51: ("Anvil", 2, 0, -8), 56: ("Cowbells", 0, 0, -4),
         70: ("Ratchet", 1, 0, -8)}


def strokes(path):
    """{key: [regions]} of the strokes that a kit plays by itself."""
    found = {}
    for opcodes in regions(path):
        region = Region(opcodes, path.parent)
        if region.used and region.immediate:
            for key in region.keys:
                found.setdefault(key, []).append(region)
    return found


def hats(path, microphones):
    """The pedal of the recorded kit opens its hi-hat. Here closed and open have keys of their own."""
    found = {}
    for opcodes in regions(path):
        region = Region(opcodes, path.parent)
        region.path = inside(path.parent, opcodes.get("default_path", "") + region.sample)
        for note, name in ((42, "hh_closed"), (46, "hh_open")):
            if name in region.path.name and region.path.parent.parent.name in microphones:
                found.setdefault(note, []).append(region)
    return found


def chosen(found, key):
    """[(loudest velocity, [strokes])]: for three velocities two strokes, each with all its microphones."""
    layers = []
    for high, velocity in zip(LAYERS, (35, 84, 122)):
        turns = {}
        for region in found[key]:
            if region.low <= velocity <= region.high:
                turns.setdefault(region.turn, []).append(region)
        layers.append((high, [turns[turn] for turn in sorted(turns)[:2]]))
    return layers


def mixed(samples, together, name, length=3.0):
    """One recording of all microphones of a stroke, cut where it has died away, and its peak."""
    parts = [(region.gain, *sf.read(region.path, dtype="float64", always_2d=True)) for region in together]
    rate, sound = parts[0][2], np.zeros((max(len(part[1]) for part in parts), 2))
    for gain, part, _ in parts:
        sound[:len(part)] += gain * part
    peak = np.abs(sound).max()
    loud = np.flatnonzero(np.abs(sound).max(axis=1) > 0.002 * peak)
    sound = sound[:min(loud[-1] + 1, round(length * rate))]
    fade = len(sound) // 4
    sound[len(sound) - fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
    return store(samples, sound, rate, name), peak


def piece(samples, note, layers, tune=0, gain=0):
    """A drum whose layers keep most of the differences in level that they were recorded with."""
    name = DRUM_NAMES.get(note, "Percussion")
    made = [(high, [mixed(samples, together, f"{name} {high}") for together in hits]) for high, hits in layers if hits]
    top = max(peak for _, hits in made for _, peak in hits)
    return DrumPiece(note=note, name=name, tune=tune, gain_db=gain, stops=[46] if note in (42, 44) else [], layers=[
        DrumLayer(high=high, full=high, gains=[min(high / 127, (max(peak for _, peak in hits) / top) ** 0.6)], hits=[DrumHit(samples=[sample]) for sample, _ in hits])
        for high, hits in made])


def acoustic_strokes(folder):
    path = folder / SOURCES["virtuosity"][2]
    found = strokes(path)
    found |= hats(path, {region.path.parent.parent.name for region in found[36]})
    return {note: chosen(found, key) for note, (key, _) in ACOUSTIC.items()}


def acoustic_kit(samples, folder):
    layers = acoustic_strokes(folder)
    loud = {note: max(sum(region.gain * np.abs(sf.read(region.path, always_2d=True)[0]).max() for region in hits[0]) for _, hits in parts if hits)
            for note, parts in layers.items()}
    pieces = [piece(samples, note, parts, ACOUSTIC[note][1], float(np.clip(20 * np.log10(loud[note] / loud[36]), -14, 0)))
              for note, parts in layers.items()]
    claps = strokes(folder.parent / "vcsl/Idiophones/Struck Idiophones/Claps.sfz")
    return DrumKit(pieces=[*pieces, piece(samples, 39, chosen(claps, min(claps)), 0, -4)])


def metal_kit(samples, folder):
    pieces = []
    for note, (path, place, tune, gain) in METAL.items():
        found = strokes(folder / f"{path if '/' in path else 'Idiophones/Struck Idiophones/' + path}.sfz")
        pieces.append(piece(samples, note, chosen(found, sorted(found)[place]), tune, gain))
    return DrumKit(pieces=pieces)


# sound: (source, how it is made ready)
STEEL = "Discord GM/Melodic/026-Acoustic Guitar (steel).sfz"
MADE = {
    "picked-bass": ("electric-bass", lambda samples, folder: program(samples, folder / "PickedBassYR 20190930.sfz")),
    "finger-bass": ("electric-bass", lambda samples, folder: program(samples, folder / "FingerBassYR 20190930.sfz")),
    "upright-piano": ("upright-piano", lambda samples, folder: program(samples, folder / "UprightPianoKW-20220221.sfz", 4.5)),
    "old-piano": ("old-piano", lambda samples, folder: program(samples, folder / "PianoFB small 20200401.sfz", 5)),
    "steel-guitar": ("steel-guitar", lambda samples, folder: program(samples, folder / STEEL)),
    "celesta": ("celesta", celesta), "twelve-string": ("steel-guitar", twelve_string), "spiccato": ("vsco", spiccato), "horns": ("vsco", horns),
    "wood-blocks": ("vcsl", wood_blocks), "bell-tree": ("vcsl", bell_tree), "impact": ("vcsl", impact),
    "acoustic-kit": ("virtuosity vcsl", acoustic_kit), "metal-kit": ("vcsl", metal_kit),
}


def fetch(name, folder):
    repository, version, mapping, credit = SOURCES[name]
    pack = Pack(name, repository, version, credit, ((name, mapping),) if mapping else (), 0)
    files = listing(pack)
    if name in FILES:
        wanted = [file for file in files if re.search(FILES[name], file, re.IGNORECASE)]
    else:
        fetch_mappings(pack, files, folder)
        wanted = needed(pack, files, folder)
    if name == "virtuosity":
        wanted = {region.path.relative_to(folder.resolve()).as_posix()
                  for parts in acoustic_strokes(folder).values() for _, hits in parts for hit in hits for region in hit}
    download(pack, sorted(wanted), files, folder)
    (folder / "complete").touch()


def zones_of(name, samples, cache):
    """(zones or drum kit, credit) of a sound, from its recordings or its model."""
    if name in MODELS:
        return modelled(samples, name), "Modelled for Tapemouth, CC0 1.0"
    source, make = MADE.get(name, (name, None))
    for needed_source in source.split():
        if not (cache / needed_source / "complete").is_file():
            fetch(needed_source, cache / needed_source)
    folder = cache / source.split()[0]
    *_, mapping, credit = SOURCES[folder.name]
    if make:
        return make(samples, folder), credit
    if name == "synthesizer-percussion":
        return read_sfz(folder / mapping, samples), credit
    return stretched(read_instrument(folder / mapping, samples).sample_map.zones), credit


def build(target, cache, only=None):
    cache = cache.resolve()
    if target.exists():
        shutil.rmtree(target)
    samples = Compact(target / "samples")
    (target / "patches").mkdir(parents=True)
    samples.directory.mkdir()
    old = {instrument.patch: (instrument, effects) for entries in PATCHES.values() for instrument, effects in entries}
    for name, sounds in SOUNDS.items():
        if only and name not in only:
            continue
        recorded, credit = zones_of(name, samples, cache)
        for patch, volume in sounds.items():
            instrument, effects = old[patch]
            if isinstance(recorded, DrumKit):
                made = drums(instrument, recorded, credit, volume, name == "synthesizer-percussion")
            else:
                made = melodic(instrument, SampleMap(zones=recorded), credit, volume, name in NATURAL + FREE, instrument.attack if name in FREE else 0.001)
            (target / "patches" / f"{patch}.json").write_text(Patch(instrument=made, effects=effects).model_dump_json(), encoding="utf-8")
    used = set().union(*(recordings(Patch.model_validate_json(path.read_bytes()).instrument) for path in (target / "patches").iterdir()))
    for path in samples.directory.iterdir():
        if path.stem not in used:
            path.unlink()
    (target / "CREDITS.txt").write_text("".join(f"{credit}\nhttps://github.com/{repository}\n\n" for repository, _, _, credit in SOURCES.values()),
                                        encoding="utf-8")


if __name__ == "__main__":
    if token := os.environ.get("GITHUB_TOKEN"):  # GitHub allows a build machine few anonymous requests
        HEADERS["Authorization"] = f"Bearer {token}"
    root = Path(__file__).resolve().parents[1]
    arguments = [Path(argument).resolve() for argument in sys.argv[1:]]
    build(arguments[0] if arguments else root / "default-sounds", arguments[1] if len(arguments) > 1 else root / "build" / "sound-packages")
