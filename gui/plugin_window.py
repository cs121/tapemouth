"""Floating plug-in windows: header with power, settings, compare and copy; graph and knobs below."""

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget,
)

from audio.dynamics import eq_response
from audio.engine_process import EngineError
from gui.automation_writing import automation_mode
from gui.chrome import clear
from gui.effect_body import EffectBody
from gui.icons import icon
from gui.knob_panel import ModelKnobs, decibels, hertz
from gui.hardware_insert import HardwareBody
from gui.plugins import FACTORY_SETTINGS, PLUGIN_NAMES, new_effect
from models.processing import SIDECHAIN_KINDS, Effect

BAND_COLORS = ("#e2637f", "#e8a33d", "#c9c13f", "#57b85a", "#3fbcb4", "#4a90e2", "#7d6ae0", "#c46ad0")
SHAPES = (("highpass", "High Pass"), ("lowshelf", "Low Shelf"), ("peak", "Parametric"), ("highshelf", "High Shelf"),
          ("lowpass", "Low Pass"))
LOW, HIGH = 20.0, 20000.0


class EqGraph(QWidget):
    """Channel EQ display. Drag a point for frequency and gain, use the wheel for Q, double-click to toggle."""

    edited = Signal(int, object)
    chosen = Signal(int)
    pressed = Signal()
    released = Signal()
    RANGE = 24

    def __init__(self, bands):
        super().__init__()
        self.setMinimumSize(620, 240)
        self.setMouseTracking(True)
        self.bands = bands
        self.active = 2
        self.drag = None
        self.frequencies = np.geomspace(LOW, HIGH, 300)
        self.spectrum = None

    def show_bands(self, bands):
        self.bands = bands
        self.update()

    def follow(self, sound, rate):
        """Show what the equaliser lets out. Falling levels sink slowly so that the eye can follow."""
        if not len(sound):
            if self.spectrum is not None:
                self.spectrum = None
                self.update()
            return
        window = np.hanning(len(sound))
        levels = np.abs(np.fft.rfft(sound * window)) * 2 / window.sum()
        peaks = np.maximum.reduceat(levels, self.first_bins(len(sound), rate))
        # Music falls by about 4.5 dB per octave; tilted by that much a balanced mix looks level.
        shown = 20 * np.log10(np.maximum(peaks, 1e-6)) + 4.5 * np.log2(self.frequencies / 1000)
        self.spectrum = shown if self.spectrum is None else np.maximum(shown, self.spectrum - 1.2)
        self.update()

    def first_bins(self, length, rate):
        """Where each point of the scale begins. Below 200 Hz several points share a bin."""
        middles = np.sqrt(self.frequencies[1:] * self.frequencies[:-1])
        return np.clip((np.concatenate(([LOW], middles)) * length / rate).astype(int), 1, length // 2)

    def draw_spectrum(self, painter):
        path = QPainterPath(QPointF(0, self.height()))
        for index, value in enumerate(self.spectrum.tolist()):
            path.lineTo(index * self.width() / (len(self.spectrum) - 1), min(1.0, max(0.0, -value / 84)) * self.height())
        path.lineTo(self.width(), self.height())
        painter.fillPath(path, QColor(120, 160, 190, 70))

    def x(self, frequency):
        return np.log(frequency / LOW) / np.log(HIGH / LOW) * self.width()

    def frequency(self, x):
        return float(LOW * (HIGH / LOW) ** max(0, min(1, x / self.width())))

    def y(self, gain):
        return self.height() / 2 - gain * (self.height() - 24) / 2 / self.RANGE

    def gain(self, y):
        return max(-self.RANGE, min(self.RANGE, (self.height() / 2 - y) * 2 * self.RANGE / (self.height() - 24)))

    def handle(self, band):
        return QPointF(self.x(band.frequency), self.y(band.gain_db if self.has_gain(band) else 0))

    @staticmethod
    def has_gain(band):
        return band.shape not in ("highpass", "lowpass")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#15181c"))
        font = QFont(self.font())
        font.setPixelSize(10)
        painter.setFont(font)
        for mark in (20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000):
            x = self.x(mark)
            painter.setPen(QColor("#2a3037"))
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
            painter.setPen(QColor("#7b8794"))
            painter.drawText(QPointF(min(x + 3, self.width() - 24), self.height() - 4),
                             f"{mark // 1000}k" if mark >= 1000 else str(mark))
        for mark in range(-18, 19, 6):
            painter.setPen(QColor("#48515b" if mark == 0 else "#2a3037"))
            painter.drawLine(QPointF(0, self.y(mark)), QPointF(self.width(), self.y(mark)))
            painter.setPen(QColor("#7b8794"))
            painter.drawText(QPointF(4, self.y(mark) - 2), f"{mark:+d}" if mark else "0")
        if self.spectrum is not None:
            self.draw_spectrum(painter)
        for index, band in enumerate(self.bands):
            if band.enabled and (index == self.active or band.gain_db or not self.has_gain(band)):
                self.draw_curve(painter, [band], QColor(BAND_COLORS[index]), 0.8, 45 if index == self.active else 22)
        self.draw_curve(painter, self.bands, QColor("#f2f5f8"), 2, 0)
        for index, band in enumerate(self.bands):
            point, tint = self.handle(band), QColor(BAND_COLORS[index])
            if not band.enabled:
                tint.setAlpha(80)
            if band.enabled and self.has_gain(band) and abs(band.dynamic_db) > 0.05:
                end_y = self.y(max(-self.RANGE, min(self.RANGE, band.gain_db + band.dynamic_db)))
                pen = QPen(tint, 1.8, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawLine(QPointF(point.x(), point.y()), QPointF(point.x(), end_y))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(point.x(), end_y), 3.0, 3.0)
            painter.setPen(QPen(QColor("#ffffff") if index == self.active else tint.darker(170), 1.6))
            painter.setBrush(tint)
            painter.drawEllipse(point, 6.5, 6.5)
            painter.setPen(QColor("#10131a"))
            painter.drawText(QRectF(point.x() - 8, point.y() - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, str(index + 1))

    def draw_curve(self, painter, bands, color, width, fill):
        response = np.clip(eq_response(bands, self.frequencies), -60, 40)
        path = QPainterPath()
        for index, value in enumerate(response.tolist()):
            point = QPointF(index * self.width() / (len(response) - 1), self.y(value))
            path.lineTo(point) if index else path.moveTo(point)
        if fill:
            area = QPainterPath(path)
            area.lineTo(self.width(), self.y(0))
            area.lineTo(0, self.y(0))
            shade = QColor(color)
            shade.setAlpha(fill)
            painter.fillPath(area, shade)
        painter.setPen(QPen(color, width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def nearest(self, point):
        distances = [(point - self.handle(band)).manhattanLength() for band in self.bands]
        index = int(np.argmin(distances))
        return index if distances[index] <= 16 else None

    def mousePressEvent(self, event):
        index = self.nearest(event.position())
        if index is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self.active = index
        self.chosen.emit(index)
        self.drag = index
        self.pressed.emit()
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.edited.emit(index, {"gain_db": 0.0})
        self.update()

    def mouseMoveEvent(self, event):
        if self.drag is None:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.nearest(event.position()) is not None
                           else Qt.CursorShape.ArrowCursor)
            return
        update = {"frequency": self.frequency(event.position().x()), "enabled": True}
        if self.has_gain(self.bands[self.drag]) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            update["gain_db"] = round(self.gain(event.position().y()), 1)
        self.edited.emit(self.drag, update)

    def mouseReleaseEvent(self, event):
        if self.drag is not None:
            self.drag = None
            self.released.emit()

    def mouseDoubleClickEvent(self, event):
        index = self.nearest(event.position())
        if index is not None:
            self.drag = None
            self.edited.emit(index, {"enabled": not self.bands[index].enabled})
            self.released.emit()

    def wheelEvent(self, event):
        band = self.bands[self.active]
        steps = event.angleDelta().y() / 120
        self.pressed.emit()
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier and self.has_gain(band):
            dyn = max(-18.0, min(18.0, round(band.dynamic_db + steps * 1.0, 1)))
            self.edited.emit(self.active, {"dynamic_db": dyn})
        else:
            self.edited.emit(self.active, {"q": max(0.1, min(30, band.q * 1.12 ** steps))})
        self.released.emit()
        event.accept()


class ChannelEq(QWidget):
    edited = Signal(object)
    pressed = Signal()
    released = Signal()
    frames, watches = 4096, True

    def __init__(self, effect):
        super().__init__()
        self.effect = effect
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 6)
        self.graph = EqGraph(effect.bands)
        self.graph.edited.connect(self.edit_band)
        self.graph.chosen.connect(lambda _: self.show_model(self.effect))
        layout.addWidget(self.graph, 1)
        table = QGridLayout()
        table.setHorizontalSpacing(4)
        self.cells = []
        for index in range(len(effect.bands)):
            power = QPushButton(str(index + 1))
            power.setCheckable(True)
            power.setObjectName("BandButton")
            power.setStyleSheet(f"QPushButton:checked {{ background: {BAND_COLORS[index]}; color: #101010; }}")
            power.setToolTip("Turn the band on or off")
            power.clicked.connect(lambda on, index=index: self.set_band(index, {"enabled": on}))
            shape = QComboBox()
            for value, label in SHAPES:
                shape.addItem(label, value)
            shape.setObjectName("BandShape")
            shape.currentIndexChanged.connect(
                lambda _, index=index, shape=shape: self.set_band(index, {"shape": shape.currentData()}))
            table.addWidget(power, 0, index)
            table.addWidget(shape, 1, index)
            values = []
            for row, field in enumerate(("frequency", "gain_db", "q", "dynamic_db"), 2):
                button = QPushButton()
                button.setObjectName("Slot")
                if field == "dynamic_db":
                    button.setToolTip("Dynamic range (dB). Click to set range, right-click for threshold or reset.")
                    button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                    button.customContextMenuRequested.connect(
                        lambda pos, index=index, btn=button: self.dynamic_menu(index, btn.mapToGlobal(pos)))
                else:
                    button.setToolTip("Click to type a value")
                button.clicked.connect(lambda _=False, index=index, field=field: self.type_value(index, field))
                table.addWidget(button, row, index)
                values.append(button)
            self.cells.append((power, shape, values))
        layout.addLayout(table)
        self.gain = ModelKnobs("", effect, ("makeup_db",), size=36)
        self.gain.edited.connect(self.edited)
        self.gain.pressed.connect(self.pressed)
        self.gain.released.connect(self.released)
        self.graph.pressed.connect(self.pressed)
        self.graph.released.connect(self.released)
        table.addWidget(self.gain, 0, len(effect.bands), 6, 1)
        self.show_model(effect)

    def offer_assignment(self, assign):
        self.gain.offer_assignment(assign)

    def follow(self, reduction, sound, rate):
        self.graph.follow(sound, rate)

    def edit_band(self, index, update):
        bands = list(self.effect.bands)
        bands[index] = bands[index].model_copy(update=update)
        self.edited.emit({"bands": bands})

    def set_band(self, index, update):
        self.graph.active = index
        self.pressed.emit()
        self.edit_band(index, update)
        self.released.emit()

    def type_value(self, index, field):
        band = self.effect.bands[index]
        label, low, high, decimals = {
            "frequency": ("Frequency (Hz)", 20, 20000, 1),
            "gain_db": ("Gain (dB)", -24, 24, 1),
            "q": ("Q", 0.1, 30, 2),
            "dynamic_db": ("Dynamic Range (dB)", -18, 18, 1),
            "threshold": ("Dynamic Threshold (dB)", -60, 0, 1),
        }[field]
        value, ok = QInputDialog.getDouble(self, f"Band {index + 1}", label, getattr(band, field), low, high, decimals)
        if ok:
            self.set_band(index, {field: value})

    def dynamic_menu(self, index, position):
        band = self.effect.bands[index]
        menu = QMenu(self)
        menu.addAction(f"Threshold ({band.threshold:.0f} dB)…", lambda: self.type_value(index, "threshold"))
        menu.addAction("Reset Dynamic EQ", lambda: self.set_band(index, {"dynamic_db": 0.0}))
        menu.exec(position)

    def show_model(self, effect):
        self.effect = effect
        self.graph.show_bands(effect.bands)
        self.gain.show_model(effect)
        for band, (power, shape, values) in zip(effect.bands, self.cells):
            power.setChecked(band.enabled)
            with QSignalBlocker(shape):
                shape.setCurrentIndex(shape.findData(band.shape))
            dyn = f"Dyn {band.dynamic_db:+.1f}" if self.graph.has_gain(band) and abs(band.dynamic_db) > 0.05 else "Dyn 0"
            texts = (hertz(band.frequency), decibels(band.gain_db) if self.graph.has_gain(band) else "24 dB/Oct",
                     f"{band.q:.2f}", dyn if self.graph.has_gain(band) else "—")
            for button, text in zip(values, texts):
                button.setText(text)
                if button is values[3]:
                    button.setEnabled(self.graph.has_gain(band))


def effect_body(effect, bpm=120.0, window=None):
    if effect.kind == "hardware":
        return HardwareBody(effect, window)
    return ChannelEq(effect) if effect.kind == "channel_eq" else EffectBody(effect, bpm)


class PluginWindow(QFrame):
    """Edits one effect of a chain in place. `target` names the chain (see ArrangementView.effects_of)."""

    clipboard = None

    def __init__(self, view, target, index):
        super().__init__(view.window, Qt.WindowType.Tool)
        self.view = view
        self.target = target
        self.index = index
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        effect = self.effect()
        self.kind = effect.kind
        self.original = effect
        self.compared = None
        self.watching = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.build_header())
        self.body = effect_body(effect, view.model.bpm, view.window)
        self.body.setObjectName("PluginBody")
        self.body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.body.edited.connect(self.edit)
        self.body.offer_assignment(lambda name: view.assign_insert(target, index, name))
        self.body.pressed.connect(lambda: view.begin_mix_gesture(self))
        self.body.released.connect(lambda: view.end_mix_gesture(self))
        layout.addWidget(self.body, 1)
        footer = QLabel(PLUGIN_NAMES[effect.kind])
        footer.setObjectName("PluginFooter")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(footer)
        self.refresh()

    def build_header(self):
        header = QFrame()
        header.setObjectName("PluginHeader")
        row = QHBoxLayout(header)
        row.setContentsMargins(8, 5, 8, 5)
        self.power = QPushButton()
        self.power.setObjectName("PowerButton")
        self.power.setIcon(icon("power", "#d0d0d0", active="#ffffff"))
        self.power.setIconSize(QSize(13, 13))
        self.power.setCheckable(True)
        self.power.setToolTip("Turn the plug-in on or off")
        self.power.clicked.connect(lambda on: self.commit({"enabled": on}))
        row.addWidget(self.power)
        self.settings = QPushButton("Default")
        self.settings.setMinimumWidth(190)
        self.settings.setToolTip("Settings")
        menu = QMenu(self.settings)
        menu.aboutToShow.connect(lambda: self.fill_settings(menu))
        self.settings.setMenu(menu)
        row.addWidget(self.settings)
        for text, callback, tip in (("‹", lambda: self.step(-1), "Previous setting"),
                                    ("›", lambda: self.step(1), "Next setting")):
            button = QPushButton(text)
            button.setObjectName("IconToggle")
            button.setToolTip(tip)
            button.clicked.connect(callback)
            row.addWidget(button)
        self.compare = QPushButton("Compare")
        self.compare.setCheckable(True)
        self.compare.setToolTip("Switch between the edited and the original setting")
        self.compare.clicked.connect(self.toggle_compare)
        row.addWidget(self.compare)
        for text, callback in (("Copy", self.copy), ("Paste", self.paste)):
            button = QPushButton(text)
            button.clicked.connect(callback)
            row.addWidget(button)
        row.addStretch()
        self.side_chain = None
        if self.kind in SIDECHAIN_KINDS:
            row.addWidget(QLabel("Side Chain"))
            self.side_chain = QPushButton("None")
            self.side_chain.setMinimumWidth(110)
            self.side_chain.setToolTip("Track whose level drives this plug-in")
            sources = QMenu(self.side_chain)
            sources.aboutToShow.connect(lambda: self.view.fill_side_chain(sources, self.target, self.index))
            self.side_chain.setMenu(sources)
            row.addWidget(self.side_chain)
        self.cab_ir_button = self.cab_clear_button = None
        if self.kind == "amp":
            self.cab_ir_button = QPushButton("Cab IR…")
            self.cab_ir_button.setToolTip("Load a cabinet impulse response WAV/FLAC/AIFF file")
            self.cab_ir_button.clicked.connect(self.load_cab_ir)
            self.cab_clear_button = QPushButton("Clear IR")
            self.cab_clear_button.setToolTip("Return to built-in speaker simulation")
            self.cab_clear_button.clicked.connect(lambda: self.commit({"ir_sample_id": ""}))
            row.addWidget(self.cab_ir_button)
            row.addWidget(self.cab_clear_button)
        return clear(header)

    def load_cab_ir(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Cabinet Impulse Response", "", "Audio Files (*.wav *.flac *.aiff *.aif);;All Files (*)"
        )
        if not path:
            return
        try:
            with open(path, "rb") as handle:
                sample_id = self.view.window.workstation.samples.import_bytes(handle.read(), path)
        except (OSError, ValueError) as exc:
            self.view.window.fail(str(exc))
            return
        self.commit({"ir_sample_id": sample_id, "speaker": True})

    def effect(self):
        effects = self.view.effects_of(self.target)
        return effects[self.index] if effects is not None and self.index < len(effects) else None

    def edit(self, update):
        effect = self.effect()
        if effect is not None:
            self.compared = None
            shown = self.view.shown_effect(self.target, self.index, effect)
            self.view.set_effect(self.target, self.index, (shown if self.writable() else effect).model_copy(
                update=update), self)

    def writable(self):
        """True while movements in this window are written as automation."""
        return self.view.playback is not None and self.view.mix_gesture is self and self.target[0] == "track" and (
            automation_mode(self.view.model.tracks[self.target[1]]) in ("touch", "latch"))

    def follow_automation(self):
        effect = self.effect()
        if effect is not None and self.view.mix_gesture is not self:
            shown = self.view.shown_effect(self.target, self.index, effect)
            if shown != effect:
                self.body.show_model(shown)

    def follow_sound(self, playback):
        """Show the gain reduction or the spectrum while the song plays."""
        if not self.body.watches or not self.isVisible():
            return
        node = None if playback is None else self.view.playing_node(playback, self.target, self.index)
        if node is None or playback.session.process.long_requests:
            if self.watching:
                self.watching = False
                self.body.follow(np.zeros(4), np.zeros(0), 48000)
            return
        try:
            reduction, sound = playback.session.inspect(node, self.body.frames)
        except EngineError:
            return
        self.watching = True
        self.body.follow(reduction, sound, playback.session.rate)

    def commit(self, update, name=None):
        self.view.begin_mix_gesture(self)
        self.edit(update)
        self.view.end_mix_gesture(self)
        if name:
            self.settings.setText(name)

    def refresh(self):
        effect = self.effect()
        if effect is None or effect.kind != self.kind:
            self.close()
            return
        self.setWindowTitle(f"{self.view.target_name(self.target)} — {PLUGIN_NAMES[effect.kind]}")
        self.power.setChecked(effect.enabled)
        self.compare.setChecked(self.compared is not None)
        if self.side_chain is not None:
            self.side_chain.setText(next((track.name for track in self.view.model.tracks
                                          if track.uid and track.uid == effect.sidechain), "None"))
        if self.cab_clear_button is not None:
            has_ir = bool(effect.ir_sample_id)
            self.cab_clear_button.setEnabled(has_ir)
            self.cab_ir_button.setText("Cab IR ✓" if has_ir else "Cab IR…")
        self.body.show_model(self.view.shown_effect(self.target, self.index, effect))

    # -------------------------------------------------------------- settings
    def factory(self):
        base = new_effect(self.kind, self.effect().ir_sample_id)
        return {"Default": base} | {name: base.model_copy(update=update)
                                    for name, update in FACTORY_SETTINGS.get(self.kind, {}).items()}

    def available(self):
        return [*self.factory(), *self.view.settings_store.names(self.kind)]

    def fill_settings(self, menu):
        menu.clear()
        for name in self.factory():
            menu.addAction(name, lambda name=name: self.choose(name))
        if saved := self.view.settings_store.names(self.kind):
            menu.addSeparator()
            for name in saved:
                menu.addAction(name, lambda name=name: self.choose(name))
        menu.addSeparator()
        menu.addAction("Save Setting As…", self.save)
        if saved:
            remove = menu.addMenu("Delete Setting")
            for name in saved:
                remove.addAction(name, lambda name=name: self.view.settings_store.delete(self.kind, name))

    def choose(self, name):
        factory = self.factory()
        try:
            effect = factory[name] if name in factory else self.view.settings_store.load(self.kind, name)[0]
        except (OSError, ValueError, IndexError) as exc:
            self.view.window.fail(str(exc))
            return
        if effect.kind == self.kind:
            self.take_over(effect, name)

    def take_over(self, effect, name=None):
        current = self.effect()
        keep = {name: getattr(current, name) for name in ("enabled", "sidechain", "automation", "macro_automation",
                                                          "parameter_automation")}
        self.commit({field: getattr(effect, field) for field in Effect.model_fields} | keep, name)

    def step(self, direction):
        names = self.available()
        current = names.index(self.settings.text()) if self.settings.text() in names else 0
        self.choose(names[(current + direction) % len(names)])

    def save(self):
        name, ok = QInputDialog.getText(self, "Save Setting", "Name")
        if ok and name.strip():
            try:
                self.view.settings_store.save(self.kind, name, [self.effect()])
            except OSError as exc:
                self.view.window.fail(str(exc))
            else:
                self.settings.setText(self.view.settings_store.file_name(name))

    def toggle_compare(self):
        effect, compared = self.effect(), self.compared
        self.take_over(self.original if compared is None else compared)
        self.compared = effect if compared is None else None
        self.refresh()

    def copy(self):
        PluginWindow.clipboard = self.effect()

    def paste(self):
        if self.clipboard is not None and self.clipboard.kind == self.kind:
            self.take_over(self.clipboard)

    def closeEvent(self, event):
        self.view.end_mix_gesture(self)
        self.view.plugin_closed(self)
        super().closeEvent(event)
