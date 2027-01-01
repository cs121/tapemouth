"""Use the same instrument symbols in the library, the tracks area and the mixer."""

from audio.patches import PATCHES
from audio.plugin_patches import ANALOG, FM
from gui.icons import DRAWINGS

CATEGORY_ICONS = {
    "Bass": "bass", "Keys": "keyboard", "Lead": "synth", "Pad": "pad", "Pluck": "guitar",
    "Piano": "keyboard", "Guitar": "guitar", "Strings": "notes", "Winds & Brass": "notes", "Mallets": "pad",
    "Game FX": "fx", "Drum Kit": "drums", "Voice": "microphone", "Drums & Impacts": "drums",
    "Ambience": "reverb", "Mastering": "output", "User": "library",
}
PATCH_ICONS = {instrument.patch: CATEGORY_ICONS.get(category, "keyboard")
               for category, presets in PATCHES.items() for instrument, _ in presets}
PATCH_ICONS |= {name: CATEGORY_ICONS[category] for sounds in (FM, ANALOG) for category, names in sounds.items() for name in names}
TRACK_ICONS = (
    "audio", "microphone", "keyboard", "drums", "bass", "guitar", "synth", "pad", "sampler", "tape",
    "fx", "reverb", "notes", "render", "bus", "controls", "record",
)


def track_icon(track):
    # A project may have been saved with an icon unknown to this version.
    if track.icon in DRAWINGS:
        return track.icon
    if track.kind == "audio":
        return "audio"
    if track.plugin_instrument:
        return PATCH_ICONS.get(track.instrument.patch, "keyboard")
    instrument = track.instrument
    if instrument.kind == "drums":
        return "drums"
    return PATCH_ICONS.get(instrument.patch, "sampler" if instrument.kind == "sampler" else "keyboard")
