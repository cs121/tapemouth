"""Project files: current path, unsaved changes, recent projects and automatic backups."""

from contextlib import suppress
from datetime import datetime
import json
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.config import APP_NAME, VERSION
from audio.recording import interrupted_takes
from models.arrangement import MAX_TRACKS, Arrangement, AudioTrack
from services.project_manager import load_project, save_project
from services.project_pack import read_pack, write_pack
from services.storage import atomic_write, replace_file

AUTOSAVE_SECONDS = 60
RECENT_PROJECTS = 10
FILE_FILTER = f"{APP_NAME} (*.afproj)"


class ProjectSession:
    """Mixin for MainWindow. Prompts and backups only run after `enable_session()`."""

    def init_session(self):
        self.path = None
        self.saved = None
        self.backed_up = None
        self.session_enabled = False
        # Every window has its own backup. The lock tells whether the program that wrote it is still running.
        self.autosave_path = self.workstation.root / f"autosave-{uuid4().hex[:12]}.afproj"
        self.autosave_lock = self.lock_of(self.autosave_path)
        self.recent_path = self.workstation.root / "recent-projects.json"

    def enable_session(self):
        """Ask before losing changes, back up regularly and offer the backup left by a crash."""
        self.session_enabled = True
        self.autosave_clock = QTimer(self)
        self.autosave_clock.timeout.connect(self.autosave)
        self.autosave_clock.start(AUTOSAVE_SECONDS * 1000)
        self.autosave_lock.tryLock(0)
        self.offer_backup()
        self.recover_recordings()

    @staticmethod
    def lock_of(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(path.with_suffix(".lock")))
        lock.setStaleLockTime(0)  # only the end of its program makes a lock invalid, not its age
        return lock

    def offer_backup(self):
        """Offer what crashed sessions left behind, newest first, until one is restored."""
        found = {}
        for path in self.workstation.root.glob("autosave*.afproj"):
            with suppress(OSError):  # another window may remove its backup right now
                found[path] = path.stat().st_mtime
        for path in sorted(found, key=found.get, reverse=True):
            lock = self.lock_of(path)
            if not lock.tryLock(0):
                continue  # its window is still open
            try:
                if not path.exists():
                    continue
                saved = datetime.fromtimestamp(found[path])
                answer = QMessageBox.question(self, APP_NAME, (
                    "The last session ended without saving. Restore the automatic backup from "
                    f"{saved:%Y-%m-%d %H:%M}?"))
                if answer == QMessageBox.StandardButton.Yes:
                    replace_file(path, self.autosave_path)
                    self.load(self.autosave_path, backup=True)
                    return
                path.unlink(missing_ok=True)
            except OSError as exc:
                self.statusBar().showMessage(str(exc))
            finally:
                lock.unlock()

    def recover_recordings(self):
        """Offer takes that never reached the arrangement because the program or the device failed."""
        takes = interrupted_takes(self.workstation.root / "recordings")[:MAX_TRACKS - len(self.arrangement.model.tracks)]
        if not takes:
            return
        length = sum(seconds for _, seconds in takes)
        box = QMessageBox(QMessageBox.Icon.Question, APP_NAME, (
            f"{len(takes)} interrupted recording{'s' * (len(takes) > 1)} found ({length:.0f} s in total).\n"
            "Add to the project on new tracks?"), parent=self)
        add = box.addButton("Add", QMessageBox.ButtonRole.AcceptRole)
        delete = box.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(add)
        box.exec()
        if box.clickedButton() is delete:
            self.drop_takes(takes)
        elif box.clickedButton() is add:
            self.add_takes(takes)

    def add_takes(self, takes):
        view = self.arrangement

        def load():
            clips = []
            for number, (path, _) in enumerate(takes, 1):
                name = f"Recovered {number}"
                clips.append(view.load_clip(self.workstation.samples.import_arrangement_file(path, name), name, 0))
            return clips

        def loaded(clips):
            for clip, peaks in clips:
                view.timeline.peaks[clip.source_key] = peaks
            view.insert_tracks([AudioTrack(name=clip.name, clips=[clip]) for clip, _ in clips])
            self.drop_takes(takes)
            self.statusBar().showMessage("Added the interrupted recordings. Save the project to keep them.")

        self.start("Adding interrupted recordings…", load, loaded)

    def drop_takes(self, takes):
        for path, _ in takes:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                self.statusBar().showMessage(str(exc))

    # ----------------------------------------------------------------- state
    def project(self):
        return self.history[-1][0]

    def project_name(self):
        return self.path.name if self.path else "Untitled.afproj"

    @property
    def dirty(self):
        return self.saved is not None and self.project() != self.saved

    def mark_saved(self, path):
        self.path = path
        self.saved = self.project()
        self.remove_autosave()
        self.update_title()

    def update_title(self):
        name = self.path.stem if self.path else "Untitled"
        self.setWindowTitle(f"{name}[*]  –  {APP_NAME}  ·  {VERSION}")
        self.setWindowModified(self.dirty)

    def may_discard(self):
        """Ask what to do with unsaved changes. Returns False when the user cancels."""
        try:
            self.checkpoint()
        except ValueError:
            pass
        if not self.session_enabled or not self.dirty:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(self, APP_NAME, f"Save the changes to {self.project_name()}?",
                                      buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)
        if answer == buttons.Save:
            return self.save_project()
        return answer == buttons.Discard

    # ----------------------------------------------------------------- files
    def new_sound(self):
        if self.may_discard():
            self.replace_sound(self.default_sound(), arrangement=Arrangement())
            self.mark_saved(None)

    def open_project(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Open project", filter=f"{APP_NAME} (*.afproj *.afpack)")
        if filename:
            self.open_path(Path(filename))

    def open_path(self, path):
        if self.may_discard():
            self.load(path)

    def export_pack(self):
        try:
            self.checkpoint()
        except ValueError as exc:
            self.fail(str(exc))
            return
        project = self.project()
        default = Path(self.path or self.project_name()).with_suffix(".afpack")
        filename, _ = QFileDialog.getSaveFileName(self, "Pack project and library audio", str(default),
                                                  f"{APP_NAME} Pack (*.afpack)")
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".afpack":
            path = Path(f"{path}.afpack")
        samples = self.workstation.samples
        self.start("Collecting project audio…", lambda: write_pack(path, project, samples),
                   lambda count: self.statusBar().showMessage(f"Packed {count} audio files in {path}"))

    def open_pack(self, path):
        def imported(project):
            self.replace_sound(project.sound, project.export_settings, arrangement=project.arrangement)
            self.mark_saved(None)
            self.remember(path)
            message = f"Opened a copy of {path.name}. Save to create a project file."
            if any(track.plugins or track.plugin_instrument for track in project.arrangement.tracks):
                message += " Check local plug-ins in Studio."
            self.statusBar().showMessage(message)

        self.start("Checking project audio…", lambda: read_pack(path, self.workstation.samples), imported)

    def load(self, path, backup=False):
        if path.suffix.lower() == ".afpack":
            self.open_pack(path)
            return
        try:
            project = load_project(path)
            self.replace_sound(project.sound, project.export_settings, arrangement=project.arrangement)
        except (OSError, ValueError) as exc:
            self.fail(str(exc))
            return
        if backup:
            self.path = None
            self.update_title()
            self.statusBar().showMessage("Restored the automatic backup. Save it to keep it.")
            return
        self.mark_saved(path)
        self.remember(path)
        self.statusBar().showMessage(f"Opened {path}")

    def save_project(self):
        return self.write_project(self.path) if self.path else self.save_project_as()

    def save_project_as(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Save project", str(self.path or self.project_name()),
                                                  FILE_FILTER)
        if not filename:
            return False
        path = Path(filename)
        if path.suffix.lower() == ".afpack":
            path = Path(f"{path}.afproj")
        return self.write_project(path if path.suffix else path.with_suffix(".afproj"))

    def write_project(self, path):
        try:
            self.arrangement.collect_plugins()
            self.checkpoint()
            save_project(path, self.project())
        except (OSError, ValueError) as exc:
            self.fail(str(exc))
            return False
        self.mark_saved(path)
        self.remember(path)
        self.statusBar().showMessage(f"Saved {path}")
        return True

    # ---------------------------------------------------------------- recent
    def recent(self):
        try:
            return [str(path) for path in json.loads(self.recent_path.read_text("utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def remember(self, path):
        entries = [str(path), *(entry for entry in self.recent() if entry != str(path))][:RECENT_PROJECTS]
        self.store_recent(entries)

    def store_recent(self, entries):
        try:
            atomic_write(self.recent_path, json.dumps(entries, indent=2).encode())
        except OSError as exc:
            self.statusBar().showMessage(str(exc))

    def fill_recent(self):
        self.recent_menu.clear()
        entries = self.recent()
        for entry in entries:
            path = Path(entry)
            action = self.recent_menu.addAction(path.stem, lambda path=path: self.open_path(path))
            action.setToolTip(entry)
            action.setEnabled(path.is_file())
        if entries:
            self.recent_menu.addSeparator()
        self.recent_menu.addAction("Clear Menu", lambda: self.store_recent([])).setEnabled(bool(entries))

    # -------------------------------------------------------------- autosave
    def autosave(self):
        project = self.project()
        if self.dirty and project is not self.backed_up:
            try:
                save_project(self.autosave_path, project)
                self.backed_up = project
            except OSError as exc:
                self.statusBar().showMessage(f"Automatic backup failed: {exc}")

    def remove_autosave(self):
        if self.session_enabled:
            try:
                self.autosave_path.unlink(missing_ok=True)
            except OSError as exc:
                self.statusBar().showMessage(str(exc))
