"""Mackie Control Universal (MCU) surface support for faders, pans, track switches and transport."""

from PySide6.QtCore import QObject

from gui.controls import fader_db


class McuController(QObject):
    """Translates incoming MCU MIDI short messages into Tapemouth mixer and transport actions."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.enabled = False
        self.bank_offset = 0
        self._gesture_token = object()

    @staticmethod
    def is_mcu_message(message):
        """Return True if a packed MIDI short message matches an MCU surface control."""
        status = message & 0xFF
        cmd = status & 0xF0
        ch = status & 0x0F
        data1 = (message >> 8) & 0x7F
        if cmd == 0xE0 and ch <= 8:
            return True
        if cmd == 0x90 and ch == 0 and (data1 <= 31 or data1 in (46, 47, 48, 49, 86, 91, 92, 93, 94, 95)):
            return True
        if cmd == 0xB0 and ch == 0 and 16 <= data1 <= 23:
            return True
        return False

    def handle_message(self, status, data1, data2):
        """Apply a decoded MCU MIDI message on the GUI thread."""
        if not self.enabled:
            return False
        cmd = status & 0xF0
        ch = status & 0x0F
        view = self.view
        tracks = view.model.tracks

        if cmd == 0xE0 and ch <= 8:
            value14 = (data2 << 7) | data1
            fraction = max(0.0, min(1.0, value14 / 16383.0))
            db = float(fader_db(fraction))
            if ch == 8:
                view.set_mix_value(None, "master_db", db, self._gesture_token)
                return True
            row = self.bank_offset + ch
            if 0 <= row < len(tracks):
                view.set_mix_value(row, "gain_db", db, self._gesture_token)
            return True

        if cmd == 0xB0 and ch == 0 and 16 <= data1 <= 23:
            row = self.bank_offset + (data1 - 16)
            if 0 <= row < len(tracks):
                steps = data2 & 0x3F
                if steps == 0:
                    return True
                direction = -1.0 if (data2 & 0x40) else 1.0
                pan = max(-1.0, min(1.0, tracks[row].pan + direction * steps * 0.04))
                view.set_mix_value(row, "pan", pan, self._gesture_token)
            return True

        if cmd == 0x90 and ch == 0 and data2 > 0:
            if 0 <= data1 <= 7:
                row = self.bank_offset + data1
                if 0 <= row < len(tracks):
                    view.toggle_arm(row)
                return True
            if 8 <= data1 <= 15:
                row = self.bank_offset + (data1 - 8)
                if 0 <= row < len(tracks):
                    view.toggle(row, "solo")
                return True
            if 16 <= data1 <= 23:
                row = self.bank_offset + (data1 - 16)
                if 0 <= row < len(tracks):
                    view.toggle(row, "mute")
                return True
            if 24 <= data1 <= 31:
                row = self.bank_offset + (data1 - 24)
                if 0 <= row < len(tracks):
                    view.select(row, -1)
                return True
            if data1 == 46:
                self.bank_offset = max(0, self.bank_offset - 8)
                view.window.statusBar().showMessage(f"MCU Bank: tracks {self.bank_offset + 1}–{self.bank_offset + 8}")
                return True
            if data1 == 47:
                max_offset = max(0, len(tracks) - 8)
                self.bank_offset = min(max_offset, self.bank_offset + 8)
                view.window.statusBar().showMessage(f"MCU Bank: tracks {self.bank_offset + 1}–{self.bank_offset + 8}")
                return True
            if data1 == 48:
                self.bank_offset = max(0, self.bank_offset - 1)
                return True
            if data1 == 49:
                self.bank_offset = min(max(0, len(tracks) - 1), self.bank_offset + 1)
                return True
            if data1 == 86:
                view.toggle_cycle()
                return True
            if data1 == 91:
                view.step_bar(-1)
                return True
            if data1 == 92:
                view.step_bar(1)
                return True
            if data1 == 93:
                view.stop_or_rewind()
                return True
            if data1 == 94:
                view.window.toggle_play()
                return True
            if data1 == 95:
                view.record()
                return True
        return False
