"""Start page, templates, demo songs, manual, command search and tour."""

import io
import json
import os

import numpy as np
import pytest

from audio.engine_session import render_mix
from gui.help import CHAPTERS, CommandSearch, chapters
from gui.lessons import LESSONS
from gui.starters import DEMOS, TEMPLATES
from models.arrangement import Arrangement
from models.preset import ExportSettings
from services import desktop_integration
from test_tracks_workspace import desk  # noqa: F401


def test_every_template_is_a_valid_project(desk):  # noqa: F811
    for name, (_, _, make) in TEMPLATES.items():
        model = make()
        assert model.tracks and Arrangement.model_validate(model.model_dump()) == model, name
        assert not any(track.clips for track in model.tracks)


@pytest.mark.parametrize("name", DEMOS)
def test_demo_songs_sound_and_do_not_clip(desk, name):  # noqa: F811
    model = DEMOS[name][1]()
    assert Arrangement.model_validate(model.model_dump()) == model
    data = render_mix(model, desk.window.workstation.samples, ExportSettings())
    level = 20 * np.log10(np.sqrt(np.mean(data ** 2)))
    assert np.isfinite(data).all() and np.abs(data).max() <= 1 and -22 < level < -11
    for track in model.tracks:
        assert track.clips and all(note.start + note.length <= clip.beats + 1e-6 for clip in track.clips for note in clip.notes)


def test_start_page_leaves_with_the_first_track(desk):  # noqa: F811
    window, view = desk.window, desk.view
    window.resize(1480, 920)
    window.show()
    view.set_model(Arrangement())
    window.checkpoint()
    window.mark_saved(None)
    assert view.start_page.isVisible()
    window.open_starter("Neon Drive", DEMOS["Neon Drive"][1])
    assert view.start_page.isHidden() and view.model.key == "A minor" and not window.dirty
    window.open_starter("Beat", TEMPLATES["Beat"][2])
    assert len(view.model.tracks) == 5
    view.set_model(Arrangement())
    assert view.start_page.isVisible() and not desk.errors


def test_the_manual_covers_the_window_and_finds_words(desk):  # noqa: F811
    assert set(CHAPTERS.values()) <= set(chapters())
    window = desk.window
    window.open_manual("mixer-und-effekte")
    manual = window.manual
    assert "Kanalzug" in manual.page.toPlainText()
    manual.search.setText("Autopunch")
    shown = [manual.list.item(i).text() for i in range(manual.list.count()) if not manual.list.item(i).isHidden()]
    assert "Aufnehmen" in shown and "Automation" not in shown
    window.open_manual("tastenbefehle")
    assert "Ctrl+Shift+P" in window.manual.page.toPlainText()
    window.manual.close()


def test_the_command_search_runs_what_it_finds(desk):  # noqa: F811
    search = CommandSearch(desk.window)
    search.search.setText("mixer")
    assert search.list.item(0).text().startswith("Mixer")
    search.run()
    before = desk.view.current_panel()
    search.chosen.trigger()
    assert {before, desk.view.current_panel()} >= {"mixer"} and before != desk.view.current_panel()
    search.search.setText("no such command")
    assert not search.list.count()


def test_the_tour_follows_what_was_done(desk):  # noqa: F811
    window, view = desk.window, desk.view
    window.resize(1480, 920)
    window.show()
    view.set_model(Arrangement())
    window.checkpoint()
    window.mark_saved(None)
    window.start_tour()
    tour = window.tour
    tour.clock.stop()
    assert tour.count.text() == "1 of 6" and tour.frame.isVisible()
    window.open_starter("Rainy Tape", DEMOS["Rainy Tape"][1])
    tour.watch()
    assert tour.count.text() == "2 of 6"
    tour.advance()
    tour.watch()
    assert tour.count.text() == "3 of 6"
    view.model.tracks[0].instrument.patch = "Other"
    tour.watch()
    view.show_mixer(True)
    tour.watch()
    assert tour.count.text() == "5 of 6"
    tour.advance()
    tour.advance()
    assert window.tour is None and not desk.errors


@pytest.mark.parametrize("name", LESSONS)
def test_every_lesson_shows_its_steps(desk, name):  # noqa: F811
    window = desk.window
    window.mark_saved(None)
    window.start_tour(name)
    tour = window.tour
    tour.clock.stop()
    steps, project = LESSONS[name]
    assert bool(window.arrangement.model.tracks) == (project is not None)
    for number, (title, _, place, state) in enumerate(tour.steps, 1):
        assert tour.title.text() == title and tour.count.text() == f"{number} of {len(tour.steps)}"
        place(), state()
        assert tour.geometry().bottom() < window.height()
        tour.advance()
    assert window.tour is None and not desk.errors


def test_the_beat_lesson_can_be_followed_to_the_end(desk):  # noqa: F811
    window, view = desk.window, desk.view
    window.play_audio = lambda *_, **__: None
    window.mark_saved(None)
    window.start_tour("Make a Beat")
    tour = window.tour
    tour.clock.stop()

    def done(number):
        tour.watch()
        tour.watch()  # must not run ahead
        assert tour.count.text() == f"{number + 1} of 7"

    view.audition_loop("Boom Bap")
    done(1)
    view.insert_loop("Boom Bap", -1, 0)
    done(2)
    view.select(0, 0)
    clip = view.clip()
    view.edit_clip(0, 0, clip.model_copy(update={"notes": clip.notes[1:]}))
    done(3)
    view.loop_regions()
    done(4)
    view.insert_loop("Slow Sub", -1, 0)
    done(5)
    view.edit_clip(0, 0, view.model.tracks[0].clips[0].model_copy(update={"quantize": "1/16", "swing": 0.3}))
    done(6)
    tour.advance()
    assert window.tour is None and not desk.errors


@pytest.mark.skipif(os.name != "nt", reason="Windows registry")
def test_file_types_come_and_go_without_a_trace():
    import winreg

    root = r"Software\TapemouthTest"

    def value(path, name=""):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{root}\{path}") as key:
            return winreg.QueryValueEx(key, name)[0]

    try:
        desktop_integration.write_types([r"C:\Some Folder\Tapemouth.exe"], root)
        assert value(r"Tapemouth.afproj\shell\open\command") == r'"C:\Some Folder\Tapemouth.exe" "%1"'
        assert value(".afpack") == "Tapemouth.afpack"
        desktop_integration.remove_types(root)
        with pytest.raises(OSError):
            value("Tapemouth.afproj")
        with pytest.raises(OSError):
            value(".afproj")
    finally:
        for path in (*(rf"{suffix}{part}" for suffix in desktop_integration.TYPES for part in (r"\OpenWithProgids", "")), ""):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{root}\{path}".rstrip("\\"))


@pytest.mark.skipif(os.name != "nt", reason="Windows shortcut")
def test_shortcut_with_odd_characters(tmp_path):
    link = tmp_path / "It's $me; & more.lnk"
    desktop_integration.write_shortcut(link, [os.environ["COMSPEC"], "a b"])
    assert link.stat().st_size > 100


def test_linux_entry_opens_projects(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    files = desktop_integration.linux_files(["/opt/Tape Mouth/Tapemouth"])
    entry = files[tmp_path / "applications" / "tapemouth.desktop"]
    assert "Exec=\"/opt/Tape Mouth/Tapemouth\" %f" in entry and "application/x-tapemouth-afproj" in entry


def test_only_a_newer_release_is_reported(monkeypatch):
    def answer(tag):
        monkeypatch.setattr(desktop_integration.urllib.request, "urlopen",
                            lambda *_, **__: io.BytesIO(json.dumps({"tag_name": tag, "html_url": "page"}).encode()))
        return desktop_integration.newer_version()

    assert answer("v99.0.0") == ("99.0.0", "page") and answer("v2.0.1") is None
