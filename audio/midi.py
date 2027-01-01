import ctypes
import sys

from audio import midi_alsa

LINUX = sys.platform.startswith("linux")
MIDI_DATA = 0x3C3
CALLBACK_FUNCTION = 0x30000
SUSTAIN_PEDAL = 0x40B0  # controller 64 on any channel
NUMBERS = {"modulation": 1, "breath": 2, "expression": 11}
SLIDE = 74  # the controller for the place of a finger along its key (MPE)

FINGER_REST = (0.0, 0.0, 0.5)  # bend, pressure and slide


class InputCaps(ctypes.Structure):
    _fields_ = [("manufacturer", ctypes.c_uint16), ("product", ctypes.c_uint16),
                ("version", ctypes.c_uint32), ("name", ctypes.c_wchar * 32),
                ("support", ctypes.c_uint32)]


class OutputCaps(ctypes.Structure):
    _fields_ = InputCaps._fields_[:-1] + [
        ("technology", ctypes.c_uint16), ("voices", ctypes.c_uint16),
        ("notes", ctypes.c_uint16), ("channel_mask", ctypes.c_uint16),
        ("support", ctypes.c_uint32),
    ]


def decode_note(message):
    status = message & 0xFF
    channel = status & 15
    command = status & 0xF0
    note = (message >> 8) & 127
    value = (message >> 16) & 127
    if command == 0x90:
        return channel, note, value
    if command == 0x80:
        return channel, note, 0
    if command == 0xB0 and note in (120, 123):
        return channel, None, 0
    return None


def decode_poly_pressure(message):
    """Return (channel, note, pressure 0..1) for polyphonic aftertouch (0xA0), or None."""
    if (message & 0xF0) == 0xA0:
        return message & 15, (message >> 8) & 127, ((message >> 16) & 127) / 127
    return None


def decode_wheel(command, first, second):
    """Return (name, value) for the pitch bend wheel, channel aftertouch and the controllers in NUMBERS."""
    if command == 0xE0:
        value = (second << 7 | first) - 8192
        return "pitch_bend", value / (8191 if value > 0 else 8192)
    if command == 0xB0 and first in NUMBERS.values():
        return next(name for name, number in NUMBERS.items() if number == first), second / 127
    if command == 0xD0:
        return "aftertouch", first / 127
    return None


def decode_touch(command, first, second):
    """Return (place in TOUCHES, value) for what a note on its own channel does (MPE)."""
    if command == 0xE0:
        return 0, decode_wheel(command, first, second)[1]
    if command == 0xD0:
        return 1, first / 127
    if command == 0xB0 and first == SLIDE:
        return 2, touch_slide(second)
    return None


def touch_slide(value):
    """64 is the middle."""
    return value / 128 if value <= 64 else 0.5 + (value - 64) / 126


def touch_message(name, channel, value):
    if name == "slide":
        return bytes([0xB0 | channel, SLIDE, round(value * 128 if value <= 0.5 else 64 + (value - 0.5) * 126)])
    return wheel_message("pitch_bend" if name == "bend" else "aftertouch", channel, value)


def wheel_message(name, channel, value):
    if name == "aftertouch":
        return bytes([0xD0 | channel, round(max(0, value) * 127)])
    if name in NUMBERS:
        return bytes([0xB0 | channel, NUMBERS[name], round(max(0, value) * 127)])
    number = 8192 + round(value * (8191 if value > 0 else 8192))
    return bytes([0xE0 | channel, number & 127, number >> 7])


def input_ports():
    return midi_alsa.ports(midi_alsa.SOURCE) if LINUX else _ports("midiIn", InputCaps)


def output_ports():
    return midi_alsa.ports(midi_alsa.TARGET) if LINUX else _ports("midiOut", OutputCaps)


def _ports(direction, caps_type):
    if sys.platform != "win32":
        return []
    driver = ctypes.WinDLL("winmm")
    count = getattr(driver, f"{direction}GetNumDevs")
    capabilities = getattr(driver, f"{direction}GetDevCapsW")
    capabilities.argtypes = [ctypes.c_size_t, ctypes.POINTER(caps_type), ctypes.c_uint]
    ports = []
    for index in range(count()):
        caps = caps_type()
        if capabilities(index, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            ports.append((index, caps.name))
    return ports


def named_ports(ports):
    names = {}
    for index, name in ports:
        label = name
        number = 1
        while label in names:
            number += 1
            label = f"{name} ({number})"
        names[label] = index
    return names


def resolve_port(name, ports):
    device = named_ports(ports).get(name)
    if device is None:
        raise OSError(f"MIDI device is unavailable: {name}")
    return device


def note_message(channel, note, velocity):
    status = 0x90 if velocity else 0x80
    return (status | (channel - 1)) | (note << 8) | (velocity << 16)


class WindowsOutput:
    def __init__(self, device):
        self.driver = ctypes.WinDLL("winmm")
        self.handle = ctypes.c_void_p()
        self.driver.midiOutOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint,
                                          ctypes.c_size_t, ctypes.c_size_t, ctypes.c_uint32]
        self.driver.midiOutShortMsg.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.driver.midiOutReset.argtypes = [ctypes.c_void_p]
        self.driver.midiOutClose.argtypes = [ctypes.c_void_p]
        code = self.driver.midiOutOpen(ctypes.byref(self.handle), device, 0, 0, 0)
        if code:
            raise OSError(f"Could not open MIDI output (Windows code {code}).")

    def send(self, message):
        if code := self.driver.midiOutShortMsg(self.handle, message):
            raise OSError(f"Could not send MIDI note (Windows code {code}).")

    def reset(self):
        self.driver.midiOutReset(self.handle)

    def close(self):
        self.driver.midiOutClose(self.handle)


class WindowsInput:
    def __init__(self, device, receive):
        self.driver = ctypes.WinDLL("winmm")
        self.handle = ctypes.c_void_p()
        callback = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint,
                                      ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t)
        self.callback = callback(lambda _handle, kind, _instance, message, _time: receive(message) if kind == MIDI_DATA else None)
        code = self.driver.midiInOpen(ctypes.byref(self.handle), ctypes.c_uint(device),
                                      ctypes.cast(self.callback, ctypes.c_void_p), ctypes.c_size_t(0),
                                      ctypes.c_uint(CALLBACK_FUNCTION))
        if code:
            raise OSError(f"Could not open MIDI input (Windows code {code}).")
        code = self.driver.midiInStart(self.handle)
        if code:
            self.close()
            raise OSError(f"Could not start MIDI input (Windows code {code}).")

    def close(self):
        self.driver.midiInStop(self.handle)
        self.driver.midiInReset(self.handle)
        self.driver.midiInClose(self.handle)


def supported():
    if not LINUX and sys.platform != "win32":
        raise OSError("MIDI devices are available on Windows and Linux.")


class MidiOutput:
    def __init__(self, device, channel):
        supported()
        self.port = (midi_alsa.AlsaOutput if LINUX else WindowsOutput)(device)
        self.channel = channel
        self.held = {}

    def note(self, source, note, velocity):
        # A pitch stays active while any live source or take note still holds it.
        if velocity:
            sources = self.held.setdefault(note, set())
            if not sources:
                self.send(note, velocity)
            elif source in sources and len(sources) == 1:
                self.send(note, 0)
                self.send(note, velocity)
            sources.add(source)
        elif (sources := self.held.get(note)) and source in sources:
            if len(sources) == 1:
                self.send(note, 0)
                del self.held[note]
            else:
                sources.remove(source)

    def send(self, note, velocity):
        self.port.send(note_message(self.channel, note, velocity))

    def close(self):
        if self.port:
            try:
                for note in self.held:
                    self.send(note, 0)
            except OSError:
                self.port.reset()
            finally:
                self.port.close()
                self.port = None
        self.held.clear()


def take_events(notes):
    events = []
    for source, note in enumerate(notes):
        events.append((note.start, note.velocity, source, note.note))
        events.append((note.start + note.duration, 0, source, note.note))
    # At an exact boundary release the previous note before starting the next.
    return sorted(events, key=lambda event: (event[0], bool(event[1])))


class MidiInput:
    touch = None  # see __init__
    controller = None  # called with (channel, number, 0 to 127) first; True means that it is used up
    control = None  # called with ("pitch_bend", -1 to 1) or (another of CONTROLS, 0 to 1)
    cc = None  # called with (channel, controller, value 0 to 1) for any CC except 120/123
    poly_pressure = None  # called with (channel, note, pressure 0 to 1) for 0xA0

    raw = None  # optional callback(message) -> bool; returning True consumes the message (e.g. MCU)

    def __init__(self, device, enqueue, control=None, controller=None, touch=None, cc=None, poly_pressure=None, raw=None):
        """With `touch` the keyboard sends MPE: every note has a channel of its own, and `touch` is called with (key, bend from
        -1 to 1 for 48 semitones, pressure, slide) whenever its finger moves. Channel 1 is for all notes."""
        supported()
        self.touch = touch
        self.fingers = {}  # {channel: [bend, pressure, slide]}
        self.controller = controller
        self.active = set()
        self.sustained = {}  # {channel: released keys that the pedal still holds}
        self.enqueue = enqueue
        self.control = control
        self.cc = cc
        self.poly_pressure = poly_pressure
        self.raw = raw
        self.port = (midi_alsa.AlsaInput if LINUX else WindowsInput)(device, self.receive)

    def receive(self, message):
        """Called on the thread of the driver with status | first << 8 | second << 16."""
        if self.raw is not None and self.raw(message):
            return
        if (poly := decode_poly_pressure(message)) is not None:
            if self.poly_pressure is not None:
                self.poly_pressure(*poly)
            return
        if self.cc is not None and (message & 0xF0) == 0xB0 and not (self.touch is not None and message & 15):
            controller = (message >> 8) & 127
            if controller not in (120, 123):
                self.cc(message & 15, controller, ((message >> 16) & 127) / 127)
        if message & 0xFFF0 == SUSTAIN_PEDAL:
            self.press_pedal(self.pedal_of(message & 15), (message >> 16) & 127 >= 64)
            return
        if self.touch is not None and message & 15 and self.move_finger(message):
            return
        number = (message >> 8) & 127
        if message & 0xF0 == 0xB0 and number < 120 and self.controller is not None and (
                self.controller(message & 15, number, (message >> 16) & 127)):
            return
        wheel = decode_wheel(message & 0xF0, (message >> 8) & 127, (message >> 16) & 127)
        if wheel is not None:
            if self.control is not None:
                self.control(*wheel)
            return
        result = decode_note(message)
        if result is None:
            return
        channel, note, velocity = result
        if note is None:
            self.sustained.pop(self.pedal_of(channel), None)
            for key in tuple(self.active):
                if key[1] == channel or (self.touch is not None and not channel):
                    self.enqueue(key, key[2], 0)
                    self.active.discard(key)
            return
        key, pedal = ("midi", channel, note), self.pedal_of(channel)
        if velocity:
            self.active.add(key)
            if key in self.sustained.get(pedal, ()):
                self.sustained[pedal].discard(key)
                self.enqueue(key, note, 0)
        elif pedal in self.sustained:
            self.sustained[pedal].add(key)
            return
        else:
            self.active.discard(key)
        if velocity and self.touch is not None:
            self.touch(key, *self.fingers.get(channel, FINGER_REST))
        self.enqueue(key, note, velocity)

    def pedal_of(self, channel):
        return 0 if self.touch is not None else channel

    def move_finger(self, message):
        """Follow what a single note does. True when the message belongs to it."""
        channel, command, first, second = message & 15, message & 0xF0, (message >> 8) & 127, (message >> 16) & 127
        move = decode_touch(command, first, second)
        if move is None:
            return False
        finger = self.fingers.setdefault(channel, list(FINGER_REST))
        finger[move[0]] = move[1]
        for key in tuple(self.active):
            if key[1] == channel:
                self.touch(key, *finger)
        return True

    def press_pedal(self, channel, down):
        if down:
            self.sustained.setdefault(channel, set())
            return
        for key in self.sustained.pop(channel, ()):
            self.active.discard(key)
            self.enqueue(key, key[2], 0)

    def close(self):
        if self.port:
            self.port.close()
            self.port = None
        for key in self.active:
            self.enqueue(key, key[2], 0)
        self.active.clear()
