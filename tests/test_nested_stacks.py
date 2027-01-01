"""Track stacks inside track stacks, and buses that feed other buses."""

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from audio.engine_session import render_mix
from gui.plugins import new_effect
from gui.studio_dialogs import StackDialog
from models.arrangement import Arrangement, AudioClip, AudioTrack, GroupBus
from models.preset import ExportSettings
from services.generation import Workstation
from test_tracks_workspace import desk

RATE = 48000


def test_buses_feed_each_other_in_time(tmp_path):
    workstation = Workstation(tmp_path / "data")
    spectrum = np.fft.rfft(np.random.default_rng(1).uniform(-1, 1, (RATE, 2)), axis=0)
    spectrum[10000:] = 0  # a limiter that looks between the samples dampens the highest octave
    sound = 0.1 * np.fft.irfft(spectrum, RATE, axis=0)
    sf.write(tmp_path / "noise.wav", sound, RATE, subtype="FLOAT")
    sample = workstation.samples.import_file(tmp_path / "noise.wav")

    def rendered(groups, *buses):
        tracks = [AudioTrack(name=f"{number}", group=bus, clips=[AudioClip(name="Noise", sample_id=sample, duration=1)])
                  for number, bus in enumerate(buses)]
        return render_mix(Arrangement(tracks=tracks, groups=groups), workstation.samples, ExportSettings(sample_rate=RATE))

    plain = rendered({}, None)
    inner, outer = GroupBus(output_bus="A", gain_db=-6.0206), GroupBus(gain_db=-6.0206)
    np.testing.assert_allclose(rendered({"B": inner, "A": outer}, "B"), plain / 4, atol=1e-5)
    # Every way takes its own time, and all of them meet: a limiter inside, one outside, and a track without any.
    late = [new_effect("limiter")]
    mixed = rendered({"B": inner.model_copy(update={"effects": late}), "A": outer.model_copy(update={"effects": late})}, "B", "A", None)
    inside = slice(100, RATE - 100)  # not its hard edges
    np.testing.assert_allclose(mixed[inside], plain[inside] * 1.75, atol=5e-4)
    assert not rendered({"B": inner, "A": outer.model_copy(update={"mute": True})}, "B").any()
    chain = {key: GroupBus(output_bus=after) for key, after in zip("PCAG", "CAG")} | {"G": GroupBus()}
    np.testing.assert_allclose(rendered(chain, "P"), plain, atol=1e-5)


def test_a_circle_is_refused():
    with pytest.raises(ValueError, match="circle"):
        Arrangement(groups={"A": GroupBus(output_bus="B"), "B": GroupBus(output_bus="A")})
    with pytest.raises(ValueError, match="circle"):
        Arrangement(groups={"A": GroupBus(output_bus="A")})
    model = Arrangement(groups={"A": GroupBus(output_bus="B"), "B": GroupBus(output_bus="D")})
    assert model.bus_path("A") == ["A", "B", "D"] and model.bus_path(None) == []
    assert Arrangement.model_validate_json(model.model_dump_json()) == model


def check(dialog, *wanted):
    for index in range(dialog.tracks.count()):
        item = dialog.tracks.item(index)
        item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole) in wanted else Qt.CheckState.Unchecked)


def test_stacks_hold_stacks(desk):
    view = desk.view
    view.set_model(Arrangement(tracks=[AudioTrack(name=name) for name in ("Kick", "Bass", "Snare", "Voice", "Piano")]))
    timeline = view.timeline
    drums = StackDialog(view, "A")
    check(drums, 0, 2)
    drums.accept()
    assert [track.name for track in view.model.tracks] == ["Kick", "Snare", "Bass", "Voice", "Piano"]
    band = StackDialog(view, "B")
    check(band, "A", 2, 4)
    band.accept()
    names = [track.name for track in view.model.tracks]
    assert names == ["Kick", "Snare", "Bass", "Piano", "Voice"] and view.model.groups["A"].output_bus == "B"
    assert timeline.stack_heads() == {"B": (0, 0), "A": (0, 1)}
    assert [timeline.stack_path(row) for row in range(5)] == [["B", "A"], ["B", "A"], ["B"], ["B"], []]
    assert timeline.y(0) == timeline.stack_top("A") + 44 == timeline.stack_top("B") + 88
    assert [timeline.track_at(timeline.y(row) + 5) for row in range(5)] == list(range(5))
    assert not timeline.grab().isNull()
    assert "A" not in view.outputs_of_bus("B") and "B" in view.outputs_of_bus("A")

    def fold(key):
        QTest.mouseClick(timeline.viewport(), Qt.MouseButton.LeftButton, pos=timeline.stack_rects(key)["fold"].center().toPoint())

    fold("A")
    assert timeline.shown_rows() == [2, 3, 4]
    fold("B")
    assert timeline.shown_rows() == [4] and list(timeline.stack_heads()) == ["B"]
    fold("B")
    assert timeline.shown_rows() == [2, 3, 4]
    fold("A")
    view.solo_stack("B", True)
    assert [track.solo for track in view.model.tracks] == [True] * 4 + [False]
    desk.window.undo()
    view.move_track(4, 1)  # between two drums
    assert view.model.tracks[1].group == "A"
    desk.window.undo()
    view.move_track(4, 3)  # between Bass and Piano
    assert view.model.tracks[3].group == "B"
    desk.window.undo()
    view.move_track(0, 5)
    assert view.model.tracks[4].group is None
    desk.window.undo()
    view.change(lambda: view.dissolve_stack("B"))
    assert [track.group for track in view.model.tracks] == ["A", "A", None, None, None] and view.model.groups["A"].output_bus is None
    desk.window.undo()
    view.change(lambda: view.dissolve_stack("A"))
    assert [track.group for track in view.model.tracks] == ["B"] * 4 + [None]
