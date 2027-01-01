from contextlib import suppress
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
from threading import Thread

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from app.config import APP_NAME, VERSION, data_root
from app.theme import DARK_THEME
from audio.engine_process import shared, shutdown
from audio.stream_cache import cache_for
from gui.icons import application_icon
from gui.main_window import MainWindow
from services.generation import Workstation

_LOGGER_NAME = "tapemouth"
_LOG_FILE_MARKER = "_tapemouth_rotating_log"
_PREV_EXCEPTHOOK = None
_EXCEPTHOOK_INSTALLED = False


def configure_logging(root: Path) -> Path:
    """Configure rotating file logging and safe stdio/excepthook for windowed builds."""
    global _PREV_EXCEPTHOOK, _EXCEPTHOOK_INSTALLED
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    log_dir = Path(root) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = (log_dir / "tapemouth.log").resolve()

    root_logger = logging.getLogger()
    root_logger.setLevel(min(root_logger.level or logging.INFO, logging.INFO))
    already = any(
        getattr(h, _LOG_FILE_MARKER, False) and Path(getattr(h, "baseFilename", "")).resolve() == log_path
        for h in root_logger.handlers
    )
    if not already:
        handler = RotatingFileHandler(log_path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        setattr(handler, _LOG_FILE_MARKER, True)
        root_logger.addHandler(handler)

    if not _EXCEPTHOOK_INSTALLED:
        _PREV_EXCEPTHOOK = sys.excepthook

        def _handle_exception(exc_type, exc_value, exc_tb):
            logging.getLogger(_LOGGER_NAME).critical(
                "Unhandled exception", exc_info=(exc_type, exc_value, exc_tb)
            )
            if _PREV_EXCEPTHOOK is not None:
                _PREV_EXCEPTHOOK(exc_type, exc_value, exc_tb)

        sys.excepthook = _handle_exception
        _EXCEPTHOOK_INSTALLED = True

    logging.getLogger(_LOGGER_NAME).info("Starting %s %s", APP_NAME, VERSION)
    return log_path


def start_engine():
    """Have the engine ready before the first key or Play. A failure is reported when it is needed."""
    try:
        shared()
    except (OSError, ValueError):
        pass


def run(check=False, project=None):
    configure_logging(data_root())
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
        QTimer.singleShot(500, window.arrangement.library.welcome)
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



