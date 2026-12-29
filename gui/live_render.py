from threading import Event

from PySide6.QtCore import QObject, QTimer, Qt

from gui.worker import Worker


class LiveRender(QObject):
    """Debounce changes and publish only the last requested render."""

    def __init__(self, parent, pool, on_error):
        super().__init__(parent)
        self.pool = pool
        self.on_error = on_error
        self.pending = None
        self.worker = None
        self.cancelled = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.urgent = False
        self.timer.timeout.connect(self.start)

    def request(self, render, publish, urgent=False):
        """`urgent` changes take milliseconds. They start at once and are never cancelled by the next one."""
        self.pending = render, publish
        if self.cancelled is not None and not (urgent and self.urgent):
            self.cancelled.set()
        self.urgent = urgent
        self.timer.start(0 if urgent else 100)

    def cancel(self):
        self.timer.stop()
        self.pending = None
        if self.cancelled is not None:
            self.cancelled.set()

    def start(self):
        if self.worker is not None or self.pending is None:
            return
        render, publish = self.pending
        self.pending = None
        self.cancelled = cancelled = Event()
        worker = Worker(lambda: (publish, render(cancelled.is_set)))
        worker.signals.result.connect(self.finish, Qt.ConnectionType.QueuedConnection)
        worker.signals.error.connect(self.failed, Qt.ConnectionType.QueuedConnection)
        self.worker = worker
        self.pool.start(worker)

    def finish(self, result=None, error=None):
        cancelled = self.cancelled.is_set()
        self.worker = self.cancelled = None
        if not cancelled:
            if error is not None:
                self.on_error(error)
            else:
                publish, value = result
                publish(value)
        if not self.timer.isActive():
            self.start()

    def failed(self, message):
        self.finish(error=message)
