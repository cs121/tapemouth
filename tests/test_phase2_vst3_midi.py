"""Phase 2 end-to-end tests: MIDI to insert FX, generic multi-out VST3 splitting, and MIDI channels 1-16."""

from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from audio.engine_plugins import register
from audio.engine_session import render_mix
from audio.midi_file import read_midi, write_midi
from models.arrangement import Arrangement, AudioTrack, DrumChannel, MidiClip
from models.preset import ExportSettings
from models.processing import Effect
from test_tracks_workspace import RATE, constant, desk, instrument_track, note

BEAT_BENDER = Path(__file__).parents[1] / "build" / "engine" / "VST3" / "Beat Bender.vst3"
TEST_TONE = next(Path(__file__).parents[1].glob("build/engine/test-tone_artefacts/**/*.vst3"), None)
pytestmark = pytest.mark.skipif(not BEAT_BENDER.exists() or TEST_TONE is None,
                                reason="python native/build.py --tests")


def test_midi_to_insert_effect_timeline_and_live(desk, tmp_path):
    """Beat Bender on an audio track receives timeline and live MIDI from a muted instrument track."""
    view, samples = desk.view, desk.window.workstation.samples
    effect_spec, is_instrument = register(samples, BEAT_BENDER)
    assert not is_instrument and effect_spec.name == "Beat Bender"

    midi_uid = uuid4().hex
    clip = constant(tmp_path, desk, seconds=2)
    # Note 44 = kFirstKey (36) + mute (8) in Beat Bender.
    control_track = instrument_track(
        name="FX Control", uid=midi_uid, mute=True,
        clips=[MidiClip(name="Mute", beats=4, notes=[note(44, 1, 2, 127)])],
    )
    audio_track = AudioTrack(
        name="Audio",
        clips=[clip],
        effects=[Effect(kind="external", mix=1, plugin=effect_spec, midi_source=midi_uid)],
    )
    view.set_model(Arrangement(bpm=120, tracks=[control_track, audio_track]))

    # Timeline render: loud before note 44 (0.25 s), muted during note 44 (1.0 s), loud again after (1.75 s).
    rendered = render_mix(view.model, samples, ExportSettings(tail_seconds=0))[:, 0]
    assert np.abs(rendered[RATE // 4 : RATE // 4 + 256]).mean() > 0.2
    assert np.abs(rendered[RATE : RATE + 1024]).max() < 0.02
    assert np.abs(rendered[int(1.75 * RATE) : int(1.75 * RATE) + 256]).mean() > 0.2

    # Live play on the MIDI source track triggers Beat Bender mute in real time.
    view.model.tracks[0].clips = []
    view.select(0, -1)
    view.play()
    desk.wait()
    assert np.abs(desk.pull(0.15)[-256:, 0]).mean() > 0.2
    view.play_note("m", 44, 127)
    assert np.abs(desk.pull(0.15)[-256:, 0]).max() < 0.02
    view.play_note("m", 44, 0)
    assert np.abs(desk.pull(0.15)[-256:, 0]).mean() > 0.2


def test_generic_multi_out_vst3_splitting(desk):
    """Any multi-output VST3 instrument exposes Out 1..N mixer strips that isolate each bus."""
    view, samples = desk.view, desk.window.workstation.samples
    spec, is_instrument = register(samples, TEST_TONE)
    assert is_instrument and spec.name == "Test Tone"

    # Beat 0..1: C4 (60) -> Output bus (Out 1); Beat 2..3: C5 (72) -> High bus (Out 2).
    track = instrument_track(
        name="Multi",
        plugin_instrument=spec,
        clips=[MidiClip(name="A", beats=4, notes=[note(60, 0, 1), note(72, 2, 1)])],
    )
    view.set_model(Arrangement(bpm=120, tracks=[track]))

    # Unsplit: both buses are summed together.
    unsplit = render_mix(view.model, samples, ExportSettings(tail_seconds=0))[:, 0]
    spec.outputs = ["Output", "High"]
    assert len(spec.outputs) == 2
    assert track.is_multi_out_plugin
    assert track.mixer_groups == ("Out 1", "Out 2")
    assert np.abs(unsplit[RATE // 4 : RATE // 4 + 256]).mean() > 0.4
    assert np.abs(unsplit[int(1.25 * RATE) : int(1.25 * RATE) + 256]).mean() > 0.2

    # Split and mute Out 2: Out 1 plays, Out 2 is silent.
    track.drum_mix = {"Out 2": DrumChannel(mute=True)}
    only_out1 = render_mix(view.model, samples, ExportSettings(tail_seconds=0))[:, 0]
    assert np.abs(only_out1[RATE // 4 : RATE // 4 + 256]).mean() > 0.4
    assert np.abs(only_out1[int(1.25 * RATE) : int(1.25 * RATE) + 256]).max() < 1e-4

    # Mute Out 1 instead: Out 1 is silent, Out 2 plays.
    track.drum_mix = {"Out 1": DrumChannel(mute=True)}
    only_out2 = render_mix(view.model, samples, ExportSettings(tail_seconds=0))[:, 0]
    assert np.abs(only_out2[RATE // 4 : RATE // 4 + 256]).max() < 1e-4
    assert np.abs(only_out2[int(1.25 * RATE) : int(1.25 * RATE) + 256]).mean() > 0.2


def test_midi_channels_1_to_16_and_midi_file_roundtrip(desk):
    """Tracks deliver their configured MIDI channel (1-16) to VST3s and MIDI files."""
    view, samples = desk.view, desk.window.workstation.samples
    spec, is_instrument = register(samples, TEST_TONE)
    assert is_instrument

    # First load to discover the Channel parameter id and store Channel = 7 (7/16).
    base = Arrangement(bpm=120, tracks=[instrument_track(
        name="Ch7",
        midi_channel=7,
        plugin_instrument=spec,
        clips=[MidiClip(name="A", beats=2, notes=[note(60, 0, 2)])],
    )])
    view.set_model(base)
    view.play()
    desk.wait()
    loaded = view.running_plugin(spec)
    assert loaded is not None
    spec.parameters = {"Channel": 7 / 16}
    view.stop()

    # Force reload with Channel = 7 filtering active on Test Tone.
    spec.state = ""
    view.project_sound.close()
    matching = render_mix(view.model, samples, ExportSettings(tail_seconds=0))[:, 0]
    assert np.abs(matching[RATE // 4 : RATE // 4 + 256]).mean() > 0.4

    # Changing track to MIDI channel 3 must produce silence.
    view.model.tracks[0].midi_channel = 3
    wrong = render_mix(view.model, samples, ExportSettings(tail_seconds=0))[:, 0]
    assert np.abs(wrong).max() < 1e-4

    # Live play checks the same channel routing.
    view.select(0, -1)
    view.play_note("a", 60, 100)
    assert np.abs(desk.pull(0.1)[-256:, 0]).max() < 1e-4
    view.play_note("a", 60, 0)
    view.model.tracks[0].midi_channel = 7
    assert view.project_sound.update_controls(view.model)
    desk.pull(0.01)  # let the manual test device accept the updated graph
    view.play_note("a", 60, 100)
    assert np.abs(desk.pull(0.1)[-256:, 0]).mean() > 0.4
    view.play_note("a", 60, 0)

    # MIDI file export/import preserves explicit channel 7.
    exported = write_midi(view.model)
    song = read_midi(exported)
    assert len(song.parts) == 1
    assert song.parts[0].channel == 6  # 0-based MIDI channel 6 == Channel 7
