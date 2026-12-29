import pyqtgraph as pg
from PySide6.QtCore import QRectF


class SpectrogramView(pg.PlotWidget):
    def __init__(self):
        super().__init__(background="#1b1b1b")
        self.setLabel("bottom", "Time", units="s")
        self.setLabel("left", "Frequency", units="Hz")
        self.image = pg.ImageItem(axisOrder="row-major")
        palette = pg.ColorMap([0, 0.33, 0.64, 1], ["#1b1b1b", "#493583", "#cd5162", "#ffe491"])
        self.image.setLookupTable(palette.getLookupTable())
        self.addItem(self.image)

    def display(self, frames, rate, duration):
        hop, frequencies, levels = frames
        step = frequencies[0]
        self.image.setImage(levels.T, autoLevels=False, levels=(-95, -12))
        self.image.setRect(QRectF(-hop / (2 * rate), step / 2, len(levels) * hop / rate,
                                 len(frequencies) * step))
        self.setXRange(0, duration, padding=0)
        self.setYRange(0, min(12000, frequencies[-1]), padding=0)
