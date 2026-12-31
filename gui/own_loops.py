"""Loops of the user: regions kept from projects, and folders with audio files.

Both offer what a built-in loop offers. `track` may take a while, because audio is fitted to the project here."""

import json
from math import ceil
import os
from pathlib import Path
import re

from pydantic import Field

from audio.region_stretch import SHORTEST, LONGEST, material, restretched
from audio.samples.sample_loader import AUDIO_SUFFIXES
from audio.tempo import estimate_tempo
from gui.loops import scale_of
from gui.plugins import SettingsStore
from models.arrangement import Arrangement, AudioClip, AudioTrack
from models.base import Model
from services.storage import atomic_write

OWN, FILE = "own/", "file/"  # begin the keys of these loops, a built-in loop has its plain name
MY_LOOPS = "My Loops"
MAX_FILES = 5000
LONGEST_LOOP = 60  # seconds in which the tempo of a file without a number in its name is looked for
BPM = re.compile(r"(?<![\d.])(\d{2,3}(?:\.\d+)?)[ _-]?bpm|bpm[ _-]?(\d{2,3})(?!\d)", re.IGNORECASE)
KEY = re.compile(r"(?:^|[ _\-(\[])([A-G])([#♯b♭]?)[ _-]?(major|minor|maj|min|m)?(?=$|[ _\-)\].])")


def tempo_in(name):
    found = BPM.search(name)
    bpm = float(found.group(1) or found.group(2)) if found else 0
    return bpm if 40 <= bpm <= 300 else 0


def key_in(name):
    """The key in a file name, such as "Keys_120bpm_F#min". A single letter is more often a version than a key."""
    for found in reversed(list(KEY.finditer(name))):
        tonic, sign, mode = found.groups()
        if mode or sign:
            return f"{tonic}{sign.replace('#', '♯').replace('b', '♭')} {'minor' if mode in ('minor', 'min', 'm') else 'major'}"
    return ""


def shift(key, model):
    """Semitones from one key to that of the project, the short way. A major key and its relative minor are the same."""
    if not key:
        return 0
    home = [scale_of(place)[0] + (3 if place.key.endswith("minor") else 0) for place in (Arrangement(key=key), model)]
    return (home[1] - home[0] + 5) % 12 - 5


class OwnLoop(Model):
    """A region with the sound of its track."""

    key: str = Field("", description="Key of the project it comes from, empty for drums")
    length: float = Field(gt=0, description="In beats")
    content: AudioTrack
    name: str = Field("", exclude=True)
    genre: str = Field("", exclude=True)

    @property
    def drums(self):
        return self.content.is_drums

    def beats(self):
        return self.length

    def track(self, model, samples, beat=0):
        track, moved = self.content.model_copy(deep=True), shift(self.key, model)
        clip = track.clips[0].model_copy(update={"beat": beat})
        peaks = None
        if clip.is_midi:
            clip = clip.model_copy(update={"transpose": max(-48, min(48, clip.transpose + moved))})
        else:
            clip = clip.model_copy(update={"transpose": max(-24, min(24, clip.transpose + moved))})
            clip, peaks = fitted(clip, model, samples)
        track.clips = [clip]
        return track, peaks


class FileLoop:
    """An audio file in a folder of the user."""

    drums = False

    def __init__(self, path, folder):
        self.path, self.name, self.genre, self.length = Path(path), Path(path).stem, Path(folder).name, 4.0

    def beats(self):
        return self.length

    def track(self, model, samples, beat=0):
        sample_id = samples.import_arrangement_file(self.path)
        duration, peaks = samples.arrangement_overview(sample_id)
        clip = AudioClip(name=self.name[:100], sample_id=sample_id, duration=duration, beat=beat, algorithm="auto",
                         transpose=shift(key_in(self.name), model))
        bpm = tempo_in(self.name)
        if not bpm and 1 < duration <= LONGEST_LOOP and (found := estimate_tempo(*samples.load_arrangement(sample_id))) is not None:
            bpm = found[0]
        if bpm:
            beats = duration * bpm / 60
            whole = max(1, round(beats))
            if abs(whole - beats) < 0.12:
                bpm = 60 * whole / duration  # the file was cut at the beat, so its length is the best measure
            elif beats > 1:
                whole = int(beats)  # what rings on behind the last beat stays outside
                clip = clip.model_copy(update={"source_end": whole * 60 / bpm})
            self.length = float(whole)
            clip, peaks = fitted(clip.model_copy(update={"follow_bpm": bpm}), model, samples, peaks)
        else:
            self.length = float(ceil(model.clip_beats(clip)))
        return AudioTrack(name=clip.name, clips=[clip]), peaks


def fitted(clip, model, samples, peaks=None):
    """Stretch audio that follows the tempo to its place in the project."""
    if clip.follow_bpm:
        beats = clip.length * clip.follow_bpm / 60
        factor = model.clock.span(clip.beat, clip.beat + beats) / clip.length
        done = clip.origin.factor if clip.origin is not None and clip.origin.result == clip.sample_id else 1
        if abs(factor - 1) > 1e-4 and SHORTEST <= done * factor <= LONGEST:
            return restretched(clip, factor, samples)
    return clip, samples.arrangement_overview(clip.sample_id)[1] if peaks is None else peaks


def kept(model, track, clip, samples):
    """The loop made of a region. Its track comes along without what belongs to the project."""
    length = model.clip_beats(clip)
    update = {"beat": 0, "loop_beats": 0, "mute": False}
    drums = track.is_drums
    if not clip.is_midi:
        update |= {"follow_bpm": 60 * length / clip.length, "takes": [], "take": 0, "generator": None, "sampler_kit": None}
        data, rate = samples.load_arrangement(clip.sample_id)
        drums = material(data[round(clip.source_start * rate):round(clip.end * rate)], rate) == "rhythmic"
    effects = [effect.model_copy(update={"sidechain": "", "parameter_automation": []}, deep=True) for effect in track.effects]
    content = AudioTrack(name=clip.name, kind=track.kind, icon=track.icon, gain_db=track.gain_db, effects=effects,
                         instrument=track.instrument, plugin_instrument=track.plugin_instrument, midi_fx=track.midi_fx,
                         drum_mix=track.drum_mix, clips=[clip.model_copy(update=update)])
    return OwnLoop(key="" if drums else model.key, length=length, content=content)


class LoopStore:
    """`loops/*.json` beside the patches of the user, and the list of folders."""

    def __init__(self, root):
        self.root = Path(root) / "loops"
        self.listing = self.root / "folders" / "folders.json"

    def folders(self):
        try:
            found = json.loads(self.listing.read_text("utf-8"))
        except (OSError, ValueError):
            return []
        return [folder for folder in found if isinstance(folder, str)] if isinstance(found, list) else []

    def set_folders(self, folders):
        atomic_write(self.listing, json.dumps(folders, ensure_ascii=False, indent=2).encode())

    def save(self, name, loop):
        """Return the name, with a number when it was taken."""
        name = plain = SettingsStore.file_name(name)
        number = 1
        while (self.root / f"{name}.json").exists():
            number += 1
            name = f"{plain} {number}"
        atomic_write(self.root / f"{name}.json", loop.model_dump_json(indent=2).encode())
        return name

    def remove(self, key):
        (self.root / f"{key.removeprefix(OWN)}.json").unlink(missing_ok=True)

    def load(self):
        """{key: loop}. Files that cannot be read are left out."""
        found = {}
        for path in sorted(self.root.glob("*.json"), key=lambda path: path.stem.casefold()):
            try:
                loop = OwnLoop.model_validate_json(path.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            if loop.content.clips:
                loop.name = path.stem
                found[OWN + path.stem] = loop
        for folder in self.folders():
            for place, folders, files in os.walk(folder):
                folders.sort(key=str.casefold)
                for file in sorted(files, key=str.casefold):
                    if file.lower().endswith(AUDIO_SUFFIXES) and not file.startswith("."):
                        path = os.path.join(place, file)
                        found[FILE + path] = FileLoop(path, place)
                        if len(found) >= MAX_FILES:
                            return found
        return found
