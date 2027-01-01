from datetime import datetime

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout)

from audio.devices import default_input, devices, split_label
from audio.engine_playback import track_strip
from audio.engine_process import shared
from audio.recording import AudioInput
from gui.controls import LevelMeter, level_db
from gui.input_routing import InputRouting, channel_choices
from models.arrangement import AudioTrack, MAX_CLIPS, MAX_START_BEAT, MAX_TAKES, MAX_TRACKS


def split_runs(clip, skip, run, beat, spare):
    """Cut a recording into the runs of the cycle. A last run shorter than `spare` seconds is dropped."""
    if not run:
        return [clip.cropped(skip, clip.duration, beat)]
    runs, start = [], skip
    while start < clip.duration - 0.01 and (not runs or clip.duration - start >= spare):
        piece = clip.cropped(start, min(clip.duration, start + run), beat)
        runs.append(piece.model_copy(update={"name": f"{clip.name} #{len(runs) + 1}"}))
        start += run
    return runs[-MAX_TAKES:]


class RecordingPanel(QFrame):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.input = None
        self.names = []
        self.armed = None
        self.targets = ()
        self.routes = ()
        self.saving = False
        self.position = self.latency = 0.0
        self.run = 0
        self.punch = None
        self.setObjectName("RecordingPanel")
        self.setMinimumHeight(120)
        layout = QHBoxLayout(self)
        fields = QVBoxLayout()
        device_row = QHBoxLayout()
        device_row.addWidget(QLabel("Input"))
        self.devices = QComboBox()
        self.devices.setMinimumWidth(245)
        self.devices.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.devices.currentIndexChanged.connect(self.configure_channels)
        device_row.addWidget(self.devices, 1)
        self.channels = QComboBox()
        device_row.addWidget(self.channels)
        self.refresh_button = QPushButton("Refresh Inputs")
        self.refresh_button.clicked.connect(self.refresh_devices)
        device_row.addWidget(self.refresh_button)
        self.multi = QPushButton("Multitrack…")
        self.multi.clicked.connect(self.choose_routes)
        device_row.addWidget(self.multi)
        fields.addLayout(device_row)
        monitor_row = QHBoxLayout()
        self.monitor = QCheckBox("Monitor input")
        self.monitor.setToolTip("Hear the input through the plug-ins and the fader of its track")
        monitor_row.addWidget(self.monitor)
        monitor_row.addWidget(QLabel("Use headphones to avoid feedback."))
        monitor_row.addStretch()
        fields.addLayout(monitor_row)
        controls = QHBoxLayout()
        self.arm_button = QPushButton()
        self.arm_button.clicked.connect(self.toggle_arm)
        controls.addWidget(self.arm_button)
        self.take_button = QPushButton("Record")
        self.take_button.setObjectName("RecordTake")
        self.take_button.clicked.connect(view.record)
        controls.addWidget(self.take_button)
        self.caption = QLabel()
        controls.addWidget(self.caption, 1)
        close = QPushButton("Close")
        close.clicked.connect(view.close_recording_panel)
        self.close_button = close
        controls.addWidget(close)
        fields.addLayout(controls)
        self.bars = []
        self.level_grid = QGridLayout()
        self.level_grid.setVerticalSpacing(3)
        fields.addLayout(self.level_grid)
        fields.addStretch()
        layout.addLayout(fields, 1)
        self.meter = LevelMeter()
        self.meter.setToolTip("Input peak. Clipping is held until the next take.")
        layout.addWidget(self.meter)

    @property
    def recording(self):
        return self.saving or (self.input is not None and self.input.take is not None)

    def heard(self):
        """The last moments of the first input channel and its rate, or None while no input is open."""
        return None if self.input is None else (self.input.recent, self.input.rate)

    def refresh_devices(self):
        if self.armed is not None:
            return
        current = self.devices.currentData()
        self.devices.clear()
        try:
            for label in devices("input"):
                self.devices.addItem(label, label)
            current = current or default_input()
        except (OSError, ValueError) as exc:
            self.caption.setText(str(exc))
            return
        if current is not None:
            index = self.devices.findData(current)
            if index >= 0:
                self.devices.setCurrentIndex(index)
        self.refresh()

    def configure_channels(self):
        self.channels.clear()
        self.names = []
        if (device := self.devices.currentData()) is not None:
            try:
                self.names = shared().describe(*split_label(device), True)["channels"]
            except (OSError, ValueError) as exc:
                self.caption.setText(str(exc))
            for name, channels in channel_choices(self.names):
                self.channels.addItem(name, channels)
        self.multi.setEnabled(len(self.names) > 1 and self.armed is None)

    def show_routes(self):
        for bar in self.bars:
            self.level_grid.removeWidget(bar)
            bar.deleteLater()
        self.bars.clear()
        if len(self.targets) < 2:
            return
        columns = min(4, (len(self.targets) + 3) // 4)
        for index, (track, route) in enumerate(zip(self.targets, self.routes)):
            inputs = "–".join(str(channel + 1) for channel in route)
            bar = QProgressBar()
            bar.setRange(0, 60)
            bar.setFixedHeight(19)
            bar.setFormat(f"  In {inputs}   ·   {track.name[:26]}")
            bar.setToolTip(f"Input {inputs} → {track.name}")
            bar.setStyleSheet("""
                QProgressBar { background: #222226; border: 0; border-radius: 3px; text-align: left; color: white; }
                QProgressBar::chunk { background: #216956; border-radius: 3px; }
                QProgressBar[clip="true"]::chunk { background: #ac3430; }
            """)
            self.level_grid.addWidget(bar, index // columns, index % columns)
            self.bars.append(bar)

    def update_peaks(self):
        first = 0
        for bar, width in zip(self.bars, self.input.widths):
            channels = slice(first, first + width)
            db = level_db(max(self.input.channel_peaks[channels]))
            bar.setValue(min(60, max(0, 60 + round(db))))
            clipped = bool(self.input.overloads[channels].any())
            if clipped != bool(bar.property("clip")):
                bar.setProperty("clip", clipped)
                bar.style().unpolish(bar)
                bar.style().polish(bar)
            first += width

    def armed_rows(self):
        indices = {id(track): row for row, track in enumerate(self.view.model.tracks)}
        return [indices[id(target)] for target in self.targets if id(target) in indices]

    def target_name(self):
        return f"{len(self.targets)} tracks" if len(self.targets) > 1 else self.armed.name

    def armed_row(self):
        return next((row for row, track in enumerate(self.view.model.tracks) if track is self.armed), None)

    def refresh(self):
        if self.armed is not None and len(self.armed_rows()) != len(self.targets) and not self.recording:
            self.disarm()
            return
        armed = self.armed is not None
        self.multi.setEnabled(not armed and len(self.names) > 1)
        self.monitor.setEnabled(not armed)
        self.devices.setEnabled(not armed)
        self.channels.setVisible(len(self.targets) < 2)
        self.channels.setEnabled(not armed and self.devices.count() > 0)
        self.refresh_button.setEnabled(not armed)
        self.arm_button.setText("Disarm" if armed else "Arm Track" if self.view.track() else "Arm New Track")
        self.arm_button.setEnabled(not self.recording and self.devices.count() > 0
                                   and (armed or (self.view.track() is not None and self.view.track().kind == 'audio')
                                        or (self.view.track() is None and len(self.view.model.tracks) < MAX_TRACKS)))
        self.take_button.setEnabled(armed and not self.saving)
        self.take_button.setText("Stop & Add Take" if self.recording else "Record")
        self.close_button.setEnabled(not self.recording)
        if not self.recording:
            self.caption.setText(f"Armed · {self.target_name()}" if armed else
                                 "Select and arm a track." if self.devices.count() else "No audio input available.")

    def open_input(self):
        monitors, sound = (), None
        if self.monitor.isChecked():
            sound = self.view.attach_sound()
            monitors = [track_strip(self.view.model.tracks[row], row) for row in self.armed_rows()]
        self.input = AudioInput(self.devices.currentData(), self.routes, self.view.window.preview,
                                monitors=monitors, sound=sound)

    def ensure_input(self):
        try:
            if self.input is None:
                self.open_input()
            return True
        except (OSError, ValueError) as exc:
            self.view.window.fail(str(exc))
            return False

    def choose_routes(self):
        dialog = InputRouting(self.view, self.names)
        if dialog.exec():
            self.arm_routes(dialog.routes())

    def toggle_arm(self):
        if self.armed is not None:
            self.disarm()
            self.view.refresh()
        else:
            self.arm_routes([(self.view.track(), self.channels.currentData())])

    def arm_routes(self, routes):
        existing = [id(target) for target, _ in routes if target is not None]
        if (not routes or len(set(existing)) != len(existing)
                or any(track is not None and track.kind != "audio" for track, _ in routes)):
            self.view.window.fail("Choose a separate audio track for each enabled input.")
            return
        new = []
        targets = []
        for target, channels in routes:
            if target is None:
                inputs = "–".join(str(channel + 1) for channel in channels)
                target = AudioTrack(name=f"Input {inputs}")
                new.append(target)
            targets.append(target)
        if not self.view.track_room(len(new)):
            return
        self.routes = tuple(channels for _, channels in routes)
        if new:
            self.view.insert_tracks(new)
        self.targets = tuple(targets)
        if not self.ensure_input():
            self.targets = self.routes = ()
            return
        self.view.midi_armed = None
        self.armed = targets[0]
        self.show_routes()
        self.view.refresh()

    def disarm(self):
        if self.input is not None:
            capture, self.input = self.input, None
            try:
                capture.close()
            except (OSError, ValueError) as exc:
                self.view.window.statusBar().showMessage(str(exc))
        self.armed = None
        self.targets = self.routes = ()
        self.show_routes()
        self.monitor.setChecked(False)
        self.meter.set_level((0, 0))
        self.refresh()

    def toggle_take(self, playback=None):
        """Start or finish a take. With `playback` the take is aligned to the running song."""
        if self.recording:
            self.finish()
            return
        row = self.armed_row()
        if row is None:
            return
        if any(len(track.clips) >= MAX_CLIPS for track in self.targets):
            self.view.window.fail(f"A track can hold up to {MAX_CLIPS} regions.")
            return
        beat = self.view.timeline.cursor if playback is None else self.view.start_beat
        if beat > MAX_START_BEAT:
            self.view.window.fail("Move the playhead within the arrangement's start range before recording.")
            return
        try:
            self.view.window.checkpoint()
            if playback is None:
                self.view.window.stop()
            if self.input is None:
                self.open_input()
            self.meter.reset()
            self.input.start_take(self.view.window.workstation.root / "recordings", playback is not None)
        except (OSError, ValueError) as exc:
            self.view.window.fail(str(exc))
            return
        self.position = beat
        self.latency = self.view.window.preview.round_trip()  # the device may be gone when the take ends
        # Recording in a cycle yields one take per run.
        self.punch = self.view.punch_range() if playback is not None else None
        cycling = playback is not None and playback.loop
        self.run = (playback.last - playback.first) / playback.prepared.rate if cycling else 0
        self.view.set_recording_lock(True)
        self.view.window.statusBar().showMessage(f"Recording on {self.target_name()}")
        self.refresh()

    def tick(self):
        if self.input is None:
            return
        self.meter.set_level(self.input.levels)
        self.update_peaks()
        take = self.input.take
        if take is not None:
            seconds = take.frames / self.input.rate
            clipped = " · CLIP" if self.input.clipped else ""
            self.caption.setText(f"{self.target_name()} · {seconds:.1f} s{clipped}")
            if take.frames >= take.limit or take.problem or take.failure or not self.input.process.alive:
                self.finish()
        elif self.input.clipped:
            self.caption.setText(f"Armed · {self.target_name()} · CLIP")

    def placement(self, capture, beat, clock):
        """Return (beat, seconds to cut) so that the take lies where it was played. The count-in is cut off."""
        if capture.begin is None:
            return beat, 0.0
        preview = self.view.window.preview
        first = capture.begin - self.latency - preview.settings.offset / capture.rate
        trim = clock.seconds(beat) - first
        return (beat, trim) if trim >= 0 else (clock.advance(beat, -trim), 0.0)

    def finish(self):
        if self.saving or self.input is None or self.input.take is None:
            return
        capture, self.input = self.input, None
        rows, start_beat, run, punch = self.armed_rows(), self.position, self.run, self.punch
        clock = self.view.model.clock
        spare = 60 / clock.bpm_at(start_beat)
        name = datetime.now().strftime("Take %H-%M-%S")
        self.saving = True
        self.refresh()

        def save_take():
            try:
                paths, warning = capture.finish_take()
                beat, skip = self.placement(capture, start_beat, clock)
                results = {}
                try:
                    for row, path in zip(rows, paths, strict=True):
                        title = f"{name} · Track {row + 1}" if len(rows) > 1 else name
                        sample_id = self.view.window.workstation.samples.import_arrangement_file(path, title)
                        clip, peaks = self.view.load_clip(sample_id, title, beat)
                        if skip >= clip.duration - 0.01:
                            raise ValueError("The recording ended during the count-in.")
                        if punch is None:
                            region = split_runs(clip, skip, run, beat, spare)
                        else:
                            first = max(punch[0], beat)
                            start = skip + clock.span(beat, first)
                            end = min(clip.duration, skip + clock.span(beat, punch[1]))
                            if end - start < 0.01:
                                raise ValueError("The recording ended before the punch range.")
                            region = [clip.cropped(start, end, first)]
                        results[row] = region, clip.source_key, peaks
                except (ValueError, OSError, RuntimeError) as exc:
                    raise OSError(f"Could not add the recording. WAV files saved in {paths[0].parent}\n{exc}") from exc
                return (results, paths), warning
            except (ValueError, OSError, RuntimeError) as exc:
                return None, str(exc)

        def saved(result):
            recorded, message = result
            self.saving = False
            self.meter.set_level((0, 0))
            self.view.set_recording_lock(False)
            for bar in self.bars:
                bar.setValue(0)
            if self.monitor.isChecked() and self.armed is not None and not self.ensure_input():
                self.disarm()
            self.refresh()
            if recorded is None:
                self.view.window.fail(message)
            else:
                results, paths = recorded
                for _, key, peaks in results.values():
                    self.view.timeline.peaks[key] = peaks
                if not self.view.add_recordings({row: item[0] for row, item in results.items()}):
                    self.view.window.statusBar().showMessage(f"Recovery files in {paths[0].parent}")
                    return
                for path in paths:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        message = message or f"Take added. The temporary WAV remains at {path}"
                destination = self.target_name() if self.armed else "the arrangement"
                self.view.window.statusBar().showMessage(message or f"Added {name} to {destination}")

        self.view.window.start("Saving take…", save_take, saved)
