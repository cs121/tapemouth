"""The second half of the factory patches. audio/patches.py builds the entries and joins both parts.

Each line is (name, effects, modulations, values). The volumes were set by measurement so that patches of one kind are equally loud."""

from models.processing import Effect


def space(style="hall", time=0.5, mix=0.2, **values):
    return Effect(kind="reverb", style=style, time=time, mix=mix, **{"size": 0.55, "motion": 0.3, "low_cut": 140} | values)


def echo(left="1/8D", right="1/4", mix=0.18, amount=0.35, style="tape", **values):
    return Effect(kind="stereo_delay", style=style, sync=left, sync_right=right, amount=amount, mix=mix,
                  **{"low_cut": 200, "high_cut": 6000, "motion": 0.15 if style != "digital" else 0} | values)


def wide(mix=0.35, rate=0.5):
    return Effect(kind="chorus", rate=rate, amount=0.4, mix=mix)


def swirl(mix=0.5, rate=0.3):
    return Effect(kind="phaser", style="vintage", rate=rate, frequency=900, mix=mix)


def rotor(speed, drive, depth=0.75):
    return Effect(kind="rotary", motion=speed, drive=drive, amount=depth, mix=1)


def cabinet(style="crunch", drive=0.35, mix=1.0, level=0.0):
    return Effect(kind="amp", style=style, amount=drive, mix=mix, makeup_db=level)


OPEN = ("wheel", "cutoff", 0.35)
VIBRATO = ("lfo 1", "pitch", 0.18)
SAW = dict(osc1="saw", osc2="saw", osc_mix=0.5)
STRUCK = dict(osc1="body", osc_mix=0, voices=1, attack=0.001, sustain=0)
PLUCKED = dict(osc1="string", osc_mix=0, voices=1, attack=0.001, sustain=0)


def table(name, shape=0.3, **values):
    return dict(osc1="wavetable", table1=name, shape1=shape, osc_mix=0) | values


BANK = {
    "Bass": [
        ("Round Finger Bass", [], [], PLUCKED | dict(osc2="sine", osc_mix=0.45, shape1=0.12, warp1=0.3, cutoff=1500, decay=3, release=0.09, volume_db=-3.7)),
        ("Picked Bass", [], [("velocity", "shape 1", 0.25)], PLUCKED | dict(osc2="triangle", osc_mix=0.2, shape1=0.6, warp1=0.2, cutoff=3800, decay=3, release=0.08, volume_db=-2.3)),
        ("Muted Bass", [], [], PLUCKED | dict(osc2="sine", osc_mix=0.4, shape1=0.25, warp1=0.8, cutoff=1300, decay=0.5, release=0.06, volume_db=2.5)),
        ("Slap Machine", [], [("velocity", "shape 1", 0.4)], PLUCKED | dict(shape1=0.75, warp1=0.25, filter1="low 12", cutoff=5200, env_amount=1.5, filter_decay=0.05, decay=1.8, release=0.05, drive=0.15, volume_db=-7.4)),
        ("Synthwave Bass", [], [OPEN, ("velocity", "cutoff", 0.22)], SAW | dict(osc2_pitch=-12, voices=2, detune=9, filter1="low 24", cutoff=520, resonance=1.4, env_amount=2.2, filter_decay=0.18, decay=0.3, sustain=0.6, release=0.08, volume_db=-1.4)),
        ("Rubber Bass", [], [("velocity", "cutoff", 0.25), ("velocity", "resonance", 0.12)], dict(osc1="square", osc2="sine", osc_mix=0.4, voices=1, filter1="low 24", cutoff=260, resonance=3, env_amount=2.6, filter_decay=0.1, decay=0.4, sustain=0.4, release=0.1, mode="mono", volume_db=-1.8)),
        ("House Organ Bass", [], [("velocity", "cutoff", 0.18)], table("Organ", 0.15, osc2="sine", osc_mix=0.4, voices=1, cutoff=2200, attack=0.002, decay=0.35, sustain=0.35, release=0.06, volume_db=-2.5)),
        ("Dub Weight", [], [OPEN], dict(osc1="sine", osc2="triangle", osc_mix=0.25, voices=1, sub=0.6, cutoff=420, attack=0.008, sustain=1, release=0.14, mode="legato", glide=0.05, volume_db=-7.6)),
        ("Neuro Tear", [], [("lfo 1", "shape 1", 0.5), ("lfo 1", "cutoff", 0.18), ("lfo 2", "warp 1", 0.4), ("wheel", "warp 1", 0.35)], table("Digital Dust", 0.5, warp_mode1="sync", warp1=0.3, osc2="saw", osc_mix=0.3, osc2_pitch=-12, voices=3, detune=14, filter1="low 24", cutoff=1700, resonance=2, sub=0.5, sustain=1, release=0.06, drive=0.45, lfo1_sync="1/3", lfo2_rate=0.7, mode="mono", volume_db=-7.8)),
        ("Hollow Bass", [], [OPEN, ("velocity", "shape 1", 0.2)], table("Hollow", 0.4, voices=1, sub=0.5, cutoff=1500, env_amount=1, filter_decay=0.3, sustain=0.8, release=0.12, mode="legato", glide=0.04, volume_db=-5.3)),
        ("Metal Bass", [cabinet("bass", 0.45, level=-1.7)], [], PLUCKED | dict(osc2="saw", osc_mix=0.25, osc2_pitch=0, shape1=0.85, warp1=0.1, cutoff=6000, decay=4, sustain=0.2, release=0.07)),
        ("Trap Glide 808", [], [("envelope 2", "pitch", 0.6)], dict(osc1="sine", osc_mix=0, voices=1, cutoff=3000, drive=0.35, attack=0.001, decay=3.4, sustain=0.1, release=0.35, filter_decay=0.03, mode="legato", glide=0.14, volume_db=-8.5)),
        ("Sequencer Bass", [echo("1/8D", "1/8D", 0.08)], [("velocity", "cutoff", 0.28), OPEN], dict(osc1="square", osc2="saw", osc_mix=0.5, voices=1, filter1="low 24", cutoff=480, resonance=2.4, env_amount=2.4, filter_decay=0.12, decay=0.2, sustain=0.15, release=0.06, volume_db=-1.9)),
        ("Pulse Width Bass", [], [("lfo 1", "shape 1", 0.3), OPEN], table("Pulse Width", 0.45, osc2="sine", osc_mix=0.3, voices=1, filter1="low 24", cutoff=900, env_amount=1.2, filter_decay=0.25, sustain=0.75, release=0.1, lfo1_rate=0.4, volume_db=-4.2)),
    ],
    "Keys": [
        ("Tine Piano", [Effect(kind="tremolo", rate=4.5, amount=0.35, mix=0.6), space("room", 0.22, 0.14)], [("velocity", "shape 1", 0.6), ("envelope 2", "shape 1", 0.28), ("velocity", "fm", 0.14)], table("Electric Piano", 0.18, osc2="body", shape2=0.75, warp2=0.42, osc2_pitch=12, osc_mix=0.14, voices=1, fm=0.65, fm_ratio=1, fm_decay=0.55, cutoff=5600, filter_decay=0.4, attack=0.001, decay=3.4, sustain=0, release=0.26, volume_db=-3.0)),
        ("Reed Piano", [cabinet("clean", 0.35, 0.6, level=-1.6), space("room", 0.22, 0.12)], [("velocity", "shape 1", 0.52), ("velocity", "drive", 0.32)], table("Electric Piano", 0.36, osc2="square", osc_mix=0.1, voices=1, fm=0.35, fm_ratio=2, fm_decay=0.22, cutoff=3600, velocity_track=2.4, attack=0.001, decay=2.4, sustain=0.05, release=0.14, drive=0.12)),
        ("Phase Piano", [swirl(0.55, 0.35), space("plate", 0.35, 0.16)], [("velocity", "shape 1", 0.55), ("envelope 2", "shape 1", 0.24), ("velocity", "fm", 0.1)], table("Electric Piano", 0.24, osc2="sine", osc2_pitch=12, osc_mix=0.18, voices=2, detune=4, fm=0.7, fm_ratio=1, fm_decay=0.5, cutoff=6200, filter_decay=0.45, attack=0.002, decay=3, sustain=0.05, release=0.3, volume_db=-1.0)),
        ("Glass FM Piano", [wide(0.4), space("hall", 0.5, 0.2)], [("velocity", "fm", 0.3), ("random", "pan", 0.16)], dict(osc1="sine", osc2="sine", osc2_pitch=12, osc_mix=0.15, voices=2, detune=6, fm=2.1, fm_ratio=7, fm_decay=0.25, cutoff=11000, attack=0.001, decay=3, sustain=0.08, release=0.4, volume_db=-11.3)),
        ("Drawbar Jazz", [rotor(0.0, 0.2), space("room", 0.25, 0.12)], [("wheel", "shape 1", 0.6)], table("drawn:fff0000000000000" + "0" * 16 + "-ffed0c0b000a0009" + "0" * 16, 0.0, voices=1, cutoff=6500, velocity_track=0, attack=0.004, sustain=1, release=0.04, volume_db=-13.8)),
        ("Rock Organ", [cabinet("crunch", 0.4, level=-15.7), rotor(1.0, 0.4)], [("wheel", "shape 1", 0.5)], table("Organ", 0.8, voices=1, cutoff=9000, velocity_track=0, attack=0.003, sustain=1, release=0.04)),
        ("Gospel Organ", [rotor(1.0, 0.25), space("chamber", 0.5, 0.16)], [("wheel", "shape 1", 1)], table("drawn:fffb0c080b0a0008" + "0" * 16 + "-ffff0f0d0e0f000e" + "0" * 16, 0.4, voices=1, cutoff=9000, velocity_track=0, attack=0.003, sustain=1, release=0.05, volume_db=-14.3)),
        ("Slow Rotor Organ", [rotor(0.0, 0.1), space("hall", 0.6, 0.18)], [("wheel", "shape 1", 0.7)], table("drawn:ff80000000000000" + "0" * 16 + "-ffe80b0600000000" + "0" * 16, 0.2, voices=1, cutoff=5000, velocity_track=0, attack=0.006, sustain=1, release=0.08, volume_db=-12.3)),
        ("Cathedral Organ", [space("hall", 1.3, 0.35)], [], table("Organ", 0.95, osc2="square", osc2_pitch=-12, osc_mix=0.3, voices=3, detune=4, width=0.8, cutoff=7000, velocity_track=0, attack=0.05, sustain=1, release=0.25, volume_db=-10.4)),
        ("House Piano", [Effect(kind="compressor", threshold=-20, ratio=4, attack_ms=12, release_ms=90, makeup_db=3, mix=1), space("room", 0.2, 0.15)], [("velocity", "shape 1", 0.32), ("velocity", "cutoff", 0.18)], dict(osc1="string", osc2="wavetable", table2="Bright Stack", shape1=0.8, shape2=0.3, osc_mix=0.35, voices=2, detune=6, cutoff=9000, env_amount=0.8, filter_decay=0.3, attack=0.001, decay=1.4, sustain=0, release=0.15, volume_db=-5.8)),
        ("Felt Keys", [space("room", 0.38, 0.22)], [("velocity", "shape 1", 0.32)], table("Electric Piano", 0.08, osc2="string", shape2=0.12, warp2=0.38, osc_mix=0.22, voices=1, cutoff=1650, velocity_track=2.4, attack=0.004, decay=3.5, sustain=0, release=0.35, volume_db=-7.3)),
        ("Toy Piano", [space("room", 0.2, 0.18)], [("random", "pitch", 0.05), ("velocity", "shape 1", 0.25), ("random", "pan", 0.2)], STRUCK | dict(osc2="triangle", osc_mix=0.25, shape1=0.45, warp1=0.35, cutoff=9000, decay=1.1, release=0.25, volume_db=-4.5)),
        ("Celeste Synth", [space("hall", 0.6, 0.25)], [("velocity", "shape 1", 0.26), ("random", "pan", 0.2)], STRUCK | dict(osc2="sine", osc2_pitch=12, osc_mix=0.3, shape1=0.55, warp1=0.2, cutoff=10000, decay=2.2, release=0.8, volume_db=-7.6)),
        ("Harpsi Wire", [space("chamber", 0.3, 0.15)], [("random", "pan", 0.14)], PLUCKED | dict(osc2="string", osc2_pitch=12, osc_mix=0.35, shape1=0.95, shape2=0.95, warp1=0.15, cutoff=14000, velocity_track=0.2, decay=2.4, release=0.08, volume_db=-8.1)),
        ("Funk Clav", [Effect(kind="auto_filter", frequency=500, motion=0.7, attack_ms=4, release_ms=120, mix=0.7)], [("velocity", "shape 1", 0.34), ("velocity", "cutoff", 0.2)], PLUCKED | dict(osc2="square", osc_mix=0.25, shape1=0.85, warp1=0.4, cutoff=5200, decay=1.0, release=0.04, volume_db=-2.5)),
        ("Lo-Fi Keys", [Effect(kind="bitcrusher", amount=0.22, mix=0.4), Effect(kind="filtered_delay", time=0.02, amount=0, frequency=2500, mix=0.2)], [("lfo 1", "pitch", 0.06), ("velocity", "shape 1", 0.4)], table("Electric Piano", 0.22, osc2="triangle", osc_mix=0.25, voices=2, detune=9, fm=0.35, fm_ratio=1, fm_decay=0.4, cutoff=2100, attack=0.004, decay=2, sustain=0.1, release=0.3, lfo1_rate=0.6, volume_db=-2.5)),
    ],
    "Guitar": [
        ("Synth Clean Electric", [cabinet("clean", 0.3, level=-6.1), space("plate", 0.35, 0.14)], [("velocity", "shape 1", 0.2)], PLUCKED | dict(osc2="string", osc_mix=0.35, detune=5, shape1=0.55, shape2=0.7, warp1=0.1, cutoff=7000, decay=5, release=0.12)),
        ("Synth Crunch Guitar", [cabinet("crunch", 0.55, level=-13.3), space("room", 0.2, 0.1)], [], PLUCKED | dict(osc2="string", osc_mix=0.4, detune=6, shape1=0.75, shape2=0.6, cutoff=9000, decay=7, sustain=0.2, release=0.08)),
        ("Synth Lead Guitar", [cabinet("lead", 0.65, level=-12.2), echo("1/8D", "1/4", 0.18), space("plate", 0.4, 0.14)], [("lfo 1", "pitch", 0.14)], PLUCKED | dict(osc2="saw", osc_mix=0.2, shape1=0.7, cutoff=8000, decay=9, sustain=0.5, release=0.1, lfo1_rate=5.2, lfo1_fade=0.6, mode="legato", glide=0.03)),
        ("Synth Palm Mute", [cabinet("lead", 0.5, level=-9.9)], [], PLUCKED | dict(shape1=0.5, warp1=0.75, cutoff=4200, decay=0.4, release=0.05)),
        ("Synth Twelve String", [wide(0.3), space("room", 0.3, 0.16)], [], PLUCKED | dict(osc2="string", osc2_pitch=12, osc_mix=0.4, detune=9, voices=2, shape1=0.8, shape2=0.9, cutoff=13000, decay=6, release=0.2, volume_db=-7.0)),
        ("Synth Slide Guitar", [cabinet("clean", 0.45, level=-3.6), echo("1/4", "1/4", 0.15)], [("lfo 1", "pitch", 0.2)], PLUCKED | dict(osc2="triangle", osc_mix=0.25, shape1=0.6, cutoff=5000, decay=8, sustain=0.3, release=0.15, lfo1_rate=4.6, lfo1_fade=0.5, mode="legato", glide=0.12)),
        ("Synth Ukulele", [space("room", 0.2, 0.15)], [], PLUCKED | dict(shape1=0.3, warp1=0.4, cutoff=5500, velocity_track=2, decay=1.3, release=0.1, volume_db=-8.3)),
        ("Synth Banjo", [space("room", 0.15, 0.1)], [], PLUCKED | dict(osc2="body", shape2=0.1, warp2=0.8, osc_mix=0.15, shape1=0.95, warp1=0.45, cutoff=12000, filter2="high", cutoff2=200, decay=0.9, release=0.08, volume_db=-6.3)),
    ],
    "Strings": [
        ("Synth Ensemble", [wide(0.3, 0.4), space("hall", 0.72, 0.26)], [VIBRATO, OPEN, ("velocity", "shape 1", 0.28), ("envelope 2", "noise", 0.14)], table("Bowed String", 0.42, osc2="saw", osc_mix=0.25, voices=7, detune=14, width=0.92, cutoff=3600, filter2="high", cutoff2=135, filter_decay=0.14, attack=0.22, sustain=0.95, release=0.62, lfo1_rate=5.4, lfo1_fade=0.7, volume_db=-3.5)),
        ("Synth Spiccato", [space("hall", 0.5, 0.24)], [("velocity", "shape 1", 0.3), ("envelope 2", "noise", 0.2)], table("Bowed String", 0.58, osc2="saw", osc_mix=0.2, voices=5, detune=12, width=0.82, cutoff=2800, env_amount=1.4, filter_decay=0.1, filter2="high", cutoff2=120, noise=0.03, attack=0.008, decay=0.2, sustain=0, release=0.12, volume_db=2.0)),
        ("Synth Pizzicato", [space("hall", 0.5, 0.22)], [("velocity", "shape 1", 0.3), ("random", "pan", 0.22)], PLUCKED | dict(osc2="string", osc_mix=0.45, detune=10, voices=2, shape1=0.2, shape2=0.3, warp1=0.55, warp2=0.6, cutoff=3800, decay=0.72, release=0.2, volume_db=0.0)),
        ("Synth Solo Violin", [space("hall", 0.6, 0.22)], [("lfo 1", "pitch", 0.22), ("lfo 1", "volume", 0.08), ("velocity", "shape 1", 0.32), ("envelope 2", "noise", 0.18)], table("Bowed String", 0.52, osc2="saw", osc_mix=0.18, voices=1, cutoff=5600, filter2="high", cutoff2=190, filter_decay=0.1, noise=0.02, attack=0.085, sustain=0.95, release=0.18, lfo1_rate=5.8, lfo1_fade=0.45, mode="legato", glide=0.04, volume_db=-6.2)),
        ("Synth Solo Cello", [space("hall", 0.62, 0.22)], [("lfo 1", "pitch", 0.18), ("velocity", "shape 1", 0.3), ("envelope 2", "noise", 0.18)], table("Bowed String", 0.34, osc2="saw", osc_mix=0.2, voices=1, cutoff=2600, filter2="high", cutoff2=80, filter_decay=0.12, noise=0.02, attack=0.095, sustain=0.95, release=0.22, lfo1_rate=5.1, lfo1_fade=0.5, mode="legato", glide=0.05, volume_db=-6.0)),
        ("Synth Tremolo Strings", [space("hall", 0.8, 0.26)], [("lfo 1", "volume", 0.55), ("lfo 2", "pitch", 0.05), ("velocity", "shape 1", 0.22)], table("Bowed String", 0.48, osc2="saw", osc_mix=0.28, voices=6, detune=16, width=0.9, cutoff=3200, filter2="high", cutoff2=120, attack=0.12, sustain=1, release=0.5, lfo1_shape="triangle", lfo1_rate=9.5, lfo2_shape="random", lfo2_rate=11, volume_db=-6.5)),
        ("Tape Strings", [Effect(kind="saturation", amount=0.3, oversample=4, mix=1), space("room", 0.35, 0.15)], [("lfo 1", "pitch", 0.07), ("lfo 2", "volume", 0.08)], table("Bowed String", 0.3, osc2="saw", osc_mix=0.25, voices=3, detune=11, cutoff=2200, filter2="high", cutoff2=240, attack=0.07, sustain=0.95, release=0.25, lfo1_shape="random", lfo1_rate=3.2, lfo2_rate=0.9, volume_db=-14.0)),
        ("Disco Strings", [swirl(0.35, 0.2), space("plate", 0.45, 0.2)], [("velocity", "shape 1", 0.25)], table("Bowed String", 0.65, osc2="saw", osc2_pitch=12, osc_mix=0.32, voices=5, detune=13, width=0.9, cutoff=5600, filter2="high", cutoff2=260, attack=0.06, sustain=0.9, release=0.3, volume_db=-4.0)),
    ],
    "Winds & Brass": [
        ("Synth Flute", [space("hall", 0.6, 0.22)], [("lfo 1", "pitch", 0.12), ("lfo 1", "volume", 0.06), ("envelope 2", "noise", 0.38), ("velocity", "cutoff", 0.22)], dict(osc1="triangle", osc2="sine", osc2_pitch=12, osc_mix=0.25, voices=1, noise=0.07, cutoff=3900, attack=0.05, sustain=0.95, release=0.14, filter_decay=0.08, lfo1_rate=5, lfo1_fade=0.5, mode="legato", glide=0.02, volume_db=-5.6)),
        ("Synth Clarinet", [space("hall", 0.5, 0.18)], [("lfo 1", "pitch", 0.06), ("velocity", "shape 1", 0.22), ("envelope 2", "noise", 0.12)], table("Woodwind Reed", 0.1, osc2="sine", osc_mix=0.15, voices=1, cutoff=2800, noise=0.02, filter_decay=0.08, attack=0.032, sustain=0.95, release=0.1, lfo1_rate=4.8, lfo1_fade=0.7, mode="legato", glide=0.02, volume_db=-8.0)),
        ("Synth Oboe", [space("hall", 0.5, 0.18)], [("lfo 1", "pitch", 0.11), ("velocity", "shape 1", 0.18)], table("Woodwind Reed", 0.88, voices=1, filter1="band", cutoff=1650, resonance=0.75, filter2="low 12", cutoff2=6200, attack=0.038, sustain=0.95, release=0.1, lfo1_rate=5.3, lfo1_fade=0.5, mode="legato", glide=0.02, volume_db=-4.8)),
        ("Synth Saxophone", [space("plate", 0.4, 0.16)], [("lfo 1", "pitch", 0.16), ("velocity", "shape 1", 0.28), ("velocity", "drive", 0.28), ("envelope 2", "pitch", -0.1)], table("Woodwind Reed", 0.65, osc2="saw", osc_mix=0.22, voices=1, cutoff=2900, noise=0.04, drive=0.22, attack=0.028, sustain=0.9, release=0.12, filter_decay=0.06, lfo1_rate=5.2, lfo1_fade=0.45, mode="legato", glide=0.03, volume_db=-8.2)),
        ("Synth Trumpet", [space("hall", 0.5, 0.18)], [("velocity", "shape 1", 0.32), ("envelope 2", "shape 1", 0.55), ("velocity", "cutoff", 0.22), ("envelope 2", "pitch", -0.06), ("lfo 1", "pitch", 0.12)], table("Brass Bell", 0.32, osc2="saw", osc_mix=0.18, voices=1, filter1="low 24", cutoff=1600, env_amount=1.6, filter_attack=0.025, filter_decay=0.24, filter_sustain=0.6, attack=0.018, sustain=0.95, release=0.1, lfo1_rate=5.4, lfo1_fade=0.6, mode="legato", glide=0.02, volume_db=-8.0)),
        ("Synth French Horns", [space("hall", 0.8, 0.28)], [("velocity", "shape 1", 0.3), ("envelope 2", "shape 1", 0.48), ("velocity", "cutoff", 0.2)], table("Brass Bell", 0.2, osc2="saw", osc_mix=0.22, voices=3, detune=7, filter1="low 24", cutoff=780, env_amount=1.4, filter_attack=0.085, filter_decay=0.5, filter_sustain=0.6, attack=0.068, sustain=0.95, release=0.3, volume_db=-4.2)),
        ("Synth Low Brass", [space("hall", 0.9, 0.28)], [("velocity", "shape 1", 0.32), ("envelope 2", "shape 1", 0.55), ("velocity", "cutoff", 0.25)], table("Brass Bell", 0.25, osc2="saw", osc2_pitch=-12, osc_mix=0.28, voices=4, detune=9, filter1="low 24", cutoff=520, env_amount=2.3, filter_attack=0.05, filter_decay=0.6, filter_sustain=0.5, attack=0.03, sustain=0.95, release=0.25, drive=0.22, volume_db=-6.7)),
        ("Synth Horn Section", [space("plate", 0.35, 0.16)], [("velocity", "shape 1", 0.3), ("envelope 2", "shape 1", 0.52), ("velocity", "cutoff", 0.2), ("envelope 2", "pitch", -0.08)], table("Brass Bell", 0.35, osc2="saw", osc_mix=0.26, voices=5, detune=11, width=0.72, filter1="low 24", cutoff=1400, env_amount=1.8, filter_attack=0.015, filter_decay=0.18, filter_sustain=0.5, attack=0.012, decay=0.4, sustain=0.75, release=0.1, volume_db=-4.6)),
        ("Synth Pan Flute", [space("hall", 0.7, 0.28)], [("envelope 2", "noise", 0.58), ("velocity", "cutoff", 0.2), ("lfo 1", "pitch", 0.09)], dict(osc1="sine", osc2="triangle", osc_mix=0.3, voices=1, noise=0.12, cutoff=2700, attack=0.03, decay=0.6, sustain=0.75, release=0.16, filter_decay=0.12, lfo1_rate=4.9, lfo1_fade=0.4, volume_db=-5.2)),
        ("Synth Harmonica", [cabinet("clean", 0.35, 0.5, level=2.7), space("room", 0.25, 0.14)], [("lfo 1", "volume", 0.15), ("lfo 1", "pitch", 0.08), ("velocity", "shape 1", 0.22)], table("Woodwind Reed", 0.78, osc2="saw", osc_mix=0.25, voices=2, detune=7, filter1="band", cutoff=1800, resonance=0.6, attack=0.028, sustain=0.95, release=0.08, lfo1_rate=5.6, lfo1_fade=0.3)),
    ],
    "Mallets": [
        ("Synth Vibraphone", [Effect(kind="tremolo", rate=5, amount=0.4, mix=0.7), space("plate", 0.5, 0.2)], [("velocity", "shape 1", 0.28), ("random", "pan", 0.2)], STRUCK | dict(osc2="sine", osc_mix=0.4, shape1=0.5, warp1=0.05, cutoff=6200, decay=4, release=0.9, volume_db=-7.8)),
        ("Synth Xylophone", [space("room", 0.2, 0.16)], [("velocity", "shape 1", 0.3), ("random", "pan", 0.24)], STRUCK | dict(shape1=0.08, warp1=0.55, cutoff=11000, decay=0.45, release=0.15, volume_db=-5.6)),
        ("Synth Kalimba", [space("room", 0.3, 0.2)], [("velocity", "shape 1", 0.3), ("random", "pan", 0.22)], STRUCK | dict(osc2="string", osc_mix=0.35, shape1=0.22, shape2=0.15, warp1=0.35, cutoff=5200, decay=1.5, release=0.4, volume_db=-7.6)),
        ("Synth Glockenspiel", [space("hall", 0.6, 0.22)], [("velocity", "shape 1", 0.22), ("random", "pan", 0.24)], STRUCK | dict(osc2="sine", osc2_pitch=24, osc_mix=0.15, shape1=0.72, warp1=0.15, cutoff=15000, decay=2.6, release=1.2, volume_db=-8.5)),
        ("Tubular Church", [space("hall", 1.4, 0.35)], [("velocity", "shape 1", 0.25), ("random", "pan", 0.18)], STRUCK | dict(osc2="body", osc2_pitch=-12, osc_mix=0.4, shape1=0.68, shape2=0.6, warp1=0.02, cutoff=7000, decay=8, release=3, volume_db=-7.8)),
        ("Gamelan", [space("chamber", 0.6, 0.22)], [("random", "pitch", 0.04), ("velocity", "shape 1", 0.28), ("random", "pan", 0.28)], STRUCK | dict(osc2="wavetable", table2="Metal", osc_mix=0.2, shape1=0.85, shape2=0.4, warp1=0.1, detune=14, voices=2, cutoff=8000, decay=4, release=1.5, volume_db=-9.9)),
        ("Steel Drum", [wide(0.25), space("room", 0.3, 0.16)], [("envelope 2", "pitch", 0.1), ("velocity", "shape 1", 0.34), ("random", "pan", 0.2)], STRUCK | dict(osc2="sine", osc2_pitch=12, osc_mix=0.45, shape1=0.42, warp1=0.3, fm=0.8, fm_ratio=2, fm_decay=0.15, cutoff=6500, filter_decay=0.04, decay=1.3, release=0.3, volume_db=-4.8)),
        ("Wood Blocks", [space("room", 0.2, 0.18)], [("velocity", "shape 1", 0.32), ("random", "pan", 0.28)], STRUCK | dict(shape1=0, warp1=0.85, cutoff=6000, decay=0.25, release=0.08, volume_db=-1.6)),
    ],
    "Lead": [
        ("Mono Saw", [echo("1/8D", "1/4", 0.14)], [OPEN, ("lfo 1", "pitch", 0.12), ("velocity", "cutoff", 0.18)], dict(osc1="saw", osc_mix=0, voices=1, filter1="low 24", cutoff=3400, resonance=1.8, env_amount=1, sustain=0.9, release=0.1, drive=0.15, lfo1_rate=5.3, lfo1_fade=0.4, mode="legato", glide=0.06, volume_db=-9.6)),
        ("Portamento Solo", [echo("1/4", "1/8D", 0.2), space("plate", 0.4, 0.14)], [("lfo 1", "pitch", 0.16), OPEN], dict(osc1="square", osc2="saw", osc_mix=0.35, voices=1, filter1="low 24", cutoff=2300, resonance=2.2, env_amount=1.6, filter_decay=0.4, sustain=0.85, release=0.15, lfo1_rate=5.6, lfo1_fade=0.35, mode="legato", glide=0.13, volume_db=-7.9)),
        ("Festival Saws", [space("hall", 0.6, 0.2), echo("1/8D", "1/4", 0.12)], [OPEN, ("velocity", "cutoff", 0.15)], SAW | dict(osc2_pitch=-12, voices=7, detune=24, width=1, cutoff=12000, filter2="high", cutoff2=180, attack=0.004, sustain=0.95, release=0.22, volume_db=-3.5)),
        ("Hoover", [swirl(0.3, 0.25), space("plate", 0.4, 0.15)], [("envelope 2", "pitch", -0.35), ("lfo 1", "shape 1", 0.3), OPEN], table("Pulse Width", 0.5, osc2="saw", osc2_pitch=-12, osc_mix=0.5, voices=6, detune=30, width=0.9, cutoff=5200, filter2="high", cutoff2=120, sustain=1, release=0.25, filter_decay=0.12, lfo1_rate=2.2, mode="legato", glide=0.09, volume_db=-3.8)),
        ("Screaming Sync", [cabinet("lead", 0.4, 0.5, level=-13.5), echo("1/8D", "1/8D", 0.15)], [("lfo 1", "warp 1", 0.35), ("wheel", "warp 1", 0.6)], table("Basic Shapes", 0.67, warp_mode1="sync", warp1=0.4, voices=2, detune=6, cutoff=8000, sustain=0.95, release=0.12, lfo1_rate=0.35, mode="mono", glide=0.04)),
        ("Game Boy Pulse", [], [("lfo 1", "pitch", 0.1)], table("Pulse Width", 0.75, voices=1, cutoff=15000, attack=0.001, decay=0.2, sustain=0.65, release=0.03, lfo1_shape="square", lfo1_rate=7, lfo1_fade=0.4, volume_db=-5.6)),
        ("Chip Arp", [], [("lfo 1", "mix", 1)], dict(osc1="square", osc2="square", osc2_pitch=12, osc_mix=0.5, detune=0, voices=1, cutoff=14000, attack=0.001, sustain=0.7, release=0.02, lfo1_shape="square", lfo1_sync="1/8", volume_db=-12.9)),
        ("Theremin", [space("hall", 0.8, 0.28)], [("lfo 1", "pitch", 0.3)], dict(osc1="sine", osc2="triangle", osc_mix=0.2, voices=1, cutoff=3500, attack=0.08, sustain=1, release=0.25, lfo1_rate=6, lfo1_fade=0.3, mode="legato", glide=0.18, volume_db=-7.0)),
        ("Dream Lead", [echo("1/4", "1/8D", 0.28, 0.45), space("hall", 0.9, 0.25)], [("lfo 1", "pitch", 0.08), OPEN], dict(osc1="triangle", osc2="sine", osc2_pitch=12, osc_mix=0.35, voices=2, detune=8, cutoff=4200, attack=0.03, sustain=0.85, release=0.4, lfo1_rate=4.8, lfo1_fade=0.5, volume_db=-2.4)),
        ("Talk Box", [cabinet("crunch", 0.3, 0.5, level=-11.2)], [("lfo 1", "shape 1", 0.35), ("wheel", "shape 1", 0.6)], table("Vowels", 0.4, osc2="saw", osc_mix=0.15, voices=1, cutoff=5200, drive=0.3, sustain=1, release=0.08, lfo1_sync="1/2", mode="legato", glide=0.07)),
        ("Distorted Lead", [cabinet("lead", 0.7, level=-13.5), echo("1/8D", "1/4", 0.14)], [("lfo 1", "pitch", 0.12), OPEN], SAW | dict(osc2_pitch=7, voices=2, detune=6, cutoff=5000, filter2="high", cutoff2=140, sustain=0.95, release=0.1, lfo1_rate=5.4, lfo1_fade=0.4, mode="mono", glide=0.05)),
        ("Laser Harp", [space("hall", 0.7, 0.25)], [("envelope 2", "warp 1", 0.6), ("velocity", "cutoff", 0.2)], table("Sync Sweep", 0.5, warp_mode1="sync", warp1=0.2, voices=3, detune=10, width=0.7, cutoff=9000, filter2="high", cutoff2=150, attack=0.002, decay=1.4, sustain=0.3, release=0.4, filter_decay=0.9, volume_db=-2.4)),
    ],
    "Pad": [
        ("Analog Dawn", [wide(0.35, 0.25), space("hall", 1.0, 0.3)], [("lfo 1", "cutoff", 0.08), OPEN], SAW | dict(osc2_pitch=-12, voices=5, detune=13, width=1, filter1="low 24", cutoff=1500, filter2="high", cutoff2=110, attack=1.2, sustain=0.95, release=2, lfo1_rate=0.12, volume_db=-9.6)),
        ("Soft Triangle Pad", [space("hall", 1.0, 0.3)], [("lfo 1", "volume", 0.05), OPEN], dict(osc1="triangle", osc2="sine", osc2_pitch=12, osc_mix=0.3, voices=4, detune=11, width=0.9, cutoff=2600, attack=0.7, sustain=1, release=1.8, lfo1_rate=0.3, volume_db=-14.3)),
        ("Bright Horizon", [wide(0.3), space("hall", 1.2, 0.32)], [("lfo 1", "shape 1", 0.25), OPEN], table("Bright Stack", 0.35, osc2="saw", osc_mix=0.35, voices=6, detune=16, width=1, cutoff=6500, filter2="high", cutoff2=200, attack=0.8, sustain=0.95, release=2, lfo1_rate=0.14, volume_db=-9.3)),
        ("Hollow Moon", [swirl(0.4, 0.08), space("hall", 1.3, 0.35)], [("lfo 1", "shape 1", 0.4), OPEN], table("Hollow", 0.45, osc2="triangle", osc_mix=0.35, osc2_pitch=-12, voices=4, detune=12, width=1, cutoff=2400, filter2="high", cutoff2=110, attack=1.1, sustain=1, release=2.4, lfo1_rate=0.1, volume_db=-8.6)),
        ("Boys Choir", [space("hall", 1.3, 0.34)], [("lfo 1", "pitch", 0.1), ("lfo 2", "shape 1", 0.15), ("wheel", "shape 1", 0.4)], table("Choir", 0.7, voices=5, detune=13, width=0.9, noise=0.02, cutoff=5200, filter2="high", cutoff2=220, attack=0.3, sustain=1, release=0.9, lfo1_rate=5, lfo1_fade=0.8, lfo2_rate=0.2, volume_db=-15.5)),
        ("Dark Choir", [space("hall", 1.6, 0.38)], [("lfo 2", "shape 1", 0.3), ("wheel", "shape 1", 0.45)], table("Choir", 0.15, osc2="saw", osc2_pitch=-12, osc_mix=0.25, voices=6, detune=18, width=1, cutoff=1500, filter2="high", cutoff2=120, attack=0.8, sustain=1, release=1.8, lfo2_rate=0.09, volume_db=-11.5)),
        ("Frozen Lake", [space("hall", 1.8, 0.42)], [("lfo 1", "shape 1", 0.5), ("random", "pan", 0.3), OPEN], table("Glass", 0.55, osc2="sine", osc2_pitch=12, osc_mix=0.3, voices=4, detune=9, width=1, cutoff=7000, filter2="high", cutoff2=260, attack=1.4, sustain=0.9, release=3, lfo1_rate=0.07, volume_db=-8.9)),
        ("Tape Memory", [Effect(kind="saturation", amount=0.35, oversample=4, mix=1), space("plate", 0.7, 0.25)], [("lfo 1", "pitch", 0.07), ("lfo 2", "cutoff", 0.06)], SAW | dict(voices=3, detune=18, cutoff=1100, noise=0.04, attack=0.5, sustain=0.95, release=1.2, lfo1_shape="random", lfo1_rate=1.6, lfo2_rate=0.17, volume_db=-23.0)),
        ("Pulse Pad", [space("hall", 0.9, 0.28)], [("lfo 1", "volume", 0.5), OPEN], SAW | dict(voices=5, detune=14, width=0.9, cutoff=2800, filter2="high", cutoff2=120, attack=0.06, sustain=1, release=0.9, lfo1_shape="triangle", lfo1_sync="1/2", volume_db=-14.7)),
        ("Sixteenth Shimmer", [echo("1/8D", "1/4", 0.2), space("hall", 1.0, 0.3)], [("lfo 1", "cutoff", 0.4), ("lfo 2", "pan", 0.3), ("wheel", "shape 1", 0.4)], table("Harmonic Sweep", 0.5, voices=4, detune=12, width=1, cutoff=1500, resonance=2, filter2="high", cutoff2=140, attack=0.15, sustain=1, release=1, lfo1_shape="random", lfo1_sync="1/4", lfo2_rate=0.3, volume_db=-13.8)),
        ("Space Station", [space("hall", 1.6, 0.36)], [("lfo 1", "warp 1", 0.4), ("lfo 2", "shape 1", 0.4), OPEN], table("Metal", 0.25, warp_mode1="bend", warp1=0.3, osc2="sine", osc2_pitch=-12, osc_mix=0.45, voices=4, detune=15, width=1, cutoff=1900, filter2="high", cutoff2=110, attack=1.5, sustain=1, release=2.6, lfo1_rate=0.08, lfo2_rate=0.05, volume_db=-11.8)),
        ("Movie Swell", [space("hall", 1.4, 0.34)], [OPEN], SAW | dict(osc2_pitch=-12, voices=7, detune=17, width=1, filter1="low 24", cutoff=280, env_amount=4.2, filter_attack=3.5, filter_decay=3, filter_sustain=0.6, filter2="high", cutoff2=110, attack=2.2, sustain=1, release=1.6, volume_db=-11.6)),
        ("Harmonium", [space("chamber", 0.4, 0.2)], [("lfo 1", "volume", 0.06), ("velocity", "cutoff", 0.16)], table("Woodwind Reed", 0.48, osc2="square", osc2_pitch=12, osc_mix=0.22, voices=3, detune=6, width=0.5, cutoff=2800, filter2="high", cutoff2=120, attack=0.12, sustain=1, release=0.2, lfo1_rate=4.2, volume_db=-9.0)),
    ],
    "Pluck": [
        ("Clean Pluck", [echo("1/8D", "1/4", 0.16), space("plate", 0.4, 0.16)], [("velocity", "cutoff", 0.24), ("random", "pan", 0.16)], dict(osc1="saw", osc2="square", osc_mix=0.3, voices=2, detune=7, filter1="low 24", cutoff=700, env_amount=3.4, filter_decay=0.13, attack=0.001, decay=0.4, sustain=0, release=0.2, volume_db=-2.1)),
        ("Marimba Pluck", [space("room", 0.3, 0.18)], [("velocity", "shape 1", 0.32), ("random", "pan", 0.22)], STRUCK | dict(osc2="triangle", osc_mix=0.45, shape1=0.05, warp1=0.45, cutoff=4200, decay=0.6, release=0.2, volume_db=-1.2)),
        ("Future Pluck", [space("hall", 0.5, 0.2)], [("envelope 2", "shape 1", 0.5), ("velocity", "cutoff", 0.22)], table("Bright Stack", 0.1, osc2="saw", osc_mix=0.4, voices=5, detune=17, width=0.9, cutoff=2200, env_amount=2.4, filter_decay=0.2, attack=0.001, decay=0.5, sustain=0, release=0.25, volume_db=-2.1)),
        ("Koto Dream", [echo("1/4", "1/8D", 0.22), space("hall", 0.9, 0.25)], [("envelope 2", "pitch", 0.15), ("velocity", "shape 1", 0.26), ("random", "pan", 0.2)], PLUCKED | dict(osc2="string", osc2_pitch=12, osc_mix=0.25, shape1=0.75, shape2=0.6, warp1=0.25, cutoff=7500, filter_decay=0.04, decay=2.6, release=0.6, volume_db=-5.3)),
        ("Sitar Wire", [space("chamber", 0.4, 0.18)], [("envelope 2", "warp 1", 0.4), ("envelope 2", "pitch", 0.12), ("velocity", "shape 1", 0.24)], PLUCKED | dict(osc2="wavetable", table2="Sync Sweep", shape2=0.4, osc_mix=0.25, shape1=1, warp1=0.02, cutoff=9000, filter2="high", cutoff2=160, filter_decay=0.08, decay=4, release=0.4, volume_db=-8.5)),
        ("Water Drops", [echo("1/8D", "1/4", 0.3, 0.5), space("hall", 1.0, 0.3)], [("envelope 2", "pitch", -0.5), ("random", "pan", 0.6)], dict(osc1="sine", osc_mix=0, voices=1, cutoff=8000, filter_decay=0.04, attack=0.001, decay=0.16, sustain=0, release=0.08, volume_db=2.4)),
        ("Sequence Pluck", [echo("1/8D", "1/8D", 0.14)], [("velocity", "cutoff", 0.35), OPEN], dict(osc1="square", osc2="saw", osc2_pitch=12, osc_mix=0.35, voices=1, filter1="low 24", cutoff=520, resonance=3, env_amount=3, filter_decay=0.09, attack=0.001, decay=0.22, sustain=0, release=0.08, volume_db=-3.9)),
        ("Harp Cloud", [space("hall", 1.4, 0.36)], [("random", "pan", 0.4), ("velocity", "shape 1", 0.26)], PLUCKED | dict(osc2="sine", osc2_pitch=12, osc_mix=0.25, shape1=0.4, warp1=0.02, cutoff=6500, decay=6, release=2, volume_db=-8.5)),
        ("Metal Drops", [space("plate", 0.6, 0.25)], [("random", "pitch", 0.03), ("velocity", "shape 1", 0.28), ("random", "pan", 0.3)], STRUCK | dict(osc2="wavetable", table2="Metal", shape2=0.6, osc_mix=0.25, shape1=0.8, warp1=0.3, cutoff=9500, decay=1.1, release=0.5, volume_db=-5.3)),
        ("Deep House Stab", [echo("1/8D", "1/4", 0.18), space("room", 0.3, 0.18)], [("velocity", "cutoff", 0.26), OPEN], SAW | dict(voices=4, detune=11, width=0.7, filter1="low 24", cutoff=900, resonance=1.6, env_amount=2, filter_decay=0.18, attack=0.002, decay=0.35, sustain=0.1, release=0.18, volume_db=-0.7)),
    ],
    "Game FX": [
        ("Coin", [], [("lfo 1", "pitch", 0.45)], dict(osc1="square", osc_mix=0, voices=1, cutoff=12000, attack=0.001, decay=0.4, sustain=0, release=0.1, lfo1_shape="saw", lfo1_rate=2.5, volume_db=-7.0)),
        ("Power Up", [], [("envelope 2", "pitch", -1), ("lfo 1", "pitch", 0.3)], dict(osc1="square", osc2="square", osc2_pitch=12, osc_mix=0.3, voices=1, cutoff=9000, filter_decay=0.6, attack=0.001, decay=0.9, sustain=0, release=0.1, lfo1_shape="square", lfo1_rate=14, volume_db=-7.0)),
        ("Magic Chime", [space("hall", 1.0, 0.35)], [("lfo 1", "pitch", 0.5), ("random", "pan", 0.5), ("velocity", "shape 1", 0.25)], STRUCK | dict(osc2="wavetable", table2="Glass", osc_mix=0.3, shape1=0.9, shape2=0.6, cutoff=14000, filter2="high", cutoff2=400, decay=2, release=1.2, lfo1_shape="random", lfo1_rate=9, volume_db=1.6)),
        ("Portal", [swirl(0.6, 0.15), space("hall", 1.4, 0.35)], [("lfo 1", "warp 1", 0.6), ("lfo 1", "cutoff", 0.3), ("lfo 2", "pan", 0.6), OPEN], table("Spectral", 0.4, warp_mode1="bend", warp1=0.4, osc2="noise", osc_mix=0.25, voices=5, detune=26, width=1, sub=0.4, cutoff=1200, resonance=3, attack=0.8, sustain=1, release=1.4, lfo1_rate=0.5, lfo2_rate=1.1, volume_db=-1.6)),
        ("Impact Boom", [space("hall", 1.2, 0.3)], [("envelope 2", "pitch", 1), ("envelope 2", "noise", 0.8), ("velocity", "drive", 0.25)], dict(osc1="sine", osc2="noise", osc_mix=0.12, voices=1, cutoff=1800, drive=0.4, filter_decay=0.09, attack=0.001, decay=1.8, sustain=0, release=0.8, volume_db=-6.8)),
        ("Servo Motor", [], [("lfo 1", "pitch", 0.25), ("envelope 2", "pitch", 0.4), OPEN], table("Pulse Width", 0.6, osc2="noise", osc_mix=0.15, voices=1, filter1="band", cutoff=1900, resonance=2, attack=0.02, sustain=1, release=0.12, filter_decay=0.25, lfo1_shape="triangle", lfo1_rate=22, volume_db=1.1)),
        ("Heartbeat", [], [("lfo 1", "volume", 0.95), ("envelope 2", "pitch", 0.3)], dict(osc1="sine", osc_mix=0, voices=1, sub=0.5, cutoff=300, drive=0.3, attack=0.005, sustain=1, release=0.2, lfo1_shape="saw", lfo1_rate=1.6, volume_db=-15.1)),
        ("Riser", [space("hall", 0.8, 0.25)], [("envelope 2", "pitch", 0.9), ("envelope 2", "cutoff", 0.8), OPEN], SAW | dict(osc2="noise", osc_mix=0.45, voices=5, detune=22, width=1, cutoff=700, resonance=2, filter2="high", cutoff2=110, attack=2.5, sustain=1, release=0.3, filter_attack=5, filter_sustain=1, volume_db=5.1)),
        ("Downlifter", [space("hall", 1.0, 0.3)], [("envelope 2", "pitch", 0.9), ("envelope 2", "cutoff", 0.7), OPEN], SAW | dict(osc2="noise", osc_mix=0.5, voices=4, detune=20, width=1, cutoff=600, filter2="high", cutoff2=90, attack=0.002, decay=5, sustain=0, release=0.5, filter_decay=4, volume_db=-4.8)),
        ("Swarm", [space("chamber", 0.7, 0.2)], [("lfo 1", "pitch", 0.3), ("lfo 2", "cutoff", 0.3), ("random", "pan", 0.4)], table("Digital Dust", 0.6, voices=7, detune=48, width=1, filter1="band", cutoff=1600, resonance=2.2, attack=0.3, sustain=1, release=0.6, lfo1_shape="random", lfo1_rate=17, lfo2_rate=0.8, volume_db=4.8)),
    ],
    "Drum Kit": [
        ("Trap Kit", [], [], dict(kind="drums", kit="808", tune=1, kit_decay=1.5, volume_db=-10.1)),
        ("Dance Kit", [Effect(kind="transient", punch=0.4, mix=1)], [], dict(kind="drums", kit="808", tune=3, kit_decay=0.6, volume_db=-10.9)),
        ("Rock Room Kit", [space("room", 0.35, 0.22, low_cut=80)], [], dict(kind="drums", kit="studio", tune=-1, kit_decay=1.2, volume_db=-6.3)),
        ("Pocket Kit", [Effect(kind="compressor", style="opto", threshold=-20, ratio=3, attack_ms=20, release_ms=90, makeup_db=2, mix=1)], [], dict(kind="drums", kit="studio", tune=1, kit_decay=0.55, volume_db=-6.3)),
        ("Crushed Kit", [Effect(kind="compressor", style="fet", threshold=-30, ratio=10, attack_ms=2, release_ms=60, makeup_db=6, mix=0.6), Effect(kind="distortion", amount=0.25, oversample=4, mix=0.3)], [], dict(kind="drums", kit="studio", kit_decay=0.8, volume_db=-11.0)),
        ("Factory Kit", [space("chamber", 0.6, 0.25)], [], dict(kind="drums", kit="industrial", tune=-3, kit_decay=1.4, volume_db=-8.5)),
        ("Radio Kit", [Effect(kind="highpass", frequency=420, mix=1), Effect(kind="lowpass", frequency=3600, mix=1), Effect(kind="bitcrusher", amount=0.25, mix=0.5)], [], dict(kind="drums", kit="studio", tune=2, kit_decay=0.6, volume_db=2.5)),
        ("Dub Kit", [echo("1/8D", "1/4", 0.14, 0.45), space("plate", 0.5, 0.14)], [], dict(kind="drums", kit="808", tune=-1, volume_db=-6.0)),
    ],
}
