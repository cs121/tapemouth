"""MIDI devices of Linux through the ALSA sequencer, which also shows other programs and lets several share a keyboard."""

import ctypes
import os
import select
from threading import Thread

READ, WRITE, SUBSCRIBE_READ, SUBSCRIBE_WRITE, NO_EXPORT = 1, 2, 1 << 5, 1 << 6, 1 << 7
SOURCE, TARGET = READ | SUBSCRIBE_READ, WRITE | SUBSCRIBE_WRITE
APPLICATION = 1 << 1 | 1 << 20  # a general MIDI port of a program
SUBSCRIBERS, UNKNOWN, DIRECT = 254, 253, 253


class Event(ctypes.Structure):
    """snd_seq_event_t. The library fills in and reads `data`."""

    _fields_ = [("type", ctypes.c_uint8), ("flags", ctypes.c_uint8), ("tag", ctypes.c_uint8), ("queue", ctypes.c_uint8),
                ("time", ctypes.c_uint32 * 2), ("source", ctypes.c_uint8 * 2), ("target", ctypes.c_uint8 * 2),
                ("data", ctypes.c_uint32 * 3)]


class Alsa:
    """The functions of libasound. A failed call raises OSError."""

    def __init__(self):
        self.library = ctypes.CDLL("libasound.so.2")
        self.library.snd_strerror.restype = ctypes.c_char_p
        for name in ("client_info_get_name", "port_info_get_name"):
            getattr(self.library, f"snd_seq_{name}").restype = ctypes.c_char_p

    def __getattr__(self, name):
        function = getattr(self.library, f"snd_{name}")

        def call(*values):
            result = function(*values)
            if isinstance(result, int) and result < 0:
                raise OSError(-result, self.library.snd_strerror(result).decode())
            return result

        return call


class Sequencer:
    """A client of the sequencer with one port."""

    def __init__(self, capabilities, name="Tapemouth"):
        self.alsa, self.handle, self.coder = Alsa(), ctypes.c_void_p(), ctypes.c_void_p()
        self.alsa.seq_open(ctypes.byref(self.handle), b"default", 3, 1)  # both directions, without waiting
        try:
            self.alsa.seq_set_client_name(self.handle, name.encode())
            self.port = self.alsa.seq_create_simple_port(self.handle, name.encode(), capabilities, APPLICATION)
            self.alsa.midi_event_new(ctypes.c_size_t(256), ctypes.byref(self.coder))
            self.alsa.library.snd_midi_event_no_status(self.coder, 1)  # every message with its status byte
        except OSError:
            self.close()
            raise

    def close(self):
        if self.coder:
            self.alsa.library.snd_midi_event_free(self.coder)
            self.coder = ctypes.c_void_p()
        if self.handle:
            self.alsa.library.snd_seq_close(self.handle)
            self.handle = ctypes.c_void_p()

    def send(self, message):
        """To everyone who listens to the port, without a queue."""
        event, data = Event(), (ctypes.c_uint8 * 3)(*message.to_bytes(3, "little"))
        self.alsa.library.snd_midi_event_reset_encode(self.coder)
        self.alsa.midi_event_encode(self.coder, data, ctypes.c_long(3), ctypes.byref(event))
        event.queue, event.source[1], event.target[0], event.target[1] = DIRECT, self.port, SUBSCRIBERS, UNKNOWN
        self.alsa.seq_event_output_direct(self.handle, ctypes.byref(event))

    def ports(self, capabilities):
        """Return [(address, name)] of the devices and programs that offer all of `capabilities`."""
        found, alsa, own = [], self.alsa, self.alsa.seq_client_id(self.handle)
        client, port = ctypes.c_void_p(), ctypes.c_void_p()
        alsa.seq_client_info_malloc(ctypes.byref(client))
        alsa.seq_port_info_malloc(ctypes.byref(port))
        try:
            alsa.library.snd_seq_client_info_set_client(client, -1)
            while alsa.library.snd_seq_query_next_client(self.handle, client) >= 0:
                number = alsa.seq_client_info_get_client(client)
                if number in (0, own):  # 0 is the clock of the system
                    continue
                alsa.library.snd_seq_port_info_set_client(port, number)
                alsa.library.snd_seq_port_info_set_port(port, -1)
                while alsa.library.snd_seq_query_next_port(self.handle, port) >= 0:
                    offered = alsa.seq_port_info_get_capability(port)
                    if offered & capabilities == capabilities and not offered & NO_EXPORT:
                        name = alsa.seq_port_info_get_name(port).decode(errors="replace")
                        maker = alsa.seq_client_info_get_name(client).decode(errors="replace")
                        found.append((number << 8 | alsa.seq_port_info_get_port(port),
                                      name if name.startswith(maker) else f"{maker} {name}"))
        finally:
            alsa.library.snd_seq_client_info_free(client)
            alsa.library.snd_seq_port_info_free(port)
        return found


def ports(capabilities):
    """Nothing on a computer without the sequencer."""
    try:
        sequencer = Sequencer(WRITE | NO_EXPORT)
    except OSError:
        return []
    try:
        return sequencer.ports(capabilities)
    finally:
        sequencer.close()


class AlsaInput:
    """Calls `receive` on a thread of its own with each message as status | first << 8 | second << 16."""

    def __init__(self, device, receive):
        self.receive = receive
        self.sequencer = Sequencer(WRITE | NO_EXPORT)
        try:
            self.sequencer.alsa.seq_connect_from(self.sequencer.handle, self.sequencer.port, device >> 8, device & 255)
        except OSError:
            self.sequencer.close()
            raise
        self.wake, self.waker = os.pipe()
        self.thread = Thread(target=self.listen, name="AetherForge MIDI", daemon=True)
        self.thread.start()

    def listen(self):
        library, handle, ready = self.sequencer.alsa.library, self.sequencer.handle, select.POLLIN
        size = library.snd_seq_poll_descriptors_count(handle, ready)
        descriptors = (ctypes.c_uint64 * size)()  # struct pollfd: the number of the file comes first
        library.snd_seq_poll_descriptors(handle, descriptors, size, ready)
        waiting = select.poll()
        waiting.register(self.wake, ready)
        for descriptor in descriptors:
            waiting.register(descriptor & 0xFFFFFFFF, ready)
        event, data = ctypes.POINTER(Event)(), (ctypes.c_uint8 * 256)()
        while self.wake not in dict(waiting.poll()):
            while library.snd_seq_event_input(handle, ctypes.byref(event)) >= 0:
                length = library.snd_midi_event_decode(self.sequencer.coder, data, ctypes.c_long(256), event)
                if 0 < length <= 3:  # no system exclusive data
                    self.receive(sum(data[i] << 8 * i for i in range(length)))

    def close(self):
        os.write(self.waker, b"x")
        self.thread.join()
        os.close(self.wake)
        os.close(self.waker)
        self.sequencer.close()


class AlsaOutput:
    def __init__(self, device):
        self.sequencer = Sequencer(READ | NO_EXPORT)
        try:
            self.sequencer.alsa.seq_connect_to(self.sequencer.handle, self.sequencer.port, device >> 8, device & 255)
        except OSError:
            self.sequencer.close()
            raise

    def send(self, message):
        self.sequencer.send(message)

    def reset(self):
        for channel in range(16):
            self.send(0xB0 | channel | 123 << 8)  # all notes off

    def close(self):
        self.sequencer.close()
