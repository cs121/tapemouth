"""Factory patches shown in the Library. Each patch is an instrument plus an optional insert chain.

Synthetic versions of real instruments say so in their name. The recorded ones come from services/sound_library.py."""

from pydantic import Field

from audio.patch_bank import BANK
from models.base import Model
from models.instrument import Instrument, Modulation
from models.processing import Effect


def reverb(time=0.5, mix=0.25):
    return Effect(kind="reverb", time=time, amount=0.8, mix=mix)


def delay(time=0.375, mix=0.25, amount=0.45):
    return Effect(kind="filtered_delay", time=time, amount=amount, frequency=3800, mix=mix)


def chorus(mix=0.4, rate=0.6):
    return Effect(kind="chorus", rate=rate, amount=0.45, mix=mix)


def patch(name, *effects, mods=(), **values):
    return Instrument(patch=name, **values, modulations=[
        Modulation(source=source, target=target, amount=amount) for source, target, amount in mods]), list(effects)


WHEEL_OPENS = ("wheel", "cutoff", 0.35)

PATCHES = {
    "Bass": [
        patch("Deep Sub Bass", mods=[WHEEL_OPENS], osc1="sine", osc_mix=0, voices=1, sub=0.4, cutoff=900, attack=0.006, decay=0.6,
              sustain=0.8, release=0.12, mode="legato", glide=0.04, volume_db=-8.7),
        patch("Analog Bass", mods=[("velocity", "drive", 0.15)], osc1="saw", osc2="square", osc_mix=0.4, osc2_pitch=-12,
              voices=1, detune=5, filter1="low 24", cutoff=420, resonance=1.6, env_amount=2.6, filter_decay=0.22, decay=0.5,
              sustain=0.55, release=0.1, drive=0.2, mode="mono", volume_db=-4.2),
        patch("Reese Bass", mods=[("lfo 1", "cutoff", 0.06), WHEEL_OPENS], osc1="saw", osc2="saw", osc_mix=0.5, voices=3,
              detune=24, filter1="low 24", cutoff=750, resonance=1.2, sub=0.5, sustain=0.9, release=0.15, drive=0.25,
              lfo1_rate=0.3, mode="legato", glide=0.06, volume_db=-6.5),
        patch("Growl Bass", mods=[("lfo 1", "shape 1", 0.45), ("lfo 1", "cutoff", 0.12), ("wheel", "warp 1", 0.6), ("velocity", "drive", 0.18)],
              osc1="wavetable", table1="Growl", shape1=0.45, warp_mode1="bend", warp1=0.1, osc2="square", osc_mix=0.25,
              osc2_pitch=-12, voices=2, detune=9, filter1="low 24", cutoff=2600, resonance=1.4, sub=0.45, sustain=1,
              release=0.08, drive=0.4, lfo1_shape="triangle", lfo1_sync="1/2", mode="mono", volume_db=-7.9),
        patch("Talking Bass", mods=[("lfo 1", "shape 1", 0.5), ("wheel", "shape 1", 0.4), ("velocity", "cutoff", 0.16)], osc1="wavetable", table1="Vowels",
              shape1=0.5, osc2="saw", osc_mix=0.2, voices=2, detune=7, filter1="low 24", cutoff=4200, sub=0.4, sustain=1,
              release=0.08, drive=0.3, lfo1_sync="1", mode="mono", glide=0.05, volume_db=-8),
        patch("Acid Line", mods=[("velocity", "resonance", 0.2), ("velocity", "cutoff", 0.22), WHEEL_OPENS], osc1="saw", osc_mix=0, voices=1, filter1="low 24", cutoff=320,
              resonance=7, env_amount=3.4, filter_decay=0.16, decay=0.3, sustain=0.3, release=0.06, drive=0.35, mode="legato",
              glide=0.06, volume_db=-4.3),
        patch("Wobble Bass", mods=[("lfo 1", "cutoff", 0.28), ("wheel", "resonance", 0.25)], osc1="saw", osc2="square", osc_mix=0.5, voices=2, detune=12,
              filter1="low 24", cutoff=620, resonance=3, sub=0.6, sustain=1, release=0.1, drive=0.3, lfo1_shape="triangle",
              lfo1_sync="1/3", mode="mono", volume_db=-9.2),
        patch("FM Bass", mods=[("velocity", "fm", 0.25), ("velocity", "drive", 0.15)], osc1="sine", osc_mix=0, voices=1, fm=3, fm_ratio=2, fm_decay=0.07, attack=0.002, decay=0.5,
              sustain=0.25, release=0.08, drive=0.15, volume_db=-6.9),
        patch("Synth String Bass", osc1="string", osc2="sine", osc_mix=0.25, shape1=0.3, warp1=0.25, voices=1, cutoff=2600,
              velocity_track=2, attack=0.001, decay=4, sustain=0.4, release=0.1, volume_db=-4.6),
        patch("808 Sub", mods=[("envelope 2", "pitch", 0.72)], osc1="sine", osc_mix=0, voices=1, cutoff=6000, drive=0.18,
              attack=0.001, decay=2.6, sustain=0, release=0.3, filter_decay=0.035, mode="mono", glide=0.09, volume_db=-8.4),
    ],
    "Keys": [
        patch("Synth E-Piano", chorus(0.28), Effect(kind="reverb", style="room", time=0.25, size=0.45, low_cut=180, mix=0.14),
              mods=[("velocity", "shape 1", 0.55), ("envelope 2", "shape 1", 0.25), ("velocity", "fm", 0.08)],
              osc1="wavetable", table1="Electric Piano", shape1=0.22, osc2="body", shape2=0.72, warp2=0.52,
              osc2_pitch=12, osc_mix=0.14, voices=1, fm=0.9, fm_ratio=1, fm_decay=0.35, cutoff=7200, attack=0.002,
              decay=2.8, sustain=0.05, release=0.32, filter_decay=0.45, volume_db=-1.5),
        patch("Digital Keys", chorus(0.25), reverb(0.5, 0.18), mods=[("velocity", "shape 1", 0.45), ("envelope 2", "shape 1", 0.25), ("random", "pan", 0.16)],
              osc1="wavetable", table1="Digital FM", shape1=0.02, osc2="sine", osc2_pitch=12, osc_mix=0.2, voices=2, detune=5,
              cutoff=9000, attack=0.002, decay=2, sustain=0.1, release=0.35, filter_decay=0.5, volume_db=-6.7),
        patch("Glass Bells", reverb(0.9, 0.35), mods=[("velocity", "shape 1", 0.3), ("random", "pan", 0.24)],
              osc1="body", osc2="wavetable", table2="Glass", shape1=1, warp1=0.1, shape2=0.3,
              osc_mix=0.2, voices=2, detune=4, cutoff=14000, attack=0.001, decay=3, sustain=0, release=1.4, volume_db=-10.6),
        patch("Synth Bells", reverb(1.2, 0.35), mods=[("velocity", "shape 1", 0.25), ("random", "pan", 0.2)],
              osc1="body", osc_mix=0, shape1=0.66, warp1=0.05, voices=1, cutoff=12000,
              attack=0.001, decay=5, sustain=0, release=2, volume_db=-9.4),
        patch("Synth Music Box", reverb(0.4, 0.25), mods=[("velocity", "shape 1", 0.22), ("random", "pan", 0.22)],
              osc1="body", osc_mix=0, osc2="sine", shape1=0.38, warp1=0.3, voices=1,
              cutoff=12000, attack=0.001, decay=1.8, sustain=0, release=0.7, volume_db=-9.2),
        patch("Synth Marimba", reverb(0.35, 0.18), mods=[("velocity", "shape 1", 0.32), ("random", "pan", 0.2)],
              osc1="body", osc_mix=0, shape1=0, warp1=0.3, voices=1, cutoff=7000,
              attack=0.001, decay=1.2, sustain=0, release=0.3, volume_db=-9.3),
        patch("Synth Organ", chorus(0.3, 1.2), reverb(0.7, 0.18), mods=[("wheel", "shape 1", 0.5)], osc1="wavetable",
              table1="Organ", shape1=0.55, osc_mix=0, voices=2, detune=3, width=0.4, cutoff=9000, velocity_track=0, attack=0.008,
              sustain=1, release=0.07, volume_db=-9),
        patch("Dark Synth Organ", chorus(0.35, 1.8), mods=[("wheel", "cutoff", 0.28)], osc1="square", osc2="sine", osc_mix=0.5, osc2_pitch=12, voices=2,
              detune=4, sub=0.7, cutoff=1900, attack=0.02, sustain=1, release=0.12, volume_db=-14.5),
        patch("Synth Clav", mods=[("velocity", "shape 1", 0.32), ("velocity", "cutoff", 0.2)], osc1="string", osc2="square", osc_mix=0.2, shape1=0.65, warp1=0.45,
              voices=1, filter1="band", cutoff=1700, resonance=0.6, env_amount=1.6, filter_decay=0.12, attack=0.001, decay=1.2,
              sustain=0.1, release=0.05, volume_db=-5.6),
    ],
    "Lead": [
        patch("Classic Lead", delay(), mods=[("velocity", "cutoff", 0.18), WHEEL_OPENS], osc1="saw", osc2="square", osc_mix=0.4, voices=2, detune=9, filter1="low 24", cutoff=2600,
              resonance=1.5, env_amount=1.2, vibrato=0.18, sustain=0.85, release=0.18, mode="legato", glide=0.05, volume_db=-6.6),
        patch("Super Saw", reverb(0.6, 0.22), mods=[WHEEL_OPENS, ("velocity", "cutoff", 0.15)], osc1="saw", osc2="saw", osc_mix=0.45, osc2_pitch=12, voices=7,
              detune=18, width=0.9, cutoff=9500, filter2="high", cutoff2=140, sustain=0.9, release=0.3, volume_db=-5.3),
        patch("Wavetable Lead", delay(0.375, 0.22), mods=[("envelope 2", "shape 1", 0.6), ("wheel", "warp 1", 0.7), ("lfo 1", "pitch", 0.2)],
              osc1="wavetable", table1="Resonant Saw", shape1=0.25, warp_mode1="sync", osc2="saw", osc_mix=0.25, voices=3, detune=9,
              width=0.6, cutoff=9000, filter2="high", cutoff2=130, filter_attack=0.02, filter_decay=0.5, filter_sustain=0.35, sustain=0.9, release=0.2,
              lfo1_rate=5.4, lfo1_fade=0.5, mode="legato", glide=0.05, volume_db=-4),
        patch("Vocal Lead", delay(0.25, 0.2), reverb(0.7, 0.2), mods=[("lfo 2", "shape 1", 0.25), ("wheel", "shape 1", 0.5),
              ("lfo 1", "pitch", 0.22)], osc1="wavetable", table1="Vowels", shape1=0.3, osc_mix=0, voices=2, detune=7, cutoff=8000,
              filter2="high", cutoff2=160, attack=0.03, sustain=0.95, release=0.2, lfo1_rate=5.2, lfo1_fade=0.4, lfo2_rate=0.35, mode="legato", glide=0.07,
              volume_db=-5.1),
        patch("Whistle", reverb(0.7, 0.3), mods=[("envelope 2", "noise", 0.28), ("velocity", "cutoff", 0.15)], osc1="sine", osc_mix=0, voices=1, noise=0.1, cutoff=5000, vibrato=0.25,
              filter_decay=0.09, attack=0.06, sustain=0.9, release=0.2, mode="legato", glide=0.06, volume_db=-7.4),
        patch("Breath Lead", reverb(0.9, 0.28), mods=[("lfo 1", "pitch", 0.18), ("envelope 2", "noise", 0.3), ("lfo 1", "volume", 0.06)],
              osc1="wavetable", table1="Hollow", shape1=0.35, osc_mix=0, voices=1, noise=0.08, cutoff=3000, attack=0.06, sustain=0.95,
              release=0.2, filter_decay=0.09, lfo1_rate=5, lfo1_fade=0.6, mode="legato", glide=0.04, volume_db=-4.5),
        patch("Chip Square", osc1="square", osc_mix=0, voices=1, cutoff=14000, attack=0.001, decay=0.1, sustain=0.6,
              release=0.03, volume_db=-10.4),
        patch("Sync Lead", delay(0.25, 0.2), mods=[("envelope 2", "warp 1", 0.75), ("wheel", "warp 1", 0.4), ("velocity", "cutoff", 0.15)], osc1="wavetable",
              table1="Basic Shapes", shape1=0.67, warp_mode1="sync", warp1=0.1, osc2="square", osc_mix=0.25, osc2_pitch=-12, voices=2,
              detune=6, cutoff=7500, resonance=1.2, filter_decay=0.6, sustain=0.8, release=0.15, drive=0.2, mode="mono", volume_db=-7.6),
        patch("Synth Brass", reverb(0.5, 0.2), mods=[("velocity", "shape 1", 0.32), ("envelope 2", "shape 1", 0.5), ("velocity", "cutoff", 0.18)],
              osc1="wavetable", table1="Brass Bell", shape1=0.28, osc2="saw", osc_mix=0.28, voices=4,
              detune=10, width=0.65, filter1="low 24", cutoff=1200, env_amount=2.0, filter_attack=0.045, filter_decay=0.5,
              filter_sustain=0.45, filter2="high", cutoff2=110, attack=0.025, decay=0.8, sustain=0.82, release=0.18, volume_db=-3.4),
    ],
    "Pad": [
        patch("Warm Pad", chorus(0.35, 0.3), reverb(0.9, 0.3), mods=[("lfo 1", "cutoff", 0.05), WHEEL_OPENS], osc1="saw",
              osc2="triangle", osc_mix=0.45, voices=5, detune=14, width=0.9, cutoff=1300, attack=0.9, decay=2, sustain=0.85,
              release=1.6, lfo1_rate=0.15, volume_db=-7.1),
        patch("Evolving Spectrum", reverb(1.6, 0.35), mods=[("lfo 1", "shape 1", 0.45), ("lfo 2", "shape 2", 0.4), ("lfo 2", "pan", 0.25),
              WHEEL_OPENS], osc1="wavetable", osc2="wavetable", table1="Spectral", table2="Choir", shape1=0.5, shape2=0.5, osc_mix=0.45,
              voices=4, detune=11, width=1, cutoff=3800, attack=1.4, sustain=1, release=2.4, lfo1_shape="triangle", lfo1_rate=0.09,
              lfo2_rate=0.13, volume_db=-10),
        patch("Synth Choir", chorus(0.4, 0.7), reverb(1.4, 0.35), mods=[("lfo 1", "pitch", 0.16), ("lfo 2", "shape 1", 0.25),
              ("wheel", "shape 1", 0.5)], osc1="wavetable", osc2="wavetable", table1="Choir", table2="Vowels", shape1=0.45, shape2=0.75,
              osc_mix=0.3, voices=6, detune=17, width=1, noise=0.03, cutoff=5200, attack=0.45, sustain=0.95, release=1.2, lfo1_rate=4.7,
              lfo1_fade=0.9, lfo2_rate=0.12, volume_db=-9.2),
        patch("Synth Strings", reverb(0.8, 0.3), mods=[("lfo 1", "pitch", 0.15), ("velocity", "shape 1", 0.25), ("envelope 2", "noise", 0.14), WHEEL_OPENS],
              osc1="wavetable", table1="Bowed String", shape1=0.38, osc2="saw", osc_mix=0.32,
              osc2_pitch=-12, voices=5, detune=12, width=0.82, cutoff=3000, filter2="high", cutoff2=110, filter_decay=0.12,
              attack=0.35, sustain=0.9, release=0.7, lfo1_rate=5.3, lfo1_fade=0.8, volume_db=-5.0),
        patch("Cold Void", reverb(1.8, 0.45), mods=[("lfo 1", "cutoff", 0.1), ("lfo 2", "pan", 0.3)], osc1="triangle", osc2="noise",
              osc_mix=0.18, voices=5, detune=22, width=1, cutoff=900, resonance=2.4, attack=2, sustain=1, release=3, lfo1_rate=0.2,
              lfo2_rate=0.11, volume_db=-11.9),
        patch("Glass Pad", chorus(0.4, 0.4), reverb(1.5, 0.4), mods=[("lfo 1", "shape 1", 0.35)], osc1="wavetable", table1="Glass",
              shape1=0.4, osc2="triangle", osc_mix=0.45, voices=4, detune=10, width=1, cutoff=6000, attack=0.6, sustain=0.8, release=2,
              lfo1_rate=0.17, volume_db=-5.9),
        patch("Dust Pad", reverb(1.2, 0.3), mods=[("lfo 2", "shape 1", 0.4), ("lfo 1", "volume", 0.12), ("random", "pan", 0.3), WHEEL_OPENS],
              osc1="wavetable", table1="Digital Dust", shape1=0.45, osc2="sine", osc_mix=0.35, osc2_pitch=-12, voices=3, detune=13, width=1,
              noise=0.05, cutoff=2600, filter2="high", cutoff2=120, attack=0.8, sustain=1, release=1.8, lfo1_shape="random", lfo1_rate=6, lfo2_rate=0.1, volume_db=-10.7),
        patch("Low Drone", reverb(1.6, 0.35), mods=[("lfo 1", "cutoff", 0.09), WHEEL_OPENS], osc1="saw", osc2="sine", osc_mix=0.5, osc2_pitch=-12,
              voices=5, detune=16, width=0.9, sub=0.7, cutoff=380, resonance=1.6, attack=1.6, sustain=1, release=2.6, lfo1_rate=0.08,
              volume_db=-16.4),
        patch("Analog Sweep", chorus(0.3, 0.2), reverb(1, 0.3), mods=[WHEEL_OPENS, ("lfo 1", "cutoff", 0.07)], osc1="saw", osc2="square", osc_mix=0.4, voices=5,
              detune=15, width=1, filter1="low 24", cutoff=420, resonance=2.4, env_amount=3.2, filter_attack=1.2, filter_decay=2.8,
              filter_sustain=0.2, filter2="high", cutoff2=110, attack=0.5, decay=3, sustain=0.8, release=1.5, lfo1_rate=0.12, volume_db=-12.3),
        patch("Trance Gate", reverb(0.8, 0.25), mods=[("lfo 1", "volume", 0.8), WHEEL_OPENS], osc1="saw", osc2="saw", osc_mix=0.45, osc2_pitch=12,
              voices=6, detune=15, width=0.9, cutoff=5200, filter2="high", cutoff2=140, attack=0.02, sustain=1, release=0.3, lfo1_shape="square", lfo1_sync="1/4",
              volume_db=-16.1),
    ],
    "Pluck": [
        patch("Soft Pluck", delay(0.25, 0.2), mods=[("velocity", "cutoff", 0.25), ("random", "pan", 0.18)], osc1="triangle", osc2="saw", osc_mix=0.3, voices=2, detune=6,
              cutoff=700, env_amount=3, filter_decay=0.12, decay=0.35, sustain=0, release=0.25, volume_db=-2.7),
        patch("Synth Harp", reverb(1.1, 0.35), mods=[("velocity", "shape 1", 0.28), ("random", "pan", 0.2)], osc1="string", osc2="sine", osc_mix=0.2, shape1=0.35, warp1=0.05, voices=1,
              cutoff=6500, attack=0.001, decay=5, sustain=0, release=1.2, volume_db=-9),
        patch("Synth Nylon String", reverb(0.4, 0.18), mods=[("velocity", "shape 1", 0.26), ("random", "pan", 0.12)], osc1="string", osc_mix=0, shape1=0.25, warp1=0.2, voices=1, cutoff=4500,
              velocity_track=2, attack=0.001, decay=4, sustain=0, release=0.2, volume_db=-11.3),
        patch("Synth Steel String", reverb(0.4, 0.16), mods=[("velocity", "shape 1", 0.28), ("random", "pan", 0.14)], osc1="string", osc2="string", osc_mix=0.4,
              shape1=0.65, shape2=0.85, warp1=0.1, warp2=0.15, detune=6, voices=1, cutoff=12000, filter2="high", cutoff2=90,
              attack=0.001, decay=6, sustain=0, release=0.18, volume_db=-9.2),
        patch("Synth Koto", reverb(0.6, 0.22), mods=[("envelope 2", "pitch", 0.25), ("velocity", "shape 1", 0.22), ("random", "pan", 0.18)], osc1="string", osc_mix=0, shape1=0.8, warp1=0.35,
              voices=1, cutoff=7000, filter_decay=0.03, attack=0.001, decay=2.2, sustain=0, release=0.35, volume_db=-8.7),
        patch("Metal Pick", mods=[("velocity", "fm", 0.22)], osc1="square", osc_mix=0, voices=1, fm=4.5, fm_ratio=5.3, fm_decay=0.12, cutoff=5200,
              decay=0.25, sustain=0, release=0.12, volume_db=-10.8),
        patch("Glass Pluck", delay(0.375, 0.25), reverb(0.8, 0.2), mods=[("envelope 2", "shape 1", 0.6), ("random", "pan", 0.35), ("velocity", "cutoff", 0.2)],
              osc1="wavetable", table1="Glass", shape1=0.1, osc2="wavetable", table2="Harmonic Sweep", shape2=0.4, osc_mix=0.3, voices=2,
              detune=7, cutoff=8000, env_amount=1, filter_decay=0.15, attack=0.001, decay=0.6, sustain=0, release=0.4, volume_db=1.6),
        patch("Trance Pluck", delay(0.375, 0.3), reverb(0.7, 0.22), mods=[("velocity", "cutoff", 0.22), WHEEL_OPENS], osc1="saw", osc2="saw", osc_mix=0.5, osc2_pitch=12,
              voices=6, detune=14, width=0.9, cutoff=600, env_amount=3.6, filter_decay=0.14, decay=0.3, sustain=0,
              release=0.2, volume_db=1.3),
    ],
    "Game FX": [
        patch("UI Blip", osc1="sine", osc_mix=0, voices=1, fm=1.2, fm_ratio=2, fm_decay=0.03, attack=0.001,
              decay=0.09, sustain=0, release=0.04, volume_db=1.1),
        patch("Alarm", mods=[("lfo 1", "pitch", 0.4), WHEEL_OPENS], osc1="square", osc_mix=0, voices=1, cutoff=2600, resonance=3, lfo1_shape="square",
              lfo1_rate=3, sustain=1, release=0.05, volume_db=-17.4),
        patch("Laser Shot", mods=[("envelope 2", "pitch", 1), ("velocity", "cutoff", 0.2)], osc1="square", osc2="sine", osc_mix=0.5, voices=1, cutoff=9000,
              filter_decay=0.06, attack=0.001, decay=0.22, sustain=0, release=0.08, volume_db=2),
        patch("Data Stream", delay(0.125, 0.2), mods=[("lfo 1", "pitch", 0.8), ("lfo 2", "shape 1", 0.5), ("random", "pan", 0.3)], osc1="wavetable",
              table1="Digital FM", shape1=0.4, osc_mix=0, voices=1, cutoff=7000, lfo1_shape="random", lfo1_rate=13, lfo2_shape="random",
              lfo2_rate=9, sustain=1, release=0.05, volume_db=-8.8),
        patch("Reactor Hum", mods=[("lfo 1", "cutoff", 0.06), ("lfo 2", "volume", 0.15), WHEEL_OPENS], osc1="saw", osc2="square", osc_mix=0.5,
              osc2_pitch=-12, voices=3, detune=9, sub=0.8, cutoff=260, resonance=2.2, attack=0.6, sustain=1, release=0.8, lfo1_rate=0.7,
              lfo2_rate=3.1, volume_db=-16.7),
        patch("Energy Field", reverb(1, 0.25), mods=[("lfo 1", "warp 1", 0.4), ("lfo 2", "shape 1", 0.5), ("lfo 2", "pan", 0.4), WHEEL_OPENS],
              osc1="wavetable", table1="Metal", shape1=0.5, warp_mode1="bend", warp1=0.4, osc_mix=0, voices=4, detune=18, width=1, sub=0.3,
              cutoff=3000, filter2="high", cutoff2=90, attack=0.3, sustain=1, release=0.6, lfo1_rate=0.6, lfo2_rate=0.23, volume_db=-5.5),
        patch("Wind Texture", reverb(1.2, 0.3), mods=[("lfo 1", "cutoff", 0.16), ("lfo 2", "pan", 0.4), WHEEL_OPENS], osc1="noise", osc_mix=0, voices=2,
              filter1="band", cutoff=700, resonance=4, attack=1.2, sustain=1, release=1.5, lfo1_rate=0.21, lfo2_rate=0.13, volume_db=10.7),
    ],
    "Drum Kit": [
        patch("808 Kit", kind="drums", kit="808", volume_db=-8.4),
        patch("Studio Kit", reverb(0.12, 0.12), kind="drums", kit="studio", kit_decay=0.9, volume_db=-5.7),
        patch("Industrial Kit", kind="drums", kit="industrial", volume_db=-10.3),
        patch("Boss Fight Kit", reverb(0.7, 0.28), kind="drums", kit="studio", tune=-5, kit_decay=1.7, volume_db=-6.8),
        patch("Tight Kit", kind="drums", kit="studio", tune=2, kit_decay=0.45, volume_db=-5.2),
        patch("Lo-Fi Kit", Effect(kind="bitcrusher", amount=0.35, mix=0.6), kind="drums", kit="808", tune=-2,
              kit_decay=0.7, volume_db=-7.1),
    ],
}

for category, entries in BANK.items():
    PATCHES.setdefault(category, []).extend(patch(name, *effects, mods=mods, **values) for name, effects, mods, values in entries)


class Patch(Model):
    """A user patch: the instrument with the insert effects of its channel strip."""

    instrument: Instrument
    effects: list[Effect] = Field(default_factory=list, max_length=8)
