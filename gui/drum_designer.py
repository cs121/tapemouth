"""Drum Kit Designer: play, tune and replace the recordings of a drum kit."""

from collections import defaultdict
from functools import partial
from pathlib import Path
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from audio.drum_kit import recorded_kit
from audio.patches import Patch
from audio.sfz import is_drum_kit, read_instrument, read_sfz
from gui.chrome import clear
from gui.knob_panel import ModelKnobs
from gui.plugins import SettingsStore
from gui.studio_dialogs import StudioDialog, row
from models.drum_kit import HATS, DrumHit, DrumKit, DrumLayer, DrumPiece
from models.instrument import DRUM_NAMES, Instrument, note_name
from services.storage import atomic_write

AUDIO_FILES = (".wav", ".flac", ".aif", ".aiff", ".ogg", ".mp3")
AUDIO_FILTER = "Audio (*.wav *.flac *.aif *.aiff *.ogg *.mp3)"
COLUMNS = 4
LAYER = re.compile(r"(?:^|[^a-z])(?:vl|vel|v)(\d+)", re.I)
TURN = re.compile(r"(?:^|[^a-z])(?:rr|r)(\d+)", re.I)


def layers_from(files, samples):
    """Files called "…v2_r1" fill velocity layers and alternating strokes. Unnumbered files alternate at every velocity."""
    if len(files) > 512:
        raise ValueError("Choose at most 512 files for one drum.")
    found = defaultdict(list)
    for file in sorted(files, key=lambda file: file.name.casefold()):
        layer, turn = LAYER.search(file.stem), TURN.search(file.stem)
        found[int(layer[1]) if layer else 0].append((int(turn[1]) if turn else 0, file))
    if len(found) > 64:
        raise ValueError("A drum has at most 64 velocity layers.")
    layers = []
    for index, number in enumerate(sorted(found), 1):
        high = round(127 * index / len(found))
        turns = sorted(found[number], key=lambda entry: entry[0])[:32]
        layers.append(DrumLayer(high=high, hits=[
            DrumHit(samples=[samples.import_file(file)]) for _, file in turns]))
    return layers


class Pad(QPushButton):
    """Plays its drum with the velocity of the click height. Audio files dropped on it replace the drum."""

    struck = Signal(int)
    dropped = Signal(object)

    def __init__(self, note):
        super().__init__()
        self.note = note
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setAcceptDrops(True)
        self.setMinimumHeight(52)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.struck.emit(max(12, min(127, round(127 * (1.1 - event.position().y() / max(1, self.height()))))))

    @staticmethod
    def files(event):
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        return [path for path in paths if path.suffix.lower() in AUDIO_FILES]

    def dragEnterEvent(self, event):
        if self.files(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        event.acceptProposedAction()
        self.dropped.emit(self.files(event))


class DrumDesigner(StudioDialog):
    def __init__(self, view, track):
        super().__init__(view, "Drum Kit Designer",
                         "Click a pad to play it, higher up is louder. Drop audio files on a pad to replace the drum. "
                         "Files numbered like snare_v2_r1.wav become velocity layers and alternating strokes.", 880)
        self.track = track
        self.note = self.kit.pieces[0].note
        self.name = QLineEdit(self.kit.name)
        self.name.setMaxLength(80)
        self.name.editingFinished.connect(self.rename_kit)
        self.body.addLayout(row("Kit", self.name, None, ("Add Drum…", self.add_drum),
                                ("Save as Patch", self.save_patch)))
        self.credit = QLabel()
        self.credit.setWordWrap(True)
        self.credit.setStyleSheet("color: #b6bcc6")
        self.body.addWidget(self.credit)
        columns = QHBoxLayout()
        self.body.addLayout(columns, 1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumSize(430, 340)
        columns.addWidget(self.scroll, 3)
        side = clear(QWidget())
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(6, 0, 0, 0)
        columns.addWidget(side, 2)
        self.piece_name = QLineEdit()
        self.piece_name.setMaxLength(40)
        self.piece_name.editingFinished.connect(lambda: self.edit_piece({"name": self.piece_name.text().strip()
                                                                         or note_name(self.note)}))
        self.side.addWidget(self.piece_name)
        self.knobs = ModelKnobs("Drum", self.piece, ("gain_db", "pan", "tune", "damp"), color="#e8a33d")
        self.follow(self.knobs, lambda update: self.edit_piece(update, self))
        self.side.addWidget(self.knobs)
        self.hats = QCheckBox("Cuts off the other hi-hats")
        self.hats.clicked.connect(self.set_hats)
        self.side.addWidget(self.hats)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.side.addWidget(self.about)
        self.side.addLayout(row(("Replace…", self.choose_files), ("Remove Drum", self.remove_drum), None))
        self.mics = QHBoxLayout()
        self.side.addLayout(self.mics)
        self.mic_knobs = []
        self.side.addStretch()
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.accept)
        self.body.addLayout(row(None, close))
        self.pads = {}
        self.build()

    @property
    def instrument(self):
        return self.track.instrument

    @property
    def kit(self):
        return self.track.instrument.drum_kit

    @property
    def piece(self):
        return self.kit.piece(self.note)

    def follow(self, group, edited):
        group.setProperty("clear", False)
        group.edited.connect(edited)
        group.pressed.connect(lambda: self.view.begin_mix_gesture(self))
        group.released.connect(lambda: self.view.end_mix_gesture(self))

    # ------------------------------------------------------------------ edits
    def set_kit(self, kit, token=None):
        # model_copy does not validate, so check whatever did not come from a knob.
        kit = kit if token is not None else DrumKit.model_validate(kit.model_dump())
        rebuild = {piece.note: piece.name for piece in kit.pieces} != {p.note: p.name for p in self.kit.pieces}
        instrument = self.instrument.model_copy(update={"drum_kit": kit})
        self.view.gesture_change(lambda: setattr(self.track, "instrument", instrument), token, live=False)
        self.view.show_live_instrument()
        if rebuild:
            self.build()
        else:
            self.show_piece()

    def edit_piece(self, update, token=None):
        piece = self.piece.model_copy(update=update)
        if piece != self.piece:
            self.set_kit(self.kit.with_piece(piece), token)

    def edit_mic(self, index, update):
        mics = [mic.model_copy(update=update) if number == index else mic for number, mic in enumerate(self.kit.mics)]
        self.set_kit(self.kit.model_copy(update={"mics": mics}), self)

    def rename_kit(self):
        name = self.name.text().strip()
        if name and name != self.kit.name:
            self.set_kit(self.kit.model_copy(update={"name": name}))

    def set_hats(self, on):
        """The hats of a kit cut each other off, so both sides have to know about it."""
        kit = self.kit
        members = {piece.note for piece in kit.pieces if piece.note != self.note
                   and (piece.note in HATS or set(piece.stops) & set(HATS))}
        pieces = []
        for piece in kit.pieces:
            stops = set(piece.stops)
            if piece.note == self.note:
                stops = stops | members if on else stops - members
            elif piece.note in members:
                stops = stops | {self.note} if on else stops - {self.note}
            pieces.append(piece.model_copy(update={"stops": sorted(stops)[:16]}))
        self.set_kit(kit.model_copy(update={"pieces": pieces}))

    def replace_drum(self, note, files):
        if not files:
            return
        samples = self.view.window.workstation.samples
        try:
            layers = layers_from(files, samples)
            old = self.kit.piece(note)
            if old is None:
                piece = DrumPiece(note=note, name=DRUM_NAMES.get(note, note_name(note)), layers=layers)
            else:
                piece = old.model_copy(update={"layers": layers, "tune": 0, "damp": 0})
            kit = self.kit.with_piece(piece)
            if any(mic.gain_db <= -60 for mic in kit.mics[:1]):
                kit = kit.model_copy(update={"mics": [kit.mics[0].model_copy(update={"gain_db": 0}), *kit.mics[1:]]})
        except (OSError, RuntimeError, ValueError) as exc:
            self.warn(exc)
            return
        self.note = note
        self.set_kit(kit)

    def choose_files(self):
        names, _ = QFileDialog.getOpenFileNames(self, "Recordings of this drum", "", AUDIO_FILTER)
        self.replace_drum(self.note, [Path(name) for name in names])

    def add_drum(self):
        free = [note for note in range(24, 100) if self.kit.piece(note) is None]
        labels = [f"{note_name(note)}  ·  {DRUM_NAMES.get(note, 'Free key')}" for note in free]
        label, ok = QInputDialog.getItem(self, "Add Drum", "Key", labels, editable=False)
        if ok:
            names, _ = QFileDialog.getOpenFileNames(self, "Recordings of this drum", "", AUDIO_FILTER)
            self.replace_drum(free[labels.index(label)], [Path(name) for name in names])

    def remove_drum(self):
        pieces = [piece for piece in self.kit.pieces if piece.note != self.note]
        if not pieces:
            self.warn("A kit needs at least one drum.")
            return
        note, self.note = self.note, pieces[0].note
        self.set_kit(self.kit.model_copy(update={"pieces": [
            piece.model_copy(update={"stops": [stop for stop in piece.stops if stop != note]}) for piece in pieces]}))

    def save_patch(self):
        name = SettingsStore.file_name(self.kit.name) or "Drum Kit"
        try:
            save_kit(self.view, name, self.instrument, self.track.effects)
        except OSError as exc:
            self.warn(exc)
        else:
            self.view.window.statusBar().showMessage(f"Saved patch {name}")

    # ---------------------------------------------------------------- display
    def strike(self, note, velocity):
        self.note = note
        self.view.sound(lambda: self.view.live.play_note(note, velocity))
        self.show_piece()

    def build(self):
        board = clear(QWidget())
        grid = QGridLayout(board)
        grid.setSpacing(6)
        self.pads = {}
        for index, piece in enumerate(self.kit.pieces):
            pad = Pad(piece.note)
            pad.setText(f"{piece.name}\n{note_name(piece.note)}")
            pad.struck.connect(partial(self.strike, piece.note))
            pad.dropped.connect(partial(self.replace_drum, piece.note))
            self.pads[piece.note] = pad
            grid.addWidget(pad, index // COLUMNS, index % COLUMNS)
        grid.setRowStretch(len(self.pads) // COLUMNS + 1, 1)
        self.scroll.setWidget(board)
        for knob in self.mic_knobs:
            self.mics.removeWidget(knob)
            knob.deleteLater()
        self.mic_knobs = []
        for index, mic in enumerate(self.kit.mics if len(self.kit.mics) > 1 else ()):
            knob = ModelKnobs(mic.name, mic, ("gain_db",), size=36, color="#4fb0e8")
            self.follow(knob, partial(self.edit_mic, index))
            self.mics.addWidget(knob)
            self.mic_knobs.append(knob)
        self.show_piece()

    def show_piece(self):
        if self.piece is None:
            self.note = self.kit.pieces[0].note
        piece = self.piece
        for note, pad in self.pads.items():
            pad.setChecked(note == self.note)
        if not self.piece_name.hasFocus():
            self.piece_name.setText(piece.name)
        self.knobs.show_model(piece)
        for knob, mic in zip(self.mic_knobs, self.kit.mics):
            knob.show_model(mic)
        self.hats.setChecked(any(stop in HATS for stop in piece.stops))
        turns = [len(layer.hits) for layer in piece.layers]
        spread = f"{min(turns)}–{max(turns)}" if min(turns) != max(turns) else str(turns[0])
        self.about.setText(f"{len(turns)} velocity layer{'s' * (len(turns) > 1)}, "
                           f"{spread} alternating stroke{'s' * (max(turns) > 1)}")
        self.credit.setText(self.kit.credit)
        self.credit.setVisible(bool(self.kit.credit))


def save_kit(view, name, instrument, effects=()):
    patch = Patch(instrument=instrument.model_copy(update={"patch": name}), effects=list(effects))
    folder = view.window.workstation.root / "patches"
    atomic_write(folder / f"{name}.json", patch.model_dump_json(indent=2).encode())
    view.library.fill_entries()


def edit_drum_kit(view, row):
    """Open the designer. A synthetic kit is recorded to audio files first, in the background."""
    track = view.model.tracks[row]
    if track.instrument.recorded:
        DrumDesigner(view, track).exec()
        return
    synthetic, samples = track.instrument, view.window.workstation.samples

    def finished(kit):
        if not any(track is other for other in view.model.tracks):
            return
        instrument = synthetic.model_copy(update={"drum_kit": kit, "kit_decay": 1})
        view.change(lambda: setattr(track, "instrument", instrument))
        DrumDesigner(view, track).exec()

    view.window.start("Recording the kit to audio files…", lambda: recorded_kit(synthetic, samples), finished)


def import_sfz(view, row=None):
    """Load an SFZ instrument or drum kit with its recordings into the library and onto the track, or onto a new one."""
    filename, _ = QFileDialog.getOpenFileName(view, "Import SFZ Instrument", "", "SFZ (*.sfz)")
    if not filename:
        return
    samples = view.window.workstation.samples

    def read():
        if not is_drum_kit(filename):
            return read_instrument(filename, samples)
        kit = read_sfz(filename, samples)
        return Instrument(kind="drums", patch=kit.name, drum_kit=kit, volume_db=-4)

    def finished(instrument):
        if row is not None and row < len(view.model.tracks) and view.model.tracks[row].kind == "instrument":
            view.load_patch(row, instrument, ())
        else:
            view.add_instrument_track(instrument)
        try:
            save_kit(view, SettingsStore.file_name(instrument.patch) or "Instrument", instrument)
        except OSError as exc:
            view.window.fail(str(exc))
            return
        kit = instrument.drum_kit
        found = (f"{len(kit.pieces)} drums, {len(kit.mics)} microphones" if kit
                 else f"{len({zone.sample_id for zone in instrument.sample_map.zones})} recordings")
        view.window.statusBar().showMessage(f"Imported {instrument.patch}: {found}")

    view.window.start("Importing the instrument…", read, finished)
