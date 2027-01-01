"""All recorded instruments at once: the offer on the first start, the Sound Library window and its queue."""

import json
from threading import Event
import urllib.error

import pytest
from PySide6.QtCore import Qt

import services.sound_library as library
from test_tracks_workspace import desk  # noqa: F401

PACKS = {pack.name: pack for pack in library.PACKS}


@pytest.fixture
def panel(desk, tmp_path, monkeypatch):  # noqa: F811
    """The library with downloads that only write a file. `panel.broken` names instruments that fail."""
    monkeypatch.setenv("AETHERFORGE_SOUNDS", str(tmp_path / "sounds"))
    found = desk.view.library
    found.broken, found.go, found.order = set(), Event(), []
    found.go.set()

    def install(self, pack, progress, cancelled):
        while not found.go.wait(0.005):
            if cancelled():
                break
        if cancelled():
            raise ValueError("Download cancelled.")
        found.order.append(pack.name)
        if pack.name in found.broken:
            raise ValueError("No connection")
        self.patches.mkdir(parents=True, exist_ok=True)
        (self.patches / f"{pack.name}.json").write_text("{}")

    monkeypatch.setattr(library.SoundLibrary, "install", install)
    yield found
    found.go.set()


def waiting(panel):
    return json.loads(panel.queue_file.read_text("utf-8"))


def test_the_first_start_offers_everything_once(panel, desk, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr("gui.library_panel.offer_sounds", lambda parent, packs: asked.append(len(packs)) or "all")
    panel.welcome()
    desk.wait(lambda: not panel.downloads)
    assert asked == [len(PACKS)] and panel.order == list(PACKS) and waiting(panel) == []
    assert all(library.SoundLibrary().installed(pack) for pack in PACKS.values())
    panel.welcome()
    assert len(asked) == 1 and not panel.downloads


@pytest.mark.parametrize("answer", (None, "choose"))
def test_nothing_is_downloaded_without_a_yes(answer, panel, monkeypatch):
    monkeypatch.setattr("gui.library_panel.offer_sounds", lambda *_: answer)
    panel.welcome()
    assert not panel.downloads and not panel.order
    assert (panel.manager is not None) == (answer == "choose")
    if answer:
        assert len(panel.manager.chosen()) == len(PACKS)  # all checked, ready to leave some out
        panel.manager.close()


def test_an_interrupted_download_continues_after_a_restart(panel, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr("gui.library_panel.offer_sounds", lambda *_: pytest.fail("asked again"))
    panel.go.clear()
    panel.start([PACKS["Flute"], PACKS["Oboe"]])
    panel.stop_downloads()  # the program closes
    desk.wait(lambda: not panel.downloads)
    assert waiting(panel) == ["Flute", "Oboe"]
    panel.closing = False
    panel.go.set()
    panel.welcome()
    desk.wait(lambda: not panel.downloads)
    assert panel.order == ["Flute", "Oboe"] and waiting(panel) == []


def test_problems_are_reported_together(panel, desk, monkeypatch):  # noqa: F811
    failed = []
    monkeypatch.setattr(desk.window, "fail", failed.append)
    panel.broken = {"Flute", "Oboe"}
    panel.start([PACKS[name] for name in ("Flute", "Oboe", "Trumpet")])
    desk.wait(lambda: not panel.downloads)
    assert len(failed) == 1 and failed[0].startswith("2 instruments could not be downloaded. Flute: No connection")
    assert waiting(panel) == ["Flute", "Oboe"] and library.SoundLibrary().installed(PACKS["Trumpet"])
    panel.welcome()  # the next start tries again and stays quiet
    desk.wait(lambda: not panel.downloads)
    assert len(failed) == 1
    panel.stop_all()
    panel.remember()
    assert waiting(panel) == []


def test_sound_library_window(panel, desk, monkeypatch):  # noqa: F811
    library.SoundLibrary().patches.mkdir(parents=True)
    (library.SoundLibrary().patches / "Flute.json").write_text("{}")
    desk.window.commands["sound_library"].trigger()
    window = panel.manager
    everything = sum(pack.megabytes for pack in library.PACKS) - PACKS["Flute"].megabytes
    assert window.install.text() == f"Download All  ·  {everything / 1000:.1f} GB" and not window.stop.isVisible()
    winds = window.groups["Winds & Brass"]
    assert window.items["Flute"].text(2) == "Installed" and winds.text(2).startswith("1 of ")
    winds.setCheckState(0, Qt.CheckState.Checked)
    names = [pack.name for pack in library.PACKS if pack.category == "Winds & Brass" and pack.name != "Flute"]
    assert [pack.name for pack in window.chosen()] == names
    for name in names[2:]:
        window.items[name].setCheckState(0, Qt.CheckState.Unchecked)
    assert winds.checkState(0) == Qt.CheckState.PartiallyChecked and window.install.text().startswith("Download 2  ·  ")
    panel.go.clear()
    window.install.click()
    assert list(panel.downloads) == names[:2] and window.stop.isVisible() and "1 of 2" in panel.more.text()
    window.stop.click()
    desk.wait(lambda: not panel.downloads)
    assert not panel.order and not window.stop.isVisible() and panel.more.text() == "Sound Library…" and waiting(panel) == []
    monkeypatch.setattr("services.sound_library.shutil.disk_usage", lambda _: type("Disk", (), {"free": 10 ** 9}))
    window.refresh()
    assert not window.install.isEnabled() and "Not enough space" in window.status.text()
    window.items["Oboe"].setCheckState(0, Qt.CheckState.Checked)
    assert window.install.isEnabled()
    window.close()


def test_a_busy_server_is_asked_again_later(tmp_path, monkeypatch):
    answers, waits = [urllib.error.HTTPError("x", 429, "busy", {"Retry-After": "3"}, None), b"sound"], []

    def fetch(url, limit=0):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(library, "fetch", fetch)
    monkeypatch.setattr(library, "sleep", waits.append)
    library.download(PACKS["Flute"], ["a.wav"], {"a.wav": (library.checksum(b"sound"), 5)}, tmp_path)
    assert (tmp_path / "a.wav").read_bytes() == b"sound" and sum(waits) == 3


def test_instruments_of_one_repository_share_its_list(monkeypatch):
    asked = []
    monkeypatch.setattr(library, "fetch", lambda url, limit=0: asked.append(url) or b'{"tree": []}')
    library.listing_of.cache_clear()
    for pack in library.PACKS:
        library.listing(pack)
    library.listing_of.cache_clear()
    assert len(asked) == len({pack.repository for pack in library.PACKS}) < 60  # GitHub allows 60 an hour
