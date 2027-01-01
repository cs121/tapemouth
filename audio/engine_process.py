"""Starts the audio engine and talks to it. The engine is a separate program, so a plug-in cannot take the window down."""

from collections import deque
from contextlib import contextmanager
from itertools import count
import json
import os
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import sys
from threading import Event, Lock, Thread
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
NAME = "aether-engine.exe" if os.name == "nt" else "aether-engine"
MAGIC = 0x41455247
PROTOCOL_VERSION = 5
TIMEOUT = 60
(CREATE, CLOSE, EVENTS, RESPONSE, DROP, GRAPH, COMMAND, RENDER, PLAY, HALT, DEVICES, DEVICE, SOUND, PLUGIN_SCAN,
 PLUGIN_LOAD, PLUGIN_STATE, PLUGIN_EDITOR, PLUGIN_DROP, LATENCY, PLUGIN_PARAMETERS, FEED, FEED_STOP,
 INPUT, DESCRIBE, PANEL, LISTEN, ADVANCE, SAMPLES, WAVETABLE, PLUGIN_PROGRAM, INSPECT,
 RECORD_START, RECORD_STOP, PATCH, PERF, PING) = range(1, 37)
TOUCH = np.dtype([("plugin", "<u8"), ("what", "<i8"), ("control", "<i8"), ("value", "<f8")])
BEGIN, CHANGE, END, LATENCY_CHANGED = range(4)  # what happened in the window of a plug-in
LEVELS = 548
READING = np.dtype([("version", "<u8"), ("calls", "<u8"), ("underruns", "<u8"), ("position", "<i8"), ("preroll", "<i8"),
                    ("first", "<i8"), ("last", "<i8"), ("processed", "<i8"), ("loop", "<i4"), ("finished", "<i4"),
                    ("playing", "<i4"), ("load", "<f4"), ("levels", "<f4", LEVELS)])


class EngineError(ValueError):
    """The engine refused a request or has stopped."""


def binary():
    if getattr(sys, "frozen", False):
        return ROOT / "native" / NAME
    folder = ROOT / "build" / "engine" / "aether-engine_artefacts"
    return next((path for path in (folder / "Release" / NAME, folder / NAME) if path.is_file()), folder / "Release" / NAME)


def environment():
    """On Linux a package puts its own libraries first. Plug-ins need the ones of the system."""
    values = dict(os.environ)
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        values.pop("LD_LIBRARY_PATH", None)
        if original := values.pop("LD_LIBRARY_PATH_ORIG", None):
            values["LD_LIBRARY_PATH"] = original
    return values


def available():
    return binary().is_file()


class Message:
    """Values in the order in which native/session.h reads them."""

    def __init__(self):
        self.parts = []

    def whole(self, *values):
        self.parts.append(struct.pack(f"<{len(values)}q", *map(int, values)))
        return self

    def key(self, *values):
        self.parts.append(struct.pack(f"<{len(values)}Q", *values))
        return self

    def real(self, *values):
        self.parts.append(struct.pack(f"<{len(values)}d", *values))
        return self

    def text(self, value):
        data = str(value).encode()
        self.whole(len(data)).parts.append(data)
        return self

    def data(self, value):
        self.whole(len(value)).parts.append(bytes(value))
        return self

    def array(self, values, dtype, width=1):
        data = np.ascontiguousarray(values, dtype=dtype)
        self.whole(data.size // width).parts.append(data.tobytes())
        return self

    def curve(self, frames, values):
        return self.array(np.column_stack((frames, values)) if len(frames) else (), "<f8", 2)

    def join(self):
        return b"".join(self.parts)


class EngineProcess:
    def __init__(self, quiet=False):
        self.quiet = quiet  # a crash of this process is nothing the user has to hear about
        self.lock = Lock()
        self.counting, self.long_requests = Lock(), 0
        self.numbers, self.instances = count(1), count(1)
        self.answers = {}
        self.readings = {}  # instance: (reading, time of arrival)
        self.failure = None
        self.closed = False
        self.on_failure = None
        self.on_input = None  # called with (InputBlock) on the thread of this connection
        self.on_record_status = None  # called with (RecordStatus) while recording natively in C++
        self.device = None  # what the open device reported
        self.opened = None  # the settings it was opened with, None once it has to be opened again
        self.last_words = b""  # what the engine wrote when it crashed
        self.touches = deque(maxlen=4096)  # (plug-in, what, control, value) until the application looks
        self.loss = None  # why the device stopped, until the application has reacted
        self.transport_toggles = 0
        self.shortcuts = deque(maxlen=128)
        path = binary()
        if not path.is_file():
            raise EngineError("The audio engine is missing. Run python native/build.py.")
        token = secrets.token_hex(32)
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(20)
            self.process = subprocess.Popen(
                [str(path), str(server.getsockname()[1])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=environment(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.process.stdin.write(f"{token}\n".encode())
            self.process.stdin.close()
            self.output = Thread(target=self.read_output, name="AetherForge engine output", daemon=True)
            self.output.start()
            try:
                self.socket, _ = server.accept()
            except TimeoutError as exc:
                self.process.kill()
                raise EngineError("The audio engine did not start.") from exc
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.socket.settimeout(None)
        handshake = self.receive(8 + len(token))
        magic, version = struct.unpack_from("<II", handshake, 0)
        if magic != MAGIC or handshake[8:] != token.encode():
            self.process.kill()
            raise EngineError("Another program answered in place of the audio engine.")
        if version != PROTOCOL_VERSION:
            self.process.kill()
            raise EngineError(
                f"Audio engine binary is out of date (protocol {version}, expected {PROTOCOL_VERSION}). "
                "Run python native/build.py."
            )
        self.thread = Thread(target=self.listen, name="AetherForge engine", daemon=True)
        self.thread.start()

    @property
    def alive(self):
        return not self.closed and self.process.poll() is None

    def receive(self, size):
        data = bytearray(size)
        view, got = memoryview(data), 0
        while got < size:
            read = self.socket.recv_into(view[got:])
            if not read:
                raise ConnectionError("The audio engine closed the connection.")
            got += read
        return bytes(data)

    def read_output(self):
        """Plug-ins may write here as well, so the pipe is always emptied."""
        for line in self.process.stdout:
            if line.startswith(b"crash "):
                self.last_words = line

    def listen(self):
        try:
            while True:
                size, number, status = struct.unpack("<IIB", self.receive(9))
                payload = self.receive(size)
                if number:
                    entry = self.answers.pop(number, None)
                    if entry is not None:
                        entry[1:] = status, payload
                        entry[0].set()
                elif status == 2:
                    if self.on_input is not None:
                        self.on_input(InputBlock(payload))
                elif status == 3:
                    self.opened, self.loss = None, Unpacked(payload).text()
                elif status == 4:
                    self.touches.extend(np.frombuffer(payload, TOUCH).tolist())
                elif status == 5:
                    if self.on_record_status is not None:
                        self.on_record_status(RecordStatus(payload))
                elif status == 6:
                    code = struct.unpack_from("<q", payload)[0] if len(payload) >= 8 else 0
                    if code == 0:
                        self.transport_toggles += 1
                    self.shortcuts.append(int(code))
                elif status:
                    self.failure = Unpacked(payload).text()
                else:
                    instance, = struct.unpack_from("<Q", payload)
                    self.readings[instance] = np.frombuffer(payload, READING, 1, 8)[0], perf_counter()
        except (OSError, struct.error):
            pass
        crashed = not self.closed
        self.closed = True
        if crashed and not self.quiet:
            self.output.join(2)
            report_crash(self.last_words)
        for entry in list(self.answers.values()):
            entry[0].set()
        if crashed and self.on_failure:
            self.on_failure()

    def send(self, request, message, number=0):
        body = message.join() if isinstance(message, Message) else message
        with self.lock:
            if self.closed:
                raise EngineError("The audio engine has stopped.")
            try:
                self.socket.sendall(struct.pack("<III", len(body), number, request) + body)
            except OSError as exc:
                raise EngineError("The audio engine has stopped.") from exc

    def ask(self, request, message=None, timeout=TIMEOUT):
        number, entry = next(self.numbers) & 0xFFFFFFFF, [Event(), None, b""]
        self.answers[number] = entry
        self.send(request, message or Message(), number)
        if not entry[0].wait(timeout):
            self.answers.pop(number, None)
            raise EngineError("The audio engine does not answer.")
        if entry[1] is None:
            raise EngineError("The audio engine stopped while it was working.")
        if entry[1]:
            raise EngineError(Unpacked(entry[2]).text())
        return Unpacked(entry[2])

    @contextmanager
    def long_request(self):
        """While a plug-in loads or builds its window, no other plug-in answers."""
        with self.counting:
            self.long_requests += 1
        try:
            yield
        finally:
            with self.counting:
                self.long_requests -= 1

    def devices(self):
        return json.loads(self.ask(DEVICES).text())

    def open_device(self, driver="", name="", rate=48000, buffer=0, first=0, source="", wide=False):
        """Open an output, and the input `source` of the same driver with it. `wide` opens every output for hardware inserts."""
        self.device = self.opened = None  # a loss stays until the application has seen it
        self.device = json.loads(self.ask(
            DEVICE, Message().text(driver).text(name).text(source).real(rate).whole(buffer, first, wide)).text())
        return self.device

    def describe(self, driver, name, source=False, panel=False):
        """Channel names and buffer sizes of a device. With `panel` its own settings window opens."""
        return json.loads(self.ask(PANEL if panel else DESCRIBE, Message().text(driver).text(name).whole(source), 600).text())

    def advance(self, frames, sound=None, output_channels=None):
        """Run the device "Manual" for some frames, record `sound` with it and return what it played."""
        sound = np.zeros((frames, 0), np.float32) if sound is None else np.asarray(sound, np.float32)
        message = Message().whole(frames, sound.shape[1]).array(sound, "<f4")
        if output_channels is None:
            output_channels = (self.device or {}).get("open_outputs", 2)
        answer = self.ask(ADVANCE, message.whole(output_channels), 600)
        return np.frombuffer(answer.view, "<f4", answer.whole(), answer.at).reshape(-1, output_channels)

    def close_device(self):
        self.open_device(rate=0)

    def kill(self):
        self.closed = True
        self.process.kill()
        self.process.wait(5)

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            self.process.kill()


class InputBlock:
    """Recorded samples and the song position at which their first frame reached the engine."""

    def __init__(self, payload):
        stamp, song, rolling, self.lost, width, count = struct.unpack_from("<6q", payload)
        self.data = np.frombuffer(payload, "<f4", count, 48).reshape(-1, width)
        self.end = stamp, song, bool(rolling)


class RecordStatus:
    """Progress and per-channel peak snapshot from the C++ WAV writer."""

    def __init__(self, payload):
        unpacked = Unpacked(payload)
        self.frames = unpacked.whole()
        self.has_begin = bool(unpacked.whole())
        self.begin = unpacked.real()
        self.overflow = bool(unpacked.whole())
        self.problem = unpacked.text()
        width = unpacked.whole()
        self.peaks = np.frombuffer(unpacked.view, "<f4", width, unpacked.at).copy()


class Unpacked:
    def __init__(self, data):
        self.view, self.at = data, 0

    def whole(self):
        value, = struct.unpack_from("<q", self.view, self.at)
        self.at += 8
        return value

    def real(self):
        value, = struct.unpack_from("<d", self.view, self.at)
        self.at += 8
        return value

    def data(self):
        size = self.whole()
        self.at += size
        return bytes(self.view[self.at - size:self.at])

    def text(self):
        return self.data().decode(errors="replace")


_shared = None
_guard = Lock()


_crash = None


def report_crash(words):
    """Remember the number of the plug-in (0 if unknown) and the file in which the engine crashed."""
    global _crash
    parts = words.decode(errors="replace").strip().split(" ", 2)
    _crash = (int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0), parts[2] if len(parts) > 2 else ""


def last_crash():
    """The crash since the last call, or None."""
    global _crash
    crash, _crash = _crash, None
    return crash


def device_loss():
    """Why the audio device stopped since the last call, or None. Never starts the engine."""
    process = _shared
    if process is None or process.loss is None:
        return None
    loss, process.loss = process.loss, None
    return loss


def plugin_touches():
    """What the user did in the windows of plug-ins since the last call. Never starts the engine."""
    process, found = _shared, []
    while process is not None and process.touches:
        found.append(process.touches.popleft())
    return found


def transport_toggle_requested():
    """True if a VST3 plug-in window requested Play/Stop via Spacebar since the last call."""
    process = _shared
    if process is None or process.transport_toggles <= 0:
        return False
    process.transport_toggles -= 1
    shortcuts = getattr(process, "shortcuts", None)
    if shortcuts and shortcuts[0] == 0:
        shortcuts.popleft()
    return True


def plugin_shortcuts():
    """Drain shortcut action codes forwarded from VST3 plug-in windows.
    Codes: 0=Play/Stop, 1=Record, 2=Cycle, 3=Undo, 4=Redo, 5=Save."""
    process, found = _shared, []
    shortcuts = getattr(process, "shortcuts", None)
    while process is not None and shortcuts:
        code = shortcuts.popleft()
        if code == 0 and process.transport_toggles > 0:
            process.transport_toggles -= 1
        found.append(code)
    return found


def shared():
    """The engine of this application. It is started again after a crash."""
    global _shared
    with _guard:
        if _shared is None or not _shared.alive:
            _shared = EngineProcess()
        return _shared


def shutdown():
    global _shared
    with _guard:
        if _shared is not None:
            _shared.close()
            _shared = None
