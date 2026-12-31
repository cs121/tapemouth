"""Built-in loops: notes, hearing them and adding them. And the level of the factory patches."""

import numpy as np
import pytest

from audio.engine_session import render_mix
from audio.patches import PATCHES
from gui.loop_browser import LOOP
from gui.loops import BY_NAME, LOOPS
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from models.preset import ExportSettings
from test_tracks_workspace import RATE, desk  # noqa: F401


@pytest.mark.parametrize("key", ("C major", "F♯ minor", "B♭ minor"))
def test_loops_fill_whole_bars_in_the_key_of_the_project(key):
    model = Arrangement(key=key)
    assert len(BY_NAME) == len(LOOPS) > 100
    for loop in LOOPS:
        clip = loop.track(model).clips[0]
        assert clip.beats in (4, 8, 16) and clip.notes, loop.name
        assert all(0 <= note.start < clip.beats for note in clip.notes), loop.name
        assert loop.drums or {note.pitch % 12 for note in clip.notes} <= set(model.scale_pitches), loop.name


def test_loops_join_a_fitting_track_or_bring_their_own(desk):  # noqa: F811
    view = desk.view
    view.set_model(Arrangement(key="D minor"))
    desk.window.checkpoint()
    view.insert_sample(LOOP + "House Classic", "House Classic", -1, 5.3)
    track = view.model.tracks[0]
    assert track.instrument.patch == "Dance Kit" and track.clips[0].beat == 4
    view.insert_loop("House Deep", 0, 8)
    assert len(view.model.tracks) == 1 and [clip.beat for clip in track.clips] == [4, 8]
    view.insert_loop("Offbeat", 0, 8)  # a bass does not belong on the drums
    view.insert_loop("House Shuffle", 0, 8)  # taken
    assert len(view.model.tracks) == 3 and not desk.errors


def test_a_loop_is_heard_within_the_running_project(desk):  # noqa: F811
    view = desk.view
    quiet = AudioTrack(name="Quiet", kind="instrument", instrument=PATCHES["Bass"][0][0],
                       clips=[MidiClip(name="Late", beats=32, notes=[MidiNote(pitch=40, start=30, length=1)])])
    view.set_model(Arrangement(tracks=[quiet]))
    view.play()
    desk.wait()
    assert np.abs(desk.pull(0.5)).max() < 1e-6
    view.audition_loop("House Classic")
    desk.wait(lambda: view.live_render.worker is None and view.live_render.pending is None)
    assert np.abs(desk.pull(1.5)).max() > 0.01
    assert len(view.model.tracks) == 1
    view.audition_loop("House Classic")
    desk.wait(lambda: view.live_render.worker is None and view.live_render.pending is None)
    desk.pull(3)
    assert view.playback is not None and np.abs(desk.pull(0.5)).max() < 1e-3
    assert not desk.errors


def test_a_loop_plays_alone_while_the_project_stands_still(desk):  # noqa: F811
    view, heard = desk.view, []
    desk.window.play_audio = lambda data, rate, loop=False: heard.append((data, rate, loop))
    view.set_model(Arrangement(bpm=120))
    view.audition_loop("Boom Bap")
    desk.wait(lambda: heard)
    (data, rate, loop), = heard
    assert loop and len(data) == 2 * rate and np.abs(data).max() > 0.05
    view.audition_loop("Boom Bap")
    assert view.auditioned is None and not desk.errors


def test_factory_patches_are_about_equally_loud(desk):  # noqa: F811
    samples = desk.window.workstation.samples
    levels = {}
    for category, pitches in (("Keys", (60, 64, 67)), ("Lead", (72,)), ("Pad", (48, 60, 64, 67)), ("Bass", (36, 45))):
        for instrument, effects in PATCHES[category]:
            notes = [MidiNote(pitch=pitch, start=0, length=4) for pitch in pitches]
            track = AudioTrack(name="T", kind="instrument", instrument=instrument, effects=effects,
                               clips=[MidiClip(name="C", beats=4, notes=notes)])
            data = render_mix(Arrangement(tracks=[track]), samples, ExportSettings())
            assert np.isfinite(data).all() and np.abs(data).max() < 1, instrument.patch
            levels[instrument.patch] = 10 * np.log10(max(np.mean(data[i:i + RATE // 2] ** 2) for i in range(0, len(data) - RATE // 2, RATE // 4)))
    middle = np.median(list(levels.values()))
    assert all(abs(level - middle) < 14 for level in levels.values()), levels
