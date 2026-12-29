import pyqtgraph as pg


class WaveformView(pg.PlotWidget):
    def __init__(self):
        super().__init__(background="#1b1b1b")
        self.setLabel("bottom", "Time", units="s")
        self.setLabel("left", "Amplitude")
        self.showGrid(x=True, y=True, alpha=0.18)
        self.setYRange(-1, 1, padding=0)
        self.curve = self.plot(pen=pg.mkPen("#76decc"), connect="pairs")

    def display(self, waveform, duration):
        self.curve.setData(*waveform)
        self.setXRange(0, duration, padding=0)
