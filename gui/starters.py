"""Templates and demo songs of the start page. Both are ordinary projects made of the built-in patches."""

from random import Random
from uuid import uuid4

from audio.patches import PATCHES
from gui.plugins import channel_settings, configured
from models.arrangement import Arrangement, AudioTrack, GroupBus, Marker, MidiClip, MidiNote, VolumePoint

KICK, SNARE, CLAP, HAT, CRASH, OPEN_HAT, TOM = 36, 38, 39, 42, 49, 46, 45


# --------------------------------------------------------------------- tracks
def strip(category, name):
    return [effect.model_copy(deep=True) for effect in channel_settings()[category][name]]


def audio(name, setting=None, **values):
    return AudioTrack(name=name, effects=strip(*setting) if setting else [], **values)


def instrument(name, category, patch, *more, **values):
    sound, effects = next(entry for entry in PATCHES[category] if entry[0].patch == patch)
    return AudioTrack(name=name, kind="instrument", instrument=sound.model_copy(deep=True),
                      effects=[*(effect.model_copy(deep=True) for effect in effects), *more], **values)


def ducked(kind, setting, track):
    """A compressor that listens to another track."""
    track.uid = track.uid or uuid4().hex
    return configured(kind, setting, sidechain=track.uid)


# ------------------------------------------------------------------ templates
def songwriter():
    return Arrangement(hall_style="hall", bpm=100, tracks=[
        audio("Lead Vocal", ("Voice", "Pop Lead"), reverb_send=0.15),
        audio("Backing Vocal", ("Voice", "Backing Vocals"), gain_db=-6, reverb_send=0.25),
        audio("Acoustic Guitar", ("Guitar", "Acoustic"), gain_db=-3),
        instrument("Keys", "Keys", "Synth E-Piano", gain_db=-3, reverb_send=0.15),
        instrument("Bass", "Bass", "Synth String Bass", gain_db=-3),
        instrument("Drums", "Drum Kit", "Studio Kit"),
    ], master_effects=strip("Mastering", "Song Balanced"))


def beat():
    drums = instrument("Drums", "Drum Kit", "808 Kit")
    bass = instrument("808", "Bass", "808 Sub")
    return Arrangement(hall_style="hall", bpm=90, tracks=[
        drums, bass, instrument("Keys", "Keys", "Digital Keys", gain_db=-4, reverb_send=0.2),
        instrument("Pluck", "Pluck", "Glass Pluck", gain_db=-6, reverb_send=0.2),
        audio("Vocal", ("Voice", "Rap")),
    ], master_effects=strip("Mastering", "Song Loud"))


def band():
    drums = ("Kick", "Snare", "Overhead Left", "Overhead Right")
    settings = {"Kick": ("Drums & Impacts", "Kick"), "Snare": ("Drums & Impacts", "Snare")}
    sides = {"Overhead Left": -0.8, "Overhead Right": 0.8}
    return Arrangement(hall_style="room", tracks=[
        *(audio(name, settings.get(name), pan=sides.get(name, 0), group="A") for name in drums),
        audio("Bass", ("Bass", "Bass Amp")),
        audio("Guitar Left", ("Guitar", "Crunch Rhythm"), pan=-0.6, gain_db=-4),
        audio("Guitar Right", ("Guitar", "Crunch Rhythm"), pan=0.6, gain_db=-4),
        audio("Vocal", ("Voice", "Natural Voice"), reverb_send=0.2),
    ], groups={"A": GroupBus(name="Drums", effects=strip("Drums & Impacts", "Drum Bus"))},
        master_effects=strip("Mastering", "Song Balanced"))


def podcast():
    host = audio("Host", ("Voice", "Podcast"))
    guest = audio("Guest", ("Voice", "Podcast"))
    music = audio("Music", gain_db=-8)
    music.effects.append(ducked("compressor", "Duck under Key", host))
    music.effects[-1].threshold, music.effects[-1].ratio = -36, 5
    return Arrangement(tracks=[host, guest, music, audio("Effects", gain_db=-4)],
                       master_effects=[configured("limiter", "Safety")])


def game_music():
    return Arrangement(hall_style="hall", bpm=90, reverb_time=0.8, tracks=[
        instrument("Strings", "Pad", "Synth Strings", gain_db=-3, reverb_send=0.3),
        instrument("Choir", "Pad", "Synth Choir", gain_db=-6, reverb_send=0.3),
        instrument("Brass", "Lead", "Synth Brass", gain_db=-5, reverb_send=0.25),
        instrument("Bells", "Keys", "Glass Bells", gain_db=-8, reverb_send=0.3),
        instrument("Drone", "Pad", "Low Drone", gain_db=-6),
        instrument("War Drums", "Drum Kit", "Boss Fight Kit"),
    ], master_effects=strip("Mastering", "Song Balanced"))


TEMPLATES = {
    "Songwriter": ("microphone", "Vocals, guitar, keys, bass and drums", songwriter),
    "Beat": ("drums", "808 kit, bass, keys and a vocal track", beat),
    "Band Recording": ("guitar", "Eight inputs with a drum bus", band),
    "Podcast": ("audio", "Two voices, the music ducks under the host", podcast),
    "Game Music": ("keyboard", "Strings, choir, brass and war drums", game_music),
}


# ------------------------------------------------------------------ demo songs
class Song:
    """Writes regions bar by bar in 4/4. `sections` are (name, bars) and become markers."""

    def __init__(self, seed, sections):
        self.random, self.sections, bar = Random(seed), {}, 0
        self.markers = []
        for name, bars in sections:
            self.sections[name] = (bar, bars)
            self.markers.append(Marker(beat=4 * bar, name=name, color=len(self.markers)))
            bar += bars

    def write(self, track, names, play):
        """Add one region per section. `play(bar)` returns (beat, length, pitch, velocity) of one bar."""
        for name in names:
            first, bars = self.sections[name]
            notes = []
            for bar in range(bars):
                for beat, length, pitch, velocity in play(bar):
                    notes.append(MidiNote(pitch=pitch, start=4 * bar + beat, length=min(length, 4 * (bars - bar) - beat),
                                          velocity=max(1, min(127, velocity + self.random.randint(-5, 5)))))
            track.clips.append(MidiClip(name=name, beat=4 * first, beats=4 * bars,
                                        notes=sorted(notes, key=lambda note: (note.start, note.pitch))))
        return track


def steps(pattern, pitch, velocity=100, length=0.2, swing=0.0):
    """Sixteenth steps: `X` accent, `x` normal, `-` soft."""
    level = {"X": 14, "x": 0, "-": -30}
    return [(i / 4 + (swing / 4 if i % 2 else 0), length, pitch, velocity + level[mark])
            for i, mark in enumerate(pattern) if mark in level]


def held(pitches, velocity=80, beat=0, length=3.9):
    return [(beat, length, pitch, velocity) for pitch in pitches]


def fade(track, *points):
    track.volume = [VolumePoint(beat=beat, gain_db=level) for beat, level in points]


def neon_drive():
    song = Song(1, (("Intro", 4), ("Verse", 8), ("Chorus", 8), ("Break", 4), ("Finale", 8), ("End", 2)))
    roots = (45, 41, 48, 43)
    chords = ((57, 60, 64), (57, 60, 65), (55, 60, 64), (55, 59, 62))
    tune = (((0, 1.5, 76), (1.5, 0.5, 74), (2, 2, 72)), ((0, 1.5, 69), (1.5, 0.5, 72), (2, 2, 77)),
            ((0, 1, 76), (1, 1, 79), (2, 2, 76)), ((0, 1, 74), (1, 1, 71), (2, 2, 74)))
    drums = instrument("Drums", "Drum Kit", "Studio Kit", gain_db=-5, color=4)
    bass = instrument("Bass", "Bass", "Analog Bass", gain_db=-4, color=0)
    arp = instrument("Arpeggio", "Pluck", "Soft Pluck", gain_db=-0.5, pan=0.25, reverb_send=0.2, color=5)
    pad = instrument("Pad", "Pad", "Warm Pad", gain_db=0, reverb_send=0.15, color=2)
    lead = instrument("Lead", "Lead", "Classic Lead", gain_db=1.5, reverb_send=0.25, color=3)

    def groove(bar):
        fill = [*steps("..........xxxxXX", SNARE, 92)] if bar % 8 == 7 else steps("....X.......X...", SNARE, 104)
        return [*steps("X...x...X...x...", KICK, 108), *fill, *steps("x-x-x-x-x-x-x-x-", HAT, 78),
                *(steps("X", CRASH, 90, 1) if bar == 0 else ())]

    def arpeggio(bar):
        notes = [*chords[bar % 4], chords[bar % 4][0] + 12]
        return [(i / 4, 0.2, notes[(0, 1, 2, 3, 2, 1)[i % 6]] + 12, 88 if i % 4 == 0 else 72) for i in range(16)]

    song.write(drums, ("Verse", "Chorus", "Finale"), groove)
    song.write(drums, ("Break",), lambda bar: steps("X.......X.......", KICK, 100))
    song.write(bass, ("Verse", "Chorus", "Finale"), lambda bar: [
        (i / 2, 0.4, roots[bar % 4] - 12 + (12 if i % 4 == 3 else 0), 100 if i % 2 == 0 else 86) for i in range(8)])
    song.write(arp, ("Intro", "Verse", "Chorus", "Break", "Finale"), arpeggio)
    song.write(pad, ("Verse", "Chorus", "Break", "Finale"), lambda bar: held(chords[bar % 4]))
    song.write(pad, ("End",), lambda bar: held(chords[0], length=7.5) if bar == 0 else ())
    song.write(lead, ("Chorus", "Finale"), lambda bar: [(beat, length * 0.95, pitch, 96) for beat, length, pitch in tune[bar % 4]])
    fade(arp, (0, -24), (16, 0))
    return Arrangement(hall_style="hall", key="A minor", bpm=104, reverb_time=0.5, tracks=[drums, bass, arp, pad, lead],
                       markers=song.markers, master_effects=strip("Mastering", "Song Balanced"))


def rainy_tape():
    song = Song(2, (("Intro", 4), ("A", 8), ("B", 8), ("A again", 8), ("End", 2)))
    chords = ((50, 57, 60, 64, 65), (43, 53, 57, 59, 64), (48, 55, 59, 62, 64), (45, 55, 60, 64, 67))
    tune = (((0.5, 0.5, 77), (1, 1, 76), (2.5, 1.2, 72)), ((0.5, 1, 71), (2, 0.5, 74), (2.5, 1, 76)),
            ((1, 0.5, 79), (1.5, 0.5, 76), (2, 1.8, 74)), ((0.5, 0.5, 72), (1, 0.5, 74), (1.5, 2, 69)))
    drums = instrument("Lo-Fi Kit", "Drum Kit", "Lo-Fi Kit", gain_db=-4, color=4)
    keys = instrument("E-Piano", "Keys", "Synth E-Piano", configured("stereo_delay", "Vocal Depth"), gain_db=6,
                      reverb_send=0.12, color=1)
    bass = instrument("Bass", "Bass", "Deep Sub Bass", gain_db=-3.5, color=0)
    bells = instrument("Music Box", "Keys", "Synth Music Box", gain_db=5.5, pan=-0.2, reverb_send=0.3, color=3)

    def groove(bar):
        kick = "X......x..X....." if bar % 2 == 0 else "X......x..X..-.."
        return [*steps(kick, KICK, 100, swing=0.3), *steps("....X.......X..-", SNARE, 88, swing=0.3),
                *steps("x-x-x-xxx-x-x-x.", HAT, 66, swing=0.3)]

    def low(bar):
        root = chords[bar % 4][0] - 12
        return [(0, 1.4, root, 96), (1.75, 0.6, root, 80), (2.5, 1.2, root + (7 if bar % 2 else 12), 88)]

    song.write(drums, ("A", "B", "A again"), groove)
    song.write(keys, ("Intro", "A", "B", "A again"), lambda bar: [
        *((i * 0.03, 2.3, pitch, 74) for i, pitch in enumerate(chords[bar % 4])),
        *((2.55, 1.2, pitch, 58) for pitch in chords[bar % 4][2:])])
    song.write(keys, ("End",), lambda bar: held(chords[2], 66, length=7) if bar == 0 else ())
    song.write(bass, ("A", "B", "A again"), low)
    song.write(bells, ("B", "A again"), lambda bar: [(*note, 78) for note in tune[bar % 4]] if bar % 8 < 6 else ())
    return Arrangement(hall_style="room", key="C major", bpm=76, reverb_time=0.35, tracks=[drums, bass, keys, bells],
                       markers=song.markers, master_effects=strip("Mastering", "Song Warm"))


def gate_of_ash():
    song = Song(3, (("Ruins", 4), ("Approach", 8), ("Battle", 8), ("Silence", 2), ("Last Stand", 8), ("Embers", 3)))
    roots = (38, 34, 41, 36)
    chords = ((57, 62, 65), (58, 62, 65), (57, 60, 65), (55, 60, 64))
    tune = (((0, 2, 74), (2, 1, 77), (3, 1, 76)), ((0, 3, 74), (3, 1, 70)),
            ((0, 2, 72), (2, 1, 77), (3, 1, 81)), ((0, 3, 79), (3, 1, 76)))
    drone = instrument("Drone", "Pad", "Low Drone", gain_db=0, color=6)
    strings = instrument("Strings", "Pluck", "Synth Steel String", gain_db=6.5, pan=-0.2, reverb_send=0.35, color=1)
    pad = instrument("High Strings", "Pad", "Synth Strings", gain_db=2, pan=0.15, reverb_send=0.3, color=5)
    choir = instrument("Choir", "Pad", "Synth Choir", gain_db=1, reverb_send=0.35, color=2)
    brass = instrument("Brass", "Lead", "Synth Brass", gain_db=4.5, reverb_send=0.3, color=3)
    drums = instrument("War Drums", "Drum Kit", "Boss Fight Kit", gain_db=-6, reverb_send=0.15, color=4)

    def ostinato(bar):
        root, fifth, third = chords[bar % 4][0], chords[bar % 4][1], chords[bar % 4][2]
        return [(i / 2, 0.4, (root, third, fifth, third)[i % 4], 100 if i % 4 == 0 else 80) for i in range(8)]

    def war(bar):
        roll = steps("........x-x-xxXX", TOM, 100) if bar % 4 == 3 else steps("......x...x.x...", TOM, 90)
        return [*steps("X..x..x.X..x....", KICK, 108), *steps("....X.......X...", SNARE, 100), *roll,
                *(steps("X", CRASH, 96, 2) if bar % 8 == 0 else ())]

    song.write(drone, ("Ruins", "Approach", "Silence", "Embers"), lambda bar: held([38], 80) if bar else held([38, 26], 80))
    song.write(strings, ("Approach", "Battle", "Last Stand"), ostinato)
    song.write(pad, ("Battle", "Last Stand"), lambda bar: held([pitch + 12 for pitch in chords[bar % 4]], 84))
    song.write(choir, ("Ruins", "Battle", "Last Stand"), lambda bar: held(chords[bar % 4], 80))
    song.write(choir, ("Embers",), lambda bar: held(chords[0], 72, length=11) if bar == 0 else ())
    song.write(brass, ("Battle",), lambda bar: held([roots[bar % 4] + 12, roots[bar % 4] + 19], 92, length=3.4))
    song.write(brass, ("Last Stand",), lambda bar: [(beat, length * 0.95, pitch - 12, 104) for beat, length, pitch in tune[bar % 4]])
    song.write(drums, ("Battle", "Last Stand"), war)
    song.write(drums, ("Approach",), lambda bar: steps("X.......X.......", TOM, 70 + 4 * bar))
    return Arrangement(hall_style="hall", key="D minor", bpm=92, reverb_time=0.9, tracks=[drums, drone, strings, pad, choir, brass],
                       markers=song.markers, master_effects=strip("Mastering", "Song Balanced"))


def open_sky():
    song = Song(4, (("Start", 8), ("Build", 8), ("Drop", 16), ("Breath", 8), ("Drop 2", 16), ("Out", 4)))
    roots = (41, 43, 45, 36)
    chords = ((60, 65, 69), (59, 62, 67), (60, 64, 69), (60, 64, 67))
    kick = instrument("Kick", "Drum Kit", "Tight Kit", gain_db=-6.5, color=6)
    drums = instrument("Drums", "Drum Kit", "Tight Kit", gain_db=2, color=4)
    bass = instrument("Bass", "Bass", "Analog Bass", gain_db=1.5, color=0)
    saw = instrument("Super Saw", "Lead", "Super Saw", gain_db=9, reverb_send=0.2, color=3)
    pluck = instrument("Pluck", "Pluck", "Trance Pluck", gain_db=6.5, pan=0.2, reverb_send=0.2, color=5)
    pad = instrument("Pad", "Pad", "Glass Pad", gain_db=0.5, reverb_send=0.2, color=2)
    for track in (bass, saw, pad):
        track.effects.append(ducked("compressor", "Duck under Key", kick))
        track.effects[-1].threshold, track.effects[-1].ratio = -26, 4
    rhythm = (0, 0.75, 1.5, 2, 2.75, 3.5)

    def floor(bar):
        return [*steps("..x...x...x...x.", OPEN_HAT, 80),
                *steps("....x.......x...", CLAP, 96), *steps("x-x-x-x-x-x-x-x-", HAT, 62),
                *(steps("X", CRASH, 92, 2) if bar % 8 == 0 else ())]

    def rise(bar):
        dense = ("X...X...X...X...", "X.x.X.x.X.x.X.x.", "xxxxxxxxxxxxxxxx")[0 if bar < 4 else 1 if bar < 6 else 2]
        return steps(dense, SNARE, 60 + 6 * bar)

    drops = ("Drop", "Drop 2")
    song.write(drums, ("Start",), lambda bar: steps("..x...x...x...x.", HAT, 90))
    song.write(kick, ("Start", *drops, "Out"), lambda bar: steps("X...X...X...X...", KICK, 110))
    song.write(drums, ("Build",), rise)
    song.write(drums, drops, floor)
    song.write(bass, ("Start", *drops), lambda bar: [(beat + 0.5, 0.35, roots[bar // 2 % 4] - 12, 98) for beat in range(4)])
    song.write(pluck, ("Start", "Build", "Breath", *drops), lambda bar: [
        (i / 2, 0.3, chords[bar // 2 % 4][i % 3] + (12 if i % 4 == 3 else 0), 94 if i % 2 == 0 else 74) for i in range(8)])
    song.write(saw, drops, lambda bar: [(beat, 0.5, pitch, 96) for beat in rhythm for pitch in chords[bar // 2 % 4]])
    song.write(pad, ("Build", "Breath", "Out"), lambda bar: held(chords[bar // 2 % 4], 80, length=7.8) if bar % 2 == 0 else ())
    fade(pluck, (0, -18), (32, 0))
    return Arrangement(hall_style="hall", key="C major", bpm=128, reverb_time=0.5, tracks=[kick, drums, bass, saw, pluck, pad],
                       markers=song.markers, master_effects=strip("Mastering", "Song Loud"))


DEMOS = {
    "Neon Drive": ("Synthwave, 104 BPM", neon_drive),
    "Rainy Tape": ("Lo-fi beat, 76 BPM", rainy_tape),
    "Gate of Ash": ("Boss fight, 92 BPM", gate_of_ash),
    "Open Sky": ("Trance, 128 BPM", open_sky),
}
