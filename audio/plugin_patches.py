"""Library sounds that a plug-in of Tapemouth plays. They need no download and stand in for recordings that are not installed."""

from functools import lru_cache

from audio.plugin_catalog import instrument_folder, shipped_id
from audio.sound_instruments import instrument_state
from models.instrument import Instrument
from models.processing import ExternalPlugin

FM = {  # the presets of FM Six, by category
    "Piano": ("FM Grand Piano", "FM Stage Piano"),
    "Keys": ("FM Tine Piano", "FM Suitcase", "FM Reed Piano", "Crystal Keys", "FM Clav", "FM Harpsichord", "FM Drawbar Organ", "FM Gospel Organ",
             "FM Chapel Organ", "FM Accordion"),
    "Bass": ("FM Solid Bass", "FM Slap Bass", "FM Fretless Bass", "FM Upright Bass", "Deep Six Sub", "Reese Metal", "Growl Talker"),
    "Guitar": ("FM Nylon Guitar", "FM Steel Guitar", "FM Clean Guitar", "FM Muted Guitar", "FM Lead Guitar", "FM Banjo"),
    "Strings": ("FM Warm Strings", "FM Solo Violin", "FM Cello", "FM Pizzicato", "FM Tremolo Strings", "FM Harp", "FM Sitar"),
    "Winds & Brass": ("FM Brass Section", "FM Soft Horns", "FM Trumpet", "FM Flute", "FM Pan Flute", "FM Clarinet", "FM Oboe", "FM Saxophone"),
    "Mallets": ("FM Marimba", "FM Vibraphone", "FM Glockenspiel", "FM Xylophone", "FM Tubular Bells", "FM Kalimba", "FM Steel Drum", "FM Music Box",
                "FM Timpani"),
    "Lead": ("Razor Six", "Soft Whistle", "Talking Operator"),
    "Pad": ("Glacier Pad", "Breathing Motion", "FM Air Choir", "Dark Drift"),
    "Pluck": ("Trance Glass", "Digital Koto", "Bubble Six"),
    "Game FX": ("Laser Fall", "Iron Drone"),
}
ANALOG = {  # the presets of Analog Five
    "Winds & Brass": ("Five Voice Brass", "Soft Brass Swell", "Stadium Brass", "Mellow Horns", "Brass Stab"),
    "Strings": ("Analog Ensemble", "Silk Strings", "Octave Strings", "Tremble Strings"),
    "Keys": ("Poly Clav", "Square Stage Piano", "Draw Poly Organ", "Plucked Harpsi Five", "Poly Stab Keys", "Toy Box Square"),
    "Mallets": ("Poly-Mod Bells", "Gamelan Metal", "Tuned Steel", "Glass Harmonic"),
    "Bass": ("Unison Growl Bass", "Round Poly Bass", "Rubber Five Bass", "Sync Bite Bass", "Moving Pulse Bass", "Octave Pump Bass",
             "Poly-Mod Growl Bass"),
    "Lead": ("Hard Sync Lead", "Howling Sync", "Unison Saw Lead", "Soft Square Lead", "Glide Flute Lead", "Filter Whistler", "Fifth Stack Lead"),
    "Pad": ("Warm Five Pad", "Voice Pipe Pad", "Pulse Width Cloud", "Slow Filter Sweep", "Poly-Mod Haze", "Dark Water", "Sync Choir"),
    "Pluck": ("Resonant Pluck", "Tight Comp", "Echo Sequence", "Noise Tick Pluck"),
    "Game FX": ("Wind Machine", "Rotor Blades", "Laser Battle", "Radio Signal", "Deep Reactor", "Breaking Surf"),
}
MODELLED = {  # name in the Library: preset of Vintage Keys
    "Suitcase Piano": "Suitcase", "Diner Piano": "Diner", "Funk Machine Clav": "Funk Machine", "Jazz Trio Organ": "Jazz Trio", "Rock Grind Organ": "Rock Grind",
}

PLUGINS = "FM Six", "Analog Five", "Vintage Keys"


def library_sound(track):
    """Whether an instrument track plays what the Library offers, and not a plug-in with a purpose of its own."""
    return track.plugin_instrument is None or track.plugin_instrument.name in PLUGINS


@lru_cache(maxsize=256)
def hosted(patch, plugin, preset):
    state = instrument_state(plugin, {}, (), preset)
    return Instrument(patch=patch, hosted=ExternalPlugin(plugin_id=shipped_id(plugin), name=plugin, state=state)), []


def plugin_patches():
    """{category: [(instrument, effects)]} of the plug-ins that are there. A source checkout may not have built them yet."""
    there = {plugin for plugin in PLUGINS if (instrument_folder() / f"{plugin}.vst3").exists()}
    found = {}
    for plugin, sounds in (("FM Six", FM), ("Analog Five", ANALOG)):
        for category, names in sounds.items() if plugin in there else ():
            found.setdefault(category, []).extend(hosted(name, plugin, name) for name in names)
    if "Vintage Keys" in there:
        found["Keys"] = [*(hosted(name, "Vintage Keys", preset) for name, preset in MODELLED.items()), *found.get("Keys", ())]
    return found
