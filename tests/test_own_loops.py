"""Regions kept as loops and folders with audio files in the Loop Browser."""

import numpy as np
import soundfile as sf

from audio.patches import PATCHES
from gui.own_loops import FILE, OWN, key_in, shift, tempo_in
from models.arrangement import Arrangement, AudioTrack, MidiClip, MidiNote
from test_audio_editing import chord, drums
from test_tracks_workspace import RATE, constant, desk  # noqa: F401


def test_names_tell_tempo_and_key():
    assert [tempo_in(name) for name in ("Beat 120bpm", "BPM_95 Funk", "Loop_92.5_BPM_x", "Take 120", "808 kick")] == [120, 95, 92.5, 0, 0]
    assert [key_in(name) for name in ("Keys_120bpm_F#min", "Pad Am", "Bb maj strings", "Loop A", "Drum_B_2", "Bass Eb")] == [
        "F♯ minor", "A minor", "B♭ major", "", "", "E♭ major"]
    assert shift("A minor", Arrangement(key="C major")) == 0 and shift("C major", Arrangement(key="D major")) == 2
    assert shift("C major", Arrangement(key="B major")) == -1 and shift("", Arrangement(key="D major")) == 0


def shown(desk):  # noqa: F811
    page = desk.view.browser.loops
    if not page.isVisible():
        desk.view.browse_loops()
    desk.wait(lambda: page.own is not None and page.loading is None)
    return page


def test_a_kept_region_comes_back_with_its_sound_in_another_key(desk):  # noqa: F811
    view = desk.view
    instrument, effects = PATCHES["Bass"][3]
    notes = [MidiNote(pitch=40, start=0, length=1), MidiNote(pitch=43, start=2, length=1)]
    view.set_model(Arrangement(key="E minor", tracks=[AudioTrack(name="T", kind="instrument", instrument=instrument, effects=effects,
                                                                 clips=[MidiClip(name="My: Riff", beat=8, beats=4, notes=notes)])]))
    view.select(0, 0)
    view.keep_loop()
    desk.wait()
    view.keep_loop()
    desk.wait()
    page = shown(desk)
    assert list(page.own) == [OWN + "My_ Riff", OWN + "My_ Riff 2"]
    view.set_model(Arrangement(key="G minor"))
    view.insert_loop(OWN + "My_ Riff", -1, 5)
    desk.wait()
    track = view.model.tracks[0]
    assert track.instrument.patch == instrument.patch and track.effects == effects
    assert track.clips[0].beat == 4 and track.clips[0].transpose == 3
    view.insert_loop(OWN + "My_ Riff", 0, 8)
    desk.wait()
    assert len(view.model.tracks) == 1 and len(track.clips) == 2
    page.change_store(lambda: page.store.remove(OWN + "My_ Riff"))
    desk.wait(lambda: page.loading is None)
    assert list(page.own) == [OWN + "My_ Riff 2"] and not desk.errors


def test_a_folder_of_files_follows_tempo_and_key(desk, tmp_path):  # noqa: F811
    folder = tmp_path / "loops" / "Funk"
    folder.mkdir(parents=True)
    sf.write(folder / "Chords_120bpm_Am.wav", chord(4), RATE)
    sf.write(folder / "Beat.wav", drums(np.arange(0, 8, 0.6), 7.2), RATE)  # 100 BPM without a number
    (folder / "readme.txt").write_text("no loop")
    view, page = desk.view, shown(desk)
    page.change_store(lambda: page.store.set_folders([str(tmp_path / "loops")]))
    desk.wait(lambda: page.loading is None)
    beat, chords = page.own
    assert beat.endswith("Beat.wav") and beat.startswith(FILE)
    view.set_model(Arrangement(bpm=90, key="D minor"))
    for name, beats in ((chords, 8), (beat, 12)):
        view.insert_loop(name, -1, 0)
        desk.wait()
        clip = view.model.tracks[view.selection[0]].clips[0]
        assert abs(view.model.clip_beats(clip) - beats) < 0.06 and clip.source_key in view.timeline.peaks, name
        assert clip.transpose == (5 if beats == 8 else 0)
    page.search.setText("funk chords_120")
    visible = [page.list.item(i).text() for i in range(page.list.count()) if not page.list.item(i).isHidden()]
    assert visible == ["Chords_120bpm_Am"] and not desk.errors


def test_an_own_loop_is_heard_before_it_is_placed(desk, tmp_path):  # noqa: F811
    folder, heard = tmp_path / "loops", []
    folder.mkdir()
    sf.write(folder / "Chords_120bpm.wav", chord(4), RATE)
    view, page = desk.view, shown(desk)
    page.change_store(lambda: page.store.set_folders([str(folder)]))
    desk.wait(lambda: page.loading is None)
    key, = page.own
    play = desk.window.play_audio
    desk.window.play_audio = lambda data, rate, loop=False: heard.append((data, rate))
    view.set_model(Arrangement(bpm=100))
    view.audition_loop(key)
    desk.wait(lambda: heard)
    assert abs(len(heard[0][0]) / heard[0][1] - 4.8) < 0.01 and np.abs(heard[0][0]).max() > 0.05
    view.audition_loop(key)
    desk.window.play_audio = play
    view.set_model(Arrangement(tracks=[AudioTrack(name="Quiet", clips=[constant(tmp_path, desk, 0.0, 8)])]))
    view.play()
    desk.wait()
    view.audition_loop(key)
    desk.wait(lambda: view.audition_track is not None and view.live_render.worker is None and view.live_render.pending is None)
    assert np.abs(desk.pull(1.5)).max() > 0.05 and len(view.model.tracks) == 1
    view.audition_loop(key)
    assert view.audition_track is None and not desk.errors
