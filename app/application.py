from contextlib import suppress
from pathlib import Path
import sys
from threading import Thread

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import APP_NAME, data_root
from app.theme import DARK_THEME
from audio.engine_process import shared, shutdown
from audio.stream_cache import cache_for
from gui.icons import application_icon
from gui.main_window import MainWindow
from services.generation import Workstation


def start_engine():
    """Have the engine ready before the first key or Play. A failure is reported when it is needed."""
    try:
        shared()
    except (OSError, ValueError):
        pass


def run(check=False, project=None):
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(application_icon())
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_THEME)
    try:
        window = MainWindow(Workstation(data_root()))
    except (OSError, RuntimeError, ValueError) as exc:
        if check:
            print(str(exc), file=sys.stderr)
        else:
            QMessageBox.critical(None, APP_NAME, str(exc))
        return 1
    window.show()
    if not check:
        Thread(target=start_engine, daemon=True).start()
        window.enable_session()
        window.arrangement.open_midi()
        if project:
            window.open_path(Path(project))
    if check:
        def finish(result):
            window.show_render(result)
            print(f"{window.windowTitle()} desktop render verified", flush=True)
            app.exit(0)

        def fail(message):
            print(message, file=sys.stderr, flush=True)
            app.exit(1)

        def render():
            try:
                sound, settings = window.current()
            except ValueError as exc:
                fail(str(exc))
                return
            window.fail = fail
            def check_render():
                from audio.engine_session import render_arrangement
                from audio.score import engrave, music_xml
                from audio.session import session_tracks
                from models.arrangement import Arrangement

                model = Arrangement()
                track = session_tracks(model, 0, 1, [1], ["Keys"])[0]
                engrave(music_xml(model, track.clips[0]))
                audio = window.workstation.engine.render(sound, settings)
                model.tracks = [track]
                render_arrangement(model, window.workstation.samples, settings)
                return window.preview_result(audio, settings.sample_rate)

            window.start("Checking desktop…", check_render, finish)

        QTimer.singleShot(0, render)
        QTimer.singleShot(30000, lambda: fail("Desktop render timed out."))
    try:
        return app.exec()
    finally:
        shutdown()
        with suppress(OSError):
            cache_for(window.workstation.samples).prune()



