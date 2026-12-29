"""Starts the audio engine and talks to it. The engine is a separate program, so a plug-in cannot take the window down."""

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
TIMEOUT = 60
(CREATE, CLOSE, EVENTS, RESPONSE, DROP, GRAPH, COMMAND, RENDER, PLAY, HALT, DEVICES, DEVICE, SOUND, PLUGIN_SCAN,
 PLUGIN_LOAD, PLUGIN_STATE, PLUGIN_EDITOR, PLUGIN_DROP, LATENCY, PLUGIN_PARAMETERS, FEED, FEED_STOP,
 INPUT, DESCRIBE, PANEL, LISTEN, ADVANCE) = range(1, 28)
LEVELS = 148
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
    def __init__(self):
        self.lock = Lock()
        self.numbers, self.instances = count(1), count(1)
        self.answers = {}
        self.readings = {}  # instance: (reading, time of arrival)
        self.failure = None
        self.closed = False
        self.on_failure = None
        self.on_input = None  # called with (InputBlock) on the thread of this connection
        self.device = None  # what the open device reported
        path = binary()
        if not path.is_file():
            raise EngineError("The audio engine is missing. Run python native/build.py.")
        token = secrets.token_hex(32)
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(20)
            self.process = subprocess.Popen(
                [str(path), str(server.getsockname()[1])], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.process.stdin.write(f"{token}\n".encode())
            self.process.stdin.close()
            try:
                self.socket, _ = server.accept()
            except TimeoutError as exc:
                self.process.kill()
                raise EngineError("The audio engine did not start.") from exc
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.socket.settimeout(None)
        if self.receive(4 + len(token)) != struct.pack("<I", MAGIC) + token.encode():
            self.process.kill()
            raise EngineError("Another program answered in place of the audio engine.")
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
                elif status:
                    self.failure = Unpacked(payload).text()
                else:
                    instance, = struct.unpack_from("<Q", payload)
                    self.readings[instance] = np.frombuffer(payload, READING, 1, 8)[0], perf_counter()
        except (OSError, struct.error):
            pass
        crashed = not self.closed
        self.closed = True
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

    def devices(self):
        return json.loads(self.ask(DEVICES).text())

    def open_device(self, driver="", name="", rate=48000, buffer=0, first=0, source=""):
        """Open an output, and the input `source` of the same driver with it."""
        self.device = None
        self.device = json.loads(self.ask(
            DEVICE, Message().text(driver).text(name).text(source).real(rate).whole(buffer, first)).text())
        return self.device

    def describe(self, driver, name, source=False, panel=False):
        """Channel names and buffer sizes of a device. With `panel` its own settings window opens."""
        return json.loads(self.ask(PANEL if panel else DESCRIBE, Message().text(driver).text(name).whole(source), 600).text())

    def advance(self, frames, sound=None):
        """Run the device "Manual" for some frames, record `sound` with it and return what it played."""
        sound = np.zeros((frames, 0), np.float32) if sound is None else np.asarray(sound, np.float32)
        answer = self.ask(ADVANCE, Message().whole(frames, sound.shape[1]).array(sound, "<f4"), 600)
        return np.frombuffer(answer.view, "<f4", answer.whole(), answer.at).reshape(-1, 2)

    def close_device(self):
        self.open_device(rate=0)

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


class Unpacked:
    def __init__(self, data):
        self.view, self.at = data, 0

    def whole(self):
        value, = struct.unpack_from("<q", self.view, self.at)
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
