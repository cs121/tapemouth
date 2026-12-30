"""Built-in loops: editable MIDI regions with a matching patch. They follow the tempo and the key of the project.

Drums are written as sixteenth steps (`X` accent, `x` normal, `-` soft). Everything else uses the degrees of the project's scale:
`5+*3` is the fifth degree an octave up for three sixteenths, `_` rests and `!` accents."""

from dataclasses import dataclass
import re

from audio.patches import PATCHES
from models.arrangement import AudioTrack, MidiClip, MidiNote

KINDS = ("Drums", "Percussion", "Bass", "Chords", "Melody")
VOICES = {"k": 36, "s": 38, "c": 39, "h": 42, "o": 46, "p": 44, "r": 51, "x": 49, "l": 45, "m": 47, "t": 50, "i": 37, "b": 56,
          "e": 70, "a": 54, "v": 75}
LEVELS = {"X": 116, "x": 96, "-": 58}
TOKEN = re.compile(r"(\d+|_)([+-]*)(!?)(?:\*(\d+))?$")


@dataclass(frozen=True)
class Loop:
    name: str
    kind: str
    genre: str
    patch: tuple[str, str]  # category and name
    text: str
    swing: float = 0.0

    @property
    def drums(self):
        return self.kind in ("Drums", "Percussion")

    def notes(self, model):
        return self.hits() if self.drums else self.tones(model)

    def beats(self, model=None):
        if self.drums:
            return max(len(line.split(":")[1].strip()) for line in self.text.split(";")) / 4
        return sum(self.token(token)[3] for token in self.text.split("|", 1)[-1].split()) / 4

    def at(self, step):
        return step / 4 + (self.swing / 4 if step % 2 else 0)

    def hits(self):
        found, total = [], round(self.beats() * 4)
        for line in self.text.split(";"):
            voice, steps = (part.strip() for part in line.split(":"))
            steps = (steps * (total // len(steps) + 1))[:total]  # a short line repeats
            found += [MidiNote(pitch=VOICES[voice], start=self.at(i), length=0.2, velocity=LEVELS[mark])
                      for i, mark in enumerate(steps) if mark in LEVELS]
        return sorted(found, key=lambda note: (note.start, note.pitch))

    @staticmethod
    def token(text):
        degree, octave, accent, length = TOKEN.match(text).groups()
        return degree, octave.count("+") - octave.count("-"), bool(accent), int(length or 1)

    def tones(self, model):
        """`base|tokens` for a line, `base:135|tokens` for chords made of these steps above each degree."""
        head, line = self.text.split("|", 1)
        base, _, chord = head.partition(":")
        root, scale = scale_of(model)
        found, step = [], 0
        for token in line.split():
            degree, octave, accent, length = self.token(token)
            if degree != "_":
                for part in chord or "1":
                    index = int(degree) + int(part) - 2
                    pitch = int(base) + root + scale[index % 7] + 12 * (index // 7 + octave)
                    end = self.at(step + length)
                    found.append(MidiNote(pitch=max(0, min(127, pitch)), start=self.at(step), length=max(0.1, (end - self.at(step)) * 0.94),
                                          velocity=112 if accent else 88))
            step += length
        return found

    def track(self, model, beat=0):
        sound, effects = next(entry for entry in PATCHES[self.patch[0]] if entry[0].patch == self.patch[1])
        return AudioTrack(name=self.name, kind="instrument", instrument=sound.model_copy(deep=True),
                          effects=[effect.model_copy(deep=True) for effect in effects], clips=[self.clip(model, beat)])

    def clip(self, model, beat=0):
        return MidiClip(name=self.name, beat=beat, beats=self.beats(), notes=self.notes(model))


def scale_of(model):
    """Tonic between -5 and 6 and the seven steps of the project's scale."""
    tonic = model.key.split()[0]
    root = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[tonic[0]] + {"♯": 1, "♭": -1}.get(tonic[1:], 0)
    return (root + 5) % 12 - 5, sorted((pitch - root) % 12 for pitch in model.scale_pitches)


def drums(genre, patch, *entries, kind="Drums", swing=0.0):
    return [Loop(name, kind, genre, ("Drum Kit", patch), text, swing) for name, text in entries]


def line(kind, genre, category, *entries, swing=0.0):
    return [Loop(name, kind, genre, (category, patch), text, swing) for name, patch, text in entries]


LOOPS = (
    *drums("Pop", "Studio Kit",
           ("Pop Straight", "k: X.......X.x.....; s: ....X.......X...; h: x-x-x-x-x-x-x-x-"),
           ("Pop Syncopated", "k: X..x..x...x.....; s: ....X.......X..-; h: x-x-x-x-x-x-x-x-"),
           ("Pop Half Time", "k: X.....x.........; s: ........X.......; h: x-x-x-x-x-x-x-x-"),
           ("Pop Chorus Ride", "k: X.......X.x.....X..x....X.......; s: ....X.......X...; r: x.x.x.x.x.x.x.x.; x: X..............................."),
           ("Pop Fill", "k: X.......X.x.....X.......X.......; s: ....X.......X.......X...X.xxXXXX; h: x-x-x-x-x-x-x-x-x-x-x-x-........")),
    *drums("Rock", "Rock Room Kit",
           ("Rock Eighths", "k: X.......X.X.....; s: ....X.......X...; h: X.x.X.x.X.x.X.x."),
           ("Rock Driving", "k: X.x...x.X.x.....; s: ....X.......X...; o: X.x.X.x.X.x.X.x."),
           ("Rock Ballad", "k: X.........x.....; s: ........X.......; r: X...x...X...x..."),
           ("Rock Punk", "k: X...X.x.X...X.x.; s: ..X...X...X...X.; h: X.X.X.X.X.X.X.X."),
           ("Rock Tom Groove", "k: X.......X.......; s: ....X.......X...; l: ..x.....x.x.....; m: ......x.......x."),
           ("Rock Tom Fill", "k: X.......X.......X...X...X...X...; s: ....X.......X...XXXX............; t: ....................XXXX........; m: ........................XXXX....; l: ............................XXXX")),
    *drums("Hip-Hop", "808 Kit",
           ("Boom Bap", "k: X......x..X.....; s: ....X.......X..-; h: x-x-x-x-x-x-x-x-"),
           ("Boom Bap Ghosts", "k: X.x.......X..x..; s: ....X..-.-..X...; h: x.x.x.x.x.x.x.xx"), swing=0.3),
    *drums("Hip-Hop", "Lo-Fi Kit",
           ("Lo-Fi Head Nod", "k: X......x..X.....X......x..X..-..; s: ....X.......X..-; h: x-x-x-xxx-x-x-x."),
           ("Lo-Fi Lazy", "k: X.....x...x.....; i: ....X.......X...; h: x.x.x.x.x.x.x.x."), swing=0.35),
    *drums("Trap", "Trap Kit",
           ("Trap Roller", "k: X.....x...X.....X..x......X.....; c: ........X.......; h: x.x.x.x.xxxxx.x.x.x.xxx.x.x.xxxx"),
           ("Trap Sparse", "k: X.........x.....X.....x.........; c: ........X.......; h: x...x...x.x.x..."),
           ("Trap Bounce", "k: X..x..x...X..x..; c: ........X.......; h: x.xxx.x.x.xxx.x.; o: ..............x.")),
    *drums("House", "Dance Kit",
           ("House Classic", "k: X...X...X...X...; c: ....X.......X...; o: ..X...X...X...X.; h: x-x-x-x-x-x-x-x-"),
           ("House Deep", "k: X...X...X...X...; c: ....X.......X..-; o: ..x...x...x...x.; e: x-xxx-xxx-xxx-xx"),
           ("House Shuffle", "k: X...X...X...X...; c: ....X.......X...; o: ..X...X...X...X.; h: .x.x.x.x.x.x.x.x"), swing=0.2),
    *drums("Techno", "Tight Kit",
           ("Techno Drive", "k: X...X...X...X...; h: ..X...X...X...X.; r: x.x.x.x.x.x.x.x."),
           ("Techno Rumble", "k: X..-X..-X..-X..-; o: ..x...x...x...x.; i: ......x......x.."),
           ("Techno Break", "h: x-x-x-x-x-x-x-x-; i: x..x..x...x..x..; c: ............X...")),
    *drums("Industrial", "Factory Kit",
           ("Machine Hall", "k: X.....X.X.....X.; s: ....X.......X...; h: xx.xxx.xxx.xxx.x"),
           ("Steel March", "k: X...X...X...X...; s: ..x.X..x..x.X.xx; l: ........X.......")),
    *drums("Drum & Bass", "Pocket Kit",
           ("Two Step", "k: X.........X.....; s: ....X.......X...; h: x.x.x.x.x.x.x.x."),
           ("Jungle Chop", "k: X.X.......XX....X.X.......X.....; s: ....X..x.x..X..x....X..x.x....X.; r: x.x.x.x.x.x.x.x.")),
    *drums("Funk", "Pocket Kit",
           ("Funk Sixteen", "k: X.x...x...x..x..; s: ....X..-.-..X..-; h: xxx-xxxxxxx-xxx-; o: ..............x."),
           ("Funk Linear", "k: X..x..x...x.....; s: ....X..-...-X.-.; h: .xx..x.x.x.x.x.x")),
    *drums("Reggae", "Dub Kit",
           ("One Drop", "k: ........X.......; i: ........X.......; h: x.x-x.x-x.x-x.x-"),
           ("Steppers", "k: X...X...X...X...; i: ........X.......; h: ..x...x...x...x."), swing=0.2),
    *drums("Cinematic", "Boss Fight Kit",
           ("War March", "k: X..x..x.X..x....; s: ....X.......X...; l: ......x...x.x..."),
           ("Distant Thunder", "k: X.........x.....X...............; l: ......x.x...........x.x.x.x.XXXX"),
           ("Countdown", "l: X.x.x.x.X.x.x.x.; k: X.......X.......; m: ..............xx")),
    *drums("Latin", "Studio Kit",
           ("Clave Three Two", "v: X..X..X...X.X...; e: x-x-x-x-x-x-x-x-"),
           ("Bossa Shaker", "e: X-x-X-x-X-x-X-x-; i: X..x..x...x..x.."),
           ("Samba Bells", "b: X.x.xx.x.x.xx.x.; e: xXxxxXxxxXxxxXxx; l: ....X.......X...")
           , kind="Percussion"),
    *drums("Pop", "Tight Kit",
           ("Shaker Eighths", "e: X-x-X-x-X-x-X-x-"), ("Tambourine Backbeat", "a: ....X.......X...; e: x-x-x-x-x-x-x-x-"),
           ("Claps and Shaker", "c: ....X.......X...; e: xx-xxx-xxx-xxx-x"), ("Cowbell Party", "b: X...X...X...X.x.; a: ..x...x...x...x."),
           kind="Percussion"),
    *drums("Hip-Hop", "808 Kit", ("Snap and Hat", "i: ....X.......X...; h: x.xx.x.xx.xx.x.x"), kind="Percussion"),

    *line("Bass", "Pop", "Bass",
          ("Root Eighths", "Picked Bass", "36|1!*2 1*2 1*2 1*2 6-!*2 6-*2 6-*2 6-*2 4-!*2 4-*2 4-*2 4-*2 5-!*2 5-*2 5-*2 7-*2"),
          ("Easy Four", "Round Finger Bass", "36|1!*6 1*2 5-*4 1*4 4-!*6 4-*2 5-*4 7-*4"),
          ("Climbing", "Round Finger Bass", "36|1!*4 2*2 3*2 4!*4 3*2 2*2 1!*4 7-*2 6-*2 5-!*8")),
    *line("Bass", "Rock", "Bass",
          ("Pedal Down", "Metal Bass", "36|1!*2 1*2 1*2 1*2 1*2 1*2 3*2 4*2 1!*2 1*2 1*2 1*2 7-*2 7-*2 6-*2 7-*2"),
          ("Riff in One", "Picked Bass", "36|1!*3 1*1 3*2 1*2 4*2 3*2 1*4")),
    *line("Bass", "Synthwave", "Bass",
          ("Night Octaves", "Synthwave Bass", "36|1!*2 1+*2 1*2 1+*2 6-!*2 6*2 6-*2 6*2 4-!*2 4*2 4-*2 4*2 5-!*2 5*2 5-*2 5*2"),
          ("Chase", "Sequencer Bass", "36|1! 1 1+ 1 1 1+ 1 1 1! 1 1+ 1 7- 1 3 1")),
    *line("Bass", "House", "Bass",
          ("Offbeat", "House Organ Bass", "36|_*2 1!*2 _*2 1*2 _*2 1!*2 _*2 3*2"),
          ("Organ Walk", "House Organ Bass", "36|1!*3 1*3 5-*2 _*2 7-*2 1*2 _*2 1!*3 1*3 3*2 _*2 4*2 5*2 _*2"),
          ("Deep Slide", "Dub Weight", "36|1!*6 _*2 1*3 7-*3 5-*2 6-!*6 _*2 6-*3 7-*3 1*2")),
    *line("Bass", "Hip-Hop", "Bass",
          ("Slow Sub", "Deep Sub Bass", "36|1!*7 1*3 5-*6 4-!*7 4-*3 5-*6"),
          ("Upright Mood", "Muted Bass", "36|1!*4 _*2 3*2 5*4 _*2 4*2 2!*4 _*2 5-*2 1*8"), swing=0.3),
    *line("Bass", "Trap", "Bass",
          ("808 Long", "Trap Glide 808", "24|1!*10 1*6 6!*10 5*6"),
          ("808 Slides", "Trap Glide 808", "24|1!*6 1+*2 1*8 3!*6 5*2 4*4 3*4")),
    *line("Bass", "Funk", "Bass",
          ("Slap Sixteen", "Slap Machine", "36|1! _ 1 1+! _ 1 _ 7- 1! _ 1 3 _ 4 5 1+!"),
          ("Pocket", "Round Finger Bass", "36|1!*2 _ 1 _*2 7- 1 _*2 3*2 4 _ 5*2")),
    *line("Bass", "Reggae", "Bass", ("One Drop Bass", "Dub Weight", "36|_*4 1!*2 1*2 3*4 5*2 3*2 _*4 4-!*2 4-*2 6-*4 1*4"), swing=0.2),
    *line("Bass", "Drum & Bass", "Bass",
          ("Reese Roll", "Reese Bass", "36|1!*12 1*2 3*2 6-!*12 7-*4"), ("Neuro Talk", "Neuro Tear", "36|1!*3 1*3 1*2 _*2 3*2 1*4")),
    *line("Bass", "Cinematic", "Bass", ("Dread", "Hollow Bass", "24|1!*16 2*8 1*8"), ("Pulse", "Analog Bass", "36|1!*2 1*2 1*2 1*2 1!*2 1*2 1*2 1*2 1!*2 1*2 1*2 1*2 2!*2 2*2 2*2 2*2")),

    *line("Chords", "Pop", "Keys",
          ("Four Chords", "House Piano", "60:135|1!*4 1*4 1*4 1*4 5-!*4 5-*4 5-*4 5-*4 6-!*4 6-*4 6-*4 6-*4 4-!*4 4-*4 4-*4 4-*4"),
          ("Soft Ballad", "Felt Keys", "60:1358|1!*8 1*8 6-!*8 6-*8 4-!*8 4-*8 5-!*8 5-*8"),
          ("Pushed Piano", "House Piano", "60:135|1!*3 1*3 1*4 1*6 4-!*3 4-*3 4-*4 5-*6"),
          ("Electric Verse", "Tine Piano", "60:1357|1!*12 1*4 4-!*12 4-*4 2!*12 2*4 5-!*12 5-*4")),
    *line("Chords", "Soul", "Keys",
          ("Two Five One", "Phase Piano", "60:1357|2!*10 2*6 5-!*10 5-*6 1!*16 1*10 6-*6"),
          ("Reed Stabs", "Reed Piano", "60:1357|_*2 1!*3 _*3 1*2 _*6 _*2 4-!*3 _*3 5-*2 _*6"),
          ("Clav Funk", "Funk Clav", "60:135|1! _ 1 _ _ 1 1! _ _ 1 _ 1 4-! _ 5- _")),
    *line("Chords", "Lo-Fi", "Keys",
          ("Rainy Sevenths", "Lo-Fi Keys", "60:13579|2-!*10 2-*6 5--!*10 5--*6 1-!*10 1-*6 6--!*10 6--*6"),
          ("Dusty Room", "Lo-Fi Keys", "60:1357|1-!*7 1-*9 3-!*7 3-*9 4-!*7 4-*9 2-!*7 2-*9"), swing=0.3),
    *line("Chords", "House", "Pluck",
          ("Deep Stabs", "Deep House Stab", "60:1357|_*3 1!*3 _*4 1*2 _*4 _*3 6-!*3 _*4 7-*2 _*4"),
          ("Offbeat Stabs", "Deep House Stab", "60:135|_*2 1!*2 _*2 1*2 _*2 1!*2 _*2 1*2 _*2 6-!*2 _*2 6-*2 _*2 7-!*2 _*2 7-*2")),
    *line("Chords", "Trance", "Lead",
          ("Festival Rhythm", "Festival Saws", "60:135|6-!*3 6-*3 6-*2 6-*3 6-*3 6-*2 4-!*3 4-*3 4-*2 4-*3 4-*3 4-*2 1!*3 1*3 1*2 1*3 1*3 1*2 5-!*3 5-*3 5-*2 5-*3 5-*3 5-*2"),),
    *line("Chords", "Ambient", "Pad",
          ("Slow Dawn", "Analog Dawn", "60:135|1*32 6-*32"), ("Hollow Drift", "Hollow Moon", "48:158|1*32 4*16 2*16"),
          ("Choir Cadence", "Boys Choir", "60:135|1*16 4-*16 6-*16 5-*16"), ("Tape Bed", "Tape Memory", "60:1357|4-*32 1*32"),
          ("Shimmer Bed", "Sixteenth Shimmer", "60:135|6-*32 4-*16 5-*16")),
    *line("Chords", "Cinematic", "Strings",
          ("Epic Rise", "Synth Ensemble", "48:1358|1*16 3*16 4*16 5!*16"),
          ("Suspense", "Synth Tremolo Strings", "60:15|1*24 2*8 1*16 7-*16"),
          ("Spiccato Drive", "Synth Spiccato", "48:15|1!*2 1*2 1*2 1*2 3!*2 3*2 3*2 3*2 4!*2 4*2 4*2 4*2 2!*2 2*2 2*2 2*2")),
    *line("Chords", "Rock", "Guitar",
          ("Power Eighths", "Synth Crunch Guitar", "36:158|1!*2 1*2 1*2 1*2 1*2 1*2 1*2 1*2 4!*2 4*2 4*2 4*2 5!*2 5*2 5*2 5*2"),
          ("Palm Mute Chug", "Synth Palm Mute", "36:15|1! 1 1 _ 1! 1 1 _ 1!*2 3*2 4*2 3*2"),
          ("Open Strum", "Synth Twelve String", "48:1358|1!*4 1*2 1*2 _*2 1*2 1*4 4!*4 4*2 4*2 _*2 5*2 5*4")),
    *line("Chords", "Brass", "Winds & Brass",
          ("Horn Hits", "Synth Horn Section", "60:135|1!*2 _*4 1*1 _*3 4!*2 _*4 _*8 5-!*2 _*2 1!*4")),

    *line("Melody", "Pop", "Keys",
          ("Bell Hook", "Celeste Synth", "72|5!*3 3*3 2*2 1*4 2*2 3*2 5!*3 6*3 5*2 3*8"),
          ("Music Box Turn", "Synth Music Box", "72|1!*2 3*2 5*2 3*2 6*2 5*2 3*4 4!*2 6*2 1+*2 6*2 5*8")),
    *line("Melody", "Pop", "Lead", ("Topline", "Mono Saw", "60|3!*3 3*1 2*2 1*2 5!*6 _*2 6*3 5*1 3*2 2*2 1*8")),
    *line("Melody", "Synthwave", "Lead", ("Highway Solo", "Portamento Solo", "60|1+!*6 7*2 5*8 6!*6 5*2 3*8 4!*4 5*4 6*4 1+*4 7!*12 _*4")),
    *line("Melody", "Synthwave", "Pluck",
          ("Neon Arp", "Sequence Pluck", "60|1! 3 5 1+ 5 3 1! 3 5 1+ 5 3 1! 3 5 1+"),
          ("Mirror Arp", "Clean Pluck", "60|6-!*1 1 3 6 3 1 6-! 1 4-! 6- 1 4 1 6- 4-! 6- 1! 3 5 1+ 5 3 1! 3 5-! 7- 2 5 2 7- 5-! 7-")),
    *line("Melody", "Trance", "Pluck",
          ("Uplift Arp", "Trance Pluck", "72|1! 5 3 5 1+ 5 3 5 1! 6 4 6 1+ 6 4 6 7-! 5 2 5 7 5 2 5 1! 5 3 5 1+ 5 3 5"),
          ("Future Bounce", "Future Pluck", "72|5!*2 _ 5 _ 3*2 5 _ 6*2 5 3*2 2 _ 1!*2 _ 1 _ 2*2 3 _ 5*2 3 2*2 1 _")),
    *line("Melody", "Lo-Fi", "Keys", ("Sleepy Tune", "Toy Piano", "72|_*2 5*2 6*2 5*4 3*6 _*2 2*2 3*2 5*4 1*6"), swing=0.3),
    *line("Melody", "Lo-Fi", "Winds & Brass", ("Smoky Flute", "Synth Flute", "72|5!*5 6*1 5*2 3*8 _*2 2*2 3*2 2*2 1*8"), swing=0.3),
    *line("Melody", "Soul", "Winds & Brass", ("Sax Answer", "Synth Saxophone", "60|_*4 5!*2 6*2 1+*3 6*1 5*4 _*4 3!*2 5*2 6*3 5*1 3*4")),
    *line("Melody", "Cinematic", "Strings",
          ("Violin Lament", "Synth Solo Violin", "60|5!*12 6*4 5*8 3*8 4!*12 3*4 2*16"),
          ("Cello Theme", "Synth Solo Cello", "48|1!*8 2*4 3*4 5*12 4*4 3!*8 2*4 1*4 7-*16"),
          ("Pizzicato Tiptoe", "Synth Pizzicato", "60|1!*2 _*2 3*2 _*2 5*2 4*2 3*2 _*2 2!*2 _*2 4*2 _*2 3*2 2*2 1*2 _*2")),
    *line("Melody", "Cinematic", "Winds & Brass", ("Horn Call", "Synth French Horns", "48|1!*6 5*2 1+*16 7!*4 5*4 6*16 5*16")),
    *line("Melody", "Game", "Lead",
          ("Chip Run", "Game Boy Pulse", "72|1! 2 3 5 1+! 5 3 2 1! 3 5 6 5! 3 2 1"),
          ("Level Theme", "Game Boy Pulse", "72|1!*2 1*1 _ 3*2 5*2 6!*3 5*1 3*4 4!*2 4*1 _ 6*2 1+*2 5!*8")),
    *line("Melody", "Game", "Mallets",
          ("Puzzle Marimba", "Synth Xylophone", "72|1! _ 5- _ 1 3 _ 5 _ 3 1! _ 2 _ 5- _"),
          ("Kalimba Garden", "Synth Kalimba", "60|1!*2 5*1 3*1 1+*2 5*2 6!*2 5*1 3*1 2*4 4!*2 1+*1 6*1 5*2 3*2 2!*2 3*2 1*4"),
          ("Temple Gongs", "Gamelan", "60|1!*4 5*2 4*2 1+*4 5*4 2!*4 5*2 4*2 1*8")),
    *line("Melody", "Ambient", "Pluck",
          ("Harp Falls", "Harp Cloud", "60|1+! 7 5 3 2 1 5- 3- 6! 5 3 2 1 6- 4- 2- _*16"),
          ("Drops", "Water Drops", "84|1!*3 5*5 3*4 _*4 6!*3 2*5 5*8")),
    *line("Melody", "House", "Lead", ("Talk Line", "Talk Box", "48|1!*3 1*1 3*2 1*2 _*2 5!*3 4*1 3*2 1!*3 1*1 3*2 1*2 7-!*4 _*4")),
    *line("Melody", "Trap", "Keys", ("Dark Bells", "Glass Bells", "72|1!*4 3*4 2*4 1*2 7-*2 1!*4 5*4 4*4 3*4")),
    *line("Melody", "Reggae", "Keys", ("Organ Bubble", "Drawbar Jazz", "60|_ 1 _ 1 _ 1 _ 1 _ 1 _ 1 _ 1 _ 1"), swing=0.2),
)
BY_NAME = {loop.name: loop for loop in LOOPS}
