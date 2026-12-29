"""Factory patches shown in the Library. Each patch is an instrument plus an optional insert chain."""

from pydantic import Field

from models.base import Model
from models.instrument import Instrument
from models.processing import Effect


def reverb(time=0.5, mix=0.25):
    return Effect(kind="reverb", time=time, amount=0.8, mix=mix)


def delay(time=0.375, mix=0.25, amount=0.45):
    return Effect(kind="filtered_delay", time=time, amount=amount, frequency=3800, mix=mix)


def chorus(mix=0.4, rate=0.6):
    return Effect(kind="chorus", rate=rate, amount=0.45, mix=mix)


def patch(name, *effects, **values):
    return Instrument(patch=name, **values), list(effects)


PATCHES = {
    "Bass": [
        patch("Deep Sub Bass", osc1="sine", osc_mix=0, voices=1, sub=0.4, cutoff=900, attack=0.006, decay=0.6,
              sustain=0.8, release=0.12, volume_db=-7),
        patch("Analog Bass", osc1="saw", osc2="square", osc_mix=0.4, osc2_pitch=-12, voices=1, detune=5, cutoff=420,
              resonance=2, env_amount=2.6, filter_decay=0.22, decay=0.5, sustain=0.55, release=0.1, drive=0.2),
        patch("Reese Bass", osc1="saw", osc2="saw", osc_mix=0.5, voices=3, detune=24, cutoff=750, resonance=1.2,
              sub=0.5, sustain=0.9, release=0.15, drive=0.25),
        patch("Acid Line", osc1="saw", osc_mix=0, voices=1, cutoff=320, resonance=9, env_amount=3.4,
              filter_decay=0.16, decay=0.3, sustain=0.3, release=0.06, drive=0.35),
        patch("Finger Bass", osc1="triangle", osc2="sine", osc_mix=0.35, voices=1, fm=0.7, fm_ratio=1, fm_decay=0.06,
              cutoff=1100, env_amount=1.2, filter_decay=0.12, attack=0.004, decay=0.9, sustain=0.35, release=0.09),
        patch("Wobble Bass", osc1="saw", osc2="square", osc_mix=0.5, voices=2, detune=12, cutoff=520, resonance=4,
              vibrato=0.5, vibrato_rate=4, sub=0.6, sustain=1, release=0.1, drive=0.3, volume_db=-13),
        patch("FM Slap", osc1="sine", osc_mix=0, voices=1, fm=3, fm_ratio=2, fm_decay=0.07, attack=0.002, decay=0.5,
              sustain=0.25, release=0.08, drive=0.15, volume_db=-7),
    ],
    "Keys": [
        patch("Electric Piano", chorus(0.3), osc1="sine", osc_mix=0, voices=1, fm=2.2, fm_ratio=1, fm_decay=0.35,
              cutoff=7000, attack=0.002, decay=1.8, sustain=0.12, release=0.3, volume_db=-7),
        patch("Glass Bells", reverb(0.9, 0.35), osc1="sine", osc_mix=0, voices=2, detune=4, fm=3.4, fm_ratio=3.5,
              fm_decay=0.9, cutoff=12000, attack=0.002, decay=2.6, sustain=0, release=1.4),
        patch("Music Box", reverb(0.4, 0.25), osc1="sine", osc2="triangle", osc_mix=0.25, osc2_pitch=12, voices=1,
              fm=1.6, fm_ratio=7, fm_decay=0.05, attack=0.001, decay=0.8, sustain=0, release=0.5, volume_db=-6),
        patch("Dark Organ", chorus(0.35, 1.8), osc1="square", osc2="sine", osc_mix=0.5, osc2_pitch=12, voices=2,
              detune=4, sub=0.7, cutoff=1900, attack=0.02, sustain=1, release=0.12, volume_db=-13),
        patch("Felt Piano", reverb(0.6, 0.22), osc1="triangle", osc2="sine", osc_mix=0.5, voices=2, detune=3, fm=0.9,
              fm_ratio=2, fm_decay=0.12, cutoff=1700, env_amount=0.8, filter_decay=0.3, attack=0.004, decay=2.2,
              sustain=0, release=0.45),
        patch("Clavinet", osc1="square", osc2="saw", osc_mix=0.4, osc2_pitch=12, voices=1, cutoff=1500, resonance=2.5,
              env_amount=2, filter_decay=0.09, attack=0.001, decay=0.7, sustain=0.1, release=0.05, volume_db=-11),
        patch("Marimba", reverb(0.35, 0.18), osc1="sine", osc_mix=0, voices=1, fm=1.4, fm_ratio=4, fm_decay=0.04,
              attack=0.001, decay=0.55, sustain=0, release=0.3, volume_db=-6),
        patch("Church Organ", reverb(1.9, 0.4), osc1="sine", osc2="square", osc_mix=0.3, osc2_pitch=12, voices=3,
              detune=5, sub=0.8, cutoff=4200, attack=0.05, sustain=1, release=0.35, volume_db=-12),
    ],
    "Lead": [
        patch("Classic Lead", delay(), osc1="saw", osc2="square", osc_mix=0.4, voices=2, detune=9, cutoff=2600,
              resonance=1.5, env_amount=1.2, vibrato=0.18, sustain=0.85, release=0.18),
        patch("Super Saw", reverb(0.6, 0.22), osc1="saw", osc2="saw", osc_mix=0.45, osc2_pitch=12, voices=7,
              detune=18, width=0.9, cutoff=9500, sustain=0.9, release=0.3, volume_db=-12),
        patch("Whistle", reverb(0.7, 0.3), osc1="sine", osc_mix=0, voices=1, noise=0.12, cutoff=5000, vibrato=0.25,
              attack=0.06, sustain=0.9, release=0.2),
        patch("Chip Square", osc1="square", osc_mix=0, voices=1, cutoff=14000, attack=0.001, decay=0.1, sustain=0.6,
              release=0.03, volume_db=-15),
        patch("Sync Lead", delay(0.25, 0.2), osc1="saw", osc2="square", osc_mix=0.5, osc2_pitch=7, voices=2, detune=6,
              cutoff=3800, resonance=3, env_amount=1.8, filter_decay=0.4, sustain=0.8, release=0.15, drive=0.3,
              volume_db=-13),
        patch("Soft Flute", reverb(0.9, 0.28), osc1="triangle", osc2="noise", osc_mix=0.06, voices=1, cutoff=2400,
              vibrato=0.16, vibrato_rate=5, attack=0.08, sustain=0.95, release=0.2),
        patch("Brass Section", reverb(0.5, 0.2), osc1="saw", osc2="saw", osc_mix=0.5, voices=4, detune=10, width=0.6,
              cutoff=900, env_amount=2.2, filter_decay=0.5, attack=0.05, decay=0.8, sustain=0.75, release=0.18,
              volume_db=-12),
    ],
    "Pad": [
        patch("Warm Pad", chorus(0.35, 0.3), reverb(0.9, 0.3), osc1="saw", osc2="triangle", osc_mix=0.45, voices=5,
              detune=14, width=0.9, cutoff=1300, attack=0.9, decay=2, sustain=0.85, release=1.6, volume_db=-12),
        patch("Cold Void", reverb(1.8, 0.45), osc1="triangle", osc2="noise", osc_mix=0.18, voices=5, detune=22,
              width=1, cutoff=900, resonance=2.4, vibrato=0.12, vibrato_rate=0.4, attack=2, sustain=1, release=3),
        patch("Haunted Choir", chorus(0.5, 0.8), reverb(1.4, 0.4), osc1="triangle", osc2="saw", osc_mix=0.25,
              voices=6, detune=26, width=1, noise=0.06, cutoff=1500, resonance=2, vibrato=0.3, vibrato_rate=4.6,
              attack=0.7, sustain=0.9, release=1.8, volume_db=-12),
        patch("Swell Strings", reverb(0.8, 0.3), osc1="saw", osc2="saw", osc_mix=0.5, osc2_pitch=-12, voices=5,
              detune=12, width=0.8, cutoff=2800, vibrato=0.1, attack=0.35, sustain=0.9, release=0.7, volume_db=-14),
        patch("Glass Pad", chorus(0.4, 0.4), reverb(1.5, 0.4), osc1="sine", osc2="triangle", osc_mix=0.4, osc2_pitch=12,
              voices=4, detune=10, width=1, fm=0.9, fm_ratio=3, fm_decay=2.5, cutoff=6000, attack=0.6, sustain=0.8,
              release=2, volume_db=-11),
        patch("Low Drone", reverb(1.6, 0.35), osc1="saw", osc2="sine", osc_mix=0.5, osc2_pitch=-12, voices=5, detune=16,
              width=0.9, sub=0.7, cutoff=380, resonance=1.6, attack=1.6, sustain=1, release=2.6, volume_db=-11),
        patch("Analog Sweep", chorus(0.3, 0.2), reverb(1, 0.3), osc1="saw", osc2="square", osc_mix=0.4, voices=5,
              detune=15, width=1, cutoff=420, resonance=3, env_amount=3.2, filter_decay=2.8, attack=0.5, decay=3,
              sustain=0.7, release=1.5, volume_db=-14),
    ],
    "Pluck": [
        patch("Soft Pluck", delay(0.25, 0.2), osc1="triangle", osc2="saw", osc_mix=0.3, voices=2, detune=6,
              cutoff=700, env_amount=3, filter_decay=0.12, decay=0.35, sustain=0, release=0.25, volume_db=-7),
        patch("Dungeon Harp", reverb(1.1, 0.35), osc1="triangle", osc2="sine", osc_mix=0.35, osc2_pitch=12, voices=2,
              detune=5, fm=0.8, fm_ratio=2, fm_decay=0.08, cutoff=4200, decay=1.3, sustain=0, release=0.9),
        patch("Metal Pick", osc1="square", osc_mix=0, voices=1, fm=4.5, fm_ratio=5.3, fm_decay=0.12, cutoff=5200,
              decay=0.25, sustain=0, release=0.12, volume_db=-13),
        patch("Nylon Guitar", reverb(0.4, 0.18), osc1="triangle", osc2="saw", osc_mix=0.2, voices=1, cutoff=1900,
              env_amount=1.8, filter_decay=0.07, attack=0.001, decay=1.1, sustain=0, release=0.2, volume_db=-6),
        patch("Koto", reverb(0.6, 0.22), osc1="saw", osc2="triangle", osc_mix=0.5, voices=1, fm=0.6, fm_ratio=3,
              fm_decay=0.03, cutoff=2600, env_amount=2.4, filter_decay=0.05, attack=0.001, decay=0.9, sustain=0,
              release=0.35, volume_db=-7),
        patch("Trance Pluck", delay(0.375, 0.3), reverb(0.7, 0.22), osc1="saw", osc2="saw", osc_mix=0.5, osc2_pitch=12,
              voices=6, detune=14, width=0.9, cutoff=600, env_amount=3.6, filter_decay=0.14, decay=0.3, sustain=0,
              release=0.2, volume_db=-4),
    ],
    "Game FX": [
        patch("UI Blip", osc1="sine", osc_mix=0, voices=1, fm=1.2, fm_ratio=2, fm_decay=0.03, attack=0.001,
              decay=0.09, sustain=0, release=0.04, volume_db=-6),
        patch("Alarm", osc1="square", osc_mix=0, voices=1, cutoff=2600, resonance=3, vibrato=1, vibrato_rate=6,
              sustain=1, release=0.05, volume_db=-14),
        patch("Reactor Hum", osc1="saw", osc2="square", osc_mix=0.5, osc2_pitch=-12, voices=3, detune=9, sub=0.8,
              cutoff=260, resonance=2.2, vibrato=0.06, vibrato_rate=0.7, attack=0.6, sustain=1, release=0.8),
        patch("Wind Texture", reverb(1.2, 0.3), osc1="noise", osc_mix=0, voices=2, cutoff=700, resonance=5,
              vibrato=0, attack=1.2, sustain=1, release=1.5),
    ],
    "Drum Kit": [
        patch("808 Kit", kind="drums", kit="808", volume_db=-4),
        patch("Studio Kit", reverb(0.12, 0.12), kind="drums", kit="studio", kit_decay=0.9, volume_db=-4),
        patch("Industrial Kit", kind="drums", kit="industrial", volume_db=-6),
        patch("Boss Fight Kit", reverb(0.7, 0.28), kind="drums", kit="studio", tune=-5, kit_decay=1.7, volume_db=-4),
        patch("Tight Kit", kind="drums", kit="studio", tune=2, kit_decay=0.45, volume_db=-3),
        patch("Lo-Fi Kit", Effect(kind="bitcrusher", amount=0.35, mix=0.6), kind="drums", kit="808", tune=-2,
              kit_decay=0.7, volume_db=-5),
    ],
}


class Patch(Model):
    """A user patch: the instrument with the insert effects of its channel strip."""

    instrument: Instrument
    effects: list[Effect] = Field(default_factory=list, max_length=8)
