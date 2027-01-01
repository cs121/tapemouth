"""Live MIDI: Musical Typing, MIDI keyboards, note audition and recording on instrument tracks."""

from audio.engine_graph import drum_strip
from audio.engine_playback import track_strip
from audio.live_arpeggiator import LiveArpeggiator
from audio.midi_fx import live_notes, split_arpeggiator
from audio.midi import MidiInput, input_ports, resolve_port
from gui.mcu import McuController
from gui.midi_controllers import MidiControllers
from gui.midi_settings import MidiSettings
from gui.musical_typing import MusicalTyping
from models.arrangement import (
    CONTROLS, MAX_NOTES, NEUTRAL, QUANTIZE_STEPS, TOUCHES, ControlPoint, MidiNote, NoteTouch, control_points, overlaid, value_at,
)
from models.midi_fx import MidiFx

ECHO_SECONDS = 0.2  # length of live echoes, because the length of a held key is not known yet


class MidiTake:
    """Collects notes with their song position. Notes can arrive on the MIDI driver's thread."""

    def __init__(self, track, playback, start, latency):
        self.track = track
        self.playback = playback
        self.start = start
        self.latency = latency
        self.punch = None
        self.held = {}
        self.notes = []  # (start, length, pitch, velocity), and the NoteTouch of an MPE note
        self.fingers = {}  # {key: [(beat, bend, pressure, slide)]}
        self.wheels = {name: [] for name in CONTROLS}  # (beat, value) in playing order

    def beat(self):
        prepared = self.playback.prepared
        seconds = self.playback.transport_frame() / prepared.rate - self.latency
        return prepared.clock.beat(seconds)

    def cycle_end(self):
        prepared = self.playback.prepared
        return prepared.clock.beat(self.playback.last / prepared.rate)

    def note(self, key, pitch, velocity):
        if velocity:
            self.held[key] = pitch, self.beat(), velocity
        elif (attack := self.held.pop(key, None)) is not None:
            pitch, start, velocity = attack
            # Notes played slightly ahead of the first beat belong to it; earlier ones are count-in noodling.
            if start >= self.start - 0.25:
                start, end = max(self.start, start), self.beat()
                if end < start and self.playback.loop:
                    end = self.cycle_end()
                self.notes.append((start, max(1 / 32, end - start), pitch, velocity, *self.touch_of(key, attack[1], start, end)))

    def touch(self, key, *values):
        """The first move of a note arrives just before the note itself."""
        if key not in self.held:
            self.fingers[key] = [(None, *values)]
        elif len(moves := self.fingers.setdefault(key, [])) < 20000:
            moves.append((self.beat(), *values))

    def touch_of(self, key, attack, start, end):
        """[NoteTouch] of a note that is over, or nothing."""
        moves = {name: [] for name in TOUCHES}
        for beat, *values in self.fingers.pop(key, ()):
            if beat is not None and beat < attack:  # a cycle began anew
                break
            for name, value in zip(TOUCHES, values):
                if beat is None or beat <= end:
                    moves[name].append((0 if beat is None else max(0, beat - start), value))
        touch = NoteTouch.of(moves)
        return () if touch is None else (touch,)

    def control(self, name, value):
        self.wheels[name].append((max(self.start, self.beat()), value))

    def curves(self):
        """The wheel moves of this take. With cycle on, each pass replaces what it moves over."""
        curves = {}
        for name, moves in self.wheels.items():
            points, run, neutral = [], [], NEUTRAL.get(name, 0.0)
            for move in tuple(moves):
                if run and move[0] < run[-1][0]:
                    points, run = overlaid(points, run, neutral=neutral), []
                run.append(move)
            points = overlaid(points, run, neutral=neutral)
            if self.punch is not None:
                first, last = self.punch
                inside = [(point.beat, point.value) for point in points if first < point.beat < last]
                points = control_points([(first, value_at(points, first, neutral)), *inside, (last, neutral)], neutral)
            curves[name] = points
        return curves

    def finish(self):
        for key in tuple(self.held):
            self.note(key, 0, 0)
        if self.punch is None:
            return self.notes[:MAX_NOTES]
        first, last = self.punch
        return [(max(first, start), max(1 / 32, min(last, start + length) - max(first, start)), *rest)
                for start, length, *rest in self.notes if first - 0.1 <= start < last][:MAX_NOTES]


class MidiRecording(MidiControllers):
    """Mixin for ArrangementView."""

    def init_midi(self):
        self.midi_armed = None
        self.midi_take = None
        self.capture = None
        self.sounding = {}  # {key: voices}; chords from MIDI FX start several voices per key
        self.fingers = {}  # {key: bend, pressure and slide of a held MPE note}
        self.arpeggiator = LiveArpeggiator(self.play_arpeggio, self.release_arpeggio, self.live_echo,
                                           self.arpeggio_settings, self.audible_beat)
        self.note_repeat = False
        self.repeat_rate = "1/16"
        self.midi_input = None
        self.typing = None
        self.warmed = None
        self.step_input = False
        self.step_keys = set()
        self.step_start = 0.0
        self.stepped.connect(self.step_note)

    def midi_armed_row(self):
        return next((row for row, track in enumerate(self.model.tracks) if track is self.midi_armed), None)

    def live_track(self):
        """The track that sounds when notes are played: the selected instrument, else the armed one."""
        track = self.track()
        return track if track is not None and track.kind == "instrument" else self.midi_armed

    def show_live_instrument(self):
        track = self.live_track()
        if track is None:
            self.live.set_instrument(None)
        else:
            row = next((row for row, other in enumerate(self.model.tracks) if other is track), 0)
            self.live.set_instrument(track.instrument, track_strip(track, row), track.plugin_instrument,
                                     {group: drum_strip(track, row, group) for group in track.drum_channels})
        self.live.follow()
        playable = self.midi_input is not None or (self.typing is not None and self.typing.isVisible())
        if playable and track is not None and track.instrument != self.warmed:
            self.warmed = track.instrument
            self.live.warm_up(range(self.typing.base, self.typing.base + 18) if self.typing else range(48, 73))

    def sound(self, action):
        """Run a live note action; a missing audio device must not interrupt editing."""
        try:
            action()
        except (OSError, ValueError) as exc:
            self.window.statusBar().showMessage(f"No sound: {exc}")

    def open_sound(self):
        """Have the device ready before the first note."""
        if self.project_sound.ready:
            self.sound(self.live.open)
        else:
            self.prepare_sound(lambda message: self.window.statusBar().showMessage(f"No sound: {message}"))

    def audition_note(self, pitch, velocity=96):
        if self.playback is None:
            self.sound(lambda: self.live.play_note(pitch, velocity))

    def play_key(self, pitch, on):
        self.play_note(("roll", pitch), pitch, 96 if on else 0)

    def play_note(self, key, pitch, velocity, repeated=False):
        track = self.live_track()
        front, arpeggiator, _ = split_arpeggiator(track.midi_fx if track is not None else ())
        if velocity and self.repeats_notes(arpeggiator) and not repeated:
            self.sound(self.live.open)
            self.arpeggiator.press(key, [(pitch, velocity)])
            return
        take = self.midi_take
        if take is not None:
            take.note(key, pitch, velocity)
        elif self.capture is not None and self.playback is self.capture.playback:
            self.capture.note(key, pitch, velocity)
        if self.step_input and self.playback is None:
            self.stepped.emit(key, pitch, velocity)
        if velocity:
            played = live_notes(front, pitch, velocity)
            notes = [(number, level) for delay, number, level in played if not delay]
            if arpeggiator is not None:
                self.sound(self.live.open)
                self.arpeggiator.press(key, notes)
                return
            seconds = 60 / self.model.clock.bpm_at(self.current_beat())
            for delay, number, level in played:
                if delay:
                    self.live_echo(number, level, delay * seconds, ECHO_SECONDS)
            self.sounding[key] = [(key, number) for number, _ in notes]
            for voice, (number, level) in zip(self.sounding[key], notes):
                if key in self.fingers:
                    self.live.touch(voice, *self.fingers[key])
                self.sound(lambda voice=voice, number=number, level=level: self.live.note_on(voice, number, level))
        else:
            self.arpeggiator.lift(key)
            self.fingers.pop(key, None)
            for voice in self.sounding.pop(key, ()):
                self.live.note_off(voice)

    # ----------------------------------------------------------- arpeggiator
    def repeats_notes(self, arpeggiator):
        """Note Repeat steps back for an arpeggiator on the track and for step input."""
        return self.note_repeat and arpeggiator is None and not (self.step_input and self.playback is None)

    def toggle_note_repeat(self):
        self.note_repeat = not self.note_repeat
        self.window.statusBar().showMessage(f"Note Repeat on: held keys repeat every {self.repeat_rate}"
                                            if self.note_repeat else "Note Repeat off")

    def set_repeat_rate(self, rate):
        self.repeat_rate = rate

    def fill_repeat_rates(self, menu):
        menu.clear()
        for rate in QUANTIZE_STEPS:
            action = menu.addAction(rate, lambda rate=rate: self.set_repeat_rate(rate))
            action.setCheckable(True)
            action.setChecked(rate == self.repeat_rate)

    def arpeggio_settings(self):
        track = self.live_track()
        _, arpeggiator, behind = split_arpeggiator(track.midi_fx if track is not None else ())
        if self.repeats_notes(arpeggiator):
            arpeggiator, behind = MidiFx(kind="repeater", arp_rate=self.repeat_rate), ()
        return None if arpeggiator is None else (arpeggiator, behind, self.model.clock.bpm_at(self.current_beat()))

    def live_echo(self, pitch, velocity, delay, seconds):
        self.sound(lambda: self.live.play_note(pitch, velocity, seconds, delay))

    def audible_beat(self):
        """Song position that leaves the speakers now, or None while stopped. Also called from other threads."""
        playback = self.playback
        if playback is None or playback.finished:
            return None
        latency = self.window.preview.latency()
        prepared = playback.prepared
        return prepared.clock.beat(playback.transport_frame() / prepared.rate - latency)

    def play_arpeggio(self, voice, pitch, velocity):
        track = self.live_track()
        if self.repeats_notes(split_arpeggiator(track.midi_fx if track is not None else ())[1]):
            self.play_note(voice, pitch, velocity, repeated=True)  # repeated notes are recorded like played ones
            return
        try:
            self.live.note_on(voice, pitch, velocity)
        except (OSError, ValueError):
            self.arpeggiator.clear()  # play_note has already reported the missing device

    def release_arpeggio(self, voice):
        if voice in self.sounding:
            self.play_note(voice, 0, 0, repeated=True)
        else:
            self.live.note_off(voice)

    # ------------------------------------------------------------ step input
    def toggle_step_input(self):
        """Played keys write notes at the playhead while the project is stopped."""
        self.step_input = not self.step_input
        self.step_keys.clear()
        if self.step_input and self.current_panel() != "piano":
            self.show_panel("piano")
        elif self.current_panel() == "piano":
            self.piano.show_selection()
        self.window.statusBar().showMessage(
            "Step Input on: play notes, the grid sets their length" if self.step_input else "Step Input off")

    def step_length(self):
        return self.piano.step or 0.25

    def step_note(self, key, pitch, velocity):
        """Keys held together form a chord. The playhead moves on when the last one is released."""
        if not velocity:
            if key in self.step_keys:
                self.step_keys.discard(key)
                if not self.step_keys and self.playback is None:
                    self.seek(self.step_start + self.step_length())
            return
        clip = self.piano.clip
        # A closed piano roll keeps its last region, which may be gone by now.
        if clip is None or not self.step_input or self.playback is not None or self.current_panel() != "piano":
            return
        if not self.step_keys:
            self.step_start = self.timeline.cursor
        start = self.step_start - clip.beat + clip.offset
        if self.step_start < clip.beat - 1e-6 or len(clip.notes) >= MAX_NOTES:
            self.window.statusBar().showMessage("Step Input: move the playhead into the region.")
            return
        self.step_keys.add(key)
        note = MidiNote(pitch=pitch, start=max(0, start), length=self.step_length(), velocity=velocity)
        self.piano.store([*clip.notes, note], {len(clip.notes)})

    def step_rest(self):
        if self.playback is None:
            self.seek(self.timeline.cursor + self.step_length())

    def play_control(self, name, value):
        """A moved wheel or aftertouch. Arrives on the MIDI driver's thread."""
        self.live.wheel(name, value)
        take = self.midi_take
        if take is not None:
            take.control(name, value)
        elif self.capture is not None and self.playback is self.capture.playback:
            self.capture.control(name, value)

    def play_touch(self, key, *values):
        """What a single MPE note does. Arrives on the MIDI driver's thread."""
        self.fingers[key] = values
        for voice in self.sounding.get(key, ()):
            self.live.touch(voice, *values)
        take = self.midi_take
        if take is not None:
            take.touch(key, *values)
        elif self.capture is not None and self.playback is self.capture.playback:
            self.capture.touch(key, *values)

    def play_midi_cc(self, channel, controller, value):
        """Any MIDI CC message. Arrives on the MIDI driver's thread and is queued to the GUI thread."""
        self.midi_cc_received.emit(channel, controller, float(value))

    def play_raw_midi(self, message):
        """Intercept Mackie Control (MCU) messages before note/wheel handling."""
        if self.mcu.enabled and McuController.is_mcu_message(message):
            self.midi_mcu_received.emit(message & 0xFF, (message >> 8) & 0x7F, (message >> 16) & 0x7F)
            return True
        return False

    def play_poly_pressure(self, _channel, pitch, value):
        """Polyphonic aftertouch per key. Arrives on the MIDI driver's thread."""
        self.live.poly_pressure(pitch, value)

    def toggle_typing(self):
        if self.typing is None:
            self.typing = MusicalTyping(self.window)
            self.typing.played.connect(self.play_note)
        self.typing.setVisible(not self.typing.isVisible())
        if self.typing.isVisible():
            self.open_sound()
            self.show_live_instrument()
            if self.live_track() is None:
                self.window.statusBar().showMessage("Select an instrument track to play it.")

    # ----------------------------------------------------------- MIDI device
    def open_midi(self):
        """Open the MIDI input chosen in the settings."""
        self.close_midi()
        self.hardware.clear()  # the knobs of another keyboard stand elsewhere
        try:
            midi_settings = MidiSettings.load(self.window.workstation.root / "midi.json")
            self.mcu.enabled = midi_settings.mcu
            name = midi_settings.input
            if name is None:
                return
            device = resolve_port(name, input_ports())
            self.open_sound()
            self.midi_input = MidiInput(device, self.play_note, self.play_control, self.take_controller,
                                        self.play_touch if midi_settings.mpe else None, cc=self.play_midi_cc,
                                        poly_pressure=self.play_poly_pressure, raw=self.play_raw_midi)
        except (OSError, ValueError) as exc:
            self.window.statusBar().showMessage(f"MIDI input: {exc}")

    def close_midi(self):
        if self.midi_input is not None:
            device, self.midi_input = self.midi_input, None
            device.close()
            for name in CONTROLS:
                self.live.wheel(name, NEUTRAL.get(name, 0.0))

    # ------------------------------------------------------------- recording
    def begin_midi_take(self, row, playback):
        self.midi_take = MidiTake(self.model.tracks[row], playback, self.start_beat, self.window.preview.latency())
        self.midi_take.punch = self.punch_range()
        for name in CONTROLS:
            if (value := self.live.wheels[name]) != NEUTRAL.get(name, 0.0):  # a wheel that is already up
                self.midi_take.control(name, value)

    def begin_capture(self, playback):
        """Remember what is played along with the project, so that a good idea can be kept afterwards."""
        self.capture = MidiTake(None, playback, 0, self.window.preview.latency())

    def capture_recording(self):
        """Capture as Recording: turn the notes played since the last start into a region."""
        capture, track = self.capture, self.live_track()
        if self.recording:
            return
        if capture is None or track is None or not (notes := capture.finish()):
            self.window.statusBar().showMessage("Play notes along with the project first, then capture them.")
            return
        curves = capture.curves()
        capture.notes, capture.wheels = [], {name: [] for name in CONTROLS}
        self.store_midi_take((track, min(note[0] for note in notes), 0, notes, curves))
        self.window.statusBar().showMessage(f"Captured {len(notes)} notes")

    def take_midi(self):
        """End the running take and return (track, start, end, notes, curves) or None."""
        take, self.midi_take = self.midi_take, None
        if take is None:
            return None
        end = take.cycle_end() if take.playback.loop else take.beat()
        start = take.start
        if take.punch is not None:
            start = max(start, take.punch[0])
            end = max(start, min(end, take.punch[1]))
        return take.track, start, end, take.finish(), take.curves()

    def store_midi_take(self, take):
        track, start, end, notes, curves = take
        row = next((row for row, other in enumerate(self.model.tracks) if other is track), None)
        if row is None or not (notes or any(curves.values())):
            return
        clock = self.model.clock
        first = clock.downbeat(clock.bar(start))
        last = max(end, first + 1 / 16, *(position + length for position, length, *_ in notes))
        shifted = {}
        for name, points in curves.items():
            neutral = NEUTRAL.get(name, 0.0)
            held = value_at(points, first, neutral)
            shifted[name] = ([ControlPoint(beat=0, value=held)] if held != neutral else []) + [
                ControlPoint(beat=point.beat - first, value=point.value) for point in points if point.beat > first]
        self.merge_midi(row, first, clock.ceil_bar(last), [
            MidiNote(pitch=pitch, start=position - first, length=length, velocity=velocity, touch=touch[0] if touch else None)
            for position, length, pitch, velocity, *touch in sorted(notes, key=lambda note: note[:4])], shifted)
