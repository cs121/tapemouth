"""Finds the patch that fits a part of a MIDI file best: an installed recording first, otherwise the closest factory sound."""

import re

from services.sound_library import SUBSTITUTES, available_patches

DRUM_CHANNEL = 9
DRUMS = -1  # stands for a drum kit among the program numbers
PIANO = ("Salamander Grand Piano", "Steinway Grand Piano", "Upright Piano", "Small Upright Piano", "House Piano")
UPRIGHT = ("Upright Piano", "Small Upright Piano", "Steinway Grand Piano", "Salamander Grand Piano", "House Piano")
E_PIANO = ("Rhodes Piano", "Wurlitzer Piano", "Pianet")
BASS = ("Electric Bass",)
E_GUITAR = ("Electric Guitar", "Twang Guitar")
VIOLIN = ("Solo Violin",)
SECTION = ("Violin Section", "Viola Section", "Cello Section")  # the first one with all the notes
SAXOPHONE = ("Tenor Saxophone",)
FLUTE = ("Flute",)
KITS = ("Virtuosity Drums", "Big Rusty Drums", "Studio Kit")
LOUD_KITS = ("Big Rusty Drums", "Virtuosity Drums", "Rock Room Kit")

# The 128 instruments of General MIDI in their order. Every line has a factory patch, or a recording with a substitute.
PROGRAMS = (
    # piano
    PIANO, ("Steinway Grand Piano", *PIANO), ("Electric Grand Piano", *PIANO), UPRIGHT,
    E_PIANO, E_PIANO, ("Harpsichord",), ("Funk Clav",),
    # chromatic percussion
    ("Celeste Synth",), ("Glockenspiel",), ("Synth Music Box",), ("Vibraphone",),
    ("Marimba",), ("Xylophone",), ("Tubular Bells",),
    ("Strumstick", "Synth Twelve String"),
    # organ
    ("Drawbar Jazz",), ("Drawbar Jazz",), ("Rock Organ",), ("Pipe Organ",),
    ("Button Accordion",), ("Button Accordion",), ("Harmonica",), ("Button Accordion",),
    # guitar
    ("Synth Nylon String",), ("Steel String Guitar",), E_GUITAR, E_GUITAR,
    ("Synth Palm Mute",), ("Distortion Guitar", "Distorted Lead"), ("Distortion Guitar", "Distorted Lead"), ("Electric Guitar",),
    # bass
    ("Upright Bass", "Electric Bass"), BASS, ("Electric Bass", "Picked Bass"), BASS,
    ("Slap Machine",), ("Slap Machine",), ("Analog Bass",), ("Pulse Width Bass",),
    # strings
    VIOLIN, ("Viola Section", "Solo Violin"), ("Cello Section", "Solo Cello"), ("Contrabass", "Solo Cello"),
    ("Tremolo Strings",), ("Pizzicato Strings",), ("Concert Harp",), ("Timpani", "Marimba"),
    # ensemble
    SECTION, SECTION, ("Synth Strings",), ("Tape Strings",),
    ("Synth Choir",), ("Boys Choir",), ("Synth Choir",), ("Synth Horn Section",),
    # brass
    ("Trumpet",), ("Trombone",), ("Tuba", "Trombone"), ("Trumpet",),
    ("French Horn",), ("Synth Horn Section",), ("Synth Brass",), ("Synth Brass",),
    # reed
    SAXOPHONE, SAXOPHONE, SAXOPHONE, SAXOPHONE,
    ("Oboe",), ("Oboe",), ("Bassoon", "Oboe"), ("Clarinet",),
    # pipe
    FLUTE, FLUTE, ("Alto Recorder", "Flute"), ("Synth Pan Flute",),
    ("Synth Pan Flute",), ("Alto Recorder", "Flute"), ("Whistle",), ("Flute",),
    # synth lead
    ("Chip Square",), ("Classic Lead",), ("Breath Lead",), ("Breath Lead",),
    ("Distorted Lead",), ("Vocal Lead",), ("Super Saw",), ("Mono Saw",),
    # synth pad
    ("Glass Pad",), ("Warm Pad",), ("Analog Dawn",), ("Synth Choir",),
    ("Glass Pad",), ("Evolving Spectrum",), ("Hollow Moon",), ("Analog Sweep",),
    # synth effects
    ("Water Drops",), ("Movie Swell",), ("Glass Bells",), ("Harp Cloud",),
    ("Bright Horizon",), ("Cold Void",), ("Tape Memory",), ("Space Station",),
    # ethnic
    ("Sitar",), ("Guitar Banjo",), ("Dan Tranh",), ("Dan Tranh",),
    ("Kalimba",), ("Button Accordion",), VIOLIN, ("Oboe",),
    # percussive
    ("Hand Chimes", "Glockenspiel"), ("Gamelan",), ("Steel Drum",), ("Wood Blocks",),
    ("Timpani", "Impact Boom"), ("Timpani", "Marimba"), ("808 Sub",), ("Riser",),
    # sound effects
    ("Metal Pick",), ("Wind Texture",), ("Wind Texture",), ("Whistle",),
    ("Alarm",), ("Servo Motor",), ("Wind Texture",), ("Impact Boom",),
)
# The kits that a program change on the drum channel names. All others are acoustic.
DRUM_PROGRAMS = {16: LOUD_KITS, 24: ("Dance Kit",), 25: ("808 Kit",), 26: ("808 Kit",)}

# Track names, for files that name no instrument. The first match counts, so the longer names come first.
WORDS = tuple((re.compile(pattern), program) for pattern, program in (
    (r"steel ?drum", 114), (r"drum|schlagzeug|percussion|perkussion", DRUMS),
    (r"\be[ -]?piano|electric piano|rhodes|wurli", 4), (r"piano|klavier|flügel", 0), (r"harpsichord|cembalo", 6),
    (r"celest", 8), (r"glockenspiel", 9), (r"music ?box|spieluhr", 10), (r"vibraphon|\bvibes\b", 11), (r"marimba", 12),
    (r"xylo", 13), (r"\bbells?\b|glocken", 14), (r"church organ|pipe organ|kirchenorgel", 19), (r"\borgan\b|orgel", 16),
    (r"accordion|akkordeon", 21), (r"harmonica|mundharmonika", 22), (r"bassoon|fagott", 70), (r"clarinet|klarinette", 71),
    (r"\bclav", 7), (r"distort|lead guitar", 30), (r"overdriv|crunch", 29), (r"nylon|classical guitar", 24),
    (r"acoustic guitar|akustikgitarre|steel guitar", 25), (r"guitar|gitarre|\bgtr\b", 27),
    (r"contrabass|kontrabass|double bass", 43), (r"upright bass|acoustic bass", 32), (r"slap", 36), (r"synth ?bass", 38),
    (r"\bbass|\be[ -]?bass", 33), (r"pizz", 45), (r"tremolo", 44), (r"violins|violinen|geigen", 48),
    (r"violin|geige|fiddle", 40), (r"\bviola|bratsche", 41), (r"cello", 42), (r"\bharp\b|harfe", 46),
    (r"timpani|pauken", 47), (r"\bstrings?\b|streicher|orchestra", 48), (r"\bchoir|\bchor\b|\baahs?\b", 52),
    (r"\bvoice|vocal|gesang|stimme", 85), (r"trumpet|trompete", 56), (r"trombone|posaune", 57), (r"\btuba", 58),
    (r"english horn|englischhorn", 69), (r"\bhorns?\b|waldhorn", 60), (r"\bbrass|blechbläser", 61), (r"\bsax", 66),
    (r"\boboe", 68), (r"piccolo", 72), (r"recorder|blockflöte", 74), (r"pan ?fl", 75), (r"flute|flöte", 73),
    (r"whistle", 78), (r"sitar", 104), (r"banjo", 105), (r"\bkoto\b", 107), (r"kalimba", 108), (r"\bpad", 89), (r"\blead\b", 81),
))


def wanted(part):
    """Patch names for a part, the best first."""
    program = part.program
    if part.channel == DRUM_CHANNEL:
        return DRUM_PROGRAMS.get(program, KITS)
    if not program:  # many programs write 0 for every track, so a name says more
        program = next((number for pattern, number in WORDS if pattern.search(part.hint.lower())), 0)
    return KITS if program == DRUMS else PROGRAMS[program]


def sounding(instrument, notes):
    """Share of the notes that the instrument has a sound for."""
    if instrument.kind == "drums":
        keys = instrument.drum_names()
    elif instrument.sample_map is not None:
        source = instrument.sample_map
        keys = {key for zone in source.zones if not zone.on_release and zone.articulation in (-1, instrument.articulation)
                for key in range(zone.low, zone.high + 1)} - set(source.switches)
    else:
        return 1.0
    return sum(note.pitch in keys for note in notes) / len(notes)


def has_chords(notes):
    """Whether notes sound together. A short overlap is only legato."""
    notes = sorted(notes, key=lambda note: note.start)
    return any(after.start < note.start + min(note.length, after.length) / 2 for note, after in zip(notes, notes[1:]))


def choose(part, patches):
    names = wanted(part)
    names = dict.fromkeys((*names, *(other for name in names for other in SUBSTITUTES.get(name, ()))))
    options = [patches[name] for name in names if name in patches]
    shares = [sounding(instrument, part.notes) for instrument, _ in options]
    # A single stray hit is no reason to give up a recorded kit, but a melody needs all its notes.
    enough = 0.9 if options[0][0].kind == "drums" else 1
    best = next((number for number, share in enumerate(shares) if share >= enough), shares.index(max(shares)))
    instrument, effects = options[best]
    instrument = instrument.model_copy(deep=True)
    if instrument.mode != "poly" and has_chords(part.notes):
        instrument.mode = "poly"
    return instrument, [effect.model_copy(deep=True) for effect in effects]


def instruments_for(parts):
    """[(instrument, effects)] for the parts of a MIDI file."""
    patches = {instrument.patch: (instrument, effects) for entries in available_patches().values() for instrument, effects in entries}
    return [choose(part, patches) for part in parts]
